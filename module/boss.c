// Bosses together (design/M5-bosses-cutscenes.md).
//
// - A boss is any stage entity whose enemy definition is one of the bosses below. Boss fights
//   happen both in boss overlays (BO*, RBO*) and in ordinary stages (Slogra and Gaibon), so the
//   enemy is the test, not the stage.
// - Enemies have more HP while a partner is linked (D25): the in-RAM enemy table is patched, so
//   every enemy spawned meanwhile gets it from InitializeEntity.
// - Aggro (D47): a boss goes for one player at a time and may switch after each of its
//   attacks. While its target is the partner, the boss's update runs with the partner standing
//   where the player is (PLAYER's position and facing, g_PlayerX/Y), then everything is put
//   back. That works for every boss, also the ones that read PLAYER directly instead of
//   calling the targeting helpers.
#define COOP_MODULE
#include <game.h>
#include "boss.h"
#include "link.h"
#include "shared.h"
#include "progress.h"

#define STAGE_SLOTS (TOTAL_ENTITY_COUNT - STAGE_ENTITY_START)
#define AGGRO_PERIOD 180 // frames between re-rolls of a boss's target (about one attack)
#define AGGRO_SWITCH 128     // out of 256: the chance to switch after an attack (50%)
// The most HP an enemy that can be hurt may have (#522). The game never hurts one with 0x7FFF, takes
// nothing off one with 0x7FFE, and its homing spells and familiars pass over any with 0x7000 or more:
// Galamoth (12000) at 320% and Dracula (10000) at 350% were untouchable. Past this, the enemy
// has this much, and damage to it is cut to match (BossScaleDamage), so the fight is as long.
#define HP_TOP 0x6FFF
#define HP_CANT_DIE 0x7000 // in the game's own table: parts that can't die

// Enemy definition indices of the bosses (assets/dra/us/enemydefs.yaml). Regular enemies
// with a lot of HP (Discus Lord, Guardian...) aren't here; neither is the prologue's Dracula
// (the prologue is solo).
static const u16 s_Bosses[] = {
    23,  // Lesser Demon
    50,  // Olrox
    56,  // Olrox (second form; 55 is its unkillable parts)
    198, // Galamoth
    203, // Minotaurus
    206, // Werewolf
    243, // Slogra
    253, // Doppleganger10
    254, // Gaibon
    267, // Akmodan II
    273, // Darkwing Bat
    280, // Karasuman
    287, // Scylla
    295, // Granfaloon
    296, // Granfaloon (core)
    300, // Hippogryph
    307, // Richter Belmont
    324, // Beezelbub
    328, // Fake Trevor
    334, // Fake Grant
    337, // Fake Sypha
    342, // Succubus
    351, // Shaft
    356, // Death
    361, // Death (second form)
    363, // Cerberos
    366, // Medusa
    370, // The Creature
    372, // Doppleganger40
    379, // Dracula (final)
    404, // SOTN Ultimate's Skeleton Leader (its gen_saturn_enemies.py: its records are 400-425,
    408, // and its PSP Maria as a boss; no retail entity has either)
};
// 386 and 389, the inverted Colosseum's Minotaur and Werewolf, are its ordinary enemies (320 and
// 280 HP, item drops), not bosses: they were listed, and meeting one pulled the partner in.

static bool s_HpRead;
static bool s_BossHere; // a living boss is in this room

// Aggro, per stage slot: the wrapped update, the target (0: this game's player; k + 1: partner k,
// M17), when it was picked
static PfnEntityUpdate s_Update[STAGE_SLOTS];
static u8 s_Target[STAGE_SLOTS];
static u16 s_Picked[STAGE_SLOTS];
static u32 s_Seed = 0x2545F491; // own generator: the game's rand() must stay untouched
static u16 s_Frame;
static u16 s_Switches; // target switches so far (presence.aggroSwitches: tests)
u32 g_CoopAggroSeen; // M17: bit t, a boss here went for target t (0: this player; k + 1: partner k). Tests read it

// Richter (BO6) and Dracula (RBO6) fall for both, like every boss. Killing either ends the game
// (a death scene, then the ending) and no castle flag records it, so the partner's game would
// bring him back at full HP. The game whose final boss dies says so (EV_KILLED, b 0). From then
// until the game leaves play, he's gone in both:
// - The same boss in this game's own world (a guest's copy is the authority's) is killed as its
//   hit detection would: its own death scene plays, started within a few frames of the partner's.
// - No pulls, no scene holds and no respawn at the partner (arrive.c): an arrival reloads his room,
//   and the game got a fresh boss and his intro (killing him in it doesn't take). Dracula's death
//   scene pulled the partner in this way, and his intro played again (the inverted castle's tests).
// - The first game to reach the ending says so (EV_KILLED, b 1 | the ending << 8) and the other
//   follows at once into the same ending: also one that can't play the scene itself (dead,
//   elsewhere, a guest's copy when the room split).
#define ENEMY_RICHTER 307
#define ENEMY_DRACULA 379
static u16 s_FinalGone;  // the final boss that died (Richter or Dracula), here or in the partner's game
static bool s_EndSaid;   // this game's ending is told
static bool s_FollowEnd; // the partner's game entered the ending: ours does too
static u8 s_Ending;      // the partner's ending (D_800978B4), 0: not told
u32 g_CoopRichterState;  // gone | follow << 1 | told << 2 (tests read it: coop.map)

static bool IsFinalBoss(u16 enemyId) { return enemyId == ENEMY_RICHTER || enemyId == ENEMY_DRACULA; }

// First-castle bosses that come back in the inverted castle as ordinary enemies, with the same
// enemy definition: the Lesser Demon (RNZ0), Slogra and Gaibon (RCHI), Karasuman (RNO2). There,
// no boss rules (no pull-in) for them.
static bool OrdinaryHere(u16 enemyId) {
    return (g_StageId & STAGE_INVERTEDCASTLE_FLAG) &&
           (enemyId == 23 || enemyId == 243 || enemyId == 254 || enemyId == 280);
}

bool IsBossEnemy(u16 enemyId) {
    s32 i;

    if (OrdinaryHere(enemyId)) {
        return false;
    }
    for (i = 0; i < LEN(s_Bosses); i++) {
        if (s_Bosses[i] == enemyId) {
            return true;
        }
    }
    return false;
}

static u32 Roll(void) {
    s_Seed = s_Seed * 1103515245 + 12345;
    return (s_Seed >> 16) & 0xFF;
}

// Partner k is in this room, alive and in play (M17: any of them)
static bool PartnerFighting(s32 k) {
    const CoopPresence* p = PARTNER_PRESENCE(k);

    return PARTNER_AGE(k) < 60 && (p->flags & PRESENCE_IN_PLAY) && !(p->flags & (PRESENCE_DEAD | PRESENCE_BUSY)) &&
           p->stage == g_CoopStage && p->roomLeft == g_Tilemap.left && p->roomTop == g_Tilemap.top;
}

static bool AnyPartnerFighting(void) {
    s32 k;

    for (k = 0; k < COOP_PARTNERS; k++) {
        if (PartnerFighting(k)) {
            return true;
        }
    }
    return false;
}

// --- enemies' health: the castle's HP for one player (D162, #316), times the players in the session
// (D25, D160: 2x with a partner; design/M17-more-players.md: 2.75x with three, 3.5x with four)

static const s16 PLAYERS_HP[] = {100, 200, 275, 350}; // launcher/rules.py's PLAYERS_HP

// The players this game has heard from in the last 10 s, itself included.
static s32 PlayersHere(void) {
    s32 n = 1 + (g_CoopLink.partnerAge < 600), k;

    for (k = 0; k < COOP_PARTNERS - 1; k++) {
        n += g_CoopLink.more[k].age < 600;
    }
    return n;
}

#define ENEMY_DEFS 400 // g_EnemyDefs (assets/dra/us/enemydefs.yaml)
#define ENEMY_DEFS_ULTIMATE 426 // SOTN Ultimate's: the Saturn's 26 more (one array size in both builds)

static s16 s_BaseHp[ENEMY_DEFS_ULTIMATE]; // the table's own values, read once
static s32 s_HpPct = 100;        // what the table holds, in %

static void UpdateHp(void) {
    EnemyDef* defs = g_api.enemyDefs;
    s32 want = RULE_PCT(enemyHpPct, 100) * PLAYERS_HP[PlayersHere() - 1] / 100;
    s32 i, hp, n = g_CoopLink.build == BUILD_ULTIMATE ? ENEMY_DEFS_ULTIMATE : ENEMY_DEFS;

    if (!defs) {
        return;
    }
    if (!s_HpRead) {
        for (i = 0; i < n; i++) {
            s_BaseHp[i] = defs[i].hitPoints;
        }
        s_HpRead = true;
    }
    if (want == s_HpPct || s_BossHere) { // never mid-fight
        return;
    }
    for (i = 0; i < n; i++) {
        hp = s_BaseHp[i] * want / 100;
        // Parts with no health, or that can't die, stay so.
        if (s_BaseHp[i] > 0 && s_BaseHp[i] < HP_CANT_DIE) {
            defs[i].hitPoints = hp > HP_TOP ? HP_TOP : hp < 1 ? 1 : hp;
        }
    }
    s_HpPct = want;
}

// Damage about to be taken off an enemy (or, absorbed, given back), for one whose scaled HP doesn't
// fit under HP_TOP: its share of what it would have. What rounding leaves goes on the next hit.
s32 BossScaleDamage(Entity* enemy, s32 damage) {
    static s32 left;
    Entity* e = enemy->parent ? enemy->parent : enemy; // a boss's part: the one that holds its HP
    s32 hp;

    if (!s_HpRead || e->enemyId >= LEN(s_BaseHp) || s_BaseHp[e->enemyId] <= 0 || s_BaseHp[e->enemyId] >= HP_CANT_DIE) {
        return damage;
    }
    hp = s_BaseHp[e->enemyId] * s_HpPct / 100;
    if (hp <= HP_TOP) {
        return damage;
    }
    left = left % hp + damage * HP_TOP;
    damage = left / hp;
    left %= hp;
    return damage < 1 ? 1 : damage; // (0 is a miss)
}

// --- aggro (D47)

// A switch goes to the next player in turn who's fighting here: with two, back and forth (M17).
static void PickTarget(s32 slot, Entity* e) {
    u32 chance;
    s32 t;

    if (s_Target[slot] && !PartnerFighting(s_Target[slot] - 1)) {
        s_Target[slot] = 0; // its target left or fell: back to this game's player
    }
    if (!AnyPartnerFighting() || (g_CoopLink.control & CONTROL_NO_AGGRO)) {
        s_Target[slot] = 0;
        return;
    }
    // "After each attack" (D47), approximated by time: bosses' state machines differ too much
    // to find their attacks generically. (A step change was tried first: the Doppleganger's
    // step rarely changes, so it hardly ever switched.)
    if ((u16)(s_Frame - s_Picked[slot]) >= AGGRO_PERIOD) {
        chance = (g_CoopLink.control >> CONTROL_AGGRO_SHIFT) & 0xFF;
        if (Roll() < (chance ? chance : AGGRO_SWITCH)) {
            for (t = s_Target[slot] + 1;; t++) {
                if (t > COOP_PARTNERS) {
                    t = 0;
                }
                if (!t || PartnerFighting(t - 1)) {
                    break;
                }
            }
            s_Target[slot] = t;
            s_Switches++;
        }
        s_Picked[slot] = s_Frame;
    }
}

static void BossUpdateWrap(Entity* e) {
    s32 slot = e - &g_Entities[STAGE_ENTITY_START];
    PfnEntityUpdate update = s_Update[slot];
    const CoopPresence* p;
    s16 x, y, fakeX, fakeY;
    u16 facing;
    s32 playerX, playerY;

    PickTarget(slot, e);
    g_CoopAggroSeen |= 1 << s_Target[slot];
    if (!s_Target[slot]) {
        update(e);
    } else {
        p = PARTNER_PRESENCE(s_Target[slot] - 1);
        x = PLAYER.posX.i.hi;
        y = PLAYER.posY.i.hi;
        facing = PLAYER.facingLeft;
        playerX = g_PlayerX;
        playerY = g_PlayerY;
        fakeX = p->x - g_Tilemap.scrollX.i.hi;
        fakeY = p->y - g_Tilemap.scrollY.i.hi;
        PLAYER.posX.i.hi = fakeX;
        PLAYER.posY.i.hi = fakeY;
        PLAYER.facingLeft = (p->flipX & 2) != 0;
        g_PlayerX = p->x;
        g_PlayerY = p->y;
        update(e);
        // Put the player back. If the boss moved "the player" (a grab), move the real one
        // by as much.
        PLAYER.posX.i.hi = x + (PLAYER.posX.i.hi - fakeX);
        PLAYER.posY.i.hi = y + (PLAYER.posY.i.hi - fakeY);
        PLAYER.facingLeft = facing;
        g_PlayerX = playerX;
        g_PlayerY = playerY;
    }
    if (e->pfnUpdate != BossUpdateWrap && e->pfnUpdate) { // the boss switched its own update
        s_Update[slot] = e->pfnUpdate;
        e->pfnUpdate = BossUpdateWrap;
    }
}

// The update a snapshot must carry: the guest has no wrapper state for this slot.
PfnEntityUpdate BossRealUpdate(const Entity* e) {
    if (e->pfnUpdate == BossUpdateWrap) {
        return s_Update[e - &g_Entities[STAGE_ENTITY_START]];
    }
    return e->pfnUpdate;
}

static void FinalBossFalls(Entity* e) {
    bool dead = e->hitPoints <= 0 || (e->flags & FLAG_DEAD);

    if (!dead && s_FinalGone == e->enemyId) {
        e->hitPoints = 0;
        e->flags |= FLAG_DEAD;
    } else if (dead && !s_FinalGone) {
        s_FinalGone = e->enemyId;
        ProgressEmit(EV_KILLED, e->enemyId, 0);
    }
}

void BossKilled(u16 enemyId, u32 ending) {
    if (!IsFinalBoss(enemyId) || g_GameState != Game_Play) {
        return;
    }
    s_FinalGone = enemyId;
    if (ending & 1) {
        s_FollowEnd = true;
        s_Ending = ending >> 8; // 0 from a build before Dracula's: Richter's, below
    }
}

extern s16 g_PlayingXaBgmId; // DRA (src/dra/bss.c): the XA music playing, as PlaySfx's id - 0x300
void PlaySfx(s32 sfxId);     // DRA
#define SET_STOP_MUSIC 0xA   // include/sfx.h: the CD music fades out and stops
#define MUSIC_STOP_WAIT 90   // frames for it (it takes a few); then the game is told it stopped

// The ending the death scene starts: the partner's, else Richter's (BO6's func_us_801A9208)
// by the castle flag. The music stops first, as the death scene's own fade stops it: the ending's
// dialogue waits for "the sound" to be done before each line (SEL's CSOP_SCRIPT_UNKNOWN_11,
// func_80131F68), and a game that followed with its stage's music still on waited for good: the
// ending's CD reads end the stream without the game ever marking it stopped (ending_*).
static void FollowEnding(void) {
    static u8 s_Stopping;

    if (g_GameStep != Play_Default) {
        return; // not mid-load
    }
    if (g_PlayingXaBgmId) {
        if (!s_Stopping) {
            PlaySfx(SET_STOP_MUSIC);
        }
        if (++s_Stopping < MUSIC_STOP_WAIT) {
            return;
        }
        g_PlayingXaBgmId = 0;
    }
    s_Stopping = 0;
    g_PauseAllowed = true;
    g_unkGraphicsStruct.pauseEnemies = false;
    D_800978B4 = s_Ending ? s_Ending : g_CastleFlags[0xD8] ? 2 : 1;
    g_GameState = Game_Ending;
    g_GameStep = Play_Reset;
}

bool BossFinalGone(void) { return s_FinalGone != 0; }

// The music after a fight (issue 175). A stage's own fight manager puts the stage's music back
// once its bosses fall (NZ0's EntityBossFightManager, steps 5 and 6), but in a guest's game the
// manager is a copy that never runs, and the boss's music played on through the stage. A guest
// whose fight ends in the room it began in gets back the music from before the fight.
#define MUSIC_BACK_AFTER 180 // frames after the last boss falls: the authority's game has its say first
#define XA_MUSIC 0x300
static s16 s_MusicBefore;
static s16 s_MusicIn = -1; // frames until the music comes back; -1: nothing to do
static s16 s_FightLeft, s_FightTop;
static bool s_WasHere;

static void MusicAfterFight(void) {
    if (s_BossHere && !s_WasHere) {
        s_MusicBefore = g_PlayingXaBgmId;
        s_FightLeft = g_Tilemap.left;
        s_FightTop = g_Tilemap.top;
        s_MusicIn = -1;
    } else if (!s_BossHere && s_WasHere && SharedRole() == ROLE_GUEST && s_MusicBefore &&
               g_Tilemap.left == s_FightLeft && g_Tilemap.top == s_FightTop) {
        s_MusicIn = MUSIC_BACK_AFTER;
    }
    s_WasHere = s_BossHere;
    if (s_MusicIn < 0 || s_BossHere) {
        s_MusicIn = -1;
        return;
    }
    if (s_MusicIn-- == 0 && g_PlayingXaBgmId != s_MusicBefore) {
        PlaySfx(XA_MUSIC + s_MusicBefore);
    }
}

static void ScanBosses(void) {
    Entity* e;
    s32 i;
    bool here = false;
    bool wrap = SharedRole() != ROLE_GUEST; // a guest's bosses are copies: nothing runs them

    for (i = 0; i < STAGE_SLOTS; i++) {
        e = &g_Entities[STAGE_ENTITY_START + i];
        if (!e->entityId || !e->pfnUpdate || !IsBossEnemy(e->enemyId)) {
            continue;
        }
        if (IsFinalBoss(e->enemyId) && wrap) {
            FinalBossFalls(e);
        }
        if (e->hitPoints > 0 && !(e->flags & FLAG_DEAD)) {
            here = true;
        }
        if (wrap && e->pfnUpdate != BossUpdateWrap) {
            s_Update[i] = e->pfnUpdate;
            e->pfnUpdate = BossUpdateWrap;
            s_Target[i] = 0;
            s_Picked[i] = s_Frame;
        } else if (!wrap && e->pfnUpdate == BossUpdateWrap) {
            e->pfnUpdate = s_Update[i];
        }
    }
    s_BossHere = here;
}

void BossUpdate(void) {
    static s32 s_WasState;

    s_Frame++;
    // Any way into the ending (also a guest's copy of Dracula's death scene, whose fade only the
    // authority's game runs): the ending's first CD read ends whatever music was streaming, so
    // it's marked stopped, or the ending's dialogue waits for it for good (#257, as FollowEnding).
    if (g_GameState == Game_Ending && s_WasState != Game_Ending) {
        g_PlayingXaBgmId = 0;
    }
    s_WasState = g_GameState;
    if (g_GameState == Game_Ending) {
        if (s_FinalGone && !s_EndSaid) {
            ProgressEmit(EV_KILLED, s_FinalGone, 1 | D_800978B4 << 8);
        }
        s_EndSaid = true;
    }
    if (g_GameState != Game_Play) { // the ending, the title, a reload: a new game
        s_FinalGone = 0;
        s_FollowEnd = false;
        s_Ending = 0;
        s_EndSaid &= g_GameState == Game_Ending;
    } else if (s_FollowEnd) {
        FollowEnding();
    }
    g_CoopRichterState = (s_FinalGone != 0) | s_FollowEnd << 1 | s_EndSaid << 2;
    if (g_GameState != Game_Play || g_GameStep != Play_Default) {
        s_BossHere = false;
        return;
    }
    ScanBosses();
    UpdateHp();
    MusicAfterFight();
}

bool BossHere(void) { return s_BossHere; }

const Entity* BossNearest(s32 x) {
    const Entity* best = NULL;
    const Entity* e;
    s32 i, d, bestD = 0x7FFFFFFF;

    for (i = 0; i < STAGE_SLOTS; i++) {
        e = &g_Entities[STAGE_ENTITY_START + i];
        if (e->entityId && e->pfnUpdate && IsBossEnemy(e->enemyId) && e->hitPoints > 0 &&
            !(e->flags & FLAG_DEAD)) {
            d = e->posX.i.hi - x;
            d = d < 0 ? -d : d;
            if (d < bestD) {
                bestD = d;
                best = e;
            }
        }
    }
    return best;
}

u16 BossSwitches(void) { return s_Switches; }
