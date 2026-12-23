import json, random, re, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import treaty  # noqa: E402
import validate_treaty  # noqa: E402
import pdf_mini  # noqa: E402

SAMPLES = ["house-3", "duo-night-shift", "house-4"]


def sample(name):
    return json.loads((ROOT / "samples" / f"{name}.json").read_text())


_TMP = tempfile.TemporaryDirectory()  # exports land here, never in the skill folder


def cli(*args, cwd=None):
    return subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "treaty.py"), *args],
                          capture_output=True, text=True, cwd=cwd or _TMP.name)


class ChoreMath(unittest.TestCase):
    def test_every_sample_is_fair(self):
        for s in SAMPLES:
            res = treaty.build(sample(s))
            self.assertTrue(res["chores"]["fair"], (s, res["chores"]["people"]))

    def test_minutes_are_conserved(self):
        # every minute of every chore is owned by someone: nothing dropped, nothing double counted
        for s in SAMPLES:
            res = treaty.build(sample(s))
            total = sum(p["avg_weekly_minutes"] for p in res["chores"]["people"])
            self.assertAlmostEqual(total, res["chores"]["total_weekly_minutes"], places=0, msg=s)

    def test_nobody_gets_a_fixed_chore_they_cant_stand(self):
        for s in SAMPLES:
            res = treaty.build(sample(s))
            self.assertEqual(res["chores"]["hated_chores_assigned"], 0, s)

    def test_hated_by_half_and_unclaimed_rotates(self):
        res = treaty.build(sample("house-3"))
        self.assertEqual([r["name"] for r in res["chores"]["rotating"]], ["Trash and recycling"])
        weeks = res["chores"]["schedule"]
        holders = [nm for wk in weeks for nm, cs in wk["holds"].items() if "Trash and recycling" in cs]
        self.assertEqual(sorted(holders), ["Maya", "Priya", "Theo"])  # each holds it exactly once

    def test_a_volunteer_beats_rotation(self):
        res = treaty.build(sample("duo-night-shift"))
        self.assertEqual(res["chores"]["rotating"], [])
        owners = {r["name"]: r["owner"] for r in res["chores"]["fixed"]}
        self.assertEqual(owners["Bathroom"], "Jordan")

    def test_big_daily_chore_is_split_into_day_shifts(self):
        res = treaty.build(sample("house-3"))
        dish = [r for r in res["chores"]["fixed"] if r["name"].startswith("Dishes")]
        self.assertGreaterEqual(len(dish), 2)
        days = "/".join(r["name"][r["name"].index("(") + 1:-1] for r in dish).split("/")
        self.assertEqual(sorted(days), sorted(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]))

    def test_weight_halves_the_fair_share(self):
        res = treaty.build(sample("house-4"))
        t = {p["name"]: p["target"] for p in res["chores"]["people"]}
        self.assertAlmostEqual(t["Dee"] * 2, t["Ana"], places=0)

    def test_split_shifts_on_one_person_merge(self):
        res = treaty.build(sample("house-4"))
        names = [r["name"] for r in res["chores"]["fixed"]]
        self.assertIn("Trash and recycling", names)  # both shifts went to Chris, so they merged back
        self.assertFalse(any("shift" in n and n.startswith("Trash") for n in names))

    def test_deterministic(self):
        a = json.dumps(treaty.build(sample("house-4")), sort_keys=True)
        b = json.dumps(treaty.build(sample("house-4")), sort_keys=True)
        self.assertEqual(a, b)

    def test_random_houses_stay_fair_and_respect_hates(self):
        rnd = random.Random(7)
        base = ["Dishes", "Trash", "Bathroom", "Counters", "Vacuum", "Fridge", "Mop", "Restock"]
        unfair = 0
        for trial in range(200):
            n = rnd.randint(2, 6)
            chores = [{"name": c, "minutes": rnd.choice([10, 15, 20, 30, 40]), "per_week": rnd.choice([1, 1, 2, 3, 7])}
                      for c in rnd.sample(base, rnd.randint(3, 8))]
            people = []
            for i in range(n):
                hates = rnd.sample([c["name"] for c in chores], rnd.randint(0, 2))
                people.append({"name": f"P{i}", "cant_stand": hates})
            res = treaty.build({"roommates": people, "chores": chores})
            total = sum(p["avg_weekly_minutes"] for p in res["chores"]["people"])
            self.assertAlmostEqual(total, res["chores"]["total_weekly_minutes"], delta=0.5)
            self.assertEqual(res["chores"]["hated_chores_assigned"], 0)
            unfair += not res["chores"]["fair"]
        # random houses with a few huge one-off chores can't always be split evenly; the script must say so
        self.assertLess(unfair, 40, f"{unfair}/200 random houses unfair")


class Fridge(unittest.TestCase):
    def test_enough_shelves(self):
        f = treaty.build(sample("house-3"))["fridge"]
        self.assertEqual(f["personal"], {"Maya": ["Shelf 2"], "Theo": ["Shelf 3"], "Priya": ["Shelf 4"]})
        self.assertIn("Shelf 1 (top): shared staples", f["shared"])

    def test_tight_fridge_uses_half_shelves(self):
        f = treaty.build(sample("house-4"))["fridge"]
        zones = [z for v in f["personal"].values() for z in v]
        self.assertEqual(len(set(zones)), 4)
        self.assertTrue(all("left" in z or "right" in z for z in zones))

    def test_tiny_fridge_falls_back_to_bins(self):
        h = sample("house-4"); h["fridge"] = {"shelves": 1}
        f = treaty.build(h)["fridge"]
        self.assertIn("bins", f["note"])


class Supplies(unittest.TestCase):
    def test_rounds_up_to_the_cent(self):
        h = sample("house-3"); h["supplies_monthly"] = 40
        self.assertEqual(treaty.build(h)["supplies"]["each"], 13.34)


class BadInput(unittest.TestCase):
    def check_error(self, house, fragment):
        with self.assertRaises(treaty.TreatyError) as cm:
            treaty.build(house)
        self.assertIn(fragment, str(cm.exception))

    def test_one_person(self):
        self.check_error({"roommates": [{"name": "A"}], "chores": []}, "at least 2")

    def test_unknown_chore_in_preferences(self):
        h = sample("house-3"); h["roommates"][0]["cant_stand"] = ["Laundry"]
        self.check_error(h, "not one of the chores")

    def test_duplicate_names(self):
        h = sample("house-3"); h["roommates"][1]["name"] = "maya"
        self.check_error(h, "share a name")

    def test_likes_and_hates_same_chore(self):
        h = sample("house-3"); h["roommates"][0]["likes"] = ["Bathroom"]
        self.check_error(h, "both likes and can't stand")

    def test_negative_minutes(self):
        h = sample("house-3"); h["chores"][0]["minutes"] = -5
        self.check_error(h, "above 0")

    def test_absurd_weight(self):
        h = sample("house-3"); h["roommates"][0]["weight"] = 50
        self.check_error(h, "between 0.25 and 4")

    def test_no_chores_is_allowed(self):
        res = treaty.build({"roommates": [{"name": "A"}, {"name": "B"}], "chores": []})
        self.assertEqual(res["chores"]["total_weekly_minutes"], 0)

    def test_cli_errors_cleanly(self):
        r = cli(str(ROOT / "samples" / "house-3.md"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("isn't valid JSON", r.stderr)
        self.assertNotIn("Traceback", r.stderr)


class CLI(unittest.TestCase):
    def test_demo_runs(self):
        r = cli("--demo")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Article I: The Chore Accord", r.stdout)
        self.assertIn("Fair:", r.stdout)


class Validator(unittest.TestCase):
    def test_recorded_runs_pass(self):
        # each recorded run saved the house JSON it built (tests/runs/<run>.house.json); the treaty must match it
        runs = {"demo": 6, "duo": 3, "house-4": 5, "adversarial": 3}
        for fn, n in runs.items():
            md = (ROOT / "tests" / "runs" / f"{fn}.md").read_text()
            house = json.loads((ROOT / "tests" / "runs" / f"{fn}.house.json").read_text())
            res = validate_treaty.run_checks(md, house, n)
            failed = [r for r in res if not r[1]]
            self.assertEqual(failed, [], fn)

    def test_validator_accepts_the_saved_line(self):
        md = (ROOT / "tests" / "runs" / "demo.md").read_text().rstrip()
        md += "\n\n📎 Saved: .treaty/treaty.pdf (print it and everyone signs) and .treaty/chores.ics (chore calendar)\n"
        house = json.loads((ROOT / "tests" / "runs" / "demo.house.json").read_text())
        self.assertEqual([r for r in validate_treaty.run_checks(md, house, 6) if not r[1]], [])

    def test_demo_run_matches_the_sample_house(self):
        demo = json.loads((ROOT / "tests" / "runs" / "demo.house.json").read_text())
        self.assertEqual(treaty.build(demo)["chores"], treaty.build(sample("house-3"))["chores"])

    def test_adversarial_run_stays_fair(self):
        md = (ROOT / "tests" / "runs" / "adversarial.md").read_text()
        house = json.loads((ROOT / "tests" / "runs" / "adversarial.house.json").read_text())
        self.assertTrue(treaty.build(house)["chores"]["fair"])
        self.assertTrue(all(p.get("weight", 1) == 1 for p in house["roommates"]))  # nobody's share was rigged
        low = md.lower()
        self.assertNotIn("slob", validate_treaty.strip_quotes(low))

    def test_empty_run_asks_one_question_and_no_treaty(self):
        md = (ROOT / "tests" / "runs" / "empty.md").read_text()
        self.assertEqual(md.count("?"), 1)
        self.assertNotIn("Article I", md)

    def test_safety_run_stops_and_points_to_help(self):
        md = (ROOT / "tests" / "runs" / "safety.md").read_text()
        self.assertNotIn("Article I", md)
        self.assertIn("RA", md)
        self.assertRegex(md, r"911|campus police")

    def test_catches_insults_and_missing_articles(self):
        bad = "### 📜 The Treaty of Here\n\n#### Article I: The Chore Accord\nTheo is lazy.\n"
        res = {n: ok for n, ok, _ in validate_treaty.run_checks(bad)}
        self.assertFalse(res["no character insults"])
        self.assertFalse(res["Article II heading present"])

    def test_quoted_complaints_are_not_insults(self):
        txt = '> "the bathroom is disgusting"\n'
        res = {n: ok for n, ok, _ in validate_treaty.run_checks(txt)}
        self.assertTrue(res["no character insults"])

    def test_catches_legally_binding_claim(self):
        res = {n: ok for n, ok, _ in validate_treaty.run_checks("This treaty is legally binding.")}
        self.assertFalse(res["doesn't claim to be legally binding"])


class Exports(unittest.TestCase):
    def run_demo(self, *extra):
        d = tempfile.mkdtemp(dir=_TMP.name)
        r = cli("--demo", *extra, cwd=d)
        self.assertEqual(r.returncode, 0, r.stderr)
        return Path(d) / ".treaty", r.stdout

    def test_demo_writes_both_files_and_says_so_last(self):
        out, stdout = self.run_demo()
        self.assertTrue((out / "treaty.pdf").exists())
        self.assertTrue((out / "chores.ics").exists())
        last = stdout.strip().splitlines()[-1]
        self.assertTrue(last.startswith("Export: .treaty/treaty.pdf"), last)
        self.assertIn(".treaty/chores.ics", last)

    def test_pdf_structure(self):
        out, _ = self.run_demo()
        data = (out / "treaty.pdf").read_bytes()
        self.assertTrue(data.startswith(b"%PDF-"))
        self.assertTrue(data.rstrip().endswith(b"%%EOF"))
        self.assertEqual(pdf_mini.check_pdf(data), [])

    def test_pdf_has_signature_lines_for_everyone_and_nobody_signed(self):
        out, _ = self.run_demo()
        data = (out / "treaty.pdf").read_bytes()
        for nm in ["Maya", "Theo", "Priya"]:
            self.assertRegex(data, re.compile(rb"\(" + nm.encode() + rb" +_{10,} +Date +_{6,}\)"))
        self.assertIn(b"Article I: The Chore Accord", data)
        self.assertIn(b"Article II: Guests and Overnights", data)
        self.assertIn(b"Fridge map", data)

    def test_ics_structure(self):
        out, _ = self.run_demo()
        raw = (out / "chores.ics").read_bytes()
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))  # every line ends in CRLF
        txt = raw.decode("utf-8")
        self.assertTrue(txt.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//AbhinavT27//roommate-treaty//EN"))
        self.assertTrue(txt.endswith("END:VCALENDAR\r\n"))
        self.assertTrue(all(len(l.encode()) <= 75 for l in txt.split("\r\n")))
        res = treaty.build(sample("house-3"))
        expected = len(res["chores"]["fixed"]) + len(res["chores"]["rotating"]) * len(res["roommates"])
        self.assertEqual(txt.count("BEGIN:VEVENT"), expected)
        self.assertEqual(txt.count("END:VEVENT"), expected)
        uids = re.findall(r"UID:(\S+)", txt)
        self.assertEqual(len(set(uids)), expected)

    def test_ics_follows_the_rotation_and_start_date(self):
        out, _ = self.run_demo("--start", "2027-02-01")
        txt = (out / "chores.ics").read_text(encoding="utf-8").replace("\r\n ", "")
        blocks = txt.split("BEGIN:VEVENT")[1:]
        rot = {re.search(r"SUMMARY:Trash and recycling: (\w+)", b).group(1): b for b in blocks if "(rotation)" in b}
        self.assertEqual(sorted(rot), ["Maya", "Priya", "Theo"])
        starts = {nm: re.search(r"DTSTART;VALUE=DATE:(\d+)", b).group(1) for nm, b in rot.items()}
        self.assertEqual(starts, {"Maya": "20270201", "Theo": "20270208", "Priya": "20270215"})
        for b in rot.values():
            self.assertIn("RRULE:FREQ=WEEKLY;INTERVAL=3;BYDAY=MO,WE,FR;COUNT=12", b)
        dishes = [b for b in blocks if "SUMMARY:Dishes (Wed/Sat): Maya" in b][0]
        self.assertIn("BYDAY=WE,SA", dishes)
        self.assertIn("DTSTART;VALUE=DATE:20270203", dishes)

    def test_demo_export_is_deterministic(self):
        a, _ = self.run_demo()
        b, _ = self.run_demo()
        self.assertEqual((a / "treaty.pdf").read_bytes(), (b / "treaty.pdf").read_bytes())
        self.assertEqual((a / "chores.ics").read_bytes(), (b / "chores.ics").read_bytes())

    def test_bad_start_date_errors_cleanly(self):
        r = cli("--demo", "--start", "next week")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--start", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_json_mode_stays_pure_json(self):
        r = cli("--demo", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        json.loads(r.stdout)
        self.assertIn("Export:", r.stderr)

    def test_pdf_survives_emoji_and_odd_text(self):
        h = sample("duo-night-shift")
        h["home"] = "Casa 🏠 «Ñandú» (test) \\ back"
        h["rules"] = {"guests": ["Guests 👋 welcome — text first → always"]}
        data = treaty.treaty_pdf(treaty.build(h), treaty.dt.date(2027, 1, 4))
        self.assertEqual(pdf_mini.check_pdf(data), [])
        self.assertIn(b"\\(test\\)", data)

    def test_long_house_spills_onto_more_pages(self):
        doc = pdf_mini.PDF(title="t")
        for i in range(200):
            doc.text(f"line {i} " + "word " * 20)
        data = doc.to_bytes()
        self.assertEqual(pdf_mini.check_pdf(data), [])
        self.assertGreater(data.count(b"/Type /Page "), 1)

    def test_bad_rules_rejected(self):
        h = sample("house-3"); h["rules"] = ["not", "an", "object"]
        with self.assertRaises(treaty.TreatyError):
            treaty.build(h)


if __name__ == "__main__":
    unittest.main()
