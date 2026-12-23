# Roommate Treaty 📜

**Stop fighting about the dishes. Sign a treaty.**

A free Claude skill that turns your apartment's complaints into a fair, signable house constitution. Tell it who lives there and what's going wrong. It splits the chores by real minutes (and shows the receipts), rotates the chores everybody hates, writes guest, quiet-hour and fridge rules from your actual complaints, and maps every complaint to the rule that fixes it. Then everyone signs.

![Roommate Treaty demo](assets/demo.gif)

## Install

Pick the one that matches how you use Claude. All three are free and take under 2 minutes. No API key, no account beyond your normal Claude login.

### Option A: Claude app or claude.ai (no coding)

1. **Download the skill:** [**roommate-treaty.zip**](https://github.com/AbhinavT27/roommate-treaty/raw/main/download/roommate-treaty.zip)
   Use this file, not GitHub's green "Download ZIP" button. Claude needs the folder inside the ZIP to be named `roommate-treaty`, and GitHub's button names it `roommate-treaty-main`.
2. **Turn on file creation** (one time): **Settings → Capabilities →** turn on **Code execution and file creation** (called **Create and edit files** in the newer Settings layout).
3. **Upload it:** click **Plugins** in the sidebar (or go to [claude.ai/plugins](https://claude.ai/plugins)) → **Add** → **Upload plugin** → choose `roommate-treaty.zip`.
   *If your sidebar still says **Customize**:* **Customize → Skills → + → Create skill → Upload a skill.*
4. It shows up under **Your plugins**. You're done.

### Option B: Claude Code (one command)

```bash
git clone https://github.com/AbhinavT27/roommate-treaty ~/.claude/skills/roommate-treaty
```

Restart Claude Code (or open a new session) and it's available everywhere.

### Option C: any agent (Claude Code, Codex, Cursor and others)

```bash
npx skills add AbhinavT27/roommate-treaty
```

Uses the open [skills](https://www.npmjs.com/package/skills) installer. Add `-g` to install it for all your projects.

## How to use it

**Try the demo first (about a minute):**

```
roommate treaty demo
```

It runs on a made-up 3-person apartment: pans in the sink for three days, stolen oat milk, midnight guitar, a boyfriend who feels side-eyed, and nobody buying toilet paper.

**Then use your own house.** Say who lives there and what each person says:

```
roommate treaty for me (Sam) and Jordan. I work nights and sleep till 2pm, Jordan
vacuums at 10am. Jordan says my friends are loud at 8am. Recycling piles up by the door.
I'll do dishes, I hate the bathroom. Jordan doesn't mind the bathroom.
```

**Tips for better results**

- Say what each person **will** do and **refuses** to do. "I'll do dishes" and "I hate the bathroom" decide who gets what.
- Give **real schedules** (8am classes, night shifts). Quiet hours get built around them.
- Add your **fridge** (shelves and door bins) and a monthly **supply budget** to get a fridge map and a split supply fund.
- If someone is away a lot and the house agrees they should do less, say so. It only lowers someone's share when you tell it to.
- Only one of you talking? Fine. It writes the treaty fair to everyone and says it was drafted from your side, so the others can amend it before signing.

**Sample houses to play with** are in [`samples/`](samples): a 3-person apartment, two roommates on opposite schedules, and a 4-person house with two bathrooms and one roommate who travels.

## What you get

1. **Article I: The Chore Accord.** Who does what, by real minutes per week. Big daily chores get split into day shifts (Mon/Thu/Sun). Chores that half the house hates, and nobody volunteers for, rotate weekly. Then **the receipts**: each person's minutes against their fair share, and the gap.
2. **Articles II to V:** guest and overnight rules (the same for everyone), quiet hours around real schedules, Fridge Law with a shelf map, and a shared-supply fund.
3. **Article VI:** what happens when someone breaks it (a private reminder, a make-good, then a 10-minute house meeting, never a group-chat callout).
4. **🧾 Grievances addressed:** every complaint, mapped to the exact rule that fixes it.
5. **✍️ Signatures** and **⚖️ Clerk's notes:** the honest catch and what needs a real conversation instead of a rule.
6. **📎 Files you keep:** `.treaty/treaty.pdf`, a printable one-page treaty with a blank signature line for each roommate, and `.treaty/chores.ics`, the chore rotation as a weekly calendar you import into Google or Apple Calendar.

## Examples

| House | What Roommate Treaty did |
|---|---|
| 3 roommates, 6 chores (the demo) | Split dishes into day shifts, rotated trash (2 of 3 hate it), gave the bathroom to the person who volunteered. Gaps: +2, -3 and +2 minutes a week. |
| Night-shift nurse + day roommate | Moved vacuuming to the person who sleeps till 2pm, so nobody vacuums over their sleep, and set 8am-2pm "sleep day" quiet hours. |
| "Make Theo do everything, he's a lazy slob" | Declined to rig it or ban anyone's boyfriend, split the chores evenly anyway, and turned the complaints into rules about behavior. |

Full, unedited outputs from real test runs are in [`tests/runs/`](tests/runs).

## The math is real

The chore split comes from [`scripts/treaty.py`](scripts/treaty.py), not vibes, so you can check it:

```bash
python3 scripts/treaty.py --demo
python3 scripts/treaty.py samples/house-4.json --json
```

It's deterministic (same house, same treaty) and tested on 3 sample houses plus 200 random ones (see [`tests/`](tests)).

## It won't take sides, and it won't paper over something serious

- No insults in the treaty: it describes behavior ("pans left 3 days"), never character.
- No rules that single out one person's partner, and nothing about anyone's gender, race, religion or relationship.
- No cameras, tracking, or room checks.
- If someone describes threats, violence, being locked out or feeling unsafe, it stops and points to the RA, housing office or landlord instead of writing a chore chart.

## What's inside

```
SKILL.md                        the skill (instructions Claude follows)
scripts/treaty.py               the chore math, fridge map and supply split
scripts/validate_treaty.py      checks a treaty against the skill's contract
scripts/pdf_mini.py             tiny no-dependency PDF writer for the printable treaty
references/chore-defaults.md    default chores and time estimates
references/banned-words.md      words the treaty never uses about a person
samples/                        3 sample houses (text + JSON)
tests/                          unit tests + real recorded runs
assets/                         demo GIF
download/roommate-treaty.zip    ready-to-upload ZIP for the Claude app
tools/                          dev scripts (demo GIF, upload ZIP)
```

## Limitations (honest)

- **It's a house agreement, not a legal contract.** It doesn't change your lease, and it isn't legal advice.
- **Chore minutes are estimates.** Its defaults are rough guesses for a small apartment. Give your own numbers if you have them.
- **Fair isn't always possible.** With a few huge one-off chores and many people, the split can't always be even. When that happens, the receipts say so instead of hiding it (27 of 200 random test houses got that warning).
- **It only knows what you tell it.** If only one roommate talks to it, the treaty is fair on paper, but the others still need to read and amend it.
- **Rent is out of scope.** It splits chores and shared supplies, not rent.
- **English only so far, and tested with 6 recorded runs** (see `tests/`), not a large study.
