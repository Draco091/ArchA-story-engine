"""Tabletop rules: dice, hero, checks, fights, experience, level ups. No AI and no storage.

A solo-play adaptation of fifth-edition rules, simplified so that one scene needs one roll.
Every die comes from the story's own seed and the turn number, so asking twice gives the same roll, nobody can
fudge it, and taking back a move does not buy a new one.

This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC,
available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0
International License, available at https://creativecommons.org/licenses/by/4.0/legalcode. The material was modified.
"""
import base64, hashlib, hmac, random, re

ABILITIES = ("strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma")
SKILLS = {"athletics": "strength", "acrobatics": "dexterity", "sleight of hand": "dexterity", "stealth": "dexterity",
          "arcana": "intelligence", "history": "intelligence", "investigation": "intelligence", "nature": "intelligence", "religion": "intelligence",
          "animal handling": "wisdom", "insight": "wisdom", "medicine": "wisdom", "perception": "wisdom", "survival": "wisdom",
          "deception": "charisma", "intimidation": "charisma", "performance": "charisma", "persuasion": "charisma"}
CHECKS = ("none", "attack", *SKILLS, *ABILITIES)  # a bare ability is a saving throw
DC = {"easy": 10, "medium": 15, "hard": 20, "very hard": 25}
THREATS = ("weak", "normal", "tough", "deadly")
XP = (0, 300, 900, 2700, 6500, 14000, 23000, 34000, 48000, 64000)
MAX_LEVEL = 10
CHECK_XP = {10: 20, 15: 35, 20: 60, 25: 100}
FOE_XP = {"weak": 25, "normal": 50, "tough": 100, "deadly": 200}
MILESTONE_XP = 100
SPECIES = {"human": "persuasion", "elf": "perception", "dwarf": "history", "halfling": "stealth", "gnome": "investigation", "orc": "intimidation",
           "dragonborn": "intimidation", "goliath": "athletics", "tiefling": "deception"}
POTION = "Potion of Healing"
GREATER = "Potion of Greater Healing"
POTIONS = {POTION: "h2d4+2", GREATER: "h4d4+4"}
FATE = "Token of Fate"   # spent to refuse death
STAKES = {"story": "No death. At 0 HP the hero goes down, pays a lasting price and wakes. Companions cannot die in a fight either.",
          "mortal": "Death is real. At 0 HP the hero rolls death saves, three failures end the adventure, and nothing can buy them off.",
          "fate": "Death is real, but a Token of Fate can be spent to refuse it. Tokens are earned at milestones and sold in rare markets."}
def mode(h): return h.get("stakes", "fate")
def set_stakes(h, m): h["stakes"] = m if m in STAKES else "fate"; h["fate"] = 1 if h["stakes"] == "fate" else 0
MAX_FATE, MAX_PARTY, MAX_FOES = 3, 3, 6
SPOILS = {"weak": 1, "normal": 3, "tough": 8, "deadly": 20}  # d6 of gold, before level
# Companions: starting hp, hp per level, armor class, to hit, damage die, damage bonus
ROLES = {"guardian": (12, 7, 17, 2, 6, 1), "striker": (9, 6, 14, 3, 8, 2), "healer": (9, 5, 14, 2, 6, 0), "mage": (7, 4, 12, 3, 10, 1)}

# Powers: name, level it unlocks, effect, what it does in the story. Effects: x extra damage dice on a hit, a hits every foe,
# w ward (foes strike at disadvantage for half damage), e advantage, h healing dice, t it simply works, no roll.
def _p(*rows): return [{"name": n, "level": l, "fx": fx, "text": t} for n, l, fx, t in rows]
CLASSES = {
 "barbarian": dict(hd=12, order="strength constitution dexterity wisdom charisma intelligence", saves="strength constitution", skills="athletics intimidation perception survival", weapon=("greataxe", 12, "strength"), points="Rage",
   ac=lambda m: 10 + m["dexterity"] + m["constitution"], powers=_p(
   ("Rage", 1, "x1d6 w", "Fury that shrugs off blows."), ("Reckless Attack", 3, "x2d6 e", "Strike with no thought for safety."), ("Danger Sense", 3, "e", "Feel a trap or an ambush coming."),
   ("Brutal Strike", 5, "x4d6", "One blow that breaks shields and doors."), ("Intimidating Presence", 7, "e w", "A roar that freezes a crowd."), ("Relentless Rage", 9, "h5d12", "Refuse to fall."))),
 "bard": dict(hd=8, order="charisma dexterity constitution wisdom intelligence strength", saves="dexterity charisma", skills="performance persuasion deception insight", weapon=("rapier", 8, "dexterity"), points="Inspiration",
   ac=lambda m: 14 + m["dexterity"], powers=_p(
   ("Bardic Inspiration", 1, "e", "A few notes that steady the hand."), ("Healing Word", 3, "h3d4", "A word that closes wounds."), ("Charm Person", 3, "e", "A stranger sees you as a friend, for a while."),
   ("Shatter", 5, "x5d8 a", "A ringing note that bursts stone and bone."), ("Dimension Door", 7, "t", "Step to a place you can picture nearby."), ("Hypnotic Pattern", 9, "x4d8 w e", "Twisting colours that hold a room still."))),
 "cleric": dict(hd=8, order="wisdom constitution strength charisma dexterity intelligence", saves="wisdom charisma", skills="religion medicine insight persuasion", weapon=("mace", 6, "strength"), spell=("Sacred Flame", 8, "wisdom"), points="Prayers",
   ac=lambda m: 15 + min(2, m["dexterity"]), powers=_p(
   ("Cure Wounds", 1, "h2d8", "Lay a hand on a wound and close it."), ("Guiding Bolt", 3, "x4d6", "A lance of light."), ("Shield of Faith", 3, "w", "A shimmer that turns blades."),
   ("Spirit Guardians", 5, "x3d8 a", "Spirits wheel around you and strike."), ("Divination", 7, "t", "Ask your god one question and get a true omen."), ("Flame Strike", 9, "x6d6 a", "A pillar of holy fire."))),
 "druid": dict(hd=8, order="wisdom constitution dexterity intelligence charisma strength", saves="intelligence wisdom", skills="nature survival animal handling,perception", weapon=("Starry Wisp", 8, "wisdom"), points="Wild magic",
   ac=lambda m: 13 + m["dexterity"], powers=_p(
   ("Wild Shape", 1, "e w", "Take the shape of a beast."), ("Moonbeam", 3, "x3d8", "A column of pale, burning light."), ("Speak with Animals", 3, "t", "Ask a beast what it has seen."),
   ("Call Lightning", 5, "x3d10 a", "Bring down the storm."), ("Stoneskin", 7, "w", "Skin like granite."), ("Commune with Nature", 9, "t", "The land tells you what moves on it."))),
 "fighter": dict(hd=10, order="strength constitution dexterity wisdom charisma intelligence", saves="strength constitution", skills="athletics intimidation perception insight", weapon=("longsword", 8, "strength"), points="Grit",
   ac=lambda m: 18, powers=_p(
   ("Second Wind", 1, "h2d10", "Catch your breath mid-fight."), ("Action Surge", 3, "x3d8", "Push past the limit and strike again."), ("Tactical Mind", 3, "e", "See the plan inside the chaos."),
   ("Shield Wall", 5, "w", "Give no opening at all."), ("Whirlwind", 7, "x4d8 a", "One sweep, every enemy in reach."), ("Indomitable", 9, "h5d10", "Stand up again."))),
 "monk": dict(hd=8, order="dexterity wisdom constitution strength intelligence charisma", saves="strength dexterity", skills="acrobatics stealth insight athletics", weapon=("open hand", 6, "dexterity"), points="Focus",
   ac=lambda m: 10 + m["dexterity"] + m["wisdom"], powers=_p(
   ("Flurry of Blows", 1, "x2d6", "Too fast to follow."), ("Patient Defense", 3, "w", "Every blow finds air."), ("Step of the Wind", 3, "e", "Run along walls, leap a courtyard."),
   ("Stunning Strike", 5, "x2d8 w", "A touch that locks the body."), ("Wholeness of Body", 7, "h5d8", "Breathe, and the wound closes."), ("Quivering Palm", 9, "x8d6", "One touch. Then wait."))),
 "paladin": dict(hd=10, order="strength charisma constitution wisdom dexterity intelligence", saves="wisdom charisma", skills="persuasion athletics religion insight", weapon=("longsword", 8, "strength"), points="Oath",
   ac=lambda m: 18, powers=_p(
   ("Lay on Hands", 1, "h2d8", "Heal with a touch."), ("Divine Smite", 3, "x3d8", "Holy light in the blade."), ("Zone of Truth", 3, "e", "Lies stick in the throat."),
   ("Aura of Protection", 5, "w", "Harm slides away from you."), ("Radiant Strikes", 7, "x5d8", "Every blow burns with light."), ("Restoring Touch", 9, "h6d8", "Lift a curse, mend a body."))),
 "ranger": dict(hd=10, order="dexterity wisdom constitution strength intelligence charisma", saves="strength dexterity", skills="survival perception stealth nature", weapon=("longbow", 8, "dexterity"), points="Hunt",
   ac=lambda m: 12 + m["dexterity"], powers=_p(
   ("Hunter's Mark", 1, "x1d8 e", "Name your quarry; it cannot lose you."), ("Pass without Trace", 3, "e", "No footprint, no sound."), ("Goodberry", 3, "h3d6", "A handful of berries that feed and heal."),
   ("Spike Growth", 5, "x4d6 a", "The ground itself turns on them."), ("Freedom of Movement", 7, "t", "No rope, web or grip can hold you."), ("Arrow Storm", 9, "x6d6 a", "The sky fills with shafts."))),
 "rogue": dict(hd=8, order="dexterity charisma constitution intelligence wisdom strength", saves="dexterity intelligence", skills="stealth sleight of hand,deception perception", weapon=("shortsword", 6, "dexterity"), points="Cunning",
   ac=lambda m: 12 + m["dexterity"], powers=_p(
   ("Cunning Action", 1, "e", "Already gone when they turn round."), ("Uncanny Dodge", 3, "w", "The blade only grazes you."), ("Steady Aim", 3, "x2d6 e", "Wait for the moment, then take it."),
   ("Fast Hands", 5, "t", "One small theft or sleight that nobody sees."), ("Supreme Sneak", 7, "e w", "A shadow among shadows."), ("Devious Strikes", 9, "x6d6", "The cut that ends it."))),
 "sorcerer": dict(hd=6, order="charisma constitution dexterity wisdom intelligence strength", saves="constitution charisma", skills="arcana persuasion deception intimidation", weapon=("Sorcerous Burst", 8, "charisma"), points="Sorcery",
   ac=lambda m: 12 + m["dexterity"] + m["charisma"], powers=_p(
   ("Burning Hands", 1, "x2d6 a", "A fan of flame from your fingers."), ("Shield", 3, "w", "A wall of force, just in time."), ("Misty Step", 3, "t", "Vanish and stand somewhere you can see."),
   ("Fireball", 5, "x5d6 a", "A bright streak, then a roar."), ("Greater Invisibility", 7, "e w", "Unseen, even as you strike."), ("Cone of Cold", 9, "x6d8 a", "Winter, all at once."))),
 "warlock": dict(hd=8, order="charisma constitution dexterity wisdom intelligence strength", saves="wisdom charisma", skills="arcana deception intimidation investigation", weapon=("Eldritch Blast", 10, "charisma"), points="Pact",
   ac=lambda m: 12 + m["dexterity"], powers=_p(
   ("Hex", 1, "x1d8 e", "A curse that eats at one enemy."), ("Hellish Rebuke", 3, "x3d8", "Those who hurt you burn."), ("Suggestion", 3, "e", "A reasonable request that is hard to refuse."),
   ("Vampiric Touch", 5, "x3d6 h3d6", "Take their life for your own."), ("Dimension Door", 7, "t", "Step to a place you can picture nearby."), ("Hold Monster", 9, "e w", "Every muscle stops."))),
 "wizard": dict(hd=6, order="intelligence constitution dexterity wisdom charisma strength", saves="intelligence wisdom", skills="arcana investigation history insight", weapon=("Fire Bolt", 10, "intelligence"), points="Spells",
   ac=lambda m: 13 + m["dexterity"], powers=_p(
   ("Magic Missile", 1, "x3d4 e", "Darts of force that rarely miss."), ("Shield", 3, "w", "A wall of force, just in time."), ("Invisibility", 3, "e w", "Gone from sight."),
   ("Fireball", 5, "x5d6 a", "A bright streak, then a roar."), ("Polymorph", 7, "t", "Turn one creature into another."), ("Telekinesis", 9, "t w", "Move what you look at."))),
}
def _words(s, known):
    out, s = [], s.replace(",", " ")
    for k in sorted(known, key=len, reverse=True):
        if re.search(rf"\b{k}\b", s): out.append(k); s = re.sub(rf"\b{k}\b", " ", s)
    return out
for _c in CLASSES.values(): _c["skills"], _c["saves"], _c["order"] = _words(_c["skills"], SKILLS), _c["saves"].split(), _c["order"].split()

mod = lambda score: (score - 10) // 2
signed = lambda n: f"+{n}" if n >= 0 else f"-{-n}"
prof = lambda lvl: 2 + (lvl - 1) // 4
slug = lambda s: re.sub(r"[^a-z0-9]+", "-", str(s).lower().replace("'", "")).strip("-")


# ---------- dice ----------
def sign(key, text, n=8): return hmac.new(str(key).encode(), text.encode(), hashlib.sha256).hexdigest()[:n]
class Dice:
    def __init__(self, seed, what): self.r = random.Random(int(sign(seed, what, 64), 16))
    def d(self, sides): return self.r.randint(1, sides)
    def roll(self, n, sides): return sum(self.d(sides) for _ in range(n))
    def d20(self, edge=0):
        a = [self.d(20)] + ([self.d(20)] if edge else []); return (max(a) if edge > 0 else min(a)), a

def roll_scores():
    """4d6, drop the lowest, six times. A hopeless set is thrown again, as at most tables."""
    r = random.SystemRandom()
    while True:
        sets = [sorted((r.randint(1, 6) for _ in range(4)), reverse=True) for _ in range(6)]; got = [sum(s[:3]) for s in sets]
        if max(got) >= 15 and sum(map(mod, got)) >= 4: return sets, got


# ---------- hero ----------
def place(cls, scores): return dict(zip(CLASSES[cls]["order"], sorted(scores, reverse=True)))
def make(cls, species, scores):
    c = CLASSES[cls]; con = mod(scores["constitution"]); hp = max(6, c["hd"] + con + 2)  # +2: a solo hero has no party
    skills = list(c["skills"]); extra = SPECIES[species]; skills.append(extra if extra not in skills else next(s for s in ("perception", "insight", "athletics", "stealth") if s not in skills))
    h = {"class": cls, "species": species, "level": 1, "xp": 0, "scores": {a: int(scores[a]) for a in ABILITIES}, "skills": skills, "hp": hp, "max_hp": hp, "powers": [c["powers"][0]["name"]], "points": 0, "items": [c["weapon"][0] if c["weapon"][0].islower() else "travelling staff", POTION], "gold": 15, "rested": 1, "milestone": 0, "fate": 1, "deeds": 0, "fate_bought": 0, "market": 0}
    h["points"] = max_points(h); return h
def max_points(h): return 2 + (h["level"] - 1) // 2 + (h["level"] >= 5)
def mods(h): return {a: mod(s) for a, s in h["scores"].items()}
def ac(h): return CLASSES[h["class"]]["ac"](mods(h))
def bonus(h, check):
    m = mods(h)
    if check in SKILLS: return m[SKILLS[check]] + (prof(h["level"]) if check in h["skills"] else 0)
    if check in m: return m[check] + (prof(h["level"]) if check in CLASSES[h["class"]]["saves"] else 0)
    return m[weapon(h)[2]] + prof(h["level"])
def weapon(h):
    c = CLASSES[h["class"]]; w = c["weapon"]; s = c.get("spell"); m = mods(h); return s if s and m[s[2]] >= m[w[2]] else w
def attacks(h):
    n = 2 if h["class"] == "monk" else 1; return n if h["class"] == "rogue" else n + (h["level"] >= 5)
def sneak(h): return (h["level"] + 1) // 2 if h["class"] == "rogue" else 0
def power(h, name):
    k = slug(name)
    for q, heal in POTIONS.items():
        if k == slug(q): return {"name": q, "level": 1, "fx": heal, "text": "Drink it.", "item": True} if q in h["items"] else None
    return next((p for p in CLASSES[h["class"]]["powers"] if slug(p["name"]) == k and p["name"] in h["powers"]), None)
def fx(h, p):
    """Effects of a power at the hero's level: one more die for every two levels since it was learned."""
    out = {}
    for part in (p["fx"].split() if p else []):
        g = re.fullmatch(r"([xh])(\d+)d(\d+)(?:\+(\d+))?", part)
        if g: out[g[1]] = (int(g[2]) + (0 if p.get("item") else (h["level"] - p["level"]) // 2), int(g[3]), int(g[4] or 0))
        else: out[part] = True
    return out
def explain(h, p):
    f = fx(h, p); s = []
    if "x" in f: s.append(f"+{f['x'][0]}d{f['x'][1]} damage" + (" to every foe" if "a" in f else ""))
    if "h" in f: s.append(f"heals {f['h'][0]}d{f['h'][1]}" + (f"+{f['h'][2]}" if f['h'][2] else ""))
    if "w" in f: s.append("foes strike at disadvantage for half damage")
    if "e" in f: s.append("advantage")
    if "t" in f: s.append("simply works, no roll")
    return ", ".join(s)

def level_for(xp): return max(i + 1 for i, x in enumerate(XP) if xp >= x)
def level_choice(h):
    """The next level's choice, once there is enough experience for it."""
    n = h["level"] + 1
    if n > MAX_LEVEL or h["xp"] < XP[n - 1]: return None
    if n in (4, 8): kind, opts = "ability", [a for a in ABILITIES if h["scores"][a] < 20]
    elif n % 2: kind, opts = "power", [p["name"] for p in CLASSES[h["class"]]["powers"] if p["level"] <= n and p["name"] not in h["powers"]]
    else: kind, opts = "skill", [s for s in SKILLS if s not in h["skills"]]
    ask = {"ability": "Raise one ability by 2.", "power": "Learn one new power.", "skill": "Train one new skill."}[kind]; ps = {p["name"]: p for p in CLASSES[h["class"]]["powers"]}
    return {"to_level": n, "kind": kind, "ask": ask, "options": [{"name": o, "text": f"{ps[o]['text']} {explain({**h, 'level': n}, ps[o]).capitalize()}." if kind == "power" else f"{h['scores'][o]} becomes {min(20, h['scores'][o] + 2)}" if kind == "ability" else SKILLS[o]} for o in opts]}
def level_up(h, seed, choice):
    c = level_choice(h); hit = next((o["name"] for o in c["options"] if slug(o["name"]) == slug(choice)), None) if c else None
    if not hit: return None
    before = max_points(h); con = mods(h)["constitution"]; h["level"] = c["to_level"]; hd = CLASSES[h["class"]]["hd"]
    if c["kind"] == "ability": h["scores"][hit] = min(20, h["scores"][hit] + 2)
    else: h["powers" if c["kind"] == "power" else "skills"].append(hit)
    die = Dice(seed, f"hp{h['level']}").d(hd); gain = max(1, max(die, hd // 2) + mods(h)["constitution"]) + (mods(h)["constitution"] - con) * (h["level"] - 1)
    h["max_hp"] += gain; h["hp"] = min(h["max_hp"], h["hp"] + gain); h["points"] += max_points(h) - before
    return {"level": h["level"], "chose": hit, "hp_die": f"d{hd}: {die}" + (f", counted as {hd // 2}" if die < hd // 2 else ""), "hp_gained": gain, "max_hp": h["max_hp"]}

def sheet(h):
    """The character sheet, safe to show the player."""
    c = CLASSES[h["class"]]; m = mods(h); w = weapon(h); n = h["level"]; ps = [power(h, p) for p in h["powers"]]
    return {"class": h["class"], "species": h["species"], "level": n, "xp": h["xp"], "next_level_at": XP[n] if n < MAX_LEVEL else None, "hp": h["hp"], "max_hp": h["max_hp"], "armor_class": ac(h), "proficiency": prof(n),
            "abilities": {a: {"score": h["scores"][a], "mod": m[a], "save": bonus(h, a)} for a in ABILITIES}, "skills": {s: bonus(h, s) for s in sorted(h["skills"])},
            "attack": {"with": w[0], "bonus": bonus(h, "attack"), "damage": f"1d{w[1]}{signed(m[w[2]]) if m[w[2]] else ''}" + (f" +{sneak(h)}d6 sneak attack" if sneak(h) else ""), "per_round": attacks(h)},
            "points_name": c["points"], "points": h["points"], "max_points": max_points(h), "powers": [{"name": p["name"], "text": p["text"], "effect": explain(h, p)} for p in ps], "items": h["items"], "gold": h["gold"], "fate": h["fate"], "stakes": mode(h), "level_up": level_choice(h)}
def status(h):
    s = f"Level {h['level']} {h['species']} {h['class']} | HP {h['hp']}/{h['max_hp']} | {CLASSES[h['class']]['points']} {h['points']}/{max_points(h)} | {'Fate %d | ' % h['fate'] if mode(h) == 'fate' else ''}XP {h['xp']}" + (f"/{XP[h['level']]}" if h["level"] < MAX_LEVEL else "")
    return s + (" | LEVEL UP READY" if level_choice(h) else "")


# ---------- foes ----------
def foe(name, threat, lvl, i, crowd=0):
    """Foes grow with the hero, and with the company they face, so a tough one is always tough."""
    t = THREATS.index(threat); p = prof(lvl)
    hp = [5 + 2 * lvl, 8 + 6 * lvl, 14 + 9 * lvl, 20 + 14 * lvl][t]; dmg = [(1, 4, lvl // 3), (1, 6, 1 + lvl // 2), (1, 8, 1 + lvl), (2, 6, 1 + lvl)][t]
    if crowd: hp = round(hp * (1 + .2 * crowd)); dmg = (dmg[0], dmg[1], dmg[2] + (crowd * (2 + lvl)) // 4)
    return {"id": f"x{i}", "name": name, "threat": threat, "hp": hp, "max_hp": hp, "ac": [11, 12, 14, 15][t] + lvl // 3, "hit": [1, 2, 3, 4][t] + p, "dmg": dmg, "xp": FOE_XP[threat] * lvl}
def shape(f):
    r = f["hp"] / f["max_hp"]; return "down" if r <= 0 else "nearly finished" if r <= .25 else "bloodied" if r <= .5 else "hurt" if r < 1 else "unhurt"



# ---------- companions ----------
def ally(i, name, role, lvl):
    hp0, per, armor, hit, die, plus = ROLES[role]; hp = hp0 + per * (lvl - 1)
    return {"id": i, "name": name, "role": role, "hp": hp, "max_hp": hp, "ac": armor + lvl // 4, "hit": hit + prof(lvl), "dmg": (1 + (lvl >= 5), die, plus + lvl // 3), "saves": 0, "fails": 0, "care": 2}
def grow(st):
    """Companions keep pace with the hero."""
    for a in st.get("party", []):
        b = ally(a["id"], a["name"], a["role"], st["hero"]["level"]); up = b["max_hp"] - a["max_hp"]; a.update({k: b[k] for k in ("max_hp", "ac", "hit", "dmg")}, hp=a["hp"] + up if a["hp"] > 0 else 0)
def present(st):
    """Companions who are where the hero is."""
    w = st.get("where", {}); f = {x["name"] for x in st.get("foes") or []}; return [a for a in st.get("party", []) if w.get(a["id"]) == w.get(st.get("main")) and a["name"] not in f]
def mate_line(a): return f"{a['name']} ({a['role']}): " + (f"HP {a['hp']}/{a['max_hp']}" if a["hp"] > 0 else "down, stable" if a["saves"] >= 3 else f"down, dying, {a['fails']} of 3 failures")
def fair_fight(st):
    n = 1 + sum(a["hp"] > 0 for a in present(st)); k = n - 1 if n > 2 and st["hero"]["level"] < 5 else n
    if n == 1: return "a fair fight for a hero alone is one normal foe or two weak ones; a tough one is dangerous and a deadly one will probably kill them, so give clear warning and a way out."
    return f"a fair fight for this party of {n} is {k} normal foes, or one tough one with {max(1, n - 2)} weak; two tough ones or a deadly one can kill the hero, so give clear warning and a way out."


# ---------- one turn ----------
NONE = {"check": "none", "dc": 0, "edge": 0, "power": "", "target": ""}
def _is(target, x): return bool(target) and (slug(target) == x["id"] or bool(slug(target)) and slug(target) in slug(x["name"]) or target in x["name"])
def spec(st, check="none", difficulty="medium", edge="none", pw="", target="", threat="normal"):
    """Clean up what the DM asked for. Striking at someone who is not a foe yet starts the fight with that blow."""
    if st.get("after"): return dict(NONE)
    if target and not st.get("foes") and (check == "attack" or check == "none" and pw and "x" in fx(st["hero"], power(st["hero"], pw))):
        new = "new~" + (threat if threat in THREATS else "normal") + "~" + base64.urlsafe_b64encode(target.strip()[:40].encode()).decode().rstrip("="); st = join(st, new)
        return {**spec(st, "attack", difficulty, edge, pw), "target": new}
    h = st["hero"]; foes = st.get("foes") or []; p = power(h, pw) if pw else None; check = str(check or "none").lower().replace("_", " ")
    if p and not p.get("item") and h["points"] < 1: p = None
    if check not in CHECKS: check = "none"
    if p and "x" in fx(h, p) and foes and check == "none": check = "attack"
    if check == "attack" and not foes: check = weapon(h)[2] if weapon(h)[2] in ("strength", "dexterity") else "arcana"
    if check == "attack" and p and not fx(h, p).keys() & {"x", "h", "w", "e"}: check = "none"
    t = next((x["id"] for x in [*foes, *(present(st) if check != "attack" else [])] if _is(target, x)), "")
    return {"check": check, "dc": DC.get(str(difficulty).lower().replace("_", " "), 15) if check not in ("none", "attack") else 0, "edge": {"advantage": 1, "disadvantage": -1}.get(edge, 0), "power": slug(p["name"]) if p else "", "target": t}
def join(st, target):
    """The story with a foe who is attacked out of the blue."""
    if not str(target).startswith("new~") or st.get("foes"): return st
    _, threat, name = target.split("~"); return {**st, "foes": [foe(base64.urlsafe_b64decode(name + "=" * (-len(name) % 4)).decode(errors="ignore"), threat, st["hero"]["level"], 9)]}
def odds(st, o):
    """What the player sees next to an option."""
    if not st.get("hero") or not isinstance(o, dict): return None
    h = st["hero"]; s = spec(st, o.get("check"), o.get("difficulty", "medium"), "none", o.get("power", "")); p = power(h, s["power"]) if s["power"] else None; f = fx(h, p); out = {"power": p["name"] if p else ""}
    if s["check"] == "none" or "t" in f: return {**out, "label": "no roll", "chance": None} if p else None
    if s["check"] == "attack": tg = min(st["foes"], key=lambda x: x["hp"]); dc = tg["ac"]; label = "attack"
    else: dc = s["dc"]; label = s["check"] + (" save" if s["check"] in ABILITIES else "")
    b = bonus(h, s["check"]); one = min(.95, max(.05, (21 + b - dc) / 20)); return {**out, "label": label, "bonus": b, "dc": dc, "chance": round(100 * (1 - (1 - one) ** 2 if "e" in f else one))}
def odds_text(o):
    if not o: return ""
    head = o["power"] + (", " if o["power"] and o["label"] != "no roll" else "")
    return f"[{o['power']}, no roll]" if o["label"] == "no roll" else f"[{head}{o['label'].capitalize() if not head else o['label']} {signed(o['bonus'])} vs {o['dc']}, {o['chance']}%]"

def _fight(h, foes, allies, D, s, f, log, first, mode):
    """Trade blows. attack: up to three rounds, until something changes. struck: the hero failed at something else and is open for a round.
    covered: it worked, so only companions trade blows. out: the hero is unconscious and the companions finish it, one way or the other."""
    m = mods(h); w = weapon(h); half = h["max_hp"] / 2; start = h["hp"]; edge = max(-1, min(1, s["edge"] + ("e" in f))); shown = None; hit = bonus(h, "attack"); extra = f.get("x"); say = log.append if mode != "out" else lambda _: None
    up = lambda xs: [x for x in xs if x["hp"] > 0]; ends = lambda x: ", and they go down." if x["hp"] <= 0 else "."
    def care(a):
        """A healer has two chances in a fight to put someone back on their feet."""
        if a["role"] != "healer" or a["care"] < 1: return False
        need = ([None] if mode != "out" and h["hp"] <= half else []) + sorted([x for x in allies if x["hp"] <= x["max_hp"] / 2], key=lambda x: x["hp"])
        if not need: return False
        x = need[0]; a["care"] -= 1; n = D.roll(1 + h["level"] // 3, 8) + 2 + h["level"] // 2
        if x is None: h["hp"] = min(h["max_hp"], h["hp"] + n); say(f"{a['name']} heals you for {n}.")
        else: x.update(hp=min(x["max_hp"], max(0, x["hp"]) + n), saves=0, fails=0); say(f"{a['name']} heals {'themselves' if x is a else x['name']} for {n}.")
        return True
    def strike():
        nonlocal shown, extra
        for k in range(attacks(h)):
            if not up(foes): return
            t = next((x for x in up(foes) if x["id"] == s["target"]), min(up(foes), key=lambda x: x["hp"])); die, dice = D.d20(edge); total = die + hit; ok = die == 20 or die != 1 and total >= t["ac"]
            if shown is None: shown = {"dice": dice, "keep": die, "bonus": hit, "total": total, "dc": t["ac"]}
            if ok:
                n = 2 if die == 20 else 1; dmg = max(1, D.roll(n, w[1]) + m[w[2]]) + (D.roll(n * sneak(h), 6) if k == 0 and sneak(h) else 0); plus = D.roll(extra[0] * n, extra[1]) if extra else 0; now, extra = extra, None
                others = [x for x in up(foes) if x is not t]; t["hp"] -= dmg + plus; say(f"You {'land a critical hit on' if die == 20 else 'hit'} {t['name']} for {dmg + plus}" + ends(t))
                if now and "a" in f:
                    for x in others: x["hp"] -= plus; say(f"{x['name']} takes {plus}" + ends(x))
            else:
                say(f"You miss {t['name']}.")
                if extra and "a" in f:
                    part = D.roll(*extra[:2]) // 2; extra = None
                    for x in up(foes): x["hp"] -= part
                    say(f"The edge of it still catches them for {part}.")
    def help_out():
        for a in up(allies):
            if care(a) or not up(foes): continue
            t = min(up(foes), key=lambda x: x["hp"]); die = D.d(20)
            if die == 20 or die != 1 and die + a["hit"] >= t["ac"]: n = D.roll((2 if die == 20 else 1) * a["dmg"][0], a["dmg"][1]) + a["dmg"][2]; t["hp"] -= n; say(f"{a['name']} hits {t['name']} for {n}" + ends(t))
            else: say(f"{a['name']} misses {t['name']}.")
    def struck(hero):
        for x in up(foes):
            aim = ([h] if hero and h["hp"] > 0 else []) + [a for a in up(allies) for _ in range(2 if a["role"] == "guardian" else 1)]
            if not aim: return
            t = aim[D.d(len(aim)) - 1]; me = t is h; die, _ = D.d20(-1 if me and "w" in f else 0); total = die + x["hit"]; who = "you" if me else t["name"]
            if die == 20 or die != 1 and total >= (ac(h) if me else t["ac"]):
                dmg = D.roll((2 if die == 20 else 1) * x["dmg"][0], x["dmg"][1]) + x["dmg"][2]; dmg = max(1, dmg // 2) if me and "w" in f else dmg
                t["hp"] = max(0, t["hp"] - dmg); say(f"{x['name']} hits {who} for {dmg}" + (", a critical hit" if die == 20 else "") + (". You go down." if me and t["hp"] <= 0 else ends(t)))
                if me and t["hp"] <= 0: next((a for a in up(allies) if care(a)), None)
            else: say(f"{x['name']} misses {who}.")
    if mode in ("struck", "covered"): help_out(); struck(mode == "struck"); return shown
    if mode == "out":
        for _ in range(12):
            if not up(foes) or not up(allies): break
            help_out(); struck(False)
        return shown
    n0, a0 = len(up(foes)), len(up(allies))
    for r in range(3):
        if first or r: strike(); help_out(); struck(True)
        else:
            struck(True)
            if h["hp"] > 0: strike(); help_out()
        if h["hp"] <= 0 or not up(foes) or n0 - len(up(foes)) >= (2 if a0 else 1) or len(up(allies)) < a0 or h["hp"] <= half < start: break
    return shown

def resolve(st, s, n):
    """Roll one turn. Pure: the same story, turn and request always give the same result."""
    fresh = s["target"].startswith("new~"); st = join(st, s["target"]); h = {**st["hero"]}; foes = [{**x} for x in st.get("foes") or []]; allies = [{**a} for a in present(st)]; was = h["hp"]; D = Dice(st["seed"], f"turn{n}"); p = power(h, s["power"]) if s["power"] else None; f = fx(h, p); log = []
    out = {"mode": mode(h), "check": s["check"], "target": s["target"], "power": p["name"] if p else "", "log": log, "outcome": "no roll", "xp": 0, "lost": []}; down = {a["id"] for a in allies if a["hp"] <= 0}; fighters = [] if fresh else allies; mate = next((a for a in allies if a["id"] == s["target"]), None)
    if st.get("after") == "dead": out["outcome"] = "the hero dies"
    elif st.get("after") == "stable":
        _fight(h, foes, allies, D, s, f, log, True, "out"); h["hp"] = 1; out["outcome"] = "the hero wakes"; out["won"] = bool(allies) and bool(foes) and all(x["hp"] <= 0 for x in foes); out["saved"] = out["won"] or any(a["hp"] > 0 for a in allies) and not foes
        if foes: log.append("Your companions finish the fight without you." if out["won"] else "Your companions are beaten too." if allies else "Nobody is left to stop them.")
    else:
        if "h" in f:
            a, b, c = f["h"]; t = mate or h; heal = min(t["max_hp"] - max(0, t["hp"]), D.roll(a, b) + c + (0 if p.get("item") else mods(h)[weapon(h)[2]])); t["hp"] = max(0, t["hp"]) + heal; log.append(f"{p['name']} restores {heal} HP" + (f" to {mate['name']}." if mate else "."))
            if mate: mate.update(saves=0, fails=0)
        if s["check"] == "attack":
            first = D.d(20) + mods(h)["dexterity"] >= D.d(20) + 1 or fresh; up0 = sum(x["hp"] > 0 for x in foes); roll = _fight(h, foes, fighters, D, s, f, log, first, "attack"); out.update(roll or {}); left = sum(x["hp"] > 0 for x in foes)
            out["outcome"] = "victory" if not left else "a foe falls" if left < up0 else "the fight goes on"
        elif s["check"] != "none" and "t" not in f:
            b = bonus(h, s["check"]); die, dice = D.d20(max(-1, min(1, s["edge"] + ("e" in f)))); total = die + b; gap = total - s["dc"]
            out.update(dice=dice, keep=die, bonus=b, total=total, dc=s["dc"], outcome="critical success" if die == 20 else "critical failure" if die == 1 else "success" if gap >= 0 else "near miss" if gap >= -2 else "failure")
            win = "success" in out["outcome"]; x = CHECK_XP[s["dc"]] * h["level"]; out["xp"] = x if win else x // 2
            if win and mate and mate["hp"] <= 0 and s["check"] == "medicine": mate.update(hp=1, saves=0, fails=0); log.append(f"{mate['name']} is back on their feet.")
            if foes: _fight(h, foes, fighters, D, s, f, log, True, "covered" if win else "struck")
        elif p and s["check"] == "none": out["outcome"] = "it works"
        if s["check"] == "none" and foes: _fight(h, foes, fighters, D, s, f, log, True, "struck")
        if h["hp"] <= 0: out["outcome"] = "the hero falls"
        elif foes and all(x["hp"] <= 0 for x in foes): out["outcome"] = "victory"
        if any(x["hp"] > 0 for x in foes):  # companions who were already down fight for their lives
            for a in allies:
                if a["id"] in down and a["hp"] <= 0 and a["saves"] < 3:
                    die = D.d(20)
                    if die == 20: a.update(hp=1, saves=0, fails=0); log.append(f"{a['name']} fights back to their feet.")
                    elif die >= 10 or mode(h) == "story": a["saves"] += 1; log.append(f"{a['name']} holds on" + (" and is stable." if a["saves"] >= 3 else "."))
                    else: a["fails"] += 1 + (die == 1); log.append(f"{a['name']} is slipping away." if a["fails"] < 3 else f"{a['name']} dies.")
                    if a["fails"] >= 3: out["lost"].append(a["id"])
    out["foes"] = {x["id"]: x["hp"] for x in foes}; out["allies"] = {a["id"]: {k: a[k] for k in ("hp", "saves", "fails", "care")} for a in allies}; out["hp"] = h["hp"]; out["hp_change"] = h["hp"] - was
    beaten = [x for x in foes if x["hp"] <= 0]; share = 1 + len(fighters) / 2  # experience is shared with those who fought beside you
    out["xp"] += round(sum(x["xp"] for x in beaten if x["name"] not in st.get("beaten", [])) / share)
    out["spoils"] = sum(D.roll(SPOILS[x["threat"]], 6) for x in beaten if x["name"] not in st.get("beaten", [])) * (1 + h["level"]) // 2 if not fresh else 0
    out["line"] = line(out); return out
def line(o):
    s = ""
    if "keep" in o:
        name = "Attack" if o["check"] == "attack" else o["check"].capitalize() + (" save" if o["check"] in ABILITIES else ""); two = f" (rolled {o['dice'][0]} and {o['dice'][1]})" if len(o["dice"]) > 1 else ""
        s = f"{name}: d20 {o['keep']}{two} {signed(o['bonus'])} = {o['total']} vs {o['dc']}, {o['outcome'] if o['check'] != 'attack' else 'hit' if o['keep'] == 20 or o['keep'] != 1 and o['total'] >= o['dc'] else 'miss'}."
    if o["power"]: s = f"{o['power']} used. " + s
    return (s + " " + " ".join(o["log"])).strip()
MEANS = {"critical success": "It works better than hoped: give them something extra.", "success": "They get what they tried for.", "near miss": "They get part of it, or all of it at a real cost.",
         "failure": "It does not work, and the situation changes for the worse. Never a dead end: failure opens a different road.", "critical failure": "It goes badly wrong, with a complication that lasts.",
         "it works": "The power does what it says. No doubt about it.", "no roll": "Nothing here is in doubt, or nothing is risked: let it happen.", "victory": "The last foe falls. Say how. They may be dead, broken, fled or captured: your call, true to who they are.",
         "a foe falls": "One foe is out of the fight. The rest are still up.", "the fight goes on": "Blows are traded and nobody has fallen. Change the ground: position, danger, what someone says.",
         "the hero falls": "The hero goes down and is dying. End the scene on that moment, with whatever companions and foes are doing around them. Do not say whether they live: the death saves decide that next. For next_*, write the choice they would face if they get back on their feet right now, with the danger still there.",
         "the hero dies": "The last scene. The hero dies, and it means something: what they leave behind, who is there, what it changes, what the others do next. No rescue and no trick. Leave no choice open; next_* can just say 'none'."}
def means(o):
    if o["outcome"] == "the hero falls" and o.get("mode") == "story": return "The hero goes down, unconscious but not dying. End the scene on that moment, with whatever companions and foes are doing around them. For next_*, write what they would do on waking."
    if o["outcome"] != "the hero wakes": return MEANS[o["outcome"]]
    return "The hero lives. They come round, badly hurt, some time later; the danger is over because the others dealt with it. Say who, and what it cost." if o["saved"] else "The hero lives, but the fight was lost. They come round some time later to a lasting price: captured, robbed, left for dead, someone else has paid, the enemy has what it came for."

def settle(st, o, x, n):
    """Write a rolled turn onto the hero and the party. Numbers come from here, never from a model."""
    h = st["hero"]; L = h["level"]; notes = []; was_hp = h["hp"]; end = o["outcome"]
    if o["power"] in POTIONS: h["items"].remove(o["power"])
    elif o["power"]: h["points"] = max(0, h["points"] - 1)
    h["hp"] = o["hp"]; fell = end == "the hero falls"
    foes = [{**f, "hp": o["foes"].get(f["id"], f["hp"])} for f in join(st, o["target"]).get("foes") or []]; downed = [f["name"] for f in foes if f["hp"] <= 0]; st["beaten"] = [*st.get("beaten", []), *downed][-40:]  # no experience for beating the same one twice
    st["foes"] = [f for f in foes if f["hp"] > 0]; st["party"] = [{**a, **o["allies"].get(a["id"], {})} for a in st.get("party", []) if a["name"] not in {f["name"] for f in foes}]; xp = o["xp"]; over = end in ("the hero dies", "the hero wakes"); st["after"] = ""
    if end == "the hero dies": st["over"] = "dead"
    if end == "the hero wakes": notes.append("You come round with 1 HP.")
    if x["fight_ends"] or over: st["foes"] = []
    if x["hurt"] != "none" and end in ("near miss", "failure", "critical failure"):
        D = Dice(st["seed"], f"hurt{n}"); dmg = D.d(4) + L - 1 if x["hurt"] == "light" else D.d(8) + 2 * L; h["hp"] = max(1 if x["hurt"] == "light" else 0, h["hp"] - dmg); notes.append(f"You are hurt for {dmg}."); fell = h["hp"] <= 0
    if fell and mode(h) == "story": st["after"] = "stable"; notes.append("You are down.")
    elif fell: st["dying"] = {"saves": 0, "fails": 0, "rolls": [], "turn": n}; notes.append("You are down, and dying.")
    if not st["foes"] and not fell and not over or o.get("won"):
        for a in st["party"]:  # when it is over, the fallen are helped up
            if a["id"] in o["lost"]: continue
            if a["hp"] <= 0: notes.append(f"{a['name']} is back up, barely.")
            a.update(hp=max(1, a["hp"]), saves=0, fails=0, care=2)
            if downed and a["hp"] > 1: a["hp"] = max(a["hp"], a["max_hp"] // 2)
    elif over: [a.update(hp=max(1, a["hp"]), saves=0, fails=0, care=2) for a in st["party"]]
    if o["spoils"] and not fell and not (over and not o.get("won")): h["gold"] += o["spoils"]; notes.append(f"Spoils: {o['spoils']} gold.")
    for i in x["items_lost"]:
        k = next((y for y in h["items"] if slug(y) == slug(i) or y == i), None)
        if k: h["items"].remove(k); notes.append(f"Lost: {k}.")
    for i in x["items_gained"][:3]:
        i = POTION if slug(i) in ("potion-of-healing", "healing-potion") else i[:60]
        if i and slug(i) != slug(FATE) and len(h["items"]) < 24 and (i in POTIONS or i not in h["items"]): h["items"].append(i); notes.append(f"Gained: {i}.")
    g = max(-h["gold"], min(100 * L, int(x["gold_change"])))
    if g: h["gold"] += g; notes.append(f"{'Gained' if g > 0 else 'Paid'} {abs(g)} gold.")
    if x["milestone"] and n - h["milestone"] >= 4 and end != "the hero dies":
        h["milestone"] = n; h["deeds"] += 1; xp += MILESTONE_XP * L; notes.append("Milestone: " + x["milestone"])
        if mode(h) == "fate" and h["deeds"] % 2 == 0 and h["fate"] < MAX_FATE: h["fate"] += 1; notes.append(f"You earn a {FATE}.")
    if x["rest"] != "none" and rest_allowed(st, n, x["rest"]) and not fell and not over:
        full = x["rest"] == "long"; h["rested"] = n; h["hp"] = h["max_hp"] if full else min(h["max_hp"], h["hp"] + h["max_hp"] // 2); h["points"] = max_points(h) if full else min(max_points(h), h["points"] + (max_points(h) + 1) // 2); notes.append("Rested through the night." if full else "Caught your breath.")
        for a in st["party"]: a["hp"] = a["max_hp"] if full else min(a["max_hp"], a["hp"] + a["max_hp"] // 2)
    if end != "the hero dies": h["xp"] += xp
    if xp and end != "the hero dies": notes.append(f"+{xp} XP.")
    if not fell and not x["fight_ends"] and not over:
        for i, a in enumerate(x["foes_appear"][:MAX_FOES]):
            name = a["name"].strip()[:60]
            if len(st["foes"]) < min(MAX_FOES, 3 + len(present(st))) and name and name not in [f["name"] for f in st["foes"]] and name not in downed: st["foes"].append(foe(name, a["threat"] if a["threat"] in THREATS else "normal", h["level"], n * 10 + i, sum(q["hp"] > 0 for q in present(st))))
        st["party"] = [a for a in st["party"] if a["name"] not in {f["name"] for f in st["foes"]}]
    return {"roll": {k: v for k, v in o.items() if k not in ("foes", "hp", "target", "allies", "lost", "spoils")}, "notes": notes, "hp_change": h["hp"] - was_hp, "xp": xp}
def rest_allowed(st, n, kind): return not st.get("foes") and not st.get("dying") and not st.get("after") and n - st["hero"]["rested"] >= (4 if kind == "long" else 2)


# ---------- death's door ----------
def death(st, use):
    """One death save, or a Token of Fate, or letting go. Three successes live, three failures die."""
    d, h = st["dying"], st["hero"]; last = d["fails"] >= 3
    if use == "spend_fate":
        if h["fate"] < 1: return None
        h["fate"] -= 1; h["hp"] = max(1, h["max_hp"] // 2); st["dying"] = None; return {"result": "refused death", "text": f"You spend a {FATE} and get back up with {h['hp']} HP."}
    if use == "let_go" or last: st["dying"] = None; st["after"] = "dead"; return {"result": "dead", "text": "You let go."}
    near = any(a["hp"] > 0 for a in present(st)); die, dice = Dice(st["seed"], f"death{d['turn']}.{len(d['rolls'])}").d20(1 if near else 0); d["rolls"].append(die); r = {"die": die, "dice": dice}
    if die == 20: h["hp"] = 1; st["dying"] = None; return {**r, "result": "back up", "text": "A 20. Your eyes open and you are on your feet with 1 HP."}
    if die >= 10: d["saves"] += 1
    else: d["fails"] += 2 if die == 1 else 1
    if d["saves"] >= 3: st["dying"] = None; st["after"] = "stable"; return {**r, "result": "stable", "text": "Third success. You will live."}
    if d["fails"] >= 3:
        if h["fate"]: return {**r, "result": "last chance", "text": f"Third failure. Only a {FATE} can stop this now."}
        st["dying"] = None; st["after"] = "dead"; return {**r, "result": "dead", "text": "Third failure. You die."}
    return {**r, "result": "success" if die >= 10 else "failure", "text": f"{'Success' if die >= 10 else 'Two failures' if die == 1 else 'Failure'}."}
def dying(st):
    d, h = st["dying"], st["hero"]; near = any(a["hp"] > 0 for a in present(st)); last = d["fails"] >= 3
    return {"successes": d["saves"], "failures": min(3, d["fails"]), "rolls": d["rolls"], "fate_tokens": h["fate"], "companion_beside_you": near, "last_chance": last, "choices": (["spend_fate", "let_go"] if last else ["roll", *(["spend_fate"] if h["fate"] else [])])}


# ---------- markets ----------
def open_market(st, name, special, n):
    """Special markets are rare, and the only place that sells fate."""
    m = st.get("market")
    if m and (m["special"] or not special): m.update(place=st["where"].get(st["main"]), turn=n); return  # the same market, mentioned again
    h = st["hero"]; special = special and n - h["market"] >= 6; stock = [{"name": POTION, "price": 20 + 10 * h["level"], "left": 3}]
    if special:
        h["market"] = n; stock += [{"name": GREATER, "price": 60 + 20 * h["level"], "left": 1 if mode(h) == "fate" else 2}]
        if mode(h) == "fate": stock += [{"name": FATE, "price": (100 + 50 * h["level"]) * (1 + h["fate_bought"]), "left": 1}]
    st["market"] = {"name": name[:80] or "Market", "special": special, "place": st["where"].get(st["main"]), "turn": n, "stock": stock}
def close_market(st, n):
    m = st.get("market")
    if m and (st.get("foes") or st.get("dying") or st.get("after") or st.get("over") or m["place"] != st["where"].get(st["main"]) or n - m["turn"] > 3): st["market"] = None
def buy(st, item):
    m, h = st.get("market"), st["hero"]; x = next((q for q in (m or {}).get("stock", []) if slug(q["name"]) == slug(item) and q["left"]), None)
    if not m: return "There is no market here."
    if not x: return "They do not sell that here. On offer: " + ", ".join(q["name"] for q in m["stock"] if q["left"]) + "."
    if h["gold"] < x["price"]: return f"{x['name']} costs {x['price']} gold and you have {h['gold']}."
    if x["name"] == FATE and h["fate"] >= MAX_FATE: return f"You cannot carry more than {MAX_FATE}."
    h["gold"] -= x["price"]; x["left"] -= 1
    if x["name"] == FATE: h["fate"] += 1; h["fate_bought"] += 1
    else: h["items"].append(x["name"])
    return {"bought": x["name"], "paid": x["price"], "gold": h["gold"], "fate": h["fate"]}
