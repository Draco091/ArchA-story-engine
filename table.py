"""Session zero: what the dungeon master says and offers before the first scene. No AI."""
import random
import rules as R

HOOKS = ["Every night a giant knocks politely on the valley gate. Tonight nobody answered, and it said your name.",
 "The salt mine has started singing. The miners who hear it stop coming home.",
 "A dragon has paid its taxes for a hundred years. This year it sent an empty chest and a map.",
 "The town clock struck thirteen, and there is now a door in the tower that was not there before.",
 "Nobody in Harrowmere has died for a year. The gravedigger is starting to panic.",
 "The river ran backwards for an hour and left a ship in the wheat field. Someone aboard is still rowing.",
 "The queen has offered her crown to whoever can prove she is not the real queen.",
 "Your village sold its shadow to pay for the winter. Spring is here, and the buyer wants the rest.",
 "All the wolves in the pass now walk on the left side of the road and bow to one particular child.",
 "There is a tavern that appears only to people who owe a debt. You have just walked past it for the third time.",
 "The statue in the square has moved its hand. It is pointing at your house.",
 "A dead knight has come back to finish his duel. He has the wrong opponent, and it is you.",
 "Someone is stealing the last page of every book in the city. This morning they took the last page of a will.",
 "The lighthouse went dark, and something out at sea lit up to answer it.",
 "Three witches have hired you to steal back a baby. All three say it is theirs.",
 "The king's food taster has not died in thirty years. Now she wants to know why everyone else has.",
 "A map is being sold in the night market. It shows tomorrow, and there is a grave on it with today's date.",
 "The forest has sent an ambassador. It is a stag wearing a dead man's coat, and it is very well spoken."]

CLASSES = {  # what the DM says when you look at one: the pitch, how it plays
 "barbarian": ("You were never good at waiting outside.", "Hit first, take the blows, get angrier."),
 "bard": ("You have talked your way into worse places than this.", "Charm, lie, sing, and heal your friends."),
 "cleric": ("Something holy answers when you call. You have questions of your own.", "Heal, protect, and call down light."),
 "druid": ("The forest raised you. It would like a word about the people.", "Become a beast, command the weather."),
 "fighter": ("You have survived eleven battles and learned something from each.", "Solid armour, steady blade, no nonsense."),
 "monk": ("You own nothing, and you are faster than anyone who does.", "Many quick strikes, hard to touch."),
 "paladin": ("You swore an oath out loud. People are going to test it.", "Holy strength, healing hands, big promises."),
 "ranger": ("You know who came this way, when, and what they were carrying.", "Track, hide, and never miss from far off."),
 "rogue": ("You were nowhere near it, and you have three witnesses.", "Sneak, steal, strike once where it hurts."),
 "sorcerer": ("The magic was in you before you could talk. It has opinions.", "Raw fire, little control, great fun."),
 "warlock": ("You signed something. You did read most of it.", "Strange power, from someone who will collect."),
 "wizard": ("You read the book they told you not to read. Twice.", "The biggest spells and the thinnest skin.")}
SPECIES = {"human": "Short life, big plans.", "elf": "You remember this town as a forest.", "dwarf": "You hold beer and grudges equally well.", "halfling": "Always underestimated. Usually on purpose.", "gnome": "Small, curious, and slightly on fire.",
 "orc": "People step aside before you say a word.", "dragonborn": "Scales, pride, and very warm breath.", "goliath": "You duck under every doorway.", "tiefling": "The horns start conversations. The tail ends them."}
WEAK = {"strength": "You lose arm-wrestling matches to the elderly. Travel with someone who can open doors.", "dexterity": "You have never once closed a door quietly.", "constitution": "One bad oyster could finish you. Let someone else stand in front.",
 "intelligence": "You trust maps the right way up about half the time.", "wisdom": "You would buy a bridge. You may already own one.", "charisma": "When you smile, people check their pockets."}
STRONG = {"strength": "That is somebody who kicks doors off their hinges.", "dexterity": "You could steal the moon and be home for supper.", "constitution": "You are going to be very hard to kill.", "intelligence": "You will be the cleverest person in most rooms, and you will know it.",
 "wisdom": "Nothing gets past you. That will not always be a comfort.", "charisma": "They will love you. Even the ones who should know better."}

TRINKETS = ["a key that is always slightly warm", "a letter addressed to you, dated next year", "a tooth too large for any animal you know", "a silver coin with your own face on it", "a small bell that makes no sound to anyone but you",
 "half of a wedding ring", "a jar with a sleeping moth that never wakes", "a map of a town that does not exist", "a dead king's thumbprint in red wax", "a die that only rolls sevens", "a child's drawing of you, from before you were born", "a compass that points at someone",
 "a glass eye that weeps at noon", "a black feather heavier than a hammer", "a page torn from a book of true names", "a music box that plays a different last note each time", "a knot nobody has managed to untie", "a ticket for a ferry that sank", "a candle that burns downward into cold", "a list of nine names, eight crossed out"]

QUESTIONS = [{"ask": "Who did you leave behind to come here?", "answers": ["Someone who begged me not to go", "Nobody. That is the problem", "Someone who thinks I am dead"]},
 {"ask": "What is the one thing you will never do again?", "answers": ["Trust a friend with a secret", "Run while others stay", "Take an order"]},
 {"ask": "Someone in this place already knows you. Why?", "answers": ["I owe them more than money", "I once saved their life", "I lied to them, and they believed me"]}]
STAKES = {"story": ("No death", "You fall, you pay for it, you get up again."), "fate": ("Tokens of Fate", "You can die, but a token buys your life back."), "mortal": ("Real death", "Three failed saves and it is over. No way out.")}

def hooks(n=3, skip=()): return random.SystemRandom().sample([h for h in HOOKS if h not in skip] or HOOKS, n)
def trinket(): i = random.SystemRandom().randrange(20); return {"roll": i + 1, "text": TRINKETS[i]}
def reaction(scores):
    a = sorted(R.ABILITIES, key=lambda k: -scores[k]); return STRONG[a[0]] + " " + (WEAK[a[-1]] if scores[a[-1]] < 11 else "And no real weakness. Suspicious.")
def zero():
    """What the chat's DM needs to open the session."""
    return {"hooks": hooks(), "classes": {k: f"{v[0]} {v[1]}" for k, v in CLASSES.items()}, "species": SPECIES, "stakes": {k: f"{v[0]}: {v[1]}" for k, v in STAKES.items()}, "how_to_run_it":
      "Open the session like a DM at a real table: warm, quick, a little theatrical, in the user's language. ONE question per message, two to five short lines each, and react to what they said before asking the next. Skip whatever they already told you.\n"
      "1. Pitch the three hooks, or build on their own idea. 2. How dangerous should it be: the three stakes. 3. Who walks in: offer three classes that suit the hook, with your one-line pitch, and say there are twelve. 4. Species, same way. "
      "5. Call roll_hero. Tell the six rolls one by one with a reaction to the best and the worst, then the trinket they find in their pocket; they may swap scores or roll again. "
      "6. Ask three questions made for exactly this hero and this hook, one at a time: someone they left, a line they will not cross, someone here who already knows them. Offer three answers each and take their own. 7. Their name. Then plan_story and create_story at once, with their answers in table_answers. Everything they said is true in this world."}
