import sys
import time
from datetime import date
from pathlib import Path

from . import agent, search
from .documents import load_folder
from .gateway import Gateway

documents = load_folder(Path(__file__).parent.parent / "samples")
gateway = Gateway()
if sys.argv[1] == "index":
    search.ensure_index(gateway)
    while not search.is_ready(gateway):
        time.sleep(2)
    print("clauses stored:", search.store(gateway, documents))
else:
    today = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date.today()
    start = time.time()
    incident, decisions, conditions, skipped = agent.investigate(gateway, sys.argv[1], documents, today)
    print(incident)
    for d in decisions:
        print(f"\n[{d.status}] {d.doc}: {d.why} deadline={d.deadline}")
        for q in d.evidence:
            print(f"   p{q.page}: {q.text}")
        for q in conditions[d.doc]:
            print(f"   CHECK p{q.page}: {q.text}")
    print("\nskipped:", skipped, f"({time.time() - start:.1f}s)")
