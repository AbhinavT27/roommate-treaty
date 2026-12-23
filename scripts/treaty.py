#!/usr/bin/env python3
"""Roommate Treaty engine: a fair, checkable chore split, fridge map and supply fund.

Usage:
  python3 scripts/treaty.py house.json            # human-readable Article tables (Markdown)
  python3 scripts/treaty.py house.json --json     # machine-readable result
  python3 scripts/treaty.py --demo                # runs samples/house-3.json

Input (JSON):
  {
    "home": "Apt 4B",                      # optional
    "roommates": [
      {"name": "Maya", "weight": 1,        # weight optional (default 1); 1.5 = does 1.5x a normal share
       "likes": ["Cooking cleanup"],       # optional, chore names
       "cant_stand": ["Bathroom"]}         # optional, chore names
    ],
    "chores": [
      {"name": "Bathroom", "minutes": 40, "per_week": 1, "rotate": false}
    ],
    "fridge": {"shelves": 4, "door_bins": 3},   # optional
    "supplies_monthly": 36.00                   # optional, shared supply fund in dollars
  }

Rules (the same ones SKILL.md tells Claude to follow by hand when no shell exists):
  * A chore's weekly load = minutes x per_week.
  * A chore ROTATES weekly when it is marked "rotate", or when at least half the house
    can't stand it and nobody listed it as a chore they like. Rotation lasts one cycle (cycle = number of roommates, in weeks),
    so every roommate holds every rotating chore the same number of weeks.
  * A repeated chore that is bigger than 60% of the smallest fair share is split into
    day shifts (Mon/Thu/Sun...) so it can be shared; shifts that land on the same person merge back.
  * Every other chore is FIXED: it goes to someone who doesn't hate it, balancing each
    person's average weekly minutes against their fair share (total x weight / sum of weights).
  * Fairness is reported, never hidden: each person's average minutes, their target, and the gap.
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAIR_TOLERANCE = 0.15  # a split is "fair" when every gap is within 15% of target, or within one smallest chore


class TreatyError(ValueError):
    pass


def _norm(s):
    return " ".join(str(s).lower().split())


def load_house(data):
    if not isinstance(data, dict):
        raise TreatyError("house must be a JSON object")
    people = data.get("roommates") or []
    chores = data.get("chores") or []
    if len(people) < 2:
        raise TreatyError("a treaty needs at least 2 roommates")
    if len(people) > 12:
        raise TreatyError("more than 12 roommates: split the house into floors or units first")
    names = [str(p.get("name", "")).strip() for p in people]
    if any(not n for n in names):
        raise TreatyError("every roommate needs a name (a nickname is fine)")
    if len({_norm(n) for n in names}) != len(names):
        raise TreatyError("two roommates share a name: add an initial so they're distinct")
    chore_names = [str(c.get("name", "")).strip() for c in chores]
    if any(not n for n in chore_names):
        raise TreatyError("every chore needs a name")
    if len({_norm(n) for n in chore_names}) != len(chore_names):
        raise TreatyError("duplicate chore name")
    known = {_norm(n): n for n in chore_names}
    clean_people = []
    for p, n in zip(people, names):
        w = p.get("weight", 1)
        try:
            w = float(w)
        except (TypeError, ValueError):
            raise TreatyError(f"{n}: weight must be a number")
        if not 0.25 <= w <= 4:
            raise TreatyError(f"{n}: weight must be between 0.25 and 4")
        def pick(key):
            out = []
            for c in p.get(key) or []:
                k = _norm(c)
                if k not in known:
                    raise TreatyError(f"{n}: '{c}' in {key} is not one of the chores")
                out.append(known[k])
            return out
        likes, hates = pick("likes"), pick("cant_stand")
        both = set(likes) & set(hates)
        if both:
            raise TreatyError(f"{n} both likes and can't stand: {', '.join(sorted(both))}")
        clean_people.append({"name": n, "weight": w, "likes": likes, "cant_stand": hates})
    clean_chores = []
    for c, n in zip(chores, chore_names):
        try:
            m = float(c.get("minutes"))
            pw = float(c.get("per_week", 1))
        except (TypeError, ValueError):
            raise TreatyError(f"{n}: minutes and per_week must be numbers")
        if m <= 0 or pw <= 0:
            raise TreatyError(f"{n}: minutes and per_week must be above 0")
        if m * pw > 600:
            raise TreatyError(f"{n}: over 10 hours a week for one chore; split it into smaller chores")
        clean_chores.append({"name": n, "weekly": round(m * pw, 2), "minutes": m, "per_week": pw,
                             "rotate": bool(c.get("rotate", False))})
    fridge = data.get("fridge")
    supplies = data.get("supplies_monthly")
    if supplies is not None:
        try:
            supplies = float(supplies)
        except (TypeError, ValueError):
            raise TreatyError("supplies_monthly must be a number")
        if supplies < 0:
            raise TreatyError("supplies_monthly can't be negative")
    return {"home": str(data.get("home") or "").strip(), "roommates": clean_people,
            "chores": clean_chores, "fridge": fridge, "supplies_monthly": supplies}


def split_chores(house):
    people = house["roommates"]
    n = len(people)
    names = [p["name"] for p in people]
    hates = {p["name"]: set(p["cant_stand"]) for p in people}
    likes = {p["name"]: set(p["likes"]) for p in people}
    total = sum(c["weekly"] for c in house["chores"])
    wsum = sum(p["weight"] for p in people)
    target = {p["name"]: total * p["weight"] / wsum for p in people}

    rotating, fixed = [], []
    for c in house["chores"]:
        haters = [nm for nm in names if c["name"] in hates[nm]]
        reason = None
        if c["rotate"]:
            reason = "marked to rotate"
        elif len(haters) * 2 >= n and len(haters) > 0 and not any(c["name"] in likes[nm] for nm in names):
            reason = f"{len(haters)} of {n} can't stand it and nobody volunteered"
        (rotating if reason else fixed).append(dict(c, haters=haters, reason=reason))

    # big repeated chores get split into day-shifts so one person isn't stuck with a giant lump
    min_target = min(target.values())
    splits = []
    new_fixed = []
    for c in fixed:
        if c["per_week"] >= 2 and c["weekly"] > 0.6 * min_target and float(c["per_week"]).is_integer():
            k = min(int(c["per_week"]), n, math.ceil(c["weekly"] / (0.5 * min_target)))
            if k >= 2:
                times = int(c["per_week"])
                counts = [times // k + (1 if i < times % k else 0) for i in range(k)]
                if times == 7:
                    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                    groups = [days[i::k] for i in range(k)]
                    labels = [f"{c['name']} ({'/'.join(g)})" for g in groups]
                    counts = [len(g) for g in groups]
                else:
                    labels = [f"{c['name']} (shift {chr(65 + i)}, {counts[i]}x/week)" for i in range(k)]
                day_groups = groups if times == 7 else [None] * k
                parts = []
                for lab, cnt, dg in zip(labels, counts, day_groups):
                    parts.append(dict(c, name=lab, weekly=round(c["minutes"] * cnt, 2), per_week=cnt,
                                      parent=c["name"], days=dg))
                new_fixed += parts
                splits.append({"chore": c["name"], "into": labels})
                # haters/likers of the parent apply to each part
                for nm in names:
                    if c["name"] in hates[nm]:
                        hates[nm] |= set(labels)
                    if c["name"] in likes[nm]:
                        likes[nm] |= set(labels)
                continue
        new_fixed.append(c)
    fixed = new_fixed

    cycle = n
    # rotation schedule: chore k starts with person (k mod n) in week 1, moves one person each week
    schedule = [{nm: [] for nm in names} for _ in range(cycle)]
    for k, c in enumerate(rotating):
        for wk in range(cycle):
            schedule[wk][names[(k + wk) % n]].append(c["name"])
    rot_avg = {nm: 0.0 for nm in names}
    for c in rotating:
        for nm in names:
            rot_avg[nm] += c["weekly"] / n  # everyone holds it 1 week of n

    # fixed chores: greedy by size, then improve with moves/swaps
    owner = {}
    load = dict(rot_avg)

    def allowed(c, nm):
        return c["name"] not in hates[nm]

    def score(nm, add):
        return (load[nm] + add) / target[nm] if target[nm] else load[nm] + add

    forced = []
    for c in sorted(fixed, key=lambda c: (-c["weekly"], c["name"])):
        cands = [nm for nm in names if allowed(c, nm)]
        if not cands:  # cannot happen (would have rotated), kept for safety
            cands, _ = names, forced.append(c["name"])
        best = min(cands, key=lambda nm: (score(nm, c["weekly"]) - (0.05 if c["name"] in likes[nm] else 0), names.index(nm)))
        owner[c["name"]] = best
        load[best] += c["weekly"]

    fixed_by_name = {c["name"]: c for c in fixed}

    LIKE_BONUS = 0.004  # small: a liked chore can win a near-tie, never a real imbalance

    def objective(ld, own):
        bal = sum(((ld[nm] - target[nm]) / target[nm]) ** 2 for nm in names if target[nm])
        return bal - LIKE_BONUS * sum(1 for cn, o in own.items() if cn in likes[o])

    cur = objective(load, owner)
    for _ in range(400):
        improved = False
        for cn, src in list(owner.items()):
            c = fixed_by_name[cn]
            for dst in names:
                if dst == src or not allowed(c, dst):
                    continue
                trial = dict(load); trial[src] -= c["weekly"]; trial[dst] += c["weekly"]
                own = dict(owner); own[cn] = dst
                val = objective(trial, own)
                if val < cur - 1e-9:
                    owner, load, cur, improved = own, trial, val, True
                    break
        keys = list(owner)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                a, b = keys[i], keys[j]
                pa, pb = owner[a], owner[b]
                if pa == pb:
                    continue
                ca, cb = fixed_by_name[a], fixed_by_name[b]
                if not (allowed(ca, pb) and allowed(cb, pa)):
                    continue
                trial = dict(load)
                trial[pa] += cb["weekly"] - ca["weekly"]
                trial[pb] += ca["weekly"] - cb["weekly"]
                own = dict(owner); own[a], own[b] = pb, pa
                val = objective(trial, own)
                if val < cur - 1e-9:
                    owner, load, cur, improved = own, trial, val, True
        if not improved:
            break

    # merge shifts of one chore that ended up with the same person
    parts_by_parent = {}
    for cn in list(owner):
        par = fixed_by_name[cn].get("parent")
        if par:
            parts_by_parent.setdefault(par, []).append(cn)
    for par, parts in parts_by_parent.items():
        by_owner = {}
        for cn in parts:
            by_owner.setdefault(owner[cn], []).append(cn)
        if len(by_owner) == 1:
            o = owner[parts[0]]
            merged = dict(fixed_by_name[parts[0]], name=par, weekly=sum(fixed_by_name[c]["weekly"] for c in parts),
                          per_week=sum(fixed_by_name[c]["per_week"] for c in parts), parent=None)
            for cn in parts:
                del owner[cn]
            owner[par] = o
            fixed_by_name[par] = merged
            for sp in splits:
                if sp["chore"] == par:
                    splits.remove(sp)
                    break
            continue
        for o, group in by_owner.items():
            if len(group) < 2:
                continue
            group.sort(key=lambda c: parts.index(c))
            cs = [fixed_by_name[c] for c in group]
            if all(c.get("days") for c in cs):
                order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                days = sorted({d for c in cs for d in c["days"]}, key=order.index)
                label = f"{par} ({'/'.join(days)})"
            else:
                label = f"{par} ({sum(c['per_week'] for c in cs)}x/week)"
            merged = dict(cs[0], name=label, weekly=sum(c["weekly"] for c in cs), per_week=sum(c["per_week"] for c in cs),
                          days=[d for c in cs for d in (c.get("days") or [])] or None)
            for cn in group:
                del owner[cn]
            owner[label] = o
            fixed_by_name[label] = merged
            for sp in splits:
                if sp["chore"] == par:
                    sp["into"] = [x for x in sp["into"] if x not in group] + [label]
        for sp in splits:
            if sp["chore"] == par and len(sp["into"]) < 2:
                splits.remove(sp)
                break

    smallest = min((c["weekly"] for c in house["chores"]), default=0)
    rows = []
    for nm in names:
        gap = load[nm] - target[nm]
        pct = (gap / target[nm] * 100) if target[nm] else 0.0
        rows.append({"name": nm, "avg_weekly_minutes": round(load[nm], 1), "target": round(target[nm], 1),
                     "gap_minutes": round(gap, 1), "gap_percent": round(pct, 1),
                     "fixed": sorted([cn for cn, o in owner.items() if o == nm]),
                     "got_a_hated_chore": sorted(cn for cn, o in owner.items() if o == nm and cn in hates[nm])})
    worst = max((abs(r["gap_minutes"]) for r in rows), default=0)
    fair = all(abs(r["gap_percent"]) <= FAIR_TOLERANCE * 100 or abs(r["gap_minutes"]) <= smallest for r in rows)
    return {
        "total_weekly_minutes": round(total, 1),
        "cycle_weeks": cycle,
        "rotating": [{"name": c["name"], "weekly": c["weekly"], "why": c["reason"]} for c in rotating],
        "split": splits,
        "fixed": [{"name": cn, "owner": owner[cn], "weekly": fixed_by_name[cn]["weekly"]} for cn in
                  sorted(owner, key=lambda x: (names.index(owner[x]), x))],
        "schedule": [{"week": i + 1, "holds": schedule[i]} for i in range(cycle)] if rotating else [],
        "people": rows,
        "fair": fair,
        "worst_gap_minutes": round(worst, 1),
        "hated_chores_assigned": sum(len(r["got_a_hated_chore"]) for r in rows),
    }


def fridge_map(house):
    f = house.get("fridge")
    if not f:
        return None
    names = [p["name"] for p in house["roommates"]]
    try:
        shelves = int(f.get("shelves", 0))
        bins = int(f.get("door_bins", 0))
    except (TypeError, ValueError, AttributeError):
        raise TreatyError("fridge needs whole numbers for shelves and door_bins")
    if shelves < 1:
        raise TreatyError("fridge needs at least 1 shelf")
    n = len(names)
    out = {"shared": [], "personal": {nm: [] for nm in names}, "note": ""}
    if shelves >= n + 1:
        out["shared"].append("Shelf 1 (top): shared staples")
        per = (shelves - 1) // n
        extra = (shelves - 1) - per * n
        s = 2
        for i, nm in enumerate(names):
            for _ in range(per):
                out["personal"][nm].append(f"Shelf {s}"); s += 1
        for _ in range(extra):
            out["shared"].append(f"Shelf {s}: shared overflow"); s += 1
    else:
        # fewer shelves than people + 1: split shelves into labeled halves, keep none shared except the door
        halves = [f"Shelf {i + 1} {side}" for i in range(shelves) for side in ("left", "right")]
        if len(halves) < n:
            out["note"] = "Not enough shelf space for everyone to have a zone: use labeled bins."
            for i, nm in enumerate(names):
                out["personal"][nm].append(f"Bin {i + 1}")
        else:
            for i, nm in enumerate(names):
                out["personal"][nm].append(halves[i])
            for h in halves[n:]:
                out["shared"].append(f"{h}: shared")
    if bins:
        out["shared"].append(f"Door bins 1-{bins}: shared condiments" if bins > 1 else "Door bin: shared condiments")
    return out


def supply_fund(house):
    amt = house.get("supplies_monthly")
    if amt is None:
        return None
    n = len(house["roommates"])
    each = math.ceil(amt * 100 / n) / 100
    return {"monthly_total": round(amt, 2), "each": each, "people": n}


def build(data):
    house = load_house(data)
    return {"home": house["home"], "roommates": [p["name"] for p in house["roommates"]],
            "chores": split_chores(house), "fridge": fridge_map(house), "supplies": supply_fund(house)}


def fmt_min(m):
    m = int(round(m))
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m} min"


def to_markdown(res):
    c = res["chores"]
    L = ["### Article I: The Chore Accord", ""]
    if c["fixed"]:
        L += ["| Chore | Owner | Per week |", "|---|---|---|"]
        L += [f"| {r['name']} | {r['owner']} | {fmt_min(r['weekly'])} |" for r in c["fixed"]]
        L.append("")
    for sp in c.get("split", []):
        L.append(f"- {sp['chore']} was split into {len(sp['into'])} shifts so nobody carries the whole thing.")
    if c.get("split"):
        L.append("")
    if c["rotating"]:
        L.append(f"**Rotating chores** (nobody gets stuck with these; the cycle is {c['cycle_weeks']} weeks):")
        L.append("")
        names = res["roommates"]
        L += ["| Week | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
        for wk in c["schedule"]:
            L.append(f"| {wk['week']} | " + " | ".join(", ".join(wk["holds"][nm]) or "-" for nm in names) + " |")
        L.append("")
        for r in c["rotating"]:
            L.append(f"- {r['name']} rotates: {r['why']}.")
        L.append("")
    L += ["**The receipts** (average per week over the cycle):", "", "| Roommate | Does | Fair share | Gap |", "|---|---|---|---|"]
    for p in c["people"]:
        L.append(f"| {p['name']} | {fmt_min(p['avg_weekly_minutes'])} | {fmt_min(p['target'])} | {p['gap_minutes']:+.0f} min |")
    L.append("")
    L.append(("Fair: every gap is within 15% or one chore." if c["fair"] else
              f"Not perfectly fair: the biggest gap is {c['worst_gap_minutes']:.0f} min a week. Trade a chore or add a rotation to close it."))
    hated = [(p["name"], h) for p in c["people"] for h in p["got_a_hated_chore"]]
    if hated:
        L.append("")
        L.append("Heads-up: " + "; ".join(f"{n} got {h}, which they can't stand" for n, h in hated) + ". Swap if anyone volunteers.")
    if res["fridge"]:
        f = res["fridge"]
        L += ["", "### Fridge map", ""]
        for nm, zones in f["personal"].items():
            L.append(f"- {nm}: {', '.join(zones)}")
        for s in f["shared"]:
            L.append(f"- {s}")
        if f["note"]:
            L.append(f"- {f['note']}")
    if res["supplies"]:
        s = res["supplies"]
        L += ["", f"**Supply fund:** ${s['monthly_total']:.2f} a month, so ${s['each']:.2f} each from {s['people']} people."]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("house", nargs="?")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args(argv)
    path = ROOT / "samples" / "house-3.json" if a.demo or not a.house else Path(a.house)
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        res = build(data)
    except FileNotFoundError:
        print(f"error: no file at {path}", file=sys.stderr); return 2
    except json.JSONDecodeError as e:
        print(f"error: {path} isn't valid JSON ({e.msg}, line {e.lineno})", file=sys.stderr); return 2
    except TreatyError as e:
        print(f"error: {e}", file=sys.stderr); return 2
    print(json.dumps(res, indent=2) if a.json else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
