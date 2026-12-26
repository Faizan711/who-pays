"""Run once a day by a Sprite automation: python3 -m whopays.remind"""
import sys
from datetime import date, timedelta
from pathlib import Path

from .claims import Cases
from .engine import LIKELY, dollars
from .gateway import Gateway, ServiceError

STAGES = (0, 1, 3, 7, 14)  # days left
MOST_PER_RUN = 20


def claim(case):
    return next((d for d in case["decisions"] if d["status"] == LIKELY and d["deadline"]), None)


def due(case, today):
    """The reminder stage owed today, or None. A missed day is caught up."""
    best = claim(case)
    if not best or not case.get("box_file") or case.get("done"):
        return None
    left = (date.fromisoformat(best["deadline"]) - today).days
    stage = next((s for s in STAGES if 0 <= left <= s), None)
    return stage if stage not in case.get("reminded", []) else None


def message(case, today):
    best = claim(case)
    end = date.fromisoformat(best["deadline"])
    left = (end - today).days
    when = "today" if left == 0 else "tomorrow" if left == 1 else f"in {left} days"
    return (f"Your claim for the {case['facts']['item']} is due {when}, on {end:%B} {end.day}. "
            f"{best['title']} likely owes you about {dollars(best['payout'])}. "
            "Send the letter, then mark the claim as sent.")


def run(cases, gateway, today):
    sent = 0
    for case_id in cases.ids():
        if sent >= MOST_PER_RUN:
            break
        with cases.lock():
            case = cases.get(case_id)
            stage = due(case, today)
            if stage is None:
                continue
            text = message(case, today)
            try:
                gateway.save_to_box(f"REMINDER-{today}-{case_id}.txt", (text + "\n").encode())
            except ServiceError as error:
                print("will retry tomorrow:", error)
                continue
            try:
                cases.voice(case_id).write_bytes(gateway.speak(text))
            except ServiceError as error:
                print("no voice note:", error)
            case["reminded"] = case.get("reminded", []) + [stage]
            case["reminder"] = {"day": today.isoformat(), "text": text, "voice": cases.voice(case_id).exists()}
            cases.save(case)
            sent += 1
    return sent


def calendar(case):
    """An all-day event with alerts, so the reminder outlives this Sprite."""
    best = claim(case)
    if not best:
        raise KeyError("no deadline")
    clean = lambda s: s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", " ")
    end = date.fromisoformat(best["deadline"])
    title = clean(f"Last day to claim {dollars(best['payout'])}: {case['facts']['item']}")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Who Pays//EN", "BEGIN:VEVENT",
             f"UID:{case['id']}@who-pays", f"DTSTAMP:{case['opened'].replace('-', '')}T000000Z",
             f"DTSTART;VALUE=DATE:{end:%Y%m%d}", f"DTEND;VALUE=DATE:{end + timedelta(days=1):%Y%m%d}",
             f"SUMMARY:{title}", f"DESCRIPTION:{clean(best['title'])}"]
    for days in (14, 7, 1):
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{title}", f"TRIGGER:-P{days}D", "END:VALARM"]
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


def _fold(line):
    """Calendar lines may be at most 75 bytes; longer ones continue after a space."""
    rows, row = [], ""
    for letter in line:
        if len((row + letter).encode()) > 74:
            rows.append(row)
            row = " "
        row += letter
    return "\r\n".join(rows + [row])


if __name__ == "__main__":
    day = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    folder = Path(__file__).parent.parent / "data" / "cases"
    print("reminders sent:", run(Cases(folder), Gateway(), day))
