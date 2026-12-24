# How Story Engine works

Copied from the design notes in Mana by `tools/mana_app.py pull`. Edit them there.

## Dice nobody can fudge
Every die comes from an HMAC of the story's secret `seed` and the turn number. Asking twice gives the same roll, and taking back a move does not buy a new one. `prepare_turn` stays read-only because of this. The check is signed into `turn_code`; `play_turn` recomputes the roll and refuses a scene whose `outcome` differs. HP, XP, damage and points are written only by `rules.settle`. Never send `seed` to a client. Hero scores are signed too (`hero_code`).

## A scene in a chat
1. `prepare_turn`: the DM names the check, difficulty, edge, power or target (an offered option carries its own). It returns the roll plus the brief: each character's profile and only the facts they know, hidden threads, hero, foes.
2. The model decides for each character, resolves the scene and calls `play_turn`, which also takes foes_appear, fight_ends, companions, market, deaths, hurt, rest, milestone, items and gold.
3. The server refuses decisions based on facts the character lacks, secrets told without being learned, and results that contradict the dice.
4. It returns only what the hero perceived, with dice line, changes and status.
New adventure: `session_zero` (the DM runs it as a conversation, one question per message), `roll_hero`, `plan_story`, `create_story`. Level ups: `level_up`.

## People (never contradictory, more alive over time)
- **The record:** a lasting trait of a person is an ordinary fact with an aspect `a` (looks, age, origin, home, work, family, past, habit, likes, skill, belief). One age, origin, home and work each; age, origin and past never change. `clash()` refuses a fact that breaks this; a real change sets `replaces`, which ends the old fact (`holds: false`, `ended`) while people who have not heard still believe it.
- **Checks:** chat DM: refused with the reason, and similar facts must be compared once (`compared`). Mana: `_tidy` drops them, then `_mend` (a model as continuity editor) rewrites events and facts that disagree with the record before anything is saved; see `st.mended`. After narration, `keep` turns lasting details the narrator invented into facts.
- **Bonds:** `profiles[w].bond[hero id]`: moments (neutral text, shown to the player) with private feelings and a trust shift (not shown). Keyed by hero id so several heroes could each have their own.
- **Deepening:** at 1, 2, 4, 6 and 9 shared moments the brief asks for a new side of that person, or one of their own unrevealed facts.
- **New people:** anyone the hero meets face to face gets a full mind (`_flesh` in Mana, `new_people` and `needs_a_mind` in a chat). Only `seen_by` counts as being there; someone merely talked about stays where they are.
- **Who acts:** everyone present plus up to 4 absent people, longest idle first (`awake`).
- The app's People tab is `folk()`: only what the hero knows.

## Death modes (`hero.stakes`, chosen on the start page)
`story` no death (fall, pay a price, wake; companions safe too), `fate` tokens (default, and all older stories), `mortal` death saves without tokens. Only `fate` earns, shows or sells tokens.

## Multiplayer (decided 2026-12-24, nothing built)
The user chose a mix: friends join by link in the app, and each player can also play from their own ChatGPT or Gemini chat. The user wanted the GitHub repo first. Suggested earlier, not confirmed: 2 to 4 players and a time limit per turn. Still open: whether app players and chat players sit in the same game, and which AI resolves a shared turn.
Already fits: knowledge, seen_by and bonds are per person. Would change: `hero` and `main` become a list, `view()` takes the viewer, actions are collected before a turn resolves, and the app needs access for guests.

## House rules (simplified fifth edition for one player)
- One roll per scene. A fight turn is up to 3 rounds, stopping when someone falls or the hero is bloodied.
- Class features and spells share one pool of points and a few effects: extra damage, all foes, ward, advantage, healing, just works.
- **Dying:** at 0 HP the hero is dying (`st.dying`). `death_save` rolls instantly, no AI: 10+ succeeds, 1 counts as two failures, 20 is up with 1 HP; a standing companion present gives advantage. Three successes set `after: stable` (the next scene wakes them, companions finish the fight or it is lost), three failures `after: dead` (one last scene, then `over`). Undo history is wiped at the fall, so nobody takes back a death.
- **Tokens of Fate:** start with 1, hold at most 3. Spend at any point while dying, even after the third failure, to stand up with half HP. Sources: every second milestone (milestones at least 4 scenes apart), and special markets.
- **Markets:** the DM opens them, the server sets stock and price. Special ones at least 6 scenes apart; the brief nudges the DM after 9 quiet scenes, or 6 with no Fate left. Only special ones sell Fate, dearer each time. `buy` takes no scene. Winning fights gives gold.
- **Companions:** up to 3 story characters, roles guardian, striker, healer, mage. They act by the dice in fights but keep their own mind and can refuse, leave or turn on the hero. Down in a fight, they roll their own saves and can truly die; the DM cannot kill them by decree. XP is shared.
- Foes scale with level and party size, up to 6 at once. Simulated, full HP, no Fate spent: alone, normal falls about 2%, tough 7 to 24%, deadly 46 to 77%; a fall is fatal a bit under half the time.
- Every level brings a choice: skill (2, 6, 10), power (3, 5, 7, 9), ability +2 (4, 8). XP table is the official one; a failed check gives half XP.

## Known limits
- Contradiction checks are strong, not perfect: paraphrased conflicts depend on the continuity model in Mana and on the chat's own model in ChatGPT or Gemini.
- The chat's model sees the secrets, since it plays everyone. The checks catch plain leaks by shared words, not paraphrase.
- Each scene adds about 4,000 to 9,000 tokens to the chat. `get_story` with the story id continues in a fresh chat.
- Not tested inside ChatGPT or Gemini themselves.
