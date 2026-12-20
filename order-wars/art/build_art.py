"""Bundle the few CC0 Kenney sprites the game draws into web/assets/army_art.js (data URIs). Re-run after changing the list.
Art: Kenney "Tiny Battle" and "Tanks", CC0, and the boss frames from 0x72 "16x16 DungeonTileset II", CC0 (see License.txt in each pack)."""
import base64
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "web", "assets", "army_art.js")
TANKS = "tanks/PNG/Default size/"
FILES = {"tiles": "tiny-battle/Tilemap/tilemap_packed.png", "tankG": TANKS + "tanks_tankGreen1.png", "tankR": TANKS + "tanks_tankDesert1.png", "bullet": TANKS + "tank_bulletFly1.png",
         "crate": TANKS + "tanks_crateAmmo.png", "mine": TANKS + "tanks_mineOn.png", **{f"boom{i}": TANKS + f"tank_explosion{i}.png" for i in range(1, 13)},
         # bosses: 0x72 "16x16 DungeonTileset II", CC0 (dungeon-ii/License.txt); 4 idle frames each
         **{f"boss_{k}{i}": f"dungeon-ii/frames/{n}_idle_anim_f{i}.png" for k, n in (("demon", "big_demon"), ("ogre", "ogre"), ("chort", "chort"), ("orc", "orc_warrior")) for i in range(4)}}

parts = []
for key, rel in FILES.items():
    with open(os.path.join(HERE, rel), "rb") as f:
        parts.append(f'"{key}":"data:image/png;base64,{base64.b64encode(f.read()).decode()}"')
with open(OUT, "w") as f:
    f.write("/* Kenney Tiny Battle and Tanks sprites and 0x72 DungeonTileset II bosses, all CC0. Built by art/build_art.py */\nwindow.ARMY_ART={" + ",".join(parts) + "};\n")
print(f"{len(parts)} sprites, {os.path.getsize(OUT) // 1024} KB")
