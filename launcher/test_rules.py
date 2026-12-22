"""A castle's rules (D162), no games run: the defaults change nothing, each castle keeps its own, a
joiner's copy takes the host's, and castles from before rules keep what the app was set to.

    python launcher/test_rules.py
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

from link import mailbox  # noqa: E402

failures = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


def main():
    import rules
    check(rules.encode({})[:5] == (0, 0, 0, 0, 0), "the defaults give the game all zeros: it plays as it always has")
    check(rules.encode({})[5] == 0x6D00, "and SOTN Ultimate's game gets Ultimate's own defaults, decided by the castle "
          "(its choice byte's bits 0x6D: dub, balance, boss looks; retail's game ignores the word)")
    ult = rules.encode(dict(rules.clean({}), ult_dub="jp", ult_balance="ps1", ult_boss_richter="saturn", ult_boss_maria="psp"))[5]
    check(ult == 0x6D00 | 0x20 | 0x40 | 0x01 | 0x04, f"each Ultimate choice sets its own bits ({ult:#06x})")
    check(rules.encode(dict(rules.clean({}), ult_dub="ps1"))[5] & 0xFF == 0x08, "the PS1 dub is its bit alone (Japanese is the other)")
    check(rules.clean({"ult_dub": "klingon"})["ult_dub"] == "psp", "an unknown Ultimate choice takes its default")
    check(rules.DEFAULTS["enemy_hp_player_pct"] == 100 and rules.DEFAULTS["aggro"] == 50 and rules.DEFAULTS["difficulty"] == "Medium",
          "enemy HP 1x for one player (the game multiplies it by its players), 50% aggro, Medium")
    check(rules.PLAYERS_HP == (100, 200, 275, 350), "1, 2, 2.75 and 3.5x for 1 to 4 players (design/M17-more-players.md)")
    import re
    boss = (HERE.parent / "module" / "boss.c").read_text()
    table = re.search(r"PLAYERS_HP\[\] = \{([^}]*)\}", boss)
    check(table and tuple(int(x) for x in table.group(1).split(",")) == rules.PLAYERS_HP, "the game's table is the same")
    check(rules.DEFAULTS["pvp"] is False and rules.DEFAULTS["remap"] is False, "PvP and the button remap start off")
    check(rules.DEFAULTS["save_heals"] is False and rules.encode({"save_heals": True})[0] & mailbox.RULE_SAVE_HEALS
          and not rules.encode({})[0] & mailbox.RULE_SAVE_HEALS, "a partner's save heals you only when the castle says so (#301)")
    check(all(t[3] for t in rules.TOGGLES if t[0] not in ("pvp", "remap", "bat_carry", "save_heals")), "every other toggle starts on, as the game plays now")
    check("stick_spells" not in rules.DEFAULTS and all("stick_spells" not in g[1] for g in rules.GROUPS),
          "Alucard's spells on the right stick aren't a castle rule: each player's, in Your settings")
    check(rules.changed({}) == [], "nothing differs from the defaults")
    check(rules.encode({"bat_carry": True})[0] == rules.RULE_BAT_CARRY, "bat carry on sets its bit")
    bits = [t[4] for t in rules.TOGGLES if t[4]]
    check(len(bits) == len(set(bits)) and all(b and not b & (b - 1) for b in bits), "each rule has a bit of its own")
    for t in rules.TOGGLES:
        if t[4]:
            check(rules.encode(dict(rules.clean({}), **{t[0]: False}))[0] == t[4], f"{t[0]} off sets its bit")
    r = dict(rules.clean({}), whip_aim=False, subwpn_circle=False)
    rules.toggle(r, "whip_aim")
    check(r["whip_aim"] and r["subwpn_circle"], "turning the directional whip on puts sub-weapons on Up + Circle too")
    rules.toggle(r, "subwpn_circle")
    check(r["whip_aim"] and not r["subwpn_circle"], "...which can be turned off by itself")
    rules.toggle(r, "whip_aim")
    rules.toggle(r, "dive_kick")
    check(not r["whip_aim"] and not r["subwpn_circle"], "turning the whip off, or another setting, leaves it alone")
    old = rules.clean({"growth": False})
    check(not old["growth"] and not old["alucard_stats"], "a castle from before Alucard's stats had its own rule: growth off was both")
    check(rules.clean({"growth": False, "alucard_stats": True})["alucard_stats"], "levels off, Alucard's stats on: each is its own")
    custom = {"difficulty": "Custom", "exp_pct": 200, "dealt_pct": 50, "taken_pct": 75, "enemy_hp_player_pct": 125}
    check(rules.encode(custom)[:5] == (0, 200, 0, 75, 125), "each slider reaches the game, and a castle's old damage-dealt setting no longer does")
    check("dealt_pct" not in rules.DEFAULTS and "dealt_pct" not in rules.clean({"dealt_pct": 50}), "there is no damage-dealt rule")
    check(rules.difficulty(rules.clean({})) == "Medium", "a new castle, and every castle on the old defaults, is on Medium")
    want = {"Easy": (50, 50, 150), "Medium": (100, 100, 100), "Hard": (150, 150, 50), "Nightmare": (200, 200, 50)}
    for name, values in want.items():
        r = rules.clean({"pvp": True})
        rules.set_difficulty(r, name)
        got = (r["enemy_hp_player_pct"], r["taken_pct"], r["exp_pct"])
        check(got == values and rules.difficulty(r) == name and r["pvp"] and rules.clean(r) == r,
              f"{name}: enemy HP {values[0]}% a player, damage taken {values[1]}%, XP {values[2]}%; nothing else changes")
    old = {"Easy": (100, 50), "Medium": (200, 100), "Hard": (300, 150), "Nightmare": (400, 200)}
    for name, (partner, alone) in old.items():
        o = {"enemy_hp_pct": partner, "enemy_hp_solo_pct": alone, **{k: v for k, v in dict(rules.DIFFICULTIES)[name].items() if k in ("taken_pct", "exp_pct")}}
        check(rules.difficulty(o) == name, f"a castle from before #316 on {name} is still {name}")
    check(rules.clean({"enemy_hp_pct": 300})["enemy_hp_player_pct"] == 150 and rules.difficulty({"enemy_hp_pct": 300}) == "Custom",
          "one with only its HP-with-a-partner changed: half of it a player, and Custom")
    r = rules.clean({})
    rules.set_difficulty(r, "Hard")
    rules.set_difficulty(r, "Custom")
    check(rules.difficulty(r) == "Custom" and r["enemy_hp_player_pct"] == 150, "Custom starts from the difficulty it was on")
    rules.set_difficulty(r, "Medium")
    rules.set_difficulty(r, "Custom")
    check(rules.difficulty(rules.clean(r)) == "Custom" and rules.clean(r)["taken_pct"] == 100,
          "Custom stays Custom, even with a preset's values")
    r = rules.clean({"difficulty": "Hard", "taken_pct": 400})
    check(r["taken_pct"] == 150, "a preset's values are the preset's, whatever else is stored")
    check(rules.changed({"difficulty": "Hard"}) == ["Hard difficulty"], "a preset is one line in the lobby")
    check(rules.changed(dict(custom, aggro=50)) == ["Custom difficulty", "Enemy HP", "Damage taken", "XP gain"],
          "Custom: and which sliders moved")
    r = rules.clean({})
    check([rules.next_difficulty(r, -1), rules.next_difficulty(r, 1)] == ["Easy", "Hard"], "left and right step through the difficulties")
    rules.set_difficulty(r, "Nightmare")
    check(rules.next_difficulty(r, 1) == "Custom", "Custom comes after Nightmare")
    rules.set_difficulty(r, "Custom")
    check(rules.next_difficulty(r, 1) == "Custom" and rules.next_difficulty(rules.clean({"difficulty": "Easy"}), -1) == "Easy",
          "and they stop at the ends")
    grouped = [k for _, keys in rules.GROUPS + (rules.ULTIMATE_GROUP,) for k in keys]  # (Ultimate's: on its castles)
    check(sorted(grouped) == sorted(k for k in rules.DEFAULTS if k not in ("remap_map", "difficulty", "max_players")) and len(grouped) == len(set(grouped)),
          "every rule is in one group of the settings screen")
    check(rules.clean({})["max_players"] == 2 and rules.clean({"max_players": 4})["max_players"] == 4 and
          rules.clean({"max_players": 9})["max_players"] == 2 and "Up to 3 players" in rules.changed({"max_players": 3}),
          "Max players: 2 by default, 3 or 4 by choice, shown when changed")
    check(rules.clean({"exp_pct": 100000, "difficulty": "Custom"})["exp_pct"] == 400 and rules.clean({"aggro": -5, "difficulty": "Custom"})["aggro"] == 0,
          "sliders stay in range")
    check(rules.clean({"pvp": "yes", "unknown": 1})["pvp"] is False and "unknown" not in rules.clean({"unknown": 1}),
          "a partner's junk is ignored")
    check(all(s[4] > 0 for s in rules.SLIDERS if s[0] != "aggro"), "no percent reaches 0 (0 means the default)")

    swap = {"remap": True, "remap_map": {"circle": "square", "square": "circle"}}
    check(rules.remapped("circle+left", swap) == "left+square", "the remap changes the buttons it maps")
    check(rules.remapped("square+circle", swap) == "circle+square", "a swap goes both ways at once")
    check(rules.remapped("circle", dict(swap, remap=False)) == "circle", "off, the pad is as it was")
    check(rules.remapped("", swap) == "", "nothing pressed stays nothing pressed")
    r = rules.clean({})
    seen = []
    for _ in rules.REMAP_BUTTONS:
        rules.set_target(r, "cross", rules.next_target(r, "cross"))
        seen.append(r["remap_map"].get("cross", "cross"))
    check(seen[-1] == "cross" and "cross" not in r["remap_map"] and len(set(seen)) == len(rules.REMAP_BUTTONS),
          "the remap editor goes through every button and back")

    with tempfile.TemporaryDirectory() as d:
        os.environ["COOP_DATA"] = d
        from archive import Castle
        a, b = Castle.new(name="A"), Castle.new(name="B")
        check(rules.for_castle(a) == rules.clean({}), "a new castle has the defaults")
        a.set_rules(rules.clean({"exp_pct": 200, "pvp": True}))
        check(rules.for_castle(Castle(a.dir))["exp_pct"] == 200, "a castle's rules are saved with it")
        check(rules.for_castle(Castle(b.dir))["exp_pct"] == 100, "another castle's are its own")
        check(rules.for_castle(None) == rules.clean({}), "no castle (a debug start): the defaults")
        check(rules.for_castle(b, {"pvp": True, "aggro": 70})["pvp"] is True and
              rules.for_castle(b, {"pvp": True, "aggro": 70})["aggro"] == 70,
              "a castle from before rules keeps the app's old PvP and aggro settings")
        check(rules.for_castle(a, {"pvp": False, "aggro": 70})["pvp"] is True, "a castle's own rules win over those")
        host = rules.clean({"taken_pct": 150, "shared_gold": False})
        copy = Castle.receive(a.meta())
        copy.set_rules(host)
        check(rules.for_castle(Castle(copy.dir)) == host and copy.info["id"] == a.info["id"],
              "a joiner's copy holds the host's rules")
        check(rules.for_castle(Castle(a.dir))["exp_pct"] == 200, "and the castle it was copied from is untouched")
    print(f"\n{'all passed' if not failures else f'{len(failures)} FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
