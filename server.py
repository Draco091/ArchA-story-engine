"""MCP server for ChatGPT, Gemini and any other MCP client. One endpoint: POST /mcp (Streamable HTTP).
It calls no AI model: the chat that connects to it is the engine, on the player's own account."""
import json, os
from typing import Annotated, Literal
from pydantic import BaseModel, BeforeValidator, Field
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.responses import JSONResponse, PlainTextResponse
import core as C
import rules as R
import table as T

NAME = os.environ.get("APP_NAME", "Story Engine")
INSTRUCTIONS = ("Fantasy adventure with real dice. You are the dungeon master: you play the world and everyone in it. The user plays the hero and makes the decisions that matter. This server rolls every die, keeps the hero's sheet and who knows what. Never roll, invent or change a number yourself.\n"
  "New adventure: call session_zero and run it as a conversation, one question per message, until the hero is at the table. Then plan_story, create_story.\n"
  "Every later scene: prepare_turn with the roll the action takes, then play_turn, then tell it.\n"
  "The user sees only what create_story and play_turn return. Briefs and what you send are full of secrets: never show, summarise or hint at them, or at tools and ids.\n"
  "Telling a scene: one short line with the dice, if any. Then 150 to 350 words of vivid prose in the story language, close on the hero, addressed as 'you'. Carry on from the last lines, use only the scene that was returned, no recap. Then one short line with status and changes.\n"
  "Then, if waiting_for_player is true, give the question and the options with their odds, say they can try anything else, and STOP. Never choose for them. If it is false, say what the hero is about to do (about_to) and that they can continue or step in. "
  "If dying is there, the hero is at 0 HP: ask whether they roll a death save or, if they have one, spend a Token of Fate, then call death_save, one roll per message. Never soften it: the hero can die, and then the adventure ends. "
  "If market is there, mention what is for sale and use buy when they ask. If level_up is there, offer its choices and call level_up with their pick. One scene per user message. In a long chat, give them the story_id: get_story picks it up in a new one. People stay who they are: what the record says about someone is true for good, and any lasting detail you add about a person while telling goes into the next play_turn as a fact with an aspect. Be a fair DM: neither cruel nor kind to the dice.")

mcp = FastMCP(NAME, instructions=INSTRUCTIONS, stateless_http=True, json_response=True, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")),
              transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
def hints(read=False, destroy=False): return ToolAnnotations(readOnlyHint=read, destructiveHint=destroy, openWorldHint=False, idempotentHint=read)
def tool(title, **h): return mcp.tool(title=title, annotations=hints(**h), structured_output=False)  # plain JSON text: Gemini does not read structuredContent
def out(fn, *a):
    try: return json.dumps(fn(*a), ensure_ascii=False, separators=(",", ":"))
    except C.StoryError as e: raise ToolError(str(e))

Stakes = Annotated[Literal[tuple(R.STAKES)], Field(description="How death works, as the user chose. " + " ".join(f"{k}: {v}" for k, v in R.STAKES.items()))]
Id = Annotated[str, Field(description="The story_id returned by create_story.")]
Kind = Literal["place", "object", "group", "event", "person"]
Weight = Annotated[Literal["routine", "notable", "major", "defining"], Field(description="Judge honestly. routine: could be taken back. notable: costs time or shades a relationship. major: hard to undo; trusting or betraying, revealing or hiding something that matters, real risk, choosing a side. defining: changes who they are for good. Right after a player decision, only what cannot wait is major.")]
Question = Annotated[str, Field(description="The choice now in front of the main character, to the player as 'you', one sentence. About people, loyalty, truth or risk, not the next practical step. Only from what they know.")]
Stakes = Annotated[str, Field(description="What could be gained or lost, as the main character sees it.")]
Check = Literal[R.CHECKS]
Difficulty = Annotated[Literal["easy", "medium", "hard", "very hard"], Field(description=C.DIFFICULTY_RULE)]
class Option(BaseModel):
    text: str
    check: Check = "none"
    difficulty: Difficulty = "medium"
    power: str = Field("", description="Exact name of the hero's power it uses, or empty.")
def _option(x):  # some models send plain text, or call the text something else
    if isinstance(x, str): return {"text": x}
    return {**x, "text": next((v for k, v in x.items() if isinstance(v, str) and k not in ("check", "difficulty", "power")), "")} if isinstance(x, dict) and "text" not in x else x
Options = Annotated[list[Annotated[Option, BeforeValidator(_option)]], Field(description=C.OPTION_RULE)]
class Scores(BaseModel):
    strength: int
    dexterity: int
    constitution: int
    intelligence: int
    wisdom: int
    charisma: int
class Hero(BaseModel):
    class_name: Literal[tuple(R.CLASSES)]
    species: Literal[tuple(R.SPECIES)]
    scores: Scores = Field(description="The six rolled scores as the player placed them.")
    hero_code: str = Field(description="From roll_hero, unchanged.")
class Companion(BaseModel):
    name: str
    role: Literal[tuple(R.ROLES)]
class Foe(BaseModel):
    name: str
    threat: Literal[R.THREATS] = "normal"
WouldDo = Annotated[str, Field(description="What the main character would do if left alone, third person: big enough to carry the story to its next moment, never a repeat.")]

class Main(BaseModel):
    name: str
    note: str = Field(description="One line anyone could see.")
    starts_at: str = Field(description="Name of a place in world.")
    temperament: str
    values: str
    wants: str
    fears: str
    never: str
    voice: str
class Person(Main):
    toward_main: str
    plan: str
class Thing(BaseModel):
    name: str
    kind: Kind
    note: str = ""
class Fact(BaseModel):
    text: str
    about: str = Field(description="Exact name of the person, place or thing it is about.")
    linked_to: str = Field("", description="Exact name of the other one it involves, or empty.")
    is_true: bool = True
    known_by: list[str] = Field(default_factory=list, description="Names of the people who know or believe it.")
    aspect: Annotated[Literal[("none", *C.ASPECTS)], BeforeValidator(lambda x: x if x in C.ASPECTS else "none")] = Field("none", description="For a lasting trait of a person. One age, origin, home and work each.")
    replaces: str = Field("", description="Id of the fact this one ends, only if something truly changed in this scene.")
class Thread(BaseModel):
    truth: str
    steps: list[str]
class Event(BaseModel):
    text: str = Field(description="Something observable: done, said aloud in quotes, seen or heard. Never a hidden motive or a secret.")
    seen_by: list[str] = Field(description="Names of everyone there to perceive it, new people included. Never someone who is only talked about.")
class Mind(BaseModel):
    who: str
    noticed: str = Field("", description="What this person could see or hear of the main character's action. Empty if absent or if it was done in secret.")
    uses: list[str] = Field(default_factory=list, description="Ids of the facts behind the decision, only from this person's own knows list.")
    because: str = Field(description="Their private reason.")
    does: str = Field(description="One concrete step that moves their own plan forward. Not waiting, watching, agreeing or repeating.")
    says: str = Field("", description="At most two short sentences to someone there, or empty.")
    now_at: str = Field("", description="Name of the place, only if they moved.")
    plan: str = Field(description="Their next move after this.")
    toward_main: str = Field(description="How they now feel about the main character.")
class Bond(BaseModel):
    who: str
    moment: str = Field(description="What passed between them and the hero, one plain sentence both would agree on.")
    feels: str = Field(description="What it privately does to this person.")
    shift: int = Field(0, description="-2 to 2, how far it moves their trust. Mostly 0 or 1.")
class Moved(BaseModel):
    number: int
    now: str = Field(description="Where the thread stands now.")
class Learned(BaseModel):
    who: str
    fact: str = Field(description="Id of an existing fact, such as f7.")
    how: str = ""
class Disproved(BaseModel):
    who: str
    fact: str

@tool("Open the session", read=True)
def session_zero() -> str:
    """Start here when the user wants a new adventure. Returns hooks to pitch, classes, species, the three ways death can work, and how to run the opening conversation. Saves nothing."""
    return out(T.zero)

@tool("Roll a hero", read=True)
def roll_hero(class_name: Literal[tuple(R.CLASSES)], species: Literal[tuple(R.SPECIES)]) -> str:
    """Roll six ability scores (4d6, drop the lowest) and a trinket for a new hero, and suggest where the scores go. Use once the user has a class and species. Also use when they ask to roll again."""
    return out(C.roll_hero, class_name, species)

@tool("Plan a new story", read=True)
def plan_story(premise: Annotated[str, Field(description="What the story is about, in the user's words and language.")],
               main_character: Annotated[str, Field(description="Who the user wants to play. Empty to let the world decide.")] = "",
               ask_me: Annotated[Literal["rarely", "important", "often"], Field(description="How often the user is asked to decide: only life-changing choices, important ones (default), or most choices.")] = "important",
               language: Annotated[str, Field(description="Story language. Empty to use the language of the premise.")] = "",
               stakes: Stakes = "fate", table_answers: Annotated[str, Field(description="What the user said about their hero before the game, in their words.")] = "") -> str:
    """Get the rules and fresh names for building a new adventure. Use after the user accepted the hero from roll_hero. Saves nothing. Then build the world and call create_story."""
    return out(C.plan, premise, main_character, ask_me, language, stakes, table_answers)

@tool("Create the story")
def create_story(title: str, language: str, premise: str, time: Annotated[str, Field(description="When the story opens.")], hero: Hero, main: Main, characters: list[Person], world: list[Thing], facts: list[Fact], threads: list[Thread],
                 opening_title: str, opening_events: list[Event], next_question: Question, next_stakes: Stakes, next_options: Options, next_would_do: WouldDo, next_weight: Weight,
                 ask_me: Literal["rarely", "important", "often"] = "important", stakes: Stakes = "fate", trinket: Annotated[str, Field(description="trinket.text from roll_hero.")] = "") -> str:
    """Save the world you built with the rules from plan_story. Returns the opening scene as the main character perceives it. Tell that scene, then ask the first question."""
    a = dict(locals()); nxt = {k: a.pop("next_" + k) for k in ("question", "stakes", "options", "would_do", "weight")}
    return out(C.create, {**dump(a), "next": dump(nxt)})

@tool("Prepare the next scene", read=True)
def prepare_turn(story_id: Id, check: Annotated[Check, Field(description=C.CHECK_RULE + " Ignored when the user picks an offered option, which has its own.")],
                 action: Annotated[str, Field(description="What the user decided or typed for the hero, faithful to their words; for a chosen option, its full text or number. Empty when they only said to continue.")] = "",
                 difficulty: Difficulty = "medium",
                 edge: Annotated[Literal["none", "advantage", "disadvantage"], Field(description="Only for a real help or handicap already established in the story.")] = "none",
                 power: Annotated[str, Field(description="Exact name of a power or potion, only if the user says the hero uses it.")] = "",
                 target: Annotated[str, Field(description="Who the hero strikes at. Required to start a fight.")] = "",
                 target_threat: Annotated[Literal[R.THREATS], Field(description="Only when this blow starts a fight: how dangerous the target is.")] = "normal",
                 let_character_decide: Annotated[bool, Field(description="True only if the user explicitly handed the waiting decision to the hero, for example 'you choose'.")] = False) -> str:
    """Roll the dice for the next scene and get the brief: the result, what every character wants and knows, and what is in motion. Moves nothing, and asking again gives the same dice. If a decision is waiting for the user and they have not made it, it says so: ask them and stop. Otherwise call play_turn next."""
    return out(C.prepare, story_id, action, let_character_decide, check, difficulty, edge, power, target, target_threat)

def described(fn):
    fn.__doc__ = fn.__doc__.replace("DICE_RULES", C.GAME_RULE.replace("\n", "\n    ")); return tool("Play the scene")(fn)
@described
def play_turn(story_id: Id, turn_code: Annotated[str, Field(description="From prepare_turn.")], action: Annotated[str, Field(description="The action from prepare_turn, unchanged.")],
              outcome: Annotated[str, Field(description="dice.result from the brief, unchanged. The events must show it.")],
              minds: Annotated[list[Mind], Field(description="First: one entry for every character in the brief's characters list, present or not.")],
              events: Annotated[list[Event], Field(description="Then: 3 to 6 events, in order, that follow from the action and those decisions.")],
              title: Annotated[str, Field(description="Scene title that gives nothing away.")], time: Annotated[str, Field(description="The time now.")],
              next_question: Question, next_stakes: Stakes, next_options: Options, next_would_do: WouldDo, next_weight: Weight,
              threads: Annotated[list[Moved], Field(description="Threads that moved, were stopped or were turned. At least one moves each scene.")],
              new_facts: Annotated[list[Fact], Field(description="1 to 5 facts this scene established. known_by: only who perceived it or was told.")],
              learned: Annotated[list[Learned], Field(description="Existing facts someone found out through an event they perceived.")] = [],
              disproved: Annotated[list[Disproved], Field(description="False beliefs this scene disproved to someone.")] = [],
              bonds: Annotated[list[Bond], Field(description="People who shared something with the hero in this scene that they will remember.")] = [],
              new_people: Annotated[list[Person], Field(description="Anyone new who speaks with the hero or will matter, and everyone in needs_a_mind. Give each two or three new_facts with an aspect.")] = [],
              compared: Annotated[bool, Field(description="True only after the server asked you to compare a fact with the record, and you did.")] = False,
              new_entities: Annotated[list[Thing], Field(description="Only new places or things likely to matter again, and passers-by who will not.")] = [],
              main_now_at: Annotated[str, Field(description="Name of the place, only if the main character moved.")] = "",
              foes_appear: Annotated[list[Foe], Field(description="Only when a fight breaks out at the end of this scene.")] = [], fight_ends: Annotated[str, Field(description="fled, surrendered or truce, if the fight stops that way. Else empty.")] = "",
              deaths: Annotated[list[str], Field(description="Names of characters who die in this scene. Usually none.")] = [], companions_join: Annotated[list[Companion], Field(description="Characters who choose to travel and fight beside the hero from now on.")] = [], companions_leave: Annotated[list[str], Field(description="Names of companions who leave.")] = [],
              market: Literal["none", "common", "special"] = "none", market_name: str = "", hurt: Literal["none", "light", "serious"] = "none", rest: Literal["none", "short", "long"] = "none", milestone: Annotated[str, Field(description="A few words, only for a real achievement.")] = "",
              items_gained: list[str] = [], items_lost: list[str] = [], gold_change: int = 0) -> str:
    """Play one scene from the prepare_turn brief and save it.
    DICE_RULES
    Decide for each character separately, from their own profile, about_themselves, what they remember of the hero and knows list only: what is not listed there they do not know, and may guess wrong. They are the same person as before and never contradict their record. The longer they know the hero, the more they show: they bring up earlier moments, tease, ask, confide, hold a grudge, want something back. If deepen is in the brief, do it. Be petty, slow, kind, frightened or wrong if they are. Never cross their 'never'. Some of what they know may be false; they do not know that.
    Then work out what happens. A thread moves at most one step a scene. Let secrets out slowly, a clue before the truth, and leave the main trouble open: stories run for dozens of scenes. Honour every decision and let them collide; attempts can fail or cost something. Play on until something has really changed for the main character: a discovery, a loss, an arrival, a break or a bond. Skip dull parts. Invent no further decision, line or feeling for the main character beyond the action. Do not solve things for them. What was done in secret stays secret unless someone could really notice.
    Returns the scene as the main character perceives it. If it refuses, fix what it lists and send the whole call again without telling the user."""
    a = dict(locals()); nxt = {k: a.pop("next_" + k) for k in ("question", "stakes", "options", "would_do", "weight")}
    return out(C.record, a.pop("story_id"), a.pop("turn_code"), a.pop("action"), {**dump(a), "next": dump(nxt)})

def dump(x):
    if isinstance(x, BaseModel): return x.model_dump()
    if isinstance(x, list): return [dump(v) for v in x]
    return {k: dump(v) for k, v in x.items()} if isinstance(x, dict) else x

@tool("Read where the story stands", read=True)
def get_story(story_id: Id) -> str:
    """Return the last scenes, the current situation and any waiting decision, without moving the story. Use to resume a story or recap it."""
    def go(sid): st = C.load(sid); return C.view(st, st["turns"][-6:])
    return out(go, story_id)

@tool("Show the character sheet", read=True)
def character_sheet(story_id: Id) -> str:
    """The hero's level, abilities, skills, attack, powers, items and gold. Use when the user asks about their hero or what they can do."""
    return out(C.hero_sheet, story_id)

@tool("Roll a death save")
def death_save(story_id: Id, choice: Annotated[Literal["roll", "spend_fate", "let_go"], Field(description="roll: one death save. spend_fate: a Token of Fate, and the hero gets back up. let_go: only if the user says so, the hero dies.")]) -> str:
    """The hero is at 0 HP. Roll one death save (10 or more succeeds; three successes live, three failures die), or spend a Token of Fate. Call once per user message, only after the user chose. The server rolls."""
    return out(C.death_save, story_id, choice)

@tool("Buy at the market")
def buy(story_id: Id, item: Annotated[str, Field(description="Exact name of something for sale in market.")]) -> str:
    """Buy one thing at the open market with the hero's gold. Use only when the user asks to buy it. Takes no scene. Prices are fixed; a bargain or theft is a scene of its own and does not change the stock."""
    return out(C.buy, story_id, item)

@tool("Level up")
def level_up(story_id: Id, choice: Annotated[str, Field(description="Exact name of the option the user picked from level_up.")]) -> str:
    """Raise the hero one level with the user's choice and roll the new hit points. Use only when level_up is offered and the user has chosen."""
    return out(C.level_up, story_id, choice)

@tool("Recall what the character knows", read=True)
def recall(story_id: Id, about: Annotated[str, Field(description="Names and key words, in the story language.")]) -> str:
    """Look up what the main character knows or believes about something. It may be incomplete or mistaken, exactly like the character. Answer the user only from this. Does not move the story."""
    return out(C.recall, story_id, about)

@tool("Change how often the user decides")
def set_ask_me(story_id: Id, ask_me: Annotated[Literal["rarely", "important", "often"], Field(description="rarely: only life-changing choices. important: choices that are hard to undo. often: most choices.")]) -> str:
    """Change how often the story stops to ask the user. Use when they say they are asked too often or too rarely."""
    return out(C.set_ask, story_id, ask_me)

@tool("Take back the last move", destroy=True)
def undo_last_move(story_id: Id) -> str:
    """Take the story back to just before the last scene. What happened in it is erased, including what everyone learned."""
    return out(C.undo, story_id)

@tool("Delete a story", destroy=True)
def delete_story(story_id: Id) -> str:
    """Permanently delete a story and everything stored about it. Use only when the user asks to delete it."""
    def go(sid): C.delete(sid); return {"deleted": sid}
    return out(go, story_id)

def _flat(x, defs):
    """Inline $refs and drop generated titles: some hosts do not resolve them, and it saves tokens."""
    if isinstance(x, list): return [_flat(v, defs) for v in x]
    if not isinstance(x, dict): return x
    if "$ref" in x: x = {**defs[x["$ref"].split("/")[-1]], **{k: v for k, v in x.items() if k != "$ref"}}
    return {k: ({n: _flat(p, defs) for n, p in v.items()} if k == "properties" else _flat(v, defs)) for k, v in x.items() if k != "$defs" and not (k == "title" and isinstance(v, str))}
for t in mcp._tool_manager.list_tools(): t.parameters = _flat(t.parameters, t.parameters.get("$defs", {}))

# ---------- pages the stores require ----------
@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(_): return JSONResponse({"ok": True})

@mcp.custom_route("/.well-known/openai-apps-challenge", methods=["GET"])
async def challenge(_):
    t = os.environ.get("OPENAI_CHALLENGE", ""); return PlainTextResponse(t, status_code=200 if t else 404)

# ---------- the owner's Mana app ----------
OWNER = os.environ.get("OWNER_UID")
def owner(fn):
    async def go(req):
        # The public test URL arrives through a webhook; the app never does.
        if not OWNER or req.headers.get("x-mana-webhook-id") or req.headers.get("x-sender-uid") != OWNER: return JSONResponse({"error": "Not found"}, status_code=404)
        try: return JSONResponse(await fn(req, await req.json() if req.method == "POST" else {}))
        except C.StoryError as e: return JSONResponse({"error": str(e)}, status_code=422)
    return go
def full(st):
    d = st["pending"]; more = {"sheet": {**R.sheet(st["hero"]), **({"level_up": None} if st.get("dying") or st.get("after") or st.get("over") else {})}, "party": [{**a, "here": a in R.present(st)} for a in st["party"]], "dying": R.dying(st) if st.get("dying") else None, "foes": [{"name": f["name"], "threat": f["threat"], "shape": R.shape(f), "left": round(f["hp"] / f["max_hp"], 2)} for f in st["foes"]], "pending": {**d, "options": [{**o, "odds": R.odds(st, o)} for o in d["options"]]}} if st.get("hero") else {}
    return {**{k: v for k, v in st.items() if k != "seed"}, **more, "folk": C.folk(st), "facts": {i: {k: v for k, v in f.items() if k != "vec"} for i, f in st["facts"].items()}}

if OWNER:
    import brain as B  # the Mana app has no chat model of its own, so it plays on the owner's Mana credits
    @mcp.custom_route("/app/connect", methods=["GET"])
    @owner
    async def a_connect(req, b): return {"url": os.environ.get("PUBLIC_URL", "")}
    @mcp.custom_route("/app/stories", methods=["GET"])
    @owner
    async def a_list(req, b): return {"stories": C.listing()}
    @mcp.custom_route("/app/progress", methods=["GET"])
    @owner
    async def a_progress(req, b): i = req.query_params.get("id"); return {"text": B.progress.get(i, ""), "roll": B.dice.get(i)}
    @mcp.custom_route("/app/story", methods=["GET"])
    @owner
    async def a_story(req, b): return full(C.load(req.query_params.get("id", "")))
    @mcp.custom_route("/app/start", methods=["POST"])
    @owner
    async def a_start(req, b): return {"view": await B.start(b.get("premise", ""), b.get("main_character", ""), b.get("ask_me", "important"), key=b.get("key"), hero=b.get("hero"), table=b.get("table") or {})}
    @mcp.custom_route("/app/play", methods=["POST"])
    @owner
    async def a_play(req, b): return {"view": await B.play(b["id"], b.get("action", ""), bool(b.get("let")))}
    @mcp.custom_route("/app/classes", methods=["GET"])
    @owner
    async def a_classes(req, b):
        return {"classes": {k: {"hit_die": v["hd"], "order": v["order"], "skills": v["skills"], "attack": v.get("spell", v["weapon"])[0], "powers": [{"name": p["name"], "level": p["level"], "text": p["text"]} for p in v["powers"]]} for k, v in R.CLASSES.items()}, "species": R.SPECIES}
    @mcp.custom_route("/app/table", methods=["GET"])
    @owner
    async def a_table(req, b): return {"hooks": T.hooks(len(T.HOOKS)), "classes": T.CLASSES, "species": T.SPECIES, "stakes": T.STAKES, "questions": T.QUESTIONS, "strong": T.STRONG, "weak": T.WEAK}
    @mcp.custom_route("/app/interview", methods=["POST"])
    @owner
    async def a_interview(req, b): return await B.interview(b)
    @mcp.custom_route("/app/view", methods=["GET"])
    @owner
    async def a_view(req, b): st = C.load(req.query_params.get("id", "")); return C.view(st, st["turns"][-1:])
    @mcp.custom_route("/app/roll", methods=["POST"])
    @owner
    async def a_roll(req, b): return C.roll_hero(b.get("class") if b.get("class") in R.CLASSES else "fighter", b.get("species") if b.get("species") in R.SPECIES else "human")
    @mcp.custom_route("/app/death", methods=["POST"])
    @owner
    async def a_death(req, b):
        async with B._lock(b["id"]): return C.death_save(b["id"], b.get("choice") if b.get("choice") in ("roll", "spend_fate", "let_go") else "roll")
    @mcp.custom_route("/app/buy", methods=["POST"])
    @owner
    async def a_buy(req, b):
        async with B._lock(b["id"]): return C.buy(b["id"], b.get("item", ""))
    @mcp.custom_route("/app/level", methods=["POST"])
    @owner
    async def a_level(req, b):
        async with B._lock(b["id"]): return C.level_up(b["id"], b.get("choice", ""))
    @mcp.custom_route("/app/undo", methods=["POST"])
    @owner
    async def a_undo(req, b): return {"view": C.undo(b["id"])}
    @mcp.custom_route("/app/delete", methods=["POST"])
    @owner
    async def a_delete(req, b): C.delete(b["id"]); return {"ok": True}
    @mcp.custom_route("/app/ask", methods=["POST"])
    @owner
    async def a_ask(req, b):
        async with B._lock(b["id"]): st = C.load(b["id"]); st["ask_me"] = b["ask_me"] if b["ask_me"] in C.ASK else st["ask_me"]; C.save(st)
        return {"ok": True}
    @mcp.custom_route("/app/prose", methods=["POST"])
    @owner
    async def a_prose(req, b):
        async with B._lock(b["id"]):
            st = C.load(b["id"])
            for t in st["turns"]:
                if t["n"] == b["turn"]: t["prose"] = str(b["text"])[:20000]
            C.save(st)
        B.later(B.keep(b["id"], b["turn"], str(b["text"])[:20000]))  # details the narrator gave someone become part of them
        return {"ok": True}

if __name__ == "__main__": mcp.run(transport="streamable-http")
