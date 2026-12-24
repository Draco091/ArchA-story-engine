# Story Engine

An editor's memory for fiction writers. It keeps track of what every character knows, gets wrong, hides, and thinks of the others, and holds each new scene up against it.

It runs as a tool inside an AI chat. You write; the chat reads your draft and talks it through with you; Story Engine remembers the book and finds the places where it disagrees with itself.

## What that looks like

In this book Tomas sold the family ferry to pay for his mother's treatment. She made him promise not to tell his sister Ines, who thinks he gambled it away. Then the author writes this:

> Ines put the keys down harder than she meant to. "You could have sold anything else. After the clinic, after all of that, you sell the one thing Father left?" At thirty-five she still could not say his name in this kitchen.

The check points out:

> **Ines does not know this yet:** The ferry money paid for Adela's treatment at the clinic. Known so far by Tomas, Adela. The line: "After the clinic, after all of that"
>
> **Ines's age is already settled** by "Ines is thirty-eight years old."
>
> **Nobody learns anything, changes their mind or sees someone differently here.** What is different for Ines when the scene ends?

Run it yourself, without any AI: `python examples/ferry_house.py`.

## What it does for a character

- **Knowledge has an owner.** Every fact records who knows it, how they found out, and in which scene. Beliefs can be false, and people go on believing something that has stopped being true until they hear otherwise.
- **Relationships have two sides.** What Ines thinks of Tomas is stored apart from what he thinks of her, along with what changed it.
- **People change on the record.** You can ask who someone was after scene 3, or check a flashback against what was known back then.
- **Gaps become questions.** What does she need that she would deny needing? What is he wrong about, and who could tell him? He has been in three scenes and nothing has changed in him: what have they cost? The chat asks these one at a time, about your scene.
- **You can interview them.** A character answers in their own voice, from what they know, and stays evasive about what they hide.

The author has the last word. A slip may be the best idea in the scene, so notes never rewrite anything. If you keep the line, the record follows the draft. The server stores facts and short scene summaries, never your prose.

## Run it

Requires Python 3.11.

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py
```

Connect an MCP client to `http://127.0.0.1:8000/mcp` (Streamable HTTP) and tell it about your book. The client brings the model; this server calls none and needs no API key. There is no sign-in: whoever has a book's id can open it, so keep the server local or put your own access control in front.

```bash
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest -q
```

## The adventure

<img src="app/art/dm-2.webp" width="150" align="right" alt="Woodcut of a hooded game master dropping dice">

The engine began as a solo tabletop adventure, and that is still here. The same knowledge graph runs a world you can walk into: characters act on their own plans, know only what they have seen, and remember how you treated them. The server rolls the dice, so the storyteller cannot fudge them.

`python adventure_server.py` starts it. There is also an illustrated interface in [`app/`](app/), which runs inside [Mana](https://www.mana.space).

## In this repository

| Path | What it does |
|---|---|
| [`writing.py`](writing.py) | The book: scenes, relationships, time, checks, questions |
| [`server.py`](server.py) | The author's tools, and how the chat should behave as an editor |
| [`core.py`](core.py) | The knowledge graph both sides share, and the adventure's turns |
| [`adventure_server.py`](adventure_server.py), [`rules.py`](rules.py), [`table.py`](table.py) | The adventure: tools, dice and combat, opening conversation |
| [`app/`](app/), [`brain.py`](brain.py) | The adventure's interface in Mana and its model calls |
| [`tests/`](tests/), [`examples/`](examples/) | Offline tests and the worked example |

[How it works](docs/design.md) covers the design and its limits.

## Status

Tested in scripted conversations with GPT and Gemini models, in English and Persian, over the real MCP connection. Not yet tested inside the ChatGPT or Gemini apps. The checks compare what the model finds in a draft with the record, so a reference the model misses is not caught. The Dockerfile has not been built.

No licence has been chosen for the code yet.

## Rules attribution

The adventure includes material from the [System Reference Document 5.2.1](https://www.dndbeyond.com/srd) by Wizards of the Coast LLC, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode). The material was modified for solo play and simplified scene resolution.
