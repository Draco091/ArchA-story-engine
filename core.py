"""Story core: the knowledge graph, who knows what, the rules, and storage. It never calls an AI model and needs no key.

In ChatGPT or Gemini the chat's own model plays the world and every character, on the player's account. This module
hands that model a brief in which each character has only what they know, then checks what comes back against the graph.
"""
import base64, difflib, json, math, os, re, secrets, sqlite3, time
import numpy as np
import rules as R
import table as T

DB = os.environ.get("STORY_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "stories.db"))
KEEP_DAYS = int(os.environ.get("KEEP_DAYS", "90"))
DAILY_WRITES = int(os.environ.get("DAILY_WRITES", "5000"))
TOP_K, UNDO = 12, 20
WEIGHT = {"routine": 0, "notable": 1, "major": 2, "defining": 3}
ASK = {"often": 1, "important": 2, "rarely": 3}
PROFILE = ("temperament", "values", "wants", "fears", "never", "voice")


class StoryError(Exception):
    """A message that is safe and useful to show the player or the model."""


# ---------- graph ----------
num = lambda i: int("".join(c for c in i if c.isdigit()) or 0)
nm = lambda st, e: st["entities"].get(e, {}).get("name", e)
def knows(f, who): k = f["known"].get(who); return bool(k) and "until" not in k
def scope(st, who): return {i: f for i, f in st["facts"].items() if knows(f, who)}
def known_by(st, ids, turn, how): return {w: {"turn": turn, "how": how} for w in ids if w in st["profiles"]}
def together(st):
    here = st["where"].get(st["main"]); return [p for p in st["profiles"] if here and p != st["main"] and st["where"].get(p) == here]

def _fold(t): return t.casefold().replace("\u200c", " ").replace("\u064a", "\u06cc").replace("\u0643", "\u06a9")
def stems(t):
    """Crude stems that work across languages: words of three letters or more, cut to five."""
    return {w[:5] for w in re.findall(r"\w+", _fold(t)) if len(w) > 2}

def _near(facts, seeds):
    """Personalised PageRank over the edges this person knows. Edges they do not know never enter the walk."""
    adj = {}
    for f in facts.values():
        adj.setdefault(f["s"], [])
        if f["o"] and f["o"] != f["s"]: adj[f["s"]].append(f["o"]); adj.setdefault(f["o"], []).append(f["s"])
    if not adj: return {}
    ids = list(adj); at = {x: i for i, x in enumerate(ids)}
    base = np.zeros(len(ids))
    for s in seeds:
        if s in at: base[at[s]] = 1
    base = base / base.sum() if base.sum() else np.full(len(ids), 1 / len(ids))
    M = np.zeros((len(ids), len(ids)))
    for a, bs in adj.items():
        if bs:
            for b in bs: M[at[b], at[a]] += 1 / len(bs)
        else: M[:, at[a]] = base
    p = base
    for _ in range(25): p = .25 * base + .75 * M @ p
    p = p / (p.max() or 1)
    return {x: float(p[i]) for x, i in at.items()}

def retrieve(st, who, seeds, query="", qvec="", k=TOP_K):
    """Graph RAG, limited to what `who` knows: similarity + closeness in their own graph + recency."""
    facts = scope(st, who)
    if len(facts) <= k: return sorted(facts, key=num)
    near = _near(facts, [who, *seeds]); n = max(1, len(st["turns"]))
    words = {i: stems(f["text"]) for i, f in facts.items()}; df = {}
    for ws in words.values():
        for w in ws: df[w] = df.get(w, 0) + 1
    idf = lambda ws: sum(math.log(1 + len(facts) / df.get(w, .5)) for w in ws)
    qw = stems(query); q = np.frombuffer(base64.b64decode(qvec), np.int8).astype(float) if qvec else None
    def score(i):
        f = facts[i]
        if q is not None and f["vec"]:
            v = np.frombuffer(base64.b64decode(f["vec"]), np.int8).astype(float); sim = max(0, float(v @ q / ((np.linalg.norm(v) * np.linalg.norm(q)) or 1)))
        else: sim = idf(words[i] & qw) / (math.sqrt(idf(words[i]) * idf(qw)) or 1)
        prox = (near.get(f["s"], 0) + near.get(f["o"] or f["s"], 0)) / 2
        return .5 * sim + .35 * prox + .15 * f["known"][who]["turn"] / n
    return sorted(sorted(facts, key=lambda i: -score(i))[:k], key=num)

# ---------- people ----------
# What is lasting about a person is an ordinary fact with an aspect, so it is scoped, retrieved and undone like any other.
# The record wins: nothing that disagrees with it is saved, unless it says which fact it replaces.
ASPECTS = ("looks", "age", "origin", "home", "work", "family", "past", "habit", "likes", "skill", "belief")
ONE = ("age", "origin", "home", "work")   # a person has one of these at a time
FIXED = ("age", "origin", "past")         # and these cannot change
STEPS = (1, 2, 4, 6, 9)                   # shared moments at which a new side of someone is due
KNOWN = (1, 3, 6, 10, 15)                 # and at which two people know each other better
SHOWN = 4                                 # absent people who act in the same scene
ASPECT_RULE = ("aspect: for a lasting trait of a person (" + ", ".join(ASPECTS) + "), otherwise none. A person has one age, origin, home and work. replaces: the id of the existing fact this one ends, only when something truly changed in this scene; otherwise empty. "
  "Everything on record about a person stays true: never contradict it, build on it.")
BOND_RULE = ("bonds: for each person who was with the main character and shared something with them that they will remember. moment: what passed between the two, one plain sentence both would agree on. feels: what stays with this person, in their own words, first person and specific to them: a suspicion, a debt, an image, a grudge, a hope. Never just that they trust or like someone more. "
  "shift: -2 to 2, how far it moves their trust; mostly 0 or 1, and people with a grudge move slowly.")

def bond(st, w):
    all_ = st["profiles"][w].setdefault("bond", {})
    b = all_.setdefault(st["main"], {"met": 0, "times": 0, "trust": 0, "moments": []}); m = st["main"]
    b["before"] = named(st, m, st["entities"][w]["note"]) or named(st, w, st["entities"][m]["note"]) or any(f["turn"] == 0 and f["holds"] and knows(f, w) and knows(f, m) and ({f["s"], f["o"]} == {w, m} or named(st, m, f["text"]) and named(st, w, f["text"])) for f in st["facts"].values())
    return b
def close(b): return "have a history from before" if b.get("before") and b["times"] < 3 else ("strangers", "just met", "getting to know each other", "know each other", "know each other well", "know each other to the bone")[sum(b["times"] >= s for s in KNOWN)]
def warmth(b): t = b["trust"]; return "hostile" if t <= -5 else "wary" if t < 0 else "undecided" if t < 2 else "warm" if t < 6 else "devoted"
def bind(st, items, n):
    here = {w for t in st["turns"][-1:] for e in t["events"] for w in e["seen_by"]}
    for x in items:
        w = x["who"]
        if w not in st["profiles"] or w == st["main"] or w not in here or not x["moment"]: continue
        b = bond(st, w); b["met"] = b["met"] or n; b["times"] += 1; s = max(-2, min(2, int(x["shift"]))); b["trust"] = max(-10, min(10, b["trust"] + s))
        b["moments"].append({"turn": n, "text": x["moment"][:240], "feels": x["feels"][:240], "shift": s})
        if len(b["moments"]) > 14: b["moments"].remove(min(b["moments"][:-4], key=lambda m: (abs(m["shift"]), m["turn"])))  # small old things fade first
def memories(st, w):
    b = bond(st, w); return [f"{m['text']} ({m['feels']})" for m in b["moments"]]
def about(st, w, who=None):
    """The record of one person: true, current, and known to `who` if given."""
    got = [i for i, f in st["facts"].items() if f["holds"] and f["s"] == w and (who is None or knows(f, who))]
    return sorted(got, key=lambda i: (not st["facts"][i].get("a"), num(i)))[:16]
def line(st, i): f = st["facts"][i]; return f"{i} " + (f"({f['a']}) " if f.get("a") else "") + f["text"]
def deepen(st):
    """People with the hero who have earned a new side: more shared moments than the hero knows things about them."""
    out = []
    for w in together(st):
        b = bond(st, w); gap = sum(b["times"] >= s for s in STEPS) - sum(bool(f.get("a")) and f["s"] == w and knows(f, st["main"]) and f["known"][st["main"]]["turn"] > 0 for f in st["facts"].values())
        if gap > 0: have = {st["facts"][i].get("a") for i in about(st, w)}; out.append((gap, w, [a for a in ASPECTS if a not in have or a not in ONE][:6]))
    return [(w, free) for _, w, free in sorted(out, key=lambda x: -x[0])[:2]]
def deepen_text(st):
    return " ".join(f"{nm(st, w)} and the main character {close(bond(st, w))}. Let one new true side of {nm(st, w)} show in this scene, through something they do, own, avoid or let slip, never as a speech about themselves, and record it as a fact with an aspect (for example {', '.join(free)}).{_closed(st, w)}" for w, free in deepen(st))
def _closed(st, w):
    own = [i for i in about(st, w, w) if st["facts"][i].get("a") and not knows(st["facts"][i], st["main"])][:3]
    return " Or let the hero learn one of these, if they would let it show by now: " + "; ".join(line(st, i) for i in own) + "." if own else ""
def named(st, i, t):
    words = [w for w in _fold(nm(st, i)).split() if len(w) > 2 and w not in ("the", "old")]; t = set(re.findall(r"\w+", _fold(t))); return bool(words) and (words[0] in t or len(words) > 1 and words[-1] in t)
def mindless(st):
    """People the hero has just met, face to face, who have no mind of their own yet."""
    return [i for i in st["turns"][-1].get("met", []) if i in st["entities"] and i not in st["profiles"] and i not in st.get("dead", [])][:2]
def met(st, events, find=lambda x: x):
    """People without a mind who were really there with the hero. Being talked about is not being there."""
    ids = [find(w) for e in events for w in e["seen_by"] if st["main"] in [find(x) for x in e["seen_by"]]]
    return [i for i in dict.fromkeys(ids) if i in st["entities"] and st["entities"][i]["kind"] == "person" and i not in st["profiles"] and i not in st.get("dead", [])]
def awake(st):
    """Who acts in this scene: everyone with the hero, and in turn those elsewhere, longest idle first."""
    here = set(together(st)) | {a["id"] for a in st.get("party", [])}; last = lambda w: max((t["n"] for t in st["turns"] if w in t["minds"]), default=0)
    return [w for w in st["profiles"] if w in here] + sorted([w for w in st["profiles"] if w not in here and w != st["main"]], key=last)[:SHOWN]
def alike(st, f):
    """Current facts that speak of the same thing as this one, and whether it only repeats one."""
    drop = stems(nm(st, f["s"])) | stems(nm(st, f["o"]) if f["o"] else ""); w = stems(f["text"]) - drop; out = []
    for i, g in st["facts"].items():
        if not g["holds"] or not w or not {g["s"], g["o"]} & {f["s"]}: continue
        v = stems(g["text"]) - drop - stems(nm(st, g["o"]) if g["o"] else ""); both = len(w & v)
        if v and both >= 2 and both / min(len(w), len(v)) >= .5: out.append((i, both / max(len(w), len(v)) >= .85))
    return out
def clash(st, f):
    """Why this fact cannot be saved as it is, or an empty string."""
    old = st["facts"].get(f.get("replaces") or ""); a = f.get("a", "")
    if old and (old["s"] != f["s"] or not old["holds"]): return f"replaces {f['replaces']} is not a current fact about {nm(st, f['s'])}."
    if old and old.get("a") in FIXED: return f"{nm(st, f['s'])}'s {old['a']} cannot change: '{old['text']}'."
    if old or not f["holds"]: return ""
    have = [i for i, g in st["facts"].items() if g["holds"] and g["s"] == f["s"] and g.get("a") == a] if a in ONE else []
    return f"{nm(st, f['s'])}'s {a} is already settled by {have[0]} ('{st['facts'][have[0]]['text']}'), so '{f['text']}' cannot be added. Keep to the record" + ("." if a in FIXED else f", or set replaces to {have[0]} if it changed in this scene.") if have else ""
def admit(st, w, p):
    """Give someone a mind. From here on they want things and act like the starting cast."""
    st["profiles"][w] = {k: p[k] for k in (*PROFILE, "toward_main", "plan")}; st["where"][w] = p.get("at") or st["where"].get(st["main"], "")
    st["seen"][w] = [e["text"] for t in st["turns"][-1:] for e in t["events"] if named(st, w, e["text"])][-4:]; bond(st, w)["met"] = len(st["turns"])
def folk(st):
    """Everyone the hero has met, as the hero knows them. Safe to show."""
    main = st["main"]; out = []
    for w in [*st["profiles"], *st.get("graves", {})]:
        if w == main: continue
        p = st["profiles"].get(w) or st["graves"][w]; b = bond(st, w) if w in st["profiles"] else p.get("bond", {}).get(main) or {"times": 0, "trust": 0, "moments": [], "met": 0}; last = [t["n"] for t in st["turns"] if any(main in e["seen_by"] and (w in e["seen_by"] or named(st, w, e["text"])) for e in t["events"])]
        if not last: continue
        out.append({"id": w, "name": nm(st, w), "who": st["entities"][w]["note"], "dead": w not in st["profiles"], "here": w in together(st), "companion": next((a["role"] for a in st.get("party", []) if a["id"] == w), ""), "close": close(b), "seems": warmth(b) if b["times"] else "", "last": max(last),
                    "known": [{"aspect": st["facts"][i].get("a", ""), "text": st["facts"][i]["text"]} for i in st["facts"] if st["facts"][i]["s"] == w and knows(st["facts"][i], main)], "moments": [{"turn": m["turn"], "text": m["text"]} for m in b["moments"]]})
    return sorted(out, key=lambda x: (x["dead"], not x["here"], -x["last"]))

def company(st, r, n, turn):
    """Who joins, who leaves, and any market, once a turn is settled."""
    def leave(i, why):
        a = next((x for x in st["party"] if x["id"] == i), None)
        if a: st["party"].remove(a); turn["notes"].append(f"{a['name']} {why}")
    for i in r["companions_leave"]: leave(i, "leaves your company.")
    foes = {f["name"] for f in st["foes"]}
    if not st.get("over"):
        for j in r["companions_join"]:
            i = j["who"]; near = st["where"].get(i) in (st["where"].get(st["main"]), st["turns"][-2]["place"])
            if i in st["profiles"] and i != st["main"] and near and nm(st, i) not in foes and len(st["party"]) < R.MAX_PARTY and i not in [a["id"] for a in st["party"]]:
                st["where"][i] = st["where"].get(st["main"]); st["party"].append(R.ally(i, nm(st, i), j["role"], st["hero"]["level"])); turn["notes"].append(f"{nm(st, i)} joins you as a {j['role']}.")
    if r["market"] != "none" and not (st["foes"] or st.get("dying") or st.get("over")): R.open_market(st, r["market_name"], r["market"] == "special", n)
    R.close_market(st, n)
def market_hint(st, n):
    h = st["hero"]; wait = n - h["market"]
    if st.get("foes") or st.get("after") or st.get("market"): return ""
    return "A special market is due: a night fair, a smuggler's barge, a pedlar who should not exist, something that fits this world" + (" and trades in fate." if R.mode(h) == "fate" else ".") + " Let a sign of it reach the hero soon, and open it (market: special) when they go there." if wait >= (6 if h["fate"] == 0 else 9) else ""

def bury(st, ids):
    """The dead leave the cast. What they knew stays in the graph, and in the story."""
    for i in ids:
        if i in st["profiles"] and i != st["main"]: st.setdefault("graves", {})[i] = st["profiles"].pop(i); st["where"].pop(i, None); st.setdefault("dead", []).append(i); st["party"] = [a for a in st.get("party", []) if a["id"] != i]

def quiet(st):
    """True after a beat the character played alone: the world should bring something to their door."""
    return st["turns"][-1]["by"] == "character"

def remember(st, events):
    for e in events:
        for w in e["seen_by"]:
            if w in st["profiles"]: st["seen"][w] = (st["seen"].get(w, []) + [e["text"]])[-8:]

def judge(st, d):
    if st.get("after"): d.update(ask=False, would_do="comes round, alive"); st["pending"] = d; return
    d["ask"] = WEIGHT[d["weight"]] >= ASK[st["ask_me"]] or bool(st.get("foes")) and st["ask_me"] != "rarely"  # a fight is the player's
    st["pending"] = d
def text(o): return o["text"] if isinstance(o, dict) else o

def apply(st, action, by, minds, r, vecs=None):
    """Write one resolved turn into the graph. Everything here is in ids."""
    n = len(st["turns"]) + 1
    for w, m in minds.items(): st["profiles"][w].update(plan=m["plan"], toward_main=m["toward_main"])
    for t in r["threads"]:
        if 1 <= t["n"] <= len(st["threads"]): st["threads"][t["n"] - 1]["now"] = t["now"]
    ids = {}; en = max(map(num, st["entities"])); fn = max(map(num, st["facts"]))
    for e in r["entities"]:
        if e["id"] in st["entities"]: continue
        en += 1; ids[e["id"]] = f"e{en}"; st["entities"][f"e{en}"] = {"name": e["name"], "kind": e["kind"], "note": e["note"], "turn": n}
    res = lambda x: x if x in st["entities"] else ids.get(x, "")
    for i, f in enumerate(r["facts"]):
        if not res(f["s"]): continue
        fn += 1; st["facts"][f"f{fn}"] = {"s": res(f["s"]), "p": f.get("p", ""), "o": res(f["o"]), "text": f["text"], "holds": f["holds"], "turn": n, "vec": vecs[i] if vecs else "", "known": known_by(st, [*f["known_by"], *([res(f["s"])] if f.get("a") and f["holds"] else [])], n, f"Turn {n}"), **({"a": f["a"]} if f.get("a") else {})}
        old = st["facts"].get(f.get("replaces") or "")
        if old:  # it was true once; whoever has not heard still believes it
            old.update(holds=False, ended=n)
            for w in st["facts"][f"f{fn}"]["known"]:
                if knows(old, w): old["known"][w]["until"] = n
    for l in r["learned"]:
        f = st["facts"].get(l["fact"])
        if f and l["who"] in st["profiles"] and not knows(f, l["who"]): f["known"][l["who"]] = {"turn": n, "how": l["how"]}
    for d in r["dropped"]:
        f = st["facts"].get(d["fact"])
        if f and knows(f, d["who"]): f["known"][d["who"]]["until"] = n
    was = st["where"].get(st["main"])
    for m in r["moves"]:
        if m["who"] in st["profiles"] and res(m["place"]): st["where"][m["who"]] = res(m["place"])
    for a in st.get("party", []):  # companions follow the hero
        if a["id"] not in {m["who"] for m in r["moves"]} and st["where"].get(a["id"]) == was: st["where"][a["id"]] = st["where"].get(st["main"])
    there = r["met"] if "met" in r else met(st, r["events"], res)
    events = [{"text": e["text"], "seen_by": [w for w in e["seen_by"] if w in st["profiles"]]} for e in r["events"]]
    remember(st, events); st["time"] = r["time"]
    turn = {"n": n, "title": r["title"], "time": r["time"], "place": st["where"].get(st["main"], ""), "by": by, "action": action, "events": events,
            "minds": {w: {k: m[k] for k in ("does", "says", "because")} for w, m in minds.items()}, "met": there, "at": time.time()}
    st["turns"].append(turn); bind(st, r.get("bonds", []), n); return turn


# ---------- what the player may see ----------
def view(st, turns):
    """Everything a client may see. Built only from what the main character perceives and knows."""
    main = st["main"]; d = st["pending"]; p = st["profiles"][main]
    out = {"story_id": st["id"], "title": st["title"], "language": st["language"],
           "main_character": {"name": nm(st, main), "who": st["entities"][main]["note"], "temperament": p["temperament"], "voice": p["voice"], "wants": p["wants"], "on_record": [st["facts"][i]["text"] for i in about(st, main, main) if st["facts"][i].get("a")]},
           "time": st["time"], "place": nm(st, st["where"].get(main, "")),
           "with_them": [{"name": nm(st, w), "who": st["entities"][w]["note"], "speaks": st["profiles"][w].get("voice", ""), "on_record": [st["facts"][i]["text"] for i in about(st, w, main) if st["facts"][i].get("a")], "between_you": [m["text"] for m in bond(st, w)["moments"][-3:]]} for w in together(st)],
           "beats": [{"turn": t["n"], "scene": t["title"], "decided_by": t["by"], "main_character_did": t["action"], **({"dice": t["roll"]["line"]} if t.get("roll", {}).get("line") else {}), **({"changes": t["notes"]} if t.get("notes") else {}), "perceived": [e["text"] for e in t["events"] if main in e["seen_by"]]} for t in turns],
           "main_character_knows": [st["facts"][i]["text"] for i in st.get("knows_now", []) if i in st["facts"] and knows(st["facts"][i], main)],
           "waiting_for_player": bool(d and d["ask"]), "decision": None}
    if st.get("hero"): out["stakes"] = R.mode(st["hero"])
    if st.get("dying") or st.get("after") or st.get("over"): pass
    elif d and d["ask"]: out["decision"] = {"question": d["question"], "stakes": d["stakes"], "options": [(text(o) + " " + R.odds_text(R.odds(st, o))).strip() for o in d["options"]]}
    elif d: out["about_to"] = d["would_do"]
    if st.get("hero"):
        out["status"] = R.status(st["hero"]); up = R.level_choice(st["hero"])
        if st.get("foes"): out["fight"] = [f"{f['name']}: {R.shape(f)}" for f in st["foes"]]
        if st.get("party"): out["companions"] = [R.mate_line(a) for a in st["party"]]
        if st.get("market"): out["market"] = {"name": st["market"]["name"], "special": st["market"]["special"], "gold": st["hero"]["gold"], "for_sale": [f"{q['name']}: {q['price']} gold" for q in st["market"]["stock"] if q["left"]]}
        if st.get("dying"): out["dying"] = R.dying(st); out["waiting_for_player"] = True
        if st.get("after"): out["about_to"] = "come round" if st["after"] == "stable" else "die"; out["waiting_for_player"] = False
        if st.get("over"): out["over"] = "The hero is dead and the adventure has ended."; out["waiting_for_player"] = False
        if up and not (st.get("dying") or st.get("after") or st.get("over")): out["level_up"] = {"to_level": up["to_level"], "ask": up["ask"], "options": [f"{o['name']}: {o['text']}" for o in up["options"]]}
    return out


# ---------- store ----------
def _db():
    c = sqlite3.connect(DB, timeout=20)
    c.executescript("create table if not exists stories(id text primary key, data text, updated real);"
                    "create table if not exists undo(id text, n integer, data text, primary key(id,n));"
                    "create table if not exists usage(day text primary key, turns integer);"
                    "create table if not exists meta(k text primary key, v text);")
    return c
def _secret():
    with _db() as c:
        c.execute("insert or ignore into meta values('secret',?)", (secrets.token_hex(32),)); return c.execute("select v from meta where k='secret'").fetchone()[0]
def load(sid):
    with _db() as c: r = c.execute("select data from stories where id=?", (sid,)).fetchone()
    if not r: raise StoryError("There is no story with that id. It may have been deleted, or the id is mistyped.")
    st = json.loads(r[0])
    if st.get("hero"):  # adventures from before companions, death and markets
        for k, v in (("fate", 1), ("deeds", 0), ("fate_bought", 0), ("market", 0)): st["hero"].setdefault(k, v)
        st.setdefault("party", [])
    return st
def save(st, before=None):
    now = time.time()
    with _db() as c:
        if before:
            n = len(before["turns"]); c.execute("insert or replace into undo values(?,?,?)", (st["id"], n, json.dumps(before, ensure_ascii=False)))
            c.execute("delete from undo where id=? and n not in (select n from undo where id=? order by n desc limit ?)", (st["id"], st["id"], UNDO))
        c.execute("insert or replace into stories values(?,?,?)", (st["id"], json.dumps(st, ensure_ascii=False), now))
        if st.get("dying") or st.get("over") or st.get("after") and R.mode(st["hero"]) != "story": c.execute("delete from undo where id=?", (st["id"],))  # nobody takes back a fall
        old = now - KEEP_DAYS * 86400
        c.execute("delete from undo where id in (select id from stories where updated<?)", (old,)); c.execute("delete from stories where updated<?", (old,))
def spend(limit, key="", what="The story service has reached today's limit. It opens again tomorrow."):
    day = time.strftime("%Y-%m-%d", time.gmtime()) + key
    with _db() as c:
        used = (c.execute("select turns from usage where day=?", (day,)).fetchone() or [0])[0]
        if used >= limit: raise StoryError(what)
        c.execute("insert or replace into usage values(?,?)", (day, used + 1))
def listing():
    """Stories played in the Mana app. Stories played from a chat are private to whoever holds their id."""
    with _db() as c: got = c.execute("select data, updated from stories order by updated desc").fetchall()
    return [{"id": s["id"], "title": s["title"], "main": nm(s, s["main"]), "turns": len(s["turns"]), "waiting": bool(s["pending"] and s["pending"]["ask"]), "over": bool(s.get("over")), "updated": u} for s, u in ((json.loads(d), u) for d, u in got) if s.get("engine") != "chat"]
def delete(sid):
    load(sid)
    with _db() as c: c.execute("delete from stories where id=?", (sid,)); c.execute("delete from undo where id=?", (sid,))
def undo(sid):
    with _db() as c: r = c.execute("select n, data from undo where id=? order by n desc limit 1", (sid,)).fetchone()
    if not r: load(sid); raise StoryError("A fall cannot be taken back. Only death saves and Tokens of Fate decide it." if load(sid).get("dying") or load(sid).get("after") or load(sid).get("over") else "There is nothing to take back.")
    st = json.loads(r[1]); save(st)
    with _db() as c: c.execute("delete from undo where id=? and n=?", (sid, r[0]))
    return view(st, st["turns"][-1:])
def scene(st):
    """The scene that was just played, without what the chat already has from the brief."""
    v = view(st, st["turns"][-1:]); v.pop("main_character_knows"); v["main_character"] = v["main_character"]["name"]
    v["now"] = "Tell this scene in " + st["language"] + ", 200 to 400 words" + (", after one short line with the dice and before one with the status and changes" if st.get("hero") else "") + ", then " + ("say that the adventure ends here, in one quiet line. Offer to roll a new hero." if st.get("over") else "tell them the hero is dying: they can roll a death save" + (" or spend a Token of Fate to refuse death" if st["hero"]["fate"] else "") + ". Then stop." if st.get("dying") else "ask the question and stop." if v["waiting_for_player"] else "say what they are about to do, and that the player can continue or step in.")
    return v

# ---------- hero ----------
def roll_hero(cls, species):
    """Throw the dice for a new hero. The code proves these are the scores that were rolled."""
    sets, got = R.roll_scores(); cls, species = cls.lower(), species.lower(); put = R.place(cls, got); code = "-".join(map(str, sorted(got, reverse=True)))
    h = R.make(cls, species, put)
    return {"class": cls, "species": species, "rolled": [f"{' '.join(map(str, s[:3]))} ({s[3]}) = {t}" for s, t in zip(sets, got)], "dice": sets, "scores": got, "suggested": put, "hero_code": f"{code}-{R.sign(_secret(), code)}",
            "starts_with": R.sheet(h), "trinket": T.trinket(), "dm_says": T.reaction(put), "now": "Tell the six rolls (4d6, lowest dropped) with a reaction, the suggested placement in a line or two, and the trinket they find in their pocket. Ask if they want to swap any scores or roll again, and stop."}
def seat(h, stakes="fate", trinket=""):
    """Put the finished hero at the table: how death works, and the odd thing in their pocket."""
    R.set_stakes(h, stakes); t = _clean(trinket, 120)
    if t and t not in h["items"]: h["items"].append(t)
    return h
def make_hero(cls, species, scores, code):
    parts = str(code).split("-"); body, sig = "-".join(parts[:-1]), parts[-1]
    if R.sign(_secret(), body) != sig: raise StoryError("hero_code is not valid. Call roll_hero and use its hero_code unchanged.")
    try: want = sorted((int(scores[a]) for a in R.ABILITIES), reverse=True)
    except (KeyError, TypeError, ValueError): raise StoryError("scores needs a number for each of the six abilities.")
    if "-".join(map(str, want)) != body: raise StoryError(f"The scores must be exactly the ones rolled ({body.replace('-', ', ')}), each used once.")
    if cls.lower() not in R.CLASSES or species.lower() not in R.SPECIES: raise StoryError("That class or species is not in these rules.")
    return R.make(cls.lower(), species.lower(), scores)
def hero_sheet(sid):
    st = load(sid)
    if not st.get("hero"): raise StoryError("This story was started before heroes had sheets.")
    return {"story_id": sid, "name": nm(st, st["main"]), "status": R.status(st["hero"]), **R.sheet(st["hero"])}
def _alive(st):
    if st.get("over"): raise StoryError("The hero is dead and this adventure is over. Offer to roll a new hero for a new one.")
    if st.get("dying"): raise StoryError("The hero is dying. Ask the player to roll a death save or spend a Token of Fate, then call death_save.")
def death_save(sid, choice):
    st = load(sid)
    if not st.get("dying"): raise StoryError("The hero is not dying.")
    got = R.death(st, choice)
    if not got: raise StoryError("There is no Token of Fate left. Roll the death save.")
    if st["after"]: st["pending"].update(ask=False, would_do="comes round, alive" if st["after"] == "stable" else "dies")
    elif not st["dying"]: st["pending"]["ask"] = True
    save(st); v = view(st, []); out = {"story_id": sid, **got, **{k: v[k] for k in ("dying", "decision", "fight", "companions", "status", "about_to") if v.get(k)}}
    out["now"] = "Show the roll and the count in two or three tense lines, then ask for the next one and stop. One roll per user message." if st["dying"] else "Say what happened in two or three lines. Then call prepare_turn at once, with an empty action, and play the scene that follows." if st["after"] else "Say how they get back up in two or three lines, then ask the question and stop."
    return out
def buy(sid, item):
    st = load(sid); _alive(st)
    if not st.get("hero"): raise StoryError("This story has no markets.")
    got = R.buy(st, item)
    if isinstance(got, str): raise StoryError(got)
    save(st); return {"story_id": sid, **got, "status": R.status(st["hero"]), "market": view(st, []).get("market")}
def level_up(sid, choice):
    st = load(sid); _alive(st); h = st.get("hero"); up = R.level_choice(h) if h else None
    if not up: raise StoryError("The hero does not have enough XP for the next level yet.")
    got = R.level_up(h, st["seed"], choice)
    if not got: raise StoryError("Choose one of: " + ", ".join(o["name"] for o in up["options"]) + ".")
    R.grow(st); save(st); return {"story_id": sid, **got, "status": R.status(h), "level_up": R.level_choice(h)}
def pick(st, action):
    """The offered option the player chose, by its text or its number."""
    os_ = [o for o in (st["pending"] or {}).get("options", []) if isinstance(o, dict)] if (st["pending"] or {}).get("ask") else []; a = _fold(re.sub(r"\s*\[[^\]]*\]\s*$", "", action)).strip(" .")
    g = re.fullmatch(r"(?:option\s*)?([1-4])", a)
    if g and int(g[1]) <= len(os_): return os_[int(g[1]) - 1]
    near = difflib.get_close_matches(a, [_fold(o["text"]).strip(" .") for o in os_], 1, .85); return next((o for o in os_ if near and _fold(o["text"]).strip(" .") == near[0]), None)

CHECK_RULE = ("Which roll the action takes, decided before you see any dice. 'none' when it cannot fail or failing would change nothing: talking, walking, anything simply true. 'attack' to strike at someone with intent to harm, in a fight or to start one. "
  "Otherwise the skill the action really uses; a bare ability is a saving throw against something done to them.")
DIFFICULTY_RULE = "easy 10, medium 15 (most things worth a roll), hard 20, very hard 25. By the situation, not by what you want to happen."
OPTION_RULE = ("Exactly 3 short, clearly different courses of action, starting with a verb, each with a cost, none obviously right. check is the roll it takes, 'none' if it cannot fail. Use different checks, and let one suit what the hero is good at. "
  "Name a power only if the hero has it and points left. In a fight: one attack, one clever use of a power, a skill or the ground, and one way out that is not violence.")
GAME_RULE = ("The dice are final. Play exactly the result in the brief: success is success, failure is failure, and failure moves the story somewhere new. Never write damage, HP or XP numbers; the server keeps them.\n"
  "foes_appear: only when a fight truly breaks out at the end of this scene, after some sign of danger; as many as the brief's fair_fight suggests, threat weak, normal, tough or deadly, honest to the story. Blows are first traded in the next scene. A named character can be a foe. More can join a fight. A companion who turns on the hero is a foe too.\n"
  "fight_ends: if the fight stops for another reason than everyone falling, one word such as fled, surrendered or truce, and only when the result allows it.\n"
  "hurt: light or serious only when a failed roll would really injure the hero outside a fight. rest: short or long only if the hero really gets a pause or a night's sleep in this scene. "
  "At 0 HP the stakes of this table decide what happens; never save or kill the hero yourself.\n"
  "companions_join: a character who is there and truly chooses to travel with the hero, for reasons of their own, after being asked or offering; role guardian, striker, healer or mage, whichever suits them. At most 3. In a fight the server rolls for them. They still have their own mind: they argue, refuse, and leave (companions_leave) if the hero crosses their 'never' or breaks their trust.\n"
  "market: common when the hero reaches someone who sells supplies; special only for a rare, strange market that trades in fate, never more than one in many scenes. market_name names it. The server sets goods and prices. Never hand out a Token of Fate yourself.\n"
  "deaths: named characters who truly die in this scene; they do not come back. A beaten foe need not die, and companions die only when the dice say so. "
  "milestone: a few words when the hero achieves something that matters to the whole story, not for every step. items and gold: only when they change hands in the events.")

def set_ask(sid, ask_me):
    st = load(sid); st["ask_me"] = ask_me; n = len(st["turns"])
    if n > 1: judge(st, st["pending"])
    save(st); return {"ask_me": ask_me, "waiting_for_player": st["pending"]["ask"]}
def recall(sid, about):
    st = load(sid); ids = retrieve(st, st["main"], [i for i, e in st["entities"].items() if stems(e["name"]) & stems(about)], about)
    return {"story_id": sid, "language": st["language"], "main_character": nm(st, st["main"]), "knows": [{"what": st["facts"][i]["text"], "how": st["facts"][i]["known"][st["main"]]["how"]} for i in ids]}

WOMEN = "Agnes Beatriz Celeste Dagny Edda Farida Greta Hazel Imogen Joan Katya Lucinda Magda Noor Odile Petra Quilla Rosalind Sunniva Thea Ursula Vilma Winifred Xenia Yara Zelda Adaeze Bronagh Chiyo Philippa".split()
MEN = "Anselm Bruno Cormac Desmond Emeka Fergus Gideon Hamish Ignatius Jonas Kaspar Leopold Matthias Nikolai Osvald Piotr Ruben Stellan Tobias Umberto Viktor Walter Yusuf Zoltan Alasdair Benedikt Dmitri Lorenzo Rafiq Haruto".split()
FAMILY = "Achterberg Brannigan Castellan Dunmore Eriksen Faulkner Grimaldi Holloway Ibarra Jessop Kowalczyk Lindqvist Moreau Nakamura Okafor Prendergast Quist Rasmussen Strand Thackeray Underhill Vasquez Whitlock Yilmaz Zeller Abernathy Bellamy Croft Delacroix Hartnell".split()
def _names(text):
    """Models reach for the same few names every time, so offer fresh ones."""
    if sum(c.isalpha() and ord(c) > 0x24F for c in text) > 5: return "Names: ordinary names from the culture of the premise's language and setting, varied, not the first that come to mind. Give every person a name."
    r = secrets.SystemRandom()
    return ("Names: if the premise gives names, or its language or setting calls for names of a particular culture, use fitting ones. Otherwise take them from here: women "
            + ", ".join(r.sample(WOMEN, 4)) + "; men " + ", ".join(r.sample(MEN, 4)) + "; families " + ", ".join(r.sample(FAMILY, 4)) + ".")



# ---------- played by the chat's own model ----------
SAFE = "Suitable for readers of 13 and up: dark themes are fine, no sexual content, no graphic gore, no instructions for real harm."
BUILD_GUIDE = """Build the world of the adventure, then call create_story once. Do not show or describe any of it to the player: it is full of secrets.
Write in the story language. Refer to people, places and things by their exact names everywhere. """ + SAFE + """
A world of swords, old magic and monsters, in the spirit of classic tabletop adventure, with places, gods and creatures of your own. Never use a published setting or its characters. If the premise is set elsewhere, keep it and bring the magic into it.
An adventure has a place worth exploring, a danger worth fearing and something worth winning. At least one thread leads to something that can be fought, at least one to something that cannot. But the heart is people: who loves, owes, envies, protected or betrayed whom, and what each would lose if it came out. The trouble in the premise is personal to at least three of them, the main character included. Do not lean on ledgers, permits, notices, logs, inspections or keys. Be specific. No stock plots.
main: who the player asked for; otherwise the person the premise is about. Their history and temperament fit the hero's class, species and scores, including what they are bad at.
characters: 3 or 4 others who differ sharply and want things that collide with each other and with the main character. never is a line they will not cross. toward_main is how they honestly feel now. plan is what they are about to do whatever the main character does. At least one starts with the main character, at least one elsewhere. At least two could come to travel and fight beside the main character, for reasons of their own.
world: at least three places, plus the objects, groups or past events that matter. note is one line anyone could see, never a secret; the same goes for people.
table_answers are the player's own words from before the game and are true in this world: put at least one person and one thread into it that grow out of them, and let the trinket matter to one hidden truth.
Every other character has at least two facts with an aspect about themselves, known to themselves and whoever is close to them, so they are somebody before the story starts. aspect is one of: looks, age, origin, home, work, family, past, habit, likes, skill, belief.
facts: 20 to 24, one plain self-contained sentence each. In at least 14 linked_to names a different entity, and every pair of people is linked by at least one. Spread knowledge unevenly: a few facts everyone knows, at least four true ones the main character does not know, at least two false beliefs (is_true false, one held by the main character, written as they would believe it), one true fact with nobody in known_by. The main character knows at most half. Let secrets interlock.
threads: exactly 3 things already in motion that come to a head whether or not the main character acts, at least two driven by a person's plan, one threatening something the main character loves. truth is what is really going on; steps are 4 escalating visible things, the last irreversible. They should pull against each other.
opening_events: 3 to 5 observable events that drop the main character into a live, personal situation. The main character does and says nothing yet. Never explain a secret.
No fight has started yet.
next_*: the first choice, seen only through what the main character knows."""

def _clean(s, cap=600): return " ".join(str(s or "").split())[:cap]
class _Names:
    """Turns the names a model writes into ids, and collects what it got wrong."""
    def __init__(self, st): self.st, self.bad = st, []
    def find(self, x, people=False):
        x = _clean(x); pool = {i: e["name"] for i, e in self.st["entities"].items() if not people or i in self.st["profiles"]}
        if x in pool: return x
        k = _fold(x).strip()
        if k in ("you", "main", "main character", "the main character"): return self.st["main"]
        hit = [i for i, n in pool.items() if _fold(n) == k] or [i for i, n in pool.items() if k and k in _fold(n).split()]
        if not hit: near = difflib.get_close_matches(k, [_fold(n) for n in pool.values()], 1, .85); hit = [i for i, n in pool.items() if near and _fold(n) == near[0]]
        return hit[0] if len(hit) == 1 else ""
    def one(self, x, where, people=False):
        i = self.find(x, people)
        if not i and _clean(x): self.bad.append(f"{where}: '{_clean(x)}' is not the name of a {'character' if people else 'person, place or thing'} in this story.")
        return i
    def many(self, xs):
        """People outside the cast may be mentioned here; they simply hold no knowledge."""
        out = []
        for x in xs:
            if _fold(_clean(x)) in ("everyone", "all", "everybody"): return list(self.st["profiles"])
            i = self.find(x, True)
            if i and i not in out: out.append(i)
        return out

def _tells(st, text, f):
    """Does this text give the fact away? Names do not count, only what is said about them."""
    skip = stems(nm(st, f["s"])) | (stems(nm(st, f["o"])) if f["o"] else set()); w = stems(f["text"]) - skip
    return len(w) >= 3 and len(w & stems(text)) / len(w) >= .7

def _choice(n, problems):
    d = {"question": _clean(n["question"]), "stakes": _clean(n["stakes"]), "options": [{"text": _clean(o["text"], 300), "check": o["check"], "difficulty": o["difficulty"], "power": _clean(o.get("power", ""), 60)} for o in n["options"] if _clean(o["text"])][:4], "would_do": _clean(n["would_do"]), "weight": n["weight"]}
    if not d["question"] or not d["would_do"] or len(d["options"]) < 2: problems.append("next_question, next_would_do and three next_options are needed.")
    return d

def _refuse(problems):
    if problems: raise StoryError("Nothing was saved. Fix these and send the whole call again:\n- " + "\n- ".join(dict.fromkeys(problems[:12])))

def plan(premise, main_character="", ask_me="important", language="", stakes="fate", answers=""):
    if not _clean(premise): raise StoryError("Ask the player what the story is about first.")
    return {"premise": _clean(premise, 3000), "main_character": _clean(main_character) or "your choice", "language": language or "the language of the premise", "ask_me": ask_me, "stakes": stakes, "table_answers": _clean(answers, 2000), "how_to_build": BUILD_GUIDE, "names": _names(premise + language)}

def create(w):
    hero = make_hero(w["hero"]["class_name"], w["hero"]["species"], w["hero"]["scores"], w["hero"]["hero_code"]); seat(hero, w["stakes"], w["trinket"])
    spend(DAILY_WRITES, "/chat"); people = [w["main"], *w["characters"][:5]]; problems = []
    ents = {}; kinds = [(p["name"], "person", p["note"]) for p in people] + [(e["name"], e["kind"], e["note"]) for e in w["world"][:20]]
    for name, kind, note in kinds:
        if _clean(name) and _fold(_clean(name)) not in {_fold(e["name"]) for e in ents.values()}: ents[f"e{len(ents) + 1}"] = {"name": _clean(name, 80), "kind": kind, "note": _clean(note, 300), "turn": 0}
    st = {"id": secrets.token_urlsafe(12), "engine": "chat", "seed": secrets.token_hex(16), "hero": hero, "foes": [], "party": [], "title": _clean(w["title"], 120), "language": _clean(w["language"], 40), "premise": _clean(w["premise"], 3000), "ask_me": w["ask_me"], "main": "e1", "time": _clean(w["time"], 120),
          "entities": ents, "profiles": {}, "where": {}, "threads": [{"truth": _clean(t["truth"]), "steps": [_clean(s, 300) for s in t["steps"][:6]], "now": "Not started"} for t in w["threads"][:4]], "facts": {}, "seen": {}, "turns": [], "choices": [], "pending": None, "created": time.time()}
    N = _Names(st)
    for p in people:
        i = N.find(p["name"])
        if i: st["profiles"][i] = {k: _clean(p[k]) for k in (*PROFILE, *(("toward_main", "plan") if i != "e1" else ()))}
    for p in people:
        i, at = N.find(p["name"]), N.one(p["starts_at"], "starts_at")
        if i and at: st["where"][i] = at
    for f in w["facts"][:30]:
        s = N.one(f["about"], "facts.about"); o = N.one(f["linked_to"], "facts.linked_to")
        if s in st["profiles"] and (why := clash(st, {"s": s, "o": o, "text": _clean(f["text"], 400), "a": f["aspect"], "holds": f["is_true"]})): problems.append(why)
        if s and _clean(f["text"]): st["facts"][f"f{len(st['facts']) + 1}"] = {"s": s, "p": "", "o": "" if o == s else o, "text": _clean(f["text"], 400), "holds": f["is_true"], "turn": 0, "vec": "", "known": known_by(st, N.many(f["known_by"]), 0, "Known from the start"), **({"a": f["aspect"]} if f["aspect"] in ASPECTS and s in st["profiles"] else {})}
    ev = [{"text": _clean(e["text"], 500), "seen_by": N.many(e["seen_by"])} for e in w["opening_events"][:8]]
    problems += N.bad; fs = st["facts"].values(); secret = [f for f in fs if f["holds"] and not knows(f, "e1")]
    if len(st["profiles"]) < 3: problems.append("At least 2 other characters are needed.")
    if sum(e["kind"] == "place" for e in ents.values()) < 2: problems.append("At least 2 places are needed in world.")
    if len(fs) < 12: problems.append(f"Only {len(fs)} facts; write 18 to 21.")
    if len(secret) < 4: problems.append(f"The main character lacks only {len(secret)} true facts; at least 4 must be secrets from them.")
    if len(st["threads"]) < 2: problems.append("Write 3 threads.")
    if sum("e1" in e["seen_by"] for e in ev) < 2: problems.append("The main character must perceive at least 2 opening events.")
    d = _choice(w["next"], problems); shown = [e["text"] for e in ev if "e1" in e["seen_by"]] + [d["question"], d["stakes"], *map(text, d["options"])] + [e["note"] for e in ents.values()]
    problems += [f"This gives away a secret from the main character ('{f['text']}'): '{t}'. Rewrite it." for f in secret for t in shown if _tells(st, t, f)]
    _refuse(problems); remember(st, ev)
    st["turns"].append({"n": 1, "title": _clean(w["opening_title"], 120), "time": st["time"], "place": st["where"].get("e1", ""), "by": "opening", "action": "", "events": ev, "minds": {}, "at": time.time()})
    judge(st, d); d["ask"] = True  # the player always gets the first move
    st["knows_now"] = retrieve(st, "e1", together(st), " ".join(shown[:3])); save(st); return scene(st)

GO_ON = {"continue", "go on", "next", "keep going", "carry on", "ادامه", "ادامه بده", "برو", "بعدی", "بعد"}
def _code(st, n, who, s):
    body = ".".join([str(n), who, R.slug(s["check"]), str(s["dc"]), str(s["edge"]), s["power"] or "-", s["target"] or "-"]); return body + "." + R.sign(st["seed"], body)
def _decode(st, code):
    p = str(code).strip().split(".")
    if len(p) != 8 or R.sign(st["seed"], ".".join(p[:7])) != p[7]: raise StoryError("That turn_code is not valid. Copy it exactly from prepare_turn.")
    return int(p[0]), p[1], {"check": next(c for c in R.CHECKS if R.slug(c) == p[2]), "dc": int(p[3]), "edge": int(p[4]), "power": "" if p[5] == "-" else p[5], "target": "" if p[6] == "-" else p[6]}

def prepare(sid, action="", let_character_decide=False, check="none", difficulty="medium", edge="none", power="", target="", threat="normal"):
    """The brief for one turn. Changes nothing."""
    st = load(sid); d = st["pending"]; main = st["main"]; action = "" if let_character_decide or _fold(_clean(action)).strip(" .!") in GO_ON else _clean(action, 1500)
    if st.get("over"): _alive(st)
    if st.get("dying"): return {**view(st, []), "note": "The hero is dying. Nothing moves until the player rolls a death save or spends a Token of Fate. Ask them and stop, or call death_save if they just chose."}
    if st.get("after"): action = ""
    if not action and d["ask"] and not let_character_decide:
        return {**view(st, []), "note": "This decision belongs to the player. Ask them and stop. Nothing has moved."}
    by = "player" if action else "character"; opt = pick(st, action) if action else None; doing = text(opt) if opt else action or d["would_do"]; here = together(st); n = len(st["turns"]) + 1; game = {}; fact = lambda i: f"{i} {st['facts'][i]['text']}"
    chars = []; up = awake(st)
    for w, p in st["profiles"].items():
        if w not in up: continue
        q = " ".join([p["plan"], *st["seen"].get(w, [])[-2:]]) + (" " + doing if w in here else "")
        did = [t["minds"][w]["does"] for t in st["turns"][-2:] if w in t["minds"]]
        chars.append({"name": nm(st, w), "at": nm(st, st["where"].get(w, "")), "with_main_character": w in here, **({"companion": next(a["role"] for a in st["party"] if a["id"] == w)} if w in {a["id"] for a in st.get("party", [])} else {}), **{k: p[k] for k in (*PROFILE, "toward_main", "plan")},
                      "about_themselves": [line(st, i) for i in about(st, w, w)], "with_the_hero": {"they": close(bond(st, w)), "trust": warmth(bond(st, w)), "remembers": memories(st, w)}, "knows": [fact(i) for i in retrieve(st, w, [main] if w in here else [], q, k=7) if st["facts"][i]["s"] != w], "already_did": did})
    p = st["profiles"][main]; code = f"{n}-{by[0]}"
    if st.get("hero"):
        s = R.spec(st, opt["check"], opt["difficulty"], edge, opt["power"]) if opt else R.spec(st, check, difficulty, edge, power, target, threat); o = R.resolve(st, s, n); h = st["hero"]; code = _code(st, n, by[0], s); sh = R.sheet(h)
        game = {"dice": {"result": o["outcome"], "rolled": o["line"] or "No roll.", "means": R.means(o), "hp_after": f"{o['hp']}/{h['max_hp']}"},
                "hero": {"status": R.status(h), "good_at": sh["skills"], "powers": [f"{q['name']}: {q['text']} ({q['effect']})" for q in sh["powers"]], "items": h["items"], "gold": h["gold"]},
                "foes": [f"{f['name']} ({f['threat']}, {R.shape({**f, 'hp': o['foes'][f['id']]})} after this roll)" for f in R.join(st, s["target"])["foes"]], "stakes": R.STAKES[R.mode(h)], "may_rest": [k for k in ("short", "long") if R.rest_allowed(st, n, k)],
                "companions": [R.mate_line({**a, **o["allies"].get(a["id"], {})}) + " after this roll" for a in st["party"]], "fair_fight": R.fair_fight(st), **({"market_hint": market_hint(st, n)} if market_hint(st, n) else {})}
    return {"story_id": sid, "turn_code": code, **game, "language": st["language"], "time": st["time"], "decided_by": by, "action": doing,
            "main_character": {"name": nm(st, main), "at": nm(st, st["where"].get(main, "")), **{k: p[k] for k in PROFILE}, "knows": [fact(i) for i in retrieve(st, main, here, doing, k=8)],
                               "player_decided_before": [c["choice"] for c in st["choices"][-5:]]},
            "characters": chars, "asleep": [nm(st, w) for w in st["profiles"] if w not in up and w != main], **({"needs_a_mind": [f"{nm(st, i)}: {st['entities'][i]['note']}" for i in mindless(st)]} if mindless(st) else {}), **({"deepen": deepen_text(st)} if deepen(st) else {}), "recent_events": [{"text": e["text"], "seen_by": [nm(st, w) for w in e["seen_by"]]} for t in st["turns"][-2:] for e in t["events"]],
            "known_to_nobody": [fact(i) for i, f in st["facts"].items() if not any(knows(f, w) for w in f["known"])][:4],
            "threads": [f"{i}. {t['truth']} Steps: {' > '.join(t['steps'])}. Now: {t['now']}" for i, t in enumerate(st["threads"], 1)],
            "places_and_things": [e["name"] for i, e in st["entities"].items() if i not in st["profiles"] and i not in st.get("dead", [])], "dead": [nm(st, i) for i in st.get("dead", [])],
            "pace": "It has been quiet. Bring one thread to a head in front of the main character now, so that they face a choice between two things they care about." if by == "character" and quiet(st) else ("The player has just decided. Let it have real consequences." if by == "player" else "Move the story to its next real change."),
            "secret": "Never tell the player anything in this brief that the main character does not perceive or know."}

_refused = {}
def record(sid, code, action, r):
    """Check a turn against the graph, then write it."""
    st = load(sid); main = st["main"]; d = st["pending"]; o = None
    if st.get("hero"): n, who, s = _decode(st, code)
    else: n, _, who = str(code).partition("-"); n = num(n)
    if n and n == len(st["turns"]) and n > 1: return scene(st)  # a retry of a turn that was already saved
    if st.get("hero"): _alive(st)
    if n != len(st["turns"]) + 1 or who not in ("p", "c"): raise StoryError("That turn_code is not current. Call prepare_turn again and use its turn_code.")
    by = "player" if who == "p" else "character"; doing = _clean(action, 1500) if by == "player" else d["would_do"]
    if not doing: raise StoryError("action is missing: pass what the player decided.")
    spend(DAILY_WRITES, "/chat"); before = json.loads(json.dumps(st)); N = _Names(st); problems = []; news = []
    if st.get("hero"):
        o = R.resolve(st, s, n)
        if R.slug(r["outcome"]) != R.slug(o["outcome"]): problems.append(f"The dice say '{o['outcome']}' ({R.means(o)}) Set outcome to exactly that and make the events show it.")
        for x in r["deaths"]:
            i = N.find(x, True)
            if i in {a["id"] for a in st["party"]} and i not in o["lost"]: problems.append(f"{nm(st, i)} is a companion, and the dice did not kill them. Take them out of deaths.")
        if r["fight_ends"] and st["foes"] and o["outcome"] in ("failure", "critical failure"): problems.append("The roll failed, so the fight cannot end on the hero's terms. Clear fight_ends and let the danger press on.")
    for i, e in enumerate(r["new_entities"][:6]):
        if not N.find(e["name"]): news.append({"id": f"n{i + 1}", "name": _clean(e["name"], 80), "kind": e["kind"], "note": _clean(e["note"], 300)})
    st["entities"].update({e["id"]: e for e in news}); minds, moves = {}, []
    for m in r["minds"]:
        w = N.one(m["who"], "minds.who", True)
        if not w or w == main: continue
        minds[w] = {k: _clean(m[k]) for k in ("does", "says", "because", "plan", "toward_main")}
        if m["now_at"]: moves.append({"who": w, "place": N.one(m["now_at"], "minds.now_at")})
        for u in m["uses"]:
            u = u.split()[0] if u.split() else ""
            if u in st["facts"] and not knows(st["facts"][u], w): problems.append(f"{nm(st, w)} does not know {u} ('{st['facts'][u]['text']}'). Decide again for them without it.")
    miss = [nm(st, w) for w in awake(st) if w not in minds]; owed = mindless(st)
    for p in r["new_people"][:3]:  # someone worth knowing gets wants, a plan and a past, like everyone else
        i = N.find(p["name"])
        if i in st["profiles"] or i in st.get("dead", []) or not _clean(p["name"]): continue
        if not i: i = f"e{max(map(num, st['entities'])) + 1}"; st["entities"][i] = {"name": _clean(p["name"], 80), "kind": "person", "note": _clean(p["note"], 300), "turn": n}
        admit(st, i, {**{k: _clean(p[k]) for k in (*PROFILE, "toward_main", "plan")}, "at": N.find(p["starts_at"])})
    owed = [nm(st, i) for i in owed if i not in st["profiles"]]
    if owed and _refused.get((sid, n), 0) < 2: problems.append("new_people is missing " + ", ".join(owed) + ". The hero has met them, so give them a full mind, with two or three facts about them that have an aspect and fit everything on record.")
    if miss: problems.append("minds is missing " + ", ".join(miss) + ".")
    if r["main_now_at"]: moves.append({"who": main, "place": N.one(r["main_now_at"], "main_now_at")})
    ev = [{"text": _clean(e["text"], 500), "seen_by": N.many(e["seen_by"])} for e in r["events"][:8] if _clean(e["text"])]
    seen = [e["text"] for e in ev if main in e["seen_by"]]
    if not seen: problems.append("The main character must perceive at least one event.")
    facts = [{"s": N.one(f["about"], "new_facts.about"), "o": N.one(f["linked_to"], "new_facts.linked_to"), "text": _clean(f["text"], 400), "holds": f["is_true"], "known_by": N.many(f["known_by"]), "a": f["aspect"] if f["aspect"] in ASPECTS else "", "replaces": f["replaces"].split()[0] if f["replaces"].split() else ""} for f in r["new_facts"][:12] if _clean(f["text"])]
    tries = _refused.get((sid, n), 0)
    for f in facts[:]:  # the record wins
        if f["a"] and f["s"] not in st["profiles"]: f["a"] = ""
        why = clash(st, f) if f["s"] else ""; near = [] if why or f["replaces"] or not f["holds"] or not f["s"] else alike(st, f)
        if any(same for _, same in near): facts.remove(f)
        elif why and tries >= 2: facts.remove(f)
        elif why: problems.append(why)
        elif near and not r["compared"]: problems.append(f"Compare '{f['text']}' with what is on record: " + " ".join(f"{i} '{st['facts'][i]['text']}'" for i, _ in near[:4]) + " If they cannot both be true, change yours, or set replaces if something truly changed in this scene. Then send the call again with compared: true.")
    for f in facts:  # whoever watched it happen knows it
        for e in ev:
            if f["holds"] and _tells(st, e["text"], f): f["known_by"] = list(dict.fromkeys([*f["known_by"], *e["seen_by"]]))
    present = {w for e in ev for w in e["seen_by"]}; learned, dropped = [], []
    for x in r["learned"]:
        w, i = N.one(x["who"], "learned.who", True), x["fact"].split()[0] if x["fact"].split() else ""
        if i not in st["facts"]: problems.append(f"learned: there is no fact {i or '(empty)'}. Put new information in new_facts.")
        elif w and w not in present: problems.append(f"learned: {nm(st, w)} perceived nothing this turn, so they cannot learn {i}.")
        elif w: learned.append({"fact": i, "who": w, "how": _clean(x["how"], 200) or f"Turn {n}"})
    for x in r["disproved"]:
        w, i = N.one(x["who"], "disproved.who", True), x["fact"].split()[0] if x["fact"].split() else ""
        if w and i in st["facts"]: dropped.append({"fact": i, "who": w})
    dead = [N.one(x, "deaths", True) for x in r["deaths"]]
    final = bool(o) and o["outcome"] == "the hero dies"; nxt = _choice(r["next"], [] if final else problems); told = {x["fact"] for x in learned if x["who"] == main}; shown = seen + [nxt["question"], nxt["stakes"], nxt["would_do"], *map(text, nxt["options"])]
    leaks = [(i, t) for i, f in st["facts"].items() if f["holds"] and i not in told and not f["known"].get(main) for t in shown if _tells(st, t, f)]
    big = [i for i in told if st["facts"][i]["holds"]]
    if len(big) > 2 and tries < 2: problems.append(f"Too much comes out at once: the main character finds out {len(big)} secrets ({', '.join(big)}). Keep at most 2, or only a clue.")
    if tries < 2: problems += [f"'{t}' tells the main character {i} ('{st['facts'][i]['text']}'), which they do not know. Rewrite it, or if they truly find out now, add {i} to learned." for i, t in leaks]
    else: learned += [{"fact": i, "who": main, "how": f"Turn {n}"} for i, _ in leaks]  # it is out: keep the graph honest
    if problems + N.bad:
        if len(_refused) > 2000: _refused.clear()
        _refused[(sid, n)] = tries + 1
    _refuse(N.bad + problems); _refused.pop((sid, n), None)
    who = {_fold(e["name"]): e["id"] for e in news}; raw = [{"seen_by": [N.find(x) or who.get(_fold(_clean(x)), "") for x in e["seen_by"]]} for e in r["events"][:8]]; there = [i for i in met(st, raw) if i not in who.values()]
    fresh_ = [e["name"] for e in news if e["kind"] == "person" and e["id"] in met(st, raw)]
    for e in news: st["entities"].pop(e["id"])
    if by == "player": st["choices"].append({"question": d["question"] if d["ask"] else "The player stepped in.", "choice": doing, "turn": n})
    turn = apply(st, doing, by, minds, {"title": _clean(r["title"], 120), "time": _clean(r["time"], 120) or st["time"], "events": ev, "moves": moves, "entities": news, "facts": facts, "learned": learned, "dropped": dropped, "bonds": [{"who": N.find(x["who"], True), "moment": _clean(x["moment"]), "feels": _clean(x["feels"]), "shift": x["shift"]} for x in r["bonds"][:6]],
                                       "threads": [{"n": t["number"], "now": _clean(t["now"], 400)} for t in r["threads"]],
                                       "met": there})
    turn["met"] += [i for i, e in st["entities"].items() if e["name"] in fresh_ and i not in st["profiles"]]
    if o: turn.update(R.settle(st, o, r, n))
    if o:
        bury(st, [*o["lost"], *dead])
        company(st, {**r, "companions_join": [{"who": N.find(x["name"], True), "role": x["role"]} for x in r["companions_join"]], "companions_leave": [N.find(x, True) for x in r["companions_leave"]]}, n, turn)
    judge(st, nxt)
    if final: st["pending"] = {"question": "", "stakes": "", "options": [], "would_do": "", "weight": "routine", "ask": False}
    # Models tend to call every choice major. Right after a player decision the character carries on for a scene,
    # unless the next choice is defining. The player still sees what comes next and can step in.
    if by == "player" and st["ask_me"] != "often" and nxt["weight"] != "defining" and not st.get("foes"): nxt["ask"] = False
    st["knows_now"] = retrieve(st, main, together(st), " ".join(seen)); save(st, before); return scene(st)
