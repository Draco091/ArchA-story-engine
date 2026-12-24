# How Story Engine works

## The idea

Most continuity mistakes are not about eye colour. They are a character reacting to something they were never told, or forgiving someone for a thing the reader knows they have not heard about. So the unit of the record is not the character sheet but the fact, and every fact says who knows it.

```
fact     Tomas sold the ferry to pay for the clinic
about    Tomas, linked to Adela
true     yes
known    Tomas: before the book
         Adela: before the book
         Ines:  scene 9, found the receipt
```

A belief that is not so is the same record with `true: no`. When something changes, the old fact ends and the new one begins. Whoever was not told keeps believing the old one.

## Who does what

The chat's model reads. It finds the lines where someone acts from a fact, and it talks with the author. The server remembers and compares. It has no model of its own, so its answers do not vary: the same scene against the same record gives the same notes.

1. `prepare_scene` returns the people in the scene with what each one knows and believes, and the facts that split the room.
2. The model reads the draft against that and calls `check_scene` with every use of a fact, every new detail, and what people learn.
3. The server returns notes. `knowledge` and `record` notes need a decision from the author. `compare` and `presence` notes are only pointed out.
4. `save_scene` adds the scene. If the author keeps a line that breaks the record, the record is changed to match.

## Depth

A character starts with six open sides: wants, needs, contradiction, fears, a line they would not cross, and voice. The questions come from what is missing in the book, in order of how much they usually give a scene: someone who has gone through several scenes unchanged, an empty side, a person who is wrong about nothing, a person with no secret, a relationship that only runs one way, no past that still acts on them.

They are questions, not requirements. Nothing is refused for being unanswered.

## Time

Facts, knowledge, relationships and changes all carry a scene number, so the book can be read as it stood after any scene. Scenes are numbered in the order they are saved. Use `at_scene` to check a flashback, or a rewrite of an early chapter, against what was known then.

## Limits

- The server checks what the model reports. A subtle reference the model does not notice is not caught.
- Contradictions are found reliably for age, origin, home and work. Other details are compared by shared words and offered as a question.
- Scenes cannot be reordered or replaced yet, only added and taken back.
- Someone added later does not automatically know what was common knowledge before they arrived.

## The adventure

The game uses the same graph with one person at the centre.

- **Dice.** Every roll comes from an HMAC of the story's secret seed and the turn number. Asking twice gives the same roll, and undoing a move does not buy a new one. `play_turn` recomputes it and refuses a scene that does not match. Hit points, damage and experience are written only by the server.
- **A turn.** `prepare_turn` rolls and returns a brief in which each character has only their own knowledge. The model decides for each of them and calls `play_turn`. The server refuses decisions based on facts a character lacks, and returns only what the hero perceived.
- **People.** Anyone the hero meets face to face gets wants, a plan and a past. They keep the moments they shared with the hero, and show another side of themselves as those add up.
- **Death.** Chosen at the start: no death, death with tokens that can buy a life back, or three failed saves and it is over.
- **Rules.** Simplified fifth edition: one main roll per scene, up to three rounds in a fight turn, companions with their own minds.

The model that runs the game sees every secret, because it plays everyone. The checks catch plain leaks, not every paraphrase. Games untouched for 90 days are deleted; books are not.
