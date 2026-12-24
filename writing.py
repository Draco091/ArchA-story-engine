"""For authors: keeps track of what each character knows, gets wrong, hides and feels, scene by scene.

It never writes prose and never calls an AI model. The chat it is connected to reads the draft; this module holds the
record and answers the questions a writer cannot keep in their head: could she know that yet, what is he wrong about,
what does each of them believe the other thinks, and what have I not decided about this person?

The author always has the last word. Notes point things out; `author_agrees` saves anyway and makes the record match.
"""
import copy, json, secrets, time

import core as C
from core import StoryError, knows, nm

# What makes a character more than a description, and what to ask when it is still blank.
SIDES = {
    "wants": "What does {n} want badly enough to do something foolish for?",
    "needs": "What does {n} need that they would deny needing?",
    "contradiction": "Where does the way {n} behaves disagree with who they think they are?",
    "fears": "What is {n} afraid someone will find out, or afraid will happen again?",
    "never": "What would {n} never do, and who or what could make them do it?",
    "voice": "With the name covered, how would a reader know {n} is speaking?",
}
BLOCKING = ("knowledge", "record")   # notes that need the author's decision before a scene is saved
VISIBLE = ("age", "looks")            # everyone in the book can tell
PLAIN = ("origin", "home", "work", "family")  # common knowledge, unless the author says who knows
QUIET_SCENES = 3                     # scenes someone may be in before we ask what has changed for them


# ---------- storage: books never expire, unlike games ----------
def _db():
    c = C._db()
    c.executescript("create table if not exists books(id text primary key, data text, updated real);"
                    "create table if not exists book_undo(n integer primary key autoincrement, id text, data text);")
    return c

def load(book_id):
    with _db() as c: row = c.execute("select data from books where id=?", (book_id,)).fetchone()
    if not row: raise StoryError("There is no book with that id. It may have been deleted, or the id is mistyped.")
    return json.loads(row[0])

def _save(book, before=None):
    C.spend(C.DAILY_WRITES, "/books")
    with _db() as c:
        if before:
            c.execute("insert into book_undo(id, data) values(?,?)", (book["id"], json.dumps(before, ensure_ascii=False)))
            c.execute("delete from book_undo where id=? and n not in (select n from book_undo where id=? order by n desc limit ?)", (book["id"], book["id"], C.UNDO))
        c.execute("insert or replace into books values(?,?,?)", (book["id"], json.dumps(book, ensure_ascii=False), time.time()))

def undo(book_id):
    load(book_id)
    with _db() as c:
        row = c.execute("select n, data from book_undo where id=? order by n desc limit 1", (book_id,)).fetchone()
        if not row: raise StoryError("There is nothing to take back.")
        c.execute("insert or replace into books values(?,?,?)", (book_id, row[1], time.time()))
        c.execute("delete from book_undo where n=?", (row[0],))
    return outline(book_id)

def delete(book_id):
    load(book_id)
    with _db() as c:
        c.execute("delete from books where id=?", (book_id,)); c.execute("delete from book_undo where id=?", (book_id,))
    return {"deleted": book_id}


# ---------- time ----------
def as_of(book, scene=None):
    """The book as it stood after a scene, so chapter 3 can be checked against what was known in chapter 3."""
    if scene is None or scene >= len(book["scenes"]): return book
    scene = max(0, scene); past = copy.deepcopy(book); past["scenes"] = past["scenes"][:scene]; facts = {}
    for i, f in past["facts"].items():
        if f["turn"] > scene: continue
        if f.get("ended", 0) > scene: f.pop("ended"); f["holds"] = True
        f["known"] = {w: k for w, k in f["known"].items() if k["turn"] <= scene}
        for k in f["known"].values():
            if k.get("until", 0) > scene: k.pop("until")
        facts[i] = f
    past["facts"] = facts
    for w, others in past["views"].items():
        past["views"][w] = {o: kept for o, log in others.items() if (kept := [v for v in log if v["scene"] <= scene])}
    for change in reversed(past["changes"]):
        if change["scene"] > scene: past["profiles"][change["who"]][change["side"]] = change["was"]
    past["changes"] = [c for c in past["changes"] if c["scene"] <= scene]
    return past


# ---------- reading the record ----------
def _line(book, i): return f"{i} {book['facts'][i]['text']}"
def _names(book, ids): return [nm(book, i) for i in ids]
def _true(book): return {i: f for i, f in book["facts"].items() if f["holds"]}
def _wrong_about(book, w):
    return [_line(book, i) + (" (was true once)" if f.get("ended") else "") for i, f in book["facts"].items() if not f["holds"] and knows(f, w)]
def _only_they_know(book, w):
    return [i for i, f in _true(book).items() if [x for x in f["known"] if knows(f, x)] == [w]]
def _in_scenes(book, w): return [s["n"] for s in book["scenes"] if w in s["present"]]
def _views(book, w):
    return {nm(book, o): {"now": log[-1]["text"], **({"before": [f"{v['text']} (until scene {after['scene']})" for v, after in zip(log, log[1:])]} if len(log) > 1 else {})} for o, log in book["views"].get(w, {}).items()}

def questions(book, w, limit=3):
    """What the author has not decided about this person yet, most telling first."""
    n, out = nm(book, w), []; here = _in_scenes(book, w); moved = [c["scene"] for c in book["changes"] if c["who"] == w] + [v["scene"] for log in book["views"].get(w, {}).values() for v in log if v["scene"]]
    since = [s for s in here if s > max(moved, default=0)]
    if len(since) >= QUIET_SCENES: out.append(f"{n} has been in {len(since)} scenes without anything changing in them. What have those scenes cost {n}?")
    blank = [ask.format(n=n) for side, ask in SIDES.items() if not book["profiles"][w].get(side)]
    out += blank[:2]
    if len(book["profiles"]) > 1:
        if not _wrong_about(book, w): out.append(f"What is {n} wrong about, and who could tell them?")
        if not _only_they_know(book, w): out.append(f"What does {n} know that nobody else in the book does?")
        out += [f"{nm(book, o)} has an opinion of {n}. What does {n} make of {nm(book, o)}?" for o in book["profiles"] if w in book["views"].get(o, {}) and o not in book["views"].get(w, {})]
    if not any(f["s"] == w and f.get("a") == "past" for f in book["facts"].values()): out.append(f"What happened to {n} before page one that they still act on?")
    return (out + blank[2:])[:limit]

def character(book_id, name, at_scene=None):
    """Everything about one person, as of a scene. Enough to answer in their voice without knowing too much."""
    book = as_of(load(book_id), at_scene); names = C._Names(book); w = names.one(name, "name", True)
    if not w: raise StoryError(f"'{C._clean(name)}' is not a character in this book. The cast: {', '.join(_names(book, book['profiles']))}.")
    record = [i for i, f in _true(book).items() if f["s"] == w]; about = set(record) | {i for i, f in _true(book).items() if w in (f["s"], f["o"])}
    return {"name": nm(book, w), "who": book["entities"][w]["note"], "after_scene": len(book["scenes"]), **{k: v for k, v in book["profiles"][w].items() if v},
            "on_record": [_line(book, i) + (f" ({book['facts'][i]['a']})" if book["facts"][i].get("a") else "") for i in record],
            "knows": [_line(book, i) for i, f in _true(book).items() if knows(f, w) and i not in record],
            "wrong_about": _wrong_about(book, w), "only_they_know": [_line(book, i) for i in _only_they_know(book, w)],
            "does_not_know": [_line(book, i) for i in sorted(about, key=C.num) if not knows(book["facts"][i], w)],
            "sees_others": _views(book, w), "seen_by_others": {nm(book, o): views[w][-1]["text"] for o, views in book["views"].items() if views.get(w)},
            "has_changed": [f"Scene {c['scene']}: {c['side']} went from '{c['was'] or 'undecided'}' to '{c['now']}', because {c['because']}" for c in book["changes"] if c["who"] == w],
            "in_scenes": _in_scenes(book, w), "questions_for_the_author": questions(book, w)}

def outline(book_id):
    """Where the book stands: scenes, cast, and the most useful open question for each person."""
    book = load(book_id)
    return {"book_id": book_id, "title": book["title"], "language": book["language"], "premise": book["premise"],
            "scenes": [{"n": s["n"], "title": s["title"], "pov": nm(book, s["pov"]) if s["pov"] else "", "present": _names(book, s["present"]), "what_happens": s["summary"]} for s in book["scenes"]],
            "characters": [{"name": nm(book, w), "who": book["entities"][w]["note"], "in_scenes": _in_scenes(book, w), "ask": (questions(book, w, 1) or [""])[0]} for w in book["profiles"]],
            "places_and_things": _names(book, [i for i in book["entities"] if i not in book["profiles"]]),
            "nobody_knows_yet": [_line(book, i) for i, f in _true(book).items() if not any(knows(f, w) for w in f["known"])]}

def prepare(book_id, present, pov="", about="", at_scene=None):
    """Before a scene is written or checked: who walks in knowing what, and where that pulls apart."""
    book = as_of(load(book_id), at_scene); names = C._Names(book); cast = [w for x in present if (w := names.one(x, "present", True))]; eye = names.one(pov, "pov", True) if pov else ""; C._refuse(names.bad)
    topic = C.stems(about); near = lambda i: (-len(C.stems(book["facts"][i]["text"]) & topic), -C.num(i)); people = []; graph = {**book, "turns": book["scenes"]}
    for w in dict.fromkeys(cast):
        known = C.retrieve(graph, w, [x for x in cast if x != w], about, k=14)
        people.append({"name": nm(book, w), **({"point_of_view": True} if w == eye else {}), **{k: v for k, v in book["profiles"][w].items() if v},
                       "knows": [_line(book, i) for i in known if book["facts"][i]["holds"]], "wrong_about": _wrong_about(book, w), "sees_others": {n: v["now"] for n, v in _views(book, w).items() if n in _names(book, cast)}})
    split = {i: [w for w in cast if knows(f, w)] for i, f in _true(book).items()}
    return {"book_id": book_id, "language": book["language"], "scenes_on_record": len(book["scenes"]), "first": "If the author has moved on from an earlier scene that is not in last_scenes, call save_scene for it now, then prepare this one again.", "last_scenes": [f"{s['n']}. {s['title']}: {s['summary']}" for s in book["scenes"][-3:]], "characters": people,
            "some_know_and_some_do_not": [{"fact": _line(book, i), "know": _names(book, split[i]), "do_not": _names(book, [w for w in cast if w not in split[i]])} for i in sorted([i for i in split if split[i] and len(split[i]) < len(set(cast))], key=near)[:12]],
            "nobody_here_knows": [_line(book, i) for i in sorted([i for i in split if not split[i]], key=near)[:8]]}


# ---------- writing to the record ----------
def _add_people(book, people, things):
    """New names join the book; a name already in it is updated, and blanks never erase anything."""
    names = C._Names(book); n = len(book["scenes"])
    for x, kind in [(p, "person") for p in people] + [(t, t["kind"]) for t in things]:
        if not C._clean(x["name"]): continue
        i = names.find(x["name"])
        if not i:
            i = f"e{max(map(C.num, book['entities']), default=0) + 1}"
            book["entities"][i] = {"name": C._clean(x["name"], 80), "kind": kind, "note": "", "turn": n}
        if C._clean(x.get("note")): book["entities"][i]["note"] = C._clean(x["note"], 300)
        if kind == "person" and "wants" in x:
            side = book["profiles"].setdefault(i, {k: "" for k in SIDES}); side.update({k: C._clean(x[k]) for k in SIDES if C._clean(x.get(k))})

def _facts(book, facts, names):
    out = []
    for f in facts:
        s, o = names.one(f["about"], "facts.about"), names.one(f["linked_to"], "facts.linked_to")
        if not s or not C._clean(f["text"]): continue
        aspect = f["aspect"] if f["aspect"] in C.ASPECTS and s in book["profiles"] else ""
        known = names.many(f["known_by"])
        if aspect and f["is_true"]:  # people know themselves, and anyone can see the plain things about them
            known = list(book["profiles"]) if aspect in VISIBLE or aspect in PLAIN and not known else list(dict.fromkeys([*known, s]))
        out.append({"s": s, "o": "" if o == s else o, "text": C._clean(f["text"], 400), "a": aspect, "holds": f["is_true"], "known_by": known, "replaces": (f["replaces"].split() or [""])[0]})
    return out

def _settled(book, f):
    """The fact on record that this one disagrees with."""
    if f["replaces"] in book["facts"]: return f["replaces"]
    return next((i for i, g in _true(book).items() if g["s"] == f["s"] and g.get("a") == f["a"]), "")

def _plain(why): return why.split(" Keep to the record")[0].rstrip(".") + "."

def _put(book, f, scene):
    i = f"f{max(map(C.num, book['facts']), default=0) + 1}"
    book["facts"][i] = {"s": f["s"], "p": "", "o": f["o"], "text": f["text"], "holds": f["holds"], "turn": scene, "vec": "", "known": C.known_by(book, f["known_by"], scene, f"Scene {scene}" if scene else "Before the book"), **({"a": f["a"]} if f["a"] else {})}
    return i

def _correct(book, i, f):
    """The author changed their mind: the fact was always this."""
    old = book["facts"][i]; old.update(text=f["text"], o=f["o"], holds=f["holds"], **({"a": f["a"]} if f["a"] else {}))
    for w, k in C.known_by(book, f["known_by"], old["turn"], "Before the book" if not old["turn"] else f"Scene {old['turn']}").items(): old["known"].setdefault(w, k)

def start(title, language, premise, characters, world, facts):
    """Take in what the author already has. Blanks are fine; they become questions."""
    if not characters: raise StoryError("Name at least one character. A name and one line is enough to start.")
    book = {"id": secrets.token_urlsafe(12), "title": C._clean(title, 120) or "Untitled", "language": C._clean(language, 40), "premise": C._clean(premise, 3000), "main": "",
            "entities": {}, "profiles": {}, "facts": {}, "views": {}, "changes": [], "scenes": [], "created": time.time()}
    _notes(book, characters, world, facts, []); _save(book); return outline(book["id"])

def add(book_id, characters=(), world=(), facts=(), relationships=()):
    """What the author has decided, outside any scene. `replaces` corrects a fact: it was always this."""
    book = load(book_id); before = copy.deepcopy(book); _notes(book, characters, world, facts, relationships); _save(book, before)
    touched = dict.fromkeys(w for x in characters if (w := C._Names(book).find(x["name"], True)))
    return {"book_id": book_id, "saved": True, "next_questions": {nm(book, w): questions(book, w) for w in touched}}

def _notes(book, characters, world, facts, relationships):
    _add_people(book, characters, world); names = C._Names(book); problems = []
    for f in _facts(book, facts, names):
        if f["replaces"]:
            if f["replaces"] in book["facts"]: _correct(book, f["replaces"], f)
            else: problems.append(f"replaces: there is no fact {f['replaces']}.")
        elif why := C.clash(book, f): problems.append(_plain(why) + f" Ask the author which is right. To correct the record, set replaces to {_settled(book, f)}.")
        elif not any(same for _, same in C.alike(book, f)): _put(book, f, 0)
    _relate(book, relationships, names, len(book["scenes"])); C._refuse(names.bad + problems)

def _relate(book, relationships, names, scene):
    for r in relationships:
        w, o = names.one(r["who"], "relationships.who", True), names.one(r["toward"], "relationships.toward", True)
        if not w or not o or w == o or not C._clean(r["sees"]): continue
        log = book["views"].setdefault(w, {}).setdefault(o, []); entry = {"scene": scene, "text": C._clean(r["sees"], 300), "because": C._clean(r["because"], 300)}
        if log and log[-1]["scene"] == scene: log[-1] = entry
        else: log.append(entry)


# ---------- a scene ----------
def _read(book, s):
    """Compare a drafted scene with the record. Returns the book with any newcomers, the notes, and the scene in ids."""
    book = copy.deepcopy(book); _add_people(book, s["new_characters"], s["new_things"]); names = C._Names(book); notes = []
    present = list(dict.fromkeys(w for x in s["present"] if (w := names.one(x, "present", True)))); pov = names.one(s["pov"], "pov", True) if s["pov"] else ""
    learned = [(w, (x["fact"].split() or [""])[0], C._clean(x["how"], 200)) for x in s["learned"] if (w := names.one(x["who"], "learned.who", True))]
    wrong = [(w, (x["fact"].split() or [""])[0]) for x in s["found_out_false"] if (w := names.one(x["who"], "found_out_false.who", True))]
    names.bad += [f"There is no fact {i or '(empty)'}. Use an id from prepare_scene, or put new information in new_facts." for i in {x[1] for x in learned + wrong} | {(u["fact"].split() or [""])[0] for u in s["uses"]} if i not in book["facts"]]
    facts = _facts(book, s["new_facts"], names); slips = []
    for u in s["uses"]:
        w, i = names.one(u["who"], "uses.who", True), (u["fact"].split() or [""])[0]
        if not w or i not in book["facts"]: continue
        quote = f" The line: \"{C._clean(u['line'], 240)}\"" if C._clean(u["line"]) else ""; others = _names(book, [x for x in book["facts"][i]["known"] if knows(book["facts"][i], x)])
        if not knows(book["facts"][i], w) and (w, i) not in {(a, b) for a, b, _ in learned}:
            slips.append((w, i)); notes.append({"kind": "knowledge", "who": nm(book, w), "note": f"{nm(book, w)} does not know this yet: {_line(book, i)} Known so far by {', '.join(others) or 'nobody'}.{quote}"})
        if w not in present: notes.append({"kind": "presence", "who": nm(book, w), "note": f"{nm(book, w)} acts on something here but is not listed as present.{quote}"})
    for f in facts:
        if why := C.clash(book, f): notes.append({"kind": "record", "who": nm(book, f["s"]), "note": _plain(why)})
        elif not f["replaces"] and f["holds"]:
            notes += [{"kind": "compare", "who": nm(book, f["s"]), "note": f"'{f['text']}' is close to {_line(book, i)} Can both be true?"} for i, same in C.alike(book, f)[:2] if not same]
    if pov and pov not in present: notes.append({"kind": "presence", "who": nm(book, pov), "note": f"The scene is told by {nm(book, pov)}, who is not listed as present."})
    C._refuse(names.bad); return book, names, notes, dict(present=present, pov=pov, learned=learned, wrong=wrong, facts=facts, slips=slips)

def _still(book, s, at):
    """The question every scene should survive. Only a question: some scenes earn their stillness."""
    if at["learned"] or at["wrong"] or s["changes"] or s["relationships"]: return []
    return ["Nobody learns anything, changes their mind or sees someone differently here. What is different for " + (nm(book, at["pov"]) if at["pov"] else "anyone") + " when the scene ends?"]

def check(book_id, scene, author_is_done=False, at_scene=None):
    book, _, notes, at = _read(as_of(load(book_id), at_scene), scene); quiet = _still(book, scene, at)
    if any(n["kind"] in BLOCKING for n in notes): step = "Tell the author about the notes and let them decide."
    elif author_is_done: step = "NOT SAVED YET. Nothing stands in the way and the author is done: call save_scene now with the same details, then answer."
    else: step = "Nothing contradicts the record. Tell the author it holds" + (", and mention the notes." if notes else ".")
    return {"book_id": book_id, "saved": False, "notes": notes, "questions_for_the_author": quiet + [q for w in at["present"][:3] for q in questions(book, w, 1)], "next": step}

def save_scene(book_id, title, summary, scene, author_agrees=False):
    before = load(book_id); book, names, notes, at = _read(before, scene); n = len(book["scenes"]) + 1
    open_ = [x["note"] for x in notes if x["kind"] in BLOCKING]
    if open_ and not author_agrees: raise StoryError("Nothing was saved. The author decides these first: change the draft, or keep it as written (author_agrees: true, and the record will follow the draft).\n- " + "\n- ".join(open_))
    for w, i in at["slips"]: book["facts"][i]["known"][w] = {"turn": n, "how": "The author's choice"}
    for w, i, how in at["learned"]:
        if not knows(book["facts"][i], w): book["facts"][i]["known"][w] = {"turn": n, "how": how or f"Scene {n}"}
    for w, i in at["wrong"]:
        if knows(book["facts"][i], w): book["facts"][i]["known"][w]["until"] = n
    for f in at["facts"]:
        if C.clash(book, f): _correct(book, _settled(book, f), f); continue       # the author overruled the record
        if not f["replaces"] and any(same for _, same in C.alike(book, f)): continue
        i = _put(book, f, n); old = book["facts"].get(f["replaces"])
        if old:  # true until now; whoever has not heard still believes it
            old.update(holds=False, ended=n)
            for w in book["facts"][i]["known"]:
                if knows(old, w): old["known"][w]["until"] = n
    for x in scene["changes"]:
        w = names.one(x["who"], "changes.who", True)
        if w and C._clean(x["now"]): book["changes"].append({"scene": n, "who": w, "side": x["side"], "was": book["profiles"][w].get(x["side"], ""), "now": C._clean(x["now"]), "because": C._clean(x["because"], 300)}); book["profiles"][w][x["side"]] = C._clean(x["now"])
    _relate(book, scene["relationships"], names, n); C._refuse(names.bad)
    book["scenes"].append({"n": n, "title": C._clean(title, 120), "summary": C._clean(summary, 900), "pov": at["pov"], "present": at["present"]})
    _save(book, before)
    return {"book_id": book_id, "saved": True, "scene": n, "questions_for_the_author": {nm(book, w): q for w in at["present"] if (q := questions(book, w, 1))}}


# ---------- the author's own copy ----------
def bible(book_id):
    """The whole record as Markdown, to keep outside this server."""
    book = load(book_id); out = [f"# {book['title']}", "", book["premise"], ""]
    for w, sides in book["profiles"].items():
        out += [f"## {nm(book, w)}", "", book["entities"][w]["note"], ""] + [f"- **{k.capitalize()}:** {v}" for k, v in sides.items() if v]
        for head, lines in (("On record", [f["text"] for f in _true(book).values() if f["s"] == w]), ("Wrong about", [x.split(" ", 1)[1] for x in _wrong_about(book, w)]), ("Only they know", [book["facts"][i]["text"] for i in _only_they_know(book, w)]),
                            ("How they see others", [f"{o}: {v['now']}" for o, v in _views(book, w).items()]), ("How they have changed", [f"Scene {c['scene']}, {c['side']}: {c['now']} ({c['because']})" for c in book["changes"] if c["who"] == w])):
            if lines: out += ["", f"**{head}**", ""] + [f"- {x}" for x in lines]
        out.append("")
    if book["scenes"]: out += ["## Scenes", ""] + [f"{s['n']}. **{s['title']}** {s['summary']}" for s in book["scenes"]]
    return {"book_id": book_id, "markdown": "\n".join(out).strip() + "\n"}
