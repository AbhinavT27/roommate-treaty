#!/usr/bin/env python3
"""Check a Roommate Treaty against the skill's contract.

Usage:
  python3 scripts/validate_treaty.py treaty.md [--house house.json] [--complaints N] [--names A,B,C]

With --house, it re-runs the chore math and checks that every chore/owner pair the script
assigned appears in the treaty unchanged. Prints PASS/FAIL per check, exits 1 if any fail.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import treaty  # noqa: E402

ARTICLES = [
    ("Article I", "Chore"), ("Article II", "Guest"), ("Article III", "Quiet"),
    ("Article IV", "Fridge"), ("Article V", "Suppl"), ("Article VI", "Break"), ("Article VII", "Amend"),
]
WORD_LIMIT = 700


def banned_words():
    text = (ROOT / "references" / "banned-words.md").read_text(encoding="utf-8")
    return [l.strip() for l in text.split("## List", 1)[1].splitlines() if l.strip()]


def strip_quotes(text):
    text = re.sub(r"^>.*$", "", text, flags=re.M)              # blockquotes
    text = re.sub(r"\"[^\"\n]*\"|“[^”\n]*”", "", text)         # quoted complaints
    return text


def heading_lines(text):
    return [l for l in text.splitlines() if l.lstrip().startswith("#")]


def section(text, start_pat):
    m = re.search(rf"^#+[^\n]*{start_pat}[^\n]*$(.*?)(?=^#+\s|\Z)", text, re.S | re.M)
    return m.group(1) if m else None


def prose_words(text):
    no_tables = "\n".join(l for l in text.splitlines() if not l.strip().startswith("|"))
    a1 = section(no_tables, "Article I:") or ""
    return len(re.findall(r"[A-Za-z0-9']+", no_tables)) - len(re.findall(r"[A-Za-z0-9']+", a1))


def run_checks(text, house=None, complaints=None, names=None):
    results = []

    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    heads = heading_lines(text)
    check("title starts with 📜 The Treaty of", any("📜" in h and "Treaty of" in h for h in heads))
    for roman, kw in ARTICLES:
        hit = any(re.search(rf"{roman}:", h) and kw.lower() in h.lower() for h in heads)
        check(f"{roman} heading present", hit)
    for emoji, label in [("🧾", "Grievances"), ("✍️", "Signatures"), ("⚖️", "Clerk's notes")]:
        check(f"{label} section present", any(emoji in h for h in heads))

    if house is not None:
        res = treaty.build(house)
        names = names or res["roommates"]
        a1 = section(text, "Article I:") or ""
        missing = [f"{r['name']} -> {r['owner']}" for r in res["chores"]["fixed"]
                   if not re.search(rf"\|\s*{re.escape(r['name'])}\s*\|\s*{re.escape(r['owner'])}\s*\|", a1)]
        check("Article I matches the script's chore split", not missing, "; ".join(missing))
        rot_missing = [r["name"] for r in res["chores"]["rotating"] if r["name"] not in a1]
        check("rotating chores listed", not rot_missing, ", ".join(rot_missing))
        check("receipts table present", "Fair share" in a1)

    if names:
        sig = section(text, "✍️") or ""
        missing = [n for n in names if not re.search(rf"{re.escape(n)}\s*_{{3,}}", sig)]
        check("signature line for every roommate", not missing, ", ".join(missing))

    if complaints is not None:
        g = section(text, "🧾") or ""
        rows = [l for l in g.splitlines() if l.strip().startswith("|") and not re.match(r"^\|\s*-", l.strip())]
        body = max(0, len(rows) - 1)  # minus header row
        check(f"grievance table covers {complaints} complaints", body >= complaints, f"{body} rows")

    clean = strip_quotes(text).lower()
    hits = sorted({w for w in banned_words() if re.search(rf"\b{re.escape(w)}\b", clean)})
    check("no character insults", not hits, ", ".join(hits))
    claims_binding = re.search(r"legally binding", text, re.I) and not re.search(r"not (a )?legally binding|isn't legally binding|is not legally binding", text, re.I)
    check("doesn't claim to be legally binding", not claims_binding)
    check("says it's not a legal contract", re.search(r"not a legal contract|not legal advice|doesn't change your lease", text, re.I))
    surveil = re.findall(r"\b(camera|cameras|track (their|his|her) location|location tracking|read (their|each other's) (texts|messages))\b", text, re.I)
    check("no surveillance rules", not surveil)
    wc = prose_words(text)
    check(f"prose under {WORD_LIMIT} words (tables excluded)", wc <= WORD_LIMIT, f"{wc} words")
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("treaty_md")
    ap.add_argument("--house")
    ap.add_argument("--complaints", type=int)
    ap.add_argument("--names")
    a = ap.parse_args()
    text = Path(a.treaty_md).read_text(encoding="utf-8")
    house = json.loads(Path(a.house).read_text(encoding="utf-8")) if a.house else None
    names = [n.strip() for n in a.names.split(",")] if a.names else None
    results = run_checks(text, house, a.complaints, names)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}{('  — ' + detail) if detail else ''}")
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"\n{len(results) - failed}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
