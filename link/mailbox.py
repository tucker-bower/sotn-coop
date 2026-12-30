"""The game <-> host mailbox in RAM. Mirrors module/link.h: keep the two in sync."""

import struct
from dataclasses import astuple, dataclass

COOP_MAGIC = 0x504F4F43  # 'COOP'
LINK_VERSION = 18
# Hand weapons (link.h's CoopWeapon, module/weapons.c), in the 8MB, outside g_CoopLink
WEAPON_SELF, WEAPON_PARTNER, WEAPON_HAND_SIZE = 0x80710000, 0x80720000, 0x8000
WEAPON_MAGIC, WEAPON_SIZE = 0x534E5057, 0x7320
# Familiars (link.h's CoopFamiliar, module/familiar.c, M13 step 4)
FAMILIAR_SELF, FAMILIAR_PARTNER = 0x807C0000, 0x807E0000
FAMILIAR_MAGIC, FAMILIAR_SIZE = 0x4C4D4146, 0x10420
# M13: the partner's status for its body (link.h's CoopStatus): g_Status's two ranges
STATUS_PARTNER, STATUS_MAGIC = 0x80730000, 0x53544154
STATUS_A_RETAIL, STATUS_A_SIZE, STATUS_B_RETAIL, STATUS_B_SIZE = 0x80097B9C, 0x4C, 0x80097BFC, 0x34
STATUS_RANGES = ((STATUS_A_RETAIL, STATUS_A_SIZE), (STATUS_B_RETAIL, STATUS_B_SIZE))  # retail's
STATUS_HP = 0x80097BA0  # g_Status.hp (retail's)
# SOTN Ultimate's game (CoopLink.build, design/ultimate-coop.md): g_Status from saveName on is 0x14 later
BUILD, BUILD_ULTIMATE, STATUS_ULTIMATE_SHIFT = 0x225C6, 1, 0x14


def status_ranges(build):
    shift = STATUS_ULTIMATE_SHIFT if build & BUILD_ULTIMATE else 0
    return tuple((a + shift, n) for a, n in STATUS_RANGES)
# Rollback (#86, link.h's CoopRollIn): each partner's buttons by frame, in the 16 MB, 0x100 apart
ROLL_ADDR, ROLL_MAGIC, ROLL_PADS, ROLL_GUESSES, ROLL_SIZE, ROLL_HP_NONE = 0x80800000, 0x4C4C4F52, 32, 16, 0xC0, 0xFFFF
_ROLL = struct.Struct("<IIIII32H32HI16HIhh")
ROLL_SNAP_ADDR = ROLL_ADDR + 0x3F0  # a guest's copies (#292): the snapshot's frame, and its sender's now

# M17 (3+ players): partners 1 and 2 (link.h's CoopPartnerIn, CoopLink.more) and their copies in the
# 8 MB; partner 0 is the fields and addresses above.
COOP_PARTNERS = 3
MORE, MORE_SIZE = 0x225C8, 0x8E0
_MORE = {"presence": 0, "age": 0x2C, "pad": 0x30, "sprites": 0x34, "prims": 0x218, "hits": 0x81C}


def weapon_partner(k, hand):
    """Where partner k's copy of that hand's weapon goes (link.h WEAPON_MORE_ADDR)."""
    if k == 0:
        return WEAPON_PARTNER + hand * WEAPON_HAND_SIZE
    return 0x80731000 + hand * 0x7400 if k == 1 else (0x80572000 if hand else 0x806F2000)


def familiar_partner(k):
    return (FAMILIAR_PARTNER, 0x806D0000, 0x806E1000)[k]


def status_partner(k):
    return STATUS_PARTNER + k * 0x100

IN_PLAY, SPRITE, PAUSED, BUSY, DEAD, BOSS, CUTSCENE, CS_FOLLOWER = 1, 2, 4, 8, 16, 32, 64, 128  # CoopPresence.flags

_PRESENCE = struct.Struct("<BBBBHHhhhhhHHHIHhhHhhBBH")  # CoopPresence, 0x2C bytes
ROLE_NONE, ROLE_AUTHORITY, ROLE_GUEST = 0, 1, 2
_HEADER = struct.Struct("<III")                # magic, version, heartbeat
SELF, PARTNER = 0x0C, 0x38                     # offsets in CoopLink
PARTNER_AGE = 0x64
OUT_RING, IN_RING, DROPPED = 0x68, 0x870, 0x1078
RING_SIZE, EVENT_SIZE = 256, 8                 # CoopRing: u32 head, u32 tail, CoopEvent[256]
EV_FLAG, EV_MAP, EV_ITEM, EV_GRANT, EV_GOLD = 1, 2, 3, 4, 5
EV_HIT, EV_HIT2, EV_SPAWN, EV_SPAWN2, EV_SPAWN3, EV_RECORD, EV_TAKEN, EV_EXP = 6, 7, 8, 9, 10, 11, 12, 13
EV_USED = 14  # M13: an item used up (the fairy revive's Life Apple)
EV_KILLED = 15  # a boss died in that game, the partner's dies too (Richter)
EV_ROOMKILLS = 16  # a new guest's kill list: what it killed before the room was shared (#452)
# What a guest's game did to the room it shares (module/shared.c): only for the game running that room (M17)
ROOM_EVENTS = frozenset((EV_HIT, EV_HIT2, EV_SPAWN, EV_SPAWN2, EV_SPAWN3, EV_TAKEN, EV_ROOMKILLS))
FLIP_TELEPORT_IN = 0x80  # Presence.flip_x bit 7: just came in by teleport (a revive; M13)
CMD, CMD_DONE, SAVE_SEQ, SAVE_OUT, SAVE_IN = 0x107C, 0x108C, 0x1090, 0x1094, 0x2260
SAVE_DATA_SIZE = 0x11CC
CMD_ARRIVE, CMD_LOAD_SAVE, CMD_SAVE_NOW, CMD_GAME_OVER = 1, 2, 3, 4
_COMMAND = struct.Struct("<IHHHhhH")
SAVE_BLOCK, CARD_RESULT, RANK = 0x342C, 0x3430, 0x3434
SNAP_OUT_SEQ, SNAP_OUT, SNAP_IN_SEQ, SNAP_IN = 0x3438, 0x3440, 0x12440, 0x12448  # size word follows each seq
CONTROL = 0x21448
CHARACTER, OPTIONS, PAD_EXTRA = 0x2144C, 0x21450, 0x21454  # host writes (M8)
SELF_SPRITES, PARTNER_SPRITES = 0x21458, 0x2163C  # u32 count, then CoopSprite[24] (0x14 each): sprites.c (M12)
SPRITE_SIZE, N_SPRITES = 0x14, 24
SELF_PRIMS, PARTNER_PRIMS = 0x21820, 0x21E24  # u32 count, then Primitive[32] less next (0x30 each)
SELF_PAD, PARTNER_PAD = 0x22428, 0x2242C  # M13: each player's buttons, with the presence
PRIM_SIZE, N_PRIMS = 0x30, 32
SELF_HITS, PARTNER_HITS = 0x22430, 0x224F4  # M15: u32 count, then CoopHit[16] (0xC each): pvp.c
HIT_SIZE, N_HITS = 0xC, 16
RULES = 0x225B8  # the castle's rules (D162): u32 RULE_* bits, then u16 exp, dealt, taken, enemy HP for one player (#316), two pads
_RULES = struct.Struct("<IHHHHH")  # ..., enemyHpPct, ultimate (the u16 after them is the game's: CoopLink.build)
RULE_NO_SHARED_LEVEL, RULE_NO_SHARED_GOLD, RULE_NO_REVIVE, RULE_NO_FAERIE_REVIVE = 0x001, 0x002, 0x004, 0x008
RULE_NO_BOSS_PULL, RULE_NO_SCENE_PULL, RULE_NO_NEAR_TARGET, RULE_NO_MAP_TELEPORT = 0x010, 0x020, 0x040, 0x080
RULE_NO_OFFHAND, RULE_NO_FAMILIARS, RULE_BAT_CARRY = 0x100, 0x200, 0x400  # RULE_BAT_CARRY: on when set
RULE_NO_GEAR_EFFECTS = 0x800  # Richter and Maria: Healing Mail and Blood Cloak do nothing for them
RULE_SAVE_HEALS = 0x1000  # on when set: a partner's save at a coffin restores your HP and MP too (#301)
RULE_NO_DIVE_KICK = 0x2000  # Richter: no dive kick (#433)
RULE_NO_WHIP_AIM = 0x4000  # Richter: the whip straight ahead only (#439)
RULE_NO_SUBWPN_CIRCLE = 0x8000  # Richter: sub-weapons on Up + Square, not Up + Circle (#37)
OPT_NO_GROWTH, OPT_NO_RELIC_MOVES, OPT_NO_AIR_JUMPS = 0x01000000, 0x02000000, 0x04000000  # to the player overlays too
OPT_NO_ALUCARD_STATS = 0x08000000  # Richter and Maria: STR, INT, defense and resistances don't count (#160)
CHAR_ALUCARD, CHAR_RICHTER, CHAR_MARIA, CHAR_ULT_MARIA, CHAR_SAT_MARIA, CHAR_ULT_RICHTER = 0, 1, 2, 3, 4, 5
OPT_SHORTCUTS = 1  # options: one-button moves (design/M8b §3.2)
OPT_PARTNER_SIM = 2  # options: M13 spike, the partner simulated by the game's player code (module/partner.c)
OPT_ALUCARD_HUD = 4  # options: Richter and Maria use Alucard's health bar (module/character.c)
OPT_NO_TINT = 0x20000000  # options: two of a kind aren't told apart by a tint (module/partner.c)
OPT_SPELL_TRIGGERS = 0x40000000  # options: spells on R2 or L2 and a face button (module/spells.c)
OPT_PARTNER_HP = 0x80000000  # options: the partner's health under this player's (issue 106)
OPT_WIDE_SHIFT, OPT_WIDE_MASK = 3, 0x18  # options: the screen's shape, 0-2 (WIDE_SHAPES): module/widescreen.c
WIDE_SHAPES = ("4:3", "16:9", "21:9")
WIDE_WIDTHS = (256, 294, 392)  # the game's view, in its pixels, for each: 207 lines of it shown wide (design/M19-widescreen.md)
WIDE_LINES = 207
OPT_SPELL_SHIFT = 8  # options: Alucard's spell per right-stick direction (up, right, down, left), 4 bits each: SpellIds + 1
SPELLS = ("Dark Metamorphosis", "Summon Spirit", "Hellfire", "Tetra Spirit", None, "Soul Steal", None, "Sword Brothers")


FLIP_SKIP_VOTE = 0x20  # CoopPresence.flip_x: this player asked to skip the cutscene (module/arrive.c)
FLIP_LOADING = 0x04  # CoopPresence.flip_x: between stages or mid-teleport (module/arrive.c)
FLIP_BAT, FLIP_CARRIED = 0x10, 0x08  # CoopPresence.flip_x: a bat that can be held, and being carried (module/carry.c)
SCENE_SPEED = 8        # frames a scene runs per frame shown, with both players asking


def scene_speed(presences, solo):
    """How fast a game's scene runs: fast when every player in it asked to skip (issue 107)."""
    scene = [p for p in presences if p.flags & CUTSCENE]
    return SCENE_SPEED if scene and (solo or len(scene) >= 2) and all(p.flip_x & FLIP_SKIP_VOTE for p in scene) else 1


def online_scene_speed(me, partner):
    """scene_speed for an online game: its speed-up is its own, so a partner in no scene (still in
    the castle while this one plays the Prologue: 1.4.0 report 20261121-012811), or not linked
    (None), doesn't hold it back. One in a scene too votes as on the couch."""
    in_scene = partner is not None and partner.flags & CUTSCENE
    return scene_speed([me] + ([partner] if in_scene else []), not in_scene)


def spell_options(spells):
    """OPT_* bits for four spell ids (or None) on the right stick: up, right, down, left."""
    return sum(((s + 1) if s is not None else 0) << (OPT_SPELL_SHIFT + 4 * k) for k, s in enumerate(spells))


CHAR_BLOB_ADDR, CHAR_BLOB_MAGIC = 0x80300000, 0x52414843  # CharBlob (module/link.h)
CONTROL_MUTE_MUSIC = 1
CONTROL_NO_AGGRO = 2
CONTROL_AGGRO_SHIFT = 8  # bits 8-15: a boss's chance (of 256) to switch target, 0 = 128
CONTROL_PARTNER_VOL_SHIFT = 16  # bits 16-23: the partner's sounds, % of their volume (0 = 60; M13)
CONTROL_PVP = 0x1000000  # the host's PvP setting: the partner's attacks hurt (M15)
CONTROL_HOLD = 0x2000000  # the app has a box up (F9's report): the game holds still, as paused (#192)
SNAP_MAX = 0xF000
CARD_OK = 6  # the save room's card state machine: 6 = saved, 7-11 = card errors


@dataclass
class Presence:
    flags: int = 0
    character: int = 0
    flip_x: int = 0
    blend_mode: int = 0
    stage: int = 0
    z_priority: int = 0
    room_left: int = 0
    room_top: int = 0
    x: int = 0
    y: int = 0
    anim_set: int = 0
    anim_cur_frame: int = 0
    palette: int = 0
    draw_flags: int = 0
    frame: int = 0
    room_id: int = 0
    ground_x: int = 0
    ground_y: int = 0
    room_frames: int = 0
    scroll_x: int = 0
    scroll_y: int = 0
    role: int = 0
    stand_slot: int = 0  # a guest: 1 + the stage slot of the solid it stands on, or 0 (issue 98)
    aggro_switches: int = 0  # bosses switching to/from the partner so far (tests); bits 14-15: wide
    pad: int = 0  # M13: the player's buttons this frame (CoopLink.selfPad), sent beside the struct

    SIZE = _PRESENCE.size

    def pack(self):
        return _PRESENCE.pack(*astuple(self)[:-1])

    @classmethod
    def unpack(cls, data):
        return cls(*_PRESENCE.unpack(data[:cls.SIZE]))

    @property
    def room(self):
        return self.stage, self.room_left, self.room_top

    @property
    def wide(self):
        """The player's screen shape (WIDE_SHAPES), in aggro_switches' top two bits."""
        return self.aggro_switches >> 14


class Mailbox:
    """g_CoopLink in one game's RAM, through an adapter. Only touch it between frames."""

    def __init__(self, adapter, address):
        self.adapter, self.address = adapter, address
        emu = getattr(adapter, "emu", None)
        if emu is not None and hasattr(emu, "pad_extra_addr"):  # the harness: pads carry rs_* too
            emu.pad_extra_addr = address + PAD_EXTRA

    def header(self):
        return _HEADER.unpack(self.adapter.read_bytes(self.address, _HEADER.size))

    def ready(self):
        magic, version, _ = self.header()
        return magic == COOP_MAGIC and version == LINK_VERSION

    def heartbeat(self):
        return self.header()[2]

    def self_presence(self):
        p = Presence.unpack(self.adapter.read_bytes(self.address + SELF, Presence.SIZE))
        p.pad = struct.unpack("<I", self.adapter.read_bytes(self.address + SELF_PAD, 4))[0]
        return p

    def _p(self, k, field):
        """The address of partner k's field (presence, age, pad, sprites, prims, hits)."""
        if k == 0:
            return self.address + {"presence": PARTNER, "age": PARTNER_AGE, "pad": PARTNER_PAD,
                                   "sprites": PARTNER_SPRITES, "prims": PARTNER_PRIMS, "hits": PARTNER_HITS}[field]
        return self.address + MORE + (k - 1) * MORE_SIZE + _MORE[field]

    def partner_presence(self, k=0):
        p = Presence.unpack(self.adapter.read_bytes(self._p(k, "presence"), Presence.SIZE))
        p.pad = struct.unpack("<I", self.adapter.read_bytes(self._p(k, "pad"), 4))[0]
        return p

    def partner_age(self, k=0):
        return struct.unpack("<I", self.adapter.read_bytes(self._p(k, "age"), 4))[0]

    def self_sprites(self):
        """This game's sprites for the partner (sprites.c): raw CoopSprite records."""
        n = min(struct.unpack("<I", self.adapter.read_bytes(self.address + SELF_SPRITES, 4))[0], N_SPRITES)
        return self.adapter.read_bytes(self.address + SELF_SPRITES + 4, n * SPRITE_SIZE) if n else b""

    def self_prims(self):
        """This game's attack primitives for the partner (sprites.c)."""
        n = min(struct.unpack("<I", self.adapter.read_bytes(self.address + SELF_PRIMS, 4))[0], N_PRIMS)
        return self.adapter.read_bytes(self.address + SELF_PRIMS + 4, n * PRIM_SIZE) if n else b""

    def write_partner_prims(self, data, k=0):
        n = min(len(data) // PRIM_SIZE, N_PRIMS)
        if n:
            self.adapter.write_bytes(self._p(k, "prims") + 4, data[:n * PRIM_SIZE])
        self.adapter.write_bytes(self._p(k, "prims"), struct.pack("<I", n))

    def self_hits(self):
        """This game's player's attack hitboxes for the partner (pvp.c, M15): raw CoopHit records."""
        n = min(struct.unpack("<I", self.adapter.read_bytes(self.address + SELF_HITS, 4))[0], N_HITS)
        return self.adapter.read_bytes(self.address + SELF_HITS + 4, n * HIT_SIZE) if n else b""

    def write_partner_hits(self, data, k=0):
        n = min(len(data) // HIT_SIZE, N_HITS)
        if n:
            self.adapter.write_bytes(self._p(k, "hits") + 4, data[:n * HIT_SIZE])
        self.adapter.write_bytes(self._p(k, "hits"), struct.pack("<I", n))

    def partner_sprite_count(self, k=0):
        return struct.unpack("<I", self.adapter.read_bytes(self._p(k, "sprites"), 4))[0]

    def write_partner_sprites(self, data, k=0):
        n = min(len(data) // SPRITE_SIZE, N_SPRITES)
        if n:
            self.adapter.write_bytes(self._p(k, "sprites") + 4, data[:n * SPRITE_SIZE])
        self.adapter.write_bytes(self._p(k, "sprites"), struct.pack("<I", n))

    # --- hand weapons (module/weapons.c): each game's copy, and the partner's -----------------
    def self_weapon_seq(self, hand):
        """(magic ok, seq) of this game's copy of that hand's weapon."""
        magic, seq = struct.unpack("<II", self.adapter.read_bytes(WEAPON_SELF + hand * WEAPON_HAND_SIZE, 8))
        return magic == WEAPON_MAGIC, seq

    def self_weapon(self, hand):
        return self.adapter.read_bytes(WEAPON_SELF + hand * WEAPON_HAND_SIZE, WEAPON_SIZE)

    def write_partner_weapon(self, hand, blob, k=0):
        """The partner's copy (header last: the game checks its magic)."""
        if len(blob) != WEAPON_SIZE:
            return
        base = weapon_partner(k, hand)
        self.adapter.write_bytes(base + 0x20, blob[0x20:])
        self.adapter.write_bytes(base, blob[:0x20])

    # --- familiars (module/familiar.c): each game's copy, and the partner's ---------------------
    def self_familiar_seq(self):
        """(magic ok, seq) of this game's copy of its familiar."""
        magic, seq = struct.unpack("<II", self.adapter.read_bytes(FAMILIAR_SELF, 8))
        return magic == FAMILIAR_MAGIC, seq

    def self_familiar(self):
        return self.adapter.read_bytes(FAMILIAR_SELF, FAMILIAR_SIZE)

    def write_partner_familiar(self, blob, k=0):
        """The partner's copy (header last: the game checks its magic)."""
        if len(blob) != FAMILIAR_SIZE:
            return
        self.adapter.write_bytes(familiar_partner(k) + 0x20, blob[0x20:])
        self.adapter.write_bytes(familiar_partner(k), blob[:0x20])

    def build(self):
        """The game the module is built into: BUILD_* bits (0: retail's)."""
        return struct.unpack("<H", self.adapter.read_bytes(self.address + BUILD, 2))[0]

    def status_ranges(self):
        """g_Status's two ranges in this game (kept once the module is resident and says its build)."""
        if getattr(self, "_ranges", None) is None:
            if not self.ready():
                return STATUS_RANGES
            self._ranges = status_ranges(self.build())
        return self._ranges

    def self_hp(self):
        """This game's player's HP (g_Status.hp), for the partner's rollback of its body."""
        return struct.unpack("<i", self.adapter.read_bytes(self.status_ranges()[0][0] + 4, 4))[0]

    def self_status(self):
        """This game's player status (stats, level, equipment): g_Status's two ranges."""
        return b"".join(self.adapter.read_bytes(a, n) for a, n in self.status_ranges())

    def write_partner_status(self, blob, k=0):
        """The partner's status, for its body (module/partner.c); magic last."""
        if len(blob) != sum(n for _, n in STATUS_RANGES):
            return
        self.adapter.write_bytes(status_partner(k) + 4, blob)
        self.adapter.write_bytes(status_partner(k), struct.pack("<I", STATUS_MAGIC))

    def write_roll(self, roll, k=0):
        """Partner k's buttons by frame for its body's rollback (module/partner.c), or None (no
        rollback: the body runs on the presence's buttons). roll: link/rollback.py's Roll. The
        magic goes last."""
        at = ROLL_ADDR + k * 0x100
        if roll is None:
            self.adapter.write_bytes(at, struct.pack("<I", 0))
            return
        newest = roll.newest
        pads, hps, known = [0] * ROLL_PADS, [ROLL_HP_NONE] * ROLL_PADS, 0
        for f, (pad, hp) in roll.inputs.items():
            if 0 <= newest - f < ROLL_PADS:
                pads[f % ROLL_PADS] = pad & 0xFFFF
                hps[f % ROLL_PADS] = ROLL_HP_NONE if hp is None else max(0, min(0xFFFE, hp))
                known |= 1 << (f % ROLL_PADS)
        guesses, guessed = [0] * ROLL_GUESSES, 0
        for f, pad in roll.guesses.items():
            if 0 < f - newest < ROLL_GUESSES:
                guesses[f % ROLL_GUESSES] = pad & 0xFFFF
                guessed |= 1 << (f % ROLL_GUESSES)
        sf, (sx, sy) = roll.sprite
        blob = _ROLL.pack(ROLL_MAGIC, newest & 0xFFFFFFFF, roll.target & 0xFFFFFFFF, roll.played & 0xFFFFFFFF, known,
                          *pads, *hps, guessed, *guesses, sf & 0xFFFFFFFF, sx, sy)
        self.adapter.write_bytes(at + 4, blob[4:])
        self.adapter.write_bytes(at, blob[:4])

    def write_snap_clock(self, frame, now):
        """With a snapshot written online: the authority's frame it was taken at, and its frame
        now (module/shared.c Extrapolate). (0, 0): not online, copies as the snapshot has them."""
        self.adapter.write_bytes(ROLL_SNAP_ADDR, struct.pack("<II", frame & 0xFFFFFFFF, now & 0xFFFFFFFF))

    def write_partner(self, presence, k=0):
        self.adapter.write_bytes(self._p(k, "presence"), presence.pack())
        self.adapter.write_bytes(self._p(k, "pad"), struct.pack("<I", presence.pad))
        self.adapter.write_bytes(self._p(k, "age"), struct.pack("<I", 0))

    # --- event rings (module/link.h). Each event is its raw 8 bytes: the host only relays them.

    def _ring(self, offset):
        return struct.unpack("<II", self.adapter.read_bytes(self.address + offset, 8))

    def take_events(self):
        """Everything the game wrote to its out ring since last time, as raw 8-byte events."""
        head, tail = self._ring(OUT_RING)
        if (head - tail) & 0xFFFFFFFF > RING_SIZE:  # never the game's doing: the ring holds RING_SIZE
            tail = (head - RING_SIZE) & 0xFFFFFFFF
        out = []
        while tail != head:
            slot = self.address + OUT_RING + 8 + (tail % RING_SIZE) * EVENT_SIZE
            out.append(self.adapter.read_bytes(slot, EVENT_SIZE))
            tail = (tail + 1) & 0xFFFFFFFF
        self.adapter.write_bytes(self.address + OUT_RING + 4, struct.pack("<I", tail))
        return out

    def give_events(self, events):
        """Writes as many events as fit into the game's in ring; returns how many."""
        head, tail = self._ring(IN_RING)
        n = 0
        for ev in events:
            if head - tail >= RING_SIZE:
                break
            slot = self.address + IN_RING + 8 + (head % RING_SIZE) * EVENT_SIZE
            self.adapter.write_bytes(slot, ev)
            head = (head + 1) & 0xFFFFFFFF
            n += 1
        self.adapter.write_bytes(self.address + IN_RING, struct.pack("<I", head))
        return n

    def dropped(self):
        return struct.unpack("<I", self.adapter.read_bytes(self.address + DROPPED, 4))[0]

    # --- commands (host -> game) and saves (module/link.h, design/M3)

    def command(self, type, stage=0, room_id=0, x=0, y=0):
        """Issues a command; returns its seq. The game sets cmdDone = seq when it's done."""
        seq = struct.unpack("<I", self.adapter.read_bytes(self.address + CMD, 4))[0] + 1
        self.adapter.write_bytes(self.address + CMD, _COMMAND.pack(seq, type, stage, room_id, x, y, 0))
        return seq

    def command_done(self):
        return struct.unpack("<I", self.adapter.read_bytes(self.address + CMD_DONE, 4))[0]

    def save_seq(self):
        return struct.unpack("<I", self.adapter.read_bytes(self.address + SAVE_SEQ, 4))[0]

    def save_out(self):
        return self.adapter.read_bytes(self.address + SAVE_OUT, SAVE_DATA_SIZE)

    def put_save(self, blob):
        assert len(blob) == SAVE_DATA_SIZE
        self.adapter.write_bytes(self.address + SAVE_IN, blob)

    def save_block(self):
        return struct.unpack("<I", self.adapter.read_bytes(self.address + SAVE_BLOCK, 4))[0]

    def card_result(self):
        return struct.unpack("<I", self.adapter.read_bytes(self.address + CARD_RESULT, 4))[0]

    # --- shared rooms (design/M4)

    def set_control(self, bits):
        self.adapter.write_bytes(self.address + CONTROL, struct.pack("<I", bits))

    def control(self):
        return struct.unpack("<I", self.adapter.read_bytes(self.address + CONTROL, 4))[0]

    # --- characters and per-player settings (design/M8, M8b)

    def set_character(self, character):
        """CHAR_*: the character this game's player plays, from the game's next load."""
        self.adapter.write_bytes(self.address + CHARACTER, struct.pack("<I", character))

    def set_options(self, bits):
        self.adapter.write_bytes(self.address + OPTIONS, struct.pack("<I", bits))

    def set_pad_extra(self, bits):
        self.adapter.write_bytes(self.address + PAD_EXTRA, struct.pack("<I", bits))

    def set_rules(self, off=0, exp=0, dealt=0, taken=0, enemy_hp=0, ultimate=0):
        """The castle's rules (launcher/rules.py's encode()): all zero is the game as we built it.
        enemy_hp: for one player; the game multiplies it by its players (#316). ultimate: SOTN
        Ultimate's choices (rules.encode_ultimate: the bits it decides << 8, their values); retail's
        game ignores it."""
        self.adapter.write_bytes(self.address + RULES, _RULES.pack(off, exp, dealt, taken, enemy_hp, ultimate))

    def rules(self):
        return _RULES.unpack(self.adapter.read_bytes(self.address + RULES, _RULES.size))[:5]

    def set_rank(self, rank):
        self.adapter.write_bytes(self.address + RANK, struct.pack("<I", rank))

    def snapshot_out(self):
        """(seq, bytes) of this game's latest room snapshot (it's the authority)."""
        seq, size = struct.unpack("<II", self.adapter.read_bytes(self.address + SNAP_OUT_SEQ, 8))
        return seq, self.adapter.read_bytes(self.address + SNAP_OUT, min(size, SNAP_MAX)) if seq else b""

    def snapshot_in_seq(self):
        return struct.unpack("<I", self.adapter.read_bytes(self.address + SNAP_IN_SEQ, 4))[0]

    def put_snapshot(self, data):
        seq, _ = struct.unpack("<II", self.adapter.read_bytes(self.address + SNAP_IN_SEQ, 8))
        data = data[:SNAP_MAX]  # the size the game reads is never more than what was written
        self.adapter.write_bytes(self.address + SNAP_IN, data)
        self.adapter.write_bytes(self.address + SNAP_IN_SEQ, struct.pack("<II", seq + 1, len(data)))



class Partners:
    """One game's mailbox shared by its links to several partners (M17, 3+ players): a Host per
    partner, each given view(k). The game's out ring is read once and every view gets each event;
    what a view writes about its partner goes to partner k's fields and copies."""

    _PARTNER = {"partner_presence", "partner_age", "write_partner", "write_partner_prims", "write_partner_hits",
                "partner_sprite_count", "write_partner_sprites", "write_partner_weapon", "write_partner_familiar",
                "write_partner_status", "write_roll"}

    def __init__(self, mailbox):
        self.mailbox = mailbox
        self._pending = {}

    def view(self, k):
        if not 0 <= k < COOP_PARTNERS:
            raise ValueError(f"partner {k}: a game shows {COOP_PARTNERS} at most")
        self._pending.pop(k, None)  # a new link: nothing from before it
        return _PartnerView(self, k)

    def drop(self, k):
        """Partner k's link is gone: its events aren't kept for whoever comes next."""
        self._pending.pop(k, None)

    def _take_events(self, k):
        self._pending.setdefault(k, [])  # from its first frame on
        fresh = self.mailbox.take_events()
        for pending in self._pending.values():
            pending += fresh
        mine, self._pending[k] = self._pending[k], []
        return mine


class _PartnerView:
    def __init__(self, partners, k):
        self._partners, self.k = partners, k

    def take_events(self):
        return self._partners._take_events(self.k)

    def __getattr__(self, name):
        attr = getattr(self._partners.mailbox, name)
        if name in Partners._PARTNER:
            return lambda *a, **kw: attr(*a, k=self.k, **kw)
        return attr
