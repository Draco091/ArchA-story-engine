# Story Engine

A solo fantasy adventure with an AI dungeon master. You roll a hero and make the big decisions. Everyone else has plans, secrets and memories of their own, and acts only on what they know. The server rolls the dice, so the AI cannot fudge them.

<p><img src="app/art/dm-2.webp" width="180" alt="Hooded dungeon master dropping dice"> <img src="app/art/rogue-2.webp" width="120" alt="Rogue"> <img src="app/art/wizard-2.webp" width="120" alt="Wizard"></p>

It runs in two places:

- **ChatGPT, Gemini and other MCP clients.** The chat's own model is the dungeon master, on the player's account. This server calls no AI and needs no API key.
- **An app inside [Mana](https://www.mana.space).** There, `brain.py` calls the models on the owner's credits.

## Run the server

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python server.py
```

Connect an MCP client to `http://127.0.0.1:8000/mcp` (Streamable HTTP, no sign-in) and say "let's start a new adventure". There is also a `Dockerfile`, not yet built or tested:

```bash
docker build -t story-engine .
docker run -p 8000:8000 -v stories:/data story-engine
```

| Variable | Meaning |
|---|---|
| `STORY_DB` | SQLite file. Needs a persistent disk; run one instance. |
| `KEEP_DAYS` | Stories untouched this long are deleted (default 90). |
| `DAILY_WRITES` | Scenes and new stories per day across all players (default 5000), against abuse. |
| `OPENAI_CHALLENGE` | Token served at `/.well-known/openai-apps-challenge` for domain verification. |
| `OWNER_UID`, `PUBLIC_URL`, `DAILY_TURN_LIMIT` | Only for the Mana app. Leave unset in production; `/app/*` then does not exist. |

## Run the tests

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest
```

They need no AI and no network.

## What is where

| Path | What it does |
|---|---|
| `rules.py` | Dice, classes, checks, fights, death saves, markets, levels |
| `table.py` | The opening conversation: adventure hooks, class pitches, trinkets |
| `core.py` | The story graph, who knows what, consistency checks, saves (SQLite) |
| `server.py` | The MCP tools and the instructions for the dungeon master |
| `brain.py` | Model calls, for the Mana app only |
| `app/` | The Mana app's interface and art. `app.jsx` runs inside Mana, not on its own |
| `tests/` | Checks of the promises above |
| `tools/mana_app.py` | Copies the app between Mana and this repo |
| `tools/host_sim.py` | Plays through the server with a GPT or Gemini model as the chat. Needs Mana |
| `docs/` | [How it works](docs/design.md) and [publishing](docs/publishing.md) |

## Next

Multiplayer: friends join by link in the app, or play from their own ChatGPT or Gemini chat.

## Licence

No licence has been chosen for this code yet.

The rules are based on the SRD: This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode. The material was modified: simplified for one player and one roll per scene.

Put this statement on the public website or terms page too. The listing may say "compatible with fifth edition". It must not use the names Dungeons & Dragons or D&D, their logos, or published worlds and characters.
