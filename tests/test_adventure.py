"""The promises the adventure makes. No AI and no network."""
import itertools, os, pathlib, sys, tempfile
os.environ.setdefault("STORY_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pytest
import core as C, rules as R

IDS = itertools.count(1)

def story(seed="s", mode="fate", hp=14, foe=False):
    hero = R.make("fighter", "human", dict(zip(R.ABILITIES, [16, 14, 14, 10, 10, 10]))); R.set_stakes(hero, mode); hero["hp"] = hp
    ents = {"e1": ("Hero", "person"), "e2": ("Mira", "person"), "e3": ("Bram", "person"), "e4": ("Inn", "place")}
    mind = {k: "x" for k in C.PROFILE}; fact = lambda text, a, who: {"s": "e2", "p": "", "o": "", "text": text, "a": a, "holds": True, "turn": 0, "vec": "", "known": {who: {"turn": 0, "how": "x"}}}
    st = {"id": "t" + str(next(IDS)), "engine": "chat", "seed": seed, "hero": hero, "foes": [R.foe("Ogre", "deadly", 1, 0)] if foe else [], "party": [], "title": "T", "language": "English", "premise": "p", "ask_me": "important", "main": "e1", "time": "now",
          "entities": {k: {"name": n, "kind": kind, "note": "n", "turn": 0} for k, (n, kind) in ents.items()},
          "profiles": {"e1": dict(mind), "e2": {**mind, "toward_main": "t", "plan": "p"}, "e3": {**mind, "toward_main": "t", "plan": "p"}},
          "where": {"e1": "e4", "e2": "e4", "e3": "e4"}, "threads": [{"truth": "t", "steps": ["a"], "now": "n"}] * 2,
          "facts": {"f1": fact("Mira is forty years old.", "age", "e2"), "f2": fact("Mira poisoned the abbot with foxglove.", "past", "e2")}, "seen": {},
          "turns": [{"n": i, "title": "t", "time": "now", "place": "e4", "by": "player", "action": "", "events": [], "minds": {}, "at": 0} for i in range(1, 9)], "choices": [], "created": 0,
          "pending": {"question": "q", "stakes": "s", "options": [], "would_do": "fight on", "weight": "major", "ask": True}}
    C.save(st); return st["id"]

def play(sid, action="I talk", check="none", **changes):
    brief = C.prepare(sid, action, check=check)
    turn = {"outcome": brief["dice"]["result"], "minds": [{"who": c["name"], "noticed": "", "uses": [], "because": "b", "does": "d", "says": "", "now_at": "", "plan": "p", "toward_main": "t"} for c in brief["characters"]],
            "events": [{"text": "Steel flashes.", "seen_by": ["everyone"]}], "title": "t", "time": "now", "threads": [], "new_facts": [], "learned": [], "disproved": [], "new_entities": [], "new_people": [], "bonds": [], "compared": False, "main_now_at": "",
            "foes_appear": [], "fight_ends": "", "deaths": [], "companions_join": [], "companions_leave": [], "market": "none", "market_name": "", "hurt": "none", "rest": "none", "milestone": "", "items_gained": [], "items_lost": [], "gold_change": 0,
            "next": {"question": "q?", "stakes": "s", "options": [{"text": "Run far", "check": "none", "difficulty": "easy"}, {"text": "Stay put", "check": "none", "difficulty": "easy"}], "would_do": "walk", "weight": "routine"}, **changes}
    return C.record(sid, brief["turn_code"], brief["action"], turn)

def fact(text, aspect="none", about="Mira"):
    return {"text": text, "about": about, "linked_to": "", "is_true": True, "known_by": [], "aspect": aspect, "replaces": ""}

def fight_to_the_end(seed, mode):
    """Fight a deadly foe at 2 HP until something is settled. Returns how it ended."""
    sid = story(seed, mode, hp=2, foe=True)
    for _ in range(10):
        play(sid, "I hit it", "attack"); st = C.load(sid)
        if st.get("dying") or st.get("after") or not st["foes"]: break
    fell = bool(st.get("dying") or st.get("after"))
    while C.load(sid).get("dying"): C.death_save(sid, "spend_fate" if C.load(sid)["dying"]["fails"] >= 3 else "roll")
    if C.load(sid).get("after"): play(sid, "")
    return fell, bool(C.load(sid).get("over"))

def test_same_move_gives_the_same_dice():
    sid = story("dice", foe=True); assert C.prepare(sid, "I hit it", check="attack")["dice"] == C.prepare(sid, "I hit it", check="attack")["dice"]

def test_result_cannot_be_changed():
    with pytest.raises(C.StoryError, match="dice say"): play(story("fudge", foe=True), "I hit it", "attack", outcome="a great triumph")

def test_hero_scores_cannot_be_invented():
    got = C.roll_hero("rogue", "elf"); C.make_hero("rogue", "elf", got["suggested"], got["hero_code"])
    with pytest.raises(C.StoryError): C.make_hero("rogue", "elf", {a: 18 for a in R.ABILITIES}, got["hero_code"])

def test_player_never_sees_seed_or_secrets():
    shown = str(play(story("secretseed"))); assert "secretseed" not in shown and "foxglove" not in shown

def test_characters_cannot_use_what_they_do_not_know():
    minds = [{"who": w, "noticed": "", "uses": ["f2"] if w == "Bram" else [], "because": "b", "does": "d", "says": "", "now_at": "", "plan": "p", "toward_main": "t"} for w in ("Mira", "Bram")]
    with pytest.raises(C.StoryError, match="Bram does not know f2"): play(story("scope"), minds=minds)

def test_people_do_not_contradict_their_record():
    with pytest.raises(C.StoryError, match="already settled"): play(story("age"), new_facts=[fact("Mira is sixty years old.", "age")])

def test_new_people_get_a_mind():
    sid = story("oda"); play(sid, new_entities=[{"name": "Oda", "kind": "person", "note": "A ferrywoman."}], events=[{"text": "Oda waves.", "seen_by": ["Hero", "Oda"]}])
    with pytest.raises(C.StoryError, match="new_people is missing Oda"): play(sid)

def test_people_remember_the_hero():
    sid = story("bond"); play(sid, bonds=[{"who": "Mira", "moment": "They shared bread.", "feels": "I owe him.", "shift": 1}])
    mira = next(p for p in C.folk(C.load(sid)) if p["name"] == "Mira"); assert mira["moments"][0]["text"] == "They shared bread." and "I owe him" not in str(mira)

def test_death_modes():
    ends = {m: [fight_to_the_end(str(i), m) for i in range(40)] for m in R.STAKES}
    assert all(any(fell for fell, _ in e) for e in ends.values())
    assert not any(dead for _, dead in ends["story"])   # no death
    assert not any(dead for _, dead in ends["fate"])    # one token was enough
    assert any(dead for _, dead in ends["mortal"])      # real death

def test_only_the_fate_mode_has_tokens():
    for mode in R.STAKES:
        st = C.load(story("shop", mode)); R.open_market(st, "Fair", True, 20)
        assert (st["hero"]["fate"] > 0) == (mode == "fate") == any(q["name"] == R.FATE for q in st["market"]["stock"])
