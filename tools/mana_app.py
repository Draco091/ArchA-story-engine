"""Copy the Mana app between Mana and this repo. Runs only inside the owner's Mana sandbox.

python tools/mana_app.py pull   Mana -> repo: app/app.jsx, app/art, docs/design.md
python tools/mana_app.py push   repo -> Mana: app/app.jsx only
"""
import pathlib, shutil, sys, time
from env import get_user_id
from firebase_helper import firebase

HERE = pathlib.Path(__file__).resolve().parent.parent
NODE = get_user_id() + "/file-system/apps/story-engine/engine"
ART = pathlib.Path("/cloudspace/app-storage/apps/story-engine/engine/art")
DOCS = ("Dice nobody can fudge", "A scene in a chat", "People", "Death modes", "Multiplayer", "House rules", "Known limits")

def pull():
    (HERE / "app/app.jsx").write_text(firebase.read(NODE + "/code"))
    for p in ART.glob("*.webp"): shutil.copyfile(p, HERE / "app/art" / p.name)
    parts = firebase.read(NODE + "/skill/body").split("\n## ")[1:]
    keep = ["## " + p.strip() for p in parts if p.startswith(DOCS)]
    (HERE / "docs/design.md").write_text("# How Story Engine works\n\nCopied from the design notes in Mana by `tools/mana_app.py pull`. Edit them there.\n\n" + "\n\n".join(keep) + "\n")

def push():
    firebase.update(NODE, {"code": (HERE / "app/app.jsx").read_text(), "metadata/updatedAt": int(time.time() * 1000)})

if __name__ == "__main__":
    {"pull": pull, "push": push}[sys.argv[1]]()
