"""What the 0.14.0 playtest found in the castle's rooms: what a game's own player does in a shared
room, and doors. Each started as an F9 report."""

import struct

from session import session_scenario

from link.mailbox import CUTSCENE, FLIP_SKIP_VOTE, PAUSED

from coop_env import TOOLS
from link.mailbox import scene_speed
from session_m8 import reload_game
from session_progress import arrive

NO0 = 0
ENTITY_SIZE = 0xBC
OVERLAY_ROOMS = 16  # g_api.o.rooms
EAST_DOOR_ROOM, BEYOND_THE_DOOR = (45, 25), (60, 25)


def room_id(g, left, top):
    """The room's offset in the stage's room table (presence.room_id)."""
    rooms = g.read(g.addr("g_api") + OVERLAY_ROOMS)
    for at in range(0, 0x1000, 8):
        l, t, r, b = struct.unpack("4B", g.read_bytes(rooms + at, 4))
        if l == 0x40:
            break
        if (l, t) == (left, top):
            return at
    raise LookupError((left, top))


def walk(run, g, way, frames):
    pads = (way, "") if g is run.s.a else ("", way)
    run.step(frames, pads)


SCENE = str(TOOLS["out"].parent / "fixtures" / "debug-starts" / "Scene - Maria in the Alchemy Lab.state")


@session_scenario(starts=(SCENE, SCENE))
def scene_skips_once_both_players_ask(run):
    """Issue 107: Start skips a scene, but only when both players have pressed it."""
    a, b = run.s.a, run.s.b
    for t in range(1200):
        run.step(1, ("left", "left"))
        if a.mailbox("self_presence").flags & CUTSCENE and b.mailbox("self_presence").flags & CUTSCENE:
            break
    run.expect(a.mailbox("self_presence").flags & CUTSCENE, "the scene is on", t=t)
    run.step(120)
    run.step(2, ("start", ""))
    run.step(120)
    run.expect(a.mailbox("self_presence").flip_x & FLIP_SKIP_VOTE, "A asked to skip")
    run.expect(not b.mailbox("self_presence").flip_x & FLIP_SKIP_VOTE, "B hasn't")
    run.expect(scene_speed([a.mailbox("self_presence"), b.mailbox("self_presence")], False) == 1,
               "one vote doesn't speed it up")
    run.step(2, ("", "start"))
    run.step(30)
    votes = [g.mailbox("self_presence") for g in (a, b)]
    run.expect(scene_speed(votes, False) > 1, "two votes do", votes=[v.flip_x for v in votes])
    import dataclasses
    from link.mailbox import online_scene_speed
    elsewhere = dataclasses.replace(votes[1], flags=votes[1].flags & ~CUTSCENE, flip_x=0)
    run.expect(online_scene_speed(votes[0], elsewhere) > 1 and online_scene_speed(votes[0], None) > 1,
               "online, A's own vote skips when B is in no scene (1.4.0: B in the castle, A in the Prologue)")
    run.expect(online_scene_speed(dataclasses.replace(votes[0], flip_x=0), elsewhere) == 1, "but not without A's vote")
    run.step(2)


ICON_AREA = (0x280, 0x180, 32, 32), (0, 0xFD, 256, 2)  # VRAM: the pickup icons' tiles, their palettes


def icons(g):
    return [g.vram_rect(*area) for area in ICON_AREA]


EQUIPMENT = 0x80097C00            # g_Status.equipment: the hands
WEAPON_PRG = (0x8017A000, 0x8017D000)
LAB = str(TOOLS["out"].parent / "fixtures" / "debug-starts" / "Alchemy Laboratory.state")


BODY_COUNT = 0x80097A33  # g_Status.equipBodyCount: armour in the bag
BODY_ORDER = 0x80097B36  # g_Status.equipBodyOrder: the order the menu lists it in
PLATINUM_MAIL, HEALING_MAIL_ID, ARMOR_SLOT = 0x08, 0x11, 0x80097C0C


@session_scenario(starts=(LAB, LAB), characters=(1, 0))
def unpause_after_changing_armour_richter_and_alucard(run):
    """Issue 194 (0.16.3): paused as Richter after a load, swapped Healing Mail for Platinum Mail in
    the equipment menu, and the game hung on unpausing. Through the real menu: Equip, Body, the
    Platinum Mail (put next to Unequip in the list), then back out and unpause."""
    import os
    a = run.s.a
    out = os.environ.get("COOP_SHOTS")
    run.step(30)
    run.expect(reload_game(run, a), "Continue's load brings this game's player in")
    a.write(ARMOR_SLOT, HEALING_MAIL_ID, "<I")
    a.write(BODY_COUNT + PLATINUM_MAIL, 1, "<B")
    order = list(a.read_bytes(BODY_ORDER, 90))  # the list's order: the Platinum Mail second, beside Unequip
    at = order.index(PLATINUM_MAIL)
    order[1], order[at] = order[at], order[1]
    a.write_bytes(BODY_ORDER, bytes(order))
    run.step(60)
    for k, (button, frames, gap) in enumerate((("start", 7, 60), ("cross", 6, 40), ("down", 4, 12), ("down", 4, 12),
                                               ("down", 4, 12), ("cross", 6, 30), ("right", 4, 12), ("cross", 6, 30),
                                               ("triangle", 6, 30), ("triangle", 6, 30), ("triangle", 6, 60))):
        run.step(frames, (button, ""))
        run.step(gap)
        if out:
            a.screenshot().save(f"{out}/{k:02d}-{button}.png")
    run.expect(a.read(ARMOR_SLOT, "<I") == PLATINUM_MAIL, "the menu put the Platinum Mail on",
               armour=hex(a.read(ARMOR_SLOT, "<I")))
    beat, frame = a.mailbox("heartbeat"), a.mailbox("self_presence").frame
    run.step(300)
    p = a.mailbox("self_presence")
    run.expect(a.mailbox("heartbeat") != beat, "the main loop runs after unpausing", beat=(beat, a.mailbox("heartbeat")))
    run.expect(p.frame != frame and not p.flags & PAUSED, "the game's timer runs after unpausing",
               frame=(frame, p.frame), flags=p.flags)


ELEVATOR_ID = 0x47  # NZ0's EntityElevator (src/st/nz0/e_elevator.c)
NZ0 = 0x0C


def _elevator(g):
    """(slot, its y in the room) of the Alchemy Lab's elevator in g, or None."""
    sy = g.read("g_Tilemap", "<h", 0xE)
    for slot in range(64, 256):
        if g.read("g_Entities", "<H", slot * ENTITY_SIZE + 0x26) == ELEVATOR_ID:
            return slot, g.read("g_Entities", "<h", slot * ENTITY_SIZE + 6) + sy
    return None


def _ride(run, rider, way, frames=600):
    """rider presses `way` in the elevator; [(elevator y, rider's y in the room)] each 30 frames."""
    pads = lambda pad: (pad, "") if rider is run.s.a else ("", pad)
    out = []
    run.step(10, pads(way))
    for t in range(frames):
        run.step(1)
        if t % 30 == 0:
            e = _elevator(rider)
            out.append((e and e[1], rider.snapshot()["world_y"]))
    return out


@session_scenario(starts=("nz0", "nz0"), characters=(1, 0))
def shared_room_elevator_richter_and_alucard(run):
    """#297 (1.1.1 playtest: "Richter and Maria have trouble on the elevator"): the Alchemy Lab's
    elevator reads Up and Down from the player in it. With both in it, it read only its own game's
    player (the room's authority): the other could never send it. Here Richter (A) rides it up
    alone, then Alucard (B, the guest) joins him and sends it down: it goes, with both aboard."""
    from session_progress import arrive
    a, b = run.s.a, run.s.b
    run.step(60)
    room = room_id(a, 17, 28)
    arrive(run, a, NZ0, room, 144, 560)
    run.step(60)
    ride = _ride(run, a, "up")
    run.expect(ride[-1][0] < ride[0][0] - 300 and abs((ride[-1][1] - ride[-1][0]) - (ride[0][1] - ride[0][0])) <= 2,
               "Richter sends it up and rides it", ride=ride[::5])
    arrive(run, b, NZ0, room, 144, 100)
    run.step(120)
    roles = [g.mailbox("self_presence").role for g in (a, b)]
    run.expect(roles == [1, 2] and b.mailbox("self_presence").stand_slot, "both in it: Alucard the guest, standing on it",
               roles=roles, stand=b.mailbox("self_presence").stand_slot)
    ride = _ride(run, b, "down")
    top = ride[0][0]
    run.expect(ride[-1][0] > top + 300, "the guest sends it down", ride=ride[::5])
    for g in (a, b):  # each stands on its own game's elevator, where it stopped
        y, cage = g.snapshot()["world_y"], _elevator(g)[1]
        run.expect(abs(y - (cage + 39)) <= 3, f"{g.name} rode it down", y=y, elevator=cage)


@session_scenario(starts=("nz0", "nz0"), characters=(0, 1))
def shared_room_lift_on_lag_alucard_and_richter(run):
    """#292 (1.1.1 playtest: "Desync affects gameplay, Richter can Moon Jump"): on the playtest's
    network, a guest standing on a rising lift (the Alchemy Lab's elevator, sent up by the
    authority) fell through it when a late snapshot moved it several frames' worth at once.
    Richter (the guest) rides it all the way up, standing on it every frame."""
    from session_progress import arrive
    a, b = run.s.a, run.s.b
    run.step(60)
    room = room_id(a, 17, 28)
    arrive(run, a, NZ0, room, 144, 560)
    arrive(run, b, NZ0, room, 144, 560)
    run.s.set_net("playtest")
    run.step(120)
    roles = [g.mailbox("self_presence").role for g in (a, b)]
    run.expect(roles == [1, 2], "Alucard runs the room, Richter is the guest", roles=roles)
    start = _elevator(b)[1]
    run.step(10, ("up", ""))
    gaps = []
    for t in range(700):
        run.step(1)
        gaps.append(b.snapshot()["world_y"] - _elevator(b)[1])
    run.expect(_elevator(b)[1] < start - 400, "the elevator went up", start=start, now=_elevator(b)[1])
    run.expect(max(gaps) - min(gaps) <= 3, "Richter stood on it all the way", gaps=sorted(set(gaps))[:8])


@session_scenario(starts=("entrance", "entrance"), characters=(1, 0))
def partner_body_faces_the_partners_way_richter_and_alucard(run):
    """#274: a body made facing the other way kept it until the partner pressed left or right, so a
    sub-weapon thrown with no direction flew backwards on the other screen. Richter (A) turns left
    and stands; in Alucard's game (B) his body is turned the wrong way: it faces left again within
    a few frames, as A does."""
    from session_three import body
    a, b = run.s.a, run.s.b
    run.step(120)
    run.step(20, ("left", ""))
    run.step(60)
    run.expect(a.read(a.entity(0), "<H", 0x14) == 1, "Richter faces left")
    b.write(body(b, 0), 0, "<H", 0x14)  # B's copy of him, made facing right
    run.step(10)
    run.expect(b.read(body(b, 0), "<H", 0x14) == 1, "his body in Alucard's game faces left again",
               facing=b.read(body(b, 0), "<H", 0x14))


SKY = (30, 20, 200, 90)  # the entrance's sky, where the lightning strikes (screen pixels)


def _sky(g):
    from PIL import ImageStat
    img = g.screenshot()
    w = img.size[0] / 256  # (widescreen or not: the sky is in the left part)
    box = tuple(int(v * (w if i % 2 == 0 else img.size[1] / 240)) for i, v in enumerate(SKY))
    return img.crop(box), ImageStat.Stat(img.crop(box).convert("L")).mean[0]


def _lightning_looks_the_same(run):
    """#320: in a guest's game the authority's lightning drew as a pale grey rectangle. In the frames
    where the authority's sky is lit, the guest's sky is lit the same, within a few frames (the
    guest runs the room a link's delay behind)."""
    a, b = run.s.a, run.s.b
    run.step(240)
    la, lb = [], []
    for k in range(1200):
        run.step(1)
        sa, ma = _sky(a)
        sb, mb = _sky(b)
        la.append(ma)
        lb.append(mb)
    calm = min(la)
    lag = 6
    strikes = [k for k in range(lag, len(la) - lag) if la[k] > calm + 12]
    worst = max((min(abs(la[k] - lb[j]) for j in range(k - lag, k + lag + 1)) for k in strikes), default=0)
    run.expect(strikes, "lightning struck while we watched", calm=calm)
    run.expect(worst < 6, "the guest's sky looks like the authority's in a strike", worst=round(worst, 1),
               strikes=len(strikes))


@session_scenario(starts=("entrance", "entrance"), characters=(0, 1))
def shared_room_lightning_alucard_and_richter(run):
    _lightning_looks_the_same(run)


NO3, RELIC_ROOM, RELIC_SPOT = 0x41, 120, (215, 135)  # the entrance's Cube of Zoe, on its pedestal


def _icon_tiles(g):
    """Each of the 32 pickup icon slots' pixels and its 16 colours."""
    pix, pal = g.vram_rect(0x280, 0x180, 32, 64), g.vram_rect(0, 0xFD, 256, 2)
    return [(tuple(tuple(pix[(i // 8) * 16 + r][(i & 7) * 4:(i & 7) * 4 + 4]) for r in range(16)),
             tuple(pal[i // 16][(i % 16) * 16:(i % 16) * 16 + 16])) for i in range(32)]


@session_scenario()
def pickup_icon_kept_after_menu(run):
    """#354 (1.4.1): after a save's load, closing a menu put back every icon slot from the guest's
    own record, and a pickup the authority's icon drew showed DRA's "NOW MAKING" placeholder (or a
    stale sword on a relic). Both load a save by the Cube of Zoe, then B, the guest, opens and
    closes the menu: the icons A sent are still in B's slots. (Failed on 1.4.1's module.)"""
    a, b = run.s.a, run.s.b
    arrive(run, a, NO3, RELIC_ROOM, *RELIC_SPOT)
    arrive(run, b, NO3, RELIC_ROOM, *RELIC_SPOT)
    for g in (a, b):  # both reports came after loading a save: its screen overwrites the icon slots
        run.expect(reload_game(run, g), f"{'AB'[g is b]} loads a save here")
    run.step(60)  # on A's ledge: beside it B falls, and a camera 60 px lower doesn't share (#355)
    for _ in range(240):
        run.step(1)
        if b.mailbox("self_presence").role == 2:
            break
    run.step(120)  # the authority sends its icons again, one a frame
    ta, tb = _icon_tiles(a), _icon_tiles(b)
    held = struct.unpack("<32H", a.read_bytes(0x80137478, 64))  # DRA's D_80137478: the icon A put in each slot
    sent = [i for i in range(32) if ta[i] == tb[i] and held[i]]
    run.expect(sent, "B's icon slots got A's icons", slots=sent)
    seen = []
    for button, frames, gap in (("start", 7, 90), ("triangle", 6, 150)):  # in, and out (the rest would act in play)
        run.step(frames, ("", button))
        run.step(gap)
        seen.append((button, b.mailbox("self_presence").flags & PAUSED, b.read("g_GameState")))
    run.expect(seen[0][1], "B's menu opened", seen=seen)
    run.expect(not b.mailbox("self_presence").flags & PAUSED, "B's menu is closed", flags=b.mailbox("self_presence").flags)
    tb = _icon_tiles(b)
    lost = [i for i in sent if tb[i] != ta[i]]
    run.expect(b.mailbox("self_presence").role == 2, "B is A's guest again", a=str(a.mailbox("self_presence"))[:400],
               b=str(b.mailbox("self_presence"))[:400])
    run.expect(not lost, "after B's menu, B's slots still hold A's icons", lost=lost, sent=sent,
               how=[("pixels" if tb[i][0] != ta[i][0] else "") + ("palette" if tb[i][1] != ta[i][1] else "") for i in lost],
               held=[held[i] for i in lost], b_held=[b.read(0x80137478 + 2 * i, "<H") for i in lost])


@session_scenario(starts=("nz0", "nz0"))
def movement_stuck_fall_rescued_onto_floor_not_a_lift(run):
    """#364 (1.4.2 report 20261122-233011): revived onto the partner's lift, the player fell down the
    empty shaft, and the stuck-fall rescue put them back where the lift had been, again and again.
    A lands on the Lab's lift: that's never the rescue spot (the floor it last stood on stays it,
    in the room before). A stuck fall then puts A back on that floor, standing."""
    from module import symbols
    from session_progress import arrive
    a = run.s.a
    run.step(60)
    spot = lambda: struct.unpack("<4H", a.read_bytes(symbols()["g_CoopSafeSpot"], 8))
    before = spot()
    run.expect(before[1] != 0 or before[3] != 0, "A has a rescue spot on the floor", spot=before)
    room = room_id(a, 17, 28)
    arrive(run, a, NZ0, room, 144, 560)
    for t in range(300):  # down onto the lift
        run.step(1)
    on = a.mailbox("self_presence")
    run.expect(on.room_id == room and spot() == before, "standing on the lift doesn't make it the rescue spot",
               spot=spot(), before=before, at=(on.room_id, on.ground_x, on.ground_y))
    a.write(a.entity(0) + 6, 250, "<h")  # stuck falling at the room's bottom edge, as the report
    for t in range(300):
        a.write(a.entity(0) + 0x0C, 0x40000, "<i")
        run.step(1)
        if a.mailbox("self_presence").room_id != room:
            break
    run.step(120)
    p = a.mailbox("self_presence")
    run.expect(p.room_id == before[1] and abs(p.ground_y - before[3]) < 24, "a stuck fall puts A back on that floor",
               at=(p.room_id, p.ground_x, p.ground_y), spot=before)


PRIM_BUF, PRIM_SIZE, PRIM_ALLOC = 0x80086FEC, 0x34, 0x400


def _fill_free_prims(g):
    """Harness: every free primitive DRA can hand out marked taken (a hidden tile), as a busy room
    leaves the pool. Returns how many."""
    n = 0
    for i in range(PRIM_ALLOC):
        at = PRIM_BUF + i * PRIM_SIZE
        if g.read(at + 7, "<B") == 0:
            g.write(at + 7, 3, "<B")  # PRIM_TILE: taken
            g.write(at + 0x32, 0x08, "<H")  # DRAW_HIDE
            n += 1
    return n


@session_scenario()
def guest_relic_taken_over_without_its_primitives(run):
    """#335 (1.2.1 report 20261119-212343): the guest's Spirit Orb copy had no primitives of its own
    (the pool full), only the authority's primIndex. When the guest took the room over mid-Obtained
    the orb's own code walked that chain into freed primitives and the game hung. A picks up the
    entrance's Cube of Zoe with B as the guest, its pool full; A leaves mid-animation and B takes the
    room: B's game keeps running, and the copy without its primitives is gone."""
    from module import symbols
    a, b = run.s.a, run.s.b
    arrive(run, a, NO3, RELIC_ROOM, RELIC_SPOT[0] - 40, RELIC_SPOT[1])
    arrive(run, b, NO3, RELIC_ROOM, RELIC_SPOT[0] - 40, RELIC_SPOT[1])
    for _ in range(120):
        run.step(1)
        if b.mailbox("self_presence").role == 2:
            break
    run.expect(b.mailbox("self_presence").role == 2, "B is A's guest by the relic")
    filled = _fill_free_prims(b)
    dropped = symbols()["g_CoopPrimlessDropped"]
    before = b.read(dropped, "<I")
    run.step(40, ("right", ""))  # A walks into the relic
    run.step(20)
    arrive(run, a, NO3, room_id(a, 17, 36), 60, 135)  # and leaves mid-animation: B runs the room now
    beat = b.mailbox("heartbeat")
    run.step(240)
    run.expect(b.mailbox("heartbeat") != beat, "B's game keeps running after taking the room over",
               beat=(beat, b.mailbox("heartbeat")), filled=filled)
    run.expect(b.read(dropped, "<I") > before, "the copy without its primitives was dropped",
               dropped=b.read(dropped, "<I") - before)


POT_ROAST = 0x43


def _beats(run):
    return [g.mailbox("heartbeat") for g in (run.s.a, run.s.b)]


@session_scenario()
def partner_eats_food_alucard_and_alucard(run):
    """Reports 20261123-151252 and -222820 (1.4.6, online): food is used from a hand (Alucard drops
    it, to pick up and eat), and both players held a Pot Roast. The partner's body runs the
    partner's own hand weapon while this game's hand holds the same item (#343), so the partner's
    dropped food was an entity of the body's (in both reports: slot 17, id 0xF0, in the body's
    frame). Once that hand's program wasn't the body's to run (a hand changed, or the disc busy),
    the body's next frame ran the entity from this game's own program for the hand: garbage, and
    the game hung. Here: B's real dropped Pot Roast, put in A's body as the reports had it, and
    A's own program for that hand a trap (an invalid instruction). A keeps running."""
    from module import symbols
    from session_m8 import reload_game
    a, b = run.s.a, run.s.b
    b.write(EQUIPMENT + 4, POT_ROAST, "<I")  # B's left hand: a Pot Roast, its program loaded
    run.expect(reload_game(run, b), "B's load puts the Pot Roast in its hand")
    a.write(EQUIPMENT + 4, 0, "<I")  # A's left hand: empty, its program unused...
    run.expect(reload_game(run, a), "A reloads with an empty left hand")
    p, q = a.mailbox("self_presence"), b.mailbox("self_presence")
    if (q.stage, q.room_id) != (p.stage, p.room_id):
        arrive(run, b, p.stage, p.room_id, p.ground_x + 24, p.ground_y)
    run.step(120)
    run.step(3, ("", "circle"))  # B drops its Pot Roast
    run.step(2)
    food = b.read_bytes(b.addr("g_Entities") + 17 * 0xBC, 0xBC)
    run.expect(struct.unpack_from("<H", food, 0x26)[0] == 0xF0, "B's Pot Roast is out (slot 17, id 0xF0)",
               entity=hex(struct.unpack_from("<H", food, 0x26)[0]), update=hex(struct.unpack_from("<I", food, 0x28)[0]))
    a.write_bytes(WEAPON_PRG[1] + 0x40, b"\xff\xff\xff\xff" * ((0x3000 - 0x40) // 4))  # ...a trap there
    a.write_bytes(symbols()["g_CoopSpikeBody"] + 17 * 0xBC, food)  # the body's own food, as in the reports
    before = _beats(run)
    run.step(300)
    after = _beats(run)
    run.expect(all(y - x > 250 for x, y in zip(before, after)), "both games keep running (their main loops: 300 frames)",
               beats=(before, after))


ENTRANCE_ZOMBIES = str(TOOLS["out"].parent / "fixtures" / "debug-starts" / "Castle Entrance.state")
ENGINE_NORMAL, ENGINE_FREEZE, FREEZE_LEVEL_UP = 1, 5, 3  # g_GameEngineStep (include/game.h); unk28


def _freeze(g):
    return g.read("g_GameEngineStep"), g.read("g_unkGraphicsStruct", "<i", 0x28)


@session_scenario(starts=(ENTRANCE_ZOMBIES, ENTRANCE_ZOMBIES))
def level_up_freeze_lifts_alucard_and_alucard(run):
    """Report 20261126-221635 (1.4.8, online): A stood frozen for good after reaching level 2: the
    game in LEVEL UP's freeze (Engine_5, unk28 3) with no LEVEL UP left to lift it. A put in that
    state plays again within a second; and a real LEVEL UP (a kill, B beside A) still holds the game
    for its whole animation, then lets go."""
    from bots import walker
    from launcher.bossstarts import EXP_NEXT
    a, b = run.s.a, run.s.b
    run.step(30)
    a.write("g_unkGraphicsStruct", FREEZE_LEVEL_UP, "<i", 0x28)  # the report's state
    a.write("g_GameEngineStep", ENGINE_FREEZE)
    run.step(60)
    run.expect(_freeze(a) == (ENGINE_NORMAL, 0), "the report's freeze, with nothing to lift it: lifted",
               engine_step_and_freeze=_freeze(a))
    level = a.read("g_Status", "<i", 0x284)
    a.write("g_Status", EXP_NEXT[level + 1] - 1, "<i", 0x288)  # one short of a level
    exp = a.read("g_Status", "<i", 0x288)
    bot_a, bot_b = walker("left", attack_every=8), walker("left", attack_every=8)
    for i in range(3000):  # into the corridor's zombies, together, until A's kill
        run.step(1, p1=(bot_a(a.snapshot(), i), bot_b(b.snapshot(), i)))
        if a.read("g_Status", "<i", 0x288) != exp:
            break
    run.expect(a.read("g_Status", "<i", 0x288) != exp, "A kills a zombie", where=a.snapshot())
    held = 0
    for _ in range(400):
        run.step(1)
        held += _freeze(a) == (ENGINE_FREEZE, FREEZE_LEVEL_UP)
    run.expect(a.read("g_Status", "<i", 0x284) == level + 1, "A levelled up", level=(level, a.read("g_Status", "<i", 0x284)))
    run.expect(held > FREEZE_GRACE_FRAMES, "its LEVEL UP held the game for its animation", frames=held)
    run.expect(_freeze(a) == (ENGINE_NORMAL, 0), "then let go", engine_step_and_freeze=_freeze(a))


FREEZE_GRACE_FRAMES = 30  # module/character.c FREEZE_GRACE


RELICS_AT, SOUL_OF_WOLF, SOUL_OF_BAT, RELIC_ON = 0x80097964, 4, 0, 3  # g_Status.relics (include/game.h)
STEP, FACING = 0x2C, 0x14  # Entity.step, Entity.facingLeft
MORPH_WOLF = 24  # include/player_steps.h


def _forms_hall(run):
    """Both Alucards in the hall with Soul of Wolf and Soul of Bat, B beside A."""
    from session_shared import into_hall
    into_hall(run)
    for g in (run.s.a, run.s.b):
        g.write(RELICS_AT + SOUL_OF_WOLF, RELIC_ON, "<B")
        g.write(RELICS_AT + SOUL_OF_BAT, RELIC_ON, "<B")
    run.step(30)


def _form(g, at):
    return g.read(at, "<H", STEP), g.read(at, "<H", FACING)


@session_scenario()
def partner_wolf_turns_alone_alucard_and_alucard(run):
    """Report 20261201-205648 (1.4.11, online): "with both players as a wolf, if one turns the other
    turns as well if both are moving". Both games' Alucards turn into wolves and run right; B turns
    left and runs on. A's wolf still faces right, and A's body of B faces left."""
    from module import symbols
    a, b = run.s.a, run.s.b
    _forms_hall(run)
    run.step(3, ("r2", "r2"))
    run.step(60)
    body = symbols()["g_CoopSpikeBody"]
    run.expect(_form(a, a.addr("g_Entities"))[0] == MORPH_WOLF and _form(b, b.addr("g_Entities"))[0] == MORPH_WOLF,
               "both are wolves", a=_form(a, a.addr("g_Entities")), b=_form(b, b.addr("g_Entities")))
    run.step(40, ("right", "right"))
    run.expect(_form(a, a.addr("g_Entities"))[1] == 0, "A's wolf runs right", a=_form(a, a.addr("g_Entities")))
    turned = []
    for t in range(60):
        run.step(1, ("right", "left"))
        turned.append((_form(a, a.addr("g_Entities")), _form(b, b.addr("g_Entities")), _form(a, body)))
    run.expect(all(x[0][1] == 0 for x in turned[10:]), "A's wolf, still running right, faces right",
               frames=turned[::6])
    run.expect(turned[-1][1][1] == 1, "B's wolf turned left", b=turned[-1][1])
    run.expect(turned[-1][2][1] == 1, "A's body of B faces left", body=turned[-1][2])


UNMORPH = {5: 9, 24: 25}  # Player_MorphBat: Player_UnmorphBat; Player_MorphWolf: Player_UnmorphWolf
SENSORS_CEILING, SENSORS_FLOOR = 0x800ACEC0, 0x800ACED0  # DRA's g_SensorsCeiling[4], g_SensorsFloor[4] (Point16)


@session_scenario()
def partner_leaves_form_alone_alucard_and_alucard(run):
    """Report 20261208-191629 (1.5.9, online): "transformations do not allow you to untransform if
    the other player is transformed too" (and issue 415). Both Alucards turn into bats; B turns back
    while A stays a bat. B gets all the way back to Alucard (past Player_UnmorphBat), and so does
    A's body of B; then the same as wolves."""
    from module import symbols
    a, b = run.s.a, run.s.b
    body = symbols()["g_CoopSpikeBody"]
    _forms_hall(run)
    for button, form in (("r1", 5), ("r2", MORPH_WOLF)):
        run.step(3, (button, button))
        run.step(60)
        both = (_form(a, a.addr("g_Entities"))[0], _form(b, b.addr("g_Entities"))[0], _form(a, body)[0])
        run.expect(both == (form, form, form), f"both are in form {form}, and A's body of B", steps=both)
        run.step(3, ("", button))
        seen = []
        for _ in range(120):
            run.step(1)
            seen.append((_form(a, a.addr("g_Entities"))[0], _form(b, b.addr("g_Entities"))[0], _form(a, body)[0]))
        run.expect(all(s[0] == form for s in seen), f"A stays in form {form}", steps=seen[::10])
        sensors = [b.read(at + 4 * i + 2, "<h") for at in (SENSORS_FLOOR, SENSORS_CEILING) for i in range(4)]
        run.expect(seen[-1][1] not in (form, UNMORPH[form]), "B is Alucard again, not stuck turning back",
                   steps=seen[::10], b_floor_and_ceiling_sensors=sensors)
        run.expect(seen[-1][2] not in (form, UNMORPH[form]), "and A's body of B", steps=seen[::10])
        run.step(3, (button, ""))
        run.step(90)


FORM_OF_MIST, POWER_OF_MIST, MORPH_MIST, UNMORPH_MIST = 7, 8, 7, 14  # relics; Player_MorphMist, Player_UnmorphMist
LIB = 0x02
MP = 0x80097BB0  # g_Status.mp
MIST_TIMER = 0x80138004  # g_MistTimer (DRA bss)
LIB_LOWER_GRATE = (0, 700, 936, 784)  # the Long Library's lower grate: mist-only tiles (0xF8) at x 768-784, y 832-896


@session_scenario()
def partner_mist_through_grate_alucard_and_alucard(run):
    """Report 20261208-191648 (1.5.9, online): "mist does not let you go through unless other player
    is transformed". B's mist drifts up and right into the Long Library's lower grate and runs out
    inside it (as Form of Mist's does without Power of Mist); B holds right. Alone, B drifts on through
    as it turns back, and walks off on the far side. So too with A beside B as Alucard, and as a bat."""
    a, b = run.s.a, run.s.b
    room, x, y, right = LIB_LOWER_GRATE
    for g in (a, b):
        for relic in (FORM_OF_MIST, POWER_OF_MIST, SOUL_OF_BAT):
            g.write(RELICS_AT + relic, RELIC_ON, "<B")
    results = {}
    for a_as in ("away", "alucard", "bat"):
        if a_as != "away":
            arrive(run, a, LIB, room, x - 20, y)
        arrive(run, b, LIB, room, x, y)
        run.step(60)
        run.step(3, ("r1" if a_as == "bat" else "", "l1"))
        xs = []
        for i in range(300):
            b.write(MP, b.read(MP + 4, "<i"), "<i")
            if b.mailbox("self_presence").x >= 770 and _form(b, b.addr("g_Entities"))[0] == MORPH_MIST:
                b.write(MIST_TIMER, 1, "<i")  # the mist runs out here, in the grate
                b.write(RELICS_AT + POWER_OF_MIST, 0, "<B")
            run.step(1, ("", "right+up" if i < 120 else "right"))
            xs.append((b.mailbox("self_presence").x, _form(b, b.addr("g_Entities"))[0]))
        b.write(RELICS_AT + POWER_OF_MIST, RELIC_ON, "<B")
        results[a_as] = xs
    for a_as, xs in results.items():
        run.expect(xs[-1][0] > right + 16 and xs[-1][1] not in (MORPH_MIST, UNMORPH_MIST),
                   f"with A {a_as}, B is through the grate and Alucard again", x_and_step=xs[::20])


NO4 = 0x09
NO4_ICE_LAKE = 176  # NO4's room (30,37): the floating ice platforms, the lake under them, the cavern's parallax
ICE_PLATFORM_ID = 0x38  # NO4's EntityFloatingIcePlatform (src/st/no4/first_c_file.c)


def _ents(g, ids):
    sx, sy = g.read("g_Tilemap", "<h", 0xA), g.read("g_Tilemap", "<h", 0xE)
    out = []
    for slot in range(64, 256):
        eid = g.read("g_Entities", "<H", slot * ENTITY_SIZE + 0x26)
        if eid in ids:
            out.append((slot, eid, g.read("g_Entities", "<h", slot * ENTITY_SIZE + 2) + sx,
                        g.read("g_Entities", "<h", slot * ENTITY_SIZE + 6) + sy))
    return out


CAVERN_SCENERY = (0x1C, 0x1D, 0x1E, 0x1F, 0x20)  # NO4's cavern water and parallax (src/st/cavern_bg_effects.h)
PRIM_SIZE = 0x34  # Primitive (include/primitive.h)


def _prims(g, slot):
    """(x0, y0, x3, y3) of each primitive the entity in slot draws."""
    e = g.addr("g_Entities") + slot * ENTITY_SIZE
    if not g.read(e, "<I", 0x34) & 0x800000:  # FLAG_HAS_PRIMS
        return []
    out, at = [], g.addr("g_PrimBuf") + g.read(e, "<i", 0x64) * PRIM_SIZE
    for _ in range(64):
        if not at:
            break
        raw = g.read_bytes(at, PRIM_SIZE)
        x0, y0 = struct.unpack_from("<hh", raw, 8)
        x3, y3 = struct.unpack_from("<hh", raw, 0x2C)
        if not raw[0x32] & 8:  # DRAW_HIDE
            out.append((x0, y0, x3, y3))
        at = struct.unpack_from("<I", raw, 0)[0]
    return out


def _scenery(g):
    """{slot: (id, the primitives it draws)} for the cavern's water and parallax in g."""
    return {slot: (eid, _prims(g, slot)) for slot, eid, x, y in _ents(g, CAVERN_SCENERY)}


@session_scenario(characters=(0, 0))
def shared_room_cavern_parallax_alucard_and_alucard(run):
    """Report 20261205-200953 (1.5.6, online): "backgrounds and water follow the 2nd player instead
    of the 1st player, causing parallaxes to become black and water to be invisible". Underground
    Caverns' water and parallax draw from the camera, so a guest copying the authority's drew them
    for the authority's camera. In the lake room, B is the guest a screen from A: its cavern
    scenery draws as B's game draws it alone, once A has gone."""
    a, b = run.s.a, run.s.b
    run.step(60)
    arrive(run, a, NO4, NO4_ICE_LAKE, 2071, 150)
    arrive(run, b, NO4, NO4_ICE_LAKE, 2226, 80)
    run.step(60)
    run.expect(b.mailbox("self_presence").role == 2, "B is the guest", role=b.mailbox("self_presence").role)
    guest = _scenery(b)
    arrive(run, a, NO4, NO4_ICE_LAKE, 200, 100)  # a whole room away: B runs the room itself
    for t in range(300):
        run.step(1)
        if b.mailbox("self_presence").role != 2:
            break
    run.step(30)
    alone = _scenery(b)
    run.expect(any(p for _, p in alone.values()), "B's game draws the cavern's scenery", alone=alone)
    differ = {k: (guest.get(k), v) for k, v in alone.items() if guest.get(k) != v}
    run.expect(not differ, "the guest drew it as its own game does", differ=differ)


@session_scenario(characters=(0, 1))
def shared_room_ice_platform_ahead_alucard_and_richter(run):
    """Report 20261206-000739 (1.5.6, online): "Platform working for 1 player while remaining
    players fall through ... Only way for other player to use is for initial player to leave room".
    A guest a screen ahead widens the authority's windows, but the stage's spawner only brings
    objects in as its own camera scrolls, so with the authority standing still the next ice
    platform over the lake never appeared: the guest fell in. Alucard waits on the shore; Richter,
    the guest, lands on the second platform and stands on it."""
    a, b = run.s.a, run.s.b
    run.step(60)
    arrive(run, a, NO4, NO4_ICE_LAKE, 200, 100)
    run.step(30)
    arrive(run, b, NO4, NO4_ICE_LAKE, 424, 120)
    run.step(90)
    p = b.mailbox("self_presence")
    run.expect(p.role == 2, "Richter is the guest", role=p.role)
    run.expect([x for _, _, x, _ in _ents(a, (ICE_PLATFORM_ID,))].count(424) == 1, "Alucard's game has the second platform",
               platforms=_ents(a, (ICE_PLATFORM_ID,)))
    run.expect(p.stand_slot and b.snapshot()["world_y"] < 150, "Richter stands on it, out of the lake",
               stand=p.stand_slot, y=b.snapshot()["world_y"])


STAGE_FROZEN = 0x800973FC  # g_unkGraphicsStruct.D_800973FC: the stage's enemies stand still (a Stopwatch)
SUBWEAPON, HEARTS = 0x80097BFC, 0x80097BA8  # g_Status
SUBWPN_STOPWATCH = 6


@session_scenario(characters=(0, 1))
def partner_stopwatch_ends_when_partner_leaves_alucard_and_richter(run):
    """Report 20261206-000023 (1.5.6, online): "Partner stop watched in save room enemies are
    perpetually frozen". Richter's body runs his code in Alucard's game, so his Stopwatch freezes
    Alucard's stage too, and his Stopwatch's end lifts it. Richter throws it beside Alucard and
    leaves the room at once: Alucard's enemies move again, and stay moving."""
    from session_m8 import reload_game
    from session_shared import into_hall
    a, b = run.s.a, run.s.b
    run.expect(reload_game(run, b) and b.mailbox("self_presence").character == 1, "B plays Richter")
    into_hall(run)
    b.write(SUBWEAPON, SUBWPN_STOPWATCH, "<i")
    b.write(HEARTS, 99, "<i")
    run.step(10)
    froze = []
    for t in range(20):
        run.step(1, ("", "up+circle"))
        froze.append(a.read(STAGE_FROZEN, "<B"))
    run.expect(any(froze), "Richter's Stopwatch freezes Alucard's stage too", frozen=froze)
    arrive(run, b, NO4, NO4_ICE_LAKE, 200, 100)
    run.step(600)
    run.expect(not a.read(STAGE_FROZEN, "<B"), "Alucard's stage moves again after Richter has gone",
               frozen=a.read(STAGE_FROZEN, "<B"))


@session_scenario(characters=(0, 1))
def partner_whip_aims_alucard_and_richter(run):
    """#439: Richter's body in Alucard's game lashes the way he does in his own: up, a diagonal, and
    down in a jump; and his sub-weapon throw (#37, ↑ + ○) is a throw there too, not a lash."""
    from module import symbols
    from scenarios_m8 import points, whip_line
    from session_m8 import reload_game
    from session_shared import into_hall
    a, b = run.s.a, run.s.b
    run.expect(reload_game(run, b) and b.mailbox("self_presence").character == 1, "B plays Richter")
    into_hall(run)
    body = symbols()["g_CoopSpikeBody"]
    b.write(SUBWEAPON, 1, "<i")
    b.write(HEARTS, 50, "<i")

    def lash(pads):
        """(where his whip points in his game, in Alucard's) once it's out."""
        ways = [set(), set()]
        for p in [*pads, *[""] * 30]:
            for g in (a, b):
                g.write(0x80072F1C, 60, "<h")  # g_Player.timers[PL_T_INVINCIBLE]: no enemy ends it
            run.step(1, ("", p))
            for k, (g, base) in enumerate(((b, "g_Entities"), (a, body))):
                s = whip_line(g, base)
                if s["pose"] == 6 and s["body"] in (0xD0, 0xD2, 0x2C):
                    ways[k].add(points(s))
        run.step(30)
        return [w - {None} for w in ways]

    for way, pads in (("up", ["up+square"] * 3 + ["up"] * 30), ("up+right", ["up+right+square"] * 3 + ["up+right"] * 30),
                      ("down+left", ["cross"] * 16 + ["down+left+square"] * 3 + ["down+left"] * 24)):
        his, shown = lash(pads)
        run.expect(his == {way} and shown == {way}, f"{way}: the same in both games", his=sorted(his), alucards=sorted(shown))
    his, shown = lash(["up+circle"] * 3 + ["up"] * 30)
    run.expect(not his and not shown and b.read(HEARTS, "<i") == 49, "↑ + ○: a throw in both", his=sorted(his), alucards=sorted(shown),
               hearts=b.read(HEARTS, "<i"))


WATER_DEPTH = 0x80097448  # g_unkGraphicsStruct.D_80097448: the water's depth at the player, which its physics read


@session_scenario(characters=(1, 0))
def shared_room_guest_water_alucard_and_richter(run):
    """Report 20261215-232227 (1.5.12, online, #486): "player engages with water and gains water
    physics outside of water". The stage's water entity sets the depth (D_80097448) from the game's
    own player, and a guest never ran it, so its depth stayed what it was. In the lake room, Richter
    waits on the shore and Alucard, the guest, walks into the lake: his depth follows him in."""
    a, b = run.s.a, run.s.b
    run.step(60)
    arrive(run, a, NO4, NO4_ICE_LAKE, 200, 100)
    run.step(30)
    arrive(run, b, NO4, NO4_ICE_LAKE, 240, 100)  # on the shore by Richter: a room load sets the depth to 0
    run.step(60)
    run.expect(b.mailbox("self_presence").role == 2, "Alucard is the guest", role=b.mailbox("self_presence").role)
    run.expect(b.read(WATER_DEPTH, "<i") == 0, "on the shore, no depth", depth=b.read(WATER_DEPTH, "<i"))
    trail = []
    for t in range(240):
        run.step(1, ("", "right"))
        if t % 10 == 9:
            trail.append((b.snapshot()["world_x"], b.snapshot()["world_y"], b.read(WATER_DEPTH, "<i"),
                          b.mailbox("self_presence").role))
    run.expect(all(r == 2 for *_, r in trail), "still the guest", trail=trail)
    run.expect(any(d > 0 for _, _, d, _ in trail), "in the lake, Alucard's game has the water's depth", trail=trail)
