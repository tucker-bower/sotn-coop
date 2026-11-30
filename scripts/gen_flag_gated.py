#!/usr/bin/env python3
"""Finds every stage entity whose code reads g_CastleFlags (design/M2-shared-progression.md,
part 3), so the co-op module can re-initialize it when the partner changes a flag.

    gen_flag_gated.py   -> module/flag_gated.c, docs/flag-gated-entities.md

For each stage under src/st/, the entity table in e_init.c (EntityUpdates[]) gives the update
function behind each entity id (id = index + 1). A function counts as flag-gated if its body,
in the stage's sources or the shared src/st/*.h, mentions g_CastleFlags. Pickups (relic orbs,
item drops) are left out: the module despawns those instead.

SOTN Ultimate (design/ultimate-coop.md) adds entities that read castle flags (its Prison switch,
its own areas' doors), some in its headers under mods/sotn-ultimate/src. Its rows come from the
Ultimate tree scripts/build_ultimate.py keeps: rows both builds have are written once, and each
build's own in a COOP_ULTIMATE block, padded with never-found rows so the table is one size in both
(the module's symbols stay where the launcher's one coop.map says).
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))
from coop_env import COOP, REPO as ROOT  # noqa: E402

ST = ROOT / "src/st"
ULT_ROOT = COOP / ".env/ultimate/src"
ULT_STAGES = {"gdn": 0x11, "rgdn": 0x31, "prs": 0x10, "rprs": 0x30}  # game_mod.h MOD_STAGE_*
NEVER = "    {0x7FFF}, // (the other build's)"
OUT_C = COOP / "module/flag_gated.c"
OUT_MD = COOP / "docs/flag-gated-entities.md"
PICKUPS = {"EntityRelicOrb", "EntityPersistentItemDrop", "EntityEquipItemDrop", "EntityPrizeDrop"}
# Scripted sequences: re-initializing one mid-way could replay or cut a scene. Left to room entry.
SCRIPTED = re.compile(r"Cutscene|StageName|Push|Transition|Spawner|Controller|Manager|BossFight")
ANY = 0xFFFF  # the entity indexes g_CastleFlags with an expression: any flag change counts
MAX_FLAGS = 4


def stage_ids():
    """STAGE_xxx enum values from include/game.h."""
    text = (ROOT / "include/game.h").read_text()
    body = text[text.rindex("typedef enum {", 0, text.index("STAGE_NO0 =")):text.index("} Stages;")]
    values, ids = {}, {}
    for m in re.finditer(r"(STAGE_\w+)\s*=\s*([^,\n]+),", body):
        values[m[1]] = m[2].strip()
    def ev(expr):
        expr = expr.split("//")[0].strip()
        for name in sorted(values, key=len, reverse=True):
            expr = expr.replace(name, f"({values[name]})")
        return eval(expr.replace("STAGE_INVERTEDCASTLE_FLAG", "0x20"))  # noqa: S307 (trusted source)
    for name in values:
        try:
            ids[name] = ev(values[name])
        except Exception:
            pass
    return ids


def castle_flag_values(root=ROOT):
    text = (root / "include/castle_flags.h").read_text()
    values = {m[1]: int(m[2], 0) for m in re.finditer(r"(\w+)\s*=\s*(0x[0-9A-Fa-f]+|\d+)\s*,", text)}
    if root == ULT_ROOT:  # its own flags' names (mods/sotn-ultimate/README.md, "Castle flag bytes used")
        for h in (root / "mods/sotn-ultimate/src").rglob("*.h"):
            values.update({m[1]: int(m[2], 0) for m in re.finditer(r"#define\s+(MOD_\w*FLAG\w*)\s+(0x[0-9A-Fa-f]+|\d+)\b", h.read_text())})
    return values


def flags_read(body, values):
    """Castle flag indices the body reads, or [ANY]."""
    out = set()
    for m in re.finditer(r"g_CastleFlags\s*\[([^\]]+)\]", body):
        expr = m[1].strip()
        if expr in values:
            out.add(values[expr])
        elif re.fullmatch(r"0x[0-9A-Fa-f]+|\d+", expr):
            out.add(int(expr, 0))
        else:
            return [ANY]
    return sorted(out)[:MAX_FLAGS] if len(out) <= MAX_FLAGS else [ANY]


def bodies(files):
    """{function name: body} for every `void Name(Entity* x) {...}` in the files."""
    out = {}
    for f in files:
        text = f.read_text(errors="replace")
        for m in re.finditer(r"\bvoid\s+(\w+)\s*\(\s*Entity\s*\*\s*\w+\s*\)\s*\{", text):
            depth, i = 1, m.end()
            while depth and i < len(text):
                depth += {"{": 1, "}": -1}.get(text[i], 0)
                i += 1
            out.setdefault(m[1], text[m.end():i])
    return out


def stage_rows(root, ids):
    """(rows, report lines, skipped) for one tree: retail's, or SOTN Ultimate's with its own stages."""
    st = root / "src/st"
    values = castle_flag_values(root)
    shared = bodies(sorted(st.glob("*.h")))
    inits = sorted(st.glob("*/e_init.c"))
    if root == ULT_ROOT:
        mod = root / "mods/sotn-ultimate/src"
        shared.update({k: v for k, v in bodies(sorted(mod.rglob("*.h"))).items() if k not in shared or "g_CastleFlags" in v})
        inits += sorted(p for p in mod.glob("*/*/e_init.c") if p.parent.name in ULT_STAGES)
    rows, report, skipped = [], [], []
    for init in inits:
        stage = init.parent.name
        enum = f"0x{ULT_STAGES[stage]:02X}" if init.is_relative_to(root / "mods") else f"STAGE_{stage.upper()}"
        if not enum.startswith("0x") and enum not in ids:
            continue
        text = init.read_text(errors="replace")
        m = re.search(r"EntityUpdates\[\]\s*=\s*\{(.*?)\};", text, re.S)
        if not m:
            continue
        names = [n.strip() for n in re.sub(r"/\*.*?\*/", "", m[1], flags=re.S).split(",") if n.strip()]
        local = bodies(sorted(init.parent.glob("*.c")) + sorted(init.parent.glob("*.h")))
        lines = []
        for index, name in enumerate(names):
            body = local.get(name) or shared.get(name, "")
            if "g_CastleFlags" not in body or name in PICKUPS:
                continue
            if SCRIPTED.search(name):
                skipped.append(f"{stage.upper()} {name}")
                continue
            fl = flags_read(body, values)
            padded = fl + [0] * (MAX_FLAGS - len(fl))
            rows.append(f"    {{{enum}, 0x{index + 1:02X}, {len(fl)}, {{{', '.join(f'0x{f:X}' for f in padded)}}}}}, // {name}")
            lines.append(f"- `0x{index + 1:02X}` {name}: " + ("any flag" if fl == [ANY] else ", ".join(f"`0x{f:X}`" for f in fl)))
        if lines:
            report += [f"## {stage.upper()}" + (" (SOTN Ultimate)" if enum.startswith("0x") else ""), ""] + lines + [""]
    return rows, report, skipped


def main():
    ids = stage_ids()
    if not (ULT_ROOT / "mods/sotn-ultimate/include/game_mod.h").exists():
        sys.exit(f"{ULT_ROOT}: no SOTN Ultimate tree (scripts/build_ultimate.py makes it)")
    rows, body, skipped = stage_rows(ROOT, ids)
    ult, ult_body, _ = stage_rows(ULT_ROOT, ids)
    key = lambda r: r.split(" // ")[0]  # noqa: E731 (its older decomp names some entities differently)
    both = {key(r) for r in rows} & {key(r) for r in ult}
    mine, theirs = [r for r in rows if key(r) not in both], [r for r in ult if key(r) not in both]
    n = max(len(mine), len(theirs))
    table = [r for r in rows if key(r) in both] + ["#ifdef COOP_ULTIMATE", *theirs, *[NEVER] * (n - len(theirs)),
                                                   "#else", *mine, *[NEVER] * (n - len(mine)), "#endif"]
    report = ["# Flag-gated stage entities", "",
                        "Generated by `scripts/gen_flag_gated.py`. When the partner changes one of the castle flags an",
                        "entity reads, the module re-initializes that entity in the current room (unless it's an enemy),",
                        "so walls, doors and switches update live. Scripted sequences (cutscenes, popups, spawners...)",
                        "and anything not listed pick up partner flags on the next room entry.", ""]
    report += body + [f"## SOTN Ultimate's own: {len(theirs)} more, {len(mine)} retail's only", ""]
    report += [f"- `{r.split('{')[1].split(',')[0]}` `0x{int(r.split(',')[1], 16):02X}` {r.split(' // ')[1]}" for r in theirs] + [""]
    report += ["## Left to room entry (scripted)", ""] + [f"- {s}" for s in skipped] + [""]
    OUT_C.write_text("// Generated by scripts/gen_flag_gated.py: do not edit.\n"
                     "// Stage entities whose code reads g_CastleFlags, and which flags they read.\n"
                     "#define COOP_MODULE\n#include <game.h>\n#include \"flag_gated.h\"\n\n"
                     "const FlagGated g_FlagGated[] = {\n" + "\n".join(table) + "\n    {-1},\n};\n")
    OUT_MD.write_text("\n".join(report))
    print(f"{len(rows)} entities, SOTN Ultimate's {len(ult)} ({len(theirs)} its own, {len(mine)} retail's only; "
          f"{len(skipped)} scripted ones left to room entry) -> {OUT_C.name}, {OUT_MD.name}")


if __name__ == "__main__":
    main()
