"""The whole journey: what was said -> facts -> documents -> checked decisions."""
from . import engine, reader, search


def investigate(gateway, said, documents, today, spaces=("demo",), always=()):
    incident = reader.read_facts(gateway, said, today)
    chosen = search.relevant_documents(gateway, f"{incident.item} {incident.cause}", spaces)
    chosen = [d for d in dict.fromkeys([*always, *chosen]) if d in documents]
    readings = reader.read_documents(gateway, incident, [documents[d] for d in chosen])
    seen, proposals, conditions = set(), [], {}
    for proposal, needs in readings:
        if proposal.doc in chosen and proposal.doc not in seen:
            seen.add(proposal.doc)
            proposals.append(proposal)
            conditions[proposal.doc] = [q for q in needs if engine.quote_is_real(documents[proposal.doc], q)]
    decisions = engine.who_pays(incident, proposals, documents, today)
    skipped = [d for d in documents if d not in seen]
    return incident, decisions, conditions, skipped
