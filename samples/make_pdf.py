"""Write a plain PDF for trying uploads: python3 samples/make_pdf.py"""
from pathlib import Path

PLAN = [["Pinecrest Gadget Protection Plan", "FICTIONAL SAMPLE DOCUMENT - written for a software demo.", "Not a real policy.", "",
         "1.1 This plan covers headphones and earbuds you own."],
        ["2.1 We cover theft of your headphones anywhere in the world.",
         "2.2 We pay the replacement cost, up to $350 per claim. No excess applies.",
         "2.3 We do not cover cosmetic scratches."],
        ["3.1 Tell us about a theft within 14 days, and include the police", "report number."]]


def make(pages):
    parts = ["<</Type/Catalog/Pages 2 0 R>>",
             f"<</Type/Pages/Count {len(pages)}/Kids[{' '.join(f'{4 + 2 * i} 0 R' for i in range(len(pages)))}]>>",
             "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    for i, lines in enumerate(pages):
        safe = [s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)") for s in lines]
        text = "BT /F1 12 Tf 60 760 Td 20 TL " + " ".join(f"({s}) Tj T*" for s in safe) + " ET"
        parts.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 3 0 R>>>>/Contents {5 + 2 * i} 0 R>>")
        parts.append(f"<</Length {len(text)}>>stream\n{text}\nendstream")
    out, places = b"%PDF-1.4\n", []
    for n, part in enumerate(parts, 1):
        places.append(len(out))
        out += f"{n} 0 obj\n{part}\nendobj\n".encode("latin-1")
    table = f"xref\n0 {len(parts) + 1}\n0000000000 65535 f \n" + "".join(f"{p:010} 00000 n \n" for p in places)
    return out + f"{table}trailer<</Size {len(parts) + 1}/Root 1 0 R>>\nstartxref\n{len(out)}\n%%EOF".encode()


if __name__ == "__main__":
    Path(__file__).with_name("Pinecrest Gadget Protection Plan.pdf").write_bytes(make(PLAN))
