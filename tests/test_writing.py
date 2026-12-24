"""What an author can rely on. No AI and no network."""
import os, pathlib, sys, tempfile
os.environ.setdefault("STORY_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "examples")]
import pytest
import core as C, writing as W
from ferry_house import CAST, FACTS, fact, person, scene

@pytest.fixture
def book(): return W.start("The Ferry House", "English", "A sister comes home.", CAST, [], FACTS)["book_id"]

def fid(book, words): return next(i for i, f in W.load(book)["facts"].items() if words in f["text"])
def use(who, i, line=""): return {"who": who, "fact": i, "line": line}
def learn(who, i): return {"who": who, "fact": i, "how": "Tomas told her."}
def save(book, s, **k): return W.save_scene(book, "The keys", "They argue in the kitchen.", s, **k)

def test_a_character_cannot_use_what_they_were_never_told(book):
    slip = scene(["Ines", "Tomas"], "Ines", uses=[use("Ines", fid(book, "treatment"), "After the clinic")])
    [note] = W.check(book, slip)["notes"]
    assert note["kind"] == "knowledge" and "After the clinic" in note["note"] and "Tomas, Adela" in note["note"]
    with pytest.raises(C.StoryError, match="author decides"): save(book, slip)
    assert W.outline(book)["scenes"] == []

def test_finding_out_on_the_page_is_not_a_slip(book):
    i = fid(book, "treatment"); assert W.check(book, scene(["Ines", "Tomas"], "Ines", uses=[use("Ines", i)], learned=[learn("Ines", i)]))["notes"] == []

def test_details_have_to_agree_with_the_record(book):
    [note] = W.check(book, scene(["Ines"], "Ines", new_facts=[fact("Ines is thirty-five years old.", "Ines", [], aspect="age")]))["notes"]
    assert note["kind"] == "record" and "thirty-eight" in note["note"]

def test_the_author_has_the_last_word(book):
    i = fid(book, "treatment"); save(book, scene(["Ines"], "Ines", uses=[use("Ines", i)], new_facts=[fact("Ines is thirty-five years old.", "Ines", [], aspect="age")]), author_agrees=True)
    ines = W.character(book, "Ines"); assert any("treatment" in x for x in ines["knows"]) and any("thirty-five" in x for x in ines["on_record"]) and "thirty-eight" not in str(ines)

def test_checking_saves_nothing(book):
    before = W.load(book); W.check(book, scene(["Ines", "Tomas"], "Ines", new_characters=[person("Rui", "A buyer.")])); assert W.load(book) == before

def test_the_book_can_be_read_as_of_an_earlier_scene(book):
    truth, lie = fid(book, "treatment"), fid(book, "gambled")
    save(book, scene(["Tomas"], "Tomas"))
    save(book, scene(["Ines", "Tomas"], "Ines", learned=[learn("Ines", truth)], found_out_false=[{"who": "Ines", "fact": lie}], changes=[{"who": "Ines", "side": "wants", "now": "To be forgiven.", "because": "She called him a thief."}],
                     relationships=[{"who": "Ines", "toward": "Tomas", "sees": "The one who stayed and paid.", "because": "The clinic."}]))
    then, now = W.character(book, "Ines", 1), W.character(book, "Ines")
    assert then["wrong_about"] and not now["wrong_about"]
    assert then["wants"].startswith("To be told") and now["wants"] == "To be forgiven."
    assert not then["sees_others"] and now["sees_others"]["Tomas"]["now"] == "The one who stayed and paid."
    slip = scene(["Ines"], "Ines", uses=[use("Ines", truth)]); assert W.check(book, slip, at_scene=1)["notes"] and not W.check(book, slip)["notes"]

def test_what_changed_is_still_believed_by_those_who_have_not_heard(book):
    W.add(book, facts=[fact("Adela lives in the ferry house.", "Adela", ["everyone"], aspect="home")])
    save(book, scene(["Tomas", "Adela"], "Adela", new_facts=[fact("Adela lives with her cousin in town.", "Adela", ["Tomas", "Adela"], aspect="home", replaces=fid(book, "ferry house"))]))
    assert any("ferry house" in x and "was true once" in x for x in W.character(book, "Ines")["wrong_about"]) and not W.character(book, "Tomas")["wrong_about"]

def test_questions_follow_the_gaps(book):
    assert "deny needing" in str(W.character(book, "Ines")["questions_for_the_author"])
    W.add(book, [person("Ines", "", needs="To be missed.", contradiction="Calls it honesty when she is being cruel.", fears="That nobody noticed she left.", never="Ask twice.")])
    left = W.character(book, "Ines")["questions_for_the_author"]; assert "deny needing" not in str(left) and any("nobody else" in q for q in left)

def test_standing_still_is_noticed(book):
    for _ in range(W.QUIET_SCENES): save(book, scene(["Tomas"], "Tomas"))
    assert "without anything changing" in W.character(book, "Tomas")["questions_for_the_author"][0]

def test_plain_things_are_not_secrets(book):
    W.add(book, facts=[fact("Adela is seventy years old.", "Adela", ["Adela"], aspect="age"), fact("Adela lives in the ferry house.", "Adela", [], aspect="home")])
    assert W.character(book, "Adela")["only_they_know"] == [] and any("ferry house" in x for x in W.character(book, "Ines")["knows"])

def test_undo_and_export(book):
    save(book, scene(["Ines"], "Ines")); assert W.undo(book)["scenes"] == []
    text = W.bible(book)["markdown"]; assert "## Tomas" in text and "**Wrong about**" in text and "gambled" in text

def test_books_outlive_the_clean_up_of_old_games(book):
    with W._db() as c: c.execute("update books set updated=0")
    from test_adventure import story
    story("cleanup"); assert W.outline(book)["title"] == "The Ferry House"
