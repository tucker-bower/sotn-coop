"""A castle's rules (D162, design/M-castle-rules.md): everything co-op changes about the game, as a
setting of the castle it's played in. They live in castle.json, a joiner's copy gets the host's,
and the host's game and the joiner's run on the same ones.

Every rule in RULES has a default, which is how the game plays without touching anything. A castle
stores only what it has, so a rule added later takes its default in old castles. encode() is what
the game gets (the mailbox's rule words, link/mailbox.py); with every rule at its default all of
them are zero, so a game with no rules set plays the same.
"""

from link.mailbox import (OPT_NO_AIR_JUMPS, OPT_NO_ALUCARD_STATS, OPT_NO_GROWTH, OPT_NO_RELIC_MOVES, RULE_BAT_CARRY, RULE_NO_BOSS_PULL,
                          RULE_NO_FAERIE_REVIVE, RULE_NO_FAMILIARS, RULE_NO_GEAR_EFFECTS, RULE_NO_MAP_TELEPORT, RULE_NO_NEAR_TARGET,
                          RULE_NO_OFFHAND, RULE_NO_REVIVE, RULE_NO_SCENE_PULL, RULE_NO_SHARED_GOLD,
                          RULE_NO_DIVE_KICK, RULE_NO_SHARED_LEVEL, RULE_NO_SUBWPN_CIRCLE, RULE_NO_WHIP_AIM, RULE_SAVE_HEALS)

# (id, label, hint, default, min, max, step): a slider, in %. Shown only when the difficulty is
# Custom (#316): the others set them.
SLIDERS = (
    ("enemy_hp_player_pct", "Enemy HP",
     "For one player. More players multiply it: 2 players 2x, 3 players 2.75x, 4 players 3.5x.", 100, 25, 400, 25),
    ("taken_pct", "Damage taken", "Damage enemies do to you.", 100, 25, 400, 25),
    ("exp_pct", "XP gain", "XP from each kill.", 100, 25, 400, 25),
    ("aggro", "Boss aggro", "How often a boss turns on another player.", 50, 0, 100, 10),
)
# Enemy HP for 1, 2, 3 and 4 players in the session, in hundredths (design/M17-more-players.md):
# the game's own table (module/boss.c PLAYERS_HP) is the one that counts
PLAYERS_HP = (100, 200, 275, 350)
# (id, label, hint, default, the rule's bit when it's off)
TOGGLES = (
    ("shared_level", "Shared level", "You level up together.",
     True, RULE_NO_SHARED_LEVEL),
    ("shared_gold", "Shared gold", "You share one purse.", True, RULE_NO_SHARED_GOLD),
    ("save_heals", "Partner's save heals you", "When your partner saves at a coffin, your HP and MP are restored too.",
     False, 0),
    ("revive", "Revive at your partner", "If you fall, you come back next to your partner.",
     True, RULE_NO_REVIVE),
    ("faerie_revive", "Partner's faerie revives", "A faerie with a Life Apple revives either of you.",
     True, RULE_NO_FAERIE_REVIVE),
    ("boss_pull", "Boss fights pull in your partner", "Both players join every boss fight.", True, RULE_NO_BOSS_PULL),
    ("scene_pull", "Story scenes pull in your partner", "Both players watch story scenes together.", True, RULE_NO_SCENE_PULL),
    ("map_teleport", "Teleport from the map", "Press Cross on the map to go to your partner.", True, RULE_NO_MAP_TELEPORT),
    ("near_target", "Enemies pick the nearer player", "Enemies go after whoever is closer.",
     True, RULE_NO_NEAR_TARGET),
    ("growth", "Richter and Maria level up", "They level up as Alucard does.",
     True, OPT_NO_GROWTH),
    ("alucard_stats", "Richter and Maria use Alucard's stats",
     "Their damage and defense use STR, INT and gear.", True, OPT_NO_ALUCARD_STATS),
    ("relic_moves", "Relics unlock Richter's and Maria's moves", "Alucard's relics unlock their moves: Help › Relics and moves.",
     True, OPT_NO_RELIC_MOVES),
    ("air_jumps", "Extra jumps", "Double and high jumps from Alucard's relics.", True, OPT_NO_AIR_JUMPS),
    ("dive_kick", "Richter's dive kick", "With Power of Wolf: Down + Cross in a jump.", True, RULE_NO_DIVE_KICK),
    ("whip_aim", "Richter's directional whip", "Hold a direction with Square to whip that way (down: in a jump).", True, RULE_NO_WHIP_AIM),
    ("subwpn_circle", "Richter's sub-weapons on Up + Circle", "Off: Up + Square throws them, as in his own game.", True,
     RULE_NO_SUBWPN_CIRCLE),
    ("offhand", "Weapons in Richter's and Maria's hands", "Square uses the first hand, Circle the second.", True,
     RULE_NO_OFFHAND),
    ("familiars", "Familiars for Richter and Maria", "Familiar cards work for them.", True, RULE_NO_FAMILIARS),
    ("gear_effects", "Gear effects for Richter and Maria", "Healing Mail, Blood Cloak and similar gear work for them.", True, RULE_NO_GEAR_EFFECTS),
    ("bat_carry", "Hang onto the bat", "Up beside bat Alucard to hang on. Cross lets go.", False, 0),
    ("pvp", "PvP", "Your attacks hurt each other.", False, 0),
    ("remap", "Button remap", "Swap buttons for both players.", False, 0),
)
# SOTN Ultimate's own choices (design/ultimate-coop.md, D238), the same in both games: each player
# picks them on Ultimate's Player Select, so the castle's win. (id, label, hint, default, ((value,
# name, the bits it sets), ...), the bits of Ultimate's choice byte it decides: g_Status.saveName[11],
# its game_mod.h MOD_FLAG_*). Shown only for a castle on an Ultimate disc; the defaults are Ultimate's
# own (its byte 0).
ULTIMATE = (
    ("ult_dub", "Voices and script", "The PSP's English dub, the PS1's, or the Japanese voices with the PSP script.",
     "psp", (("psp", "PSP", 0), ("ps1", "PS1", 0x08), ("jp", "Japanese", 0x20)), 0x28),
    ("ult_balance", "Balance", "The Saturn's gear and enemies, or the PS1's.",
     "saturn", (("saturn", "Saturn", 0), ("ps1", "PS1", 0x40)), 0x40),
    ("ult_boss_richter", "Richter as a boss", "How Richter looks in the castle's last fight.",
     "ps1", (("ps1", "PS1", 0), ("saturn", "Saturn", 0x01)), 0x01),
    ("ult_boss_maria", "Maria as a boss", "Which Maria you fight in the Castle Center.",
     "saturn", (("saturn", "Saturn", 0), ("psp", "PSP", 0x04)), 0x04),
)
ULTIMATE_GROUP = ("SOTN Ultimate", tuple(u[0] for u in ULTIMATE))

REMAP_BUTTONS = ("cross", "circle", "square", "triangle", "l1", "r1", "l2", "r2")
BUTTON_NAMES = {"cross": "Cross", "circle": "Circle", "square": "Square", "triangle": "Triangle",
                "l1": "L1", "r1": "R1", "l2": "L2", "r2": "R2"}
# The game font's own button glyphs (ui/theme.py SYMBOLS), for the screens in the game's style (#279)
BUTTON_GLYPHS = {"cross": "{x}", "circle": "{o}", "square": "{s}", "triangle": "{t}"}


def button_label(button, name=None):
    """A button as the game's screens show it: its glyph and name ("{x} Cross"), or the name alone."""
    name = name or BUTTON_NAMES.get(button, button)
    return f"{BUTTON_GLYPHS[button]} {name}" if button in BUTTON_GLYPHS else name
# Difficulty (design/launcher-overhaul.md, Tucker 2026-11-10; a choice of its own since #316): what
# each sets, at once. Custom sets nothing and shows the sliders. There is no "damage dealt": more
# enemy HP does the same without the player's numbers going down.
DIFFICULTIES = (
    ("Easy", {"enemy_hp_player_pct": 50, "taken_pct": 50, "exp_pct": 150, "aggro": 50}),
    ("Medium", {"enemy_hp_player_pct": 100, "taken_pct": 100, "exp_pct": 100, "aggro": 50}),
    ("Hard", {"enemy_hp_player_pct": 150, "taken_pct": 150, "exp_pct": 50, "aggro": 50}),
    ("Nightmare", {"enemy_hp_player_pct": 200, "taken_pct": 200, "exp_pct": 50, "aggro": 50}),
)
CUSTOM = "Custom"
LEVELS = tuple(n for n, _ in DIFFICULTIES) + (CUSTOM,)
# Max players (Tucker, 2026-11-19): who can be in the castle's room online at once. 2 by default;
# 3 and 4 (M17) are a choice, so a two-player castle plays as before.
MAX_PLAYERS = (2, 3, 4)
MAX_PLAYERS_HINT = "Online. With 3 or 4, anyone with the room code can drop in while you play."
DEFAULTS = {"difficulty": "Medium", "max_players": 2, **{s[0]: s[3] for s in SLIDERS}, **{t[0]: t[3] for t in TOGGLES},
            **{u[0]: u[3] for u in ULTIMATE}, "remap_map": {}}
# The settings screen's groups, in order: (heading, the rules under it)
GROUPS = (
    ("Balance", ("enemy_hp_player_pct", "taken_pct", "exp_pct", "aggro")),
    ("Sharing", ("shared_level", "shared_gold", "save_heals")),
    ("Falling and reviving", ("revive", "faerie_revive")),
    ("Staying together", ("boss_pull", "scene_pull", "map_teleport", "near_target")),
    ("Richter and Maria", ("growth", "alucard_stats", "relic_moves", "air_jumps", "dive_kick", "whip_aim", "subwpn_circle", "offhand", "familiars", "gear_effects")),
    ("Extras", ("bat_carry", "pvp", "remap")),
)


def toggle(rules, key):
    """Flips a setting. The directional whip needs Up + Square, so turning it on also puts sub-weapons
    on Up + Circle; they stay a setting of their own (Tucker, 2026-12-22)."""
    rules[key] = not rules[key]
    if key == "whip_aim" and rules[key]:
        rules["subwpn_circle"] = True


def difficulty(rules):
    """ "Easy", "Medium", "Hard", "Nightmare" or "Custom": the castle's choice."""
    return clean(rules)["difficulty"]


def set_difficulty(rules, name):
    """Chooses a difficulty: a preset sets its values; Custom keeps the ones there, to change by hand.
    (an unknown name: nothing)"""
    if name in LEVELS:
        rules["difficulty"] = name
        rules.update(dict(DIFFICULTIES).get(name, {}))


def next_difficulty(rules, step):
    """The difficulty one step up or down from the castle's, Custom last."""
    now = difficulty(rules)
    return LEVELS[max(0, min(len(LEVELS) - 1, LEVELS.index(now) + step))]


def _matching(values):
    """The preset these values are, else Custom (a castle from before the choice was stored)."""
    return next((name for name, sets in DIFFICULTIES if all(values.get(k) == v for k, v in sets.items())), CUSTOM)


def clean(stored):
    """Every rule, from what a castle (or a partner) has: anything missing or out of range takes
    its default, anything unknown goes."""
    stored = stored if isinstance(stored, dict) else {}
    out = dict(DEFAULTS)
    if "enemy_hp_player_pct" not in stored:  # from before #316: HP alone, else HP with a partner, halved
        old = stored.get("enemy_hp_solo_pct")
        if not isinstance(old, (int, float)) and isinstance(stored.get("enemy_hp_pct"), (int, float)):
            old = round(stored["enemy_hp_pct"] / 50) * 25
        stored = {**stored, "enemy_hp_player_pct": old} if isinstance(old, (int, float)) else stored
    for key, _, _, _, low, high, _ in SLIDERS:
        v = stored.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[key] = max(low, min(high, int(v)))
    level = stored.get("difficulty")
    out["difficulty"] = level if level in LEVELS else _matching(out)
    if stored.get("max_players") in MAX_PLAYERS:
        out["max_players"] = stored["max_players"]
    out.update(dict(DIFFICULTIES).get(out["difficulty"], {}))  # a preset's values are the preset's
    for t in TOGGLES:
        if isinstance(stored.get(t[0]), bool):
            out[t[0]] = stored[t[0]]
    for key, *_, choices, _ in ULTIMATE:
        if stored.get(key) in [c[0] for c in choices]:
            out[key] = stored[key]
    if "alucard_stats" not in stored and stored.get("growth") is False:
        out["alucard_stats"] = False  # a castle from before the split: growth was both
    remap = stored.get("remap_map")
    if isinstance(remap, dict):
        out["remap_map"] = {a: b for a, b in remap.items() if a in REMAP_BUTTONS and b in REMAP_BUTTONS and a != b}
    return out


def for_castle(castle, settings=None):
    """A castle's rules. One from before they were a castle's (D162) starts from the app's old
    global PvP, aggro and enemy health settings."""
    stored = castle.info.get("rules") if castle is not None else None
    if stored is None:
        return legacy(settings)
    return clean(stored)


def legacy(settings):
    settings = settings or {}
    out = {k: settings[k] for k in ("pvp", "aggro") if k in settings}
    if "enemy_hp" in settings:  # (HP with a partner)
        out["enemy_hp_pct"] = settings["enemy_hp"]
    return clean(out)


def encode(rules):
    """What the game gets: (the RULE_* / OPT_NO_* bits, exp, dealt, taken, enemy HP for one player,
    SOTN Ultimate's choices), the percentages 0 at their defaults. The game multiplies the enemy HP by its players (PLAYERS_HP)."""
    rules = clean(rules)
    off = 0
    for key, _, _, _, bit in TOGGLES:
        if bit and not rules[key]:
            off |= bit
    if rules["bat_carry"]:
        off |= RULE_BAT_CARRY
    if rules["save_heals"]:
        off |= RULE_SAVE_HEALS

    def pct(key):
        return 0 if rules[key] == DEFAULTS[key] else rules[key]
    # (the game also takes a "damage dealt" percentage: no rule sets it any more, so it's the default)
    return (off, pct("exp_pct"), 0, pct("taken_pct"), pct("enemy_hp_player_pct"), encode_ultimate(rules))


def encode_ultimate(rules):
    """SOTN Ultimate's choices for its game (the mailbox's ultimate word, CoopLink.ultimate): the
    bits of its choice byte the castle decides in the high byte, their values in the low one."""
    rules = clean(rules)
    bits = mask = 0
    for key, *_, choices, decides in ULTIMATE:
        bits |= dict((v, b) for v, _, b in choices)[rules[key]]
        mask |= decides
    return mask << 8 | bits


def next_choice(rules, key, step):
    """The next value of one of Ultimate's choices."""
    choices = [c[0] for c in next(u for u in ULTIMATE if u[0] == key)[4]]
    return choices[(choices.index(rules[key]) + (step or 1)) % len(choices)]


def choice_name(rules, key):
    return next(n for v, n, _ in next(u for u in ULTIMATE if u[0] == key)[4] if v == rules[key])


def remapped(pad, rules):
    """A pad ("circle+left", as gameview.Pads.mask gives) through the castle's button remap."""
    if not rules.get("remap") or not pad:
        return pad
    table = rules.get("remap_map") or {}
    return "+".join(sorted({table.get(b, b) for b in pad.split("+")}))


def next_target(rules, button):
    """The next choice for a button in the remap editor: its own, then each of the others."""
    now = rules["remap_map"].get(button, button)
    return REMAP_BUTTONS[(REMAP_BUTTONS.index(now) + 1) % len(REMAP_BUTTONS)]


def set_target(rules, button, target):
    """Maps a button (to itself: no entry)."""
    rules["remap_map"].pop(button, None)
    if target != button:
        rules["remap_map"][button] = target


def changed(rules):
    """The labels of what differs from the defaults, for a line in a lobby or the castle list."""
    rules = clean(rules)
    level = rules["difficulty"]
    out = [] if level == "Medium" else [f"{level} difficulty"]
    if rules["max_players"] != 2:
        out.append(f"Up to {rules['max_players']} players")
    if level == CUSTOM:
        out += [s[1] for s in SLIDERS if rules[s[0]] != s[3]]
    return out + [t[1] for t in TOGGLES if rules[t[0]] != t[3]]
