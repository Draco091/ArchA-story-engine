"""Story Engine for authors, as an MCP server for ChatGPT, Gemini and any other MCP client.

It calls no AI model. The chat reads the draft and talks with the author; this server remembers the book and checks it.
"""
from typing import Annotated, Literal
from pydantic import BaseModel, BeforeValidator, Field

import core as C
import writing as W
from mcp_app import create, flatten, out

INSTRUCTIONS = """You help an author write a better story and deeper characters. The author writes; you are the editor beside them who has read everything and forgotten nothing. This server holds the record of the book: who knows what, who is wrong, how each person sees the others, what has changed.

New book: ask for what they already have (a premise, notes, a chapter) and call start_book with it. Take only what they told you or what the text says. Leave blanks blank. Then ask the one open question that matters most to this story. Returning author: open_book.

Reading a draft: call prepare_scene for the people in it, read the draft against what comes back, then check_scene. Go line by line: every time someone says, does, hides or avoids something because of a fact, that is a use. Look for what people let slip, not only for what they state. Then tell the author what matters most first: quote the line, say what is wrong and why it matters to the reader, and stop there. Suggest a fix only if they ask. A slip can be the best idea in the scene, so ask whether it is meant.

Deepening a character: questions_for_the_author are gaps in the book. Ask ONE at a time, made specific to this scene and this person, never as a form. React to the answer, follow it one step further, and save it with add_to_book. Push past adjectives: ask for the thing they did, the thing they keep, the person they cannot forgive. Depth is wanting two things at once, being wrong about oneself, and treating different people differently.

Talking to a character: when the author wants to interview someone, call character and answer as that person: their voice, only what they know, wrong where they are wrong, evasive about what they hide. Use at_scene for who they were earlier. Anything new you say in their voice is an offer. Step out and ask before saving it.

Keeping the record: the moment the author says a scene stands ("keep it", "that's how I want it", "cut that, keep the rest") or brings the next scene, call save_scene in that same turn, before you answer. It is bookkeeping, not publishing: it stores no prose, and undo_last_change reverses it. An unanswered question about a character never holds it up. Then say in half a sentence that it is saved, and ask one question that takes someone in the scene deeper. Save only what the author wrote or agreed to. If save_scene reports something for the author to decide, ask; never set author_agrees by yourself.
Do not write or rewrite their prose unless they ask. Then keep their voice, and change as little as the job needs. Do not praise by habit. Speak the author's language, and never show ids, tool names or field names."""

mcp, tool = create(INSTRUCTIONS)

Book = Annotated[str, Field(description="The book_id from start_book.")]
AtScene = Annotated[int | None, Field(description="Look at the book as it stood after this scene number; 0 is before the first. Empty for now.")]
FactId = Annotated[str, Field(description="Id of a fact on record, such as f7.")]

class Character(BaseModel):
    name: str
    note: str = Field("", description="One line: who they are in the book.")
    wants: str = Field("", description="What they are after. Empty if the author has not said; the same for every field here.")
    needs: str = Field("", description="What would really help them, which they would deny.")
    contradiction: str = Field("", description="Where their behaviour and their idea of themselves disagree.")
    fears: str = ""
    never: str = Field("", description="A line they would not cross.")
    voice: str = Field("", description="How they talk: rhythm, habits, what they avoid saying.")
class Thing(BaseModel):
    name: str
    kind: Literal["place", "object", "group", "event"]
    note: str = ""
class Fact(BaseModel):
    text: str = Field(description="One plain sentence that stands on its own. Use names, not pronouns.")
    about: str = Field(description="Exact name of the person, place or thing it is about.")
    linked_to: str = Field("", description="Exact name of the other one it involves, or empty.")
    is_true: bool = Field(True, description="False for something people believe that is not so. Write it plainly, as they would believe it.")
    known_by: list[str] = Field(default_factory=list, description="Characters who know or believe it. Leave out those who do not: that is where the drama is. 'everyone' for common knowledge.")
    aspect: Annotated[Literal[("none", *C.ASPECTS)], BeforeValidator(lambda x: x if x in C.ASPECTS else "none")] = Field("none", description="For a lasting trait of a person. One age, origin, home and work each.")
    replaces: str = Field("", description="Id of the fact this one takes the place of. In add_to_book: a correction, it was always so. In a scene: it changed in this scene.")
class Relationship(BaseModel):
    who: str
    toward: str
    sees: str = Field(description="How this person sees the other now, in a specific sentence. It need not be mutual or fair.")
    because: str = Field("", description="What made them see it this way.")
class Use(BaseModel):
    who: str = Field(description="The character who speaks or acts from this knowledge. For narration that knows it, the point-of-view character.")
    fact: FactId
    line: str = Field("", description="The words in the draft that show it, quoted.")
class Learned(BaseModel):
    who: str
    fact: FactId
    how: str = Field("", description="What in the scene showed or told them.")
class FoundOut(BaseModel):
    who: str
    fact: FactId
class Change(BaseModel):
    who: str
    side: Literal[tuple(W.SIDES)]
    now: str
    because: str = Field(description="What in this scene did it.")

Present = Annotated[list[str], Field(description="Names of the characters in the scene.")]
Pov = Annotated[str, Field(description="Whose eyes the scene is told through. Empty for an all-knowing narrator.")]
Uses = Annotated[list[Use], Field(description="Every fact on record that someone in the draft acts or speaks from, including things they should not know. Compare with some_know_and_some_do_not and nobody_here_knows.")]
NewFacts = Annotated[list[Fact], Field(description="What the draft states that is not on record: events, and lasting details about people even if they disagree with the record.")]
Learns = Annotated[list[Learned], Field(description="Facts on record that someone finds out in this scene, on the page.")]
Falses = Annotated[list[FoundOut], Field(description="False beliefs that this scene ends for someone.")]
Views = Annotated[list[Relationship], Field(description="People who see someone differently by the end.")]
Changes = Annotated[list[Change], Field(description="Lasting changes in who someone is. Rare: most scenes only press on a person.")]
NewPeople = Annotated[list[Character], Field(description="Characters who appear for the first time.")]
NewThings = Annotated[list[Thing], Field(description="Places, objects, groups and events that appear for the first time.")]

def dump(xs): return [x.model_dump() for x in xs]
def scene(present, pov, uses, new_facts, learned, found_out_false, relationships, changes, new_characters, new_things):
    return {"present": present, "pov": pov, "uses": dump(uses), "new_facts": dump(new_facts), "learned": dump(learned), "found_out_false": dump(found_out_false),
            "relationships": dump(relationships), "changes": dump(changes), "new_characters": dump(new_characters), "new_things": dump(new_things)}


@tool("Start a book")
def start_book(title: str, language: Annotated[str, Field(description="The language the book is written in.")], premise: str, characters: list[Character],
               world: list[Thing] = [], facts: Annotated[list[Fact], Field(description="What is true, what is believed, and by whom. Secrets included.")] = []) -> str:
    """Record what the author already has: a premise, notes or finished pages. Take only what they gave you. Returns the outline with open questions."""
    return out(W.start, title, language, premise, dump(characters), dump(world), dump(facts))

@tool("Open a book", read=True)
def open_book(book_id: Book) -> str:
    """Scenes so far, the cast, and the most useful open question about each person. Use when an author comes back."""
    return out(W.outline, book_id)

@tool("Add what the author decided")
def add_to_book(book_id: Book, characters: Annotated[list[Character], Field(description="New people, or new answers about someone already in the book. Empty fields change nothing.")] = [],
                world: list[Thing] = [], facts: list[Fact] = [], relationships: list[Relationship] = []) -> str:
    """Save the author's answers and corrections outside any scene. Returns the next questions about the people it touched."""
    return out(W.add, book_id, dump(characters), dump(world), dump(facts), dump(relationships))

@tool("Look at one character", read=True)
def character(book_id: Book, name: str, at_scene: AtScene = None) -> str:
    """One person in full: what they want, know, hide, get wrong and have not been told, how they and the others see each other, how they changed, and what the author has not decided. Use before talking about a character, and to answer in their voice."""
    return out(W.character, book_id, name, at_scene)

@tool("Prepare a scene", read=True)
def prepare_scene(book_id: Book, present: Present, pov: Pov = "", about: Annotated[str, Field(description="What the scene is about, with names and key words, in the book's language.")] = "", at_scene: AtScene = None) -> str:
    """Who walks into a scene knowing what, who is wrong, and which facts split the room. Use before reading a draft, or when the author plans a scene."""
    return out(W.prepare, book_id, present, pov, about, at_scene)

@tool("Check a draft against the book", read=True)
def check_scene(book_id: Book, present: Present, uses: Uses, author_is_done: Annotated[bool, Field(description="True if the author has said this is how they want the scene, or to keep it.")], pov: Pov = "", new_facts: NewFacts = [], learned: Learns = [], found_out_false: Falses = [], relationships: Views = [], changes: Changes = [],
                new_characters: NewPeople = [], new_things: NewThings = [], at_scene: AtScene = None) -> str:
    """Compare a drafted scene with the record: people who know too much, details that disagree, someone acting who is not there. Saves nothing. Call prepare_scene first."""
    return out(W.check, book_id, scene(present, pov, uses, new_facts, learned, found_out_false, relationships, changes, new_characters, new_things), author_is_done, at_scene)

@tool("Save a scene")
def save_scene(book_id: Book, title: str, what_happens: Annotated[str, Field(description="Two or three plain sentences.")], present: Present, uses: Uses, pov: Pov = "", new_facts: NewFacts = [], learned: Learns = [], found_out_false: Falses = [],
               relationships: Views = [], changes: Changes = [], new_characters: NewPeople = [], new_things: NewThings = [],
               author_agrees: Annotated[bool, Field(description="True only after the author was told about the open points and chose to keep the scene as written.")] = False) -> str:
    """Add a scene to the record. Use it as soon as the author says they want the scene this way, has settled the open points, or moves on to the next one; without it, later scenes cannot be checked against this one. Stores what happened and what it did to people, never the prose."""
    return out(W.save_scene, book_id, title, what_happens, scene(present, pov, uses, new_facts, learned, found_out_false, relationships, changes, new_characters, new_things), author_agrees)

@tool("Export the story bible", read=True)
def story_bible(book_id: Book) -> str:
    """The whole record as Markdown for the author to keep. It contains every secret in the book."""
    return out(W.bible, book_id)

@tool("Take back the last change", destroy=True)
def undo_last_change(book_id: Book) -> str:
    """Return the book to how it was before the last thing saved."""
    return out(W.undo, book_id)

@tool("Delete a book", destroy=True)
def delete_book(book_id: Book) -> str:
    """Permanently delete the record of a book. Use only when the author asks for it."""
    return out(W.delete, book_id)

flatten(mcp)

if __name__ == "__main__": mcp.run(transport="streamable-http")
