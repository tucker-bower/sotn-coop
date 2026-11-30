#!/usr/bin/env python3
"""Maps each placed collectible's castle flag to what it gives (#154), so a game that hears from
its partner that one was taken can give its own player one too, whenever that was: live, or
before a player reconnected without saving.

    gen_collectibles.py   -> module/collectibles.c, patcher/collectibles.json

collectibles.json says where each stage's PrizeDrops sits in its file on the disc (offsets only,
no game data), so patcher/layer.py can make the same table from a modded disc: the randomizer
moves items by rewriting PrizeDrops in place (design/M20-randomizer.md).

A placed collectible (EntityPersistentItemDrop, src/st/e_collect.h) is stage index `i` of the
stage's PrizeDrops[] (d_prize_drops.c); its castle flag is bit HEART_DROP_CASTLE_FLAG + i of
g_CastleFlags[CASTLE_COLLECTIBLES_100...]. Only what's progress is kept: items, and Alucard's life
and heart vessels. Hearts, gold and subweapons are left out (gold is pooled already).

SOTN Ultimate (design/ultimate-coop.md) has finds of its own: its four new areas, and an extra find
in three retail rooms (MOD_EXTRA_PRIZE_INDEX), some of them its new hand items, which drops name by
combined ids from MOD_DROP_HAND_BASE. Its table is read from the Ultimate tree scripts/build_ultimate.py
keeps, and the entries that differ are written ULT(retail, ultimate): the table is one size in both
builds, so the module's symbols stay where the launcher's one coop.map says.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))
from coop_env import COOP, REPO as ROOT  # noqa: E402

ST = ROOT / "src/st"
OUT_C = COOP / "module/collectibles.c"
OUT_JSON = COOP / "patcher/collectibles.json"
MAGIC = "COOPCLT1"  # what layer.py looks for in COOP.BIN, just before the table
SKIP = {"st0", "tek", "mad"}  # no placed collectibles (prologue), or not in the retail castle
NUM_HAND_ITEMS, NUM_BODY_ITEMS = 0xA9, 0x5A
ULT_ROOT = COOP / ".env/ultimate/src"
# its own areas' folders (game_mod.h MOD_STAGE_*), and its stages with an extra find
ULT_STAGES = ("mods/sotn-ultimate/src/garden/gdn", "mods/sotn-ultimate/src/garden/rgdn",
              "mods/sotn-ultimate/src/prison/prs", "mods/sotn-ultimate/src/prison/rprs")
LIFE_VESSEL, HEART_VESSEL = 1, 2  # module/progress.c: COLLECT_*


def itemdrops(root=ROOT):
    """ITEMDROP_* values from include/items.h."""
    text = (root / "include/items.h").read_text()
    body = text[text.index("typedef enum ItemDrops {"):]
    body = body[:body.index("}")]
    # by the value comment on each line: the enum has gaps, so counting entries drifts
    return {m[2]: int(m[1], 16) for m in re.finditer(r"/\*\s*(0x[0-9A-Fa-f]+)\s*\*/\s*(ITEMDROP_\w+)", body)}


def stage_table(folder, values, names=None):
    """(the castle flag of its find 0, each find's ITEMDROP value), or None. `names` evaluates
    SOTN Ultimate's drops, written as expressions of item ids."""
    src = next((p for p in folder.glob("*prize_drops.c")), None)
    flag_src = [p for p in folder.glob("*.c") if "define HEART_DROP_CASTLE_FLAG" in p.read_text()]
    if not src or not flag_src:
        return None
    base = int(re.search(r"#define HEART_DROP_CASTLE_FLAG\s+(\w+)", flag_src[0].read_text())[1], 0)
    text = re.sub(r"//.*", "", src.read_text())
    body = text[text.index("PrizeDrops["):]
    body = body[body.index("{") + 1:body.index("}")]
    if names is None:
        return base, [values[n] for n in re.findall(r"ITEMDROP_\w+", body)]
    return base, [evaluate(x, {**names, **values}) for x in body.split(",") if x.strip()]


def evaluate(expr, names):
    return eval(re.sub(r"(?<!\w)[A-Za-z_]\w*", lambda m: str(names[m[0]]), expr.strip()), {"__builtins__": {}})


def ultimate_names(root):
    """Item ids by name, and game_mod.h's item defines, in the Ultimate tree."""
    items = (root / "include/items.h").read_text()
    names = {m[2]: int(m[1], 16) for m in re.finditer(r"/\*\s*(0x[0-9A-Fa-f]+)\s*\*/\s*(ITEM_\w+)", items)}
    names.update(NUM_HAND_ITEMS=NUM_HAND_ITEMS, NUM_BODY_ITEMS=NUM_BODY_ITEMS)
    for m in re.finditer(r"^#define\s+((?:ITEM|MOD|HAND|BODY)_\w+)\s+(.+)$",
                         (root / "mods/sotn-ultimate/include/game_mod.h").read_text(), re.M):
        try:
            names[m[1]] = evaluate(m[2].split("//")[0], names)
        except (KeyError, SyntaxError):
            pass  # not a number (a function-like macro, a name)
    return names


def ultimate_flags(values):
    """SOTN Ultimate's table: its retail stages, its own areas, and the extra finds."""
    root = ULT_ROOT
    if not (root / "mods/sotn-ultimate/include/game_mod.h").exists():
        sys.exit(f"{root}: no SOTN Ultimate tree (scripts/build_ultimate.py makes it)")
    names = ultimate_names(root)
    values = itemdrops(root)
    flags = {}
    folders = [p for p in sorted((root / "src/st").iterdir()) if p.is_dir() and p.name not in SKIP]
    for folder in folders + [root / f for f in ULT_STAGES]:
        t = stage_table(folder, values, names if "mods" in folder.parts else None)
        if t:
            add(flags, folder.name, *t, values, names["MOD_DROP_HAND_BASE"])
    # an extra find past PrizeDrops[], in a retail stage (cat.h, nz1.h, no4's in an items header)
    for h in [*(root / "src/st").glob("*/*.h"), *(root / "mods/sotn-ultimate/src/items").glob("*.h")]:
        text = h.read_text()
        index, drop = (re.search(rf"#define {k}\s+(.+)", text) for k in ("MOD_EXTRA_PRIZE_INDEX", "MOD_EXTRA_PRIZE_DROP"))
        if index and drop:
            stage = h.parent.name if h.parent.parent.name == "st" else h.name.split("_")[0]
            base = int(re.search(r"#define HEART_DROP_CASTLE_FLAG\s+(\w+)", (root / f"src/st/{stage}/e_collect.c").read_text())[1], 0)
            add(flags, stage, base, [0] * evaluate(index[1], names) + [evaluate(drop[1], names)], values,
                names["MOD_DROP_HAND_BASE"], skip=evaluate(index[1], names))
    return flags


def add(flags, stage, base, drops, values, hand_base=None, skip=0):
    for i, v in enumerate(drops[skip:], skip):
        c = code(v, values, hand_base)
        if flags.get(base + i, c) != c:
            sys.exit(f"{stage}: flag {base + i:#x} gives {c:#x}, another stage's gives {flags[base + i]:#x}")
        flags[base + i] = c


def prize_drops_offset(stage):
    """PrizeDrops' offset in the stage's file (the overlay loads at 0x80180000), from its map."""
    m = re.search(r"^\s+0x([0-9a-f]+)\s+PrizeDrops$", (ROOT / f"build/us/st{stage}.map").read_text(), re.M)
    return int(m[1], 16) - 0x80180000 if m else None


def code(v, values, hand_base=None):
    """An ITEMDROP value as the table keeps it. 0x80 + a combined id is an item: a hand item, then
    a body item; on SOTN Ultimate, its new hand items from hand_base on (MOD_DROP_HAND_BASE)."""
    if v == values["ITEMDROP_LIFE_VESSEL"]:
        return LIFE_VESSEL
    if v == values["ITEMDROP_HEART_VESSEL"]:
        return HEART_VESSEL
    if v >= 0x80:
        v -= 0x80
        if hand_base and v >= hand_base:
            return 0x8000 | (v - hand_base + NUM_HAND_ITEMS)
        return 0x8000 | v if v < NUM_HAND_ITEMS else 0x4000 | (v - NUM_HAND_ITEMS)
    return 0


def main():
    values = itemdrops()
    flags, stages = {}, []
    for d in sorted(p for p in ST.iterdir() if p.is_dir() and p.name not in SKIP):
        t = stage_table(d, values)
        if not t:
            continue
        base, drops = t
        at = prize_drops_offset(d.name)
        if at is None:
            sys.exit(f"{d.name}: no PrizeDrops in build/us/st{d.name}.map")
        stages.append({"file": f"ST/{d.name.upper()}/{d.name.upper()}.BIN", "at": at, "count": len(drops), "flag": base})
        add(flags, d.name, base, drops, values)
    # Retail's finds, then Ultimate's: its older decomp names fewer of RDAI's (16 of 21), whose bytes
    # are retail's on its disc too
    ult = {**flags, **ultimate_flags(values)}
    n = max(*flags, *ult) + 1

    def entry(j):
        r, u = flags.get(j, 0), ult.get(j, 0)
        return f"0x{r:04X}," if r == u else f"ULT(0x{r:04X}, 0x{u:04X}),"
    lines = [
        "// Generated by scripts/gen_collectibles.py: do not edit.",
        "// Each placed collectible's castle flag (bit n of g_CastleFlags[0x100...]) and what it gives:",
        "// 0x8000 | a hand item, 0x4000 | an armour item, 1 a life vessel, 2 a heart vessel, 0 nothing kept.",
        "#define COOP_MODULE",
        "#include <game.h>",
        "",
        "// SOTN Ultimate's finds where they differ: its own areas, and its extra ones (one table size in both builds)",
        "#ifdef COOP_ULTIMATE",
        "#define ULT(retail, ultimate) (ultimate)",
        "#else",
        "#define ULT(retail, ultimate) (retail)",
        "#endif",
        "",
        f"typedef struct {{ char tag[8]; s32 n; u16 table[{n}]; }} CoopCollectibles;",
        "// patcher/layer.py finds the table by its tag and rewrites it for a modded disc's items.",
        f"const CoopCollectibles g_Collectibles = {{\"{MAGIC}\", {n}, {{",
    ]
    for i in range(0, n, 8):
        lines.append("    " + " ".join(entry(j) for j in range(i, min(i + 8, n))) + f" // {i:#x}")
    lines += ["}};", ""]
    OUT_C.write_text("\n".join(lines))
    OUT_JSON.write_text(json.dumps({"magic": MAGIC, "n": n, "life_vessel": values["ITEMDROP_LIFE_VESSEL"],
                                    "heart_vessel": values["ITEMDROP_HEART_VESSEL"], "hand_items": NUM_HAND_ITEMS,
                                    "stages": stages}, indent=1) + "\n")
    print(f"{OUT_C.relative_to(COOP)}: {n} flags, {sum(1 for v in flags.values() if v)} kept; "
          f"SOTN Ultimate's differ at {', '.join(f'{j:#x}' for j in sorted(ult) if ult[j] != flags.get(j, 0))}")


if __name__ == "__main__":
    main()
