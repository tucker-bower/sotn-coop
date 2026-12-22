"""Co-op on SOTN Ultimate's disc (design/ultimate-coop.md, D238): one game, or two real games, on the
co-op Ultimate disc scripts/build_ultimate.py makes (module.ultimate_disc()). Its savestates are
harness/savestates.py's, made on that disc (python harness/savestates.py <its .cue>)."""

import struct

from bots import walker
from link.mailbox import BUILD_ULTIMATE, STATUS_MAGIC, STATUS_PARTNER, STATUS_ULTIMATE_SHIFT
from module import symbols, ultimate_disc
from scenario import scenario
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


CHOICES = 0x80097B90 + STATUS_ULTIMATE_SHIFT + 11  # g_Status.saveName[11]: Ultimate's choice byte (MOD_STATUS_FLAGS)


@session_scenario(starts=("entrance", "entrance"), discs=ULT)
def sotn_ultimate_choices_are_the_castles(run):
    """Ultimate's dub, balance and boss looks are castle rules, the same in both games (launcher/rules.py
    ULTIMATE): each game's choice byte takes the castle's bits, whatever its player picked on Player
    Select, and keeps its own (Maria's version, 0x02 and 0x10)."""
    a, b = run.s.a, run.s.b
    a.write(CHOICES, 0x08 | 0x02, "<B")   # A picked the PS1 dub, and a PSP Maria
    b.write(CHOICES, 0x40 | 0x01, "<B")   # B picked the PS1 balance and Saturn boss Richter
    ultimate = 0x6D00 | 0x20 | 0x04  # rules.encode_ultimate: the Japanese dub and the PSP boss Maria (launcher_rules checks it)
    for g in (a, b):
        g.host("set_rules", (0, 0, 0, 0, 0, ultimate))
    run.step(30)
    got = [g.read(CHOICES, "<B") for g in (a, b)]
    run.expect(got == [0x20 | 0x04 | 0x02, 0x20 | 0x04], "both games have the castle's Japanese dub, PSP boss Maria, "
               "Saturn balance and boss Richter; A keeps its own PSP Maria", choices=[hex(x) for x in got])
    b.write(CHOICES, 0x08, "<B")  # a save loaded with another
    run.step(2)
    run.expect(b.read(CHOICES, "<B") == 0x20 | 0x04, "a choice that comes back (a save) is the castle's again at once",
               choice=hex(b.read(CHOICES, "<B")))


OVERLAY_ROW = 224  # module/overlay_table.h's OverlayInfo (decor[24] since #440)
HAND_COUNT = 0x80097964 + 0x26  # g_Status.equipHandCount[]: before saveName, where retail's is
ITEM_ASTRAL_DAGGER = 0xA9 + 5   # game_mod.h: its new hand items are 169..175
CASTLE_FLAG_ASTRAL_DAGGER = 816 + 1  # the Cursed Prison's find 1 (its e_collect.c HEART_DROP_CASTLE_FLAG 816)
FLAG_GODSPEED, FLAG_FAMILIARS = 0x2F0, 0x2F1  # its README's castle flag bytes


@scenario("entrance", disc=ULT[0])
def sotn_ultimate_overlay_rows_are_its_own(run):
    """The module's per-stage facts (overlay_table.c) are Ultimate's own on its disc: it rebuilt most
    stages, so retail's addresses are wrong there, and it has stages of its own. In a stage it moved
    (the entrance, the Marble Gallery) and in two of its own areas, the stage's row has the helpers'
    real first instructions, which the module checks before patching them (enemies that target the
    partner), and a BSS range in the overlay (what a shared room copies)."""
    from savestates import warp
    e = run.emu
    table = symbols(ULT[0])["g_Overlays"]
    for name, stage in (("the entrance", None), ("the Marble Gallery", 0x00), ("the Underground Garden", 0x11),
                        ("the Cursed Prison", 0x10)):
        if stage is not None:
            warp(e, stage)
        stage = e.read("g_StageId")
        at = table
        while e.read(at, "<i") not in (stage, -1):
            at += OVERLAY_ROW
        run.expect(e.read(at, "<i") == stage, f"{name} has a row", stage=hex(stage))
        bss, size = e.read(at + 4), e.read(at + 8)
        helpers = [(e.read(at + 12 + 8 * k), e.read(at + 16 + 8 * k)) for k in range(3)]
        real = [e.read(addr) for addr, _ in helpers]
        # the row's first instruction, or the module's jump over it: it found the row right, and patched it
        run.expect(all(r == w or r >> 26 == 2 for r, (_, w) in zip(real, helpers)), f"{name}: the helpers are where its row says",
                   row=[f"{a:#x}:{w:#010x}" for a, w in helpers], ram=[f"{w:#010x}" for w in real])
        run.expect(0x80180000 < bss and 0 < size < 0x10000 and all(bss > a for a, _ in helpers),
                   f"{name}: its BSS is after its code", bss=hex(bss), size=hex(size))


@session_scenario(starts=("prs", "prs"), discs=ULT)
def sotn_ultimate_finds_are_shared(run):
    """Ultimate's own finds are shared as retail's are (collectibles.c's Ultimate entries): A takes the
    Cursed Prison's Astral Dagger, one of its new hand items (a combined drop id past the body items),
    and B gets one too. The God Speed Shoes A finds are found, and on, for B (relic 30, kept in castle
    flag 0x2F0); A's Sprite and Nose Devil stats (0x2F1 on) stay A's."""
    a, b = run.s.a, run.s.b
    run.step(60)
    before = b.read(HAND_COUNT + ITEM_ASTRAL_DAGGER, "<B")
    byte, bit = 0x100 + CASTLE_FLAG_ASTRAL_DAGGER // 8, CASTLE_FLAG_ASTRAL_DAGGER % 8
    a.write("g_CastleFlags", a.read("g_CastleFlags", "<B", byte) | 1 << bit, "<B", byte)
    a.write("g_CastleFlags", 0x01, "<B", FLAG_GODSPEED)   # found (RELIC_FLAG_FOUND)
    a.write("g_CastleFlags", 0x55, "<B", FLAG_FAMILIARS)  # the Sprite's experience
    run.step(90)
    got = b.read(HAND_COUNT + ITEM_ASTRAL_DAGGER, "<B")
    run.expect(got == before + 1, "B gets an Astral Dagger of its own", before=before, after=got)
    run.expect(b.read("g_CastleFlags", "<B", FLAG_GODSPEED) == 0x03, "B has the God Speed Shoes, switched on",
               shoes=hex(b.read("g_CastleFlags", "<B", FLAG_GODSPEED)))
    run.expect(b.read("g_CastleFlags", "<B", FLAG_FAMILIARS) == 0, "A's familiar stats stay A's",
               b_has=hex(b.read("g_CastleFlags", "<B", FLAG_FAMILIARS)))
    b.write("g_CastleFlags", 0x01, "<B", FLAG_GODSPEED)  # B switches them off
    run.step(60)
    run.expect(a.read("g_CastleFlags", "<B", FLAG_GODSPEED) == 0x01 and b.read("g_CastleFlags", "<B", FLAG_GODSPEED) == 0x01,
               "switching them off is B's own: A's stay as A left them")


HEARTS_U, SUBWEAPON_U = 0x80097BA8 + STATUS_ULTIMATE_SHIFT, 0x80097BFC + STATUS_ULTIMATE_SHIFT  # Ultimate's g_Status


RIC_ICONS_ULTIMATE = 0x800A2DF0  # g_ricSubwpnIcons in Ultimate's dra.map (retail's: 0x800A3014)
RICHTER_ICONS = (0x009, 0x00F, 0x018, 0x010, 0x0A8, 0x0C0, 0x01E, 0x17F)  # its first entry, Richter's (mar2.c)


def characters_play(run, pair):
    """Each game loads as its character (a joint save and its load: how Continue brings them in),
    then walks and throws a subweapon. Its hearts are spent from Ultimate's g_Status: a character
    built against retail's headers reads them 0x14 too early, and spends nothing there."""
    from session_m8 import NAMES, reload_game
    games = (run.s.a, run.s.b)
    for g, c in zip(games, pair):
        g.host("set_player", character=c)
    for k, g in enumerate(games):
        run.expect(reload_game(run, g), f"{'AB'[k]} loads as {NAMES[pair[k]]}")
    got = tuple(g.mailbox("self_presence").character for g in games)
    run.expect(got == pair, "each game plays its pick", got=got)
    seen = tuple(g.mailbox("partner_presence").character for g in games)
    run.expect(seen == pair[::-1], "and each sees the other's", seen=seen)
    for g in games:
        g.write(SUBWEAPON_U, 1)  # the dagger (Maria: her first guardian)
        g.write(HEARTS_U, 50, "<i")
    s0 = [g.snapshot() for g in games]
    throw = ["up+triangle" if c == 3 else "up+circle" if c == 1 else "up+square" for c in pair]  # Ultimate Maria's guardians: Triangle; Richter's: Circle (#37)
    for i, p in enumerate(["left"] * 90 + ["left+cross"] * 6 + [""] * 40 + ["throw"] * 3 + [""] * 60):
        run.step(1, p1=tuple(t if p == "throw" else p for t in throw))
    for k, g in enumerate(games):
        s1, name = g.snapshot(), f"{'AB'[k]} ({NAMES[pair[k]]})"
        run.expect(s1["world_x"] < s0[k]["world_x"] - 20 or s1["room"] != s0[k]["room"], f"{name} moves",
                   before=s0[k], after=s1)
        run.expect(g.read(HEARTS_U, "<i") < 50, f"{name} throws a subweapon, for hearts from Ultimate's g_Status",
                   hearts=g.read(HEARTS_U, "<i"))


@session_scenario(starts=("entrance", "entrance"), discs=ULT, characters=(1, 2))
def sotn_ultimate_coop_richter_and_maria(run):
    """Co-op Richter and Co-op Maria on Ultimate's disc: Richter from its disc (built in its tree),
    Maria from the patches built for its game (scripts/build_ultimate.py characters)."""
    characters_play(run, (1, 2))


@session_scenario(starts=("entrance", "entrance"), discs=ULT, characters=(5, 3))
def sotn_ultimate_richter_and_ultimate_maria(run):
    """Ultimate Richter and Ultimate Maria on Ultimate's disc: Richter is its own RIC2.BIN (the
    Saturn's coat), Maria the PSP Maria built for its game. Her HUD's sub-weapon icons go into DRA's
    g_ricSubwpnIcons where Ultimate's DRA has it (mar2.c: D243, Ultimate moved it), so they're hers."""
    characters_play(run, (5, 3))
    icons = struct.unpack("<8i", run.s.b.read_bytes(RIC_ICONS_ULTIMATE, 32))
    run.expect(icons != RICHTER_ICONS, "her HUD's sub-weapon icons are hers, not Richter's", icons=icons)


@session_scenario(starts=("entrance", "entrance"), discs=ULT, characters=(0, 4))
def sotn_ultimate_alucard_and_saturn_maria(run):
    """Alucard and Saturn Maria on Ultimate's disc (#399): she's built in Ultimate's tree from its own
    Saturn Maria (characters/maria-saturn ULTIMATE=1), her patch from its RIC.BIN, and made as its
    v1.5 makes her. She plays in her game, and Alucard's draws her from her partner build."""
    from coop_env import TOOLS
    from scenarios_m13 import _partner_pair
    characters_play(run, (0, 4))
    run.s.b.screenshot().save(TOOLS["out"] / "sotn_ultimate_alucard_and_saturn_maria" / "saturn_maria.png")
    _partner_pair(run, 0, 4)


@session_scenario(starts=("entrance", "entrance"), discs=ULT)
def sotn_ultimate_saturn_weapon_on_partner(run):
    """A Saturn weapon (the Astral Dagger, weapon 62, from Ultimate's WEAPON2.BIN) reaches the partner
    as retail's weapons do (weapons.c copies whatever the swinger's game loaded), and B's body of A
    swings it itself (partner.c's BodyWeaponsIn, #343: a weapon the body can run is drawn with it)."""
    from coop_env import TOOLS
    from link.mailbox import WEAPON_MAGIC, WEAPON_PARTNER
    from scenarios_m8 import EQUIPMENT
    from session_m8 import as_characters
    from session_shared import into_hall
    a, b = run.s.a, run.s.b
    a.write(EQUIPMENT + STATUS_ULTIMATE_SHIFT, ITEM_ASTRAL_DAGGER, "<I")
    as_characters(run, 0, 0)  # the load loads the weapon
    into_hall(run)
    got = False
    for _ in range(300):
        run.step(1)
        if b.read(WEAPON_PARTNER, "<I") == WEAPON_MAGIC:
            got = True
            break
    run.expect(got, "B has A's Astral Dagger (its copy came through the link)")
    ran = symbols(ULT[1])["g_CoopBodyWeaponFrames"]
    before = b.read(ran, "<I")
    for i in range(240):
        run.step(1, ("square" if i % 40 < 2 else "", ""))
        if i == 8:
            b.screenshot().save(TOOLS["out"] / run.name / "b_swing.png")
    run.expect(b.read(ran, "<I") > before, "B's body of A swings it itself", frames=b.read(ran, "<I") - before)


RELIC_JP_0 = 23  # the Sprite's card on Ultimate (its game.h: "Sprite / Nose Devil cards keep RELIC_JP_0 / RELIC_JP_1")


@session_scenario(starts=("entrance", "entrance"), discs=ULT)
def sotn_ultimate_sprite_on_partner(run):
    """A joint save and its load keep Ultimate's own status (arrive.c UltimateSaveLayout: its "SAT4"
    save is converted back only by its title screen, and co-op loads in play): one of its new items,
    the HP after them, and the Sprite's card. Then the Sprite, one of the Japanese familiars it brings
    back, follows A, and B gets its copy to draw beside A, as with retail's familiars."""
    from link.mailbox import FAMILIAR_MAGIC, FAMILIAR_PARTNER
    from session_m8 import reload_game
    a, b = run.s.a, run.s.b
    a.write(0x80097964 + RELIC_JP_0, 0x03, "<B")  # g_Status.relics: found, and on
    a.write(HAND_COUNT + ITEM_ASTRAL_DAGGER, 2, "<B")
    a.write(HP, 61, "<i")
    run.expect(reload_game(run, a), "A loads with its card on")
    kept = (a.read(0x80097964 + RELIC_JP_0, "<B"), a.read(HAND_COUNT + ITEM_ASTRAL_DAGGER, "<B"), a.read(HP, "<i"))
    run.expect(kept == (0x03, 2, 61), "the load kept the Sprite's card, two Astral Daggers and the HP",
               card_daggers_hp=kept)
    got = False
    for _ in range(600):
        run.step(1)
        if b.read(FAMILIAR_PARTNER, "<I") == FAMILIAR_MAGIC:
            got = True
            break
    run.expect(got, "B has A's familiar (its copy came through the link)", loaded=a.read("g_ServantLoaded"))
    run.expect(a.read("g_ServantLoaded") != 0, "A's game loaded it", loaded=a.read("g_ServantLoaded"))


GDN_BOSS_ROOM, GDN_BEFORE_BOSS = 2 * 8, 3 * 8  # the Garden's rooms, as offsets in its table (gen/rooms.c): (21,44), and (17-20,44) left of it
SKELETON_LEADER, SKELETON_LEADER_HP = 404, 444  # its enemy record 0x194 (gen_saturn_enemies.py)


@session_scenario(starts=("gdn", "gdn"), discs=ULT)
def sotn_ultimate_skeleton_leader_together(run):
    """The Garden's boss, the Skeleton Leader, is a boss to co-op (boss.c knows Ultimate's own
    records): A walks into his room and its presence shows a boss fight, his HP is doubled for the
    duo as retail's bosses' are (Ultimate's 26 enemy records are scaled too), and B is pulled in."""
    import struct
    from link.mailbox import BOSS
    from session_m5 import wait_pulled
    from session_progress import arrive
    a, b = run.s.a, run.s.b
    run.step(60)
    arrive(run, a, 0x11, GDN_BEFORE_BOSS, 1000, 135)
    fight = None
    for i in range(1800):
        run.step(1, p1=("right", ""))
        if i % 30 == 0:
            a.write(HP, 300, "<i")
        if a.mailbox("self_presence").flags & BOSS:
            fight = i
            break
    run.expect(fight is not None, "A walks into the Skeleton Leader's room: a boss fight", room=a.mailbox("self_presence").room)
    run.step(60)
    raw = a.read_bytes("g_Entities", 0xBC * 256)
    hps = [struct.unpack_from("<h", raw, k * 0xBC + 0x3E)[0] for k in range(64, 256)
           if struct.unpack_from("<H", raw, k * 0xBC + 0x26)[0] and struct.unpack_from("<H", raw, k * 0xBC + 0x3A)[0] == SKELETON_LEADER]
    run.expect(hps and max(hps) == 2 * SKELETON_LEADER_HP, "his HP is doubled for the two of them", hp=hps)
    run.expect(wait_pulled(run, b, a, 1200) is not None, "B is pulled into the boss room",
               a=a.mailbox("self_presence").room, b=b.mailbox("self_presence").room)


@session_scenario(starts=("entrance", "entrance"), discs=ULT)
def sotn_ultimate_psp_dub_scene_together(run):
    """Ultimate's PSP dub (#52, #400): with the castle's dub the PSP's (its default), A meets Maria in
    the Alchemy Laboratory, a voiced scene; B, at the entrance, is pulled in, and both play it once
    and end it together. (Retail's scenes: maria_scene_richter_on_the_throne and the endings.)"""
    from coop_env import TOOLS
    from session_m12 import STAGE_IDS, arrive_in, scene_room, scene_together
    a, b = run.s.a, run.s.b
    for g in (a, b):
        g.host("set_rules", (0, 0, 0, 0, 0, 0x6D00))  # rules.encode_ultimate's defaults: the PSP dub
        g.write("g_CastleFlags", 0, "<B", 0x85)  # MET_MARIA_IN_NZ0: not seen yet
    run.step(30)
    dubs = [g.read(CHOICES, "<B") & 0x28 for g in (a, b)]
    run.expect(dubs == [0, 0], "both games have the PSP dub", dubs=dubs)
    flags0 = [g.read_bytes("g_CastleFlags", 0x300) for g in (a, b)]
    room, cell = scene_room("nz0", 15, TOOLS["out"].parent / "ultimate" / "src")
    arrive_in(run, a, STAGE_IDS["nz0"], room, cell, 128 - 72, 128)
    scene_together(run, "right", 1800, flags0)


PRS_SWITCH, WRP_UNLOCKS = 0xF9, 0xD0  # Ultimate's MOD_PRS_SWITCH_FLAG; castle_flags.h (bit 5: its sixth warp room)


@session_scenario(starts=("prs", "entrance"), discs=ULT)
def sotn_ultimate_prison_switch_and_warp_shared(run):
    """#400: the Cursed Prison's switch (castle flag 0xF9, unused on retail) and the sixth warp room
    (WRP_UNLOCKS bit 5, next to the Garden) are shared like any castle flag: A sets them, and B, in
    the Castle Entrance, has them."""
    a, b = run.s.a, run.s.b
    run.step(60)
    a.write("g_CastleFlags", 1, "<B", PRS_SWITCH)
    a.write("g_CastleFlags", a.read("g_CastleFlags", "<B", WRP_UNLOCKS) | 0x20, "<B", WRP_UNLOCKS)
    run.step(120)
    got = b.read("g_CastleFlags", "<B", PRS_SWITCH), b.read("g_CastleFlags", "<B", WRP_UNLOCKS) & 0x20
    run.expect(got == (1, 0x20), "B has the Prison switch on and the sixth warp room open",
               switch=got[0], warp=hex(got[1]))


@session_scenario(starts=("gdn", "gdn"), discs=ULT)
def sotn_ultimate_hell_garden_together(run):
    """#400: the reverse castle's own areas (MOD_STAGE_RGDN 0x31, the Hell Garden) are shared as the
    Underground Garden is: both arrive in one of its rooms, one game is the authority and the other
    its guest with the authority's enemies, and each sees the other there."""
    from session_progress import arrive
    from session_shared import ROLE_AUTHORITY, ROLE_GUEST, roles, stage_entities
    a, b = run.s.a, run.s.b
    for g, x in ((a, 100), (b, 160)):
        arrive(run, g, 0x31, 3 * 8, x, 128)  # its room 3, (43,19) to (46,19): room ids are byte offsets
    run.step(120)
    run.expect(a.read("g_StageId") == b.read("g_StageId") == 0x31, "both games are in the Hell Garden",
               stages=(a.read("g_StageId"), b.read("g_StageId")))
    run.expect(sorted(roles(run)) == sorted((ROLE_AUTHORITY, ROLE_GUEST)), "one is the room's authority, the other its guest",
               roles=roles(run))
    ea, eb = stage_entities(a), stage_entities(b)
    if roles(run)[0] == ROLE_GUEST:
        ea, eb = eb, ea
    run.expect(set(eb) == set(ea), "the guest's world has exactly the authority's stage entities",
               only_authority=sorted(set(ea) - set(eb))[:8], only_guest=sorted(set(eb) - set(ea))[:8], entities=len(ea))
    run.expect(a.mailbox("partner_presence").room == b.mailbox("self_presence").room, "each sees the other in the room")


# --- Where Ultimate and co-op touch the same thing (design/ultimate-coop.md "Overlaps", D243)

SYSOPT_MAGIC_AT, SYSOPT_MAGIC = 0x8016DBF0, 0x80170000  # its game_mod.h MOD_SYSOPT_ADDR, MOD_SYSOPT_MAGIC
MENU_NAV, MENU_STEP_SYSTEM = 0x8003C9A8, 0x101  # g_MenuNavigation (cursorMain; cursorSettings at 0x38), menu.h


@scenario("entrance", disc=ULT[0])
def sotn_ultimate_settings_row_hidden(run):
    """Ultimate's "Ultimate settings" row on Alucard's System screen sets the castle's choices, so co-op
    hides it (coop.c UltimateSettingsRowOff): its code's magic is cleared, and the System screen has
    retail's six rows (Up from the first lands on the sixth, not a seventh)."""
    e = run.emu
    run.step(60)
    run.expect(e.read(SYSOPT_MAGIC_AT, "<I") != SYSOPT_MAGIC, "the row's code is switched off",
               magic=hex(e.read(SYSOPT_MAGIC_AT, "<I")))
    run.step(2, "start")
    run.step(60)
    e.write(MENU_NAV, 3, "<i")  # the main box's fourth row: System
    run.step(2, "cross")
    run.step(30)
    run.expect(e.read("g_MenuStep") == MENU_STEP_SYSTEM, "the System screen is open", step=hex(e.read("g_MenuStep")))
    e.write(MENU_NAV + 0x38, 0, "<i")
    run.step(2, "up")
    run.step(10)
    rows = e.read(MENU_NAV + 0x38, "<i") + 1
    run.expect(rows == 6, "it has retail's six rows", rows=rows)
    run.step(2, "triangle")
    run.step(30)
    run.step(2, "triangle")
    run.step(60)
    run.expect(e.read(SYSOPT_MAGIC_AT, "<I") != SYSOPT_MAGIC, "and stays off once the menu closes (it reloads the file)",
               magic=hex(e.read(SYSOPT_MAGIC_AT, "<I")))


def _scene_at_maria(run):
    """A walks into Ultimate's voiced scene with Maria in the Alchemy Laboratory (MET_MARIA_IN_NZ0 cleared
    in both games); returns the frame count it took to start."""
    from coop_env import TOOLS
    from link.mailbox import CUTSCENE
    from session_m12 import STAGE_IDS, arrive_in, scene_room
    a, b = run.s.a, run.s.b
    for g in (a, b):
        g.host("set_rules", (0, 0, 0, 0, 0, 0x6D00))
        g.write("g_CastleFlags", 0, "<B", 0x85)
    room, cell = scene_room("nz0", 15, TOOLS["out"].parent / "ultimate" / "src")
    arrive_in(run, a, STAGE_IDS["nz0"], room, cell, 128 - 72, 128)
    for t in range(1800):
        run.step(1, ("right", ""))
        if a.mailbox("self_presence").flags & CUTSCENE:
            return t
    return None


def _scene_ends(run, games, limit):
    """Frames until no game in games is in a scene, or None."""
    from link.mailbox import CUTSCENE
    for t in range(limit):
        run.step(1)
        if not any(g.mailbox("self_presence").flags & CUTSCENE for g in games):
            return t
    return None


@session_scenario(starts=("entrance", "entrance"), discs=ULT)
def sotn_ultimate_scene_skip_together(run):
    """In a scene both players watch, Start is co-op's vote (#107), and on Ultimate's disc, once both
    have voted, the game's own skip ends it in both games (arrive.c EveryoneSkips, D243): one vote
    leaves it running, the second ends it in a few seconds, and the castle flags it set match."""
    from link.mailbox import CUTSCENE
    from session_m5 import wait_pulled
    a, b = run.s.a, run.s.b
    flags0 = [g.read_bytes("g_CastleFlags", 0x300) for g in (a, b)]
    run.expect(_scene_at_maria(run) is not None, "A's scene with Maria starts")
    for t in range(1200):
        run.step(1)
        if b.mailbox("self_presence").flags & CUTSCENE:
            break
    run.expect(b.mailbox("self_presence").flags & CUTSCENE, "B is pulled in and plays it too")
    run.step(60)
    run.step(2, ("start", ""))
    run.step(240)
    run.expect(all(g.mailbox("self_presence").flags & CUTSCENE for g in (a, b)), "A's vote alone doesn't end it")
    run.step(2, ("", "start"))
    took = _scene_ends(run, (a, b), 600)
    run.expect(took is not None, "B's vote ends it in both games, within 10 s", took=took)
    run.step(60)
    flags = [g.read_bytes("g_CastleFlags", 0x300) for g in (a, b)]
    diff = [i for i in range(0x300) if (flags[0][i] != flags0[0][i] or flags[1][i] != flags0[1][i])
            and flags[0][i] != flags[1][i]]
    run.expect(not diff and flags[0][0x85], "it's seen in both, and the castle flags match",
               diff=diff[:10], met_maria=flags[0][0x85])


@session_scenario(starts=("entrance", "entrance"), discs=ULT)
def sotn_ultimate_scene_skip_alone(run):
    """With the partner gone (silent), a player's own Start skips a scene with the game's own skip, as
    Ultimate alone does."""
    a, b = run.s.a, run.s.b
    for g in (a, b):
        g.partition(True)
    run.step(60)
    run.expect(_scene_at_maria(run) is not None, "A's scene with Maria starts")
    run.step(60)
    run.step(2, ("start", ""))
    took = _scene_ends(run, (a,), 600)
    run.expect(took is not None, "A's Start ends it within 10 s", took=took, vote=a.mailbox("self_presence").flip_x,
               ages=[a.mailbox("partner_age", k) for k in range(3)],
               control=a.read("g_CutsceneHasControl"))


SAVE_NAME = 0x80097B90 + STATUS_ULTIMATE_SHIFT  # g_Status.saveName: [10] the Holder's item, [11] the choices
ITEM_POTION = 0x9F


def _holders(run, count=3):
    """Both games: Saturn balance, and a Holder with a Potion, `count` of them."""
    for g in (run.s.a, run.s.b):
        g.host("set_rules", (0, 0, 0, 0, 0, 0x6D00))  # rules.encode_ultimate's defaults: Saturn balance
        g.write(SAVE_NAME + 10, ITEM_POTION, "<B")
        g.write(HAND_COUNT + ITEM_POTION, count, "<B")
    run.step(30)


def _potions(run):
    return tuple(g.read(HAND_COUNT + ITEM_POTION, "<B") for g in (run.s.a, run.s.b))


@session_scenario(starts=("entrance", "entrance"), discs=ULT)
def sotn_ultimate_holder_and_triggers(run):
    """The Holder, Ultimate's third hand on L2, with co-op: B's tap of L2 uses B's Potion, and B's body in
    A's game uses none of A's (partner.c Run: the body has no Holder item). With Spells on triggers,
    which takes L2, a lone tap of L2 still uses it, and L2 with a face button casts and uses nothing
    (spells.c LoneL2)."""
    from link.mailbox import OPT_SPELL_TRIGGERS
    a, b = run.s.a, run.s.b
    _holders(run)
    run.step(2, ("", "l2"))
    run.step(120)
    run.expect(_potions(run) == (3, 2), "B's tap of L2 uses one of B's Potions, and none of A's", potions=_potions(run))
    b.host("set_player", options=OPT_SPELL_TRIGGERS)
    run.step(30)
    run.step(3, ("", "l2"))
    run.step(120)
    run.expect(_potions(run)[1] == 1, "with Spells on triggers, a lone tap of L2 still uses it", potions=_potions(run))
    for p in ["l2"] * 6 + ["l2+square"] * 2 + ["l2"] * 6:
        run.step(1, ("", p))
    run.step(120)
    run.expect(_potions(run) == (3, 1), "L2 with Square doesn't", potions=_potions(run))


GODSPEED_FLAG, SPRINT_STEP = 0x2F0, 0x13  # its castle flag byte (found, on), and PLAYER.step while sprinting


def _sprinting(g, body=False):
    """g's player sprints (God Speed), or, with body, g's body of its partner does."""
    import struct
    if body:
        raw = g.read_bytes(symbols(ULT[0])["g_CoopSpikeBody"], 0xBC)  # partner 0's, entity 0 first
    else:
        raw = g.read_bytes("g_Entities", 0xBC)
    return struct.unpack_from("<H", raw, 0x2C)[0] == SPRINT_STEP


@session_scenario(starts=("entrance", "entrance"), discs=ULT)
def sotn_ultimate_sprint_on_partner(run):
    """The God Speed Shoes' sprint (a second step within 12 frames) with a partner: A's step and B's a
    few frames later are one step each, not a double tap, in either game (its tap timer is the body's
    own: partner.c s_Regions); then B's double tap sprints in B's game, and B's body sprints in A's."""
    a, b = run.s.a, run.s.b
    for g in (a, b):
        g.write("g_CastleFlags", 0x03, "<B", GODSPEED_FLAG)
    run.step(60)
    seen = set()
    for i in range(60):
        run.step(1, ("right" if i < 2 else "", "right" if 3 <= i < 5 else ""))
        for name, g, body in (("A", a, False), ("B", b, False), ("A's body of B", a, True), ("B's body of A", b, True)):
            if _sprinting(g, body):
                seen.add(name)
    run.expect(not seen, "one step each: nobody sprints, in either game", sprinting=sorted(seen))
    run.step(60)
    for i in range(80):
        run.step(1, ("", "right" if i < 2 or 6 <= i else ""))
        if _sprinting(a, True) and _sprinting(b):
            break
    run.expect(_sprinting(b), "B's double tap sprints")
    run.expect(_sprinting(a, True), "and A's body of B sprints too")


@session_scenario(starts=("entrance", "gdn"), discs=ULT)
def sotn_ultimate_teleport_into_garden(run):
    """Map teleport to a partner in one of Ultimate's own areas: B, in the Underground Garden, is where A
    lands, in B's room."""
    from session_travel import map_teleport, wait_arrived
    a, b = run.s.a, run.s.b
    run.step(60)
    there = b.mailbox("self_presence")
    map_teleport(run, a)
    frames = wait_arrived(run, a, there, 900)
    p = a.mailbox("self_presence")
    run.expect(frames is not None and a.read("g_StageId") == 0x11, "A lands in B's room in the Garden",
               a=(hex(p.stage), p.room_id), b=(hex(there.stage), there.room_id))


@scenario("gdn", disc=ULT[0])
def sotn_ultimate_widescreen_own_areas(run):
    """Widescreen in Ultimate's own areas, the Underground Garden and the Cursed Prison: at 21:9, an
    entity the game destroys off camera lives anywhere the wide spawner brings things in, as in
    retail's stages (widescreen_stage.c finds each stage's windows by their values)."""
    from coop_env import savestate
    from link.mailbox import WIDE_WIDTHS
    from scenarios_widescreen import DESTROY_OUT, _stage_entities, _wide
    e = run.emu
    extra = WIDE_WIDTHS[2] - 256
    bad, tried = [], []
    for name in ("gdn", "prs"):
        state = str(savestate(ULT[0], name))
        e.load_state_file(state)
        _wide(e, 2)
        ents = {s: v for s, v in _stage_entities(e).items() if v[1] & DESTROY_OUT}
        for slot, (eid, flags) in list(ents.items())[:4]:
            for x in (320 + extra - 8, -64 - extra + 8):
                e.load_state_file(state)
                _wide(e, 2)
                if _stage_entities(e).get(slot, (None,))[0] != eid:
                    continue
                at = e.entity(slot)
                e.write(at, x, "<h", 2)
                e.write(at, 0, "<i", 8)
                e.step(1)
                tried.append((name, slot))
                if _stage_entities(e).get(slot, (None,))[0] != eid:
                    bad.append((name, slot, hex(eid), x))
    run.expect(len(tried) >= 4, "entities tried in both areas", tried=tried)
    run.expect(not bad, "each lives where the wide spawner brings things in", bad=bad)


FAERIE_CARD, RELIC_ON = 0x14, 3  # RELIC_FAERIE_CARD; found and on (g_Status.relics: before saveName, as retail's)


@scenario("entrance", disc=ULT[0])
def sotn_ultimate_richter_familiar(run):
    """Report 20261206-131301 (1.5.7): on Ultimate's disc, Co-op Richter loaded a save with the
    Faerie Card on, and the game hung a second later: the faerie's entity (0xD1) ran from past the
    end of Richter's own entity table (0x00090001). As on retail's disc (familiar_faerie_potion), a
    load with a card on brings the familiar out, and the game runs on."""
    from scenarios_m8 import mailbox, reload_as
    e, mb = run.emu, mailbox(run)
    e.write(0x80097964 + FAERIE_CARD, RELIC_ON, "<B")
    reload_as(run, mb, 1)
    timer = e.read("g_Timer")
    run.step(300)
    familiar = [(s, hex(e.read("g_Entities", "<I", s * 0xBC + 0x28))) for s in range(4, 64)
                if 0xD0 <= e.read("g_Entities", "<H", s * 0xBC + 0x26) < 0xE0]
    run.expect(e.read("g_Timer") - timer > 250, "the game runs on", timer=(timer, e.read("g_Timer")))
    run.expect(familiar and all(int(u, 16) >> 24 == 0x80 for _, u in familiar),
               "the faerie comes out, running her own code", familiar=familiar)


ENGINE_MENU = 2


@scenario("entrance", disc=ULT[0])
def sotn_ultimate_pause_in_a_scene_fight(run):
    """Report 20261208-213150 (1.5.9): in Ultimate's fight with Saturn Maria, which keeps the game's scene
    flag on, pausing flashed between the menu and the fight, in slow motion, until save and quit.
    Start there was the scene-skip vote, given back every 8 frames (D243): it opened the menu and
    closed it again, over and over. Start opens the menu, it stays open, and Start closes it."""
    e = run.emu
    control = symbols(ULT[0]).get("g_CutsceneHasControl", 0x8003C704)

    def frames(n, pad=0):
        seen = []
        for i in range(n):
            e.write(control, 1)  # the fight's scene flag, on throughout
            run.step(1, pad if i < 2 else 0)
            seen.append(e.read("g_GameEngineStep"))
        return seen
    frames(60)
    opened = frames(240, "start")
    run.expect(ENGINE_MENU in opened, "Start opens the menu", steps=opened[::8])
    first = opened.index(ENGINE_MENU) if ENGINE_MENU in opened else 0
    run.expect(all(s == ENGINE_MENU for s in opened[first + 30:]), "and it stays open", steps=opened[::8])
    closed = frames(300, "start")
    run.expect(closed[-200:].count(ENGINE_MENU) == 0, "Start closes it, and it stays closed", steps=closed[::8])
