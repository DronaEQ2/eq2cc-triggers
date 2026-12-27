"""python tests/test_library.py"""
import base64, copy, importlib.util, json, os, pathlib, re, subprocess, sys, tempfile, unittest, zlib
HERE = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("library", HERE / "tools/library.py"); L = importlib.util.module_from_spec(spec); sys.dont_write_bytecode = True; spec.loader.exec_module(L)
Z = "Pit [Heroic]"

def cue(text="Duck!"): return {"kind": "cue", "cue": {"kind": "message", "text": text}}
def trig(text="Duck!", words="Duck", **k): return {"id": 0, "when": cue(text), "place": {"in": "boss", "boss": "Grak", "zones": [Z]}, "on": True, "words": words, "voice": "", "show": True, "say": True, "timer": False, "sound": "", "colour": 0,
    "early": False, "early_secs": 3, "early_words": "", "finish": False, "anybody": False, "whom": {"who": "anybody"}, "play": {"as": "any"}, "note": "", **k}
def got(t, secs=None, **k): return {"t": t, "secs": secs, "pattern": "", "zone": "", "timer": None, **k}
def squeeze(raw): c = zlib.compressobj(9, zlib.DEFLATED, -15); return L.MARK + base64.b64encode(c.compress(raw) + c.flush()).decode()
def text(*l, by="Rowan"): return squeeze(json.dumps({"eq2triggers": 1, "triggers": list(l), "by": by}, ensure_ascii=False).encode())
def one(t): return L.unpack(text(got(t)))[2][0]


class Reading(unittest.TestCase):
    def test_what_eq2cc_sends(self):
        _, nick, l = L.unpack("Hello!\n\n" + text(got(trig(timer=True), [6, 7])) + " Thanks a lot")
        self.assertEqual((nick, l), ("Rowan", [{"t": {"when": cue(), "place": {"in": "boss", "boss": "Grak", "zones": [Z]}, "words": "Duck", "timer": True}, "secs": [6, 7]}]))
    def test_no_text_and_damaged_ones(self):
        self.assertIsNone(L.unpack("just a question")); self.assertIsNone(L.unpack(None)); whole = text(*[got(trig(str(i))) for i in range(9)])
        for bad in (whole[:-20], L.MARK + "abcd", squeeze(b"hello"), squeeze(b"[]"), squeeze(b'{"eq2triggers":2,"triggers":[]}'), text(), squeeze(b"[" * 100_000), text(*[got(trig(str(i))) for i in range(101)])):
            with self.assertRaises(L.Bad): L.unpack(bad)
    def test_a_text_that_unpacks_to_gigabytes(self):
        c = zlib.compressobj(9, zlib.DEFLATED, -15); b = b"".join(c.compress(b" " * (1 << 20)) for _ in range(200)) + c.flush()
        with self.assertRaises(L.Bad): L.unpack(L.MARK + base64.b64encode(b).decode())
    def test_what_cannot_be_used(self):
        for t in (5, {}, trig(words=""), trig(words="\x07"), trig(show="yes"), trig(secs=[5, 1]), trig(secs=[1, 9999]), trig(secs=[True, 5]), trig(place={"in": "nowhere"}), trig(place={"in": "class", "class": "gnome"}), trig(place={"in": "boss", "boss": "Grak", "zones": []}),
                  trig("x" * 1001), trig("a\u202eb"), trig("a\u200bb"), trig(when={"kind": "shield"}), trig(when={"kind": "hand", "text": "x"}), trig(when={"kind": "line", "text": "(a", "regex": True}), trig(when={"kind": "line", "text": "(?=a)b", "regex": True}), trig(whom={"who": "king"}), trig(when=["cue"])):
            self.assertIsInstance(one(t), str, t)
    def test_only_what_is_known_comes_through(self):
        t = one(trig(sound="C:\\evil.wav", colour=99, whom={"who": "one", "name": "Bob"}, extra="x", learned={"a": 1}, voice="a\nb", early_words="not used"))["t"]
        self.assertEqual(set(t), {"when", "place", "words", "voice"}); self.assertEqual(t["voice"], "ab"); self.assertNotIn("Bob", json.dumps(t))
        self.assertEqual(one(trig(when={"kind": "ability", "name": "Slam", "by": "Bob"}))["t"]["when"]["by"], "")


class Adding(unittest.TestCase):
    def put(self, lib, t, who, issue, secs=None, nick="Rowan"): r = L.record_of(got(t, secs)); return L.put(lib, r, nick, who, issue, "2026-12-26")[0]
    def test_new_the_same_and_other_words(self):
        lib = []; self.assertEqual(self.put(lib, trig(), {1}, 1), "new"); self.assertEqual(self.put(lib, trig(), {2}, 2, nick="Tessaly"), "confirms"); self.assertEqual((len(lib), lib[0]["people"], lib[0]["issues"], lib[0]["by"]), (1, 2, [1, 2], "Rowan"))
        self.assertEqual(self.put(lib, trig(), {2, 3}, 3), "nothing"); self.assertEqual(lib[0]["people"], 2, "nobody counts twice"); self.assertEqual(self.put(lib, trig(), {2, 3}, 3, [5, 6]), "nothing", "also not with another time")
        self.assertEqual(self.put(lib, trig(words="Get down"), {4}, 4), "words"); self.assertEqual(len(lib), 2); self.assertEqual(self.put(lib, trig(), {5}, 5, [5, 6]), "confirms"); self.assertEqual(len(lib), 3, "another time stands for itself, eq2cc puts them together")
        self.assertEqual(self.put(lib, trig(place={"in": "boss", "boss": "Grak", "zones": ["Pit [Solo]"]}), {6}, 6), "new")
    def test_only_whoever_wrote_it_can_change_it(self):
        lib = []; self.put(lib, trig(), {1}, 1); self.assertEqual(self.put(lib, trig(words="Quack"), {9}, 9, nick="Rowan"), "words", "a nickname proves nothing"); self.assertEqual(lib[0]["t"]["words"], "Duck")
        self.assertEqual(self.put(lib, trig(words="Down"), {1, 8}, 8), "again"); self.assertEqual((lib[0]["t"]["words"], lib[0]["issues"], len(lib)), ("Down", [1, 8], 2))
        self.put(lib, trig(words="Down"), {7}, 7); self.assertEqual(self.put(lib, trig(words="Low"), {1, 8}, 8), "words", "others agreed to these words"); self.assertEqual(lib[0]["t"]["words"], "Down")
        lib = [{"t": L.trigger_of(trig()), "at": "2026-12-01"}]; self.assertEqual(self.put(copy.deepcopy(lib), trig(words="x1"), {3}, 3), "words"); self.assertEqual(self.put(lib, trig(words="x1"), {0, 3}, 3), "again", "what was there at first is the owner's")
        lib = [{"t": L.trigger_of(trig()), "at": "2026-12-01"}]; self.put(lib, trig(), {3}, 3); self.assertEqual((self.put(lib, trig(), {0, 4}, 4), lib[0]["people"]), ("name", 2), "and stays so when others confirm it")


    def test_a_nickname_later(self):
        lib = []; self.put(lib, trig(), {1}, 1, nick=""); self.assertNotIn("by", lib[0]); self.assertEqual(self.put(lib, trig(), {5}, 5, nick="Marrow"), "confirms"); self.assertEqual(self.put(lib, trig(), {5, 6}, 6, nick="Marrow"), "nothing"); self.assertNotIn("by", lib[0], "only who sent it first")
        self.assertEqual(self.put(lib, trig(), {1, 7}, 7, nick="Rowan"), "name"); self.assertEqual((lib[0]["by"], lib[0]["people"], len(lib)), ("Rowan", 2, 1)); self.assertEqual(self.put(lib, trig(), {1, 7}, 7, nick="Rowan"), "nothing"); self.assertEqual(self.put(lib, trig(), {1, 7}, 7, nick=""), "nothing"); self.assertEqual(lib[0]["by"], "Rowan", "an empty one takes nothing away")


class Showing(unittest.TestCase):
    def show(self, *l, by="Rowan", lib=(), mine={1}): c, n, g = L.unpack(text(*l, by=by)); return L.report(list(lib), c, n, g, mine, 1, "2026-12-26")
    def test_everything_that_a_player_would_see_is_in_it(self):
        s = self.show(got(trig("leap at \x01!", "Move away", voice="Run", note="Behind the pillar", timer=True, early=True, early_words="Now", sound="Chord", whom={"who": "me"}), [6, 6]))
        for x in ("### 1 trigger from `Rowan`", "**1. New** · `Grak` in `Pit [Heroic]`", "`leap at [somebody]!`", "shows `Move away`", "says `Run`", "a bar of 6 s", "3 s before the end `Now`", "the sound Chord", "only if it is about you", "`Behind the pillar`", "`add` puts it in"): self.assertIn(x, s)
    def test_words_of_strangers_do_nothing(self):
        s = self.show(got(trig("a `b` ![x](http://e.com/p.png) @you", "`@DronaEQ2` #1", note="<img src=x> | `")), by="`@all`"); outside = "".join(s.split("`")[::2])
        for x in ("@", "http", "<img", "![", "#1"): self.assertNotIn(x, outside)
        self.assertIn("It has an address in it", s)
    def test_names_are_pointed_out(self):
        name = lambda **k: [x for x in L.careful(one(trig(**k))) if "name of a player" in x]
        for k in ({"words": "Marrow, taunt"}, {"words": "Heal Marrow"}, {"words": "Duck", "note": "Ask Marrow about it."}): self.assertTrue(name(**k) and "Marrow" in name(**k)[0], k)
        for k in ({"words": "Duck"}, {"words": "Tank, taunt"}, {"words": "Get out. Now"}, {"words": "Away from Grak"}): self.assertEqual(name(**k), [], k)
        self.assertEqual(L.careful(one(trig(words="After Slam")), L.heard_in([one(trig(when={"kind": "ability", "name": "Prime Slam"}))])), [], "the game says so elsewhere")
        self.assertTrue(L.careful(one(trig(when={"kind": "line", "text": ".*", "regex": True}))))
    def test_a_nickname_of_somebody_else(self):
        lib = [{"t": L.trigger_of(trig("Jump!", "Jump")), "by": "Rowan", "at": "2026-12-01", "issues": [77]}]
        self.assertIn("from another account", self.show(got(trig()), lib=lib)); self.assertNotIn("from another account", self.show(got(trig()), lib=lib, mine={1, 77}))
    def test_a_bad_one_does_not_hide_the_rest(self):
        s = self.show(got(trig(when={"kind": "shield"})), got(trig())); self.assertIn("**1. Cannot be used**", s); self.assertIn("**2. New**", s); self.assertIn("puts it in", s)
        self.assertIn("all that can be used", self.show(got(trig(when={"kind": "shield"})), got(trig()), got(trig("Jump!", "Jump")))); self.assertIn("all of them", self.show(got(trig()), got(trig("Jump!", "Jump"))))


class Page(unittest.TestCase):
    """TRIGGERS.md, the library as a page to read."""
    def page(self, *l, **k): return L.page({"triggers": [{**L.record_of(g), "by": "Rowan", **k} for g in l]})
    def test_every_trigger_is_in_its_place(self):
        p = self.page(got(trig(timer=True), [6, 7]), got(trig("Boo!", "Boo", place={"in": "general"})), got(trig(words="Ward", place={"in": "class", "class": "mystic"}, when={"kind": "buff", "spell": "Ward"}, whom={"who": "me"})), got(trig("Out!", "Out", place={"in": "zone", "zone": "Attic"})), got(trig("Both", "Both", place={"in": "boss", "boss": "Ann", "zones": [Z, "Cellar"]})), people=3)
        self.assertEqual([l for l in p.split("\n") if l.startswith("#")], ["# All triggers", "## Any boss", "## Classes", "### Mystic", "## Zones", "### Attic", "### Cellar", "### Pit [Heroic]"])
        for x in ("**5 triggers**, from 1 player.", "| Grak | “Duck!” | **Duck**<br>text, voice, bar | 6 to 7 s | Rowan<br>and 2 more |", "| the buff Ward on you |", "| The whole zone | “Out!” |", "[Pit [Heroic]](#pit-heroic) 2"): self.assertIn(x, p)
        self.assertEqual(p.count("**Both**"), 2, "in both of its zones"); self.assertLess(p.index("**Both**<br>", p.index("### Pit")), p.index("**Duck**"), "bosses by name"); self.assertIn("**0 triggers**", self.page())
    def test_patterns_in_plain_words(self):
        for a, b in ((r"^Readied Up!$", "Readied Up!"), (r"to the group\.$", "to the group."), (r"costs 5\$", "costs 5$"), (r"a.b", None), (r"(a|b)", None), (r"\d+ left", None), (r"a\\", "a\\")): self.assertEqual(L.simple(a), b, a)
    def test_words_of_strangers_do_nothing(self):
        bad = ["a | b", "a \\| b", "[x](http://e.com)", "www.e.com", "@somebody", "<img src=x>", "`x` *y*", "**x", "&#64;ann", "#1", "a_b_c", "~~x~~", ":smile:", "http://e.com", "x\\", "-->", "a\u2028b"]
        for x in bad:
            v = L.show(x); self.assertTrue(v.startswith(("`", "<code>")), x); inner = re.sub(r"^(?:`|<code>)|(?:`|</code>)$", "", v); self.assertNotIn("|", inner); self.assertNotIn("`", inner)
            p = self.page(got(trig(x, x[:40], voice="v" + x, place={"in": "boss", "boss": x, "zones": [x]}, note=x)), by=x[:24]); row = [l for l in p.split("\n") if l.startswith("| ")][-1]
            self.assertEqual(len(re.findall(r"\|", row)), 6, row)
        for x in ("Khor Boldir: Corrupted Burrow [Heroic]", "Tray'Vix Prime", "Élan, d'Ór!", "Wait... now?"): self.assertEqual(L.show(x), x)
    def test_links_lead_to_different_places(self):
        p = self.page(*[got(trig(z, place={"in": "zone", "zone": z})) for z in ("Pit [Solo]", "Pit Solo", "Classes", "All triggers")]); links = re.findall(r"\]\(#([^)]*)\)", p); self.assertEqual(sorted(links), ["all-triggers-1", "classes", "pit-solo", "pit-solo-1"])


class Github(unittest.TestCase):
    """The whole way, with a pretended GitHub and a real git."""
    def setUp(self):
        self.d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); d = pathlib.Path(self.d.name); g = lambda *a: subprocess.run(["git", *a], check=True, capture_output=True, text=True, encoding="utf8"); self.g = g; self.was = os.getcwd(); os.environ["GITHUB_REPOSITORY"] = "Owner/lib"
        g("init", "-q", "--bare", "-b", "master", str(d / "remote")); g("clone", "-q", str(d / "remote"), str(d / "work")); os.chdir(d / "work"); g("checkout", "-q", "-B", "master"); self.d2 = d
        for a in ("me", "other"): g("config", "user.name", "x"); g("config", "user.email", "x@example.com")
        pathlib.Path("library.json").write_text(L.written({"eq2triggers": 1, "name": "Test", "triggers": []}), "utf8", newline="\n"); g("add", "."); g("commit", "-q", "-m", "x"); g("push", "-q", "origin", "master")
        self.comments, self.issues, self.closed = {}, {}, []; self.keep = L.api; L.api = self.api
    def tearDown(self): L.api = self.keep; os.chdir(self.was); self.d.cleanup()
    def api(self, how, path, data=None):
        p, _, q = path.partition("?"); part = p.split("/")
        if how == "POST": self.comments.setdefault(int(part[2]), []).append({"user": {"login": L.BOT}, "body": data["body"]}); return {}
        if how == "PATCH": self.closed.append(int(part[2])); return {}
        if p == "/issues": who = q.split("creator=")[1].split("&")[0]; return [{"number": n} for n, i in self.issues.items() if i["user"]["login"] == who]
        return self.comments.get(int(part[2]), [])
    def send(self, n, body, who="ann", title="Triggers: Pit (1)", action="opened"):
        self.issues[n] = {"number": n, "title": title, "body": body, "user": {"login": who}, "state": "open"}; return L.look({"action": action, "issue": self.issues[n]})
    def say(self, n, body, how="OWNER"): return L.add({"issue": self.issues[n], "comment": {"body": body, "author_association": how}, "repository": {"default_branch": "master"}})
    def there(self): return json.loads(self.g("--git-dir", str(self.d2 / "remote"), "show", "master:library.json").stdout)["triggers"]
    def shown(self): return self.g("--git-dir", str(self.d2 / "remote"), "show", "master:TRIGGERS.md").stdout
    def test_the_page_follows(self):
        self.send(3, text(got(trig()), got(trig("Jump!", "Jump")))); self.say(3, "add"); self.assertIn("**Duck**", self.shown()); self.assertIn("**2 triggers**", self.shown()); e = {"repository": {"default_branch": "master"}}; self.assertEqual(L.fresh(e), "the same")
        w = L.load("library.json"); w["triggers"].pop(0); pathlib.Path("library.json").write_text(L.written(w), "utf8", newline="\n"); self.g("commit", "-qam", "by hand"); self.g("push", "-q", "origin", "master"); self.assertIn("**Duck**", self.shown())
        self.assertEqual(L.fresh(e), "written"); self.assertNotIn("**Duck**", self.shown()); self.assertIn("**Jump**", self.shown()); self.assertEqual(len(self.there()), 1)
    def last(self, n): return self.comments[n][-1]["body"]
    def test_sent_in_looked_at_and_added(self):
        self.assertEqual(self.send(3, text(got(trig()), got(trig("Jump!", "Jump")), got(trig("Run!", "Run")))), "listed"); self.assertEqual(self.there(), [])
        for who in ("NONE", "CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", None): self.assertEqual(self.say(3, "add", who), "not allowed")
        for x in ("Add these please", "do not add", "address", "nice"): self.assertEqual(self.say(3, x), "no order")
        self.assertEqual(self.say(3, "add 7"), "no such number"); self.assertEqual(self.there(), []); self.assertEqual(self.say(3, "Add 1, 3 "), "added"); self.assertEqual([x["t"]["words"] for x in self.there()], ["Duck", "Run"]); self.assertEqual(self.closed, [3]); self.assertIn("Not: 2", self.last(3))
        self.assertEqual(self.there()[0]["by"], "Rowan"); self.assertNotIn("Rowan", self.g("log", "-1", "--format=%B%an").stdout); self.assertEqual(self.say(3, "add"), "added"); self.assertEqual([(x["t"]["words"], x["people"]) for x in self.there()], [("Duck", 1), ("Run", 1), ("Jump", 1)])
    def test_changed_after_it_was_looked_at(self):
        self.send(4, text(got(trig()))); self.issues[4]["body"] = text(got(trig(words="Something rude"))); self.assertEqual(self.say(4, "add"), "changed"); self.assertEqual(self.there(), []); self.assertIn("Something rude", self.comments[4][-2]["body"]); self.assertEqual(self.say(4, "add"), "added")
    def test_nobody_can_pretend_the_list(self):
        self.send(5, text(got(trig()))); code = L.unpack(new := text(got(trig(words="Rude"))))[0]; self.comments[5].append({"user": {"login": "ann"}, "body": f"<!-- eq2cc:{code} -->"}); self.issues[5]["body"] = new; self.assertEqual(self.say(5, "add"), "changed")
    def test_two_at_once(self):
        self.send(6, text(got(trig()))); self.send(7, text(got(trig("Jump!", "Jump"))), "ben"); self.say(6, "add"); self.g("reset", "--hard", "HEAD~1"); self.assertEqual(self.say(7, "add"), "added"); self.assertEqual([x["t"]["words"] for x in self.there()], ["Duck", "Jump"]); self.assertIn("**2 triggers**", self.shown())
    def test_other_issues_are_left_alone(self):
        self.assertEqual(self.send(8, "It does not work", title="Something is wrong: Duck (Grak)"), "no triggers"); self.assertNotIn(8, self.comments); self.assertEqual(self.send(9, "Paste the triggers here: press Ctrl and V."), "empty"); self.assertIn("missing", self.last(9))
        self.assertEqual(self.send(9, text(got(trig())), action="edited"), "listed"); self.assertEqual(self.send(9, "Hello " + text(got(trig())), action="edited"), "the same"); self.assertEqual(self.send(10, text(got(trig()))[:-9]), "damaged")


class File(unittest.TestCase):
    def test_the_library_itself(self): self.assertEqual(L.wrong(L.clean(L.load(HERE / "library.json"))), [])
    def test_a_file_saved_in_eq2cc_is_a_library(self):
        w = {"eq2triggers": 1, "triggers": [got(trig(), [5, 6]), got(trig("Jump!", "Jump"))]}; self.assertEqual(L.wrong(c := L.clean(w)), []); self.assertEqual(c["triggers"][0], {"t": {"when": cue(), "place": {"in": "boss", "boss": "Grak", "zones": [Z]}, "words": "Duck"}, "secs": [5, 6]})
    def test_faults_are_found(self):
        good = {**L.record_of(got(trig())), "by": "Rowan", "people": 1, "at": "2026-12-24"}; w = lambda **k: L.wrong({"triggers": [{**good, **k}]}); self.assertEqual(w(), [])
        for k in ({"at": "3026-01-01"}, {"at": "soon"}, {"people": 0}, {"by": "x" * 30}, {"more": 1}, {"secs": [9, 1]}, {"t": {}}, {"issues": "x"}): self.assertTrue(w(**k), k)


if __name__ == "__main__": unittest.main()
