"""M8 and M8b scenarios (design/M8-maria-and-richter.md, design/M8b-character-balance.md): one
game on the co-op disc, playing as Richter or Maria in Alucard's castle. Each character test is
registered once per character: <name>_richter, <name>_maria (Maria needs the dev DXC disc)."""

import struct

from bots import walker
from coop_env import REPO
from emu import SYMBOLS
from link.adapter import HarnessAdapter
from link.mailbox import (BUSY, CHAR_ALUCARD, CHAR_MARIA, CHAR_RICHTER, CHAR_SAT_MARIA, CHAR_ULT_MARIA, CMD_ARRIVE, CMD_LOAD_SAVE, CMD_SAVE_NOW,
                          CHAR_BLOB_ADDR, IN_PLAY, OPT_SHORTCUTS, RULE_NO_GEAR_EFFECTS, Mailbox)
from module import COOP_DISC, maria_blob, symbols
from scenario import scenario
import savestates as route

# include/game.h: RelicIds, and g_Status's fields (relics[] is its first member)
SOUL_OF_BAT, FIRE_OF_BAT, ECHO_OF_BAT, SOUL_OF_WOLF = 0, 1, 2, 4
FORM_OF_MIST, POWER_OF_MIST, GRAVITY_BOOTS, LEAP_STONE = 7, 8, 12, 13
RELIC_ON = 3  # found + active
STATUS = SYMBOLS["g_Status"]
LEVEL, EXP = STATUS + (0x80097BE8 - 0x80097964), STATUS + (0x80097BEC - 0x80097964)
HP_MAX = STATUS + 0x240
RICHTER_OVERLAY = 0x8013C000
LIB = 0x02


def mailbox(run):
    return Mailbox(HarnessAdapter(run.emu), symbols()["g_CoopLink"])


def wait(run, cond, frames, what, p1=0):
    for _ in range(frames):
        if cond():
            return
        run.step(1, p1)
    run.expect(False, what)


def reload_as(run, mb, character):
    """A joint save and its load with this game's character set: how Continue switches it.
    Maria's blob goes into the 8MB RAM first, as the launcher's host does."""
    e = run.emu
    if character in (CHAR_MARIA, CHAR_ULT_MARIA, CHAR_SAT_MARIA, 5):  # 5: Ultimate Richter
        blob = maria_blob()
        run.expect(blob is not None, "Maria's blob builds (dev DXC disc)")
        e.write_bytes(CHAR_BLOB_ADDR, blob)
    mb.set_character(character)
    seq, p = mb.save_seq(), mb.self_presence()
    mb.command(CMD_SAVE_NOW, p.stage, 0, p.room_left, p.room_top)
    wait(run, lambda: mb.save_seq() != seq, 3000, "the save came")
    mb.put_save(mb.save_out())
    mb.command(CMD_LOAD_SAVE)
    wait(run, lambda: e.read("g_GameState") == route.GAME_NOW_LOADING, 600, "the load started")
    playing = lambda: (e.read("g_GameState") == route.GAME_PLAY and mb.self_presence().flags & IN_PLAY
                       and not mb.self_presence().flags & BUSY)
    wait(run, playing, 3000, "the load finished")
    run.step(30)


def rise(run, inputs):
    """How high (px) the player gets above the start while the inputs play, then lands."""
    e = run.emu
    y0, best = e.snapshot()["world_y"], 0
    for b in inputs:
        run.step(1, b)
        best = max(best, y0 - e.snapshot()["world_y"])
    run.step(60)
    return best


NAMES = {CHAR_RICHTER: "Richter", CHAR_MARIA: "Maria"}


def per_character(fn=None, only=None):
    """Registers fn(run, character) as <name>_richter and <name>_maria (only="richter": just that one)."""
    if fn is None:
        return lambda f: per_character(f, only)
    for ch, name in NAMES.items():
        if only and name.lower() != only:
            continue
        def one(run, ch=ch):
            return fn(run, ch)
        one.__name__ = f"{fn.__name__}_{name.lower()}"
        one.__doc__ = fn.__doc__
        scenario(start="entrance", disc=COOP_DISC)(one)
    return fn


@per_character
def in_the_castle(run, ch):
    """M8 §1: an Alucard save loads as Richter (our COOPRIC.BIN) or Maria (her blob), the world
    stays Alucard's, and back as Alucard."""
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, ch)
    run.expect(mb.self_presence().character == ch, f"the game reports {NAMES[ch]}",
               character=mb.self_presence().character)
    run.expect(e.read("g_PlayableCharacter") == 0, "the world still sees Alucard",
               g_PlayableCharacter=e.read("g_PlayableCharacter"))
    ours = REPO / "build/coop/ric/COOPRIC.BIN" if ch == CHAR_RICHTER else None
    if ours and ours.exists():
        run.expect(e.read_bytes(RICHTER_OVERLAY, 64) == ours.read_bytes()[:64],
                   "Richter's slot holds our Richter (COOPRIC.BIN)")
    if ch == CHAR_MARIA:
        ovl = maria_blob()[32:96]
        run.expect(e.read_bytes(RICHTER_OVERLAY, 64) == ovl, "Richter's slot holds Maria's overlay")
    s0 = e.snapshot()
    s = run.play(walker("left", attack_every=12), 300)
    run.expect((s["world_x"] < s0["world_x"] - 50 or s["room"] != s0["room"]) and s["hp"] > 0,
               f"{NAMES[ch]} walks and attacks in the castle", moved=s0["world_x"] - s["world_x"],
               room=s["room"])
    reload_as(run, mb, CHAR_ALUCARD)
    run.expect(mb.self_presence().character == CHAR_ALUCARD, "and loads back as Alucard",
               character=mb.self_presence().character)


@per_character
def relic_gates(run, ch):
    """M8b criteria 1 and 6: the high jump needs Gravity Boots; L2 does it only with the player's
    shortcuts on. (The other gates are the same check in our overlays: COOP_CAN.)"""
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, ch)
    start = e.save_state()
    high_jump = ["down"] * 3 + [""] * 2 + ["up"] * 2 + ["up+cross"] * 2 + [""] * 60
    l2 = ["l2"] * 2 + [""] * 60
    plain = rise(run, high_jump)
    e.load_state(start)
    e.write(STATUS, RELIC_ON, "<B", GRAVITY_BOOTS)
    boots = rise(run, high_jump)
    run.expect(plain < 60 < boots, "the high jump needs Gravity Boots", without=plain, with_boots=boots)
    e.load_state(start)
    e.write(STATUS, RELIC_ON, "<B", GRAVITY_BOOTS)
    off = rise(run, l2)
    e.load_state(start)
    e.write(STATUS, RELIC_ON, "<B", GRAVITY_BOOTS)
    mb.set_options(OPT_SHORTCUTS)
    run.step(2)
    on = rise(run, l2)
    run.expect(off < 20 and on > 150, "L2 high-jumps only with shortcuts on", off=off, on=on)


STATS_BASE, STATS_TOTAL = 0x80097BB8, 0x80097BD8  # g_Status.statsBase[4], statsTotal[4]: STR, CON, INT, LCK


@per_character
def level_up_stats(run, ch):
    """Issue 171: Maria's status page didn't change when she levelled up. Her stats grow with her
    level, and so do the totals the status page shows."""
    import struct
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, ch)
    base, total = (struct.unpack("<4i", e.read_bytes(a, 16)) for a in (STATS_BASE, STATS_TOTAL))
    e.write(EXP, 5000)
    run.step(30)
    base2, total2 = (struct.unpack("<4i", e.read_bytes(a, 16)) for a in (STATS_BASE, STATS_TOTAL))
    run.expect(all(b2 >= b for b, b2 in zip(base, base2)) and base2 != base, "her stats grow", was=base, now=base2)
    run.expect(all(t2 - t == b2 - b for t, t2, b, b2 in zip(total, total2, base, base2)),
               "and the totals (the status page's) by as much", was=total, now=total2)


@per_character
def hit_shows_its_number(run, ch):
    """Issue 171: a hit on Richter or Maria showed no number, as it does over Alucard. The HP it took
    rises from them (DRA's number entity, run by their own entity loop)."""
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, ch)
    run.step(60)
    hp = e.read(HP_NOW, "<i")
    e.write("g_Entities", 12, "<h", 0x3E)  # PLAYER.hitPoints, as hit detection leaves them
    e.write("g_Entities", 1, "<H", 0x44)   # PLAYER.hitParams: a plain hit
    seen = []
    for k in range(20):
        run.step(1)
        if k == 8:  # evidence: the number over them
            from coop_env import TOOLS
            (TOOLS["out"] / run.name).mkdir(parents=True, exist_ok=True)
            x, y = e.read("g_Entities", "<h", 2), e.read("g_Entities", "<h", 6)
            e.screenshot().crop((x - 48, y - 64, x + 48, y + 24)).resize((384, 352)).save(TOOLS["out"] / run.name / "number.png")
        for slot in range(0x38, 0x40):
            if e.read(e.entity(slot), "<H", 0x26) == 0xCF:
                seen.append((slot, e.read(e.entity(slot), "<H", 0x2C), e.read(e.entity(slot), "<h", 0x80)))
    lost = hp - e.read(HP_NOW, "<i")
    run.expect(lost > 0, "the hit hurts", lost=lost)
    run.expect(seen and max(st for _, st, _ in seen) > 0, "its number comes out, and runs", seen=seen[:3])
    run.expect(seen and seen[0][2] == lost, "showing the HP it took", number=seen[0][2] if seen else None, lost=lost)


@scenario(start="prologue", disc=COOP_DISC)
def hit_number_none_in_the_prologue(run):
    """Reports 20261214-225706 and 20261215-000648 (1.5.10, 1.5.11): a player who chose Richter had
    their game crash at his first hit in the Prologue. The Prologue runs retail Richter's code, whose
    entity loop has no entry for the hit number's id (0xCF): it jumped into its table's garbage
    (0x70001). There the hit shows no number, as retail's doesn't, and the game runs on."""
    e = run.emu
    e.write(0x80280020, 1, "<i")  # g_CoopCharacter (module/dra_hooks.ld) = PLAYER_RICHTER: the player chose him
    run.step(30)
    run.expect(e.read("g_StageId") == 0x1F, "in the Prologue", stage=e.read("g_StageId"))
    t0 = e.read("g_Timer", "<I")
    e.write("g_Entities", 12, "<h", 0x3E)  # PLAYER.hitPoints, as hit detection leaves them
    e.write("g_Entities", 1, "<H", 0x44)   # PLAYER.hitParams: a plain hit
    seen = []
    for _ in range(60):
        run.step(1)
        seen += [slot for slot in range(0x38, 0x40) if e.read(e.entity(slot), "<H", 0x26) == 0xCF]
    run.expect(not seen, "no hit number in the Prologue (retail Richter's loop can't run it)", slots=sorted(set(seen)))
    run.expect(e.read("g_Timer", "<I") - t0 >= 50, "the game runs on", timer=(t0, e.read("g_Timer", "<I")))


# Mist grates to step through: (where to arrive, the way in, the grate's x span). The Lesser Demon's
# bars (mist_step), and the Long Library's lower grate from issue 211's report (room 0, y 936).
GRATES = (((LIB, 0, 1100, 700), "left", (700, 760)), ((LIB, 0, 700, 936), "right", (762, 900)))
JUMPS = ((8, 30), (20, 45), (26, 50), (30, 70), (12, 33))  # jumps into the grate: ✕ held h of every n frames
# What the player pressed at the lower grate in the last 500 frames before issue 211's report
# (pad, frames): jumping and dashing into it, then trying to walk back.
REPORT_211 = (("", 1), ("right", 14), ("cross+right", 6), ("right", 45), ("cross+right", 21), ("cross+right+square", 11),
              ("cross+right", 3), ("right", 19), ("", 8), ("left", 9), ("", 1), ("cross+up", 1), ("cross+right", 8),
              ("right", 55), ("right+square", 12), ("right", 19), ("right+square", 7), ("right", 18), ("", 16),
              ("cross", 3), ("cross+right", 21), ("cross+l1+r1+right", 14), ("cross+right", 2), ("right", 16),
              ("cross+right", 26), ("cross+r1+right", 13), ("cross+right", 10), ("right", 25), ("cross+right", 25),
              ("right", 32), ("", 15), ("cross", 9), ("cross+left", 12), ("cross+l1+left", 3))


@per_character
def mist_step_never_stuck(run, ch):
    """Issue 211: Maria got stuck at a grate: unseen and deaf to the pad, for what looked like for
    good. Every way into a grate: they always end on one side of it, able to walk away soon after."""
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, ch)
    e.write(STATUS, RELIC_ON, "<B", FORM_OF_MIST)
    x = lambda: mb.self_presence().x
    for spot, way, span in GRATES:
        mb.command(CMD_ARRIVE, *spot)
        wait(run, lambda: (lambda p: p.stage == LIB and p.flags & IN_PLAY and not p.flags & BUSY)(
            mb.self_presence()), 900, "arrived in the Long Library")
        run.step(60)
        start = e.save_state()
        back = "right" if way == "left" else "left"

        def into(i, how):  # the inputs at frame i of going in
            return {"walk": way, "dash": f"{way}+r1" if i % 20 < 4 else way,
                    "dash_only": "r1" if i % 20 < 4 else "", "jump": f"{way}+cross" if i % 40 < 15 else way,
                    "attack": f"{way}+square" if i % 10 < 3 else way, "crouch": f"{way}+down" if i > 25 else way,
                    "mash": (way, f"{way}+l1", f"{way}+r1", f"{way}+square", f"{way}+cross", f"{way}+l1+r1")[i % 6],
                    "back_off": way if i < 38 else back,
                    **{f"jump_{h}_{n}": f"{way}+cross" if i % n < h else way for h, n in JUMPS}}[how]

        hows = ("walk", "dash", "dash_only", "jump", "attack", "crouch", "mash", "back_off") + tuple(
            f"jump_{h}_{n}" for h, n in JUMPS)
        for how in hows + (("report",) if way == "right" else ()):
            e.load_state(start)
            xs = []
            pads = ([way] * 120 + [p for p, n in REPORT_211 for _ in range(n)] if how == "report"
                    else [into(i, how) for i in range(400)])
            for pad in pads:
                route.heal(e)
                run.step(1, pad)
                xs.append(x())
            run.step(60)
            end, after = x(), e.save_state()
            moved = 0
            for go in ("left", "right"):  # (one way may be a wall)
                e.load_state(after)
                run.step(90, go)
                moved = max(moved, abs(x() - end))
            what = f"{way} at y {spot[3]}, {how}"
            run.expect(not span[0] <= end <= span[1], f"{what}: not left inside the grate", x=end, xs=xs[::40])
            run.expect(moved > 16, f"{what}: can walk away soon after", x=end, moved=moved, xs=xs[::40])


SPELLS_LEARNT, MP, MP_MAX = 0x80097B9C, 0x80097BB0, 0x80097BB4
SERVANT, FAM_ACTIVE_SWORD = 0x8006CBC4, 5  # g_Servant (include/game.h)


EQUIPMENT, ATTACK_HANDS, DEFENSE_EQUIP = 0x80097C00, 0x80097C1C, 0x80097C24
HP_NOW = STATUS + 0x23C
NO3, HALL_ROOM = 0x41, 72  # the castle entrance's zombie hall (room 14,40)
OFFHAND_ITEMS = ((19, "short sword"), (86, "sword"), (27, "two-handed sword"), (128, "club"),
                 (85, "fist"), (133, "throwing weapon"))
LEATHER_SHIELD, POTION, APPLE = 5, 159, 30
ATTACK_NOW = 0x80072F66  # g_Player.unk46: an attack of the player's own is under way


def enemies_hp(e):
    raw = e.read_bytes("g_Entities", 0xBC * 256)
    return {s: struct.unpack_from("<h", raw, s * 0xBC + 0x3E)[0] for s in range(64, 256)
            if struct.unpack_from("<H", raw, s * 0xBC + 0x26)[0]}


MENU_STR, ALUCARD_NAME = 0x800A8258, bytes.fromhex("212C3523213224FF")  # g_MenuStr; [0] is the status page's name


WEAPON_SELF, WEAPON_CLUT_OFS = 0x80710000, 0x7020  # module/link.h: CoopWeapon
WEAPON_PRG, FRAMES_OFS, PAL_SIZE = 0x8017A000, 0x40, 0x20
OFFHAND_PALS, BANK_PAL_Y = 0x2D0, 0x1F0  # module/offhand.c


SERVANT_LOADED = 0x80073064  # g_ServantLoaded
HOLY_SYMBOL, BAT_CARD, GHOST_CARD = 14, 18, 19
FAERIE_CARD, DEMON_CARD, SWORD_CARD = 0x14, 0x15, 0x16


POTION, HEALING_MAIL, ARMOR = 0x9F, 0x11, 0x80097C0C  # ITEM_POTION, ITEM_HEALING_MAIL; g_Status.equipment[ARMOR_SLOT]
HAND_COUNT = STATUS + 0x26  # g_Status.equipHandCount
HP_MAX = STATUS + 0x240


@per_character
def familiar_faerie_potion(run, ch):
    """Issue 200 (0.16.3): the faerie gave Richter potion after potion and none healed him: her potion
    sets g_Player.healKind, which only Alucard's code took. At a tenth of his HP, she uses one and
    it heals."""
    e, mb = run.emu, mailbox(run)
    e.write(STATUS, RELIC_ON, "<B", FAERIE_CARD)
    reload_as(run, mb, ch)
    run.step(300)
    e.write(HAND_COUNT + POTION, 5, "<B")
    hp_max = e.read(HP_MAX, "<i")
    low = max(1, hp_max // 10)
    e.write(HP_NOW, low, "<i")
    healed = None
    for t in range(2400):
        run.step(1)
        if e.read(HP_NOW, "<i") > low:
            healed = t
            break
    run.expect(e.read(HAND_COUNT + POTION, "<B") < 5, "the faerie uses a potion", potions=e.read(HAND_COUNT + POTION, "<B"))
    run.expect(healed is not None, "it heals", hp=e.read(HP_NOW, "<i"), low=low, hp_max=hp_max)


LIFE_APPLE, FREEZE = 0x92, 0x80097420  # ITEM_LIFE_APPLE; g_unkGraphicsStruct.unk28 (the faerie's freeze: 0xFFF)
ENGINE_STEP, ENGINE_NORMAL = 0x8003C9A4, 1  # g_GameEngineStep


@per_character(only="maria")
def familiar_faerie_life_apple(run, ch):
    """Report 20261202-135932 (1.4.11): Maria died with the faerie out and a Life Apple, and the game
    froze for good. The faerie's apple freezes the game (Engine_5, 0xFFF) until she's done, and DRA
    runs her through it only for Alucard. She's revived where she fell, the apple used, and play goes on."""
    e, mb = run.emu, mailbox(run)
    e.write(STATUS, RELIC_ON, "<B", FAERIE_CARD)
    reload_as(run, mb, ch)
    mb.command(CMD_ARRIVE, NO3, HALL_ROOM, 1300, 200)
    wait(run, lambda: (lambda p: p.room_id == HALL_ROOM and p.flags & IN_PLAY and not p.flags & BUSY)(
        mb.self_presence()), 900, "arrived in the zombie hall")
    run.step(300)  # (the faerie comes out)
    e.write(HAND_COUNT + LIFE_APPLE, 1, "<B")
    e.write(HP_NOW, 1, "<i")
    for way in ("left", "right") * 4:
        run.play(walker(way, attack_every=0), 400, until=lambda s: e.read(HP_NOW, "<i") <= 0)
    run.expect(e.read(HP_NOW, "<i") <= 0, "Maria walks into the zombies and dies")
    for _ in range(600):  # (the faerie takes 24 frames to notice)
        run.step(1)
        if e.read(HP_NOW, "<i") > 0:
            break
    state = dict(apples=e.read(HAND_COUNT + LIFE_APPLE, "<B"), hp=e.read(HP_NOW, "<i"),
                 engine=e.read(ENGINE_STEP, "<i"), freeze=hex(e.read(FREEZE, "<i")))
    run.expect(state["apples"] == 0, "the faerie uses the Life Apple", **state)
    run.expect(state["engine"] == ENGINE_NORMAL and state["freeze"] == "0x0", "the game isn't frozen", **state)
    run.expect(state["hp"] == e.read(HP_MAX, "<i"), "she's revived, at full HP", **state)
    x = mb.self_presence().x
    for i in range(120):
        route.heal(e)  # (the hall's zombies are still about)
        run.step(1, "right" if i % 60 < 50 else "left")
    run.expect(mb.self_presence().x != x, "and she can move", x=mb.self_presence().x, was=x)


@per_character(only="maria")
def healing_mail(run, ch):
    """Issue 202 (0.16.3): Healing Mail did nothing for Richter and Maria. Walking in it heals 1 HP
    every 128 frames, as it does Alucard; standing doesn't."""
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, ch)
    e.write(ARMOR, HEALING_MAIL, "<I")
    half = e.read(HP_MAX, "<i") // 2
    e.write(HP_NOW, half, "<i")
    run.step(600)
    run.expect(e.read(HP_NOW, "<i") == half, "standing: no healing", hp=e.read(HP_NOW, "<i"), was=half)
    for i in range(8):  # short legs: the timer starts over whenever they stop, as Alucard's does
        run.play(walker("left" if i % 2 else "right"), 75)
    run.expect(e.read(HP_NOW, "<i") >= half + 3, "walking: 1 HP every 128 frames", hp=e.read(HP_NOW, "<i"), was=half)
    mb.set_rules(off=RULE_NO_GEAR_EFFECTS)  # the castle's rule off: no healing
    e.write(HP_NOW, half, "<i")
    for i in range(8):
        run.play(walker("left" if i % 2 else "right"), 75)
    run.expect(e.read(HP_NOW, "<i") == half, "with gear effects off, walking doesn't heal", hp=e.read(HP_NOW, "<i"))


LIBRARY_CARD, BLOOD_CLOAK, CAPE, LIB = 0xA6, 0x36, 0x80097C10, 0x02  # items; equipment[CAPE_SLOT]; the Library
HEARTS = HP_NOW + 8  # g_Status.hearts


@per_character
def library_card(run, ch):
    """Issue 197 (0.16.3, 0.17.0): Richter and Maria couldn't use the Library Card. In a hand, ○
    takes them to the Library, and the card is used up."""
    e, mb = run.emu, mailbox(run)
    e.write(EQUIPMENT + 4, LIBRARY_CARD)
    reload_as(run, mb, ch)
    run.step(60)
    run.step(1, "circle")
    for _ in range(1200):
        run.step(1)
        if e.read("g_StageId") == LIB and mb.self_presence().flags & IN_PLAY:
            break
    run.expect(e.read("g_StageId") == LIB, "they're in the Library", stage=e.read("g_StageId"))
    run.expect(e.read(EQUIPMENT) != LIBRARY_CARD, "the card is used up", hand=e.read(EQUIPMENT))


@per_character(only="maria")
def blood_cloak(run, ch):
    """Issue 202 (0.16.3): Blood Cloak gave Richter and Maria no hearts when hit (Alucard's
    HandleDamage does it; their hits don't go through it). A hit gives as many hearts as it took."""
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, ch)
    got = {}
    for cloak in (False, True):
        e.write(CAPE, BLOOD_CLOAK if cloak else 0, "<I")
        run.step(120)
        e.write(HEARTS, 0, "<i")
        hp = e.read(HP_NOW, "<i")
        e.write("g_Entities", 20, "<h", 0x3E)  # PLAYER.hitPoints, as hit detection leaves them
        e.write("g_Entities", 1, "<H", 0x44)   # PLAYER.hitParams: a plain hit
        run.step(4)
        lost, hearts = hp - e.read(HP_NOW, "<i"), e.read(HEARTS, "<i")
        run.expect(lost > 0, f"{'with' if cloak else 'without'} the cloak, the hit hurts", lost=lost)
        got[cloak] = (hearts, lost)
        run.step(120)
    # (Maria's own code gives a few hearts for a hit too: the cloak's come on top)
    run.expect(got[True][0] - got[False][0] == got[True][1], "with it, as many more hearts as the hit took", got=got)
    mb.set_rules(off=RULE_NO_GEAR_EFFECTS)  # the castle's rule off: the cloak gives nothing
    e.write(HEARTS, 0, "<i")
    e.write("g_Entities", 20, "<h", 0x3E)
    e.write("g_Entities", 1, "<H", 0x44)
    run.step(4)
    run.expect(e.read(HEARTS, "<i") == got[False][0], "with gear effects off, no more hearts than without it",
               hearts=e.read(HEARTS, "<i"), without=got[False][0])


# Gear that changes a hit or a sub-weapon in Alucard's code (src/dra/5D5BC.c), for Richter and Maria (#202)
HEAD, ACC1, ACC2 = 0x80097C08, 0x80097C14, 0x80097C18  # g_Status.equipment[HEAD..ACCESSORY_2]
LCK_BASE = 0x80097BB8 + 12                             # g_Status.statsBase[STAT_LCK]
STAT_BUFFS = 0x80139828                                # g_StatBuffTimers ([0]: DEF)
BRILLIANT_MAIL, FURY_PLATE, BALLROOM_MASK, RUBY_CIRCLET, CAT_EYE = 0x14, 0x16, 0x1C, 0x27, 0x2B  # include/items.h
STAUROLITE, HEART_BROACH, TALISMAN = 0x3D, 0x4D, 0x53
FIRE, SOLID_FROM_BELOW = 0x8000, 0x80                  # ELEMENT_FIRE, EFFECT_SOLID_FROM_BELOW


def hit(run, params, points=0x3E):
    """A hit as hit detection leaves it on the player; returns the HP it took (negative: healed)."""
    e = run.emu
    hp = e.read(HP_NOW, "<i")
    e.write("g_Entities", points, "<h", 0x3E)  # PLAYER.hitPoints
    e.write("g_Entities", params, "<H", 0x44)  # PLAYER.hitParams: effects | damage kind
    run.step(4)
    taken = hp - e.read(HP_NOW, "<i")
    run.step(90)  # out of the hit, and its invincibility
    e.write(HP_NOW, hp, "<i")
    return taken


def throw_pad(ch):
    """The buttons that throw a sub-weapon, with every castle rule at its default."""
    return "up+circle" if ch == CHAR_RICHTER else "up+square"


def throw(run, subweapon, frames=60):
    """Throws a sub-weapon (↑ + □, Richter's ↑ + ○: #37); returns (hearts spent, the highest attack among the player's
    sub-weapon entities meanwhile)."""
    e = run.emu
    e.write(SUBWEAPON, subweapon)
    e.write(HEARTS, 50, "<i")
    run.step(2, throw_pad(mailbox(run).self_presence().character))
    top = 0
    for _ in range(frames):
        run.step(1)
        for slot in range(4, 64):
            if e.read("g_Entities", "<H", slot * 0xBC + 0x26):  # entityId
                top = max(top, e.read("g_Entities", "<h", slot * 0xBC + 0x40))  # attack
    return 50 - e.read(HEARTS, "<i"), top


STATS_BASE, STATS_TOTAL = 0x80097BB8, 0x80097BD8  # g_Status.statsBase / statsTotal: STR, CON, INT, LCK
STR, INT = 0, 2
GAS_CLOUD_RELIC = 9  # RELIC_GAS_CLOUD


@scenario(start="entrance", disc=COOP_DISC)
def maria_attack_scaling(run):
    """Issue 238 (Tucker: STR for her kicks, INT for her guardians). Under "Alucard's stats", her
    guardians' attack grows with INT and not STR; her slide kick's with STR and not INT. The turtle's
    crash poisons with Gas Cloud (it was never told it was the turtle's)."""
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, CHAR_MARIA)
    for r in (SOUL_OF_WOLF, GAS_CLOUD_RELIC):
        e.write(STATUS + r, RELIC_ON, "<B")
    run.step(30)
    start = e.save_state()

    def top_attack(stat, add, inputs, sub=None):
        e.load_state(start)
        if stat is not None:
            for base in (STATS_BASE, STATS_TOTAL):
                e.write(base + 4 * stat, e.read(base + 4 * stat, "<i") + add, "<i")
        if sub is not None:
            e.write(SUBWEAPON, sub)
            e.write(HEARTS, 50, "<i")
        top, poison, seen = 0, False, set()
        for b in inputs:
            run.step(1, b)
            for slot in range(4, 64):
                if e.read("g_Entities", "<H", slot * 0xBC + 0x26):
                    attack, element = e.read("g_Entities", "<h", slot * 0xBC + 0x40), e.read("g_Entities", "<H", slot * 0xBC + 0x42)
                    top = max(top, attack)
                    poison |= bool(attack and element & 0x80)  # attackElement: ELEMENT_POISON
                    seen.add((e.read("g_Entities", "<H", slot * 0xBC + 0x26), attack, element))
        top_attack.seen = (sorted(seen)[:12], 50 - e.read(HEARTS, "<i"))
        return top, poison

    guardian = ["up+square"] * 2 + [""] * 60
    kick = ["right"] * 20 + ["right+down"] * 4 + ["right+down+cross"] * 3 + ["down"] * 30
    g = {k: top_attack(st, 100, guardian, 1)[0] for k, st in (("plain", None), ("str", STR), ("int", INT))}
    run.expect(g["plain"] > 0 and g["int"] > g["plain"] and g["str"] == g["plain"],
               "a guardian (Cardinal) grows with INT, not STR", attack=g)
    k = {k: top_attack(st, 100, kick)[0] for k, st in (("plain", None), ("str", STR), ("int", INT))}
    run.expect(k["plain"] > 0 and k["str"] > k["plain"] and k["int"] == k["plain"],
               "her slide kick grows with STR, not INT", attack=k)
    e.load_state(start)
    e.write(STATUS + ECHO_OF_BAT, RELIC_ON, "<B")  # crashes, done where relic_gates_more does them
    mb.command(CMD_ARRIVE, NO3, HALL_ROOM, 1300, 200)
    wait(run, lambda: (lambda p: p.room_id == HALL_ROOM and p.flags & IN_PLAY and not p.flags & BUSY)(
        mb.self_presence()), 900, "arrived in the hall")
    run.step(90)
    start = e.save_state()
    _, poison = top_attack(None, 0, ["triangle"] + [""] * 150, 3)
    run.expect(poison, "with Gas Cloud, the turtle's crash poisons", seen=top_attack.seen[0])


ELEMENT_POISON, ELEMENTS_IMMUNE = 0x80, 0x80097C2C
HIT_POINTS, HIT_PARAMS, ENTITY_PALETTE = 0x3E, 0x44, 0x16


PLAYER_HUD_PRIM, PRIM_BUF, PRIM_SIZE, PRIM_TPAGE, ALUCARD_HUD_TPAGE = 0x80137970, 0x80086FEC, 0x34, 0x1A, 0x1F
SHORT_SWORD = 19
ALUCARD_RATE = 30  # damage_rate_alucard, measured


def damage_a_second(run, e, mb, ch, seconds=10, hand=None):
    """Issue 114: mashing the plain attack at an enemy held on it, in the hall: swing rate,
    hitboxes and the target's invincibility, all counted the same way. Returns (damage a second,
    the most in one hit)."""
    from scenarios_m12 import pin_target
    if hand is None:
        hand = 1 if ch else 0  # Richter's, Maria's: the second hand, so □ is their own
    e.write(EQUIPMENT + 4 * hand, SHORT_SWORD)
    reload_as(run, mb, ch)
    mb.command(CMD_ARRIVE, NO3, HALL_ROOM, 1300, 200)
    wait(run, lambda: (lambda p: p.room_id == HALL_ROOM and p.flags & IN_PLAY and not p.flags & BUSY)(
        mb.self_presence()), 900, "arrived in the hall")
    run.step(90)
    target = min(s for s, hp in enemies_hp(e).items() if 0 < hp < 32767)
    enemy, full = e.entity(target), 20000
    start = e.save_state()
    best, top = 0, 0
    for every in (8, 12, 16, 20, 24, 32):  # however fast this character can usefully press
        e.load_state(start)
        total = 0
        for i in range(seconds * 60):
            route.heal(e)
            x = e.read(e.entity(0), "<i") + (-1 if e.read(e.entity(0) + 0x14, "<H") else 1) * (14 << 16)
            e.write(enemy, x, "<i")
            e.write(enemy + 4, e.read(e.entity(0) + 4, "<i"), "<i")
            e.write(enemy + 0x3E, full, "<h")
            e.write(enemy + 0x40, 0, "<h")  # its own attack
            pin_target(e)  # a sword stabs higher than this room's enemies stand
            run.step(1, "square" if i % every < 2 else "")
            lost = full - e.read(enemy + 0x3E, "<h")
            total += lost
            top = max(top, lost)
        best = max(best, total / seconds)
    return best, top


@per_character(only="richter")
def damage_rate(run, ch):
    """Issue 114: what this character does a second."""
    e, mb = run.emu, mailbox(run)
    rate, top = damage_a_second(run, e, mb, ch)
    run.expect(ALUCARD_RATE * 0.7 < rate < ALUCARD_RATE * 1.3,
               f"{rate:.0f} damage a second, {top} a hit: near Alucard's {ALUCARD_RATE}")


SKILL_OF_WOLF = 6
HEARTS, SUBWEAPON = 0x80097BA8, 0x80097BFC  # g_Status (include/game.h)


def travel(run, inputs):
    """How far (px) the player gets along x while the inputs play, then settles."""
    e = run.emu
    x0, best = e.snapshot()["world_x"], 0
    for b in inputs:
        run.step(1, b)
        best = max(best, abs(e.snapshot()["world_x"] - x0))
    run.step(30)
    return best


NO1, TELESCOPE_ROOM, TELESCOPE_X, TELESCOPE_Y = 0x01, 24, 339, 160  # the Outer Wall's foot (layout: E_ID_28)


STR_TOTAL = 0x80097BD8  # g_Status.statsTotal[STAT_STR]


POWER_OF_WOLF = 5  # RELIC_POWER_OF_WOLF
PL_S_CROUCH, PL_S_JUMP, PL_S_SLIDE_KICK = 2, 4, 26  # src/ric/ric.h: his steps


@scenario(start="entrance", disc=COOP_DISC)
def richter_dive_kick(run):
    """#433: with Power of Wolf, Richter's ↓ + ✕ in a jump is Maria's dive kick (from any jump, not
    only after a double jump as hers): down at 6 px a frame and forward at 4.5, the jump's gravity, her
    hitbox under his feet, and his slide kick's pose turned a quarter clockwise. Not without the relic,
    not with the castle's rule off; it hurts an enemy and bounces him back up."""
    import struct
    from link.mailbox import RULE_NO_DIVE_KICK
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, CHAR_RICHTER)
    run.step(30)
    start = e.save_state()  # the entrance: no enemy near, no ceiling

    def state():
        raw = e.read_bytes("g_Entities", 0x30)
        step, step_s = struct.unpack_from("<HH", raw, 0x2C)
        return dict(step=step, step_s=step_s, vx=struct.unpack_from("<i", raw, 0x08)[0], vy=struct.unpack_from("<i", raw, 0x0C)[0],
                    turned=bool(raw[0x19] & 4), rotate=struct.unpack_from("<h", raw, 0x1E)[0])

    def top(pad):
        """To the jump's top, ✕ held (a full jump) or not (a hop)."""
        for _ in range(60):
            if state()["vy"] > -0x8000:
                break
            run.step(1, pad)

    def jump_and_press(air_jump=False, d="right", hop=False):
        """A running jump; with air_jump, ✕ near its top (his second jump, a hop with hop); then ↓ + ✕
        near that one's top: the press a dive takes."""
        hold = d if hop else "cross+" + d
        run.step(3, d)
        run.step(1, "cross+" + d)
        top("cross+" + d)
        if air_jump:  # ✕ alone: ↓ + ✕ in the air is the dive itself
            run.step(1, d)
            run.step(1, "cross+" + d)
            top(hold)
        run.step(1, d)
        run.step(1, "cross+down+" + d)

    def dive(relics, air_jump=False, off=0, frames=40):
        e.load_state(start)
        mb.set_rules(off=off)
        for r in relics:
            e.write(STATUS, RELIC_ON, "<B", r)
        run.step(2)
        jump_and_press(air_jump)
        seen = []
        for _ in range(frames):
            seen.append(state())
            run.step(1, "down+right")
        return seen

    def dived(seen):
        return [s for s in seen if s["step"] == PL_S_SLIDE_KICK]

    run.expect(not dived(dive((LEAP_STONE,))), "without Power of Wolf, no dive")
    run.expect(not dived(dive((LEAP_STONE, POWER_OF_WOLF), off=RULE_NO_DIVE_KICK)), "nor with the castle's rule off")
    run.expect(dived(dive((LEAP_STONE, POWER_OF_WOLF), air_jump=True, frames=4)), "after his second jump too")

    kicked = dive((POWER_OF_WOLF,))  # one jump, and no Leap Stone
    diving = dived(kicked)
    vys = [s["vy"] for s in diving]
    want = [min(6 * 65536 + 28 * 512 * i, 7 * 65536) for i in range(len(vys))]  # FIX(6), then + FIX(28/128) a frame, to FIX(7)
    run.expect(diving and all(s["step_s"] == 1 for s in diving) and vys == want,
               "after one jump he dives: down at 6, then the jump's gravity, as Maria", vy=[v / 65536 for v in vys])
    run.expect(diving and all(s["vx"] == 9 * 32768 for s in diving), "forward at 4.5 with a direction held",
               vx=[s["vx"] / 65536 for s in diving[:3]])
    run.expect(all(s["turned"] and s["rotate"] == 0x400 for s in diving), "his kick pose turned a quarter clockwise",
               first=diving[:1])
    after = kicked[len(kicked) - 1]
    run.expect(after["step"] == PL_S_CROUCH and not after["turned"] and after["rotate"] == 0,
               "he lands crouching, the right way up", last=after)

    # the hitbox, and the bounce: in the hall, the toughest zombie put on the kick while it dives (pin_target's way)
    e.load_state(start)
    mb.set_rules(off=0)
    mb.command(CMD_ARRIVE, NO3, HALL_ROOM, 700, 200)
    wait(run, lambda: (lambda p: p.room_id == HALL_ROOM and p.flags & IN_PLAY and not p.flags & BUSY)(
        mb.self_presence()), 900, "arrived in the hall")
    run.step(90)
    for r in (LEAP_STONE, POWER_OF_WOLF):
        e.write(STATUS, RELIC_ON, "<B", r)
    run.step(2)
    jump_and_press()
    run.step(1, "down")
    raw = e.read_bytes("g_Entities", 0xBC * 256)
    kick = next((s * 0xBC for s in range(4, 64) if struct.unpack_from("<H", raw, s * 0xBC + 0x26)[0]
                 and raw[s * 0xBC + 0x46] and struct.unpack_from("<H", raw, s * 0xBC + 0x3C)[0]), None)
    foes = [(struct.unpack_from("<h", raw, t * 0xBC + 0x3E)[0], t) for t in range(64, 256)
            if struct.unpack_from("<H", raw, t * 0xBC + 0x26)[0] and 0 < struct.unpack_from("<h", raw, t * 0xBC + 0x3E)[0] < 32767]
    run.expect(kick is not None and foes, "the kick has a live hitbox, and the hall has an enemy", foes=len(foes), now=state())
    box = struct.unpack_from("<hh", raw, kick + 0x10) + (raw[kick + 0x46], raw[kick + 0x47])
    run.expect(box == (9, 21, 4, 5), "Maria's hitbox: under his feet, 9 forward and 21 down, 8 by 10", box=box)
    t = max(foes)[1] * 0xBC
    hp0 = struct.unpack_from("<h", raw, t + 0x3E)[0]
    bounced, trail = None, []
    for i in range(20):
        raw = e.read_bytes("g_Entities", 0xBC * 256)
        offx, offy = struct.unpack_from("<hh", raw, kick + 0x10)
        facing = raw[kick + 0x14]
        kx, ky = struct.unpack_from("<h", raw, kick + 2)[0], struct.unpack_from("<h", raw, kick + 6)[0]
        tox, toy = struct.unpack_from("<hh", raw, t + 0x10)
        e.write("g_Entities", kx + (-offx if facing else offx) - tox, "<h", t + 2)
        e.write("g_Entities", ky + offy - toy, "<h", t + 6)
        e.write(0x80072F1C, 60, "<h")  # g_Player.timers[PL_T_INVINCIBLE]: the zombie on his feet mustn't hit him first
        run.step(1, "down")
        now = state()
        trail.append((now["step"], now["step_s"], now["vy"] >> 12, e.read(0x80072F64, "<H"), e.read("g_Entities", "<h", t + 0x3E)))
        if now["step"] == PL_S_JUMP and now["vy"] < 0:
            bounced = (i, now)
            break
    hp1 = e.read("g_Entities", "<h", t + 0x3E)
    run.expect(hp1 < hp0, "the kick hurts the enemy it meets", hp=(hp0, hp1))
    run.expect(bounced is not None and bounced[1]["vy"] == -(4 * 65536 + 16384) and not bounced[1]["turned"],
               "and bounces him back up at 4.25, the right way up", bounced=bounced, now=state(), trail=trail)
    from coop_env import TOOLS
    (TOOLS["out"] / run.name).mkdir(parents=True, exist_ok=True)
    e.screenshot().save(TOOLS["out"] / run.name / "bounce.png")


@scenario(start="entrance", disc=COOP_DISC)
def richter_backflips_turn(run):
    """#198 and #199: with Soul of Bat, Richter's chained backflips go the way the player holds,
    so he climbs toward a ledge on either side (the Gravity Boots' way in). From a standing jump
    and its backflip, more backflips holding right take him up and right, and holding left up and
    left, from either facing; with nothing held, each goes backwards, as ever."""
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, CHAR_RICHTER)
    mb.command(CMD_ARRIVE, NO3, HALL_ROOM, 700, 200)  # room to jump: the zombie hall
    wait(run, lambda: (lambda p: p.room_id == HALL_ROOM and p.flags & IN_PLAY and not p.flags & BUSY)(
        mb.self_presence()), 900, "arrived in the hall")
    run.step(90)
    for r in (LEAP_STONE, SOUL_OF_BAT):
        e.write(STATUS, RELIC_ON, "<B", r)
    start = e.save_state()
    got = {}
    for facing in ("left", "right"):
        for held in ("left", "right", ""):
            e.load_state(start)
            run.step(2, facing)
            run.step(10)
            x0, y0 = e.snapshot()["world_x"], e.snapshot()["world_y"]
            top = 0
            for i in range(30):  # a standing jump and its backflip, then again near the top of each
                hold = held if i >= 2 else ""
                run.step(2, "+".join(p for p in (hold, "cross") if p))
                run.step(2, hold)
                top = max(top, y0 - e.snapshot()["world_y"])
            got[f"{facing}/{held or '-'}"] = (e.snapshot()["world_x"] - x0, top)
            run.step(60)
    # #484: the Gravity Boots' extra jump mustn't take the chain's press (a plain jump ended the climb)
    e.load_state(start)
    e.write(STATUS, RELIC_ON, "<B", GRAVITY_BOOTS)
    run.step(12)
    y0, trail = e.snapshot()["world_y"], []
    for i in range(30):
        run.step(2, "cross")
        run.step(2)
        trail.append(y0 - e.snapshot()["world_y"])
    run.expect(min(trail[-8:]) > 120, "with the Gravity Boots too, the backflips keep climbing", rise=trail)
    for key, (dx, top) in got.items():
        facing, held = key.split("/")
        if held == "-":
            held, what = ("right" if facing == "left" else "left"), "nothing held: backwards, as ever"
        else:
            what = f"holding {held}: the backflips take him {held}"
        run.expect(top > 80 and (dx > 48 if held == "right" else dx < -48), f"facing {facing}, {what}, and up",
                   dx=dx, rise=top, all=got)


WHIP_STATE = 0x80072F66  # g_Player.unk46: his whip is out (1: a lash, 2: dangled); 0 when it's done


@scenario(start="entrance", disc=COOP_DISC)
def richter_air_jump_mid_whip(run):
    """#457 (reports 20261207-212831, 20261216-143659, 20261218-214206): "the whip turned red and
    flew around him, and I can't jump or attack". The Leap Stone's extra jump (D122) was taken in
    the middle of a lash in the air: it started a new jump with the lash's flag still up, so the
    whip stayed out for good and he could never attack again. As in his own game, he can't jump
    while lashing: after a lash in the air and a jump pressed during it, the whip ends and he
    lashes again."""
    e, mb = run.emu, mailbox(run)
    steps = lambda: struct.unpack_from("<HH", e.read_bytes("g_Entities", 4, 0x2C))
    reload_as(run, mb, CHAR_RICHTER)
    mb.command(CMD_ARRIVE, NO3, HALL_ROOM, 700, 200)
    wait(run, lambda: (lambda p: p.room_id == HALL_ROOM and p.flags & IN_PLAY and not p.flags & BUSY)(
        mb.self_presence()), 900, "arrived in the hall")
    run.step(90)
    e.write(STATUS, RELIC_ON, "<B", LEAP_STONE)
    run.step(2)
    run.step(2, "cross")
    run.step(6)
    run.step(2, "square")  # a lash in the air
    trail = []
    for i in range(12):  # and a jump pressed in it
        run.step(1, "cross" if i % 4 < 2 else "")
        trail.append((e.read(WHIP_STATE, "<H"), *steps()))
    for i in range(16):  # and another lash before he lands
        run.step(1, "square" if i % 4 < 2 else "")
        trail.append((e.read(WHIP_STATE, "<H"), *steps()))
    for i in range(150):  # (no zombie may hit him: a hit ends any attack)
        e.write(0x80072F1C, 60, "<h")  # g_Player.timers[PL_T_INVINCIBLE]
        run.step(1)
        trail.append((e.read(WHIP_STATE, "<H"), *steps()))
    trail = [(i, *t) for i, t in enumerate(trail) if i == 0 or trail[i - 1] != t]  # (frame, whip, step, step_s) changes
    run.expect(e.read(WHIP_STATE, "<H") == 0, "the whip is done once he's landed", whip=e.read(WHIP_STATE, "<H"),
               now=steps(), trail=trail)
    e.write(0x80072F1C, 60, "<h")
    run.step(2, "square")
    run.step(4)
    lashed = e.read(WHIP_STATE, "<H")
    run.step(90)
    run.expect(lashed == 1 and e.read(WHIP_STATE, "<H") == 0, "and he lashes again", lashed=lashed,
               after=e.read(WHIP_STATE, "<H"))


SHURIKEN = 133  # a thrown weapon (OFFHAND_ITEMS)


@per_character
def status_attack(run, ch):
    """#204: the status page's ATK. Beside □ it's their own attack (the whip's, the owl's: 20% or
    50% of it, plus STR) while the first hand holds nothing □ uses, else that hand's (a weapon in
    it is what □ swings); beside ○, the second hand's."""
    e, mb = run.emu, mailbox(run)
    start = e.save_state()
    own = 32 * 20 // 100 if ch == CHAR_RICHTER else 12 * 50 // 100  # coop_attack.h

    def hands(first, second=0):
        e.load_state(start)
        e.write(EQUIPMENT, first)
        e.write(EQUIPMENT + 4, second)
        reload_as(run, mb, ch)
        return e.read(ATTACK_HANDS, "<i"), e.read(ATTACK_HANDS + 4, "<i"), e.read(STR_TOTAL, "<i")

    square, circle, strength = hands(0)
    run.expect(square == own + strength, "empty hands: □ shows their own attack", square=square, str=strength)
    run.expect(circle == 0, "...and ○ shows nothing", circle=circle)
    s, c, _ = hands(LEATHER_SHIELD)
    run.expect(s < square, "a shield in the first hand: □ guards (#214), so it shows the shield's attack, not theirs",
               square=s, own=square)
    for item, what in ((OFFHAND_ITEMS[0][0], "a short sword"), (SHURIKEN, "a thrown weapon")):
        s, c, _ = hands(0, item)
        run.expect(s == square, f"{what} in the second hand: □ stays their own attack", square=s)
        run.expect(c > 0, f"...and ○ shows its attack", circle=c)
        s, c, _ = hands(item)
        run.expect(s > 0 and s != square, f"{what} in the first hand: □ shows its attack", square=s)
        run.expect(c == 0, "...and ○ nothing", circle=c)


def weapon_ids(e):
    """The weapon overlays' entities in slots 4-63: their ids (0xE0+: the first hand's, 0xF0+: the second's)."""
    import struct
    raw = e.read_bytes("g_Entities", 0xBC * 64)
    return {struct.unpack_from("<H", raw, s * 0xBC + 0x26)[0] for s in range(4, 64)} & set(range(0xE0, 0x100))


SHEET_COPIES = 0x80700000  # module/coop_api.h WEAPON_SHEET_ADDR: each hand's sheet (16 KB), kept in the 8MB


@per_character(only="maria")  # Richter's twin pruned (D249): the same hand code
def hands_like_alucard(run, ch):
    """As Alucard's: □ uses the first hand and ○ the second. With nothing in the first hand □ is
    their own attack (the whip, the owl); with a weapon there □ swings it and ↑+□ still throws the
    subweapon; a two-handed weapon is both buttons. Each swing draws from its own hand's sheet (one
    sheet's room in VRAM: the swinging hand's goes in)."""
    from scenarios_m12 import AXE, SUBWEAPON, HEARTS as HEARTS_NOW
    e, mb = run.emu, mailbox(run)
    start = e.save_state()
    sword, club, two_handed = OFFHAND_ITEMS[0][0], OFFHAND_ITEMS[3][0], OFFHAND_ITEMS[2][0]

    def holding(first, second):
        e.load_state(start)
        e.write(EQUIPMENT, first)
        e.write(EQUIPMENT + 4, second)
        e.write(SUBWEAPON, AXE, "<i")
        reload_as(run, mb, ch)
        run.step(120)  # the module loads the weapons; they land

    def own_attack():
        """Richter's whip (his attack flag), or Maria's owl (an entity: her attack sets no flag)."""
        if ch == CHAR_RICHTER:
            return bool(e.read(ATTACK_NOW, "<H"))
        raw = e.read_bytes("g_Entities", 0xBC * 64)
        return any(struct.unpack_from("<H", raw, s * 0xBC + 0x54)[0] == 0x8011 for s in range(4, 64))  # ANIMSET_WPN_OWL

    def press(pad):
        """What the press did over the next 30 frames: (weapon ids seen, their own attack ran, hearts spent)."""
        e.write(HEARTS_NOW, 99, "<i")
        run.step(2, pad)
        ids, own = set(), False
        for _ in range(30):
            run.step(1)
            ids |= weapon_ids(e)
            own |= own_attack()
        spent = e.read(HEARTS_NOW, "<i") < 99
        for _ in range(120):  # until everything's over
            if not weapon_ids(e) and not own_attack():
                break
            run.step(1)
        run.step(60)  # the swing's recovery outlasts its sprites: a press then is lost, as Alucard's
        return ids, own, spent

    def sheet_is(hand):
        import struct
        y = 0x180 if ch != CHAR_RICHTER else 0x100
        rows = e.vram_rect(0x240, y, 0x40, 0x80)
        return b"".join(struct.pack("<64H", *r) for r in rows) == e.read_bytes(SHEET_COPIES + hand * 0x4000, 0x4000)

    holding(0, sword)
    ids, own, _ = press("square")
    run.expect(own and not ids, "nothing in the first hand: □ is their own attack", ids=sorted(ids), own=own)
    ids, own, _ = press("circle")
    run.expect(ids and min(ids) >= 0xF0, "a sword in the second: ○ swings it", ids=sorted(ids))

    holding(sword, 0)
    ids, own, _ = press("square")
    run.expect(ids and max(ids) < 0xF0 and not own, "a sword in the first hand: □ swings it, not their attack",
               ids=sorted(ids), own=own)
    ids, own, spent = press("up+square")
    run.expect(spent and not ids, "...and ↑+□ still throws the subweapon", ids=sorted(ids), spent=spent)
    ids, own, _ = press("circle")
    run.expect(not ids and not own, "...and ○, with nothing in the second hand, does nothing", ids=sorted(ids))

    holding(sword, club)
    ids, _, _ = press("square")
    first = sheet_is(0)
    ids2, _, _ = press("circle")
    second = sheet_is(1)
    ids3, _, _ = press("square")
    run.expect(ids and max(ids) < 0xF0 and ids2 and min(ids2) >= 0xF0 and ids3 and max(ids3) < 0xF0,
               "a weapon in each hand: □ and ○ each swing their own", square=sorted(ids), circle=sorted(ids2))
    run.expect(first and second and sheet_is(0), "each swing draws from its hand's sheet",
               first=first, second=second)

    holding(two_handed, two_handed)  # as the menu equips one
    ids, own, _ = press("square")
    ids2, own2, _ = press("circle")
    run.expect(ids and ids2 and not own and not own2, "a two-handed sword: both buttons swing it, no whip or owl",
               square=sorted(ids), circle=sorted(ids2))


FGAME_GFX_ADDR, FGAME_PAL_ADDR = 0x80580000, 0x806C2000  # module/coop_api.h: CoopBoot's F_GAME.BIN
PICS = (0x380, 0x181, 0x20, 0x7F)  # the familiar list's pictures: F_GAME.BIN's strip 0x1A


@per_character(only="richter")
def familiar_list_pictures(run, ch):
    """#298 (1.1.1 playtest): the familiar list showed no pictures for Richter and Maria. Their
    games load F_GAME2.BIN, which has none, and their own colours in the pictures' palettes. Here
    the pictures' corner is blanked (as their own load leaves it); with the menu open it holds
    Alucard's pictures and palettes, and when it closes their VRAM is as it was."""
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, ch)
    x, y, w, h = PICS
    e.write_vram(x, y, [[0] * w for _ in range(h)])
    cluts = [e.read(SYMBOLS["g_ClutIds"] + (0x1D0 + k) * 2, "<H") for k in range(7)]
    pal = lambda: [e.vram_rect((c & 0x3F) << 4, c >> 6, 16, 1)[0] for c in cluts]
    before_pics, before_pal = e.vram_rect(x, y, w, h), pal()
    alu_pics = [struct.unpack_from(f"<{w}H", e.read_bytes(FGAME_GFX_ADDR + 0x1A * 0x2000 + r * w * 2, w * 2)) for r in range(h)]
    alu_pal = [struct.unpack_from("<16H", e.read_bytes(FGAME_PAL_ADDR + ((c >> 6) - 0xF0) * 0x200 + ((c & 0x3F) << 5), 32))
               for c in cluts]
    run.step(4, "start")
    run.step(90)
    run.expect(e.read("g_GameEngineStep") == 2, "the pause menu is open")
    run.expect([tuple(r) for r in e.vram_rect(x, y, w, h)] == [tuple(r) for r in alu_pics],
               "the familiars' pictures are Alucard's", blank_rows=sum(not any(r) for r in e.vram_rect(x, y, w, h)))
    run.expect([tuple(p) for p in pal()] == [tuple(p) for p in alu_pal], "...and their palettes")
    for _ in range(6):
        run.step(2, "triangle")
        run.step(30)
        if e.read("g_GameEngineStep") == 1:
            break
    run.step(10)
    run.expect(e.read("g_GameEngineStep") == 1, "the menu closed")
    run.expect(e.vram_rect(x, y, w, h) == before_pics and pal() == before_pal, "closed: their own VRAM is back")


ELEMENT_CURSE, CURSE_MARK, SFX_WRITE = 0x100, 0x80097BF8, 0x80139000  # D_80097BF8; g_sfxRingBufferWritePos


def _curse_hit(run, e, element=ELEMENT_CURSE):
    e.write(e.entity(0) + HIT_POINTS, 3, "<h")
    e.write(e.entity(0) + HIT_PARAMS, 2 | element, "<H")
    run.step(150)  # the hit reaction and invincibility


def _swing_sounds(run, e, presses=6):
    before = e.read(SFX_WRITE, "<h")
    for _ in range(presses):
        run.step(4, "square")
        run.step(30, "")
    return (e.read(SFX_WRITE, "<h") - before) & 0xFF


@per_character
def curse_stops_attacks(run, ch):
    """Issue 102: curse as Alucard has it. A curse hit keeps their attacks from coming out (□ swings
    nothing) for his time, and then they're back; immunity keeps it off."""
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, ch)
    e.write(HP_NOW, 200, "<i")
    start = e.save_state()
    free = _swing_sounds(run, e)
    run.expect(free > 0, "uncursed, □ swings (with its sound)", sounds=free)
    e.load_state(start)
    _curse_hit(run, e)
    cursed = _swing_sounds(run, e)
    run.expect(cursed * 4 < free and e.read(CURSE_MARK, "<I") & 1, "cursed: □ swings nothing", sounds=cursed, free=free, mark=e.read(CURSE_MARK, "<I"))
    run.step(0x400)
    back = _swing_sounds(run, e)
    # (a swing's sound a press at least: Richter's grunt comes with a swing at random, RicDoAttack)
    every = min(6, free)
    run.expect(back >= every, "it wears off: □ swings again", sounds=back, free=free)
    e.load_state(start)
    e.write(ELEMENTS_IMMUNE, ELEMENT_CURSE, "<H")
    _curse_hit(run, e)
    immune = _swing_sounds(run, e)
    run.expect(immune >= every and not e.read(CURSE_MARK, "<I") & 1, "immune: no curse", sounds=immune, free=free)


LEATHER_SHIELD = 5


def _guards(e):
    """Player-side entities (slots 16-63) that guard: hitbox state bit 4, as a held shield's."""
    raw = e.read_bytes(e.entity(0), 0xBC * 64)
    px = e.read(e.entity(0), "<h", 2)
    out = []
    for slot in range(16, 64):
        ent = raw[slot * 0xBC:(slot + 1) * 0xBC]
        if int.from_bytes(ent[0x26:0x28], "little") and int.from_bytes(ent[0x3C:0x3E], "little") & 4:  # hitboxState
            out.append((slot, int.from_bytes(ent[2:4], "little", signed=True) - px))
    return out


@per_character
def shield_guards(run, ch):
    """#214 (Tucker, 2026-11-19: Richter and Maria block with shields): a shield in the second hand,
    ○ held puts up its guard, as Alucard's does (its entity in front, guarding); let go, it's down,
    and they walk again."""
    e, mb = run.emu, mailbox(run)
    e.write(EQUIPMENT + 4, LEATHER_SHIELD)
    reload_as(run, mb, ch)
    run.step(120)
    run.expect(not _guards(e), "no guard to start")
    seen = []
    for _ in range(60):
        run.step(1, "circle")
        seen = seen or _guards(e)
    run.expect(seen, "○ held: the shield guards", guards=seen)
    from coop_env import TOOLS
    e.screenshot(str(TOOLS["out"] / f"shield_guard_{ch}.png"))
    run.step(30, "")
    run.expect(not _guards(e), "let go: no guard")
    x = e.snapshot()["x"]
    run.step(40, "right")
    run.expect(e.snapshot()["x"] != x, "and they walk again", x=x, now=e.snapshot()["x"])



@per_character
def damage_rate_first_hand(run, ch):
    """#310: a Short Sword in the first hand, swung with □: Richter and Maria within Alucard's rate
    (their swings ran their own time, and a press during one brought out the whip or owl too: 43
    damage a second for Richter, 36 for Maria, his 30)."""
    e, mb = run.emu, mailbox(run)
    rate, top = damage_a_second(run, e, mb, ch, hand=0)
    run.expect(ALUCARD_RATE * 0.7 < rate <= ALUCARD_RATE * 1.1,
               f"{rate:.0f} damage a second, {top} a hit: near Alucard's {ALUCARD_RATE}, not over")


ELEMENT_STONE = 0x200


@per_character
def stone_breaks_with_presses(run, ch):
    """Issue 102: stone as Alucard has it. A stone hit holds them still (walking does nothing),
    mashing buttons breaks it, and then they walk again; immunity keeps it off."""
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, ch)
    e.write(HP_NOW, 200, "<i")
    run.step(60)
    start = e.save_state()
    e.write(e.entity(0) + HIT_POINTS, 3, "<h")
    e.write(e.entity(0) + HIT_PARAMS, 2 | ELEMENT_STONE, "<H")
    run.step(150)
    x = e.snapshot()["x"]
    run.step(40, "right")  # (holding it is one press)
    run.expect(e.snapshot()["x"] == x, "stoned: walking does nothing", x=x, now=e.snapshot()["x"])
    for _ in range(12):
        run.step(2, "cross")
        run.step(2, "")
    x = e.snapshot()["x"]
    run.step(40, "right")
    run.expect(e.snapshot()["x"] != x, "mashing breaks it: they walk again", x=x, now=e.snapshot()["x"])
    e.load_state(start)
    e.write(ELEMENTS_IMMUNE, ELEMENT_STONE, "<H")
    _curse_hit(run, e, ELEMENT_STONE)
    x = e.snapshot()["x"]
    run.step(40, "right")
    run.expect(e.snapshot()["x"] != x, "immune: no stone", x=x, now=e.snapshot()["x"])


@per_character
def movement_stuck_fall_rescued(run, ch):
    """#336: Richter ended up inside the floor at a room's bottom, falling without moving, for good.
    Pushed into the floor there with a fall's speed, they're back on the floor within 2 seconds. And
    standing still (Alucard first, then them) never counts as a stuck fall: no arrival."""
    e, mb = run.emu, mailbox(run)

    def stands(who):
        busy, vy = 0, set()
        for i in range(240):
            run.step(1)
            busy += bool(mb.self_presence().flags & BUSY)
            vy.add(e.read(e.entity(0) + 0x0C, "<i"))
        run.expect(not busy, f"{who} standing still: no rescue", busy_frames=busy, velocity_y=sorted(vy)[:4])
    run.step(60)
    stands("Alucard")
    reload_as(run, mb, ch)
    run.step(60)
    stands(NAMES[ch])
    p = mb.self_presence()
    ground = (p.ground_x, p.ground_y)
    pl = e.entity(0)
    ys = []
    sunk = e.read(pl + 0x06, "<h") + 24  # posY.i.hi: 24 px into the floor (the report's was)
    for i in range(300):
        if i < 100:  # held in the floor, falling (as the report's state was)
            e.write(pl + 0x06, sunk, "<h")
            e.write(pl + 0x0C, 7 << 16, "<i")  # velocityY: falling
        run.step(1)
        ys.append(mb.self_presence().y)
    p = mb.self_presence()
    run.expect(max(ys[:80]) >= ground[1] + 20, "he was in the floor", ys=ys[::15])
    run.expect(abs(p.y - ground[1]) <= 16 and abs(p.x - ground[0]) <= 32, "back on the floor where he stood",
               now=(p.x, p.y), ground=ground, ys=ys[::15])



TOWER_EXIT, TO_SAVE = 0x16, 14  # the Royal Chapel's EntityTowerExit (src/st/dai/e_tower_exit.c), to the save room


@scenario(start="entrance", disc=COOP_DISC)
def movement_stuck_fall_chapel_save_room(run):
    """Report 20261208-210833 (1.5.9): by the Royal Chapel's save room the player fell through the floor,
    was put back in the chapel, and the room then reloaded every 15 frames, for good. The tall
    room (26,10)-(29,13) holds the save room's cell (29,13); an exit entity there shortens the room
    so walking right loads the save room. Without it (the report's state had none) the player walks
    into that cell, stands, then falls into nothing: the stuck-fall rescue put them back on the
    spot stood on in the save room's cell, where the room loads itself again and again. Now no
    spot in another room's cell is kept, and a room loading itself over and over is a bounce."""
    e, mb = run.emu, mailbox(run)
    run.step(30)
    mb.command(CMD_ARRIVE, 6, 136, 700, 903)
    wait(run, lambda: mb.self_presence().room_id == 136 and not mb.self_presence().flags & BUSY, 900,
         "in the chapel's tower, by the save room")
    run.step(60)
    gone = []
    for k in range(64, 256):
        a = e.entity(k)
        if e.read(a + 0x26, "<H") == TOWER_EXIT and e.read(a + 0x30, "<H") == TO_SAVE:
            e.write_bytes(a, bytes(0xBC))
            gone.append(k)
    run.expect(gone, "the exit to the save room is taken out, as in the report's state")
    run.step(240, "right")
    steps, xs = [], []
    for i in range(1500):
        run.step(1)
        steps.append(e.read("g_GameEngineStep"))
        xs.append(e.snapshot()["world_x"])
    normal = len(steps) - max((i for i, s in enumerate(steps) if s != 1), default=-1) - 1
    run.expect(normal >= 300, "back in play for good: the last 5 s without a room load", normal_frames=normal,
               steps=steps[-60::4], xs=xs[::100])
    spot = struct.unpack("<4H", e.read_bytes(symbols()["g_CoopSafeSpot"], 8))
    run.expect(spot[2] < 768 or spot[1] != 136, "the spot kept isn't in the save room's cell", spot=spot)


RELICS_AT = 0x80097964  # g_Status.relics


def shown_message(e):
    """The module's last message (message.c), as text."""
    from module import symbols
    raw = e.read_bytes(symbols()["g_CoopMessageText"], 64)
    return "".join(chr(b + 0x20) for b in raw[:raw.index(0xFF)]) if 0xFF in raw else ""


@scenario(start="entrance", disc=COOP_DISC)
def relic_move_news_maria(run):
    """#372 (Tucker: "when Maria finds Soul of Wolf, is there a message that says blade dash
    unlocked?"): with relics unlocking her moves (the default), a relic that unlocks one names it
    as it's found, and nothing is said for what she already had."""
    from link.mailbox import CHAR_MARIA
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, CHAR_MARIA)
    run.step(120)
    run.expect(shown_message(e) != "Blade dash unlocked", "nothing said before", shown=shown_message(e))
    e.write(RELICS_AT + SKILL_OF_WOLF, 1, "<B")  # found, as a relic orb or the partner's find does
    run.step(60)
    from coop_env import TOOLS
    e.screenshot(str(TOOLS["out"] / "relic_move_news_maria" / "blade-dash.png"))
    run.expect(shown_message(e) == "Blade dash unlocked", "Skill of Wolf: Blade dash unlocked", shown=shown_message(e))


HEARTS, SUBWEAPON_ID = 0x80097BA8, 0x80097BFC  # g_Status.hearts, .subWeapon
DAGGER = 1


def daggers_thrown(run, mb, character, frames=180, every=4, subweapon=DAGGER):
    """How many sub-weapons (a heart each) this character throws in `frames`, Up held and the
    throw's button tapped every `every`."""
    e = run.emu
    reload_as(run, mb, character)
    run.step(30)
    e.write(SUBWEAPON_ID, subweapon)
    e.write(HEARTS, 99, "<i")
    run.step(2)
    for i in range(frames):
        run.step(1, p1=throw_pad(character) if i % every == 0 else "up")
    run.step(60)
    return 99 - e.read(HEARTS, "<i")  # a dagger costs a heart, for each of them


@scenario(start="entrance", disc=COOP_DISC)
def subweapon_rate_richter(run):
    """#300: Co-op Richter throws sub-weapons about as fast as Alucard. Alucard throws on each tap
    without leaving his walk or jump, up to the sub-weapon's chain limit; Richter's throw held him for
    its whole animation (33 frames) before the next one: 5 daggers to Alucard's 9 in 3 s."""
    mb = mailbox(run)
    got = {"Alucard": daggers_thrown(run, mb, CHAR_ALUCARD), "Richter": daggers_thrown(run, mb, CHAR_RICHTER)}
    run.expect(got["Richter"] * 10 >= got["Alucard"] * 8, "Richter throws at least 80% as many daggers as Alucard", **got)


WHIP_LINKS = range(16, 24)  # g_Entities: the whip's 8 hitting links, from his hand to the tip
E_ARM = 31                  # the arm of his held whip and of an aimed lash
PLAYER_POSE = 0x50          # Entity.pose
WHIP_AIMS = ("up", "up+right", "right", "down+right", "down", "down+left", "left", "up+left")


def whip_line(e, base="g_Entities"):
    """The whip as it hits, his own or (base) a partner's body's: (from hand to tip in px: x, y; the body's and arm's frames; pose, whip state)."""
    raw = e.read_bytes(base, 0xBC * 32)
    at = lambda i: (struct.unpack_from("<i", raw, i * 0xBC)[0] / 65536, struct.unpack_from("<i", raw, i * 0xBC + 4)[0] / 65536)
    (x0, y0), (x1, y1) = at(WHIP_LINKS[0]), at(WHIP_LINKS[-1])
    frame = lambda i: struct.unpack_from("<H", raw, i * 0xBC + 0x56)[0] & 0x1FF
    return dict(x=x1 - x0, y=y1 - y0, body=frame(0), arm=frame(E_ARM) if struct.unpack_from("<H", raw, E_ARM * 0xBC + 0x26)[0] else 0,
                pose=struct.unpack_from("<H", raw, PLAYER_POSE)[0], whip=e.read(WHIP_STATE, "<H"),
                attack=struct.unpack_from("<h", raw, WHIP_LINKS[-1] * 0xBC + 0x40)[0])


def lash(run, pad, air=False, held=True, shots=None):
    """A lash with this direction (in a jump: near its top), to its end: (the line at its longest, every frame's)."""
    e = run.emu
    if air:
        run.step(2, "cross")
        run.step(14, "cross")
    run.step(2, "+".join(x for x in (pad, "square") if x))
    seen = []
    for i in range(40):
        run.step(1, pad if held else "")
        seen.append(whip_line(e))
        if shots and seen[-1]["pose"] == 6 and not any(s["pose"] == 6 for s in seen[:-1][-6:-5]):
            e.screenshot(str(shots))
        if seen[-1]["whip"] == 0:
            break
    out = [s for s in seen if s["pose"] == 6 and s["whip"] == 1]
    run.step(60)
    return (max(out, key=lambda s: s["x"] ** 2 + s["y"] ** 2) if out else None), seen


def points(line):
    """Which way a lash went: "up+right"..., or None if it's slack or between two."""
    if not line:
        return None
    reach = (line["x"] ** 2 + line["y"] ** 2) ** .5
    if reach < 30:
        return None
    x, y = line["x"] / reach, line["y"] / reach
    name = "+".join(n for n, on in (("up", y < -.38), ("down", y > .38), ("right", x > .38), ("left", x < -.38)) if on)
    return name if min(abs(abs(x) - k) for k in (0, .707, 1)) < .15 else None


@scenario(start="entrance", disc=COOP_DISC)
def richter_whip_aims(run):
    """#439: □ with a direction held lashes his whip that way, all 8 in the air, up, its diagonals and
    ahead on the ground (↓ + □ there is still the crouching lash), as far and as hard as his own lash
    ahead, with his held whip's body and arm. A direction let go before the chain flies still counts.
    With the castle's rule off, every lash is straight ahead."""
    from coop_env import TOOLS
    from link.mailbox import RULE_NO_WHIP_AIM
    e, mb = run.emu, mailbox(run)
    reload_as(run, mb, CHAR_RICHTER)
    e.write(SUBWEAPON, 1, "<i")  # a dagger and hearts: ↑ + □ whips all the same
    e.write(HEARTS, 50, "<i")
    run.step(30)
    start = e.save_state()
    pics = TOOLS["out"] / "richter_whip_aims"
    pics.mkdir(parents=True, exist_ok=True)

    def one(pad, air, off=0, held=True, shot=True):
        e.load_state(start)
        mb.set_rules(off=off)
        run.step(2)
        return lash(run, pad, air, held, pics / f"{'air' if air else 'ground'}-{pad or 'none'}.png" if shot and not off else None)

    ahead, frames = one("", False)
    reach = (ahead["x"] ** 2 + ahead["y"] ** 2) ** .5
    air = {d: one(d, True)[0] for d in WHIP_AIMS}
    run.expect(all(points(air[d]) == d for d in air), "in the air, all 8 directions", got={d: points(v) for d, v in air.items()}, lines=air)
    ground = {d: one(d, False)[0] for d in WHIP_AIMS if "down" not in d}
    run.expect(all(points(ground[d]) == d for d in ground), "on the ground, up, its diagonals and ahead",
               got={d: points(v) for d, v in ground.items()}, lines=ground)
    lines = [*air.values(), *ground.values()]
    far = [(s["x"] ** 2 + s["y"] ** 2) ** .5 if s else 0 for s in lines]
    run.expect(all(abs(f - reach) < 8 for f in far), "each reaches as far as his own lash", own=reach, reach=far)
    run.expect(ahead["attack"] > 0 and all(s and s["attack"] == ahead["attack"] for s in lines), "and hits as hard",
               own=ahead["attack"], got=[s and s["attack"] for s in lines])
    aimed = [v for d, v in [*air.items(), *ground.items()] if d not in ("left", "right")]
    run.expect(all(s and s["body"] in (0xD0, 0xD2) and s["arm"] for s in aimed), "with the held whip's body and arm",
               got=[s and (s["body"], s["arm"]) for s in aimed])
    down = one("down", False)
    run.expect(points(down[0]) in ("left", "right") and down[0]["body"] == 0x35, "↓ + □ on the ground is still the crouching lash",
               got=down[0])
    up, tap = one("up", False)[1], one("up", False, held=False)
    run.expect(points(tap[0]) == "up", "a tapped ↑ + □ goes up too", got=tap[0])
    run.expect(len(up) == len(frames), "and it takes as long as his own lash", own=len(frames), aimed=len(up))
    off = {d: points(one(d, True, off=RULE_NO_WHIP_AIM)[0]) for d in ("up+right", "down+left", "down")}
    run.expect(off["up+right"] == "right" and off["down+left"] == "left" and off["down"] in ("left", "right"),
               "with the castle's rule off, straight ahead", got=off)


@scenario(start="entrance", disc=COOP_DISC)
def richter_subweapon_button(run):
    """#37: with "Richter's sub-weapons on Up + Circle" on, ↑ + ○ throws and ↑ + □ whips (up); with it
    off, ↑ + □ throws as in his own game and ↑ + ○ doesn't, whatever the whip's own rule says. ↑ + □
    still throws while the first hand holds a sword, and ↑ + ○ with no sub-weapon is the second hand."""
    from link.mailbox import RULE_NO_SUBWPN_CIRCLE, RULE_NO_WHIP_AIM
    e, mb = run.emu, mailbox(run)
    sword = OFFHAND_ITEMS[0][0]
    fresh = e.save_state()

    def ready(first=0, second=0):
        e.load_state(fresh)
        e.write(EQUIPMENT, first)
        e.write(EQUIPMENT + 4, second)
        reload_as(run, mb, CHAR_RICHTER)
        run.step(120)
        return e.save_state()

    def press(start, pad, off=0, subweapon=1):
        e.load_state(start)
        mb.set_rules(off=off)
        e.write(SUBWEAPON, subweapon, "<i")
        e.write(HEARTS, 50, "<i")
        run.step(2)
        run.step(2, pad)
        swung, lines = False, []
        for _ in range(40):
            run.step(1, "up")
            swung |= bool(weapon_ids(e))
            lines.append(whip_line(e))
        out = [s for s in lines if s["pose"] == 6 and s["whip"] == 1]
        return dict(threw=50 - e.read(HEARTS, "<i"), whip=points(max(out, key=lambda s: s["x"] ** 2 + s["y"] ** 2)) if out else None, swung=swung)

    bare = ready()
    got = press(bare, "up+circle")
    run.expect(got["threw"] == 1 and not got["whip"], "↑ + ○ throws, once", got=got)
    got = press(bare, "up+square")
    run.expect(got == dict(threw=0, whip="up", swung=False), "↑ + □ whips up, no hearts spent", got=got)
    got = press(bare, "up+square", off=RULE_NO_SUBWPN_CIRCLE)
    run.expect(got["threw"] == 1 and not got["whip"], "off: ↑ + □ throws, as in his own game", got=got)
    got = press(bare, "up+circle", off=RULE_NO_SUBWPN_CIRCLE)
    run.expect(not got["threw"], "off: ↑ + ○ doesn't", got=got)
    got = press(bare, "up+square", off=RULE_NO_SUBWPN_CIRCLE, subweapon=0)
    run.expect(got["whip"] == "up", "off, with no sub-weapon: ↑ + □ whips up", got=got)
    got = press(bare, "up+circle", off=RULE_NO_WHIP_AIM)
    run.expect(got["threw"] == 1, "the directional whip off: ↑ + ○ still throws", got=got)
    got = press(bare, "up+square", off=RULE_NO_WHIP_AIM)
    run.expect(got["threw"] == 0 and got["whip"] in ("left", "right"), "...and ↑ + □ whips ahead", got=got)
    armed = ready(sword, sword)
    got = press(armed, "up+square")
    run.expect(got["threw"] == 1 and not got["swung"] and not got["whip"], "a sword in the first hand: ↑ + □ still throws", got=got)
    got = press(armed, "up+circle")
    run.expect(got["threw"] == 1 and not got["swung"], "...and ↑ + ○ throws, not the second hand's sword", got=got)
    got = press(armed, "up+circle", subweapon=0)
    run.expect(got["swung"], "with no sub-weapon, ↑ + ○ swings the second hand's sword", got=got)


@scenario(start="entrance", disc=COOP_DISC)
def richter_whip_aims_hit(run):
    """#439: an aimed lash hurts what's in its way: a zombie held 45 px above, up and to
    the right, or ahead of him loses HP, the same amount each way, once a lash. Ahead still
    reaches nothing above him."""
    e, mb = run.emu, mailbox(run)
    e.write(EQUIPMENT, 0)
    e.write(SUBWEAPON, 0, "<i")
    reload_as(run, mb, CHAR_RICHTER)
    mb.command(CMD_ARRIVE, NO3, HALL_ROOM, 1300, 200)
    wait(run, lambda: (lambda p: p.room_id == HALL_ROOM and p.flags & IN_PLAY and not p.flags & BUSY)(
        mb.self_presence()), 900, "arrived in the hall")
    run.step(90)
    run.step(4, "right")
    run.step(20)
    enemy, full = e.entity(min(s for s, hp in enemies_hp(e).items() if 0 < hp < 32767)), 20000
    start = e.save_state()
    spots = {"up": (12, -52), "up+right": (45, -40), "right": (55, -6)}

    def hurt(way, spot):
        e.load_state(start)
        lost = []
        for i in range(40):
            e.write(0x80072F1C, 60, "<h")  # g_Player.timers[PL_T_INVINCIBLE]
            for axis, d in enumerate(spots[spot]):
                e.write(enemy + 4 * axis, e.read(e.entity(0) + 4 * axis, "<i") + (d << 16), "<i")
            e.write(enemy + HIT_POINTS, full, "<h")
            e.write(enemy + 0x40, 0, "<h")  # its own attack
            run.step(1, f"{way}+square" if i < 2 else way if i < 12 else "")
            if full != e.read(enemy + HIT_POINTS, "<h"):
                lost.append(full - e.read(enemy + HIT_POINTS, "<h"))
        return lost

    got = {f"{way} at {spot}": hurt(way, spot) for way in spots for spot in spots}
    own = got["right at right"]
    run.expect(len(own) == 1 and all(got[f"{w} at {w}"] == own for w in spots), "each way hits what's there, as hard as ahead, once",
               got=got)
    run.expect(not got["right at up"] and not got["right at up+right"] and not got["up at right"],
               "his own lash ahead reaches neither above him, and the one up nothing ahead", got=got)
