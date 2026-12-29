"""Hanging onto Bat Alucard (design/bat-carry.md): a castle rule, in two real games."""

from link.mailbox import BUSY, CHAR_MARIA, CHAR_RICHTER, CHAR_ULT_MARIA, FLIP_BAT, FLIP_CARRIED, RULE_BAT_CARRY
from module import symbols
from session import session_scenario
from session_m15 import load_characters
from session_progress import arrive
from session_rules import rules
from session_shared import HALL, into_hall
from session_ultimate import ULT

SOUL_OF_BAT = 0x80097964  # g_Status.relics[0]
ACTIVE = 3
FLIGHT = 20
DOOR_Y = 124


def flips(g):
    return g.mailbox("self_presence").flip_x


def place(g):
    s = g.snapshot()
    return s["world_x"], s["world_y"]


def bat(run, g):
    """g turns into a bat and rises off the floor. Both have the relic, as in a real castle: one
    only g has is sent to the partner as a find (#356), mid-test."""
    for each in run.s.games:
        each.write(SOUL_OF_BAT + each.status_shift(), ACTIVE, "<B")
    run.step(5)
    pads = lambda pad: (pad, "") if g is run.s.a else ("", pad)
    run.step(4, p1=pads("r1"))
    run.step(40)
    run.step(FLIGHT, p1=pads("up"))
    run.expect(flips(g) & FLIP_BAT, "it's a bat, in flight", flip=flips(g))


def alongside(run, carrier, rider):
    """The rider stands under the bat, within reach."""
    p = carrier.mailbox("self_presence")
    x, y = place(carrier)
    for _ in range(2):
        rider_x = place(rider)[0]
        if abs(rider_x - x) <= 24:
            break
        arrive(run, rider, p.stage, p.room_id, x, p.ground_y)
        run.step(30)


def grab(run, carrier, rider):
    pad = lambda pad: ("", pad) if rider is run.s.b else (pad, "")
    run.step(3, p1=pad("up"))
    run.step(3)
    run.expect(flips(rider) & FLIP_CARRIED, "the rider hangs on", flip=flips(rider), bat=place(carrier),
               rider=place(rider))


def setup(run, swap=False):
    a, b = run.s.a, run.s.b
    load_characters(run)
    rules(run, RULE_BAT_CARRY)
    into_hall(run)
    run.expect(a.snapshot()["room"] == b.snapshot()["room"], "both in the hall")
    carrier, rider = (b, a) if swap else (a, b)
    bat(run, carrier)
    alongside(run, carrier, rider)


def carried_flight(run, swap=False, slack=40):
    a, b = run.s.a, run.s.b
    setup(run, swap)
    carrier, rider = (b, a) if swap else (a, b)
    grab(run, carrier, rider)
    worst, far = 0, 0
    x0 = place(rider)[0]
    for i in range(90):
        pad = "right+up" if i < 30 else "right"
        run.step(1, p1=("", pad) if swap else (pad, ""))
        cx, cy = place(carrier)
        rx, ry = place(rider)
        worst = max(worst, abs(cx - rx), abs(cy - ry))
        far = max(far, abs(rx - x0))
    run.expect(flips(rider) & FLIP_CARRIED, "still carried")
    run.expect(far >= 30, "the rider was carried across", far=far)
    run.expect(worst <= slack, "the rider stayed with the bat", worst=worst)


@session_scenario()
def bat_carry_alucard(run):
    """Two Alucards: B hangs on, and is carried."""
    carried_flight(run)


def carry_through_a_door(run):
    a, b = run.s.a, run.s.b
    setup(run)
    grab(run, a, b)
    for _ in range(1500):  # the hall's east door is at this height, above the stairs
        y = place(a)[1]
        run.step(1, p1=("right+up" if y > DOOR_Y else "right+down" if y < DOOR_Y - 8 else "right", ""))
        if a.snapshot()["room"] != b.snapshot()["room"] or a.snapshot()["room"] != HALL:
            break
    run.expect(a.snapshot()["room"] != HALL, "the bat left the hall", room=a.snapshot()["room"])
    for _ in range(400):
        run.step(1, p1=("right", ""))
        if a.snapshot()["room"] == b.snapshot()["room"] and not b.mailbox("self_presence").flags & BUSY:
            break
    run.step(60)
    run.expect(a.snapshot()["room"] == b.snapshot()["room"], "both players end up in the same room",
               a=a.snapshot()["room"], b=b.snapshot()["room"])


# What each game draws of the other (#262): the partner's copy, its entity 0 first.
BODY_X, BODY_Y, BODY_ANIM_SET = 2, 6, 0x54
ANIM_SET_BAT = 13


def body(g, field, fmt="<h"):
    return g.read(symbols()["g_CoopSpikeBody"] + field, fmt)


def both_have_the_bat(run):
    """As in a real castle: a relic found by one is given to both (progress.c)."""
    run.s.b.write(SOUL_OF_BAT + run.s.b.status_shift(), ACTIVE, "<B")


@session_scenario(characters=(0, CHAR_RICHTER))
def bat_carry_rider_hangs_in_the_bats_game(run):
    """In the bat's game, the carried Richter is drawn hanging under the bat, where his own game has
    him, not walking along the floor below it (zhika, 1.0.0)."""
    a, b = run.s.a, run.s.b
    both_have_the_bat(run)
    setup(run)
    grab(run, a, b)
    worst = 0
    for i in range(90):
        run.step(1, p1=("right+up" if i < 30 else "right", ""))
        p = a.mailbox("self_presence")
        seen = (body(a, BODY_X) + p.scroll_x, body(a, BODY_Y) + p.scroll_y)
        if i >= 10:
            worst = max(worst, abs(seen[0] - place(b)[0]), abs(seen[1] - place(b)[1]))
    run.expect(flips(b) & FLIP_CARRIED, "still carried")
    run.expect(worst <= 8, "the bat's game draws him where he hangs", worst=worst, seen=seen, rider=place(b))


@session_scenario(characters=(0, CHAR_RICHTER))
def bat_carry_through_a_door_still_a_bat(run):
    """Carried through a door, Richter's game still draws Alucard as a bat: the copy it makes of him
    in the new room starts on foot, and takes his form (zhika, 1.0.0: Alucard mid-jump, torn)."""
    a, b = run.s.a, run.s.b
    both_have_the_bat(run)
    carry_through_a_door(run)
    run.step(30, p1=("up", ""))
    run.expect(flips(a) & FLIP_BAT, "Alucard is still a bat", flip=flips(a))
    run.expect(body(b, BODY_ANIM_SET) == ANIM_SET_BAT, "Richter's game draws him as a bat",
               anim_set=body(b, BODY_ANIM_SET),
               forms=b.read(symbols()["g_CoopBodyForms"], "<I") if "g_CoopBodyForms" in symbols() else None)


# Maria hangs by her hands, in her high jump's pose without the owl (module/carry.c).
PLAYER_FRAME = 0x56
OWL_FRAMES = range(119, 124)
OWL_SHEETS = 0x8013C020 + 0x6F * 4  # SPRITESHEET_PTR: those frames' graphics, with the owl


def hangs(g):
    """Frames drawn hanging: (this game's Maria, a partner's)."""
    at = symbols()["g_CoopHangs"]
    return g.read(at, "<H"), g.read(at + 2, "<H")


def maria_hangs(run):
    """Both games draw a carried Maria hanging from the bat, facing its way. Only the drawing
    changes: once she drops off, she's drawn as before, and her high jump still has its owl."""
    a, b = run.s.a, run.s.b
    both_have_the_bat(run)
    setup(run)
    sheets = [b.read(OWL_SHEETS + 4 * i, "<I") for i in range(5)]
    run.expect(hangs(b)[0] == 0 and hangs(a)[1] == 0, "not hanging yet", a=hangs(a), b=hangs(b))
    grab(run, a, b)
    run.step(20, p1=("right+up", ""))
    for pad, left in (("right", 0), ("left", 1)):
        ha, hb = hangs(a)[1], hangs(b)[0]
        run.step(20, p1=(pad, ""))
        run.expect(hangs(a)[1] - ha == 20 and hangs(b)[0] - hb == 20, "hanging in both games, every frame",
                   pad=pad, bats_game=hangs(a)[1] - ha, hers=hangs(b)[0] - hb)
        run.expect(flips(b) & 1 == left, "she faces the bat's way", pad=pad, flip=flips(b))
    run.expect(b.read("g_Entities", "<H", PLAYER_FRAME) & 0x7FFF not in OWL_FRAMES, "only the drawing changed")
    run.step(3, p1=("", "cross"))
    run.step(5)
    run.expect(not flips(b) & FLIP_CARRIED, "she dropped off", flip=flips(b))
    ha, hb = hangs(a)[1], hangs(b)[0]
    run.step(20)
    run.expect((hangs(a)[1], hangs(b)[0]) == (ha, hb), "drawn as before in both games", a=hangs(a), b=hangs(b))
    run.expect([b.read(OWL_SHEETS + 4 * i, "<I") for i in range(5)] == sheets, "her high jump has its owl")


@session_scenario(characters=(0, CHAR_MARIA))
def bat_carry_maria_hangs_by_her_hands(run):
    """Co-op's Maria."""
    maria_hangs(run)


@session_scenario(discs=ULT, characters=(0, CHAR_ULT_MARIA), full=True)
def bat_carry_ultimate_maria_hangs(run):
    """SOTN Ultimate's PSP Maria, on its disc: the same art and frames, in her own program."""
    maria_hangs(run)


@session_scenario(characters=(0, CHAR_MARIA))
def bat_carry_maria_on_her_feet_near_the_floor(run):
    """The bat too low for her to hang: the floor holds her up, in her own pose, until it rises."""
    a, b = run.s.a, run.s.b
    both_have_the_bat(run)
    setup(run)
    grab(run, a, b)
    run.step(60, p1=("down", ""))
    ha, hb, gap = hangs(a)[1], hangs(b)[0], place(b)[1] - place(a)[1]
    run.step(10, p1=("down", ""))
    if flips(b) & FLIP_CARRIED:  # (landed, the bat lets go)
        run.expect((hangs(a)[1], hangs(b)[0]) == (ha, hb) or gap >= 12, "not hanging with the bat at her waist",
                   gap=gap, a=hangs(a)[1] - ha, b=hangs(b)[0] - hb)
    run.step(60, p1=("up", ""))
    run.expect(hangs(b)[0] > hb or not flips(b) & FLIP_CARRIED, "hanging again once it's up", b=hangs(b)[0] - hb)
