"""Looks at triggers that somebody sent in as an issue, and puts them into library.json once the owner says so.

    python tools/library.py file library.json     is every trigger in it one that eq2cc can use?
    python tools/library.py page                  writes TRIGGERS.md, the library as a page to read, and uploads it if it is another one
    python tools/library.py look                  a new or changed issue: write what is in it, in words
    python tools/library.py add                   a comment "add" or "add 1 3": put them in and close the issue

`page`, `look` and `add` run on GitHub (.github/workflows/library.yml) and read the event from there. Everything in an issue
comes from strangers: it is only ever read as data, never run, and only shown inside code marks.
"""
import base64, copy, datetime, hashlib, json, os, re, subprocess, sys, unicodedata, urllib.parse, urllib.request, zlib

MARK = "EQ2TRIGGERS1:"
LARGEST = 2 << 20     # unpacked bytes of one text; the app has the same limit
MOST = 5000           # triggers in the library; the app reads no more
AT_ONCE = 100         # triggers in one issue
BOT = "github-actions[bot]"
MAY_ADD = {"OWNER", "MEMBER", "COLLABORATOR"}
SOMEBODY, BOSS = "\x01", "\x02"   # stand in a text for the name of any player, and of any boss
SOUNDS = {"Ding", "Chimes", "Chord", "Notify", "Alarm"}
CLASSES = {"guardian", "berserker", "monk", "bruiser", "shadowknight", "paladin", "templar", "inquisitor", "warden", "fury", "mystic", "defiler", "channeler", "troubador", "dirge",
           "swashbuckler", "brigand", "ranger", "assassin", "beastlord", "wizard", "warlock", "illusionist", "coercer", "conjuror", "necromancer"}
# Words that stand at the beginning of a call and are nobody's name.
ROLES = CLASSES | {"tank", "tanks", "healer", "healers", "everybody", "everyone", "group", "raid", "all", "you", "fighter", "fighters", "mage", "mages", "scout", "scouts", "priest", "priests", "somebody"}


class Bad(Exception):
    """This cannot be used. The text says why, for whoever sent it."""


# ---- What a trigger may be: the same rules as `share::safe` and `Trigger::tidy` in eq2cc ----

def text_of(v, most, what, marks=False):
    if not isinstance(v, str) or not v.strip(): raise Bad(f"{what} is missing")
    if len(v) > most: raise Bad(f"{what} is too long")
    if any(unicodedata.category(c)[0] == "C" and not (marks and c in (SOMEBODY, BOSS)) for c in v): raise Bad(f"{what} has characters that nobody can see")
    return v

def words_of(v, most):
    if v is None: return ""
    if not isinstance(v, str): raise Bad("a text is no text")
    return "".join(c for c in v if unicodedata.category(c)[0] != "C")[:most].strip()

def flag_of(d, k, usual):
    v = d.get(k, usual)
    if not isinstance(v, bool): raise Bad(f'"{k}" is neither yes nor no')
    return v

def number(v): return isinstance(v, int) and not isinstance(v, bool)

def secs_of(v):
    if v is None: return None
    if not (isinstance(v, list) and len(v) == 2 and all(map(number, v)) and 1 <= v[0] <= v[1] <= 3600): raise Bad("the time makes no sense")
    return v

def table(v, what):
    if not isinstance(v, dict): raise Bad(f"{what} is missing")
    return v

def when_of(w):
    w = table(w, "what it listens for"); kind = w.get("kind")
    if kind == "cue":
        c = table(w.get("cue"), "what it listens for"); k = c.get("kind")
        if k == "message": c = {"kind": k, "text": text_of(c.get("text"), 1000, "the message", True)}
        elif k == "says": c = {"kind": k, "who": text_of(c.get("who"), 200, "who says it", True), "text": text_of(c.get("text"), 1000, "what is said", True)}
        elif k == "hit": c = {"kind": k, "from": text_of(c.get("from"), 200, "who attacks", True), "name": text_of(c.get("name"), 200, "the attack")}
        else: raise Bad("this kind of trigger is not known here")
        return {"kind": kind, "cue": c}
    if kind in ("chat", "line"):
        text, regex = text_of(w.get("text"), 400, "what it listens for"), flag_of(w, "regex", False)
        if regex:
            if re.search(r"\(\?(?:<?[=!]|>|P=|\()|\\[1-9]", text): raise Bad("eq2cc cannot read this pattern")
            try: re.compile(text)
            except (re.error, OverflowError, RecursionError): raise Bad("the pattern is broken") from None
        return {"kind": kind, "text": text, "regex": regex}
    if kind == "ability":
        return {"kind": kind, "name": text_of(w.get("name"), 200, "the ability"), "by": "me" if w.get("by") == "me" else ""}
    if kind == "buff": return {"kind": kind, "spell": text_of(w.get("spell"), 200, "the spell")}
    if kind == "save": return {"kind": kind, "spell": text_of(w["spell"], 200, "the spell") if w.get("spell") else ""}
    if kind == "shield": raise Bad("every eq2cc finds shields by itself")
    if kind == "hand": raise Bad("it only listens to what its owner writes")
    raise Bad("this kind of trigger is not known here")

def place_of(p):
    p = table(p, "where it belongs"); k = p.get("in")
    if k == "general": return {"in": k}
    if k == "class":
        if p.get("class") != "" and p.get("class") not in CLASSES: raise Bad("this class is not known")
        return {"in": k, "class": p["class"]}
    if k == "zone": return {"in": k, "zone": text_of(p.get("zone"), 200, "the zone")}
    if k == "boss":
        z = p.get("zones")
        if not isinstance(z, list) or not 1 <= len(z) <= 8: raise Bad("the zone is missing")
        return {"in": k, "boss": text_of(p.get("boss"), 200, "the boss"), "zones": [text_of(x, 200, "the zone") for x in z]}
    raise Bad("where it belongs is missing")

def trigger_of(t):
    """The trigger with nothing in it but what eq2cc knows. What is as usual is left out, so that the file stays easy to read."""
    t = table(t, "the trigger"); out = {"when": when_of(t.get("when")), "place": place_of(t.get("place")), "words": words_of(t.get("words"), 40)}
    if not out["words"]: raise Bad("it has no words to show")
    for k, most in (("voice", 80), ("early_words", 60), ("note", 300)):
        if v := words_of(t.get(k), most): out[k] = v
    for k, usual in (("show", True), ("say", True), ("timer", False), ("early", False), ("finish", False), ("anybody", False)):
        if (v := flag_of(t, k, usual)) != usual: out[k] = v
    if s := secs_of(t.get("secs")): out["secs"] = s
    if t.get("sound") in SOUNDS: out["sound"] = t["sound"]
    if number(c := t.get("colour", 0)) and 0 < c <= 4: out["colour"] = c
    if out.get("early"): out["early_secs"] = min(60, max(1, e)) if number(e := t.get("early_secs", 3)) else 3
    else: out.pop("early_words", None)
    who = table(t.get("whom", {"who": "anybody"}), "whom it is about").get("who")
    if who in ("me", "tank", "healers"): out["whom"] = {"who": who}          # the name of one person never goes in
    elif who not in ("anybody", "one"): raise Bad("whom it is about is not known")
    p = table(t.get("play", {"as": "any"}), "for whom it is"); k = p.get("as")
    if k == "healers": out["play"] = {"as": k}
    elif k == "class":
        if p.get("class") not in CLASSES: raise Bad("this class is not known")
        out["play"] = {"as": k, "class": p["class"]}
    elif k != "any": raise Bad("for whom it is is not known")
    return out

def record_of(g):
    """One entry of a list: the trigger, and the time it came with."""
    g = table(g, "the trigger"); out = {"t": trigger_of(g.get("t"))}
    if s := secs_of(g.get("secs")):
        out["secs"] = s
        if flag_of(g, "every", False): out["every"] = True
    return out

def unpack(body):
    """The text in an issue, or None. Then the nickname, and for each trigger the record or why it cannot be used."""
    m = re.search(re.escape(MARK) + r"\s*([A-Za-z0-9+/]+={0,2})", body or "")
    if not m: return None
    packed = m[1]
    try:
        d = zlib.decompressobj(-15); raw = d.decompress(base64.b64decode(packed + "=" * (-len(packed) % 4)), LARGEST)
        if not d.eof: raise Bad("A part of the text is missing, or it is too long.")
        whole = json.loads(raw.decode("utf8"))
        if whole["eq2triggers"] != 1 or not isinstance(whole["triggers"], list): raise ValueError
    except (ValueError, KeyError, TypeError, zlib.error, RecursionError): raise Bad("The text is damaged: a part of it is missing.") from None
    if not whole["triggers"]: raise Bad("There is no trigger in it.")
    if len(whole["triggers"]) > AT_ONCE: raise Bad(f"These are more than {AT_ONCE} at once. Please send them in a few parts.")
    out = []
    for g in whole["triggers"]:
        try: out.append(record_of(g))
        except Bad as e: out.append(str(e))
    return hashlib.sha256(packed.encode()).hexdigest()[:16], words_of(whole.get("by"), 24) if isinstance(whole.get("by"), str) else "", out


# ---- Is it there already? ----

def same(a, b):
    """The same thing sets both off, in the same place: `Trigger::same` in eq2cc."""
    p, q = a["place"], b["place"]
    return a["when"] == b["when"] and (p == q or p["in"] == q["in"] == "boss" and p["boss"] == q["boss"] and any(z in q["zones"] for z in p["zones"]))

def told(t):
    """How the player is told: two triggers that differ here are two wordings."""
    f = lambda s: s.strip().lower()
    return f(t["words"]), f(t.get("voice") or t["words"]), t.get("show", True), t.get("say", True), t.get("timer", False), json.dumps([t.get("whom"), t.get("play")])

def put(lib, r, nick, mine, issue, today):
    """Puts one into the list, and says what that means: "new", "words", "again", "confirms", "name", "nothing".

    `mine`: the numbers of the issues this person has sent in. 0 stands for what was there from the beginning, which is the owner's. Nobody can count twice, and only the person who wrote
    the words can change them. A nickname alone proves nothing: anybody can type it.
    """
    alike = [x for x in lib if same(x["t"], r["t"])]; own = lambda x: any(i in mine for i in x.get("issues") or [0])
    new = {**r, "by": nick, "people": 1, "at": today, "issues": [issue]}
    if not nick: del new["by"]
    if not alike: lib.append(new); return "new", None
    for x in alike:
        if told(x["t"]) == told(r["t"]) and (x.get("secs"), x.get("every")) == (r.get("secs"), r.get("every")):
            x["at"] = today
            if own(x):
                # Whoever sent it first may say later what to call them. Somebody who only confirmed it may not.
                if nick and nick != x.get("by") and (x.get("issues") or [0])[0] in mine: x["by"] = nick; return "name", x
                return "nothing", x
            x["people"] = x.get("people", 1) + 1; x["issues"] = [*(x.get("issues") or [0]), issue]; return "confirms", x
    # Words that others agreed to are theirs too: then the new ones stand beside them.
    old = next((x for x in alike if own(x) and x.get("people", 1) == 1), None)
    if old:
        was = copy.deepcopy(old); old.clear(); old.update(new); old["issues"] = [*(i for i in was.get("issues") or [0] if i != issue), issue]; return "again", was
    if any(own(x) and told(x["t"]) == told(r["t"]) for x in alike): return "nothing", alike[0]
    if any(told(x["t"]) == told(r["t"]) for x in alike): lib.append(new); return "confirms", alike[0]
    lib.append(new); return "words", alike[0]


# ---- In words ----

def code(s):
    """A text of a stranger, so that GitHub shows it as it is: no links, no pictures, and nobody is called."""
    s = s.replace(SOMEBODY, "[somebody]").replace(BOSS, "[the boss]").replace("`", "'").replace("\n", " "); return f"`{s}`"

def span(s): return f"{s[0]} s" if s[0] == s[1] else f"{s[0]} to {s[1]} s"

def listens(w):
    if w["kind"] == "cue":
        c = w["cue"]
        return {"message": lambda: f"the message {code(c['text'])}", "says": lambda: f"{code(c['who'])} {code(c['text'])}", "hit": lambda: f"the attack {code(c['name'])} of {code(c['from'])}"}[c["kind"]]()
    if w["kind"] in ("chat", "line"): return f"{'a line in the chat' if w['kind'] == 'chat' else 'a line of the log'} {'like the pattern' if w['regex'] else 'with'} {code(w['text'])}"
    if w["kind"] == "ability": return f"{code(w['name'])} hits or heals"
    if w["kind"] == "buff": return f"the buff {code(w['spell'])}"
    return f"{code(w['spell']) if w['spell'] else 'any death save'} keeps somebody alive"

def where(p):
    return {"general": lambda: "General", "class": lambda: p["class"].capitalize() or "Any class", "zone": lambda: code(p["zone"]), "boss": lambda: f"{code(p['boss'])} in {', '.join(map(code, p['zones']))}"}[p["in"]]()

def tells(r):
    t = r["t"]; out = []
    if t.get("show", True): out.append(f"shows {code(t['words'])}")
    if t.get("say", True): out.append(f"says {code(t.get('voice') or t['words'])}")
    if t.get("timer"): out.append("a bar" + (f" of {span(s)}" if (s := t.get("secs") or r.get("secs")) else "") + ("" if t.get("show", True) else f" called {code(t['words'])}") + (", again and again" if r.get("every") else ""))
    if t.get("early"): out.append(f"{t['early_secs']} s before the end {code(t.get('early_words') or t['words'])}")
    if t.get("sound"): out.append(f"the sound {t['sound']}")
    who = {"me": "only if it is about you", "tank": "only if it is about the tank", "healers": "only if it is about a healer"}.get(t.get("whom", {}).get("who"))
    play = t.get("play", {}); who2 = "for healers" if play.get("as") == "healers" else f"for a {play['class']}" if play else None
    return ", ".join(out + [x for x in (who, who2) if x]) or "nothing"

def heard_in(l):
    """All words that the game itself uses in these triggers: bosses, zones, spells, attacks."""
    return {w.lower() for r in l for w in re.findall(r"[^\W\d_]+", json.dumps([r["t"]["when"], r["t"]["place"]], ensure_ascii=False))}

def careful(r, known=frozenset()):
    """What somebody should look at twice. It only helps to look: a name that stands alone is not found."""
    t = r["t"]; w = t["when"]; out = []; shown = [t["words"], t.get("voice", ""), t.get("early_words", ""), t.get("note", "")]
    known = heard_in([r]) | known | ROLES; names = []
    for s in shown:
        for m in re.finditer(r"[^\W\d_]+", s):
            first = not s[:m.start()].strip() or s[:m.start()].rstrip()[-1:] in ".!?:"
            if len(m[0]) > 2 and m[0][0].isupper() and m[0].lower() not in known and (not first or s[m.end():m.end() + 1] == ",") and m[0] not in names: names.append(m[0])
    if names: out.append(f"Could be the name of a player: {', '.join(map(code, names))}")
    if re.search(r"https?:|www\.|\w\.(?:com|net|org|gg|io)\b|discord|@\w", " ".join(shown), re.I): out.append("It has an address in it")
    if w["kind"] in ("chat", "line") and len(re.sub(r"\\.|[\W_]", "", w["text"])) < 4: out.append("It listens for very little, so it may go off all the time")
    return out

NEWS = {"new": "New", "words": "There already, with other words", "again": "A change of one of your own", "confirms": "There already, this confirms it", "name": "There already, from you. Now with your nickname", "nothing": "There already, from you"}

def report(lib, code_, nick, got, mine, issue, today):
    """The comment under the issue."""
    good = [x for x in got if isinstance(x, dict)]; lib = copy.deepcopy(lib); n = len(got); known = heard_in(lib + good)
    out = [f"<!-- eq2cc:{code_} -->", f"### {n} trigger{'s' if n > 1 else ''} from {code(nick) if nick else 'somebody without a nickname'}", "", "Thank you! A person looks at this before it goes into the library. That can take some days.", ""]
    if nick and any(x.get("by", "").lower() == nick.lower() and not any(i in mine for i in x.get("issues") or [0]) for x in lib):
        out += [f"⚠️ **The nickname {code(nick)} is in the library already, from another account.** Is it the same person?", ""]
    for i, r in enumerate(got, 1):
        if isinstance(r, str): out += [f"**{i}. Cannot be used**: {r}.", ""]; continue
        news, old = put(lib, r, nick, mine, issue, today); t = r["t"]
        out += [f"**{i}. {NEWS[news]}** · {where(t['place'])}", f"- Listens for {listens(t['when'])}", f"- Then: {tells(r)}"]
        if t.get("note"): out.append(f"- Note: {code(t['note'])}")
        if news in ("words", "again"): out.append(f"- Until now: {tells(old)}")
        out += [f"- ⚠️ {x}" for x in careful(r, known)]; out.append("")
    if good: out += ["---", "**For the owner.** Look for names of people and rude words. Then write a comment:", f"- `add` puts all {'of them' if len(good) == n else 'that can be used'} in" if len(good) > 1 else "- `add` puts it in",
                     *(["- `add 1 3` only those with these numbers"] if len(good) > 1 else []), "- or say what is wrong, and close the issue"]
    return "\n".join(out)


# ---- The page for people: TRIGGERS.md ----

PLAIN = re.compile(r"(?:[^\W_]|[ ,.!?'’()\[\]–-]|:(?= |$))+")

def show(s):
    """A text of a stranger in a table. As it is, if there is nothing in it that means something to GitHub, otherwise inside code marks."""
    s = s.replace(SOMEBODY, "somebody").replace(BOSS, "the boss")
    if PLAIN.fullmatch(s) and "](" not in s and "www." not in s.lower(): return s[:1].upper() + s[1:] if s.startswith("the boss") else s
    # A | would end the cell, and one with a \ before it even inside code marks.
    return code(s) if "|" not in s else "<code>" + re.sub(r"[^\w ]|_", lambda m: f"&#{ord(m[0])};", s) + "</code>"

def quoted(s): v = show(s); return v if v[0] in "`<" else f"“{v}”"

def simple(pattern):
    """What a pattern says in plain text, or None if it says more than that."""
    s = re.sub(r"^\^|(?<!\\)\$$", "", pattern); rest = re.sub(r"\\[^\w\s]", "", s)
    return None if re.search(r"[\\^$.|?*+()\[\]{}]", rest) else re.sub(r"\\([^\w\s])", r"\1", s)

def happens(t):
    """When it goes off, in words."""
    w = t["when"]; boss = t["place"].get("boss")
    if w["kind"] == "cue":
        c = w["cue"]
        if c["kind"] == "message": return quoted(c["text"])
        if c["kind"] == "hit": return f"the attack {show(c['name'])}" + ("" if c["from"] == boss else f" of {show(c['from'])}")
        who = "" if c["who"] == boss else show(c["who"]) + " "
        if m := re.fullmatch(r'says(?: in (\w+))?, "(.+)"', c["text"]): return f"{who}says {quoted(m[2])}" + (f" in {show(m[1])}" if m[1] else "")
        return quoted(f"{c['who']} {c['text']}")
    if w["kind"] in ("chat", "line"):
        s = simple(w["text"]) if w["regex"] else w["text"]
        return f"the {'chat' if w['kind'] == 'chat' else 'log'} says " + (quoted(s) if s else f"something like {code(w['text']) if '|' not in w['text'] else show(w['text'])}")
    if w["kind"] == "ability": return f"{'your ' if w['by'] else ''}{show(w['name'])} hits or heals"
    whom = {"me": " on you", "tank": " on the tank", "healers": " on a healer"}.get(t.get("whom", {}).get("who"), "")
    if w["kind"] == "buff": return f"the buff {show(w['spell'])}{whom}"
    return f"{show(w['spell']) if w['spell'] else 'any death save'} keeps {whom[4:] or 'somebody'} alive"

def gets(r):
    """What the player sees and hears, in words."""
    t = r["t"]; how = []; voice = t.get("voice") or t["words"]
    if t.get("show", True): how.append("text")
    if t.get("say", True): how.append("voice" if voice.strip().lower() == t["words"].strip().lower() else f"voice {quoted(voice)}")
    if t.get("timer"): how.append("bar")
    if t.get("sound"): how.append(f"sound {t['sound']}")
    if t.get("early"): how.append(f"{quoted(t.get('early_words') or t['words'])} {t['early_secs']} s before the end")
    if w := {"me": "only about you", "tank": "only about the tank", "healers": "only about healers"}.get(t.get("whom", {}).get("who")):
        if t["when"]["kind"] not in ("buff", "save"): how.append(w)
    if p := t.get("play"): how.append("for healers" if p["as"] == "healers" else f"for a {p['class']}")
    return f"**{show(t['words'])}**<br>{', '.join(how) or 'nothing'}" + (f"<br>Note: {show(t['note'])}" if t.get("note") else "")

def lasts(r):
    s = r["t"].get("secs") or r.get("secs"); return "–" if not s else ("every " if r.get("every") else "") + span(s)

def by(r): n = r.get("people", 1) - 1; return (show(r["by"]) if r.get("by") else "–") + (f"<br>and {n} more" if n > 0 else "")

def anchor(heading): return re.sub(r"[^\w\- ]", "", re.sub(r"</?code>|&#\d+;", "", heading).lower()).replace(" ", "-")

def page(whole):
    """The library as a page to read. It has the same order as the tab in eq2cc: any boss, the classes, the zones."""
    l = whole["triggers"]; at = lambda f: [r for r in l if f(r["t"]["place"])]; people = len({r["by"].lower() for r in l if r.get("by")}); s = lambda n, w: f"{n} {w}{'' if n == 1 else 's'}"
    def rows(list_, zone=None):
        first = "Boss | " if zone else ""; out = [f"| {first}When | You get | Time | By |", "|" + "---|" * (5 if zone else 4)]
        for r in list_: out.append("| " + (f"{show(r['t']['place'].get('boss') or 'The whole zone')} | " if zone else "") + f"{happens(r['t'])} | {gets(r)} | {lasts(r)} | {by(r)} |")
        return out + [""]
    part = []; general = at(lambda p: p["in"] == "general")
    if general: part.append(("Any boss", "Any boss", 2, rows(general), len(general)))
    for c in sorted({r["t"]["place"]["class"] for r in l if r["t"]["place"]["in"] == "class"}):
        x = at(lambda p: p["in"] == "class" and p["class"] == c); part.append(("Classes", c.capitalize() or "Any class", 3, rows(x), len(x)))
    inside = lambda p: p["zones"] if p["in"] == "boss" else [p["zone"]] if p["in"] == "zone" else []
    for z in sorted({z for r in l for z in inside(r["t"]["place"])}, key=str.lower):
        x = sorted(at(lambda p: z in inside(p)), key=lambda r: r["t"]["place"].get("boss", "").lower()); part.append(("Zones", show(z), 3, rows(x, z), len(x)))
    used = {}; body = []; index = {}; seen = set()
    def head(level, text):
        a = anchor(text); n = used.get(a, 0); used[a] = n + 1; body.extend([f"{'#' * level} {text}", ""]); return a + (f"-{n}" if n else "")
    head(1, "All triggers"); body.clear()
    for group, name, level, table_, n in part:
        if level == 3 and group not in seen: head(2, group)
        seen.add(group); index.setdefault(group, []).append(f"[{name}](#{head(level, name)}) {n}"); body += table_
    made = f", from {s(people, 'player')}" if people else ""
    out = ["<!-- The program writes this page from library.json. Changes made here are lost. -->", "# All triggers", "", f"**{s(len(l), 'trigger')}**{made}. To use them, open the tab **Library** in [eq2cc](https://github.com/DronaEQ2/eq2cc). [How to send in yours](README.md#send-in-yours)", ""]
    out += [f"- {'' if g == 'Any boss' else f'**{g}:** '}" + " · ".join(v) for g, v in index.items()] + [""] * bool(index)
    out += ["**Time** is how long the bar runs. With \"every\", it is how often it comes.", ""] + body
    return "\n".join(out).rstrip() + "\n"


# ---- The file ----

def load(path):
    with open(path, encoding="utf8") as f: whole = json.load(f)
    if whole.get("eq2triggers") != 1 or not isinstance(whole.get("triggers"), list): raise Bad("this is no library")
    return whole

def clean(whole):
    """The same library as this program writes it. A file that somebody saved in eq2cc is one too, but it says more than is needed."""
    out = []
    for x in whole["triggers"]:
        try: out.append({**record_of(x), **{k: x[k] for k in ("by", "people", "at", "issues") if k in x}})
        except Bad: out.append(x)
    return {**whole, "triggers": out}

def written(whole):
    """One line for each trigger, so that a change is easy to see, and one can be taken out by hand."""
    head = {k: v for k, v in whole.items() if k != "triggers"}; line = lambda x: json.dumps(x, ensure_ascii=False)
    return "{\n" + "".join(f"  {line(k)}: {line(v)},\n" for k, v in head.items()) + '  "triggers": [\n' + ",\n".join("    " + line(x) for x in whole["triggers"]) + "\n  ]\n}\n"

def wrong(whole):
    """Everything in the file that eq2cc could not use."""
    out = [] if len(whole["triggers"]) <= MOST else [f"more than {MOST} triggers: eq2cc reads no more"]
    for i, x in enumerate(whole["triggers"], 1):
        try:
            record_of(x)
            if more := set(x) - {"t", "secs", "every", "by", "people", "at", "issues"}: raise Bad(f"not known: {', '.join(sorted(more))}")
            if words_of(x.get("by"), 24) != x.get("by", ""): raise Bad("the nickname is too long")
            if not number(x.get("people", 1)) or x.get("people", 1) < 1: raise Bad('"people" is no number')
            if "at" not in x: continue
            if len(x["at"]) != 10: raise Bad("the date is not like 2026-12-24")
            if datetime.date.fromisoformat(x["at"]) > datetime.date.today() + datetime.timedelta(1): raise Bad("the date is still to come")
            if not isinstance(x.get("issues", []), list) or not all(map(number, x.get("issues", []))): raise Bad('"issues" are no numbers')
        except (Bad, ValueError, TypeError) as e: out.append(f"trigger {i}: {e}")
    return out


# ---- GitHub ----

def api(how, path, data=None):
    q = urllib.request.Request(os.environ.get("GITHUB_API_URL", "https://api.github.com") + "/repos/" + os.environ["GITHUB_REPOSITORY"] + path, method=how, data=None if data is None else json.dumps(data).encode(),
                               headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"], "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "eq2cc-triggers"})
    with urllib.request.urlopen(q, timeout=30) as r: return json.load(r)

def pages(path):
    out = []
    for n in range(1, 11):
        l = api("GET", f"{path}{'&' if '?' in path else '?'}per_page=100&page={n}"); out += l
        if len(l) < 100: break
    return out

def say(issue, text): api("POST", f"/issues/{issue}/comments", {"body": text})

def sent_by(login):
    """The numbers of everything this account has sent in."""
    owner = os.environ["GITHUB_REPOSITORY"].split("/")[0]
    return {i["number"] for i in pages("/issues?state=all&creator=" + urllib.parse.quote(login, safe=""))} | ({0} if login.lower() == owner.lower() else set())

def looked_at(issue):
    """What the last list under the issue was made from."""
    marks = [m[1] for c in pages(f"/issues/{issue}/comments") if c["user"]["login"] == BOT and (m := re.match(r"<!-- eq2cc:([0-9a-f]{16}) -->", c["body"]))]
    return marks[-1] if marks else None

def save(whole, path):
    """Writes the library, and the page beside it. Returns both names."""
    if bad := wrong(whole): raise SystemExit("the library would be broken: " + "; ".join(bad[:5]))
    names = path, os.path.join(os.path.dirname(path), "TRIGGERS.md")
    for name, text in zip(names, (written(whole), page(whole))):
        with open(name, "w", encoding="utf8", newline="\n") as f: f.write(text)
    return names

def upload(make, message, branch):
    """Has the files made and uploads them. If something else came in between, it takes that and has them made again."""
    git = lambda *a: subprocess.run(["git", *a], check=True, capture_output=True, text=True)
    for go in range(6):
        names = make()
        if not git("status", "--porcelain", "--", *names).stdout.strip(): return False
        git("add", "--", *names); git("-c", f"user.name={BOT}", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "-m", message)
        try: git("push", "origin", f"HEAD:{branch}"); return True
        except subprocess.CalledProcessError as e:
            if go == 5: raise SystemExit("could not be uploaded: " + e.stderr) from None
            git("fetch", "origin", branch); git("reset", "--hard", "FETCH_HEAD")

def fresh(event, path="library.json"):
    """After every upload: somebody may have changed the library by hand."""
    return "written" if upload(lambda: save(load(path), path)[1:], "The page says what is in the library", event["repository"]["default_branch"]) else "the same"

def look(event, path="library.json"):
    issue = event["issue"]; n = issue["number"]; body = issue.get("body") or ""; today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    try: got = unpack(body)
    except Bad as e: say(n, f"{e}\n\nIn eq2cc, press **Send in** once more. Then change this issue: take out what is there, and paste the new text with Ctrl and V."); return "damaged"
    if not got:
        if re.match(r"triggers\b", issue.get("title") or "", re.I) and event.get("action") == "opened":
            say(n, "The triggers are missing here. eq2cc has put them on your clipboard: change this issue and press Ctrl and V. If something else is there by now, press **Send in** in eq2cc once more."); return "empty"
        return "no triggers"
    if issue.get("state") == "closed": return "closed"
    if event.get("action") == "edited" and looked_at(n) == got[0]: return "the same"
    text = report(load(path)["triggers"], *got, sent_by(issue["user"]["login"]) | {n}, n, today)
    if len(text) > 60000: say(n, "These are too many to look at in one go. Please send them in a few parts."); return "too long"
    say(n, text); return "listed"

def add(event, path="library.json"):
    issue, c = event["issue"], event["comment"]; n = issue["number"]
    if issue.get("pull_request") or c.get("author_association") not in MAY_ADD: return "not allowed"
    m = re.fullmatch(r"/?add(?:\s+all|((?:[\s,]+\d{1,4})+))?[\s.!]*", c["body"], re.I)
    if not m: return "no order"
    try: got = unpack(issue.get("body"))
    except Bad as e: say(n, str(e)); return "damaged"
    if not got: say(n, "There are no triggers in this issue."); return "empty"
    code_, nick, list_ = got
    # What goes in must be what was looked at. The text can be changed at any time by whoever wrote it.
    if looked_at(n) != code_:
        look({"action": "opened", "issue": {**issue, "state": "open"}}, path); say(n, "The triggers were changed after the last list. Nothing was added. Please look at the new list above, and write `add` again."); return "changed"
    nos = sorted({int(x) for x in re.findall(r"\d+", m[1] or "")}) or [i for i, r in enumerate(list_, 1) if isinstance(r, dict)]
    if odd := [i for i in nos if not 1 <= i <= len(list_) or isinstance(list_[i - 1], str)]: say(n, f"Nothing was added: number {', '.join(map(str, odd))} is not there or cannot be used."); return "no such number"
    if not nos: say(n, "None of them can be used."); return "none"
    mine = sent_by(issue["user"]["login"]) | {n}; news = []
    def make():
        whole = clean(load(path)); today = datetime.datetime.now(datetime.timezone.utc).date().isoformat(); news[:] = [put(whole["triggers"], list_[i - 1], nick, mine, n, today)[0] for i in nos]; return save(whole, path)
    # No words of strangers in here: GitHub acts on some of them in the text of a commit.
    upload(make, f"Triggers of issue #{n}: {len(nos)}", event["repository"]["default_branch"])
    left = [i for i, r in enumerate(list_, 1) if i not in nos]; many = len(nos) > 1
    say(n, f"{'These are' if many else 'This is'} in the library now: {', '.join(f'{i} ({NEWS[x].lower()})' for i, x in zip(nos, news))}." + (f" Not: {', '.join(map(str, left))}." if left else "") + " eq2cc shows it the next time it looks, at the latest after six hours, or with **Look again**. Thank you!")
    api("PATCH", f"/issues/{n}", {"state": "closed", "state_reason": "completed"}); return "added"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8"); what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "file":
        w = clean(load(sys.argv[2])); bad = wrong(w); print("\n".join(bad) or f"fine: {len(w['triggers'])} triggers"); sys.exit(bool(bad))
    if what not in ("page", "look", "add"): sys.exit(__doc__)
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf8") as f: event = json.load(f)
    print({"page": fresh, "look": look, "add": add}[what](event))
