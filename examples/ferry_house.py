"""A worked example without any AI: a small cast, one drafted scene, and what the record has to say about it.

    .venv/bin/python examples/ferry_house.py
"""
import os, pathlib, sys, tempfile
os.environ.setdefault("STORY_DB", os.path.join(tempfile.mkdtemp(), "example.db"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import writing as W

def person(name, note, **sides): return {"name": name, "note": note, **{k: sides.get(k, "") for k in W.SIDES}}
def fact(text, about, known_by, linked_to="", is_true=True, aspect="none", replaces=""):
    return {"text": text, "about": about, "linked_to": linked_to, "is_true": is_true, "known_by": known_by, "aspect": aspect, "replaces": replaces}
def scene(present, pov, **parts):
    empty = ("uses", "new_facts", "learned", "found_out_false", "relationships", "changes", "new_characters", "new_things")
    return {"present": present, "pov": pov, **{k: parts.get(k, []) for k in empty}}

CAST = [
    person("Ines", "Came home for the first time in six years.", wants="To be told she was right to leave.", voice="Finishes other people's sentences, wrongly."),
    person("Tomas", "Her younger brother. Ran the ferry until spring.", wants="To be thanked without having to say what for.", never="Speak badly of their mother."),
    person("Adela", "Their mother.", fears="Being the reason her children gave something up."),
]
FACTS = [
    fact("Tomas sold the ferry in April.", "Tomas", ["Ines", "Tomas", "Adela"], aspect="past"),
    fact("Tomas gambled the ferry away.", "Tomas", ["Ines"], is_true=False),
    fact("The ferry money paid for Adela's treatment at the clinic.", "Adela", ["Tomas", "Adela"], linked_to="Tomas"),
    fact("Adela made Tomas promise not to tell Ines about the clinic.", "Adela", ["Tomas", "Adela"], linked_to="Tomas"),
    fact("Ines is thirty-eight years old.", "Ines", ["everyone"], aspect="age"),
]
DRAFT = """Ines put the keys down harder than she meant to. "You could have sold anything else. After the clinic,
after all of that, you sell the one thing Father left?" At thirty-five she still could not say his name in this kitchen."""

def main():
    book = W.start("The Ferry House", "English", "A sister comes home to find the family ferry sold.", CAST, [], FACTS)["book_id"]
    print("THE DRAFT\n" + DRAFT)

    room = W.prepare(book, ["Ines", "Tomas"], "Ines", "the ferry, the clinic, the money")
    print("\nWHAT SPLITS THE ROOM")
    for x in room["some_know_and_some_do_not"]: print(f"- {x['fact'].split(' ', 1)[1]}\n  {', '.join(x['know'])} knows. {', '.join(x['do_not'])} does not.")

    clinic = next(x["fact"].split()[0] for x in room["some_know_and_some_do_not"] if "treatment" in x["fact"])
    drafted = scene(["Ines", "Tomas"], "Ines", uses=[{"who": "Ines", "fact": clinic, "line": "After the clinic, after all of that"}], new_facts=[fact("Ines is thirty-five years old.", "Ines", ["Ines"], aspect="age")])
    checked = W.check(book, drafted)
    print("\nNOTES ON THE DRAFT")
    for x in checked["notes"]: print("- " + x["note"])
    print("\nQUESTIONS FOR THE AUTHOR")
    for q in checked["questions_for_the_author"]: print("- " + q)

if __name__ == "__main__": main()
