"""Pinecone search over policy clauses, using its built-in embeddings."""
import json

INDEX = "who-pays"
VERSION = {"X-Pinecone-Api-Version": "2025-10"}
CHUNK, BATCH = 1200, 90  # the embedding model reads about 500 tokens; 96 rows a request


def ensure_index(gateway):
    names = [i["name"] for i in gateway.json("pinecone", "/indexes", headers=VERSION)["indexes"]]
    if INDEX not in names:
        gateway.json("pinecone", "/indexes/create-for-model", {
            "name": INDEX, "cloud": "aws", "region": "us-east-1",
            "embed": {"model": "multilingual-e5-large", "field_map": {"text": "text"}}}, VERSION)


def is_ready(gateway):
    return gateway.json("pinecone", f"/indexes/{INDEX}", headers=VERSION)["status"]["ready"]


def rows_for(document):
    rows, used = [], set()
    for clause in document.clauses():
        for start in range(0, len(clause.text), CHUNK):
            name, n = clause.id, 1
            while name in used:  # a long clause, or a section number used twice
                n += 1
                name = f"{clause.id}#{n}"
            used.add(name)
            rows.append({"_id": name, "text": f"{document.title}. {clause.text[start:start + CHUNK]}",
                         "doc": document.id, "page": clause.page})
    return rows


def store(gateway, documents, space="demo"):
    rows = [row for document in documents.values() for row in rows_for(document)]
    for start in range(0, len(rows), BATCH):
        _upsert(gateway, rows[start:start + BATCH], space)
    return len(rows)


def _upsert(gateway, rows, space):
    body = "\n".join(json.dumps(r) for r in rows).encode()
    gateway.call("pinecone", f"/indexes/{INDEX}/records/namespaces/{space}/upsert", body,
                 {**VERSION, "content-type": "application/x-ndjson"})


def forget(gateway, document, space):
    ids = [row["_id"] for row in rows_for(document)]
    for start in range(0, len(ids), 500):
        gateway.json("pinecone", f"/indexes/{INDEX}/vectors/delete",
                     {"ids": ids[start:start + 500], "namespace": space}, VERSION)


def relevant_documents(gateway, question, spaces=("demo",), clauses=20, most=5):
    """Documents ranked by their best clause. Each is then read in full, so a
    search miss can't hide an exclusion inside a document we do consider."""
    hits = []
    for space in spaces:
        found = gateway.json("pinecone", f"/indexes/{INDEX}/records/namespaces/{space}/search",
                             {"query": {"inputs": {"text": question}, "top_k": clauses},
                              "fields": ["doc", "page"]}, VERSION)
        hits += found["result"]["hits"]
    hits.sort(key=lambda hit: -hit["_score"])
    ranked = []
    for hit in hits:
        if hit["fields"]["doc"] not in ranked:
            ranked.append(hit["fields"]["doc"])
    return ranked[:most]
