#!/usr/bin/env python3
"""Build assets/demo.gif and assets/demo-final-frame.png from the real demo run.

Frames come from samples/house-3.md (the complaints), scripts/treaty.py on samples/house-3.json
(the chore split and receipts) and tests/runs/demo.md (the grievance table and signatures). Needs Pillow.
"""
import json
import re
import sys
import textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import treaty  # noqa: E402

W, H, PAD = 900, 560, 26
BG, INK, HEAD, ACC, RED, MUTED = (250, 244, 228), (40, 34, 28), (38, 52, 84), (40, 120, 76), (176, 64, 52), (120, 110, 96)
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SERIF_B = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
f, fb, fh, fs = (ImageFont.truetype(SANS, 17), ImageFont.truetype(BOLD, 17),
                 ImageFont.truetype(SERIF_B, 24), ImageFont.truetype(SANS, 14))
PILL = "Roommate Treaty  |  complaints in, signable constitution out"


def frame(title, lines, foot="Made-up sample house. Real run of the skill."):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 46], fill=HEAD)
    d.text((PAD, 12), PILL, font=fb, fill=(255, 255, 255))
    d.text((PAD, 62), title, font=fh, fill=HEAD)
    d.line([PAD, 98, W - PAD, 98], fill=(200, 185, 150), width=2)
    y = 112
    for color, bold, text in lines:
        for i, part in enumerate(textwrap.wrap(text, 80) or [""]):
            d.text((PAD, y), part, font=fb if bold and i == 0 else f, fill=color)
            y += 23
        y += 5
    d.text((PAD, H - 28), foot, font=fs, fill=MUTED)
    return im


def main():
    sample = (ROOT / "samples" / "house-3.md").read_text()
    quotes = re.findall(r"- \*\*(\w+):\*\* \"(.+?)\"", sample)
    res = treaty.build(json.loads((ROOT / "samples" / "house-3.json").read_text()))
    run = (ROOT / "tests" / "runs" / "demo.md").read_text()
    griev = re.search(r"🧾 Grievances addressed(.*?)####", run, re.S).group(1)
    rows = [l.split("|")[1:3] for l in griev.splitlines() if l.startswith("|") and "---" not in l][1:]

    frames, dur = [], []
    complaint_lines = []
    for who, q in quotes:
        complaint_lines.append((RED, True, f"{who}:"))
        complaint_lines.append((INK, False, f"\"{q}\""))
    frames.append(frame("The complaints", complaint_lines)); dur.append(5200)

    c = res["chores"]
    split = [(INK, False, f"{r['name']}  →  {r['owner']}  ({treaty.fmt_min(r['weekly'])}/wk)") for r in c["fixed"]]
    split += [(ACC, False, f"{r['name']} rotates weekly: {r['why']}") for r in c["rotating"]]
    frames.append(frame("Article I: The Chore Accord", split)); dur.append(4200)

    receipts = [(INK, True, "The receipts (minutes per week, averaged over the cycle)")]
    receipts += [(INK, False, f"{p['name']:<6} does {treaty.fmt_min(p['avg_weekly_minutes']):>7}   fair share {treaty.fmt_min(p['target'])}   gap {p['gap_minutes']:+.0f} min")
                 for p in c["people"]]
    receipts.append((ACC, True, "Fair: every gap is within 15% or one chore." if c["fair"] else "Not fair yet."))
    fr = res["fridge"]
    receipts.append((INK, True, "Fridge map"))
    receipts += [(INK, False, f"{nm}: {', '.join(z)}") for nm, z in fr["personal"].items()]
    receipts += [(INK, False, s) for s in fr["shared"]]
    frames.append(frame("The math, not vibes", receipts)); dur.append(4800)

    g = [(INK, False, f"{a.strip()}  →  {b.strip()}") for a, b in rows[:7]]
    frames.append(frame("Every complaint, mapped to a rule", g)); dur.append(6000)

    names = res["roommates"]
    sig = [(INK, False, "We, the undersigned, would like our sink, our oat milk and our sleep back.")]
    sig += [(INK, False, "")] + [(HEAD, True, f"{n}  ______________________   Date ________") for n in names]
    sig += [(INK, False, ""), (MUTED, False, "A house agreement, not a legal contract. It doesn't change your lease.")]
    last = frame("📜 The Treaty of the 3-Bedroom".replace("📜 ", ""), sig)
    frames.append(last); dur.append(5000)

    out = ROOT / "assets" / "demo.gif"
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=dur, loop=0, optimize=True)
    frames[2].save(ROOT / "assets" / "demo-final-frame.png")
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
