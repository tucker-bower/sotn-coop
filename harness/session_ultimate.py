"""Co-op on SOTN Ultimate's disc (design/ultimate-coop.md, D238): two real games, each on the
co-op Ultimate disc scripts/build_ultimate.py makes (module.ultimate_disc()). Its savestates are
harness/savestates.py's, made on that disc (python harness/savestates.py <its .cue>)."""

import struct

from bots import walker
from link.mailbox import BUILD_ULTIMATE, STATUS_MAGIC, STATUS_PARTNER, STATUS_ULTIMATE_SHIFT
from module import ultimate_disc
from session import session_scenario

ULT = (str(ultimate_disc()),) * 2
HP = 0x80097BA0 + STATUS_ULTIMATE_SHIFT       # g_Status.hp, in Ultimate's g_Status
STR = 0x80097BB8 + STATUS_ULTIMATE_SHIFT      # g_Status.statsBase[0]


def partner_status(game):
    """(magic, hp, strength) of the partner's status as this game holds it (link.h's CoopStatus:
    the magic, then g_Status from spellsLearnt, 4 bytes before hp)."""
    raw = game.read_bytes(STATUS_PARTNER, 0x84)
    magic, = struct.unpack_from("<I", raw, 0)
    hp, = struct.unpack_from("<i", raw, 4 + 4)
    strength, = struct.unpack_from("<i", raw, 4 + 4 + (STR - HP))
    return magic, hp, strength


@session_scenario(starts=("entrance", "entrance"), discs=ULT)
def sotn_ultimate_partners_link(run):
    """Both games on co-op Ultimate link: each module says it's Ultimate's (CoopLink.build), each
    sees the other in its castle, and the partner's status (its body's stats) is read from
    Ultimate's g_Status, 0x14 later than retail's: a change to B's HP and strength reaches A's copy."""
    a, b = run.s.a, run.s.b
    run.step(120)
    builds = [g.mailbox("build") for g in (a, b)]
    run.expect(builds == [BUILD_ULTIMATE] * 2, "both modules are built into Ultimate's game", builds=builds)
    pa = a.mailbox("partner_presence")
    run.expect(pa.room == b.mailbox("self_presence").room, "A sees B in B's room", a_sees=pa.room)
    b.write(HP, 77, "<i")
    b.write(STR, 42, "<i")
    run.step(60)
    magic, hp, strength = partner_status(a)
    run.expect(magic == STATUS_MAGIC and (hp, strength) == (77, 42),
               "A's copy of B's status has B's HP and strength, from Ultimate's g_Status", hp=hp, strength=strength)
    x0 = a.mailbox("partner_presence").x
    bot = walker("right", attack_every=0)
    for i in range(240):
        run.step(1, p1=("", bot(b.snapshot(), i)))
    x1 = a.mailbox("partner_presence").x
    run.expect(x1 != x0, "and A sees B walk", x0=x0, x1=x1)


@session_scenario(starts=("gdn", "gdn"), discs=ULT)
def sotn_ultimate_garden_together(run):
    """Both players in one of Ultimate's own areas, the Underground Garden (MOD_STAGE_GDN 0x11): the
    room is shared as in the retail castle (one game the authority, the other its guest, with the
    authority's enemies), and each sees the other there."""
    from session_shared import ROLE_AUTHORITY, ROLE_GUEST, roles, stage_entities
    a, b = run.s.a, run.s.b
    run.step(180)
    run.expect(a.read("g_StageId") == b.read("g_StageId") == 0x11, "both games are in the Underground Garden",
               stages=(a.read("g_StageId"), b.read("g_StageId")))
    run.expect(sorted(roles(run)) == sorted((ROLE_AUTHORITY, ROLE_GUEST)), "one is the room's authority, the other its guest",
               roles=roles(run))
    run.step(30)
    ea, eb = stage_entities(a), stage_entities(b)
    if roles(run)[0] == ROLE_GUEST:
        ea, eb = eb, ea
    run.expect(set(eb) == set(ea), "the guest's world has exactly the authority's stage entities",
               only_authority=sorted(set(ea) - set(eb))[:8], only_guest=sorted(set(eb) - set(ea))[:8], entities=len(ea))
    run.expect(a.mailbox("partner_presence").room == b.mailbox("self_presence").room and
               b.mailbox("partner_presence").room == a.mailbox("self_presence").room, "each sees the other in the room")
