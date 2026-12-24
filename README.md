# Story Engine

A solo tabletop fantasy adventure with an AI game master. Make a hero, explore a world that grows as you play, and leave the dice to the server.

<p><img src="app/art/dm-2.webp" width="180" alt="A hooded game master drops dice onto the table"> <img src="app/art/rogue-2.webp" width="120" alt="Woodcut illustration of a rogue"> <img src="app/art/wizard-2.webp" width="120" alt="Woodcut illustration of a wizard"></p>

## At the table

Pick an adventure hook or bring your own. Roll ability scores, choose how dangerous the game should be, and answer three questions about your hero. The answers become part of the world, not just a character sheet. You make the big decisions; other characters follow their own plans and remember how you treated them.

## How a turn works

1. **Prepare.** The server rolls the check and assembles a brief for each character from the facts they know.
2. **Resolve.** The model proposes what happens. The server checks the result against the roll and checks proposed changes against the story record.
3. **Commit.** The server saves what happened, who witnessed it, and what they learned. The scene returned to the player is limited to the hero's perspective.

The distinction is simple: **the model tells the story; the server owns the state.** A fact and a character's belief about it are separate. If a ferrywoman moves away, someone who never heard the news can still look for her at the old pier. The game master sees hidden information so it can run the world; the checks catch structured conflicts and some leaks, not every subtle contradiction.

## Run locally

Requires Python 3.11. From the repository root:

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py
```

In another terminal, run `curl -fsS http://127.0.0.1:8000/healthz`. The server responds with `{"ok":true}`. Connect a local MCP client to `http://127.0.0.1:8000/mcp` using Streamable HTTP and ask to start a new adventure. The client supplies the model; the server makes no model calls and needs no API key in MCP mode. This local endpoint has no sign-in and is not intended as a public deployment.

Run the offline tests with:

```bash
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest -q
```

## In this repository

| Path | Responsibility |
|---|---|
| [`core.py`](core.py) | Story graph, per-character retrieval, turn validation, and SQLite persistence |
| [`rules.py`](rules.py) · [`table.py`](table.py) | Dice, character creation, combat, and session zero |
| [`server.py`](server.py) | MCP tool definitions and game-master instructions |
| [`app/`](app/) · [`brain.py`](brain.py) | Mana interface and its model orchestration, separate from the standalone MCP server |
| [`tests/`](tests/) | Dice consistency, knowledge boundaries, character continuity, and death modes |

See the [design notes](docs/design.md) for the mechanics and the [publishing notes](docs/publishing.md) for platform requirements. A [Dockerfile](Dockerfile) is included but has not been verified. The illustrated interface runs inside Mana, not as a standalone website. The MCP flow was tested with GPT and Gemini models in a harness, not in the ChatGPT or Gemini apps themselves. Multiplayer is not implemented.

## Rules attribution

This work includes material from the [System Reference Document 5.2.1](https://www.dndbeyond.com/srd) by Wizards of the Coast LLC, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode). The material was modified for solo play and simplified scene resolution. No separate licence has been selected for the project's code.
