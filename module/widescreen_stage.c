// Widescreen (design/M19-widescreen.md): the stage's windows for its entities, as wide as the view.
//
// Every stage's code keeps its entities within a window of the game's 256-wide view: Update
// destroys an entity past x -64..320 (-128..384 for some) and freezes others past -64..320, and the
// spawner (UpdateRoomPosition, InitRoomEntities) brings a room's objects in at scroll - 64 and
// scroll + 320 (src/st/st_update.h, src/st/create_entity.h). A wider view shows past those edges,
// where enemies would freeze, vanish or pop in. While the view is wide, each window's x bounds
// are moved out by the view's extra width: the immediates in those three functions, found by
// their values (each upper bound with the nearest matching lower bound, so the y bounds, which use
// the same lower values, stay), and put back when the view isn't wide.
//
// Most stages' Update compiles its windows unsigned instead (#260): `(u16)(x + 64) < 385` is
// `addiu 64; sltiu 385` (-64..320), and `addiu 128; sltiu 513` (-128..384). Only the spawner's
// windows were widened there, so a door or an enemy spawned in the extra width was destroyed the
// next frame and never came back (the spawner had passed it): no red door to walk through at
// 21:9. Their x windows (the y ones end at 353 and 481) get the offset and the width widened.
#define COOP_MODULE
#include <game.h>
#include "link.h"
#include "shared.h"

void FlushCache(void); // main.exe

#define STAGE_HEADER ((Overlay*)0x80180000) // every stage's overlay starts with its table
#define SCAN_MAX 600                        // instructions per function, at most
#define NEAR 8                              // a lower bound's distance from its upper one
#define JR_RA 0x03E00008
#define OP(ins) ((ins) >> 26)
#define IMM(ins) ((s16)((ins) & 0xFFFF))
#define OP_ADDIU 0x09
#define OP_SLTI 0x0A
#define OP_SLTIU 0x0B
#define MAX_PATCHES 64
#define RS(ins) (((ins) >> 21) & 0x1F)
#define RT(ins) (((ins) >> 16) & 0x1F)
#define REG_SP 29

typedef struct {
    u32* at;
    u32 was, is;
} Patch;

Patch g_CoopStagePatches[MAX_PATCHES]; // tests read them (#437)
s32 g_CoopStagePatchCount;
static void* s_PatchedUpdate; // which overlay's code is patched (its Update), and for what width
static s32 s_PatchedExtra;
s32 g_CoopStageExtra; // the px a side the stage's windows are widened by now (tests read it)

// A window's bound is never a stack adjustment: `addiu sp,sp,320` ends a function with a 320-byte
// frame, and widening it moved the stack each time the function returned (#437).
static bool Imm(u32 ins) {
    return (OP(ins) == OP_ADDIU || OP(ins) == OP_SLTI) && RS(ins) != REG_SP && RT(ins) != REG_SP;
}

static void Set(u32* at, s32 value) {
    if (g_CoopStagePatchCount >= MAX_PATCHES) {
        return;
    }
    g_CoopStagePatches[g_CoopStagePatchCount].at = at;
    g_CoopStagePatches[g_CoopStagePatchCount].was = *at;
    *at = (*at & 0xFFFF0000) | (value & 0xFFFF);
    g_CoopStagePatches[g_CoopStagePatchCount].is = *at;
    g_CoopStagePatchCount++;
}

// The window's upper x bound and its lower partner: 320 (spawner) or 321 (Update's `x > 320`)
// with -64, and 385 with -128.
static s32 Lower(s32 upper) { return upper == 385 ? -128 : upper == 320 || upper == 321 ? -64 : 0; }

// An unsigned x window's size + 1 (sltiu), and its offset (the addiu just before it).
static s32 Offset(u32 ins) {
    return OP(ins) != OP_SLTIU ? 0 : IMM(ins) == 385 ? 64 : IMM(ins) == 513 ? 128 : 0;
}

// Returns how many immediates it moved.
static s32 Widen(u32* fn, s32 extra) {
    s32 i, j, lower, best, offset, before = g_CoopStagePatchCount;

    for (i = 0; i < SCAN_MAX && fn[i] != JR_RA; i++) {
        if ((offset = Offset(fn[i]))) {
            for (j = i - 1; j >= 0 && j >= i - NEAR; j--) {
                if (Imm(fn[j]) && OP(fn[j]) == OP_ADDIU && IMM(fn[j]) == offset) {
                    Set(&fn[j], offset + extra);
                    Set(&fn[i], IMM(fn[i]) + 2 * extra);
                    break;
                }
            }
            continue;
        }
        if (!Imm(fn[i]) || !(lower = Lower(IMM(fn[i])))) {
            continue;
        }
        best = -1;
        for (j = i - NEAR; j <= i + NEAR; j++) {
            if (j >= 0 && j != i && Imm(fn[j]) && IMM(fn[j]) == lower &&
                (best < 0 || (j > i ? j - i : i - j) < (best > i ? best - i : i - best))) {
                best = j;
            }
        }
        Set(&fn[i], IMM(fn[i]) + extra);
        if (best >= 0) {
            Set(&fn[best], lower - extra);
        }
    }
    return g_CoopStagePatchCount - before;
}

// A stage whose Update is a wrapper (SOTN Ultimate's Garden: ModGdnUpdate, its Update plus the red
// mist) has its windows in the function it calls: the first one it calls in the stage's code that
// has them.
#define OP_JAL 0x03
#define JAL_TARGET(at, ins) ((u32*)(((u32)(at) & 0xF0000000) | (((ins) & 0x03FFFFFF) << 2)))
static void WidenUpdate(u32* fn, s32 extra) {
    s32 i;
    u32* to;

    if (Widen(fn, extra)) {
        return;
    }
    for (i = 0; i < SCAN_MAX && fn[i] != JR_RA; i++) {
        to = JAL_TARGET(&fn[i], fn[i]);
        if (OP(fn[i]) == OP_JAL && (u32)to >= 0x80180000 && (u32)to < 0x80280000 && Widen(to, extra)) {
            return;
        }
    }
}

static void Restore(void) {
    while (g_CoopStagePatchCount) {
        g_CoopStagePatchCount--;
        *g_CoopStagePatches[g_CoopStagePatchCount].at = g_CoopStagePatches[g_CoopStagePatchCount].was;
    }
    s_PatchedUpdate = NULL;
    s_PatchedExtra = 0;
    g_CoopStageExtra = 0;
}

static void PatchWindows(s32 extra) {
    Overlay* o = STAGE_HEADER;

    // (a reload of the stage wipes them)
    bool ours = g_CoopStagePatchCount && *g_CoopStagePatches[0].at == g_CoopStagePatches[0].is;

    if (!ours) {
        g_CoopStagePatchCount = 0;
        s_PatchedUpdate = NULL;
        s_PatchedExtra = 0;
        if (!extra) {
            return; // off, and nothing of ours in the code: the game's own windows
        }
    }
    if (s_PatchedUpdate == (void*)o->Update && s_PatchedExtra == extra) {
        return;
    }
    if (ours && s_PatchedUpdate == (void*)o->Update) {
        Restore(); // the same stage at another width
    } else {
        g_CoopStagePatchCount = 0; // a new stage's code was loaded over the old: nothing of ours is left in it
        s_PatchedUpdate = NULL;
    }
    if (extra > 0 && (u32)o->Update >= 0x80180000 && (u32)o->Update < 0x80280000) {
        WidenUpdate((u32*)o->Update, extra);
        Widen((u32*)o->UpdateRoomPosition, extra);
        Widen((u32*)o->InitRoomEntities, extra);
        s_PatchedUpdate = (void*)o->Update;
        s_PatchedExtra = extra;
    }
    g_CoopStageExtra = s_PatchedExtra;
    FlushCache();
}

// The spawner brings a room's objects in only as the camera scrolls (UpdateRoomPosition), so
// widening its windows with the camera still brought nothing in: a guest a screen ahead of a
// standing authority found no platform there, and fell (#441: the Underground Caverns' ice
// platforms). Grown from `was` to `now`, each side's new width is spawned as if the camera had
// scrolled that far: the scroll delta seats the spawner's cursor at the old edge.
static void SpawnWider(Overlay* o, s32 was, s32 now) {
    s32 dx = g_ScrollDeltaX, dy = g_ScrollDeltaY;
    s32 scroll = g_Tilemap.scrollX.i.hi;
    s32 oldLeft = scroll - 64 - was, newLeft = scroll - 64 - now;

    g_ScrollDeltaY = 0;
    g_ScrollDeltaX = now - was;
    o->UpdateRoomPosition();
    if (oldLeft > 0) { // (the spawner stops at x 0: seat it at the old edge from there)
        g_ScrollDeltaX = -(oldLeft - (newLeft > 0 ? newLeft : 0));
        o->UpdateRoomPosition();
    }
    g_ScrollDeltaX = dx;
    g_ScrollDeltaY = dy;
}

// Each frame: the current stage's windows for the view's extra width (0: the game's own).
void WidescreenStage(s32 extra) {
    static void* s_Seen; // the stage's code last frame, and its windows' width then
    static s32 s_SeenExtra;
    Overlay* o = STAGE_HEADER;

    // Only a loaded stage (#437): a stage's header arrives before its code, so while it loads, Update
    // can point at the last stage's bytes. Patched then, the scan widened whatever the next stage had
    // loaded so far (the Royal Chapel's EntityBell: its `addiu sp,sp,320`), and as its first patch
    // survived the load, never looked again: the stack moved 38 bytes each time the bell returned.
    if (g_GameStep != Play_Default) {
        return;
    }
    PatchWindows(extra);
    // Not a guest: its own spawner is off, and its slots hold the authority's copies.
    if (s_Seen == (void*)o->Update && s_PatchedExtra > s_SeenExtra && SharedRole() != ROLE_GUEST) {
        SpawnWider(o, s_SeenExtra, s_PatchedExtra);
    }
    s_Seen = (void*)o->Update;
    s_SeenExtra = s_PatchedExtra;
}

bool WidescreenStagePatched(void) { return g_CoopStagePatchCount != 0; }
