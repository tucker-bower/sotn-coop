"""A castle's rules (D162, design/M-castle-rules.md): each rule in two real games. The defaults are
the rest of the suite, which runs with no rules set; these turn a rule off, or move its slider, and
check the game follows. The launcher's side: launcher/test_rules.py, uxdriver's rules flow."""

import struct

from link.mailbox import RULE_NO_SHARED_GOLD
from session import session_scenario  # first: puts `link` on the path

LIFE_APPLE = 0x26 + 0x92  # g_Status.equipHandCount[ITEM_LIFE_APPLE], from g_Status

DEF_HP = 4              # EnemyDef.hitPoints
LEAP_STONE = 13         # g_Status.relics
ACTIVE = 3              # found, switched on


def rules(run, off=0, exp=0, dealt=0, taken=0, enemy_hp=0):
    """The castle's rules in both games, as the launcher sets them."""
    for g in (run.s.a, run.s.b):
        g.host("set_rules", (off, exp, dealt, taken, enemy_hp))
    run.step(3)


@session_scenario()
def rules_reach_the_game(run):
    """The host writes them every frame, so a savestate's old ones can't stay."""
    a = run.s.a
    rules(run, RULE_NO_SHARED_GOLD, exp=150, enemy_hp=300)
    run.expect(a.mailbox("rules") == (RULE_NO_SHARED_GOLD, 150, 0, 0, 300), "in the mailbox", got=a.mailbox("rules"))
    a.mailbox("set_rules")
    run.step(2)
    run.expect(a.mailbox("rules")[0] == RULE_NO_SHARED_GOLD, "written back the next frame", got=a.mailbox("rules"))




@session_scenario()
def rules_enemy_hp_follows_players(run):
    """#316: the castle's enemy HP is for one player, and the game multiplies it by the players it
    hears from (module/boss.c PLAYERS_HP): Slogra at Hard (150%) has 2 x 150% of its HP while the
    partner is there, 150% once the partner has been silent for 10 s, and 2 x 150% again when the
    partner comes back."""
    from module import stage_symbol
    from session_m11 import ENEMY_DEF_SIZE
    a = run.s.a
    defs = stage_symbol("dra", "g_EnemyDefs")
    slogra, base = 243, 200  # boss.c's list; enemydefs.yaml

    def hp():
        return a.read(defs, "<h", slogra * ENEMY_DEF_SIZE + DEF_HP)
    rules(run, enemy_hp=150)
    run.step(30)
    run.expect(hp() == base * 2 * 150 // 100, "two players at Hard: 2 x 150%", hp=hp())
    for g in (run.s.a, run.s.b):
        g.partition(True)
    run.step(11 * 60)
    run.expect(hp() == base * 150 // 100, "the partner silent for 10 s: one player's 150%", hp=hp())
    for g in (run.s.a, run.s.b):
        g.partition(False)
    run.step(120)
    run.expect(hp() == base * 2 * 150 // 100, "the partner back: 2 x 150% again", hp=hp())


def _start(name):
    from coop_env import TOOLS
    return str(TOOLS["out"].parent / "fixtures" / "debug-starts" / f"{name}.state")


def _huge_hp(run, name, enemy, base, talk=0):
    """#522: at 400% with a partner (800%) the boss's HP doesn't fit what the game can hold: 0x7FFF is
    "can't be hurt" to it, and 0x7000 and up is passed over by homing spells. He has less than that, and
    each hit takes off its share, so he lasts as long as 800% says."""
    from session_m12 import _bossstarts, fight_pad  # first: puts the launcher on the path
    import bossstarts
    from link.mailbox import CMD_ARRIVE
    from session_progress import arrive
    a, b = run.s.a, run.s.b
    states = [g.save_state() for g in (a, b)]
    hits = {}
    for pct in (100, 400):
        for g, state in zip((a, b), states):
            g.load_state(state)
        rules(run, enemy_hp=pct)
        want = base * 2 * pct // 100
        spec = next(s for s in _bossstarts() if s["name"] == name)
        if spec.get("out"):  # started in the arena: out and back, so he spawns with these rules' HP
            stage, room, x, y = spec["out"]
            for g in (a, b):
                arrive(run, g, bossstarts.STAGES[stage], room, x, y)
            run.step(60)
            room, x, y = spec["arrive"]
            for g in (a, b):  # (his scene starts as they arrive)
                g.mailbox("command", CMD_ARRIVE, bossstarts.STAGES[spec["stage"]], room, x, y)
            run.step(240)

        def boss():
            """(its slot, its HP) in the game that runs the room."""
            for g in (a, b):
                if g.mailbox("self_presence").role != 2:  # (the guest's is a copy)
                    raw = g.read_bytes("g_Entities", 256 * 0xBC)
                    for s in range(64, 256):
                        hp, eid = struct.unpack_from("<h", raw, s * 0xBC + 0x3E)[0], struct.unpack_from("<H", raw, s * 0xBC + 0x3A)[0]
                        if eid == enemy and hp > 0:
                            return s, hp
            return None
        for i in range(4000 + talk):  # into his room
            run.step(1, lambda t, *s: ("right" + ("+cross" if i % 90 < 12 else ""),) * 2)
            if i % 10 == 0 and boss():
                break
        first = boss()
        run.expect(first and first[1] == min(want, 0x6FFF), f"{name} at {pct}%: {want} HP, never past 0x6FFF", got=first)
        hp, drops = first[1], []
        for i in range(6000 + talk):
            run.step(1, lambda t, *s: (fight_pad(a, t=i), fight_pad(b, t=i + 6)))
            if i % 30 == 0:
                for g in (a, b):
                    g.write("g_Status", g.read("g_Status", "<i", 0x240), "<i", 0x23C)
            now = boss()
            if now and now[1] < hp:
                drops.append(hp - now[1])
            hp = now[1] if now else hp
            if len(drops) >= 12:
                break
        run.expect(len(drops) >= 12, f"{name} at {pct}%: hits hurt him", drops=drops)
        hits[pct] = sum(drops) / max(1, len(drops))
    share = min(1, 0x6FFF / (base * 8))
    run.expect(0.7 * share < hits[400] / hits[100] < 1.4 * share, "a hit takes off its share of the 800%",
               hits=hits, share=round(share, 3))


@session_scenario(starts=(_start("Boss - Galamoth"),) * 2)
def rules_huge_hp_galamoth(run):
    """#522: Galamoth (12000 HP) with 3-4 players, or a high enemy HP: he can be hurt."""
    _huge_hp(run, "Galamoth", 198, 12000)


@session_scenario(starts=(_start("Boss - Dracula"),) * 2, full=True)
def rules_huge_hp_dracula(run):
    """#522: Dracula (10000 HP), the same."""
    _huge_hp(run, "Dracula", 379, 10000, talk=6000)
