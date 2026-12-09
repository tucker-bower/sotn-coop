// Putting a player somewhere, and what builds on it: teleport, respawn, the shared-room pause
// freeze, and joint saves (design/M3-teleport-respawn-save.md).
//
// Arrive(stage, room, x, y) uses the game's own door transition: one entry of the stage
// teleport table D_800A245C is borrowed, filled with the target, and selected through
// D_8006C374; then Play_PrepareNextStage loads the stage if needed, places the player on the
// right screen of the room, starts the music and the familiar, exactly as a door would.
#define COOP_MODULE
#include <game.h>
#include <sfx.h>
#include "arrive.h"
#include "character.h"
#include "boss.h"
#include "message.h"
#include "link.h"
#include "shared.h"
#include "progress.h"

extern RoomTeleport D_800A245C[]; // DRA: stage teleports (doors between stages)
extern RoomLoadDef* D_801375BC;   // DRA: the current room's RoomLoadDef (first member)
void HideMap(void);
s32 ApplySaveData(SaveData* save);
void StoreSaveData(SaveData* save, s32 block, s32 cardIcon);
static void UltimateSaveLayout(SaveData* save);
void SetGameState(GameState gameState);
void PlaySfx(s32 sfxId);
void StopSeq(void); // DRA (src/dra/sound.c)
void SetFadeMode(FadeModes fadeMode);
void UpdateFade(bool skipFollowup);
s32 func_801025F4(void); // the fade's progress: nonzero once a fade to black is complete

// The save room's memory card state machine (src/dra/62DEC.c). Static there, so the Makefile takes
// their addresses from dra.elf: SOTN Ultimate's DRA has them elsewhere. State 6 = saved, 7-11 = errors.
void func_80103EAC(void);
void func_80103ED4(void);
#define SaveCardReset func_80103EAC
#define SaveCardStep func_80103ED4
#define SAVE_CARD_OK 6
extern s32 D_80137E4C;  // its state
extern s32 D_80137E54;  // its mode (0: save to D_8006C378)
extern s32 D_80097924;  // memory card port
extern s32 D_8006C378;  // memory card block
extern bool D_80137598; // the player is in a save room
extern s32 D_801379BC;  // the save room's own sequence: 0 = idle (by the coffin, not saving)
#define MENU_STEP_INIT 0 // src/dra/menu.h (first value of the menu step enum)
// Entry 7: Play_LoadStageChr reloads the target stage's tile graphics only for a few entries
// (src/dra/game_handlers.c), and 7 is one. A normal door gets them from the CD room on the way.
#define BORROWED_TELEPORT 7
#define ARRIVE_TIMEOUT 600    // frames to get back into play before giving up

typedef enum { ARRIVE_IDLE, ARRIVE_PENDING, ARRIVE_LOADING } ArriveState;

static ArriveState s_State;
static u16 s_Stage, s_RoomId;
static s16 s_X, s_Y;
static u16 s_Timer;
static RoomTeleport s_Saved;

// Respawn and both-dead state
static bool s_WaitingForHost; // dead, partner dead too: the host decides (reload or Game Over)
static s32 s_DeathFade;       // frames into the fade to black before a respawn
#define DEATH_FADE_MAX 180    // the slow fade takes 128 frames
static bool s_AllowGameOver;
static bool s_SaveLoaded; // a save was applied: clear the load mode once back in play
static s32 s_BusyWait;    // dead, waiting for a busy partner to become reachable
#define PARTNER_BUSY_WAIT 1800 // then the game's own Game Over (the partner seems stuck)
#define STUCK_WALK_FRAMES 180  // a scripted walk that hasn't moved in this long is blocked...
#define STUCK_MOVED 8          // (it jitters a pixel or two against the wall)
#define ABS(x) ((x) < 0 ? -(x) : (x))
#define STUCK_HOP_X 16         // ...and hops up and on, in the direction it's walking
#define STUCK_HOP_Y 64
static bool s_DownForBoss; // dead while the partner fights a boss: respawn once it's over (D24)
static bool s_Revived;   // the arrival under way is a revive (M13: its teleport-in)
static void TeleportIn(void);
static void Revive(void);

// Pulled into the partner's boss fight / cutscene (design/M5): once per fight or cutscene
static bool s_BossPulled, s_CutscenePulled;
// After a boss pull, none for a while: a flying boss in a wide arena (the Lesser Demon) leaves one
// camera's view and comes back, and the two games pulled each other back and forth.
#define BOSS_PULL_COOLDOWN 600
static s16 s_BossPullCooldown;
// Cutscenes together (playtest 2026-10-20): the game whose scene starts holds on its first
// frame until the partner, pulled in, has its own copy running, so both play at the same time.
// A pulled-in game is a follower: nobody is pulled into a follower's scene (each copy used to
// pull the other back in when its player left the room, forever). After a scene, a short
// cooldown before this game can be pulled into another.
#define RICHTER_END_WAIT 4800 // frames a dead player waits for the partner's ending (boss.c; Dracula's
                              // last words take some 4,400), then as before
#define CS_HOLD_MAX 600      // frames the leader waits for the partner (10 s)
#define CS_HOLD_WAY_MAX 3600 // ...or 60 s while the partner is on its way: loading, in the opening
                             // video, or still in the prologue (playtest 2026-10-25: Death's scene at
                             // the entrance played for whoever finished the prologue first, alone)
#define CS_FOLLOW_MAX 300    // frames a pulled-in game waits for its copy of the scene to start
#define CS_COOLDOWN 300      // frames after a scene before this game can be pulled into another
#define CS_END_MAX 600       // frames a game whose scene ended waits for the partner's to end too (10 s: an idle
                             // partner stalls a scene that steers the player only while a direction is held)
static bool s_CsOn, s_CsFollower;
static s16 s_CsHold, s_CsFollowAge, s_CsCooldown, s_CsEndHold;

// The partner saved at a save room: this game writes its own memory card save for the same
// save room, through the game's own card code, frozen while it does (D46, D49).
static s16 s_GroundLeft = -1, s_GroundTop; // the room (map cell) the presence's ground spot is in
static u16 s_GroundStage;
static bool s_CardSaving;
static CoopCommand s_CardCmd;
static s32 s_PrevPort, s_PrevBlock;

static bool InNormalPlay(void) {
    return g_GameState == Game_Play && g_GameStep == Play_Default;
}

static bool IsPausedEngine(s32 step) {
    return step == Engine_Menu || step == Engine_Map || step == Engine_0x70;
}

// Online, the app's report boxes (F9) ran this game on with no buttons held, so the partner's link
// never stalled: enemies killed the player while they typed, and Game Over went on to the title
// (#192). Now the app holds it: the link runs, the game doesn't, and it counts as paused (D158).
bool ArriveHeld(void) {
    return (g_CoopLink.control & CONTROL_HOLD) && g_GameState == Game_Play;
}

// M17 step 5: the partner this game's arrivals, pulls, scene holds and revives are about this
// frame (s_F: CoopLink's partner k). With two players, always partner 0. With more: one fighting a
// boss, else one leading a scene, else one in this room, else one alive, else one heard from.
static s32 s_F;
#define FOCUS PARTNER_PRESENCE(s_F)

static s32 FocusScore(s32 k) {
    const CoopPresence* p = PARTNER_PRESENCE(k);
    bool alive = !(p->flags & PRESENCE_DEAD);

    if (PARTNER_AGE(k) > 30) {
        return 0;
    }
    if (!(p->flags & PRESENCE_IN_PLAY)) {
        return 1;
    }
    return alive && (p->flags & PRESENCE_BOSS)                                         ? 6
           : alive && (p->flags & PRESENCE_CUTSCENE) && !(p->flags & PRESENCE_CS_FOLLOWER) ? 5
           : alive && p->stage == g_CoopStage && p->roomLeft == g_Tilemap.left &&
                   p->roomTop == g_Tilemap.top                                          ? 4
           : alive                                                                      ? 3
                                                                                        : 2;
}

static void PickFocus(void) {
    s32 k, best = 0, score = FocusScore(0), sk;

    for (k = 1; k < COOP_PARTNERS; k++) {
        if ((sk = FocusScore(k)) > score) {
            best = k;
            score = sk;
        }
    }
    s_F = best;
}

static bool PartnerFresh(void) {
    return PARTNER_AGE(s_F) <= 30 && (FOCUS->flags & PRESENCE_IN_PLAY);
}

static bool PartnerReachable(void) {
    const CoopPresence* p = FOCUS;
    // Nobody teleports into or out of the prologue (it's together, but it's Richter's).
    return PartnerFresh() && !(p->flags & (PRESENCE_BUSY | PRESENCE_DEAD)) &&
           SAME_WORLD(p) && p->stage != STAGE_ST0 && g_StageId != STAGE_ST0;
}

// The partner's game is running but not in play yet (title, opening video, loading), or is
// still in the prologue while this game has left it: it's coming.
static bool PartnerOnItsWay(void) {
    const CoopPresence* p = FOCUS;
    if (PARTNER_AGE(s_F) > 30) {
        return false;
    }
    return !(p->flags & PRESENCE_IN_PLAY) || (p->stage == STAGE_ST0 && g_StageId != STAGE_ST0);
}

static bool SameRoomAsPartner(void) {
    const CoopPresence* p = FOCUS;
    return p->stage == g_CoopStage && p->roomLeft == g_Tilemap.left && p->roomTop == g_Tilemap.top;
}

static bool PartnerInBossFight(void) {
    return PartnerFresh() && (FOCUS->flags & PRESENCE_BOSS) && !(FOCUS->flags & PRESENCE_DEAD);
}

u16 CurrentRoomId(void) {
    if (!D_801375BC || !g_api.o.rooms) {
        return 0;
    }
    return (u8*)D_801375BC - 4 - (u8*)g_api.o.rooms; // RoomHeader is {left, top, right, bottom, load}
}

bool ArriveBusy(void) { return s_State != ARRIVE_IDLE; }

// A scene just ended here and the game still steers the player (its last part, after the
// dialogue: Death takes the gear then). No shared room forms meanwhile: as a guest, the partner's
// Death was the leader's copy and never took the partner's gear (M12). Only after a scene: a door
// steers the player for a moment too, and a guest must become one before its own enemies spawn.
bool SceneAftermath(void) {
    return s_CsCooldown && g_Player.demo_timer && SharedRole() == ROLE_NONE;
}

static const char* s_ArriveText; // shown once arrived (with a flash: Richter's Cross Crash fade)

void Arrive(u16 stage, u16 roomId, s16 x, s16 y) {
    s_ArriveText = NULL;
    s_Stage = stage;
    s_RoomId = roomId;
    s_X = x;
    s_Y = y;
    s_Timer = 0;
    s_State = ARRIVE_PENDING;
}

// The game reads the target stage twice (PSX_TO_STAGE_NO_GET: at Play_PrepareNextStage, then at
// Engine_Init), each time flipped into the castle the player is in (its own table's ids are the
// first castle's). Written relative to where the game is now, both reads give s_Stage, also from
// one castle to the other (a partner in the inverted castle): from the first castle, a raw
// STAGE_RNO1 loaded the inverted stage, then the second read turned it into NO1.
static u16 TeleportStage(void) {
    return s_Stage ^ (g_StageId & STAGE_INVERTEDCASTLE_FLAG);
}

// The game mirrors teleport positions in the inverted castle (func_800F14CC, at the stage's
// Engine_Init): pre-mirror them, from the target room's size in the stage's room table. For
// another stage, that table is in once its program has loaded (ArriveUpdate); before, an arrival
// there from another stage landed mirrored (x 16 at 497 in a two-screen room), beyond what the
// fine placement after arrival corrects.
static bool s_Mirrored;

static void PreMirror(RoomTeleport* tele) {
    RoomHeader* room = (RoomHeader*)((u8*)g_api.o.rooms + s_RoomId);

    tele->x = (((room->right - room->left) + 1) << 8) - s_X;
    tele->y = (((room->bottom - room->top) + 1) << 8) - s_Y;
    s_Mirrored = true;
}

static void ArriveStart(void) {
    RoomTeleport* tele = &D_800A245C[BORROWED_TELEPORT];

    // Leaving the Librarian's room another way than his door (report 20261208-131745): the game
    // undoes his room only when the player walks out of it (src/st/lib/e_shop.c: PlaySfx(7)). Stop
    // his theme now, a SEQ a stage change doesn't stop (queued, the stop was lost in the load; it
    // does nothing when none plays), and let
    // go of his scene: once the load changed g_StageId it read as a shared scene, and the load was
    // held for the partner until the arrival gave up, landing out of the castle.
    if (g_StageId == STAGE_LIB || g_StageId == STAGE_RLIB) {
        StopSeq();
        g_CutsceneHasControl = 0;
    }
    s_Saved = *tele;
    tele->x = s_X;
    tele->y = s_Y;
    s_Mirrored = !(s_Stage & STAGE_INVERTEDCASTLE_FLAG);
    if (!s_Mirrored && s_Stage == g_StageId) {
        PreMirror(tele);
    }
    tele->roomId = s_RoomId;
    tele->unk6 = g_StageId;
    tele->stageId = TeleportStage();
    if (g_GameEngineStep == Engine_Map) { // teleporting from the map screen
        D_800974A4 = 0;
    }
    HideMap();
    g_GameEngineStep = Engine_Normal;
    D_8003C730 = 0;
    D_8006C374 = BORROWED_TELEPORT;
    g_GameStep = Play_PrepareNextStage;
    s_State = ARRIVE_LOADING;
}

// First frame back in play: put the table entry back, then move the player to the exact spot.
// The door path already put the camera on the right screen, so this is a small move.
// Never in a doorway, and with no speed: a partner's ground spot is where it came in until it
// lands, and a player put there (pulled into a boss's room just after the partner) slid out
// through the door again (edges_boss_pull_mid_door).
#define ARRIVE_EDGE 40

static void ArriveFinish(void) {
    s32 dx, dy, x = s_X, w = g_Tilemap.hSize << 8;

    D_800A245C[BORROWED_TELEPORT] = s_Saved;
    if (w > 2 * ARRIVE_EDGE) {
        x = x < ARRIVE_EDGE ? ARRIVE_EDGE : x > w - ARRIVE_EDGE ? w - ARRIVE_EDGE : x;
    }
    dx = x - (PLAYER.posX.i.hi + g_Tilemap.scrollX.i.hi);
    dy = s_Y - (PLAYER.posY.i.hi + g_Tilemap.scrollY.i.hi);
    if (dx > -256 && dx < 256 && dy > -256 && dy < 256) {
        PLAYER.posX.i.hi += dx;
        PLAYER.posY.i.hi += dy;
    }
    PLAYER.velocityX = PLAYER.velocityY = 0;
    s_State = ARRIVE_IDLE;
    if (s_ArriveText) {
        CoopMessage(s_ArriveText);
        SetFadeMode(FADE_NONE); // the screen flashes as the player appears
    }
}

static void ArriveUpdate(void) {
    switch (s_State) {
    case ARRIVE_IDLE:
        break;
    case ARRIVE_PENDING:
        if (InNormalPlay() && !g_IsUsingCd &&
            (g_GameEngineStep == Engine_Normal || g_GameEngineStep == Engine_Map)) {
            ArriveStart();
        } else if (++s_Timer > ARRIVE_TIMEOUT) {
            s_State = ARRIVE_IDLE;
        }
        break;
    case ARRIVE_LOADING:
        D_800A245C[BORROWED_TELEPORT].stageId = TeleportStage(); // g_StageId has changed
        if (!s_Mirrored && g_StageId == s_Stage && g_GameStep <= Play_Default &&
            g_GameEngineStep == Engine_Init) { // the stage's program is in, the player not placed
            PreMirror(&D_800A245C[BORROWED_TELEPORT]);
        }
        if (InNormalPlay() && g_GameEngineStep == Engine_Normal) {
            ArriveFinish();
            if (s_Revived) {
                s_Revived = false;
                TeleportIn();
            }
        } else if (++s_Timer > ARRIVE_TIMEOUT) {
            D_800A245C[BORROWED_TELEPORT] = s_Saved;
            s_State = ARRIVE_IDLE;
        }
        break;
    }
}

// --- teleport: ✕ on the map screen goes to the partner

// The map screen says what ✕ does, while the partner can be reached (Tucker, 1.2.1).
static void TeleportPrompt(void) {
    if (InNormalPlay() && g_GameEngineStep == Engine_Map && !ArriveBusy() && !RULE_OFF(RULE_NO_MAP_TELEPORT) &&
        g_CoopLink.partnerAge <= 60 && !BossHere() && PartnerReachable()) {
        CoopPrompt(MESSAGE_CROSS " Go to partner");
    } else {
        CoopPromptOff();
    }
}

static void TeleportInput(void) {
    const CoopPresence* p = FOCUS;

    if (!InNormalPlay() || g_GameEngineStep != Engine_Map || !(g_pads[0].tapped & PAD_CROSS) ||
        ArriveBusy() || RULE_OFF(RULE_NO_MAP_TELEPORT)) {
        return;
    }
    if (BossHere()) { // no running from a boss fight (design/M5)
        PlaySfx(SFX_UI_ERROR);
        CoopMessage("Can't leave a boss fight");
        return;
    }
    if (!PartnerReachable()) {
        PlaySfx(SFX_UI_ERROR);
        CoopMessage("Partner out of reach");
        return;
    }
    PlaySfx(SFX_UI_CONFIRM);
    Arrive(p->stage, p->roomId, p->groundX, p->groundY);
    s_ArriveText = "Joined partner";
}

void ArriveFollow(void) {
    const CoopPresence* p = FOCUS;

    if (!ArriveBusy() && !BossHere() && PartnerReachable()) {
        Arrive(p->stage, p->roomId, p->groundX, p->groundY);
    }
}

// --- death: respawn at the partner instead of Game Over (D24)

// M13 step 4: a revived player comes in with its own character's teleport-in (Alucard's light,
// Richter's and Maria's own), from its own player init as after the library's teleporter
// (D_80097C98 6: it also picks the stage at a load, so it's set only around the init). The
// partner's copy of it plays the same (presence: FLIP_TELEPORT_IN, partner.c).
void AluInit(void); // DRA
#define TELEPORT_IN_FRAMES 90
static u16 s_TeleportIn; // frames left showing it in presence

bool ArriveTeleportIn(void) { return s_TeleportIn != 0; }
bool ArriveCardSaving(void) { return s_CardSaving; }
u32 g_CoopTeleportIns; // teleport-ins played (tests read it: coop.map)

static void TeleportIn(void) {
    s16 x = PLAYER.posX.i.hi, y = PLAYER.posY.i.hi;
    s32 saved = D_80097C98;

    D_80097C98 = 6;
    if (CharacterLoaded() == CHAR_ALUCARD) {
        AluInit();
    } else {
        g_PlOvl.D_8013C004(0);
    }
    D_80097C98 = saved;
    PLAYER.posX.i.hi = x;
    PLAYER.posY.i.hi = y;
    s_TeleportIn = TELEPORT_IN_FRAMES;
    g_CoopTeleportIns++;
}

// Fairy revive (design/M13): an Alucard partner in this room with the faerie out, and a Life Apple
// in the shared bag, revives this player where it fell instead of at the partner. The apple goes,
// in both games (EV_USED).
static bool FairyRevive(void) {
    const CoopPresence* p = FOCUS;
    const CoopFamiliar* f = (const CoopFamiliar*)FAMILIAR_PARTNER_ADDR;

    if (!PartnerFresh() || (p->flags & (PRESENCE_DEAD | PRESENCE_BUSY)) || p->character != CHAR_ALUCARD ||
        !SameRoomAsPartner() || f->magic != FAMILIAR_MAGIC || f->servant != FAM_ACTIVE_FAERIE ||
        !g_Status.equipHandCount[ITEM_LIFE_APPLE] || !ProgressEmit(EV_USED, ITEM_LIFE_APPLE, 0)) {
        return false;
    }
    g_Status.equipHandCount[ITEM_LIFE_APPLE]--;
    s_DeathFade = 0;
    Revive();
    TeleportIn(); // the dying player entity, started again where it is
    CoopMessage("Your partner's faerie revived you");
    return true;
}

// Richter's or Maria's own faerie with a Life Apple (#422): she takes it and freezes the game
// (Engine_5, unk28 0xFFF) until her revive ends the freeze. DRA runs the player and the faerie in
// that freeze only for Alucard (src/dra/5087C.c, case 0x5), so for them it was frozen for good. The
// apple's paid: revived where they fell, as Alucard is, and the faerie goes back to following, as
// her own revive ends (src/servant/tt_002/faerie.c, UpdateServantUseLifeApple).
#define FREEZE_FAERIE_APPLE 0xFFF
#define FAERIE_DEFAULT_MODE 0xD1   // FAERIE_MODE_DEFAULT_UPDATE: SERVANT_ID(1)
#define FAERIE_LIFE_APPLE_MODE 0xD2 // FAERIE_MODE_USE_LIFE_APPLE
static bool OwnFaerieRevive(void) {
    s32 i;

    if (CharacterLoaded() == CHAR_ALUCARD || g_GameState != Game_Play || g_StageId == STAGE_ST0 ||
        g_GameEngineStep != Engine_5 || g_unkGraphicsStruct.unk28 != FREEZE_FAERIE_APPLE) {
        return false;
    }
    for (i = 4; i < 8; i++) { // the familiar's slots (DRA's func_8011A870)
        if (g_Entities[i].entityId == FAERIE_LIFE_APPLE_MODE) {
            g_Entities[i].entityId = FAERIE_DEFAULT_MODE;
            g_Entities[i].step = 0;
        }
    }
    g_unkGraphicsStruct.unk28 = 0;
    s_DeathFade = 0;
    Revive();
    TeleportIn();
    CoopMessage("Your faerie revived you");
    return true;
}

static void Revive(void) {
    g_Status.hp = g_Status.hpMax;
    g_Status.mp = g_Status.mpMax;
    // DEAD while dying; UNK80000 when the death animation is over and the engine goes to
    // Engine_10 (src/dra/5087C.c).
    g_Player.status &= ~(PLAYER_STATUS_DEAD | PLAYER_STATUS_UNK80000);
    g_GameEngineStep = Engine_Normal; // Arrive's stage load re-initializes the player entity
    g_MenuStep = MENU_STEP_INIT;
}

// Returns false to hold this frame's game update (dead, waiting for the host).
static bool DeathUpdate(void) {
    const CoopPresence* p = FOCUS;

    if (OwnFaerieRevive()) {
        return true;
    }
    if (g_GameState != Game_Play || g_GameEngineStep != Engine_10 ||
        g_MenuStep != MENU_STEP_INIT) {
        s_WaitingForHost = false;
        s_AllowGameOver = false;
        s_BusyWait = 0;
        s_DeathFade = 0;
        s_DownForBoss = false;
        return true;
    }
    // Engine_10 at MENU_STEP_INIT: this frame's update would start the Game Over.
    // Richter or Dracula died: the game is ending, here too, when the partner's does (boss.c). Its ending
    // takes it out of play (not fresh) a moment before it says so: wait for that, not a Game Over.
    if (BossFinalGone() && !s_AllowGameOver && ++s_BusyWait <= RICHTER_END_WAIT) {
        return false;
    }
    if (s_AllowGameOver || !PartnerFresh() || g_StageId == STAGE_ST0) {
        return true; // playing alone, the prologue, or the host said so: the game's own Game Over
    }
    if (!s_DeathFade && !RULE_OFF(RULE_NO_FAERIE_REVIVE) && FairyRevive()) {
        return true;
    }
    if (!(p->flags & PRESENCE_DEAD)) {
        // First the screen fades to black (playtest 1: it used to cut straight to the load,
        // which looked like a freeze). The game is held meanwhile, so run the fade here.
        if (s_DeathFade < DEATH_FADE_MAX) {
            if (!s_DeathFade++) {
                SetFadeMode(FADE_TO_BLACK_SLOW);
            }
            UpdateFade(true);
            if (!func_801025F4()) {
                return false;
            }
            s_DeathFade = DEATH_FADE_MAX;
        }
        // The partner is fighting a boss: stay down until it's over (D24).
        if (PartnerInBossFight()) {
            if (!s_DownForBoss) {
                s_DownForBoss = true;
                CoopMessageNow("Partner fights on alone");
            }
            return false;
        }
    }
    // The castle's rules: no revive. Stay down; when the partner falls too, the host decides.
    if (RULE_OFF(RULE_NO_REVIVE) && !(p->flags & PRESENCE_DEAD)) {
        if (!s_DownForBoss) {
            s_DownForBoss = true;
            CoopMessageNow("Down until your partner falls");
        }
        return false;
    }
    if (!(p->flags & PRESENCE_DEAD) && PartnerReachable()) {
        s_DeathFade = 0;
        s_DownForBoss = false;
        Revive();
        Arrive(p->stage, p->roomId, p->groundX, p->groundY);
        s_ArriveText = "Revived by partner";
        s_Revived = true;
        // Start loading in this same frame: one more frame of the dying player entity would
        // set the death bits (and Engine_10) again. The load replaces the entity.
        ArriveUpdate();
        return true;
    }
    if (!(p->flags & PRESENCE_DEAD)) {
        // The partner is alive but busy (loading, a cutscene): wait for them a little, then
        // give up. Holding forever froze the game (playtest 1).
        if (++s_BusyWait > PARTNER_BUSY_WAIT) {
            s_BusyWait = 0;
            CoopMessageNow("Your partner seems stuck");
            return true;
        }
        return false;
    }
    s_WaitingForHost = true; // both dead: hold until the host decides (reload, or Game Over)
    return false;
}

// --- boss fights and cutscenes: the partner is pulled in (design/M5)

// A scene both players share. The Librarian's isn't: it keeps control for as long as a player is
// in his shop, so a partner pulled in stayed behind in its own copy once the first player left.
bool ArriveSharedScene(void) {
    return g_CutsceneHasControl && g_StageId != STAGE_LIB && g_StageId != STAGE_RLIB;
}

// Some scripts steer the player with jumps only Alucard can make: the walk to the warp after
// Richter's fight holds Cross once, and Richter walks into the ledge forever, with pause and map
// off. A blocked walk is put over the obstacle instead.
static void StuckWalkRescue(void) {
    static s32 x; // the world position: on screen, a walk the camera follows stands still
    static u16 still;
    Entity* pl = &PLAYER;

    if (!InNormalPlay() || g_GameEngineStep != Engine_Normal || !g_Player.demo_timer ||
        !(g_Player.padSim & (PAD_LEFT | PAD_RIGHT)) || ABS(g_PlayerX - x) >= STUCK_MOVED) {
        x = g_PlayerX;
        still = 0;
    } else if (++still >= STUCK_WALK_FRAMES) {
        still = 0;
        s32 dx = (g_Player.padSim & PAD_LEFT) ? -STUCK_HOP_X : STUCK_HOP_X;

        pl->posX.i.hi += dx; // the world position too, or the camera puts the player back
        g_PlayerX += dx;
        pl->posY.i.hi -= STUCK_HOP_Y;
        g_PlayerY -= STUCK_HOP_Y;
    }
}

// Stuck in a fall (#336): Richter, in the Marble Gallery, ended up inside the floor at the room's
// bottom, falling (velocity down, not on the ground) without moving, and stayed there. A fall that
// goes nowhere for FALL_STUCK_FRAMES puts the player back on their last spot on the floor.
//
// That spot is on the room's own floor (#364): stood on a lift, it was where the lift had been,
// and once the lift had gone each rescue dropped the player down the empty shaft again, for good
// (1.4.2 report 20261122-233011, revived onto the partner on the entrance's lift). A spot over a
// solid tile is kept even into the next rooms: going back a room beats falling again.
#define FALL_STUCK_FRAMES 90
#define FEET_MIN 8 // px below the player's position where a floor tile counts as the one stood on
#define FEET_MAX 40

static bool Solid(s32 x, s32 y);
u16 g_CoopSafeSpot[4]; // stage, room, x, y: where a stuck fall puts the player (tests read it)

// A spot in a cell of another of the stage's rooms (report 20261208-210833): the Royal Chapel's
// tall room (26,10)-(29,13) holds the save room's cell (29,13), and an exit entity shortens the
// room so walking there loads the save room. A player put back in that cell reloaded the tall room
// every 15 frames, for good. Never a spot to put a player back on.
static bool InAnotherRoom(s32 x, s32 y) {
    const RoomHeader* room;
    const RoomHeader* here = (const RoomHeader*)((u8*)D_801375BC - 4);
    s32 cx = g_Tilemap.left + (x >> 8), cy = g_Tilemap.top + (y >> 8);

    if (!D_801375BC || !g_api.o.rooms || x < 0 || y < 0) {
        return false;
    }
    for (room = g_api.o.rooms; room->left != 0x40; room++) {
        if (room != here && cx >= room->left && cx <= room->right && cy >= room->top && cy <= room->bottom) {
            return true;
        }
    }
    return false;
}

static bool OnTileFloor(void) {
    s32 k;

    for (k = FEET_MIN; k <= FEET_MAX; k += 4) {
        if (Solid(PLAYER.posX.i.hi, PLAYER.posY.i.hi + k)) {
            return true;
        }
    }
    return false;
}

static void StuckFallRescue(void) {
    static s32 y;
    static u16 still;
    const CoopPresence* self = &g_CoopLink.self;
    s32 now = PLAYER.posY.i.hi + g_Tilemap.scrollY.i.hi;

    // The last spot stood on: on the ground and not falling (in the floor the game counts the
    // player as on the ground too, so the presence's ground spot can be the sunk one), over a tile
    if (InNormalPlay() && g_GameEngineStep == Engine_Normal && (self->flags & PRESENCE_IN_PLAY) &&
        !(self->flags & (PRESENCE_BUSY | PRESENCE_DEAD)) && !ArriveHeld() && (g_Player.vram_flag & 1) &&
        PLAYER.velocityY <= 0 && !still && OnTileFloor() && !InAnotherRoom(self->x, self->y)) {
        g_CoopSafeSpot[0] = self->stage;
        g_CoopSafeSpot[1] = self->roomId;
        g_CoopSafeSpot[2] = self->x;
        g_CoopSafeSpot[3] = self->y;
    }
    if (!InNormalPlay() || g_GameEngineStep != Engine_Normal || g_CutsceneHasControl || g_Player.demo_timer ||
        PLAYER.velocityY <= 0 || !(self->flags & PRESENCE_IN_PLAY) || now != y) {
        y = now;
        still = 0;
    } else if (++still >= FALL_STUCK_FRAMES) {
        still = 0;
        if (g_CoopSafeSpot[0] == self->stage && (g_CoopSafeSpot[2] || g_CoopSafeSpot[3])) {
            Arrive(g_CoopSafeSpot[0], g_CoopSafeSpot[1], g_CoopSafeSpot[2], g_CoopSafeSpot[3]);
        } else {
            Arrive(self->stage, self->roomId, self->groundX, self->groundY);
        }
    }
}

// Bounced between rooms (#363): Ultimate Richter, in the Castle Keep, came into (38,9) above its
// top edge, so it sent him back up, into (38,8) below its bottom edge, and back down, every 14
// frames, for good. A room change after less than BOUNCE_PLAY frames in play since the last one is
// a bounce (no one walks through doors that fast); BOUNCES of them put the player on their last
// spot on the floor (StuckFallRescue's). A change is a room load (DRA's Engine_3), not a new left
// and top: a room that loads itself keeps them, and did so every 15 frames (report 20261208-210833).
#define BOUNCE_PLAY 8
#define BOUNCES 3
u32 g_CoopBounceRescues; // tests read it

static void RoomBounceRescue(void) {
    static bool loading, loaded;
    static u16 played, bounces;
    bool load = g_GameEngineStep == Engine_3 && !loading;

    loading = g_GameEngineStep == Engine_3;
    if (load) {
        bounces = loaded && played < BOUNCE_PLAY ? bounces + 1 : 0;
        loaded = true;
        played = 0;
        if (bounces >= BOUNCES && (g_CoopSafeSpot[2] || g_CoopSafeSpot[3])) {
            bounces = 0;
            g_CoopBounceRescues++;
            Arrive(g_CoopSafeSpot[0], g_CoopSafeSpot[1], g_CoopSafeSpot[2], g_CoopSafeSpot[3]);
        }
    } else if (InNormalPlay() && g_GameEngineStep == Engine_Normal && played < 0xFFFF) {
        played++;
    }
}

// Locked out of the fight (#248): a partner who stays at an arena's door while the other walks in
// is shut out when the door closes (the fake trio's: and its way out loads the arena again, at the
// door, so they're stuck in the doorway until the fight ends). In a boss fight both share, with a
// wall between the two players at about the same height for LOCKED_OUT_FRAMES, this one is put on the
// partner's ground spot, if the wall is between this one and the boss and not between the partner
// and it. A wall: solid at the body's chest and head at some x between them.
#define LOCKED_OUT_FRAMES 300
#define LOCKED_OUT_FLOOR 96 // px: the two at about the same height (the trio's doorstep is 80 up)
#define LOCKED_OUT_STEP 8

void CheckCollision(s32 x, s32 y, Collider* res, s32 unk); // DRA
static bool CanBePulled(bool sameRoom);

static bool Solid(s32 x, s32 y) {
    Collider col;

    CheckCollision(x, y, &col, 0);
    return col.effects & EFFECT_SOLID;
}

static bool WallBetween(s32 x0, s32 x1, s32 y) {
    s32 x, step = x1 > x0 ? LOCKED_OUT_STEP : -LOCKED_OUT_STEP;

    for (x = x0 + step; step > 0 ? x < x1 : x > x1; x += step) {
        if (Solid(x, y) && Solid(x, y - 16)) {
            return true;
        }
    }
    return false;
}

static void LockedOutRescue(void) {
    static u16 s_Out;
    const CoopPresence* p = FOCUS;
    Entity* pl = &PLAYER;
    s32 x = pl->posX.i.hi, y = pl->posY.i.hi;
    s32 gx = p->groundX - g_Tilemap.scrollX.i.hi, gy = p->groundY - g_Tilemap.scrollY.i.hi;

    const Entity* boss = BossNearest(x);

    // the one locked out: a wall between them and the boss, and none between the partner and it
    if (!PartnerInBossFight() || !boss || !SameRoomAsPartner() || !CanBePulled(true) ||
        (p->flags & (PRESENCE_BUSY | PRESENCE_CUTSCENE)) || RULE_OFF(RULE_NO_BOSS_PULL) ||
        p->groundX < 0 || p->groundX >= (g_Tilemap.hSize << 8) || p->groundY < 0 ||
        p->groundY >= (g_Tilemap.vSize << 8) || ABS(gy - y) > LOCKED_OUT_FLOOR || ABS(gx - x) >= 256 ||
        !WallBetween(x, gx, y) || !WallBetween(x, boss->posX.i.hi, y) ||
        WallBetween(gx, boss->posX.i.hi, gy)) {
        s_Out = 0;
        return;
    }
    if (++s_Out < LOCKED_OUT_FRAMES) {
        return;
    }
    s_Out = 0;
    pl->posX.i.hi += gx - x; // the world position too, or the camera puts the player back
    g_PlayerX += gx - x;
    pl->posY.i.hi += gy - y;
    g_PlayerY += gy - y;
    pl->velocityX = pl->velocityY = 0;
    CoopMessage("Back beside your partner");
}

// sameRoom: a cutscene pulls a partner in the same room too, to the spot that started it
// (playtest 2026-10-25: two players in one room each started a room's scene on their own).
static bool CanBePulled(bool sameRoom) {
    return InNormalPlay() && g_GameEngineStep == Engine_Normal && !ArriveBusy() &&
           !(g_Player.status & PLAYER_STATUS_DEAD) && !g_CutsceneHasControl &&
           (sameRoom || !SameRoomAsPartner()) && !s_CardSaving && !D_80137598;
}

static void PullIn(void) {
    const CoopPresence* p = FOCUS;

    if (s_BossPullCooldown) {
        s_BossPullCooldown--;
    }
    if (BossFinalGone()) { // the game is ending: never pulled (boss.c)
        return;
    }
    // A partner leaving a scene by teleport still had the scene's flag, with the new stage and a
    // mid-load position: this player was pulled there, and its own room change then hung on a
    // graphics load that never ended (session_crawl, the Royal Chapel).
    if (p->flipX & FLIP_LOADING) {
        return;
    }
    // Once per fight, unless this player left the room mid-fight: knocked back through the door
    // from the arrival spot at its edge (Karasuman's), they'd never see the boss again.
    if (!PartnerInBossFight() || (s_BossPulled && !s_BossPullCooldown && !ArriveBusy() && !SameRoomAsPartner())) {
        s_BossPulled = false;
    } else if (!s_BossPulled && !s_BossPullCooldown && !(p->flags & PRESENCE_BUSY) && // not mid-intro
               !RULE_OFF(RULE_NO_BOSS_PULL) &&
               // Never out of this player's own fight: a partner just out of an arena's stage still
               // showed its boss for a frame or two, and pulled this player out of the fight (#248)
               !BossHere() &&
               CanBePulled(false)) { // the same room is never reloaded: the fight is shared (shared.c)
        s_BossPulled = true;
        s_BossPullCooldown = BOSS_PULL_COOLDOWN;
        Arrive(p->stage, p->roomId, p->groundX, p->groundY);
        s_ArriveText = "Partner is fighting a boss!";
        return;
    }
    // Never back into the prologue from the castle; within the prologue, yes (design/M12).
    if (!PartnerFresh() || !(p->flags & PRESENCE_CUTSCENE) || (p->flags & PRESENCE_DEAD) ||
        (p->stage == STAGE_ST0 && g_StageId != STAGE_ST0) || !SAME_WORLD(p)) {
        s_CutscenePulled = false;
    } else if (!s_CutscenePulled && !(p->flags & PRESENCE_CS_FOLLOWER) && !s_CsCooldown && CanBePulled(true) &&
               !RULE_OFF(RULE_NO_SCENE_PULL)) {
        // The partner is busy (the cutscene has control): arrive anyway. This game runs its
        // own copy of the scene; the flags it sets are shared, so it plays out the same.
        s_CutscenePulled = true;
        s_CsFollower = true;
        s_CsFollowAge = 0;
        Arrive(p->stage, p->roomId, p->groundX, p->groundY);
    }
}

// Before PullIn: the edges of this game's own cutscenes.
static void CutsceneTrack(void) {
    const CoopPresence* p = FOCUS;
    bool on = ArriveSharedScene();

    if (s_CsCooldown) {
        s_CsCooldown--;
    }
    if (on && !s_CsOn && !s_CsFollower && !(p->flags & PRESENCE_DEAD) && !BossFinalGone() &&
        !RULE_OFF(RULE_NO_SCENE_PULL) &&
        ((PartnerFresh() && !(p->flags & PRESENCE_CUTSCENE) && SAME_WORLD(p) &&
          (p->stage != STAGE_ST0 || g_StageId == STAGE_ST0)) ||
         PartnerOnItsWay())) {
        s_CsHold = 1; // the partner will be pulled in: wait for it
    }
    if (!on && s_CsOn) {
        s_CsFollower = false;
        s_CsHold = 0;
        s_CsCooldown = CS_COOLDOWN;
        // The partner's copy of the scene is still running in this room: both players get
        // control back together (M12: scenes driven by where each player is drift apart).
        if (PartnerFresh() && (p->flags & PRESENCE_CUTSCENE) && SameRoomAsPartner() && !BossFinalGone()) {
            s_CsEndHold = 1;
        }
    }
    if (s_CsFollower && !on && !ArriveBusy() && ++s_CsFollowAge > CS_FOLLOW_MAX) {
        s_CsFollower = false; // pulled in, but no scene here: an ordinary game again
    }
    s_CsOn = on;
}

// Start asks to skip a scene (issue 107): this game's Start does nothing else during one, the
// partner sees a note, and the presence says so. The game itself only lets a scene be skipped after
// it's been seen in a finished game, and only in some stages, so nothing here ends it: with both
// asking, the launchers run the scene at high speed (gameview.py).
// SOTN Ultimate lets Start skip any scene (its MOD_SKIP_ANY_CUTSCENE: every scene's seen bit is set),
// running the rest of the script fast, so the scene's results stay. There, once every player in the
// scene has asked (the launchers' rule: link/mailbox.py scene_speed), this game's Start is given
// back every few frames until the game's own skip ends the scene (D243).
#define SKIP_EVERY 8 // frames between the Starts given back: a scene reads it only at some of its steps
static bool s_SkipVote, s_SkipNoted;
static u16 s_SkipFrames;

bool ArriveSkipVote(void) { return s_SkipVote; }

// Every player in a scene asked to skip it, with this one: alone in the session, or with at least
// one partner in a scene too (any partner's, as scene_speed counts them).
static bool EveryoneSkips(void) {
    s32 k, here = 0, inScene = 0;

    if (!s_SkipVote) {
        return false;
    }
    for (k = 0; k < COOP_PARTNERS; k++) {
        const CoopPresence* p = PARTNER_PRESENCE(k);
        if (PARTNER_AGE(k) > 30) {
            continue;
        }
        here++;
        if (p->flags & PRESENCE_CUTSCENE) {
            if (!(p->flipX & FLIP_SKIP_VOTE)) {
                return false;
            }
            inScene++;
        }
    }
    return !here || inScene;
}

// The prologue's text crawl, after Dracula falls (src/st/st0/prologue_scroll.c, steps 6 and 7).
// The game lets Start skip it only once it's been seen or the game finished; every new castle has
// a fresh card, so it was 110 s each time (#159). Here Start skips it, as the game's own skip does.
// It's each player's own: nothing in it is shared, and nobody waits for it.
#define CRAWL_SKIP_STEP 16 // Play_16: the crawl's fade-out
static bool PrologueCrawlSkip(void) {
    if (g_GameState != Game_PrologueEnd || g_StageId != STAGE_ST0 || (g_GameStep != 6 && g_GameStep != 7)) {
        return false;
    }
    if (g_pads[0].tapped & PAD_START) {
        g_pads[0].tapped &= ~PAD_START;
        g_GameStep = CRAWL_SKIP_STEP;
    }
    return true;
}

// #356: a player whose game starts the Prologue while the partner is already in the castle (back
// after leaving before the first save room: Continue had no save, so a new game) doesn't play it
// again. Once the partner has been in play in the castle for a moment (its castle flags and records
// have arrived), this game ends the Prologue the way Dracula's fall does, with Richter at full
// health: the no-damage bonus is kept. The crawl is skipped, and once in the castle the player joins
// the partner. A Dracula time is needed for the bonus (InitStatsAndGear reads it; none counts as
// the fastest): the partner's came with the records, or one that adds nothing.
#define REJOIN_SKIP_WAIT 120 // frames the partner is seen in the castle first
#define REJOIN_DRACULA_TIME 301 // seconds: no time bonus (src/dra/5F60C.c)
static s16 s_RejoinSeen;
static bool s_RejoinSkipped;

static void PrologueRejoin(void) {
    const CoopPresence* p = FOCUS;

    if (s_RejoinSkipped) {
        if (g_GameState == Game_PrologueEnd && g_StageId == STAGE_ST0 && (g_GameStep == 6 || g_GameStep == 7)) {
            g_GameStep = CRAWL_SKIP_STEP;
        } else if (g_StageId != STAGE_ST0 && CanBePulled(false) && !g_Player.demo_timer) {
            s_RejoinSkipped = false;
            if (PartnerReachable() && !BossHere()) {
                Arrive(p->stage, p->roomId, p->groundX, p->groundY);
                s_ArriveText = "Joined partner";
            }
        }
        return;
    }
    if (!InNormalPlay() || g_StageId != STAGE_ST0 || !PartnerFresh() || p->stage == STAGE_ST0 ||
        (p->flags & PRESENCE_DEAD)) {
        s_RejoinSeen = 0;
        return;
    }
    if (++s_RejoinSeen < REJOIN_SKIP_WAIT) {
        return;
    }
    s_RejoinSeen = 0;
    s_RejoinSkipped = true;
    g_Status.hp = g_Status.hpMax;
    if (!g_Settings.timeAttackRecords[TIMEATTACK_EVENT_DRACULA_DEFEAT]) {
        g_Settings.timeAttackRecords[TIMEATTACK_EVENT_DRACULA_DEFEAT] = REJOIN_DRACULA_TIME;
    }
    g_GameState = Game_PrologueEnd;
    g_GameStep = 0;
}

static void SkipVote(void) {
    const CoopPresence* p = FOCUS;

    if (PrologueCrawlSkip() || !ArriveSharedScene()) {
        s_SkipVote = s_SkipNoted = false;
        s_SkipFrames = 0;
        return;
    }
    // A scene that lets the player pause is a fight (Ultimate's Saturn Maria keeps the scene flag on
    // through hers): the Start given back opened the menu and closed it again, every 8 frames, and the
    // player's own Start couldn't close it (report 20261208-213150). In the menu, Start is the menu's.
    if (g_GameEngineStep == Engine_Menu) {
        s_SkipVote = false;
        s_SkipFrames = 0;
        return;
    }
    if (g_pads[0].tapped & PAD_START) {
        g_pads[0].tapped &= ~PAD_START;
        s_SkipVote = true;
    }
    if (g_CoopLink.build == BUILD_ULTIMATE && EveryoneSkips() && s_SkipFrames++ % SKIP_EVERY == 0) {
        g_pads[0].tapped |= PAD_START;
    }
    if (PartnerFresh() && (p->flipX & FLIP_SKIP_VOTE) && !s_SkipVote && !s_SkipNoted) {
        s_SkipNoted = true;
        CoopMessage("Skip cutscene: START");
    }
}

// True while the leader holds its scene for the partner, or a game whose scene ended waits for
// the partner's to end (this frame's game update is skipped).
static bool CutsceneHold(void) {
    const CoopPresence* p = FOCUS;

    if (s_CsEndHold) {
        if (!PartnerFresh() || !(p->flags & PRESENCE_CUTSCENE) || !SameRoomAsPartner() ||
            s_CsEndHold >= CS_END_MAX) {
            s_CsEndHold = 0;
            return false;
        }
        s_CsEndHold++;
        return true;
    }
    if (!s_CsHold) {
        return false;
    }
    if (PARTNER_AGE(s_F) > 30 || (p->flags & PRESENCE_DEAD) ||
        s_CsHold >= (PartnerOnItsWay() ? CS_HOLD_WAY_MAX : CS_HOLD_MAX) ||
        ((p->flags & PRESENCE_CUTSCENE) && SameRoomAsPartner())) {
        s_CsHold = 0; // the partner's copy runs (or it can't come): go
        return false;
    }
    s_CsHold++;
    return true;
}

// --- commands from the host

void func_800E4970(void); // DRA: into Now Loading from a memory card's save (src/dra/game_handlers.c)

static void LoadSave(void) {
    // The game's own way into a memory card save's load. It stops the music first: playing on, its
    // loop came due during the load, the stream's restart took the drive, and the stage's code was
    // read from the music's sectors (char_select_session). It sets the play display: from the
    // title, its 512-wide buffers stayed and the game squeezed into the left half (Tucker's 0.12.0
    // test). And it clears what was on screen: the title's logo (primitives) stayed under "Now
    // Loading", and the old tilemap drew the new stage's tiles as garbage around it (Tucker, 1.0.0).
    // It goes to step 2, which skips step 0 (Play_Reset): that would clear D_8003C730.
    func_800E4970();
    ApplySaveData((SaveData*)g_CoopLink.saveIn);
    g_PlayableCharacter = PLAYER_ALUCARD; // the world is Alucard's, whoever saved (design/M8)
    CharacterApply();
    D_8003C730 = 1; // as after loading a memory card save: keep the saved status
    g_GameEngineStep = Engine_Init;
    s_WaitingForHost = false;
    s_SaveLoaded = true;
}

// Without a card (or if it fails before the save is built), still post a save for session.coop.
static void SaveToLinkOnly(const CoopCommand* c) {
    SaveData* save = (SaveData*)g_CoopLink.saveOut;

    StoreSaveData(save, 0, 0);
    UltimateSaveLayout(save);
    save->info.stage = c->stage; // resume where the partner saved
    save->info.roomX = c->x;
    save->info.roomY = c->y;
    g_CoopLink.saveSeq++;
}

static void CardSaveStart(void) {
    s_PrevPort = D_80097924;
    s_PrevBlock = D_8006C378;
    D_80097924 = 0; // this game's own card, in slot 1
    D_8006C378 = s_CardCmd.roomId;
    D_80137E54 = 0;
    SaveCardReset();
    s_CardSaving = true;
}

// One step per frame, with the game frozen. Returns true when finished.
static bool CardSaveStep(void) {
    u32 seq = g_CoopLink.saveSeq;

    SaveCardStep();
    if (D_80137E4C < SAVE_CARD_OK) {
        return false;
    }
    g_CoopLink.cardResult = D_80137E4C;
    CoopMessage(D_80137E4C == SAVE_CARD_OK ? "Game saved" : "Saved; memory card error");
    if (D_80137E4C != SAVE_CARD_OK && g_CoopLink.saveSeq == seq) {
        SaveToLinkOnly(&s_CardCmd); // never got as far as building the save
    }
    D_80097924 = s_PrevPort;
    D_8006C378 = s_PrevBlock;
    s_CardSaving = false;
    return true;
}

static void CommandUpdate(void) {
    const CoopCommand* c = &g_CoopLink.cmd;

    if (c->seq == g_CoopLink.cmdDone) {
        return;
    }
    switch (c->type) {
    case CMD_ARRIVE:
        if (!InNormalPlay()) {
            return; // retry next frame
        }
        Arrive(c->stage, c->roomId, c->x, c->y);
        break;
    case CMD_LOAD_SAVE:
        if (g_GameState != Game_Play && g_GameState != Game_Title && g_GameState != Game_MainMenu) {
            return;
        }
        LoadSave();
        break;
    case CMD_SAVE_NOW:
        // In a menu or on the map, or this game is saving at a coffin itself: wait. Just standing
        // in a save room is fine (both players often are: the partner saving there used to wait
        // until this one left).
        if (!InNormalPlay() || g_GameEngineStep != Engine_Normal || (D_80137598 && D_801379BC != 0) ||
            s_CardSaving) {
            return;
        }
        s_CardCmd = *c;
        g_CoopLink.cardResult = 0;
        CardSaveStart();
        // A coffin restores the saver's HP and MP (DRA 62DEC.c); the castle's rule, this player's too.
        // Not a fallen player's: reviving is the revive rules' (#301)
        if (RULE_OFF(RULE_SAVE_HEALS) && g_Status.hp > 0) {
            g_Status.hp = g_Status.hpMax;
            g_Status.mp = g_Status.mpMax;
            CoopMessage("Your partner's save healed you");
        } else {
            CoopMessage("Partner is saving"); // this game freezes while its card is written
        }
        break;
    case CMD_GAME_OVER:
        s_AllowGameOver = true;
        break;
    }
    g_CoopLink.cmdDone = c->seq;
}

// SOTN Ultimate (CoopLink.build): its StoreSaveData writes a "SAT4" save, retail's layout plus what
// that can't hold (its new items, the Sprite and Nose Devil cards, a save room in its own areas) in
// a record at the status's end, and only its title screen's load (SEL) converts that back. Co-op
// loads joint saves in play, through DRA's ApplySaveData, which copies the status as it is: the
// inventory from the hand items on came back shifted. So a joint save keeps Ultimate's own layout,
// marked "SAT3" (its expanded layout, which both its loads take as it is: its src/save_mgr.h), with
// the save room the record held. Built on retail too, unused there: one layout (one coop.map).
#define ULT_STATUS_SIZE 0x334
#define ULT_EXTRA (ULT_STATUS_SIZE - 4 - 20) // its ModSaveExtra: 7 hand, 3 body, 7 equip, stage, x, y
#define ULT_EXTRA_STAGE (ULT_EXTRA + 17)
#define ULT_EXTRA_CARDS 0x80 // (its MOD_EXTRA_CARDS: the cards' bits are above the room's)
#define ULT_MAGIC_AT (ULT_STATUS_SIZE - 4) // modPadding, in its layout
static void UltimateSaveLayout(SaveData* save) {
    u8* st = (u8*)&save->status;
    u8 stage = st[ULT_EXTRA_STAGE] & ~ULT_EXTRA_CARDS, x = st[ULT_EXTRA_STAGE + 1] & 0x3F,
       y = st[ULT_EXTRA_STAGE + 2] & 0x3F;

    if (g_CoopLink.build != BUILD_ULTIMATE || st[ULT_MAGIC_AT + 3] != '4') {
        return;
    }
    __builtin_memcpy(st, &g_Status, ULT_STATUS_SIZE);
    st[ULT_MAGIC_AT] = 'S';
    st[ULT_MAGIC_AT + 1] = 'A';
    st[ULT_MAGIC_AT + 2] = 'T';
    st[ULT_MAGIC_AT + 3] = '3';
    if (stage) { // one of its own areas: the save room itself, not the Entrance's it stood in for
        save->info.stage = stage;
        save->info.roomX = x;
        save->info.roomY = y;
    }
}

// --- the 5th DRA hook: saving at a save room (StoreSaveData in src/dra/62DEC.c)

void CoopSaveRoomStore(SaveData* save, s32 block, s32 cardIcon) {
    StoreSaveData(save, block, cardIcon);
    UltimateSaveLayout(save);
    if (s_CardSaving) { // the partner's save: resume in the partner's save room
        save->info.stage = s_CardCmd.stage;
        save->info.roomX = s_CardCmd.x;
        save->info.roomY = s_CardCmd.y;
    }
    __builtin_memcpy(g_CoopLink.saveOut, save, SAVE_DATA_SIZE);
    g_CoopLink.saveBlock = block;
    g_CoopLink.saveSeq++;
}

// --- presence additions and the shared-room pause

void ArrivePresence(CoopPresence* p) {
    p->flags &= ~(PRESENCE_PAUSED | PRESENCE_BUSY | PRESENCE_DEAD | PRESENCE_CS_FOLLOWER);
    if (s_CsFollower && g_CutsceneHasControl) {
        p->flags |= PRESENCE_CS_FOLLOWER;
    }
    if (!(p->flags & PRESENCE_IN_PLAY)) {
        p->flags |= PRESENCE_BUSY;
        return;
    }
    p->roomId = CurrentRoomId();
    // Where to put a partner who comes here: the last spot on the floor in this room. On entering
    // a room, until the player lands, where they are now (M12: a player who jumped into Death's
    // room sent the pulled-in partner to the previous room's coordinates, out of this room).
    // During a scene it stays where the scene started, which is where a pulled-in partner must
    // arrive for its own copy to play the same (the scene walks the player on; arriving there,
    // Death's scene walked the partner out of the room, over and over).
    // Not while a door or a scene walks the player: that can cross ground nobody can stand on.
    if (((g_Player.vram_flag & 1) && !g_CutsceneHasControl && !g_Player.demo_timer) || p->roomLeft != s_GroundLeft ||
        p->roomTop != s_GroundTop || p->stage != s_GroundStage) {
        p->groundX = p->x;
        p->groundY = p->y;
        s_GroundLeft = p->roomLeft;
        s_GroundTop = p->roomTop;
        s_GroundStage = p->stage;
    }
    if (IsPausedEngine(g_GameEngineStep) || ArriveHeld()) {
        p->flags |= PRESENCE_PAUSED;
    }
    // Only a death in normal play counts: not the prologue (it plays out solo), not a load.
    if (g_StageId != STAGE_ST0 && g_GameStep == Play_Default &&
        (g_GameEngineStep == Engine_10 || (g_Player.status & PLAYER_STATUS_DEAD) || s_WaitingForHost)) {
        p->flags |= PRESENCE_DEAD;
    }
    if (g_GameStep != Play_Default || ArriveBusy() || ArriveSharedScene() || SceneAftermath() ||
        !(g_GameEngineStep == Engine_Normal || IsPausedEngine(g_GameEngineStep))) {
        p->flags |= PRESENCE_BUSY;
    }
}

// Once per frame, before UpdateGame. Returns false to skip this frame's game update.
bool ArriveFrame(void) {
    PickFocus();
    if (s_TeleportIn) {
        s_TeleportIn--;
    }
    // Mode 1 (D_8003C730) places the player for a save load; only a save room's own code
    // clears it, and left set every later door would place the player the same way.
    if (s_SaveLoaded && InNormalPlay() && g_GameEngineStep == Engine_Normal) {
        D_8003C730 = 0;
        s_SaveLoaded = false;
    }
    if (s_CardSaving) {
        CardSaveStep();
        return false; // frozen while this game's card is written (D49)
    }
    if (ArriveHeld()) {
        return false;
    }
    CommandUpdate();
    TeleportPrompt();
    TeleportInput();
    CutsceneTrack();
    SkipVote();
    PrologueRejoin();
    PullIn();
    StuckWalkRescue();
    StuckFallRescue();
    RoomBounceRescue();
    LockedOutRescue();
    ArriveUpdate();
    if (!DeathUpdate()) {
        return false;
    }
    if (CutsceneHold()) {
        return false;
    }
    return true;
}
