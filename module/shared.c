// Shared rooms: the same enemies for both players (design/M4-shared-rooms.md).
//
// When both players are in the same room with their cameras close, the player who entered first
// is the room's AUTHORITY: its game runs the room as normal and, after each update, writes a
// snapshot of the room (stage entities, the primitives they draw with, the stage overlay's BSS).
// The other game is the GUEST: its own stage update and layout spawner are switched off, and
// before each update it copies the latest snapshot in, shifted to its own camera. It still runs
// its own player and hit detection: enemies hurt the guest natively, and what the guest's
// attacks did to the copies goes back to the authority as hit events.
//
// The enemy targeting helpers of every stage are patched to aim at the nearer player.
#define COOP_MODULE
#include <game.h>
#include "link.h"
#include "overlay_table.h"
#include "boss.h"
#include "progress.h"
#include "shared.h"
#include "arrive.h"
#include "character.h"
#include "solid.h"
#include "vram.h"
#include <sfx.h>

s32 AllocPrimitives(u8 type, s32 count); // DRA
void FreePrimitives(s32 index);          // DRA
void DestroyEntity(Entity* entity);      // DRA
void FlushCache(void);                   // main.exe

#define STAGE_SLOTS (TOTAL_ENTITY_COUNT - STAGE_ENTITY_START)
#define ABS(x) ((x) < 0 ? -(x) : (x))
#define ROLE_SETTLE 4      // frames a role change must hold before it happens
#define MAX_PRIMS_PER_ENTITY 64
#define MAX_CHAIN MAX_PRIM_COUNT // no chain is longer: stops the count on a looped one
#define CAMERA_NEAR 256    // shared only while the cameras are within a screen of each other...
// ...and vertically within half a screen: the stage's code keeps entities alive and moving only to
// 64 px past its screen (src/st/st_update.h), and nothing widens that up and down. A screen apart,
// the guest saw the authority's world end: doors and relics never there, enemies frozen (#355).
// Half a screen still lets a player who arrives or falls beside the partner join their room at
// once (at 64, one fell through the partner's lift, which in its own world was elsewhere); the
// guest's bottom or top 64 px can then miss an entity. Across, the authority's windows are
// widened to the guest's camera (SharedStageExtra).
#define CAMERA_NEAR_Y 128
#define CAMERA_JOIN_Y 112  // a little closer to start sharing than to stay: no flapping at the edge
#define STAGE_EXTRA_STEP 32 // the widening in steps: each new width patches the stage's code
#define UI_PRIORITY 0x1E0  // primitives from here up are screen-space UI (message boxes, 0x1FC+)
#define STAGE_CODE 0x80180000 // stage overlays load here (each starts with its Overlay table)

typedef struct {
    u16 stage;
    s16 roomLeft, roomTop;
    s16 scrollX, scrollY;
    u16 nEntities;
    u16 bssSize;
    u16 nSolid; // GetPlayerCollisionWith calls follow the VRAM uploads (solid.c)
    u32 killed[8]; // g_unkGraphicsStruct.D_80097428: the room's layout entities already killed
    u16 fgTiles;   // the room's foreground tile layer follows (after the BSS), or 0: unchanged
    u16 vramBytes; // then the stage's VRAM uploads this frame (vram.c)
    u16 nSfx;      // after the solid calls: the sounds the stage's entities asked for this frame
} SnapHeader;

// The stage's sounds (#294): a guest doesn't run the room's enemies, whose code asks for their
// sounds, so it heard none of them (a boss fought together was silent in one game). The
// authority's stage update is wrapped to note what it adds to DRA's sound ring, and the guest
// adds the same to its own.
#define STAGE_SFX_MAX 8
#define SFX_RING 0x100
extern SfxRingBufferItem g_SfxRingBuffer[SFX_RING]; // DRA
extern s16 g_sfxRingBufferWritePos;                 // DRA
static SfxRingBufferItem s_StageSfx[STAGE_SFX_MAX];
static s32 s_NStageSfx;

static void AuthorityStageUpdate(void) {
    s16 pos = g_sfxRingBufferWritePos;

    ((const Overlay*)0x80180000)->Update();
    for (; pos != g_sfxRingBufferWritePos && s_NStageSfx < STAGE_SFX_MAX; pos = (pos + 1) & (SFX_RING - 1)) {
        s_StageSfx[s_NStageSfx++] = g_SfxRingBuffer[pos];
    }
}

static void PlayStageSfx(const u8* r, s32 n) {
    SfxRingBufferItem it;

    for (; n > 0; n--, r += sizeof(SfxRingBufferItem)) {
        __builtin_memcpy(&it, r, sizeof(it));
        g_SfxRingBuffer[g_sfxRingBufferWritePos] = it;
        g_sfxRingBufferWritePos = (g_sfxRingBufferWritePos + 1) & (SFX_RING - 1);
    }
}

// The room's foreground tiles: doors, breakable walls and the like change them (and so what's
// solid). The guest doesn't run those, so it gets the authority's tiles: a door closed in the
// authority's world is closed for the guest too (M5: the guest walked out of a boss room).
#define FG_RESEND 60 // frames: also send the unchanged layer this often
#define FG_MAX 0x2000 // tiles; bigger rooms aren't sent
static u32 s_FgSum;
static u16 s_FgAge;

static s32 FgTiles(void) {
    s32 n = g_Tilemap.hSize * 16 * g_Tilemap.vSize * 16;
    return g_Tilemap.fg && n > 0 && n <= FG_MAX ? n : 0;
}

static u32 FgSum(s32 n) {
    const u32* w = (const u32*)g_Tilemap.fg;
    u32 sum = 0;
    s32 i;

    for (i = 0; i < n / 2; i++) {
        sum = (sum << 1 | sum >> 31) ^ w[i];
    }
    return sum;
}

typedef struct {
    u8 slot;   // 0..191 (+ STAGE_ENTITY_START)
    u8 nPrims; // primitives that follow the entity
    u8 nEnvs;  // then the DR_ENV of each PRIM_ENV among them, in order
    u8 pad;
    // How many longer its chain is than the primitives sent (MAX_PRIMS_PER_ENTITY). A u8 held
    // 255 at most: a boss's life-up reward walks 385, its chain was handed over at 319, and the
    // game wrote through a null pointer into low memory (#288).
    u16 nMore;
    u16 pad2;
} SnapEntity;

// A PRIM_ENV primitive (a render-to-texture pass: the Warg burning away) points at a DR_ENV from
// DRA's pool, through prim->r1. The guest can't use the authority's pointer: the same address is
// one of its own pool entries, maybe in use (Alucard's afterimages). Each mirrored PRIM_ENV gets
// a pool entry of the guest's own, holding the authority's contents.
DR_ENV* func_800EDB08(Primitive* prim); // DRA: allocates a DR_ENV for prim, sets it up as PRIM_ENV
#define PRIM_ENV_PTR(p) (*(DR_ENV**)&(p)->r1)

// The overlay's state a snapshot carries after its entities: its BSS, then its .data words
// (overlay_table.h; a variable given a starting value isn't in the BSS: issue 248).
static u32 StateSize(const OverlayInfo* ovl) {
    u32 n = 0;

    while (n < LEN(ovl->data) && ovl->data[n]) {
        n++;
    }
    return ovl->bssSize + n * 4;
}

static s32 s_Role, s_Want, s_Settle;
static u16 s_RoomFrames;
static s16 s_RoomLeft, s_RoomTop;
static s32 s_RoomStage = -1;

// Guest: what it switched off, and the primitives it allocated for copies.
static void (*s_OrigUpdate)(void);
static void (*s_OrigSpawner)(void);
static s16 s_MirrorPrims[STAGE_SLOTS]; // head index per slot, -1 if none
static u8 s_MirrorCount[STAGE_SLOTS];  // primitives in that chain (kept while the count holds)
static bool s_PrimsLost[STAGE_SLOTS];  // the authority's copy has primitives this one couldn't get
u32 g_CoopPrimlessDropped;             // tests read it
static u16 s_MirrorMore[STAGE_SLOTS];  // what the chain lacks of the authority's (SnapEntity.nMore)
static u8 s_Mirrored[STAGE_SLOTS];     // the slot holds a copy (not a local entity)
static u8 s_Local[STAGE_SLOTS];        // the slot holds scenery the guest runs itself
static u8 s_Fresh[STAGE_SLOTS];        // copied from the snapshot this frame (Extrapolate)
static u8 s_TakenHere[STAGE_SLOTS];    // frames to keep not copying a drop this game took
static u16 s_TakenParams[STAGE_SLOTS]; // ...while it's still that drop (its params)
static u8 s_HitHold[STAGE_SLOTS];      // frames a copy this game hit stays invincible, whatever arrives
static u8 s_Cooldowns[sizeof(((Entity*)0)->unk6D)]; // a copy's per-attacker hit cooldowns, kept over a snapshot
#define E_RED_DOOR 5 // the same entity id in every stage (src/st/*/*.h)
#define RED_DOOR_DROP 0x1F // its setup's move down, from where the layout puts it
#define RED_DOOR_WAY_OUT 0x10 // its param: it leads out through a loading corridor (isBackgroundDoor)
#define TAKEN_FRAMES 120 // online: longer than a slow round trip plus the playout delay (M7b)
static u32 s_AppliedSeq;

// Hit detection wrapper, and hits the guest made (authority applies them)
static void (*s_HitDetection)(void);
typedef struct {
    u8 slot;
    u16 entityId;
    s16 damage;
    u8 hitFlags, dead, invincibility, stun;
    u8 hitParams; // what breakables (candles) react to: the attack's hit effect
    u16 hitEffect;
    bool second; // the EV_HIT2 half arrived
} PendingHit;
static PendingHit s_Hits[32];
static s32 s_NHits;

// Entities the guest's hit detection created, to create in the authority's world
typedef struct {
    u16 entityId;
    u16 params;
    u32 pfnUpdate;
    s16 x, y; // world
    u8 range; // 0: slots 160-191, 1: 224-255
    u8 parts; // events received (3 = complete)
    s32 velocityY;
    u16 stage; // when it arrived: pfnUpdate points into that stage's overlay
    s32 castleFlag;
} PendingSpawn;
static PendingSpawn s_Spawns[16];
static s32 s_NSpawns;
#define SPAWN_FIRST 160 // hit detection creates its entities in 160-191 and 224-255
#define SPAWN_SECOND 224

// Targeting patch: which overlay was patched last
static void* s_PatchedFor;

static void Stub(void) {}

// The authority's GetPlayerCollisionWith calls from its last snapshot: the guest makes them too
static const SolidCall* s_Solid;
static s32 s_NSolid;

// The guest's stage update: only the scenery it runs itself (see IsScenery). Everything else
// in the room is a copy of the authority's.
static void GuestUpdate(void) {
    Entity* e;
    s32 i;

    // The stage update's own bookkeeping: the bottom corner text (an item's name when the
    // guest picks it up) goes away when its timer runs out.
    if (g_unkGraphicsStruct.BottomCornerTextTimer) {
        if (!--g_unkGraphicsStruct.BottomCornerTextTimer) {
            FreePrimitives(g_unkGraphicsStruct.BottomCornerTextPrims);
        }
    }

    for (i = 0; i < STAGE_SLOTS; i++) {
        e = &g_Entities[STAGE_ENTITY_START + i];
        if (s_Local[i] && e->pfnUpdate) {
            g_CurrentEntity = e;
            e->pfnUpdate(e);
        }
    }
    if (s_Solid) {
        SolidApply(s_Solid, s_NSolid, s_Mirrored);
    }
}

// Scenery that draws from the camera (3D projection, parallax: bushes, trees, clouds...): the
// authority's primitives are only right for the authority's camera, so the guest runs these
// itself (playtest 1: trees and bushes in the wrong place on the guest's screen). Red and sealed
// doors too: each opens for its own game's player (gen_overlay_table.py).
static bool IsScenery(const OverlayInfo* ovl, u32 pfn) {
    const u32* d;

    if (!ovl) {
        return false;
    }
    for (d = ovl->decor; *d; d++) {
        if (*d == pfn) {
            return true;
        }
    }
    return false;
}

// Snapshots move kilobytes every frame: copy whole words (entities, primitives and snapshot
// records are all word-aligned), never bytes (D40).
static void CopyWords(void* dst, const void* src, s32 bytes) {
    u32* d = dst;
    const u32* s = src;
    s32 n = bytes >> 2;

    while (n >= 4) {
        d[0] = s[0];
        d[1] = s[1];
        d[2] = s[2];
        d[3] = s[3];
        d += 4;
        s += 4;
        n -= 4;
    }
    while (n--) {
        *d++ = *s++;
    }
}

// --- roles

// The walk to the warp after Richter's fight (TOP's func_us_801AD11C, post_richter_cutscene.c) steers
// each player for a minute or more, longer than SceneAftermath's cooldown. A player who became the
// guest on the way had the partner's walk instead of its own: the partner warped to the inverted
// castle, and its copy was left at its last step, pressing Up far from the warp, with the player's
// own buttons off for good (#285, playtest 2026-11-14). Each game walks its own player there.
#define TOP_WARP_WALK 0x801AD11C

static bool PostRichterWalk(void) {
    s32 i;

    if ((g_StageId & ~STAGE_INVERTEDCASTLE_FLAG) != STAGE_TOP && g_StageId != STAGE_TOP_ALT) {
        return false;
    }
    for (i = STAGE_ENTITY_START; i < TOTAL_ENTITY_COUNT; i++) {
        if (g_Entities[i].entityId && (u32)g_Entities[i].pfnUpdate == TOP_WARP_WALK) {
            return true;
        }
    }
    return false;
}

// Partner k shares this room now (M17: any partner; two players: partner 0, as before).
static bool PartnerShareable(s32 k) {
    const CoopPresence* p = PARTNER_PRESENCE(k);
    s32 dx, dy, near_y;

    if (PARTNER_AGE(k) > 30 || !(p->flags & PRESENCE_IN_PLAY) ||
        (p->flags & (PRESENCE_BUSY | PRESENCE_DEAD | PRESENCE_PAUSED)) || !SAME_WORLD(p)) {
        return false;
    }
    if (g_GameState != Game_Play || g_GameStep != Play_Default || g_GameEngineStep != Engine_Normal) {
        return false;
    }
    // This game's own cutscene: its actors are its own. As a guest they'd be replaced by the
    // partner's, whose scene may be over (playtest 2026-10-20: Maria vanished mid-exit in one
    // game, its scene waited for her forever).
    if (g_CutsceneHasControl) {
        return false;
    }
    // Nor forming one right after a scene while the game still steers the player (arrive.c).
    if (SceneAftermath() || PostRichterWalk()) {
        return false;
    }
    if (p->stage != g_CoopStage || p->roomLeft != g_Tilemap.left || p->roomTop != g_Tilemap.top) {
        return false;
    }
    // A boss fight is shared, cameras near or not: arenas are up to two screens wide, and apart
    // each game would fight its own boss (a pull to fix that reloads the room, and the fight is gone).
    if (BossHere() || (p->flags & PRESENCE_BOSS)) {
        return true;
    }
    dx = p->scrollX - g_Tilemap.scrollX.i.hi;
    dy = p->scrollY - g_Tilemap.scrollY.i.hi;
    near_y = s_Role != ROLE_NONE ? CAMERA_NEAR_Y : CAMERA_JOIN_Y;
    return dx > -CAMERA_NEAR && dx < CAMERA_NEAR && dy >= -near_y && dy <= near_y;
}

// The authority's stage windows (spawn, update, keep) reach this far past its own screen on each
// side, for the farthest guest's camera across (widescreen_stage.c widens them). 0: not needed.
s32 SharedStageExtra(void) {
    s32 k, d, most = 0;

    if (s_Role != ROLE_AUTHORITY) {
        return 0;
    }
    for (k = 0; k < COOP_PARTNERS; k++) {
        if (PartnerShareable(k)) {
            d = ABS(PARTNER_PRESENCE(k)->scrollX - g_Tilemap.scrollX.i.hi);
            most = d > most ? d : most;
        }
    }
    return (most + STAGE_EXTRA_STEP - 1) / STAGE_EXTRA_STEP * STAGE_EXTRA_STEP;
}

// Partner k's player number (the host's rank for this game is its own: link/mesh.py slot()).
static u32 RankOf(s32 k) { return (u32)k < g_CoopLink.rank ? (u32)k : (u32)k + 1; }

static bool AnyShareable(void) {
    s32 k;

    for (k = 0; k < COOP_PARTNERS; k++) {
        if (PartnerShareable(k)) {
            return true;
        }
    }
    return false;
}

// This game was here first, of all who share the room (a tie: the lower player number).
static bool IAmAuthority(void) {
    const CoopPresence* p;
    s32 k;

    for (k = 0; k < COOP_PARTNERS; k++) {
        p = PARTNER_PRESENCE(k);
        if (PartnerShareable(k) && (p->roomFrames > s_RoomFrames ||
                                    (p->roomFrames == s_RoomFrames && RankOf(k) < g_CoopLink.rank))) {
            return false;
        }
    }
    return true;
}

// Two games settled on the same role (they decided a frame apart): the lowest player number of
// those that share the room runs it, if nobody else does (M17: with two, rank 0 runs it).
static s32 Untangle(void) {
    const CoopPresence* p;
    s32 k;

    for (k = 0; k < COOP_PARTNERS; k++) {
        p = PARTNER_PRESENCE(k);
        if (PartnerShareable(k) && RankOf(k) < g_CoopLink.rank &&
            (s_Role == ROLE_GUEST || p->role == ROLE_AUTHORITY)) {
            return ROLE_GUEST;
        }
    }
    return ROLE_AUTHORITY;
}

// The role of a partner sharing the room, if any has it.
static bool SharerIs(s32 role) {
    s32 k;

    for (k = 0; k < COOP_PARTNERS; k++) {
        if (PartnerShareable(k) && PARTNER_PRESENCE(k)->role == role) {
            return true;
        }
    }
    return false;
}

static void BecomeGuest(void);
static void SendRoomKills(void);
static void StopBeingGuest(void);

static void DecideRole(void) {
    s32 want;

    if (!AnyShareable()) {
        want = ROLE_NONE;
    } else if (s_Role != ROLE_NONE) {
        want = s_Role; // roles stay put while the room is shared...
        if ((s_Role == ROLE_AUTHORITY && SharerIs(ROLE_AUTHORITY)) ||
            (s_Role == ROLE_GUEST && SharerIs(ROLE_GUEST) && !SharerIs(ROLE_AUTHORITY))) {
            // ...unless two games picked the same one (they decided a frame apart), or the guests
            // are left with nobody running it: the player number decides
            want = Untangle();
        }
    } else {
        want = IAmAuthority() ? ROLE_AUTHORITY : ROLE_GUEST;
    }
    if (want == s_Role) {
        s_Settle = 0;
        return;
    }
    if (want != s_Want) {
        s_Want = want;
        s_Settle = 0;
    }
    if (++s_Settle < ROLE_SETTLE) {
        return;
    }
    if (s_Role == ROLE_GUEST) {
        StopBeingGuest();
    }
    s_Role = want;
    if (s_Role == ROLE_GUEST) {
        SendRoomKills();
        BecomeGuest();
    } else if (s_Role == ROLE_AUTHORITY) {
        VramResendIcons();
    }
    s_Settle = 0;
}

// Back from a menu, the room has gone on in the partner's game: that's the room, and this game's
// copy of it from before is out of date. Counted as just arrived, this game is its guest.
static void TrackMenu(void) {
    static bool paused;
    bool now = g_GameEngineStep == Engine_Menu || g_GameEngineStep == Engine_Map || g_GameEngineStep == Engine_0x70 ||
               ArriveHeld();

    if (paused && !now) {
        s_RoomFrames = 0;
    }
    paused = now;
}

// A long hold with nothing simulated is a scene's: the Doppleganger's door holds the player 576
// frames, and the boss's own code lets go. A guest doesn't run the boss, so it stood frozen in the
// fight (playtest 0.14). Shorter holds are a door's or a hit's, and end on their own.
#define GUEST_HOLD_MAX 32

static void ReleaseGuestHold(void) {
    if (s_Role == ROLE_GUEST && g_Player.demo_timer > GUEST_HOLD_MAX && !g_Player.padSim && !g_CutsceneHasControl) {
        g_Player.demo_timer = 0;
    }
}

static void TrackRoom(void) {
    if (g_StageId != s_RoomStage || g_Tilemap.left != s_RoomLeft || g_Tilemap.top != s_RoomTop) {
        s_RoomStage = g_StageId;
        s_RoomLeft = g_Tilemap.left;
        s_RoomTop = g_Tilemap.top;
        s_RoomFrames = 0;
        VramForgetSent(); // the icons a guest was sent are this room's (a menu ends sharing for a moment: #354)
    } else if (s_RoomFrames < 0xFFFF) {
        s_RoomFrames++;
    }
}

// An entity's own data can hold pointers into its primitive chain, by the authority's numbering:
// a guest's copy that later runs here (the hand-over) walked another entity's chain, and an Axe
// Knight's walk never ended. On the way out each becomes its place in the chain; on the way in, the
// mirror's primitive at that place.
#define EXT_START (0x7C / 4)
#define EXT_END (sizeof(Entity) / 4)
#define PRIM_PLACE 0xC0DE0000
#define PRIM_PLACE_MASK 0xFFFF0000

static void PrimPointersOut(u32* copy, const Entity* e) {
    const Primitive* p;
    u32 i, place;

    for (i = EXT_START; i < EXT_END; i++) {
        u32 at = copy[i] - (u32)g_PrimBuf;
        if (at >= sizeof(g_PrimBuf) || at % sizeof(Primitive)) {
            continue;
        }
        place = 0;
        for (p = &g_PrimBuf[e->primIndex]; p && (u32)p != copy[i]; p = p->next) {
            place++;
        }
        copy[i] = PRIM_PLACE | (p ? place : 0);
    }
}

static void PrimPointersIn(Entity* e, s32 head) {
    u32* word = (u32*)e;
    Primitive* p;
    u32 i, place;

    for (i = EXT_START; i < EXT_END; i++) {
        if ((word[i] & PRIM_PLACE_MASK) != PRIM_PLACE) {
            continue;
        }
        p = head >= 0 ? &g_PrimBuf[head] : NULL;
        for (place = word[i] & ~PRIM_PLACE_MASK; p && place; place--) {
            p = p->next;
        }
        word[i] = (u32)p;
    }
}

// --- guest

static void BecomeGuest(void) {
    s32 i;

    for (i = 0; i < STAGE_SLOTS; i++) {
        s_MirrorPrims[i] = -1;
        s_MirrorCount[i] = 0;
        s_MirrorMore[i] = 0;
        s_Mirrored[i] = false;
        s_Local[i] = false;
        s_TakenHere[i] = 0;
        s_HitHold[i] = 0;
        s_Fresh[i] = false;
    }
    // (never the stubs themselves: put back, they'd stop the room for good)
    s_OrigUpdate = g_api.o.Update != GuestUpdate && g_api.o.Update != AuthorityStageUpdate ? g_api.o.Update
                                                                                         : ((const Overlay*)STAGE_CODE)->Update;
    s_OrigSpawner = g_api.o.UpdateRoomPosition != Stub ? g_api.o.UpdateRoomPosition
                                                         : ((const Overlay*)STAGE_CODE)->UpdateRoomPosition;
    s_AppliedSeq = g_CoopLink.snapInSeq;
}

#define LAYOUT_START 0xFFFE
#define LAYOUT_END 0xFFFF
#define LAYOUT_ENTRY 5 // u16s per layout entry: x, y, entityId, slot | flag << 8, params

// The layout spawner's cursors came from the authority (they're in the BSS) and point where the
// authority's camera was. Left there, the spawner would sweep everything between that and this
// game's camera on its next scroll, and bring back enemies already killed. Re-seat them for this
// camera, as InitRoomEntities leaves them, without spawning anything.
// Only in play: mid stage load, g_StageId is already the next stage but its overlay isn't in yet,
// so the cursors' addresses held the old stage's data. The walk back never met a list head and ran
// down through memory until the emulator crashed (#142: a hand-over ending at a boss's door). A
// load re-seats the cursors itself. The walks also stay inside the overlay, whatever they find.
#define IN_LAYOUT(ovl, p) ((u32)(p) >= STAGE_CODE && (u32)(p) < (ovl)->bssStart)
static void ResyncSpawner(void) {
    const OverlayInfo* ovl = FindOverlay(g_StageId);
    u16** h;
    u16** v;
    u16* hHead;
    u16* vHead;
    s32 right, below;

    if (g_GameStep != Play_Default || !ovl || !ovl->layout[LAYOUT_H] || !ovl->layout[LAYOUT_V]) {
        return;
    }
    h = (u16**)ovl->layout[LAYOUT_H];
    v = (u16**)ovl->layout[LAYOUT_V];
    for (hHead = *h; IN_LAYOUT(ovl, hHead) && hHead[0] != LAYOUT_START; hHead -= LAYOUT_ENTRY) {
    }
    for (vHead = *v; IN_LAYOUT(ovl, vHead) && vHead[1] != LAYOUT_START; vHead -= LAYOUT_ENTRY) {
    }
    if (!IN_LAYOUT(ovl, hHead) || !IN_LAYOUT(ovl, vHead)) {
        return;
    }
    right = g_Tilemap.scrollX.i.hi + 320;
    below = g_Tilemap.scrollY.i.hi + 288;
    *h = hHead + LAYOUT_ENTRY; // the head of the x-sorted list, then past everything already in range
    while ((*h)[0] != LAYOUT_END && (*h)[0] <= right) {
        *h += LAYOUT_ENTRY;
    }
    *v = vHead; // the y-sorted list, the same way
    while ((*v)[1] == LAYOUT_START || (*v)[1] < below) {
        *v += LAYOUT_ENTRY;
    }
    *(u8*)ovl->layout[LAYOUT_POS_H] = 0; // LAYOUT_OBJ_POSITION_FORWARD
    *(u8*)ovl->layout[LAYOUT_POS_V] = 0;
}

// The copies become this game's own world: their primitives are theirs now, and the stage
// logic runs them from here (that's the hand-over: design/M4, part 1).
// Taking over: an entity's code walks its chain by its own count. A Beelzebub part's 256, copied as
// 64, ran off the end into low memory and spun there, and the game froze. Its chain gets its length
// back, or the entity goes.
static void CompleteChains(void) {
    Primitive* p;
    Entity* e;
    s32 i, k, idx;

    for (i = 0; i < STAGE_SLOTS; i++) {
        if (!s_Mirrored[i] || !s_MirrorMore[i] || s_MirrorPrims[i] < 0) {
            continue;
        }
        e = &g_Entities[STAGE_ENTITY_START + i];
        if (!e->entityId || !(e->flags & FLAG_HAS_PRIMS) || e->primIndex != s_MirrorPrims[i]) {
            continue; // gone with the room, and the chain with it
        }
        idx = AllocPrimitives(PRIM_GT4, s_MirrorMore[i]);
        if (idx < 0) {
            DestroyEntity(e);
            continue;
        }
        p = &g_PrimBuf[s_MirrorPrims[i]];
        for (k = 1; k < s_MirrorCount[i] && p->next; k++) {
            p = p->next;
        }
        p->next = &g_PrimBuf[idx];
        for (p = p->next; p; p = p->next) {
            p->drawMode = DRAW_HIDE;
        }
    }
}

// A copy whose primitives couldn't be allocated (the buffer full: the Spirit Orb's Obtained
// sparkle) still has the authority's primIndex. Run as this game's own, its code walks that chain
// through other entities' primitives, into freed ones (0xFFFFFFFF), and the game hung (#335). It's
// mid-effect anyway: it goes.
static void DropPrimless(void) {
    s32 i;

    for (i = 0; i < STAGE_SLOTS; i++) {
        if (s_PrimsLost[i] && g_Entities[STAGE_ENTITY_START + i].entityId) {
            DestroyEntity(&g_Entities[STAGE_ENTITY_START + i]);
            g_CoopPrimlessDropped++;
        }
        s_PrimsLost[i] = false;
    }
}

static void StopBeingGuest(void) {
    DropPrimless();
    CompleteChains();
    ResyncSpawner();
    if (g_api.o.Update == GuestUpdate) {
        g_api.o.Update = s_OrigUpdate;
    }
    if (g_api.o.UpdateRoomPosition == Stub) {
        g_api.o.UpdateRoomPosition = s_OrigSpawner;
    }
}

// Not the guest, the stage's own update and spawner run: if the stubs are still in, they're put
// back from the stage overlay's own table (its header, which g_api.o is copied from at its load).
// A guest's stubs left in after its role ended stopped every entity of the room for good, the
// scene's walk to the warp too (#285).
u32 g_CoopGuestStubsRepaired; // times that happened (tests read it: coop.map)

static void RestoreOwnUpdate(void) {
    const Overlay* own = (const Overlay*)STAGE_CODE;

    if (g_GameStep != Play_Default) {
        return; // mid-load: the header may be the next stage's
    }
    if (g_api.o.Update == GuestUpdate) {
        g_api.o.Update = own->Update;
        g_CoopGuestStubsRepaired++;
    }
    if (g_api.o.UpdateRoomPosition == Stub) {
        g_api.o.UpdateRoomPosition = own->UpdateRoomPosition;
        g_CoopGuestStubsRepaired++;
    }
}

static void KeepStubbed(void) {
    if (g_api.o.Update != GuestUpdate) { // a fresh overlay load rewrote the table
        s_OrigUpdate = g_api.o.Update;
        g_api.o.Update = GuestUpdate;
    }
    if (g_api.o.UpdateRoomPosition != Stub) {
        s_OrigSpawner = g_api.o.UpdateRoomPosition;
        g_api.o.UpdateRoomPosition = Stub;
    }
}

static void ShiftPrim(Primitive* p, s32 dx, s32 dy) {
    switch (p->type & 0xF) {
    case PRIM_G4:
    case PRIM_GT4:
        p->x3 += dx;
        p->y3 += dy;
    case PRIM_GT3:
        p->x2 += dx;
        p->y2 += dy;
    case PRIM_LINE_G2:
        p->x1 += dx;
        p->y1 += dy;
    case PRIM_TILE:
    case PRIM_SPRT:
        p->x0 += dx;
        p->y0 += dy;
    }
}

static void FreeMirrorPrims(s32 i) {
    if (s_MirrorPrims[i] >= 0) {
        FreePrimitives(s_MirrorPrims[i]);
        s_MirrorPrims[i] = -1;
        s_MirrorCount[i] = 0;
    }
}

u32 g_CoopStaleHelpersCleared; // drawn helpers with no id a guest cleared (tests read it: coop.map)

static void ClearSlot(s32 i) {
    Entity* e = &g_Entities[STAGE_ENTITY_START + i];

    s_PrimsLost[i] = false;
    if (s_Mirrored[i]) {
        FreeMirrorPrims(i);
        e->flags &= ~FLAG_HAS_PRIMS;
        DestroyEntity(e);
        s_Mirrored[i] = false;
    } else if (e->entityId) {
        DestroyEntity(e); // something local (a hit spark): the snapshot decides what's here
    } else if (e->animCurFrame || (e->flags & FLAG_HAS_PRIMS)) {
        // A helper with no id of its own, drawn: Richter's afterimages (BO6's slots 65-67, set up by
        // his code with no entityId) aren't in a snapshot, and a game that ran its own Richter (the
        // partner paused) kept them, frozen where they were when it became the guest again (#284).
        DestroyEntity(e);
        g_CoopStaleHelpersCleared++;
    }
    s_Local[i] = false;
}

// Shaft's orb in Richter's fight (BO6's func_us_801C03E8, entity 0x40): the game shows it, and lets it be hit,
// only to a player with the Holy Glasses on, checked every frame. A copy has the authority's
// player's: the guest's own Glasses did nothing, also put on mid-fight, and one game could kill
// Richter with the orb alive in its own eyes while the other freed him (#283). The guest's copy is
// seen, and hit, by its own player's Glasses; a hit goes to the authority, whose orb takes it
// whatever its own player wears (ApplyHits).
#define BO6_ORB_ID 0x40 // (a copy has no update of its own: its id tells it)
#define ORB_SEEN 0x8252   // PAL_FLAG(0x252)
#define ORB_UNSEEN 0x810D // PAL_FLAG(PAL_PLAYER_HIDDEN)
#define ITEM_HOLY_GLASSES 0x22
u32 g_CoopOrbsOwned; // frames the guest showed a copied orb by its own Glasses (tests read it: coop.map)

static void OwnOrb(void) {
    s32 i, k;
    bool glasses;
    Entity* e;
    Primitive* p;

    if (g_StageId != STAGE_BO6) {
        return;
    }
    glasses = g_api.CheckEquipmentItemCount(ITEM_HOLY_GLASSES, 1) != 0;
    for (i = 0; i < STAGE_SLOTS; i++) {
        e = &g_Entities[STAGE_ENTITY_START + i];
        if (!s_Mirrored[i] || e->entityId != BO6_ORB_ID || (e->palette != ORB_SEEN && e->palette != ORB_UNSEEN)) {
            continue; // (its hit flash has a palette of its own: kept)
        }
        if (glasses && e->palette == ORB_UNSEEN) { // the authority's player has none: its hitbox is 0
            e->hitboxState = e->ext.et_801C03E8.savedHitboxState;
        } else if (!glasses) {
            e->hitboxState = 0;
        }
        e->palette = glasses ? ORB_SEEN : ORB_UNSEEN;
        if (!glasses && s_MirrorPrims[i] >= 0) { // its glow, drawn for the authority's Glasses
            p = &g_PrimBuf[s_MirrorPrims[i]];
            for (k = 0; k < s_MirrorCount[i] && p; k++, p = p->next) {
                p->drawMode |= DRAW_HIDE;
            }
        }
        g_CoopOrbsOwned++;
    }
}

static void ApplySnapshot(void) {
    const u8* r = g_CoopLink.snapIn;
    const u8* end = g_CoopLink.snapIn + g_CoopLink.snapInSize;
    const SnapHeader* h = (const SnapHeader*)r;
    const OverlayInfo* ovl;
    u8 present[STAGE_SLOTS];
    s32 i, k, c, dx, dy, sx, sy, n, idx = -1;
    Entity* e;
    Primitive* p;
    Primitive* next;
    const DR_ENV* env;
    DR_ENV* mine;

    if (g_CoopLink.snapInSeq == s_AppliedSeq || g_CoopLink.snapInSize < sizeof(SnapHeader) ||
        h->stage != g_CoopStage || h->roomLeft != g_Tilemap.left || h->roomTop != g_Tilemap.top) {
        return; // nothing new, or not this room's
    }
    s_AppliedSeq = g_CoopLink.snapInSeq;
    // The layout spawner skips entities marked killed here; without it, a hand-over respawns
    // everything the authority killed (playtest 1: the wolves came back).
    for (i = 0; i < 8; i++) { // OR: the guest's own kills set bits here first
        g_unkGraphicsStruct.D_80097428[i] |= h->killed[i];
    }
    dx = h->scrollX - g_Tilemap.scrollX.i.hi;
    dy = h->scrollY - g_Tilemap.scrollY.i.hi;
    r += sizeof(SnapHeader);

    ovl = FindOverlay(g_StageId);
    for (i = 0; i < STAGE_SLOTS; i++) {
        present[i] = false;
        if (s_TakenHere[i]) {
            s_TakenHere[i]--;
        }
    }
    for (k = 0; k < h->nEntities && r + sizeof(SnapEntity) + sizeof(Entity) <= end; k++) {
        const SnapEntity* se = (const SnapEntity*)r;
        const Entity* se_e = (const Entity*)(r + sizeof(SnapEntity));
        const Primitive* src;

        r += sizeof(SnapEntity);
        i = se->slot;
        present[i] = true;
        e = &g_Entities[STAGE_ENTITY_START + i];
        if (s_TakenHere[i] && IS_DROP(se_e->entityId) && se_e->params == s_TakenParams[i]) { // a drop this game just took
            r += sizeof(Entity) + se->nPrims * sizeof(Primitive) + se->nEnvs * sizeof(DR_ENV);
            continue;
        }
        if (IsScenery(ovl, (u32)se_e->pfnUpdate)) {
            r += sizeof(Entity) + se->nPrims * sizeof(Primitive) + se->nEnvs * sizeof(DR_ENV);
            if (!s_Mirrored[i] && e->entityId == se_e->entityId && e->pfnUpdate == se_e->pfnUpdate) {
                s_Local[i] = true; // already running here (this game spawned it too): keep it
                continue;
            }
            ClearSlot(i);
            CopyWords(e, se_e, sizeof(Entity)); // a fresh one: it sets itself up on its first update
            e->flags &= ~FLAG_HAS_PRIMS;
            e->primIndex = 0;
            if (e->entityId == E_RED_DOOR && e->step) {
                // Its setup moves it from its layout spot (src/st/e_red_door.h); the copy has
                // moved already. Twice moved, it stood 4 px off and never opened (#163).
                e->posX.i.hi -= e->ext.redDoor.xOffset;
                e->posY.i.hi -= RED_DOOR_DROP;
                // ...and takes this bit out of its params: without it, the Outer Wall's door to the
                // warp room walked a guest past the corridor that loads the next stage's graphics.
                if (e->ext.redDoor.isBackgroundDoor) {
                    e->params |= RED_DOOR_WAY_OUT;
                }
            }
            e->step = 0;
            if (e->unk68) {
                e->posX.val += dx * e->unk68 * 0x100;
                e->posY.val += dy * e->unk68 * 0x100;
            } else if (e->flags & FLAG_POS_CAMERA_LOCKED) {
                e->posX.i.hi += dx;
                e->posY.i.hi += dy;
            }
            s_Local[i] = true;
            continue;
        }
        if (!s_Mirrored[i] && e->entityId) {
            DestroyEntity(e);
        }
        s_Local[i] = false;
        // Hit detection lets each attack hit an entity once, through its per-attacker cooldowns
        // (unk6D[attack's enemyId], counted down by the hit detection: src/st/collision.h). A
        // snapshot from before the authority heard of this game's hit had them at 0, and Richter's
        // whip hit a copy on every frame of the round trip (issue 157). This game's own count
        // stands, the larger of the two.
        if (s_Mirrored[i] && e->entityId == ((const Entity*)r)->entityId) {
            __builtin_memcpy(s_Cooldowns, e->unk6D, sizeof(s_Cooldowns));
            CopyWords(e, r, sizeof(Entity));
            for (c = 0; c < (s32)sizeof(s_Cooldowns); c++) {
                if (s_Cooldowns[c] > e->unk6D[c]) {
                    e->unk6D[c] = s_Cooldowns[c];
                }
            }
        } else {
            CopyWords(e, r, sizeof(Entity));
        }
        // Snapshots from before the authority heard of a hit bring the copy back to hittable, and a
        // whip hit it every frame of a round trip: online, it did many times its damage (playtest
        // 0.14). This game's own hit counts here until the authority's catches up.
        if (s_HitHold[i] > e->nFramesInvincibility) {
            e->nFramesInvincibility = s_HitHold[i];
        }
        r += sizeof(Entity);
        s_Mirrored[i] = true;
        s_Fresh[i] = true;
        src = (const Primitive*)r;
        n = se->nPrims;
        s_MirrorMore[i] = se->nMore;
        r += n * sizeof(Primitive);
        env = (const DR_ENV*)r;
        r += se->nEnvs * sizeof(DR_ENV);
        e->flags &= ~FLAG_HAS_PRIMS;
        if (n != s_MirrorCount[i]) { // keep last frame's chain if it's the right length
            FreeMirrorPrims(i);
            // Never allocate as PRIM_ENV: a fresh one has no DR_ENV, and freeing it would write
            // through a null pointer. The copy below sets each primitive's real type.
            if (n && (idx = AllocPrimitives(PRIM_GT4, n)) >= 0) {
                s_MirrorPrims[i] = idx;
                s_MirrorCount[i] = n;
            }
        }
        // Same rule as the engine's own per-frame camera shift: world-anchored entities move
        // by the camera difference, parallax ones (unk68) by a fraction of it. Their primitives
        // move the same way: on the guest nothing recomputes them from the entity (playtest 1:
        // background trees followed the authority's camera).
        sx = sy = 0;
        if (e->unk68) {
            e->posX.val += dx * e->unk68 * 0x100;
            e->posY.val += dy * e->unk68 * 0x100;
            sx = (dx * e->unk68) >> 8;
            sy = (dy * e->unk68) >> 8;
        } else if (e->flags & FLAG_POS_CAMERA_LOCKED) {
            e->posX.i.hi += dx;
            e->posY.i.hi += dy;
            sx = dx;
            sy = dy;
        }
        if (n && s_MirrorPrims[i] >= 0 && r <= end) {
            for (p = &g_PrimBuf[s_MirrorPrims[i]]; p && n--; p = next, src++) {
                next = p->next;
                mine = p->type == PRIM_ENV ? PRIM_ENV_PTR(p) : NULL; // this mirror's own DR_ENV
                CopyWords(p, src, sizeof(Primitive));
                p->next = next;
                if (p->type == PRIM_ENV) {
                    if (!mine) {
                        mine = func_800EDB08(p); // the pool's next free entry (sets r1)
                    }
                    if (mine && PRIM_ENV_PTR(src) && (u8*)(env + 1) <= end) {
                        CopyWords(mine, env++, sizeof(DR_ENV));
                    }
                    if (mine) {
                        PRIM_ENV_PTR(p) = mine;
                    } else { // the pool is full: don't draw it (and never free a foreign entry)
                        p->type = PRIM_NONE;
                        p->drawMode = DRAW_HIDE;
                    }
                } else if (mine) {
                    *(u32*)mine = 0; // released, as FreePrimitives does
                }
                // On-screen UI an entity draws (a relic's "Obtained ..." box) stays where it is.
                if ((sx || sy) && p->priority < UI_PRIORITY && !(p->drawMode & DRAW_ABSPOS)) {
                    ShiftPrim(p, sx, sy);
                }
            }
            e->primIndex = s_MirrorPrims[i];
            e->flags |= FLAG_HAS_PRIMS;
        }
        s_PrimsLost[i] = se->nPrims && !(e->flags & FLAG_HAS_PRIMS);
        PrimPointersIn(e, se->nPrims ? s_MirrorPrims[i] : -1);
    }
    for (i = 0; i < STAGE_SLOTS; i++) {
        if (!present[i]) {
            ClearSlot(i);
        }
    }
    if (ovl && h->bssSize == StateSize(ovl) && r + h->bssSize <= end) {
        CopyWords((void*)ovl->bssStart, r, ovl->bssSize);
        for (i = 0; i < LEN(ovl->data) && ovl->data[i]; i++) {
            *(u32*)ovl->data[i] = ((const u32*)(r + ovl->bssSize))[i];
        }
    }
    r += h->bssSize;
    if (h->fgTiles && h->fgTiles == FgTiles() && r + h->fgTiles * 2 <= end) {
        CopyWords(g_Tilemap.fg, r, h->fgTiles * 2);
    }
    r += h->fgTiles * 2;
    if (h->vramBytes && r + h->vramBytes <= end) {
        VramApply(r, h->vramBytes);
    }
    r += h->vramBytes;
    s_Solid = NULL;
    if (r + h->nSolid * sizeof(SolidCall) <= end) {
        s_Solid = (const SolidCall*)r;
        s_NSolid = h->nSolid;
    }
    r += h->nSolid * sizeof(SolidCall);
    if (h->nSfx <= STAGE_SFX_MAX && r + h->nSfx * sizeof(SfxRingBufferItem) <= end) {
        PlayStageSfx(r, h->nSfx);
    }
    OwnOrb();
}

// --- authority

static void CaptureSnapshot(void) {
    u8* w = g_CoopLink.snapOut;
    u8* end = g_CoopLink.snapOut + SNAP_MAX;
    SnapHeader* h = (SnapHeader*)w;
    const OverlayInfo* ovl = FindOverlay(g_StageId);
    s32 i, n, k, envs, more;
    Entity* e;
    Primitive* p;

    h->stage = g_CoopStage;
    h->roomLeft = g_Tilemap.left;
    h->roomTop = g_Tilemap.top;
    h->scrollX = g_Tilemap.scrollX.i.hi;
    h->scrollY = g_Tilemap.scrollY.i.hi;
    h->nEntities = 0;
    h->bssSize = 0;
    for (i = 0; i < 8; i++) {
        h->killed[i] = g_unkGraphicsStruct.D_80097428[i];
    }
    w += sizeof(SnapHeader);
    for (i = 0; i < STAGE_SLOTS; i++) {
        e = &g_Entities[STAGE_ENTITY_START + i];
        if (!e->entityId) {
            continue;
        }
        n = more = 0;
        if (e->flags & FLAG_HAS_PRIMS) {
            for (p = &g_PrimBuf[e->primIndex]; p && more < MAX_CHAIN; p = p->next) {
                if (n < MAX_PRIMS_PER_ENTITY) {
                    n++;
                } else {
                    more++;
                }
            }
        }
        if (w + sizeof(SnapEntity) + sizeof(Entity) + n * sizeof(Primitive) > end) {
            break; // out of room: the rest stay as they were last time on the guest
        }
        envs = 0;
        k = 0;
        for (p = n ? &g_PrimBuf[e->primIndex] : NULL; p && k < n; p = p->next, k++) {
            envs += p->type == PRIM_ENV && PRIM_ENV_PTR(p);
        }
        if (w + sizeof(SnapEntity) + sizeof(Entity) + n * sizeof(Primitive) + envs * sizeof(DR_ENV) > end) {
            break;
        }
        ((SnapEntity*)w)->slot = i;
        ((SnapEntity*)w)->nPrims = n;
        ((SnapEntity*)w)->nEnvs = envs;
        ((SnapEntity*)w)->nMore = more;
        w += sizeof(SnapEntity);
        CopyWords(w, e, sizeof(Entity));
        ((Entity*)w)->pfnUpdate = BossRealUpdate(e); // not the aggro wrapper (module state)
        if (n) {
            PrimPointersOut((u32*)w, e);
        }
        w += sizeof(Entity);
        for (p = n ? &g_PrimBuf[e->primIndex] : NULL; p && n--; p = p->next) {
            CopyWords(w, p, sizeof(Primitive));
            w += sizeof(Primitive);
        }
        for (p = envs ? &g_PrimBuf[e->primIndex] : NULL; p && envs; p = p->next) {
            if (p->type == PRIM_ENV && PRIM_ENV_PTR(p)) {
                CopyWords(w, PRIM_ENV_PTR(p), sizeof(DR_ENV));
                w += sizeof(DR_ENV);
                envs--;
            }
        }
        h->nEntities++;
    }
    if (ovl && w + StateSize(ovl) <= end) {
        CopyWords(w, (void*)ovl->bssStart, ovl->bssSize);
        w += ovl->bssSize;
        for (i = 0; i < LEN(ovl->data) && ovl->data[i]; i++, w += 4) {
            *(u32*)w = *(u32*)ovl->data[i];
        }
        h->bssSize = StateSize(ovl);
    }
    h->fgTiles = 0;
    n = FgTiles();
    if (n && (n & 1) == 0 && h->bssSize == (ovl ? StateSize(ovl) : 0)) {
        u32 sum = FgSum(n);
        if ((sum != s_FgSum || ++s_FgAge >= FG_RESEND) && w + n * 2 <= end) {
            CopyWords(w, g_Tilemap.fg, n * 2);
            w += n * 2;
            h->fgTiles = n;
            s_FgSum = sum;
            s_FgAge = 0;
        }
    }
    h->vramBytes = VramTake(w, end - w);
    w += h->vramBytes;
    h->nSolid = SolidTake((SolidCall*)w, (end - w) / sizeof(SolidCall));
    w += h->nSolid * sizeof(SolidCall);
    h->nSfx = 0;
    if (w + s_NStageSfx * sizeof(SfxRingBufferItem) <= end) {
        __builtin_memcpy(w, s_StageSfx, s_NStageSfx * sizeof(SfxRingBufferItem));
        h->nSfx = s_NStageSfx;
        w += h->nSfx * sizeof(SfxRingBufferItem);
    }
    g_CoopLink.snapOutSize = w - g_CoopLink.snapOut;
    g_CoopLink.snapOutSeq++;
}

// --- hits

// A drop (hearts, gold, a subweapon, an item: src/st/e_collect.h) the guest touches is the
// guest's: its own copy collects it right away (the drop's update does,
// in the frame it's touched), and the authority removes the real one, rewarding nobody. Before,
// the authority's player got the hearts, or the subweapon (D51), or an enemy's item (#156: it
// isn't shared, so it has to reach the one who took it).
// A sub-weapon taken turns that drop itself into the old one, bouncing out (src/st/collect_subweapon.h;
// the same one gives a large heart): the guest's copy said so with EV_TAKEN's b (TakenLeft), and the
// authority's real one becomes it, which reaches the guest as a drop again (report 20261206-143440:
// both were destroyed, and the old sub-weapon was lost).
static u8 s_Taken[16];
static u16 s_TakenId[16];
static u32 s_TakenLeft[16]; // what it left: params | TAKEN_LEFT_FACING | its world y << 16; 0: nothing
static s32 s_NTaken;
#define TAKEN_LEFT_FACING 0x100 // it bounces out to the left
#define BOUNCE_STEP 7           // e_collect.h's step for a drop thrown out of the player's hands

static u32 TakenLeft(const Entity* e, u16 took) {
    if (!e->entityId || e->step != BOUNCE_STEP || e->params == took) {
        return 0;
    }
    return (e->params & 0xFF) | (e->velocityX < 0 ? TAKEN_LEFT_FACING : 0) |
           ((u32)(u16)(e->posY.i.hi + g_Tilemap.scrollY.i.hi) << 16);
}

// Authority: the drop becomes what the guest's left, as CollectSubweapon makes it.
static void BounceOut(Entity* e, u32 left) {
    u32 own = g_Status.subWeapon;

    e->params = left & 0xFF;
    e->posY.i.hi = (s16)(left >> 16) - g_Tilemap.scrollY.i.hi;
    e->unk6D[0] = e->params == 1 ? 0x10 : 0x60;
    e->step = BOUNCE_STEP;
    e->step_s = 0;
    e->pose = 0;
    e->poseTimer = 0;
    e->velocityY = FIX(-2.5);
    e->velocityX = left & TAKEN_LEFT_FACING ? FIX(-2) : FIX(2);
    e->animCurFrame = 0;
    e->ext.equipItemDrop.sparkleTimer = 5;
    // Its first update makes it a heart if it's this player's own sub-weapon: it's the guest's.
    g_Status.subWeapon = SUBWPN_NONE;
    g_CurrentEntity = e;
    e->pfnUpdate(e);
    g_Status.subWeapon = own;
}


static void CollectTouchedDrops(void) {
    s32 i;
    Entity* e;
    u16 id, took;

    for (i = 0; i < STAGE_SLOTS; i++) {
        e = &g_Entities[STAGE_ENTITY_START + i];
        if (!s_Mirrored[i] || !IS_DROP(e->entityId) || !e->hitFlags || !e->pfnUpdate ||
            e->step < 2 || e->step >= 5) {
            continue;
        }
        id = e->entityId;
        took = e->params;
        FreeMirrorPrims(i); // the copy's primitives are the mirror's: free them here, once
        e->flags &= ~FLAG_HAS_PRIMS;
        s_TakenHere[i] = TAKEN_FRAMES; // the real one lasts until the authority hears
        s_TakenParams[i] = took;
        g_CurrentEntity = e;
        e->pfnUpdate(e); // touched: collects (this game's hearts, subweapon...) and destroys the copy
        ProgressEmit(EV_TAKEN, i | (id << 8), TakenLeft(e, took));
        if (e->entityId) {
            DestroyEntity(e);
        }
        s_Mirrored[i] = false;
    }
}

// Authority: the guest took these drops.
static void ApplyTaken(void) {
    s32 i;
    Entity* e;

    for (i = 0; i < s_NTaken; i++) {
        e = &g_Entities[STAGE_ENTITY_START + s_Taken[i]];
        if (e->entityId == s_TakenId[i] && s_TakenLeft[i] && e->pfnUpdate) {
            BounceOut(e, s_TakenLeft[i]);
        } else if (e->entityId == s_TakenId[i]) {
            DestroyEntity(e);
        }
    }
    s_NTaken = 0;
}

static u8 s_HpBefore[STAGE_SLOTS][8]; // guest: hit fields of the copies before hit detection

static void SaveHitFields(void) {
    s32 i;
    Entity* e;

    for (i = 0; i < STAGE_SLOTS; i++) {
        e = &g_Entities[STAGE_ENTITY_START + i];
        *(s16*)&s_HpBefore[i][0] = e->hitPoints;
        s_HpBefore[i][2] = e->hitFlags;
        s_HpBefore[i][3] = (e->flags & FLAG_DEAD) != 0;
        s_HpBefore[i][4] = e->entityId != 0;
    }
}

// What the guest's hit detection created (drops, blood, soul orbs, damage numbers) would only
// live until the next snapshot: the authority creates them instead, for both worlds.
static void ReportSpawns(void) {
    s32 i, scrollX = g_Tilemap.scrollX.i.hi, scrollY = g_Tilemap.scrollY.i.hi;
    Entity* e;

    for (i = SPAWN_FIRST - STAGE_ENTITY_START; i < STAGE_SLOTS; i++) {
        e = &g_Entities[STAGE_ENTITY_START + i];
        if (s_HpBefore[i][4] || !e->entityId || s_Mirrored[i] || s_Local[i]) {
            continue;
        }
        ProgressEmit(EV_SPAWN, e->entityId, (u32)e->pfnUpdate);
        ProgressEmit(EV_SPAWN2, e->params,
                     (u16)(e->posX.i.hi + scrollX) | (u32)(u16)(e->posY.i.hi + scrollY) << 16);
        ProgressEmit(EV_SPAWN3, (STAGE_ENTITY_START + i >= SPAWN_SECOND) | (u8)(e->velocityY >> 14) << 8,
                     e->ext.equipItemDrop.castleFlag);
    }
}

static void ReportHits(void) {
    s32 i, damage;
    Entity* e;

    for (i = 0; i < STAGE_SLOTS; i++) {
        e = &g_Entities[STAGE_ENTITY_START + i];
        if (!s_Mirrored[i] || !e->entityId) {
            continue;
        }
        damage = *(s16*)&s_HpBefore[i][0] - e->hitPoints;
        if (!e->hitFlags && !e->hitParams && !damage && ((e->flags & FLAG_DEAD) != 0) == s_HpBefore[i][3]) {
            continue;
        }
        ProgressEmit(EV_HIT, i | (e->entityId << 8),
                     (u16)damage | (e->hitFlags << 16) | (((e->flags & FLAG_DEAD) != 0) << 24));
        if (damage) {
            s_HitHold[i] = e->nFramesInvincibility;
        }
        ProgressEmit(EV_HIT2, i | (e->hitParams ? (e->hitParams & 0xFF ? e->hitParams & 0xFF : 0xFF) : 0) << 8,
                     e->nFramesInvincibility | (e->stunFrames & 0xFF) << 8 | (u32)e->hitEffect << 16);
    }
}

static void SpawnEvent(u8 type, u16 a, u32 b) {
    PendingSpawn* sp;

    if (type == EV_SPAWN) {
        if (s_NSpawns >= LEN(s_Spawns)) {
            return;
        }
        sp = &s_Spawns[s_NSpawns++];
        sp->entityId = a;
        sp->pfnUpdate = b;
        sp->parts = 1;
        sp->stage = g_CoopStage;
        return;
    }
    if (!s_NSpawns) {
        return;
    }
    sp = &s_Spawns[s_NSpawns - 1];
    if (type == EV_SPAWN2 && sp->parts == 1) {
        sp->params = a;
        sp->x = b & 0xFFFF;
        sp->y = b >> 16;
        sp->parts = 2;
    } else if (type == EV_SPAWN3 && sp->parts == 2) {
        sp->range = a & 1;
        sp->velocityY = (s8)(a >> 8) << 14;
        sp->castleFlag = b;
        sp->parts = 3;
    }
}

// Authority: create what the guest's hit detection created, as CreateEntityFromEntity does.
static void ApplySpawns(void) {
    PendingSpawn* sp;
    Entity* e;
    Entity* end;
    s32 i;

    for (i = 0; i < s_NSpawns; i++) {
        sp = &s_Spawns[i];
        if (sp->parts != 3 || sp->stage != g_CoopStage) {
            continue;
        }
        e = &g_Entities[sp->range ? SPAWN_SECOND : SPAWN_FIRST];
        end = sp->range ? &g_Entities[TOTAL_ENTITY_COUNT] : &g_Entities[SPAWN_SECOND - 32];
        while (e < end && e->entityId) {
            e++;
        }
        if (e == end) {
            continue; // full: the game would have skipped it too
        }
        DestroyEntity(e);
        e->entityId = sp->entityId;
        e->pfnUpdate = (PfnEntityUpdate)sp->pfnUpdate;
        e->posX.i.hi = sp->x - g_Tilemap.scrollX.i.hi;
        e->posY.i.hi = sp->y - g_Tilemap.scrollY.i.hi;
        e->params = sp->params;
        if (sp->castleFlag) {
            e->ext.equipItemDrop.castleFlag = sp->castleFlag;
        }
        e->velocityY = sp->velocityY; // drops pop up when they appear
    }
    s_NSpawns = 0;
}

// A new guest's kills from before the room was shared (#452): its own world killed them, the
// authority's never did, and the snapshots that now replace the guest's world brought them back.
// Mark them killed here, as PreventEntityFromRespawning does, and destroy the live ones.
static void MergeRoomKills(u16 a, u32 bits) {
    s32 word = a & 7, i, idx;
    Entity* e;

    if (((a >> 3) & 0x3F) != g_Tilemap.left || ((a >> 9) & 0x3F) != g_Tilemap.top || !bits) {
        return; // another room's
    }
    g_unkGraphicsStruct.D_80097428[word] |= bits;
    for (i = 0; i < STAGE_SLOTS; i++) {
        e = &g_Entities[STAGE_ENTITY_START + i];
        idx = e->entityRoomIndex - 1;
        if (e->entityId && e->entityRoomIndex && idx >> 5 == word && (bits >> (idx & 0x1F) & 1)) {
            DestroyEntity(e);
        }
    }
}

static void SendRoomKills(void) {
    s32 i;

    for (i = 0; i < 8; i++) {
        if (g_unkGraphicsStruct.D_80097428[i]) {
            ProgressEmit(EV_ROOMKILLS, i | (g_Tilemap.left & 0x3F) << 3 | (g_Tilemap.top & 0x3F) << 9,
                         g_unkGraphicsStruct.D_80097428[i]);
        }
    }
}

void SharedHit(u8 type, u16 a, u32 b) {
    PendingHit* hit;
    s32 i;

    if (type == EV_ROOMKILLS) {
        MergeRoomKills(a, b);
        return;
    }

    if (type == EV_SPAWN || type == EV_SPAWN2 || type == EV_SPAWN3) {
        SpawnEvent(type, a, b);
        return;
    }
    if (type == EV_TAKEN) {
        if (s_NTaken < LEN(s_Taken)) {
            s_Taken[s_NTaken] = a & 0xFF;
            s_TakenLeft[s_NTaken] = b;
            s_TakenId[s_NTaken++] = a >> 8;
        }
        return;
    }

    if (type == EV_HIT) {
        if (s_NHits >= LEN(s_Hits)) {
            return;
        }
        hit = &s_Hits[s_NHits++];
        hit->slot = a & 0xFF;
        hit->entityId = a >> 8;
        hit->damage = (s16)(b & 0xFFFF);
        hit->hitFlags = (b >> 16) & 0xFF;
        hit->dead = (b >> 24) & 1;
        hit->second = false;
        return;
    }
    for (i = s_NHits - 1; i >= 0; i--) { // EV_HIT2 completes the latest hit on that slot
        if (s_Hits[i].slot == (a & 0xFF) && !s_Hits[i].second) {
            s_Hits[i].invincibility = b & 0xFF;
            s_Hits[i].stun = (b >> 8) & 0xFF;
            s_Hits[i].hitEffect = b >> 16;
            s_Hits[i].hitParams = a >> 8;
            s_Hits[i].second = true;
            return;
        }
    }
}

// Authority, right after its own hit detection: the guest's hits land on the real enemies,
// so their own update this frame flinches, dies and drops loot.
static void ApplyHits(void) {
    s32 i;
    PendingHit* hit;
    Entity* e;

    for (i = 0; i < s_NHits; i++) {
        hit = &s_Hits[i];
        e = &g_Entities[STAGE_ENTITY_START + hit->slot];
        if (e->entityId != hit->entityId) {
            continue; // gone, or the slot holds something else now
        }
        e->hitPoints -= hit->damage;
        if (hit->hitFlags > e->hitFlags) {
            e->hitFlags = hit->hitFlags;
        }
        if (hit->damage > 0 || hit->dead) {
            // The hit flash, as the game's own hit detection starts it (src/st/collision.h):
            // the stage update cycles the palette while flags & 0xF count down.
            if (!e->hitEffect && !(e->flags & 0xF)) {
                e->hitEffect = e->palette;
            }
            e->flags |= 0xF;
        }
        if (hit->second) {
            if (hit->invincibility > e->nFramesInvincibility) {
                e->nFramesInvincibility = hit->invincibility;
            }
            if (hit->stun > e->stunFrames) {
                e->stunFrames = hit->stun;
            }
            if (hit->hitEffect) {
                e->hitEffect = hit->hitEffect;
            }
            if (hit->hitParams && !e->hitParams) {
                e->hitParams = hit->hitParams; // a candle breaks on this
            }
        }
        if (hit->dead) { // the guest's hit detection killed its copy
            e->flags |= FLAG_DEAD;
            if (e->entityRoomIndex) { // what the game's own kill does (PreventEntityFromRespawning)
                g_unkGraphicsStruct.D_80097428[(e->entityRoomIndex - 1) >> 5] |=
                    1 << ((e->entityRoomIndex - 1) & 0x1F);
            }
        }
    }
    s_NHits = 0;
}

static void HitDetectionWrap(void) {
    s32 i;

    if (s_Role == ROLE_GUEST) {
        for (i = 0; i < STAGE_SLOTS; i++) {
            if (s_HitHold[i]) {
                s_HitHold[i]--;
            }
        }
        SaveHitFields();
        s_HitDetection();
        CollectTouchedDrops();
        ReportHits();
        ReportSpawns();
        return;
    }
    s_HitDetection();
    if (s_Role == ROLE_AUTHORITY) {
        ApplyHits();
        ApplySpawns();
        ApplyTaken();
    } else {
        s_NHits = 0;
        s_NSpawns = 0;
        s_NTaken = 0;
    }
}

// --- targeting: the stage's helpers aim at the nearer player

// M17: the nearest of every partner sharing the room.
static void NearestPlayer(s16* x, s16* y) {
    const CoopPresence* p;
    s32 px, py, ox, oy, dBest, d, k;

    *x = PLAYER.posX.i.hi;
    *y = PLAYER.posY.i.hi;
    // Scenery acts for this game's own player: a door or a camera limit that asked about the
    // nearer one opened for the wrong side, or never (playtest 0.14).
    if (s_Role != ROLE_AUTHORITY || RULE_OFF(RULE_NO_NEAR_TARGET) || IsScenery(FindOverlay(g_StageId), (u32)g_CurrentEntity->pfnUpdate)) {
        return;
    }
    ox = g_CurrentEntity->posX.i.hi;
    oy = g_CurrentEntity->posY.i.hi;
    dBest = ABS(*x - ox) + ABS(*y - oy);
    for (k = 0; k < COOP_PARTNERS; k++) {
        if (!PartnerShareable(k)) {
            continue;
        }
        p = PARTNER_PRESENCE(k);
        px = p->x - g_Tilemap.scrollX.i.hi; // the partner, in this game's screen space
        py = p->y - g_Tilemap.scrollY.i.hi;
        d = ABS(px - ox) + ABS(py - oy);
        if (d < dBest) {
            dBest = d;
            *x = px;
            *y = py;
        }
    }
}

static u8 CoopGetSideToPlayer(void) {
    s16 x, y;
    u8 side = 0;

    NearestPlayer(&x, &y);
    if (g_CurrentEntity->posX.i.hi > x) {
        side |= 1;
    }
    if (g_CurrentEntity->posY.i.hi > y) {
        side |= 2;
    }
    return side;
}

static s16 CoopGetDistanceToPlayerX(void) {
    s16 x, y;

    NearestPlayer(&x, &y);
    return ABS(g_CurrentEntity->posX.i.hi - x);
}

static s32 CoopGetDistanceToPlayerY(void) {
    s16 x, y;

    NearestPlayer(&x, &y);
    return ABS(g_CurrentEntity->posY.i.hi - y);
}

#define J(target) (0x08000000 | (((u32)(target) & 0x0FFFFFFF) >> 2))

static bool s_Wrote;

static bool PatchOne(u32 addr, u32 firstWord, void* target) {
    u32* code = (u32*)addr;

    if (!addr) {
        return true; // nothing to patch in this overlay
    }
    if (code[0] == J(target)) {
        return true; // done already
    }
    if (code[0] != firstWord) {
        return false; // not the code we expect (yet: the overlay may still be loading)
    }
    code[0] = J(target);
    code[1] = 0; // nop (delay slot)
    s_Wrote = true;
    return true;
}

// Patch the overlay once all its code is there, and again whenever it's loaded again: a
// teleport or a respawn within the same stage reloads the same overlay from the CD, wiping the
// patches (same g_api.o.Update, so that alone can't tell). The first helper is the sentinel.
static const OverlayInfo* s_PatchedOvl;
static void PatchTargeting(void) {
    static void* const replacements[3] = {
        CoopGetSideToPlayer, CoopGetDistanceToPlayerX, CoopGetDistanceToPlayerY};
    const OverlayInfo* ovl;
    bool done = true;
    s32 i;

    if (g_api.o.Update == GuestUpdate) {
        return;
    }
    if ((void*)g_api.o.Update == s_PatchedFor &&
        (!s_PatchedOvl || *(u32*)s_PatchedOvl->helpers[0].addr == J(CoopGetSideToPlayer))) {
        return;
    }
    ovl = FindOverlay(g_StageId);
    s_PatchedOvl = NULL;
    if (!ovl) {
        s_PatchedFor = g_api.o.Update;
        return;
    }
    for (i = 0; i < 3; i++) {
        done &= PatchOne(ovl->helpers[i].addr, ovl->helpers[i].firstWord, replacements[i]);
    }
    // Solid entities: the module's copy records them (solid.c)
    done &= PatchOne(ovl->solid.addr, ovl->solid.firstWord, CoopPlayerCollision);
    if (s_Wrote) {
        FlushCache();
        s_Wrote = false;
    }
    if (done) {
        s_PatchedFor = g_api.o.Update;
        s_PatchedOvl = ovl->helpers[0].addr ? ovl : NULL;
    }
}

const OverlayInfo* FindOverlay(s32 stage) {
    const OverlayInfo* o;

    for (o = g_Overlays; o->stage >= 0; o++) {
        if (o->stage == stage) {
            return o;
        }
    }
    return NULL;
}

// --- a guest's copies, online (#292, design/rollback.md option B)
// A snapshot is the authority's room half a round trip and the playout's delay ago, and online they
// come bunched up, with gaps: the copies stood still for a frame or two, then jumped, and were
// always behind where the authority's enemies were. Each copy is moved on by its own motion (what
// it moved between its last two snapshots, so the parts of a many-part enemy stay together) for the
// frames its snapshot is old, and on through a gap; when the next snapshot lands somewhere else
// than where the copy was shown, the difference is eased out over a few frames instead of a jump.
// Only online (the host gives the snapshot's frame): on a LAN, copies are as the snapshot has them.
#define LEAD_MAX 12  // frames a copy is moved ahead, at most
#define GAP_MAX 8    // ...and on through a gap of this many
#define MOVE_MAX 24  // px a frame: a copy that moved more between snapshots was put there (no motion)
#define BLEND_MAX 64 // a jump further than this is a real one (a teleport): no easing
static s32 s_AuthX[STAGE_SLOTS], s_AuthY[STAGE_SLOTS]; // the authority's spot at its last snapshot (room, 16.16)
static s32 s_MotX[STAGE_SLOTS], s_MotY[STAGE_SLOTS];   // its motion a frame (16.16)
static s32 s_OffX[STAGE_SLOTS], s_OffY[STAGE_SLOTS];   // the easing still to go (16.16)
static s16 s_ShownX[STAGE_SLOTS], s_ShownY[STAGE_SLOTS]; // px the copy is shown from the authority's spot
static u8 s_Have[STAGE_SLOTS];  // the slot's copy has a spot from an earlier snapshot
static u16 s_HaveId[STAGE_SLOTS];
static u32 s_SnapFrame;         // the authority's frame of the last snapshot
static s32 s_Lead, s_Gap;       // frames: its age when it came, and frames since
u32 g_CoopCopiesEased;          // tests (coop.map): snapshots whose copies were eased, not jumped

static void ShiftCopy(s32 i, s32 dx, s32 dy) {
    Entity* e = &g_Entities[STAGE_ENTITY_START + i];
    Primitive* p;
    s32 n;

    if (!dx && !dy) {
        return;
    }
    e->posX.i.hi += dx;
    e->posY.i.hi += dy;
    if (s_MirrorPrims[i] < 0) {
        return;
    }
    for (p = &g_PrimBuf[s_MirrorPrims[i]], n = s_MirrorCount[i]; p && n--; p = p->next) {
        if (p->priority < UI_PRIORITY && !(p->drawMode & DRAW_ABSPOS)) {
            ShiftPrim(p, dx, dy);
        }
    }
}

static bool Moves(const Entity* e) { return !e->unk68 && (e->flags & FLAG_POS_CAMERA_LOCKED); }

#define PX(n) ((n) << 16)
static void Extrapolate(void) {
    u32 snapFrame = ROLL_SNAP[0], now = ROLL_SNAP[1];
    s32 i, gap = 0, ax, ay, wx, wy, tx, ty;
    bool fresh = false, eased = false;
    Entity* e;

    for (i = 0; i < STAGE_SLOTS && !fresh; i++) {
        fresh = s_Fresh[i];
    }
    if (!now) { // not online: as the snapshot has them
        for (i = 0; i < STAGE_SLOTS; i++) {
            s_Fresh[i] = s_Have[i] = false;
            s_ShownX[i] = s_ShownY[i] = 0;
        }
        return;
    }
    if (fresh) {
        gap = snapFrame - s_SnapFrame;
        s_Lead = (s32)(now - snapFrame);
        s_Lead = s_Lead < 0 ? 0 : s_Lead > LEAD_MAX ? LEAD_MAX : s_Lead;
        s_Gap = 0;
        s_SnapFrame = snapFrame;
    } else if (s_Gap < GAP_MAX) {
        s_Gap++;
    }
    for (i = 0; i < STAGE_SLOTS; i++) {
        e = &g_Entities[STAGE_ENTITY_START + i];
        if (!s_Mirrored[i] || !Moves(e)) {
            s_Fresh[i] = s_Have[i] = false;
            s_ShownX[i] = s_ShownY[i] = 0;
            continue;
        }
        if (s_Fresh[i]) { // the authority's spot, just copied (nothing of ours added yet)
            ax = e->posX.val + PX(g_Tilemap.scrollX.i.hi);
            ay = e->posY.val + PX(g_Tilemap.scrollY.i.hi);
            wx = s_AuthX[i] + PX(s_ShownX[i]); // where it was shown last frame
            wy = s_AuthY[i] + PX(s_ShownY[i]);
            if (s_Have[i] && s_HaveId[i] == e->entityId && gap > 0 && gap <= GAP_MAX &&
                ABS(ax - s_AuthX[i]) <= PX(MOVE_MAX) * gap && ABS(ay - s_AuthY[i]) <= PX(MOVE_MAX) * gap) {
                // smoothed: an enemy that steps a pixel every few frames moves a fraction a frame
                s_MotX[i] = (s_MotX[i] * 3 + (ax - s_AuthX[i]) / gap) / 4;
                s_MotY[i] = (s_MotY[i] * 3 + (ay - s_AuthY[i]) / gap) / 4;
            } else {
                s_MotX[i] = s_MotY[i] = 0;
            }
            tx = ax + s_MotX[i] * s_Lead;
            ty = ay + s_MotY[i] * s_Lead;
            if (s_Have[i] && s_HaveId[i] == e->entityId && ABS(wx - tx) <= PX(BLEND_MAX) &&
                ABS(wy - ty) <= PX(BLEND_MAX)) {
                s_OffX[i] = wx - tx;
                s_OffY[i] = wy - ty;
                eased |= ABS(wx - tx) >= PX(1) || ABS(wy - ty) >= PX(1);
            } else {
                s_OffX[i] = s_OffY[i] = 0;
            }
            s_AuthX[i] = ax;
            s_AuthY[i] = ay;
            s_ShownX[i] = s_ShownY[i] = 0; // the copy is at the authority's spot now
            s_Have[i] = true;
            s_HaveId[i] = e->entityId;
            s_Fresh[i] = false;
        }
        s_OffX[i] = s_OffX[i] / 4 * 3; // eased out, a quarter a frame
        s_OffY[i] = s_OffY[i] / 4 * 3;
        if (!s_Have[i]) {
            continue;
        }
        // in whole pixels of the room: the copy's own fraction stays the authority's
        tx = ((s_AuthX[i] + s_MotX[i] * (s_Lead + s_Gap) + s_OffX[i]) >> 16) - (s_AuthX[i] >> 16);
        ty = ((s_AuthY[i] + s_MotY[i] * (s_Lead + s_Gap) + s_OffY[i]) >> 16) - (s_AuthY[i] >> 16);
        ShiftCopy(i, tx - s_ShownX[i], ty - s_ShownY[i]);
        s_ShownX[i] = tx;
        s_ShownY[i] = ty;
    }
    g_CoopCopiesEased += eased;
}

// --- per frame

void SharedUpdate(void) {
    TrackRoom();
    TrackMenu();
    ReleaseGuestHold();
    if (g_GameState != Game_Play) {
        return;
    }
    if (g_api.o.HitDetection != HitDetectionWrap && g_api.o.HitDetection) {
        s_HitDetection = g_api.o.HitDetection;
        g_api.o.HitDetection = HitDetectionWrap;
    }
    if (g_GameStep == Play_Default) {
        PatchTargeting();
        VramPatch();
    }
    DecideRole();
    s_NStageSfx = 0;
    VramRecord(s_Role == ROLE_AUTHORITY);
    VramGuest(s_Role == ROLE_GUEST);
    SolidRecord(s_Role == ROLE_AUTHORITY);
    if (s_Role == ROLE_GUEST) {
        KeepStubbed();
        ApplySnapshot();
        Extrapolate();
    } else {
        RestoreOwnUpdate();
        if (g_api.o.Update == ((const Overlay*)STAGE_CODE)->Update) {
            g_api.o.Update = AuthorityStageUpdate;
        }
    }
}

void SharedAfterUpdate(void) {
    if (s_Role == ROLE_AUTHORITY && g_GameState == Game_Play && g_GameStep == Play_Default) {
        CaptureSnapshot();
    }
}

s32 SharedRole(void) { return s_Role; }

void SharedPresence(CoopPresence* p) {
    p->roomFrames = s_RoomFrames;
    p->scrollX = g_Tilemap.scrollX.i.hi;
    p->scrollY = g_Tilemap.scrollY.i.hi;
    p->role = s_Role;
    p->standSlot = SolidStandSlot();
}
