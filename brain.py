"""The Mana app's own brain: plays the world and the characters with models paid by the workspace owner's Mana credits.
Not part of the published plugin, where the chat's own model does this work (see core.py)."""
import asyncio, base64, json, os, secrets, time
import httpx, numpy as np
from core import *
from core import _names, _alive, _clean
import rules as R
import table as T

BUILD_MODEL = os.environ.get("BUILD_MODEL", "gpt-6-luna")   # builds the world once
WORLD_MODEL = os.environ.get("WORLD_MODEL", "gpt-6.1-terra")  # resolves each beat
MIND_MODEL = os.environ.get("MIND_MODEL", "gpt-6.1-terra")   # every character's own mind
FAST_MODEL = os.environ.get("FAST_MODEL", "gpt-6-luna")      # what onlookers notice
EFFORT = os.environ.get("EFFORT", "none")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "text-embedding-3-small")
DAILY_LIMIT = int(os.environ.get("DAILY_TURN_LIMIT", "300"))


# ---------- models ----------
def _endpoint():
    if os.environ.get("OPENAI_API_KEY"):
        return os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"), {"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]}
    import mana_router  # inside Mana: the owner's credits, no key needed
    p = mana_router.provider("openai")
    return p.url, dict(p.headers)

_http = None
async def _post(path, body):
    global _http
    _http = _http or httpx.AsyncClient(timeout=90)
    url, headers = await asyncio.to_thread(_endpoint)
    for attempt in (0, 1):
        try:
            r = await _http.post(url + path, headers=headers, json=body)
        except httpx.HTTPError:
            if attempt: raise StoryError("The story model could not be reached. Nothing was changed; try again.")
            continue
        if r.status_code in (429, 500, 502, 503) and not attempt:
            await asyncio.sleep(1.5); continue
        break
    if r.status_code == 402: raise StoryError("The story service is out of credits. Nothing was changed.")
    if r.status_code != 200:
        print("model error", r.status_code, r.text[:400], flush=True)
        raise StoryError("The story model failed. Nothing was changed; try again.")
    return r.json()

async def ask(model, name, schema, system, user, effort=None):
    t = time.time()
    d = await _post("/chat/completions", {"model": model, "reasoning_effort": effort or EFFORT,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}})
    m = d["choices"][0]["message"]
    if os.environ.get("TIMING"): print(f"{name} {model} {time.time() - t:.1f}s in={d['usage']['prompt_tokens']} out={d['usage']['completion_tokens']}", flush=True)
    if not m.get("content"): raise StoryError("The story model declined that. Try putting it another way.")
    return json.loads(m["content"])

async def embed(texts):
    if not texts: return []
    d = await _post("/embeddings", {"model": EMBED_MODEL, "input": texts, "dimensions": 256})
    out = []
    for x in d["data"]:
        v = np.array(x["embedding"]); out.append(base64.b64encode((v / (np.abs(v).max() or 1) * 127).round().astype(np.int8).tobytes()).decode())
    return out


# ---------- schemas ----------
S, B = {"type": "string"}, {"type": "boolean"}
def L(x): return {"type": "array", "items": x}
def O(**p): return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
def E(*v): return {"type": "string", "enum": list(v)}

ENTITY = O(id=S, name=S, kind=E("person", "place", "object", "group", "event"), note=S)
FACT = O(s=S, p=S, o=S, text=S, holds=B, known_by=L(S), aspect=E("none", *ASPECTS))
NEWFACT = O(s=S, p=S, o=S, text=S, holds=B, known_by=L(S), aspect=E("none", *ASPECTS), replaces=S)
PROFILE_ = {k: S for k in PROFILE}
EVENT = O(text=S, seen_by=L(S))
WORLD = O(title=S, language=S, time=S, entities=L(ENTITY), main=O(entity=S, **PROFILE_),
          characters=L(O(entity=S, toward_main=S, plan=S, **PROFILE_)), places=L(O(who=S, place=S)),
          facts=L(FACT), threads=L(O(truth=S, steps=L(S))), opening=O(title=S, events=L(EVENT)))
INTENT = O(does=S, says=S, because=S, plan=S, toward_main=S)
OUTSIDE = O(noticed=S)
ROLL = dict(check=E(*R.CHECKS), difficulty=E(*R.DC), power=S)
REFEREE = O(**ROLL, edge=E("none", "advantage", "disadvantage"), target=S, threat=E(*R.THREATS))
RESOLVE = O(title=S, time=S, events=L(EVENT), moves=L(O(who=S, place=S)), entities=L(ENTITY), facts=L(NEWFACT), bonds=L(O(who=S, moment=S, feels=S, shift={"type": "integer"})),
            threads=L(O(n={"type": "integer"}, now=S)), learned=L(O(fact=S, who=S, how=S)), dropped=L(O(fact=S, who=S)),
            foes_appear=L(O(name=S, threat=E(*R.THREATS))), fight_ends=S, deaths=L(S), companions_join=L(O(who=S, role=E(*R.ROLES))), companions_leave=L(S), market=E("none", "common", "special"), market_name=S, hurt=E("none", "light", "serious"), rest=E("none", "short", "long"), milestone=S, items_gained=L(S), items_lost=L(S), gold_change={"type": "integer"})
WEIGH = O(question=S, stakes=S, weight=E("routine", "notable", "major", "defining"), would_do=S, options=L(O(text=S, **ROLL)))

SAFE = "Keep it suitable for readers of 13 and up: dark themes are fine, but no sexual content, no graphic gore, no instructions for real harm.\n"
FACT_RULES = ("s and o are entity ids (o may be an empty string for a trait), p is a short relation, text is one plain self-contained sentence. "
              "holds is false for something people believe that is not so; write its text plainly as they would believe it, never as 'X believes that'. known_by lists the person ids who know or believe it. aspect: for a lasting trait of a person, otherwise none; a person has one age, origin, home and work.\n")

BUILD = ("You are the World of an interactive story, kept as a knowledge graph. A player steers one main character. Everyone else acts on their own profile and only on what they know, so the drama comes from who knows what.\n"
  "Write everything in the language of the premise, except ids and enum values. " + SAFE +
  "It is a fantasy adventure: a world of swords, old magic and monsters, in the spirit of classic tabletop play, with places, gods and creatures of your own. Never use a published setting or its characters. If the premise is set elsewhere, keep it and bring the magic into it. There is a place worth exploring, a danger worth fearing and something worth winning. At least one thread leads to something that can be fought, at least one to something that cannot. No fight has started yet. At least two of the characters could come to travel and fight beside the main character, for reasons of their own.\n"
  "Build it on people, not procedure: who loves, owes, envies, protected or betrayed whom, and what each would lose if it came out. The trouble in the premise must be personal to at least three of them, the main character included. Do not lean on ledgers, permits, notices, logs, inspections or keys to carry the plot.\n"
  "entities: 8 to 11, ids e1, e2, ... note is one line anyone could see, never a secret. Include at least three places.\n"
  "main: the main character. Honour what the player asked for; otherwise take the person the premise is about, and only invent someone if it names nobody.\n"
  "characters: 3 or 4 other people. They must differ sharply and want things that collide with each other and with the main character. temperament is how they behave under pressure, values is what they put first, never is a line they will not cross, voice is how they talk, toward_main is how they honestly feel about the main character now, plan is what they are about to do whatever the main character does.\n"
  "places: where every person is right now (place is an entity id). Start at least one other character with the main character and at least one somewhere else.\n"
  "The player's answers at the table are true in this world: at least one other person and one thread grow out of them, and the trinket matters to one hidden truth. Every other person has at least two facts with an aspect about themselves, known to themselves and whoever is close, so they are somebody before the story starts.\n"
  "facts: 20 to 24. " + FACT_RULES +
  "This is a graph, so facts must connect: in at least 15 of them o is a different entity from s, every entity appears in at least two facts, and every pair of people is linked by at least one.\n"
  "Spread knowledge unevenly: a few facts everyone knows, at least four secrets the main character does not know, at least two false beliefs (one held by the main character), and one true fact nobody knows. The main character knows at most half.\n"
  "threads: exactly 3 things already in motion that will come to a head whether or not the main character acts. At least two are driven by a person's plan, not by weather or machinery, and at least one threatens something the main character loves or values. truth is what is really going on. steps are 4 escalating things that happen next if nobody stops it, each visible to someone, the last one irreversible. Threads should pull against each other, so that dealing with one costs something in another.\n"
  "opening: 3 to 5 observable events that drop the main character into a live, personal situation between people, with a choice coming. Not a technical problem. The main character does and says nothing yet: things happen to and around them. seen_by lists the person ids who perceive each event. Never write an event that explains a secret.\n"
  "Avoid stock plots. Be specific and concrete.")

MIND = ("You are the mind of one character in a story. Decide what this person does next, strictly from their profile and what they know. You are not the author and not an assistant: do not help the plot, the main character or the reader. "
  "Go after what you want. Move your own plan forward now, with a step that changes something: take, hide, ask, lie, offer, threaten, leave, tell someone, go somewhere, break something off. Waiting, watching, agreeing, repeating an order and commenting on what everyone can see are not steps. If your plan is blocked, change it. If you are hiding something, protect it. The others are acting at the same moment, so do what only you would do, not the obvious thing anyone would say. "
  "You are the same person you have always been: everything under 'About you' is true, so never say otherwise unless you mean to lie, and say in because that you are lying. What you remember of the main character colours everything: the longer you know them, the more of yourself you show. Bring up an earlier moment when it fits, tease, confide, ask for something back, or hold it against them. Strangers get a face; old friends get the truth.\n"
  "If the profile makes you petty, slow, kind, frightened or wrong, be that. Never cross the line under 'never'. Use only what is listed; if you would need to know more, guess the way this person would. Some of what you know may be false; you do not know that.\n"
  "does: one concrete action covering the next stretch of time. Never something you already did. says: at most two short sentences to someone who is there, in your own voice, and only if you would really speak; people often do not, or talk around the thing they mean. Otherwise empty. because: the private reason. plan: your next move after this one. toward_main: how you now feel about the main character.\n"
  "Write in the story language. " + SAFE)

OUTSIDE_SYS = ("One person in a story is about to act. Say what the people standing next to them would notice, in one sentence and in the story language: only visible movement and words said aloud. "
  "Leave out intentions, thoughts, plans for later and anything done secretly or out of sight. A lie looks like an ordinary statement: say what they claim, never that it is false. If there would be nothing to notice, return an empty string.")

REFEREE_SYS = ("You are the referee of a tabletop adventure. Decide the roll for what the hero is about to do. " + CHECK_RULE + "\ndifficulty: " + DIFFICULTY_RULE + "\nedge: only for a real help or handicap already established. power: exact name of a power or potion, only if the action uses it, else empty. target: who they strike at, else empty. threat: how dangerous that person or creature is.")

RESOLVE_SYS = ("You are the World of an interactive story. You see everything. You are given what the main character sets out to do and what every other character has decided to do. Work out what actually happens and record it.\n"
  "Play the stretch of time through until something has really changed for the main character: a discovery, a loss, an arrival, a break or a bond between people, a door closing. That may take minutes or hours; skip the dull parts. Do not stop at a preparation.\n"
  "What the main character does in secret stays secret unless someone could really notice it. Honour every character's own decision; you may decide how it turns out, never swap it for another. Where decisions collide, let them collide. Outcomes follow from the situation, so attempts can fail, half work or cost something. Never invent a further decision, line of speech or feeling for the main character beyond what was given. Do not solve the story for them, and do not protect them.\n"
  "threads: things in motion that the main character does not know about. Move at least one a step on, in the world, through someone's action or its consequence; let its visible side reach the main character when that is plausible. For each one that moved, give its number and now: where it stands, including if it was stopped or turned.\n"
  "events: 3 to 6 in order, each one observable: things done, said aloud (quote the words given; when several people say much the same, keep the one that matters and leave the rest out), seen, heard. Do not repeat earlier events or restate what has not changed. seen_by lists the ids of people who are there to perceive it, including anyone new, and never someone who is only talked about: people are where the record says they are. If the main character is not there, leave their id out. Never write a hidden motive or a secret into an event, not even as a hint; a truth that nobody perceives goes in facts instead.\n"
  "moves: everyone who is now somewhere else. entities: only new ones likely to matter again, ids n1, n2, ...\n"
  "facts: 1 to 5 new facts later turns could use. " + FACT_RULES + ASPECT_RULE + " Link two entities wherever the fact involves two. " + "Give known_by only to those who perceived it or were told. Do not restate existing facts.\n" + BOND_RULE + "\n"
  "learned: existing facts someone came to know in this turn, with a short how. Someone learns a fact only if an event they perceived really shows or tells it. dropped: beliefs that this turn disproved to that person.\n" +
  GAME_RULE + "\ncompanions_join.who, companions_leave and deaths use person ids.\n" +
  "title: a short scene title that gives nothing away. time: the time now.\nWrite in the story language. " + SAFE)

WEIGH_SYS = ("You are the mind of the main character of an interactive story. A player makes this character's important decisions; you make the small ones. Look at what just happened to them, what they want and what they fear, and name the choice in front of them now. Then say what they would do on their own.\n"
  "Name the choice that matters most, about people, loyalty, truth, risk or what to give up, not the next practical step. If there truly is none, say what they would get on with.\n"
  "You know only what is listed. If something is not listed you do not know it, and you never hint that something may be hidden.\n"
  "question: the choice in one sentence, speaking to the player as 'you'. stakes: what could be gained or lost, as the character sees it, one sentence. would_do: a purposeful course of action this person would take, third person, big enough to carry the story to its next moment, and never a repeat of what they just did. options: " + OPTION_RULE + "\n"
  "weight, judged honestly:\n"
  "routine: manner, small talk, where to look first, anything they could take back.\n"
  "notable: costs time or shades a relationship, but can be recovered.\n"
  "major: hard to undo. Trusting or betraying someone, revealing or hiding something that matters, taking a real risk, choosing a side, breaking a rule they care about.\n"
  "defining: changes who they are or closes a road for good.\n"
  "If the player was asked only a moment ago, let the character carry the consequences on their own for a while: then a new choice is major only if it cannot wait and cannot be undone.\n"
  "Decisions the player already made show what this character is like; stay consistent with them. Write in the story language. " + SAFE)



def _profile(p, extra=()):
    return "\n".join(f"{k.replace('_', ' ')}: {p[k]}" for k in ("temperament", "values", "wants", "fears", "never", "voice", *extra) if p.get(k))

def _full(st):
    e = "\n".join(f"{i} {x['name']} ({x['kind']}): {x['note']}" for i, x in st["entities"].items())
    f = "\n".join(f"{i}{' (' + x['a'] + ')' if x.get('a') else ''}{'' if x['holds'] else ' [no longer true]' if x.get('ended') else ' [not true]'} {x['text']} | known by: {', '.join(nm(st, w) for w in x['known'] if knows(x, w)) or 'nobody'}" for i, x in st["facts"].items())
    w = "\n".join(f"{i} {nm(st, i)} is at {nm(st, p)}" for i, p in st["where"].items())
    return f"Story: {st['title']}\nLanguage: {st['language']}\nPremise: {st['premise']}\nTime: {st['time']}\n\nEntities\n{e}\n\nWhere people are\n{w}\n\nFacts\n{f}"

# ---------- beats ----------
async def _character(st, who, noticed):
    p = st["profiles"][who]; main = st["main"]; here = who in together(st)
    [q] = await embed([(st["seen"].get(who) or [p["plan"]])[-1] + " " + p["plan"]])
    ids = await asyncio.to_thread(retrieve, st, who, [main] if here else [], "", q)
    mate = next((a for a in st.get("party", []) if a["id"] == who), None)
    now = (f"You travel and fight beside {nm(st, main)} by your own choice, as their {mate['role']}." + (" You are down and badly hurt.\n" if mate["hp"] <= 0 else "\n") if mate else "") + (f"{nm(st, main)} is here with you. {('What you notice: ' + noticed) if noticed else 'You notice nothing special about them.'}" if here else f"{nm(st, main)} is not here. You do not see what they do.")
    user = (f"Story language: {st['language']}\nYou are {nm(st, who)}, at {nm(st, st['where'].get(who, ''))}. Time: {st['time']}\n{_profile(p, ('toward_main', 'plan'))}\n\nAbout you\n" + ("\n".join("- " + st["facts"][i]["text"] for i in about(st, who, who)) or "- Nothing more on record.") + f"\n\nWhat you remember of {nm(st, main)}. You two: {close(bond(st, who))}; your trust: {warmth(bond(st, who))}\n" + ("\n".join("- " + t for t in memories(st, who)) or "- Nothing yet.") + "\n\nWhat you know\n"
            + "\n".join("- " + st["facts"][i]["text"] for i in ids if st["facts"][i]["s"] != who) + "\n\nWhat you last saw and heard\n" + ("\n".join("- " + t for t in st["seen"].get(who, [])) or "- Nothing unusual.") + "\n\nWhat you did yourself lately\n" + ("\n".join("- " + t["minds"][who]["does"] + (f' You said: "{t["minds"][who]["says"]}"' if t["minds"][who]["says"] else "") for t in st["turns"][-4:] if who in t["minds"]) or "- Nothing yet.") + "\n\nNow\n" + now)
    return who, await ask(MIND_MODEL, "mind", INTENT, MIND, user)

def _game(st):
    """The hero and the fight, as text for a prompt."""
    h = st.get("hero")
    if not h: return ""
    s = R.sheet(h); return (f"\n\nThe hero's sheet\n{R.status(h)}\nGood at: {', '.join(s['skills'])}\nPowers: " + "; ".join(f"{p['name']} ({p['effect']})" for p in s["powers"]) + f"\nCarries: {', '.join(h['items'])}, {h['gold']} gold"
        + ("\nCompanions: " + "; ".join(R.mate_line(a) for a in st["party"]) if st["party"] else "") + ("\nTHE HERO IS AT 0 HP AND DYING. Write the choice they would face if they get back on their feet right now, with the danger still there." if st.get("dying") else "")
        + (f"\nAt a market: {st['market']['name']}, selling " + ", ".join(f"{q['name']} for {q['price']} gold" for q in st["market"]["stock"] if q["left"]) if st.get("market") else "")
        + ("\nIN A FIGHT WITH: " + ", ".join(f"{f['name']} ({f['threat']}, {R.shape(f)})" for f in st["foes"]) if st["foes"] else ""))

async def _roll(st, action, opt, n):
    if not st.get("hero"): return None, None
    a = {"check": "none", "difficulty": "easy", "power": ""} if st.get("after") else opt or await ask(FAST_MODEL, "referee", REFEREE, REFEREE_SYS, f"The situation\n" + "\n".join("- " + t for t in st["seen"].get(st["main"], [])[-5:]) + ("\nPresent: " + ", ".join(nm(st, w) for w in together(st))) + _game(st) + f"\n\nThe hero is about to: {action}", "none")
    s = R.spec(st, a["check"], a["difficulty"], a.get("edge", "none"), a["power"], a.get("target", ""), a.get("threat", "normal")); return s, R.resolve(st, s, n)

async def _beat(st, action, by, note, opt=None):
    n = len(st["turns"]) + 1; s, o = await _roll(st, action, opt, n)
    if o: dice[st["id"]] = {k: v for k, v in o.items() if k not in ("foes", "hp")}
    note("The others are deciding what to do")
    noticed = (await ask(FAST_MODEL, "outside", OUTSIDE, OUTSIDE_SYS, f"Story language: {st['language']}\nPerson: {nm(st, st['main'])}\nWhat they are about to do: {action}", "none"))["noticed"] if together(st) else ""
    minds = dict(await asyncio.gather(*[_character(st, w, noticed) for w in awake(st)]))
    note("The world is moving")
    told = "\n".join(f"{w} {nm(st, w)} does: {m['does']}" + (f" Says: \"{m['says']}\"" if m["says"] else "") + f" (private reason: {m['because']})" for w, m in minds.items())
    r = await ask(WORLD_MODEL, "resolve", RESOLVE, RESOLVE_SYS, _full(st) + f"\n\nWhat just happened\n" + ("\n".join("- " + t for t in st["seen"].get(st["main"], [])[-6:]))
                  + f"\n\nThe main character, {st['main']} {nm(st, st['main'])}, tries to: {action}\n\nWhat the others decided\n{told}\n\nThreads\n" + "\n".join(f"{i}. {t['truth']} Steps: {' > '.join(t['steps'])}. Now: {t['now']}" for i, t in enumerate(st["threads"], 1)) + ("\n\nIt has been quiet. Bring one thread to a head now, in front of the main character, so that they face a choice between two things they care about." if quiet(st) else "") + ("\n\nDeepen\n" + deepen_text(st) if deepen(st) else "")
                  + (_game(st) + f"\n\nThe dice\nResult: {o['outcome']}\n{o['line'] or 'No roll.'}\nWhat it means: {R.means(o)}" + ("\nFoes after this roll: " + ", ".join(f"{f['name']} {R.shape({**f, 'hp': o['foes'][f['id']]})}" for f in R.join(st, s["target"])["foes"]) if o["foes"] else "") + f"\nIf someone new needs a name. {_names(st['premise'] + st['language'])}\nStakes: {R.STAKES[R.mode(st['hero'])]}\nMay rest: {', '.join(k for k in ('short', 'long') if R.rest_allowed(st, n, k)) or 'no'}\nParty: {R.fair_fight(st)}" + ("\nCompanions after this roll: " + "; ".join(R.mate_line({**a, **o["allies"].get(a["id"], {})}) for a in st["party"]) if st["party"] else "") + ("\n" + market_hint(st, n) if market_hint(st, n) else "") if o else ""))
    note("Checking it against what is known")
    r["facts"] = _tidy(st, r["facts"], r["entities"]); await _mend(st, r, minds); vecs = await embed([f["text"] for f in r["facts"]])
    if o and r["fight_ends"] and o["outcome"] in ("failure", "critical failure"): r["fight_ends"] = ""
    turn = apply(st, action, by, minds, r, vecs)
    if o: turn.update(R.settle(st, o, r, n))
    if o:
        bury(st, [*o["lost"], *[i for i in r["deaths"] if i not in {a["id"] for a in st["party"]}]]); company(st, r, n, turn)
    await _flesh(st)
    return turn

def _tidy(st, facts, news=()):
    """The record wins without asking: a fact that breaks it is dropped, one that repeats it is not needed."""
    out = []; fresh = {e["id"] for e in news}
    for f in facts:
        f = {**f, "a": f.get("aspect", "") if f.get("aspect") in ASPECTS else "", "replaces": (f.get("replaces") or "").strip()}; f["o"] = "" if f["o"] == f["s"] else f["o"]
        if f["a"] and f["s"] not in st["profiles"] and f["s"] not in fresh: f["a"] = ""
        if f["s"] in st["entities"]:
            if f["replaces"] not in st["facts"]: f["replaces"] = ""
            if clash(st, f) or not f["replaces"] and f["holds"] and any(same for _, same in alike(st, f)): continue
        if f["a"] in ONE and any(g["s"] == f["s"] and g["a"] == f["a"] for g in out): continue
        out.append(f)
    return out

MEND = O(problems=L(O(kind=E("event", "fact"), number={"type": "integer"}, conflicts_with=S, why=S, rewrite=S)))
MEND_SYS = ("You are the continuity editor of a long story. You get the record, which is true, and a new scene as numbered events and facts. Find places where the scene cannot be true together with the record: a person's age, looks, origin, family, work, home, past, skills or habits; who is dead; who knows whom; where someone is; what already happened. "
  "Not problems: something new that fits, a feeling or opinion that changed, someone lying, boasting, guessing or being wrong (check their private reason and what they know), a fact that carries replaces. Most scenes have none; report only real contradictions.\n"
  "rewrite: the same event or fact, in the same language and style, changed as little as possible so that it fits the record.")
def _record(st, who): return "\n".join(f"{nm(st, w)}: {st['entities'][w]['note']}\n" + "\n".join("  " + line(st, i) for i, f in st["facts"].items() if f["holds"] and w in (f["s"], f["o"])) for w in who)
async def _mend(st, r, minds):
    body = " ".join([e["text"] for e in r["events"]] + [f["text"] for f in r["facts"]])
    who = [i for i, e in st["entities"].items() if e["kind"] == "person" and (named(st, i, body) or any(i in e2["seen_by"] for e2 in r["events"]))][:9]
    if not who: return
    d = await ask(FAST_MODEL, "mend", MEND, MEND_SYS, "The record\n" + _record(st, who) + ("\nDead: " + ", ".join(nm(st, i) for i in st["dead"]) if st.get("dead") else "") + "\n\nWhat people decided and why\n" + "\n".join(f"{nm(st, w)}: {m['does']} Says: {m['says']} Because: {m['because']}" for w, m in minds.items())
                  + "\n\nEvents\n" + "\n".join(f"{i}. {e['text']}" for i, e in enumerate(r["events"], 1)) + "\n\nFacts\n" + "\n".join(f"{i}. {f['text']}" + (f" (replaces {f['replaces']})" if f["replaces"] else "") for i, f in enumerate(r["facts"], 1)), "low")
    for p in d["problems"]:
        xs = r["events"] if p["kind"] == "event" else r["facts"]
        if 1 <= p["number"] <= len(xs) and p["rewrite"].strip(): st.setdefault("mended", []).append({"turn": len(st["turns"]) + 1, "was": xs[p["number"] - 1]["text"], "now": p["rewrite"], "why": p["why"]}); xs[p["number"] - 1]["text"] = p["rewrite"]
    st["mended"] = st.get("mended", [])[-40:]

PERSON = O(**PROFILE_, toward_main=S, plan=S, facts=L(O(text=S, aspect=E(*ASPECTS), linked_to=S, secret=B)))
FLESH_SYS = ("Someone new has walked into a story and the main character has met them. Make them a person, as real as anyone who was there from the start. Everything on record about them is true; build on it and contradict nothing, about them or anyone else. "
  "They have their own business here, which has nothing to do with helping the main character, and it touches at least one person, place or thing already in the world. Give them something they are good at, something they are wrong about, and something they would rather not be asked.\n"
  "temperament is how they behave under pressure, values what they put first, never a line they will not cross, voice how they talk (rhythm, habits, a turn of phrase), toward_main how they honestly feel now, plan what they do next whatever the main character does.\n"
  "facts: 4, each one plain sentence using their name, with an aspect. linked_to is the id of an existing entity, or empty. secret is true for what they would hide; at least one. Write in the story language. " + SAFE)
async def _flesh(st):
    """People the hero has just met get a mind of their own."""
    who = mindless(st)
    async def one(i):
        try: return i, await ask(MIND_MODEL, "person", PERSON, FLESH_SYS, _full(st) + "\n\nThe scene they appeared in\n" + "\n".join("- " + e["text"] for e in st["turns"][-1]["events"]) + f"\n\nThe person: {i} {nm(st, i)}. {st['entities'][i]['note']}\nThey are at {nm(st, st['where'].get(st['main'], ''))} with {nm(st, st['main'])}.")
        except StoryError: return i, None  # they stay a passer-by for now; the scene is not lost
    for i, p in await asyncio.gather(*[one(i) for i in who]):
        if not p: continue
        admit(st, i, p); n = len(st["turns"]); facts = _tidy(st, [{"s": i, "p": "", "o": f["linked_to"] if f["linked_to"] in st["entities"] else "", "text": f["text"], "holds": True, "aspect": f["aspect"], "known_by": [i]} for f in p["facts"][:5]])
        for f, v in zip(facts, await embed([f["text"] for f in facts])): st["facts"][f"f{max(map(num, st['facts'])) + 1}"] = {"s": i, "p": "", "o": f["o"], "text": f["text"], "holds": True, "turn": n, "vec": v, "known": known_by(st, [i], n, "Their own life"), **({"a": f["a"]} if f["a"] else {})}

KEEP = O(details=L(O(who=S, aspect=E(*ASPECTS), text=S)))
KEEP_SYS = ("A narrator has told a scene. List lasting details it states about a named person that are not on record yet and that must stay true from now on: hair, eyes, build, scars, clothes they always wear, age, a habit, a way of speaking, a trade, family. "
  "Leave out anything momentary (mood, posture, position, dirt, wounds of the moment, light), anything already on record, anything only guessed or claimed, and anything that disagrees with the record. who is the person's id. text: one plain sentence with their name, in the story language. At most 4; often none.")
_tasks = set()
def later(co): t = asyncio.ensure_future(co); _tasks.add(t); t.add_done_callback(_tasks.discard)
async def keep(sid, n, prose):
    """What the narrator made up about people becomes true, so it is still true next time."""
    try:
        st = load(sid); turn = next((t for t in st["turns"] if t["n"] == n), None); who = [i for i, e in st["entities"].items() if e["kind"] == "person" and named(st, i, prose) or i == st["main"]]
        if not turn or not who or not st.get("hero"): return
        d = await ask(FAST_MODEL, "keep", KEEP, KEEP_SYS, f"Story language: {st['language']}\nPeople: " + ", ".join(f"{i} {nm(st, i)}" for i in who) + f"\n'You' in the story is {nm(st, st['main'])}.\n\nOn record\n{_record(st, who)}\n\nThe scene as told\n{prose}", "low")
        facts = [f for f in _tidy(st, [{"s": x["who"], "p": "", "o": "", "text": x["text"], "holds": True, "aspect": x["aspect"], "known_by": []} for x in d["details"][:4]]) if f["s"] in who]
        if not facts: return
        vecs = await embed([f["text"] for f in facts])
        async with _lock(sid):
            st = load(sid)
            if not any(t["n"] == n and t["at"] == turn["at"] for t in st["turns"]): return  # taken back meanwhile
            for f, v in zip(facts, vecs):
                if clash(st, f): continue
                st["facts"][f"f{max(map(num, st['facts'])) + 1}"] = {"s": f["s"], "p": "", "o": "", "text": f["text"], "holds": True, "turn": n, "vec": v, "known": known_by(st, {f["s"], st["main"]}, n, f"Turn {n}"), **({"a": f["a"]} if f["a"] and f["s"] in st["profiles"] else {})}
            save(st)
    except StoryError: pass

async def _weigh(st, note):
    note(f"{nm(st, st['main'])} is weighing it up")
    main = st["main"]; recent = st["seen"].get(main, [])
    [q] = await embed([" ".join(recent[-3:]) or st["premise"]])
    ids = await asyncio.to_thread(retrieve, st, main, together(st), "", q)
    p = st["profiles"][main]
    past = "\n".join(f"- {c['question']} They chose: {c['choice']}" for c in st["choices"][-6:]) or "- None yet."
    d = await ask(FAST_MODEL, "weigh", WEIGH, WEIGH_SYS,
        f"Story language: {st['language']}\nYou are {nm(st, main)}, at {nm(st, st['where'].get(main, ''))}. Time: {st['time']}\n{_profile(p)}\nWith you: {', '.join(nm(st, w) for w in together(st)) or 'nobody'}\n\nWhat you know\n"
        + "\n".join("- " + st["facts"][i]["text"] for i in ids) + "\n\nWhat just happened\n" + "\n".join("- " + t for t in recent) + "\n\nDecisions the player made\n" + past
        + ("\n\nThe player decided the very last move." if st["turns"][-1]["by"] == "player" else "") + "\n\nSmall things you did yourself lately\n" + ("\n".join("- " + t["action"] for t in st["turns"][-4:] if t["by"] == "character") or "- None.") + _game(st), "low")
    d["options"] = d["options"][:4]; st["knows_now"] = ids; return d


# ---------- play ----------
_locks, progress, dice = {}, {}, {}
def _lock(sid): return _locks.setdefault(sid, asyncio.Lock())

async def start(premise, main_character="", ask_me="important", language="", key=None, hero=None, table=None):
    premise = premise.strip()[:3000]
    if not premise: raise StoryError("Tell me what the story is about first.")
    h = make_hero(hero["class"], hero["species"], hero["scores"], hero["hero_code"]) if hero else None
    if not h: raise StoryError("Make your hero first.")
    tb = table or {}; seat(h, tb.get("stakes", "fate"), (tb.get("trinket") or "") if tb.get("trinket") in T.TRINKETS else ""); called = _clean(tb.get("name"), 60)
    said = "\n".join(f"- {_clean(x.get('ask'), 200)} {_clean(x.get('answer'), 300)}" for x in (tb.get("answers") or [])[:5] if _clean(x.get("answer")))
    ranked = sorted(R.ABILITIES, key=lambda a: -h["scores"][a]); who = f"a level 1 {h['species']} {h['class']}, strong in {ranked[0]} and {ranked[1]}, weak in {ranked[-1]}, trained in {', '.join(h['skills'])}. Their history, temperament and note must fit this."
    spend(DAILY_LIMIT); note = lambda t: progress.__setitem__(key, t) if key else None
    note("Building the world and deciding who knows what")
    w = await ask(BUILD_MODEL, "world", WORLD, BUILD, f"Premise: {premise}\nMain character the player wants: {called or main_character.strip()[:600] or 'your choice'}\nThe hero is {who}\nWhat the player said at the table before the game\n{said or '- Nothing.'}\nIn their pocket: {tb.get('trinket') or 'nothing unusual'}\nLanguage: {language or 'same as the premise'}\n{_names(premise + language)}", effort="none")
    own = next((e["name"] for e in w["entities"] if e["id"] == w["main"]["entity"]), "")
    if called and own and own != called: w = json.loads(json.dumps(w, ensure_ascii=False).replace(json.dumps(own, ensure_ascii=False)[1:-1], json.dumps(called, ensure_ascii=False)[1:-1]))  # their hero, their name
    ents = {e["id"]: {"name": e["name"], "kind": e["kind"], "note": e["note"], "turn": 0} for e in w["entities"]}
    main = w["main"]["entity"]; prof = {main: {k: w["main"][k] for k in PROFILE}}
    for c in w["characters"]:
        if c["entity"] in ents and c["entity"] != main: prof[c["entity"]] = {k: c[k] for k in (*PROFILE, "toward_main", "plan")}
    if main not in ents or len(prof) < 3: raise StoryError("The world came back incomplete. Try again, or add a little more to the premise.")
    st = {"id": secrets.token_urlsafe(12), "seed": secrets.token_hex(16), "hero": h, "foes": [], "party": [], "title": w["title"], "language": w["language"], "premise": premise, "ask_me": ask_me if ask_me in ASK else "important", "main": main, "time": w["time"],
          "entities": ents, "profiles": prof, "where": {p["who"]: p["place"] for p in w["places"] if p["who"] in prof and p["place"] in ents}, "threads": [{"truth": t["truth"], "steps": t["steps"], "now": "Not started"} for t in w["threads"]], "facts": {}, "seen": {}, "turns": [], "choices": [], "pending": None, "created": time.time()}
    fs = []
    for f in w["facts"]:
        if f["s"] in ents and not (f["aspect"] in ONE and any(g["s"] == f["s"] and g["aspect"] == f["aspect"] for g in fs)): fs.append(f)
    for i, f in enumerate(fs, 1):
        st["facts"][f"f{i}"] = {"s": f["s"], "p": f["p"], "o": f["o"] if f["o"] in ents else "", "text": f["text"], "holds": f["holds"], "turn": 0, "vec": "", "known": known_by(st, f["known_by"], 0, "Known from the start"), **({"a": f["aspect"]} if f["aspect"] in ASPECTS and f["s"] in prof else {})}
    ev = [{"text": e["text"], "seen_by": [x for x in e["seen_by"] if x in prof]} for e in w["opening"]["events"]]
    remember(st, ev)
    st["turns"].append({"n": 1, "title": w["opening"]["title"], "time": w["time"], "place": st["where"].get(main, ""), "by": "opening", "action": "", "events": ev, "minds": {}, "at": time.time()})
    vecs, d = await asyncio.gather(embed([f["text"] for f in fs]), _weigh(st, note))
    for f, v in zip(st["facts"].values(), vecs): f["vec"] = v
    d["weight"] = d["weight"] if WEIGHT[d["weight"]] else "notable"; judge(st, d)
    st["pending"]["ask"] = True  # the player always gets the first move
    save(st); progress.pop(key, None); return view(st, st["turns"])

INTERVIEW = O(greeting=S, questions=L(O(ask=S, answers=L(S))), names=L(S))
INTERVIEW_SYS = ("You are a dungeon master welcoming one player to the table before the first scene. Warm, quick, dry humour, a little theatrical, never gushing. Write in the language of the adventure. " + SAFE +
  "greeting: one or two short sentences reacting to exactly this hero (class, species, best and worst score, the trinket). Tease them a little.\n"
  "questions: exactly 3, each one short sentence to the player as 'you', made for this hero and this adventure, building the story you are about to run. First: something or someone they left behind. Second: a line they will not cross, or a thing they are ashamed of. Third: someone in this place who already knows them. Each has 3 answers of at most 9 words, first person, sharply different, each one trouble later. No clichés about dead parents, no dashes.\n"
  "names: 5 names that suit the species and the language, varied.")
async def interview(b):
    spend(DAILY_LIMIT * 3, "/table")
    d = await ask(FAST_MODEL, "interview", INTERVIEW, INTERVIEW_SYS, f"Adventure: {_clean(b.get('hook'), 1500)}\nHero: {_clean(b.get('species'), 20)} {_clean(b.get('class'), 20)}\nScores: {json.dumps(b.get('scores') or {})[:300]}\nIn their pocket: {_clean(b.get('trinket'), 120)}\n{_names(str(b.get('hook')))}", "none")
    return {"greeting": d["greeting"], "questions": [{"ask": q["ask"], "answers": q["answers"][:3]} for q in d["questions"][:3]], "names": d["names"][:5]}

async def play(sid, action="", let_character_decide=False):
    """action: the player steps in. Without it the character plays on, but an important decision waits for the player."""
    action = " ".join(action.split())[:1500]
    if _lock(sid).locked(): raise StoryError("This story is still working on the last move. Give it a few seconds, then read it again with get_story.")
    async with _lock(sid):
        st = load(sid); before = json.loads(json.dumps(st)); d = st["pending"]; note = lambda t: progress.__setitem__(sid, t)
        if st.get("hero"): _alive(st)
        if st.get("after"): action = ""
        if not action and d and d["ask"] and not let_character_decide: return {**view(st, []), "note": "This decision belongs to the player. Ask them, then call decide. Nothing has moved."}
        spend(DAILY_LIMIT)
        try:
            opt = pick(st, action) if action else None; action = opt["text"] if opt else action
            if action: st["choices"].append({"question": d["question"] if d and d["ask"] else "The player stepped in.", "choice": action, "turn": len(st["turns"]) + 1})
            done = await _beat(st, action or d["would_do"], "player" if action else "character", note, opt)
            if st.get("over"): st["pending"] = {"question": "", "stakes": "", "options": [], "would_do": "", "weight": "routine", "ask": False}
            else: judge(st, await _weigh(st, note))
            save(st, before); return view(st, [done])
        finally: progress.pop(sid, None); dice.pop(sid, None)

