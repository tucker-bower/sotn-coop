// SOTN Co-op module: the hook table DRA jumps through, the mailbox, and presence.
#define COOP_MODULE
#include <game.h>
#include "coop_api.h"
#include "link.h"
#include "partner.h"
#include "familiar.h"
#include "message.h"
#include "arrive.h"
#include "boss.h"
#include "character.h"
#include "mist.h"
#include "carry.h"
#include "solid.h"
#include "progress.h"
#include "shared.h"
#include "spells.h"
#include "offhand.h"
#include "portrait.h"
#include "sprites.h"
#include "weapons.h"
#include "pvp.h"

bool DebugUpdate(void); // DRA
void RenderEntities(void);
void DrawMapCursor(void);

static bool UpdateHook(void);
static void RenderEntitiesHook(void);
static void DrawMapCursorHook(void);
static void StoreSaveDataHook(SaveData* save, s32 block, s32 cardIcon);
static void RenderPrimitivesHook(void);
static void PartnerHealth(void);
void RenderPrimitives(void); // DRA

// Fixed addresses: dra_hooks.ld. One jump per DRA hook.
__asm__(".section .coop-table, \"ax\"\n"
        ".set push\n.set noreorder\n"
        "j UpdateHook\nnop\n"
        "j RenderEntitiesHook\nnop\n"
        "j DrawMapCursorHook\nnop\n"
        "j StoreSaveDataHook\nnop\n"
        ".globl g_CoopCharacter\ng_CoopCharacter: .word 0\n" // coop_api.h
        ".globl g_CoopRicFile\ng_CoopRicFile: .space 24\n" // CdlFILE of COOPRIC.BIN (boot.c)
        ".globl g_CoopOptions\ng_CoopOptions: .word 0\n" // the player's OPT_* (characters/richter-ps1/coop_ric.h)
        ".globl g_CoopWeaponEntity\ng_CoopWeaponEntity: .word CoopWeaponEntity\n" // offhand.c (D105)
        "j RenderPrimitivesHook\nnop\n" // M13 (after the words above: their addresses are fixed)
        ".globl g_CoopHudCharacter\ng_CoopHudCharacter: .word 0\n" // coop_api.h
        ".globl g_CoopNumberEntity\ng_CoopNumberEntity: .word 0\n" // DRA's damage numbers, for Richter's and Maria's loops (#171)
        "j MakeAttHook\nnop\n" // #204: the status page's ATK for Richter and Maria (offhand.c)
        ".globl g_CoopPartnerVram\ng_CoopPartnerVram: .word 0x200\n" // M17: the partner body's VRAM bank, for its build (partner.c)
        ".set pop\n.previous");

CoopLink g_CoopLink = {COOP_MAGIC, COOP_LINK_VERSION, .build = COOP_BUILD};

// The mailbox's layout is a contract with the host, which reads and writes it by offset
// (link/mailbox.py), and with every savestate and F9 report. A field added or resized in link.h
// stops the build here until its offsets, mailbox.py and COOP_LINK_VERSION say the same
// (link/test_layout.py checks mailbox.py against these comments).
#define AT(field, offset) _Static_assert(__builtin_offsetof(CoopLink, field) == (offset), #field " moved")
AT(magic, 0x00);
AT(version, 0x04);
AT(heartbeat, 0x08);
AT(self, 0x0C);
AT(partner, 0x38);
AT(partnerAge, 0x64);
AT(out, 0x68);
AT(in, 0x870);
AT(dropped, 0x1078);
AT(cmd, 0x107C);
AT(cmdDone, 0x108C);
AT(saveSeq, 0x1090);
AT(saveOut, 0x1094);
AT(saveIn, 0x2260);
AT(saveBlock, 0x342C);
AT(cardResult, 0x3430);
AT(rank, 0x3434);
AT(snapOutSeq, 0x3438);
AT(snapOutSize, 0x343C);
AT(snapOut, 0x3440);
AT(snapInSeq, 0x12440);
AT(snapInSize, 0x12444);
AT(snapIn, 0x12448);
AT(control, 0x21448);
AT(character, 0x2144C);
AT(options, 0x21450);
AT(padExtra, 0x21454);
AT(selfSpriteCount, 0x21458);
AT(selfSprites, 0x2145C);
AT(partnerSpriteCount, 0x2163C);
AT(partnerSprites, 0x21640);
AT(selfPrimCount, 0x21820);
AT(selfPrims, 0x21824);
AT(partnerPrimCount, 0x21E24);
AT(partnerPrims, 0x21E28);
AT(selfPad, 0x22428);
AT(partnerPad, 0x2242C);
AT(selfHitCount, 0x22430);
AT(selfHits, 0x22434);
AT(partnerHitCount, 0x224F4);
AT(partnerHits, 0x224F8);
AT(rulesOff, 0x225B8);
AT(expPct, 0x225BC);
AT(dealtPct, 0x225BE);
AT(takenPct, 0x225C0);
AT(enemyHpPct, 0x225C2);
AT(ultimate, 0x225C4);
AT(build, 0x225C6);
AT(more, 0x225C8);
#undef AT
// The partner's status ranges are where this game's g_Status keeps them (retail, or Ultimate's)
_Static_assert(__builtin_offsetof(PlayerStatus, spellsLearnt) == STATUS_A - 0x80097964 &&
                   __builtin_offsetof(PlayerStatus, subWeapon) == STATUS_B - 0x80097964 &&
                   __builtin_offsetof(PlayerStatus, D_80097BF8) == STATUS_B - 4 - 0x80097964,
               "link.h's STATUS_A and STATUS_B aren't this game's g_Status (COOP_ULTIMATE?)");
_Static_assert(sizeof(CoopLink) == 0x23788 && sizeof(CoopPartnerIn) == 0x8E0, "CoopLink changed size");
_Static_assert(sizeof(CoopPresence) == 0x2C && sizeof(CoopEvent) == 8 && sizeof(CoopRing) == 0x808 &&
                   sizeof(CoopCommand) == 0x10 && sizeof(CoopSprite) == 0x14 && sizeof(CoopHit) == 0xC,
               "a mailbox record changed size");
_Static_assert(sizeof(CoopWeapon) == 0x7320 && sizeof(CoopFamiliar) == 0x10420 && sizeof(CoopStatus) == 0x84 &&
                   sizeof(CharBlob) == 0x20,
               "a blob the host writes changed size");

static void CapturePresence(CoopPresence* p) {
    Entity* pl = &PLAYER;
    u8 plDrawFlip;

    p->flags = 0;
    p->frame = g_Timer;
    if (g_GameState != Game_Play) {
        ArrivePresence(p);
        return;
    }
    p->flags = PRESENCE_IN_PLAY;
    p->character = CharacterLoaded();
    p->stage = g_CoopStage;
    p->roomLeft = g_Tilemap.left;
    p->roomTop = g_Tilemap.top;
    p->x = pl->posX.i.hi + g_Tilemap.scrollX.i.hi;
    p->y = pl->posY.i.hi + g_Tilemap.scrollY.i.hi;
    p->animSet = pl->animSet;
    p->animCurFrame = pl->animCurFrame;
    p->palette = pl->palette;
    p->drawFlags = pl->drawFlags;
    p->blendMode = pl->blendMode;
    p->zPriority = pl->zPriority;
    plDrawFlip = pl->unk5A < LEN(g_PlayerDraw) ? g_PlayerDraw[pl->unk5A].flipX : 0;
    // bit 0: the way the player faces (#274: a body that came in facing the other way threw backwards)
    p->flipX = (((pl->facingLeft << 1) ^ plDrawFlip) & ~1) | (pl->facingLeft ? 1 : 0) |
               (ArriveTeleportIn() ? FLIP_TELEPORT_IN : 0) |
               ((g_CoopLink.options & OPT_SHORTCUTS) ? FLIP_SHORTCUTS : 0) |
               (ArriveSkipVote() ? FLIP_SKIP_VOTE : 0) | CarryPresence() |
               (g_GameStep != Play_Default || ArriveBusy() ? FLIP_LOADING : 0);
    if (pl->animSet && (pl->animCurFrame & 0x7FFF)) {
        p->flags |= PRESENCE_SPRITE;
    }
    if (BossHere()) {
        p->flags |= PRESENCE_BOSS;
    }
    p->aggroSwitches = (BossSwitches() & 0x3FFF) | (WidescreenShape() << 14);
    if (ArriveSharedScene()) {
        p->flags |= PRESENCE_CUTSCENE;
    }
    ArrivePresence(p);
    SharedPresence(p);
}

void SsSetMVol(s16 voll, s16 volr);
extern s16 g_SeqPlayingId, g_volumeL, g_volumeR;
extern u8 g_MuteCd;    // DRA: while set, its sound update (func_801361F8) sets the CD volume to 0
extern s32 D_8013B694; // DRA: UnMuteCd counts it up, MuteCd zeroes it

// CONTROL_MUTE_MUSIC: silence the CD (XA) music through the game's own g_MuteCd, which its sound
// update honours at the end of every frame. Writing the volume ourselves (before #347) lost to
// that update, which set it back to g_CdVolume every frame: the muted game's music played in a
// slice of each frame, a crackle under the other game's music. The game mutes the CD itself while
// paused (MuteCd, UnMuteCd), so its own wish is kept, and given back on unmute. The Librarian's
// music isn't on the CD: it's a sequence, with its own volume.
static void MusicUpdate(void) {
    static bool muted;
    static u8 gameMute; // what the game itself wants g_MuteCd to be
    static s32 unmutes; // D_8013B694 when we last set g_MuteCd

    if (g_CoopLink.control & CONTROL_MUTE_MUSIC) {
        if (!muted || D_8013B694 != unmutes || !g_MuteCd) { // or the game called (Un)MuteCd since
            gameMute = g_MuteCd;
        }
        g_MuteCd = 1;
        unmutes = D_8013B694;
        if (g_SeqPlayingId) { // SsSeqSetVol left a third of it audible: the voices' master volume
            SsSetMVol(0, 0);
        }
        muted = true;
    } else if (muted) {
        g_MuteCd = gameMute;
        SsSetMVol(g_volumeL, g_volumeR);
        muted = false;
    }
}

// The castle's front door shuts for good behind the first player in, and with it the flag that
// keeps it shut, for both (src/st/e_castle_door.h). Whoever is still outside can't get in, however
// the door's tiles reached them, so for them it stays passable (playtest 2026-11-01).
#define DOOR_ROOM_LEFT 2
#define DOOR_ROOM_TOP 38
#define DOOR_X 105 // world x: past the door's far edge
#define DOOR_TILE_START 0x445
#define DOOR_TILE_STEP 0x20
static void CastleDoorUpdate(void) {
    static const u16 open[] = {0x6D1, 0x6D2, 0x6D3, 0x6D4, 0x6D5, 0x6D6, 0x6D3, 0x6D4};
    s32 i;

    if (g_GameState != Game_Play || g_StageId != STAGE_NO3 || g_Tilemap.left != DOOR_ROOM_LEFT ||
        g_Tilemap.top != DOOR_ROOM_TOP || !g_Tilemap.fg ||
        PLAYER.posX.i.hi + g_Tilemap.scrollX.i.hi >= DOOR_X) {
        return;
    }
    for (i = 0; i < LEN(open); i++) {
        g_Tilemap.fg[DOOR_TILE_START + i * DOOR_TILE_STEP] = open[i];
    }
}

// The buttons this game's player is moved by, for the partner's copy of them: none in a menu or
// on the map, and a scene's own steering while it holds the player (issue 151: the copy walked and
// jumped as the partner pressed buttons in their menu or through a scene).
static u32 PadDrivingPlayer(void) {
    if (g_GameEngineStep == Engine_Menu || g_GameEngineStep == Engine_Map || g_GameEngineStep == Engine_0x70) {
        return 0;
    }
    if (g_CutsceneHasControl) { // the scene's steering, as the player code reads it (src/dra/692E8.c)
        return g_Player.demo_timer ? g_Player.padSim & 0xFFFF : 0;
    }
    return g_pads[0].pressed; // spells steer with demo_timer too, from these buttons: the copy needs them
}

// Main loop, before UpdateGame. M2 applies the host's inbox here.
//
// The main loop runs UpdateGame only if DebugUpdate() returns nonzero, but in the US build
// DebugUpdate is empty (`jr ra`): it never sets a return value, and retail just happens to
// leave a nonzero v0. Returning DebugUpdate()'s "result" would return whatever our own code
// left in v0, and freeze the game whenever that's 0. So: call it, and always run the game.
// The stage that's loaded (#179). g_StageId usually is, but a mod can change it in play: the
// randomizer's 2nd-castle start sets it to RNO0 on the entrance's trap door, still in NO3, and a
// partner sent there landed in the inverted castle. What the partner is told, and what's compared
// with the partner's, is the loaded one: it's taken whenever a stage loads (Engine_Init), or the
// game isn't in play.
u16 g_CoopStage;

// SOTN Ultimate's Player Select, after name entry (its 2C048_mod_player_select.h: SEL's engine step
// 0x13): co-op's world is Alucard's whoever plays (design/M8; the lobby picks the character), and
// Ultimate's choices are the castle's (above), so the screen is passed through as Alucard: the
// cursor can't leave him, the first entry, and Cross answers each row, the last starting the game.
// This runs before the game's update, after the pads are read. g_CoopLink.build is read, not the
// constant, so retail's module is laid out the same (the launcher ships one coop.map).
#define ULT_PLAYER_SELECT_STEP 0x13
#define ULT_PLAYER_SELECT_EVERY 8 // frames between Cross presses: each row's answer lands
static void UltimatePlayerSelect(void) {
    if (g_CoopLink.build != BUILD_ULTIMATE || g_GameState != Game_MainMenu ||
        g_GameEngineStep != ULT_PLAYER_SELECT_STEP) {
        return;
    }
    g_pads[0].tapped &= ~(PAD_LEFT | PAD_RIGHT | PAD_UP | PAD_DOWN | PAD_TRIANGLE | PAD_START);
    if (g_Timer % ULT_PLAYER_SELECT_EVERY == 0) {
        g_pads[0].tapped |= PAD_CROSS;
    }
}

// SOTN Ultimate's "Ultimate settings" row on Alucard's System screen (its menu_mod_sysopt.h) sets the
// same four choices as its Player Select, which are the castle's in co-op: a change there would be
// undone the next frame. Its code is in ARC_F2.BIN, loaded with Alucard's sprites, and DRA's three
// stubs run it only while its header's magic is there, else retail's System screen (six rows). So
// the magic is cleared whenever the file is in, every frame, since each load brings it back.
#define ULT_SYSOPT_ADDR ((volatile u32*)0x8016DBF0) // its game_mod.h MOD_SYSOPT_ADDR
#define ULT_SYSOPT_MAGIC 0x80170000                  // ...and MOD_SYSOPT_MAGIC
static void UltimateSettingsRowOff(void) {
    if (g_CoopLink.build == BUILD_ULTIMATE && *ULT_SYSOPT_ADDR == ULT_SYSOPT_MAGIC) {
        *ULT_SYSOPT_ADDR = 0;
    }
}

static bool __attribute__((used)) UpdateHook(void) {
    s32 i;

    g_CoopLink.heartbeat++;
    // SOTN Ultimate's choices the castle decides (link.h CoopLink.ultimate): its game reads them from
    // g_Status.saveName[11] (its game_mod.h MOD_STATUS_FLAGS), which each player sets on its Player
    // Select and the save keeps. Every frame, so a save or a new game can't bring back another
    // choice. Built on retail too, where the host leaves it 0, so both builds lay out the same
    // (the launcher ships one coop.map).
    if (g_CoopLink.ultimate >> 8) {
        u8 decides = g_CoopLink.ultimate >> 8;
        g_Status.saveName[11] = (g_Status.saveName[11] & ~decides) | (g_CoopLink.ultimate & decides);
    }
    UltimateSettingsRowOff();
    UltimatePlayerSelect();
    WidescreenFrame();
    if (g_GameState != Game_Play || g_GameEngineStep == Engine_Init) {
        g_CoopStage = g_StageId;
    }
    PartnerBoot();
    CharacterFrame();
    SpellsUpdate();
    // M13: the partner's copy of us runs on these: after a spell shortcut has played its input in
    g_CoopLink.selfPad = PadDrivingPlayer();
    OffhandUpdate();
    WeaponsUpdate();
    FamiliarUpdate();
    PortraitUpdate();
    MusicUpdate();
    MessageUpdate();
    if (g_CoopLink.partnerAge < 0xFFFF) {
        g_CoopLink.partnerAge++;
    }
    for (i = 0; i < COOP_PARTNERS - 1; i++) {
        if (g_CoopLink.more[i].age < 0xFFFF) {
            g_CoopLink.more[i].age++;
        }
    }
    ProgressUpdate();
    MistStepUpdate();
    SharedUpdate();
    CastleDoorUpdate();
    BossUpdate();
    PvpUpdate();
    ProgressDamageTaken();
    DebugUpdate();
    CarryBefore();
    return ArriveFrame();
}

// The frame's RenderPrimitives: then the partner's primitives get the second bank's palettes.
static void __attribute__((used)) RenderPrimitivesHook(void) {
    u32 gt4 = g_GpuUsage.gt4, gt3 = g_GpuUsage.gt3;

    CharacterBeforePrims();
    FamiliarOwnPrims();
    RenderPrimitives();
    FamiliarOwnPrimsBack();
    PartnerAfterPrims(gt4, gt3);
    WidescreenAfterPrims();
}

// The save room's StoreSaveData (src/dra/62DEC.c): the game saved, so post the save.
static void __attribute__((used)) StoreSaveDataHook(SaveData* save, s32 block, s32 cardIcon) {
    CoopSaveRoomStore(save, block, cardIcon);
}

// After RenderEntities, the frame's game state is final: publish it, and draw the partner
// against it.
static void __attribute__((used)) RenderEntitiesHook(void) {
    u16 frame;

    SolidUpdateDone();
    CarryAfter();
    frame = PLAYER.animCurFrame;

    MistStepAfter();
    if (MistStepHidden()) {
        PLAYER.animCurFrame = 0; // not drawn this frame
    }
    PLAYER.animCurFrame = MAR_SAFE_FRAME(CharacterLoaded(), &PLAYER);
    OffhandRenderStart();
    CharacterRenderStart();
    FamiliarHideOwn();
    CarryHangStart(CharacterLoaded(), false, 0);
    RenderEntities();
    CarryHangEnd();
    FamiliarDrawOwn();
    CharacterRenderEnd();
    OffhandRenderEnd();
    PLAYER.animCurFrame = frame; // (the partner's frame swaps PLAYER out and back)
    PartnerFrame(); // M13: the partner's own update and drawing, after player 1's
    WeaponsDraw();
    PLAYER.animCurFrame = frame;
    SharedAfterUpdate();
    PartnerHealth();
    CapturePresence(&g_CoopLink.self);
    SpritesCapture();
    PrimsCapture();
    PvpCapture();
}

// The partner's health under this player's (issue 106): a bar, with the partner's game's own
// numbers, while it's heard from. OPT_PARTNER_HP, in Settings.
#define HP_BAR_X 8
#define HP_BAR_Y 46
#define HP_BAR_W 48
#define HP_BAR_H 3

static void Tile(s32 x, s32 y, s32 w, u8 r, u8 g, u8 b) {
    TILE* t = &g_CurrentBuffer->tiles[g_GpuUsage.tile];

    setTile(t);
    setXY0(t, x, y);
    setWH(t, w, HP_BAR_H);
    setRGB0(t, r, g, b);
    addPrim(&g_CurrentBuffer->ot[0x1F0], t);
    g_GpuUsage.tile++;
}

// M17: each partner's bar, one under another (partner 0's where it always was), in its colour.
static void PartnerHealth(void) {
    static const u8 s_Fill[COOP_PARTNERS][3] = {{0x30, 0xC0, 0x60}, {0xC0, 0x50, 0x40}, {0x40, 0xA0, 0xC0}};
    const CoopStatus* st;
    s32 hp, max, w, k, y = HP_BAR_Y;

    if (!(g_CoopLink.options & OPT_PARTNER_HP) || g_GameState != Game_Play) {
        return;
    }
    for (k = 0; k < COOP_PARTNERS; k++) {
        st = (const CoopStatus*)(k ? STATUS_MORE_ADDR(k) : STATUS_PARTNER_ADDR);
        if (st->magic != STATUS_MAGIC || PARTNER_AGE(k) > PARTNER_STALE_FRAMES || g_GpuUsage.tile + 2 >= MAX_TILE_COUNT) {
            continue;
        }
        hp = ((const s32*)st->a)[1]; // g_Status.hp, hpMax
        max = ((const s32*)st->a)[2];
        if (max <= 0) {
            continue;
        }
        w = hp <= 0 ? 0 : hp >= max ? HP_BAR_W : hp * HP_BAR_W / max;
        if (w) {
            Tile(HP_BAR_X, y, w, s_Fill[k][0], s_Fill[k][1], s_Fill[k][2]);
        }
        Tile(HP_BAR_X, y, HP_BAR_W, 0x20, 0x20, 0x28);
        y += HP_BAR_H + 2;
    }
}

static void PartnerCursor(s32 k);

// After the player's map cursor: one on each partner's map cell, partner 0's blue (M17: each
// partner's colour). Same animation and geometry as the player's (DrawMapCursor, src/dra/5087C.c).
static void __attribute__((used)) DrawMapCursorHook(void) {
    s32 k;

    DrawMapCursor();
    for (k = 0; k < COOP_PARTNERS; k++) {
        PartnerCursor(k);
    }
}

static void PartnerCursor(s32 k) {
    static const u8 s_Rgb[COOP_PARTNERS][3] = {{4, 8, 16}, {16, 6, 4}, {6, 14, 6}};
    const CoopPresence* p = PARTNER_PRESENCE(k);
    POLY_GT4* poly;
    s32 x, y, tick, size;

    if (PARTNER_AGE(k) > PARTNER_STALE_FRAMES || !(p->flags & PRESENCE_IN_PLAY) ||
        (p->stage & STAGE_INVERTEDCASTLE_FLAG) != (g_StageId & STAGE_INVERTEDCASTLE_FLAG) ||
        g_GpuUsage.gt4 >= MAX_POLY_GT4_COUNT) {
        return;
    }
    x = (p->roomLeft + (p->x >> 8)) * 4 - 14;
    y = (p->roomTop + (p->y >> 8)) * 4 - 13;
    if (g_StageId & STAGE_INVERTEDCASTLE_FLAG) {
        x -= 1;
        y -= 17;
    }
    tick = 0x3F - ((g_MapCursorTimer + 0x20) & 0x3F); // half a cycle out of phase with ours
    tick = 15 - (SQ(tick) >> 8);
    if (tick == 0) {
        tick = 15;
    }
    x += tick;
    y += tick;
    size = 32 - tick * 2;

    poly = &g_CurrentBuffer->polyGT4[g_GpuUsage.gt4];
    setPolyGT4(poly);
    setSemiTrans(poly, true);
    setShadeTex(poly, false);
    setXY4(poly, x, y, x + size, y, x, y + size, x + size, y + size);
    setUV4(poly, 0, 0, 32, 0, 0, 32, 32, 32);
    poly->tpage = 0x1A;
    poly->clut = g_ClutIds[0x170];
    setRGB0(poly, tick * s_Rgb[k][0], tick * s_Rgb[k][1], tick * s_Rgb[k][2]);
    setRGB1(poly, tick * s_Rgb[k][0], tick * s_Rgb[k][1], tick * s_Rgb[k][2]);
    setRGB2(poly, tick * s_Rgb[k][0], tick * s_Rgb[k][1], tick * s_Rgb[k][2]);
    setRGB3(poly, tick * s_Rgb[k][0], tick * s_Rgb[k][1], tick * s_Rgb[k][2]);
    addPrim(&g_CurrentBuffer->ot[OTSIZE - 1], poly);
    g_GpuUsage.gt4++;
}
