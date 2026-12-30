// Shared progression: detect what this game unlocks, send it as events, and apply the
// partner's with the game's own functions (design/M2-shared-progression.md).
//
// Detection: shadow copies of the castle flags, the map and the gold, diffed every frame;
// plus wrappers on the two g_api entries every in-world find goes through (AddToInventory,
// func_800FE044). Applying an event updates the shadows, so nothing echoes back.
// Level is shared too (design/M11): a kill's XP is halved while a partner is linked, and what
// was gained goes to the partner, whose game levels up the normal way (CheckAndDoLevelUp).
#define COOP_MODULE
#include <game.h>
#include "flag_gated.h"
#include "coop_api.h"
#include "link.h"
#include "character.h"
#include "progress.h"
#include "message.h"
#include "boss.h"
#include "shared.h"

void AddToInventory(u16 id, EquipKind kind);                 // DRA
s32 func_800FE044(s32 amount, s32 type);                     // DRA: life/heart max up, relics, XP
void func_800F1B08(s32 tileX, s32 tileY, s32 arg2);          // DRA: draws one map cell
void RevealSecretPassageOnMap(s32 tileX, s32 tileY, s32 flag); // DRA
void DestroyEntity(Entity* entity);                          // DRA
extern s32 g_ExpNext[];                                      // DRA: XP for each level

#define GRANT_LIFE_UP 0x8000
#define GRANT_HEART_UP 0x4000
#define GRANT_RELIC 0x2000

// Stage entity ids shared by every stage (src/st/*/*.h)
#define E_RELIC_ORB 0x0B
#define E_PERSISTENT_ITEM_DROP 0x0C
#define PERSISTENT_DROP_FLAG(e) (*(u16*)((u8*)(e) + 0xB4)) // ET_PersistentDrop.unkB4
// collectibles.c (scripts/gen_collectibles.py). Tagged so patcher/layer.py can rewrite it for a
// modded disc whose items moved (the randomizer).
typedef struct {
    char tag[8];
    s32 n;
    u16 table[1];
} CoopCollectiblesHead;
extern const CoopCollectiblesHead g_Collectibles;
#define COLLECT_LIFE_VESSEL 1
#define COLLECT_HEART_VESSEL 2

// Castle flags that aren't progress, and the two that count up (castle_flags.h).
#define FLAG_NO1_WEATHER 0x13
#define FLAG_NO1_BIRD_CYCLE 0x14
#define FLAG_PROLOGUE_COMPLETE 0x34
#define FLAG_NO4_WATER_BLOCKED 0xC1
#define FLAG_NO4_SKELETON_APE_AND_BRIDGE 0xC7
#define FLAG_COLLECTIBLES 0x100
// SOTN Ultimate's bytes past every stage's (its README, "Castle flag bytes used"; nothing uses them
// on retail): the God Speed Shoes' relic bits (relic 30, one past g_Status.relics), shared as any
// relic is, and from 0x2F1 each player's own: the JP familiars' stats, and its translation's state.
#define FLAG_ULT_GODSPEED 0x2F0
#define FLAG_ULT_OWN 0x2F1

static u8 s_Flags[LEN(g_CastleFlags)] __attribute__((aligned(4)));
static u8 s_Map[LEN(g_CastleMap)] __attribute__((aligned(4)));
static s32 s_Gold;
// Boss kills (design/M5): a boss room's teleport checks the time attack record, so a boss
// beaten in one world must be recorded in the other too, or it'd be fought again there.
static s32 s_Records[TIMEATTACK_EVENT_END];
static s32 s_Visited;
#define RECORD_VISITED 0xFFFF // EV_RECORD a: the visited bits (D_8003CB00), not a record
// A rejoining player catches up on the level too (#356): with a resync, each game sends its XP,
// and the one behind takes it (events arrive in order, so a kill's EV_EXP before it isn't counted
// twice). The game's own level-up check then levels up the normal way.
#define RECORD_EXP 0xFFFE
// The boss Life Max Ups taken (#356): a bit for each boss's time attack event, kept in an unused
// record so it's saved with the castle and merged like the castle flags. A player who missed the
// fight gets the +5 when the bit arrives, live or at a rejoin; no flag recorded these before.
#define BOSS_VESSELS TIMEATTACK_EVENT_UNUSED_31
#define BOSS_RECENT_FRAMES 3600 // a boss's record set this recently is the boss whose vessel this is
static s32 s_LastBoss = -1, s_LastBossAt;
static bool s_RecordsSettled; // a full pass since the last resync: a record that changes now was just set
static u8 s_Relics[LEN(g_Status.relics)]; // the relics found, as last sent
// The Prologue's progress isn't the castle's: Richter has every relic, and Alucard's stats, relics
// and gold are set from scratch when it ends (InitStatsAndGear). There, only the shared Dracula's
// events apply, and nothing but castle flags and records is sent. A game that comes into the
// castle from it asks its partners for everything (#356): a player back in a new game while the
// partner played on gets what was found, the level and the purse.
#define RECORD_RESYNC 0xFFFD // asks the partner for a resync
#define RECORD_GOLD 0xFFFC   // the purse, for a game that asked: the one behind takes it
static bool s_AskResync, s_SendExp, s_SendGold;
static u16 s_PrevStage;
static bool s_InPlay;  // last frame was in play: the shadows are valid
static bool s_PartnerGone[COOP_PARTNERS]; // no word from partner k for PARTNER_GONE_FRAMES
#define PARTNER_GONE_FRAMES 300
static u16 s_Changed[16]; // castle flags the partner changed this frame
static s32 s_NChanged;
static bool s_Applying; // the wrappers ignore our own calls
static void (*s_AddToInventory)(u16, EquipKind);
static s32 (*s_Grant)(s32, s32);
static u16 (*s_DealDamage)(Entity*, Entity*);

static bool Emit(u8 type, u16 a, u32 b) {
    CoopRing* r = &g_CoopLink.out;
    CoopEvent* ev;

    if (r->head - r->tail >= COOP_RING_SIZE) {
        g_CoopLink.dropped++;
        return false;
    }
    ev = &r->ev[r->head % COOP_RING_SIZE];
    ev->type = type;
    ev->a = a;
    ev->b = b;
    r->head++;
    return true;
}

bool ProgressEmit(u8 type, u16 a, u32 b) { return Emit(type, a, b); }

static bool IsExcluded(s32 i) {
    return i == FLAG_NO1_WEATHER || i == FLAG_NO1_BIRD_CYCLE || i == FLAG_PROLOGUE_COMPLETE ||
           (i >= FLAG_ULT_OWN && g_CoopLink.build == BUILD_ULTIMATE); // retail shares them, as any flag
}

static bool IsCounter(s32 i) {
    return i == FLAG_NO4_WATER_BLOCKED || i == FLAG_NO4_SKELETON_APE_AND_BRIDGE;
}

static u8 MergeFlag(s32 i, u8 mine, u8 theirs) {
    if (IsCounter(i)) {
        return mine > theirs ? mine : theirs;
    }
    // SOTN Ultimate's God Speed Shoes: found by the partner, here they arrive switched on, as a relic
    // does (func_800FE044); switching them off or on is each player's own. (On retail, a flag.)
    if (i == FLAG_ULT_GODSPEED && g_CoopLink.build == BUILD_ULTIMATE) {
        return (theirs & RELIC_FLAG_FOUND) && !(mine & RELIC_FLAG_FOUND) ? mine | RELIC_FLAG_FOUND | RELIC_FLAG_ACTIVE
                                                                            : mine;
    }
    return mine | theirs;
}

static bool CollectingA(u16 entityId) {
    Entity* e = g_CurrentEntity;

    return e >= &g_Entities[STAGE_ENTITY_START] && e < &g_Entities[TOTAL_ENTITY_COUNT] && e->entityId == entityId;
}

// An item an enemy dropped (#156): one kill, one item, for whoever takes it. Shared, it gave
// every player a copy. Placed items (params 0x8000) are finds, and stay shared (D37).
static bool EnemyDrop(void) { return CollectingA(E_EQUIP_ITEM_DROP) && !(g_CurrentEntity->params & 0x8000); }

// A placed collectible (items, vessels) reaches the partner as its castle flag, not as an event:
// the flag also comes with a reconnect, so a find a player made and didn't save isn't lost (#154).
static bool PlacedFind(void) { return CollectingA(E_PERSISTENT_ITEM_DROP); }

// A Life or Heart Max Up that isn't a placed find: the one a boss leaves (src/st/e_life_up.h),
// a prize drop that never fades (params 0x8000). No castle flag records it, so it reaches the
// partner as EV_GRANT. Both games can make one (#296: +10 each after Slogra and Gaibon): the
// partner's grant clears this game's, and two taken at once are one find.
#define ITEMDROP_HEART_VESSEL 0x0C
#define ITEMDROP_LIFE_VESSEL 0x17
#define SAME_VESSEL_FRAMES 180 // taken here this recently, the partner's is the same one
static s32 s_Frame;
static s32 s_VesselAt = -SAME_VESSEL_FRAMES;

static bool IsVesselDrop(Entity* e) {
    u16 item = e->params & 0x7FFF;

    return e->entityId == E_PRIZE_DROP && (e->params & 0x8000) &&
           (item == ITEMDROP_LIFE_VESSEL || item == ITEMDROP_HEART_VESSEL);
}

static void DespawnVessels(void) {
    Entity* e;

    if (g_CoopLink.partner.stage != g_CoopStage) {
        return; // the partner's was somewhere else
    }
    for (e = &g_Entities[STAGE_ENTITY_START]; e < &g_Entities[TOTAL_ENTITY_COUNT]; e++) {
        if (e->step && e->step < 5 && IsVesselDrop(e)) {
            DestroyEntity(e);
        }
    }
}

static void AddToInventoryWrap(u16 id, EquipKind kind) {
    s_AddToInventory(id, kind);
    if (!s_Applying && !EnemyDrop() && !PlacedFind()) {
        Emit(EV_ITEM, id, kind);
    }
}

// Duo balancing, like 2x boss HP (boss.c): a partner's game was heard from in the last 10 s
// A partner heard from in the last 10 s (M17: any of them)
static bool PartnerLinked(void) {
    s32 k;

    for (k = 0; k < COOP_PARTNERS; k++) {
        if (PARTNER_AGE(k) < 600) {
            return true;
        }
    }
    return false;
}

static bool IsBossEvent(s32 i) {
    return i > TIMEATTACK_EVENT_DRACULA_DEFEAT && i < TIMEATTACK_EVENT_FINAL_SAVEPOINT && i != TIMEATTACK_EVENT_SAVE_RICHTER;
}

static void BossRecorded(s32 i) {
    if (IsBossEvent(i)) {
        s_LastBoss = i;
        s_LastBossAt = s_Frame;
    }
}

// This game's player took a boss's Life Max Up (the game has added its +5): it goes to the partner
// as the boss's bit. Taken here after the partner's bit came (both games made one, #296), this +5 is
// one too many: back out. False when it's no known boss's: the old way (EV_GRANT).
static bool BossVessel(void) {
    s32* bits = &g_Settings.timeAttackRecords[BOSS_VESSELS];

    if (!CollectingA(E_PRIZE_DROP) || !IsVesselDrop(g_CurrentEntity) || s_LastBoss < 0 ||
        s_Frame - s_LastBossAt > BOSS_RECENT_FRAMES) {
        return false;
    }
    if (*bits & (1 << s_LastBoss)) {
        g_Status.hpMax -= 5;
        if (g_Status.hp > g_Status.hpMax) {
            g_Status.hp = g_Status.hpMax;
        }
    } else {
        *bits |= 1 << s_LastBoss;
    }
    return true;
}

static s32 GrantWrap(s32 amount, s32 type) {
    // anything else with an amount is a kill's XP (type: the enemy's level)
    bool kill = amount != 0 && type != GRANT_LIFE_UP && type != GRANT_HEART_UP && type != GRANT_RELIC;
    s32 exp = g_Status.exp;
    s32 ret;

    if (kill && !s_Applying) {
        amount = amount * RULE_PCT(expPct, 100) / 100;
        if (PartnerLinked() && !RULE_OFF(RULE_NO_SHARED_LEVEL)) {
            amount /= 2; // before the game scales it by the level gap
        }
        amount = amount > 1 ? amount : 1;
    }
    ret = s_Grant(amount, type);
    if (!s_Applying && ret == 0 && type == GRANT_LIFE_UP && BossVessel()) {
        return ret;
    }
    if (!s_Applying && ret == 0 && !PlacedFind() &&
        (type == GRANT_LIFE_UP || type == GRANT_HEART_UP || type == GRANT_RELIC)) {
        Emit(EV_GRANT, type, amount);
        if (type != GRANT_RELIC) {
            s_VesselAt = s_Frame;
        }
    }
    if (kill && !s_Applying && (s32)g_Status.exp > exp && !RULE_OFF(RULE_NO_SHARED_LEVEL)) {
        Emit(EV_EXP, 0, g_Status.exp - exp);
    }
    return ret;
}

// The castle's damage rule (D162). The result's top two bits are DealDamage's flags (immune,
// absorbed); the rest is the damage.
static u16 DealDamageWrap(Entity* enemy, Entity* attacker) {
    u16 r = s_DealDamage(enemy, attacker);
    s32 pct = RULE_PCT(dealtPct, 100);
    s32 n = r & 0x3FFF;

    if (pct != 100 && n) {
        n = n * pct / 100;
        r = (r & 0xC000) | (n < 1 ? 1 : n > 0x3FFF ? 0x3FFF : n);
    }
    n = r & 0x3FFF;
    if (n) {
        r = (r & 0xC000) | BossScaleDamage(enemy, n);
    }
    return r;
}

// Richter's and Maria's own damage code takes a hit's points as they come (DRA's CalcPlayerDamage):
// no defense, no resistances. With the castle's "Alucard's stats" rule on, his gear and stats are theirs
// too, so their hits go through his rules first (src/dra/5D5BC.c, HandleDamage): weakness
// doubles, resistance halves, immunity stops it, then defense comes off, leaving at least 1
// (issue 160). Hits that take a share of max HP (kind 16 and up) stay as they are.
void make_all(void); // DRA (src/dra/menu.c): gear's stat bonuses, attack and defense, as HandleDamage does

static s32 TheirDefense(s32 hit) {
    u16 effects = PLAYER.hitParams & ~0x1F;

    make_all(); // nothing else updates their defense: levels and gear change it
    if ((PLAYER.hitParams & 0x1F) >= DAMAGEKIND_16) {
        return hit;
    }
    if (g_Status.elementsWeakTo & effects) {
        hit *= 2;
    }
    if (g_Status.elementsResist & effects) {
        hit /= 2;
    }
    if (g_Status.elementsImmune & effects) {
        return 0;
    }
    hit -= g_Status.defenseEquip;
    return hit < 1 ? 1 : hit;
}

// Gear that changes a hit in Alucard's HandleDamage, which Richter's and Maria's hits never go
// through (#202), in its order: an element their gear absorbs heals instead (part of "Alucard's
// stats", as resistances are); then, with the castle's gear effects on, the Cat-Eye Circlet
// turns a kind-7 hit into twice the heal, the Ballroom Mask takes a fifth off some hits, and
// after defense the Talisman may dodge (LCK in 512 a Talisman), with the same moment of
// invincibility Alucard's dodge gets, so one hit isn't rolled for again every frame.
#define CAT_EYE_KIND 7 // DAMAGEKIND_7
#define BALLROOM_EFFECTS (EFFECT_UNK_8000 | EFFECT_UNK_4000 | EFFECT_UNK_2000 | EFFECT_UNK_1000 | EFFECT_UNK_0800 | \
                          EFFECT_UNK_0100 | EFFECT_SOLID_FROM_BELOW)
#define DODGE_FRAMES 12 // func_8010E168(1, 12), src/dra/692E8.c
#define T_INVINCIBLE 14 // PL_T_INVINCIBLE, Richter's and Maria's (src/ric/ric_shared.h), Alucard's timers[14] too
#define FURY_PLATE_FRAMES 0x200
extern s32 g_StatBuffTimers[16]; // DRA

static void NoHit(void) {
    PLAYER.hitParams = 0;
    PLAYER.hitPoints = 0;
}

static bool GearHeals(s32 hit) {
    u16 effects = PLAYER.hitParams & ~0x1F;
    s32 heal = 0;

    if (!RULE_OFF(OPT_NO_ALUCARD_STATS) && (g_Status.elementsAbsorb & effects) && !(g_Status.elementsImmune & effects)) {
        heal = hit;
    } else if (!RULE_OFF(RULE_NO_GEAR_EFFECTS) && (PLAYER.hitParams & 0x1F) == CAT_EYE_KIND &&
               g_api.CheckEquipmentItemCount(ITEM_CAT_EYE_CIRCLET, EQUIP_HEAD)) {
        heal = hit * 2;
    }
    if (!heal) {
        return false;
    }
    g_Player.healKind = 2; // healed by character.c's Heal, as Healing Mail is
    g_Player.healAmount = heal;
    NoHit();
    return true;
}

static s32 BallroomMask(s32 hit) {
    s32 n;

    if (RULE_OFF(RULE_NO_GEAR_EFFECTS) || !(PLAYER.hitParams & BALLROOM_EFFECTS)) {
        return hit;
    }
    n = g_api.CheckEquipmentItemCount(ITEM_BALLROOM_MASK, EQUIP_HEAD);
    return n == 1 ? hit - hit / 5 : n == 2 ? hit - hit / 3 : hit;
}

static bool TalismanDodges(void) {
    s32 n;

    if (RULE_OFF(RULE_NO_GEAR_EFFECTS) || (PLAYER.hitParams & 0x1F) == DAMAGEKIND_6 ||
        !(n = g_api.CheckEquipmentItemCount(ITEM_TALISMAN, EQUIP_ACCESSORY)) ||
        g_Status.statsTotal[STAT_LCK] * n < (rand() & 511)) {
        return false;
    }
    NoHit();
    if (g_Player.timers[T_INVINCIBLE] < DODGE_FRAMES) {
        g_Player.timers[T_INVINCIBLE] = DODGE_FRAMES;
    }
    return true;
}

// Damage to this game's player. Hit detection left it in PLAYER.hitPoints last frame (PvP this
// frame), and the player's update takes it in this frame's UpdateGame: each hit is changed here
// once. Alucard's code then takes off his defense, so the castle's damage rule scales what's left
// after it: 50% is half of what he'd lose. Richter's and Maria's defense is applied here first.
void ProgressDamageTaken(void) {
    static s32 s_Scaled = -1; // the hit already changed, if the player's update hasn't taken it
    s32 pct = RULE_PCT(takenPct, 100);
    s32 hit = PLAYER.hitPoints;
    s32 def = 0;

    if (!PLAYER.hitParams || !hit) {
        s_Scaled = -1;
        return;
    }
    if (g_GameState != Game_Play || hit == s_Scaled) {
        return;
    }
    if (g_CoopCharacter == PLAYER_ALUCARD) {
        def = g_Status.defenseEquip;
    } else if (CHAR_COOP(CharacterLoaded())) {
        make_all(); // their gear's elements and defense: nothing else updates them
        if (GearHeals(hit)) {
            s_Scaled = -1;
            return;
        }
        hit = BallroomMask(hit);
        if (!RULE_OFF(OPT_NO_ALUCARD_STATS)) {
            hit = TheirDefense(hit);
        }
        if (TalismanDodges()) {
            s_Scaled = -1;
            return;
        }
    }
    if (pct != 100 && hit > def) {
        hit = def + (hit - def) * pct / 100;
        hit = hit > def ? hit : def + 1;
    }
    // Blood Cloak: hearts for the damage taken. Alucard's HandleDamage gives them (src/dra/5D5BC.c);
    // Richter's and Maria's hits never go through it (#202).
    if (g_CoopCharacter != PLAYER_ALUCARD && CHAR_COOP(CharacterLoaded()) && !RULE_OFF(RULE_NO_GEAR_EFFECTS) &&
        g_api.CheckEquipmentItemCount(ITEM_BLOOD_CLOAK, EQUIP_CAPE)) {
        g_api.AddHearts(hit);
    }
    // Fury Plate: DEF up for a while after a hit (DecrementStatBuffTimers counts it down for anyone)
    if (g_CoopCharacter != PLAYER_ALUCARD && CHAR_COOP(CharacterLoaded()) && !RULE_OFF(RULE_NO_GEAR_EFFECTS) &&
        hit > 0 && g_api.CheckEquipmentItemCount(ITEM_FURY_PLATE, EQUIP_ARMOR) &&
        g_StatBuffTimers[SBT_DEF] < FURY_PLATE_FRAMES) {
        g_StatBuffTimers[SBT_DEF] = FURY_PLATE_FRAMES;
    }
    s_Scaled = PLAYER.hitPoints = hit;
    if (g_CoopCharacter != PLAYER_ALUCARD && CHAR_COOP(CharacterLoaded()) && hit > 0) {
        CharacterDamageNumber(hit);
    }
}

// MainGame fills g_api from DRA's table before the main loop: wrap the two entries once
// they're there (and again if anything ever restores them).
static void WrapApi(void) {
    if (g_api.AddToInventory != (void*)AddToInventoryWrap) {
        s_AddToInventory = (void*)g_api.AddToInventory;
        g_api.AddToInventory = (void*)AddToInventoryWrap;
    }
    if (g_api.func_800FE044 != GrantWrap) {
        s_Grant = g_api.func_800FE044;
        g_api.func_800FE044 = GrantWrap;
    }
    if (g_api.DealDamage != DealDamageWrap) {
        s_DealDamage = g_api.DealDamage;
        g_api.DealDamage = DealDamageWrap;
    }
}

// --- detection: what changed in this game since last frame

// Both scans run every frame over 0xB00 bytes, so they compare a word at a time and only
// look at bytes where a word changed: about 3k cycles a frame instead of 30k+, which matters
// in scenes that already use most of a frame (a dropped frame changes how the game plays).
static void DetectFlags(void) {
    u32* cur = (u32*)g_CastleFlags;
    u32* old = (u32*)s_Flags;
    s32 w, i;
    u8 now, was;

    for (w = 0; w < LEN(g_CastleFlags) / 4; w++) {
        if (cur[w] == old[w]) {
            continue;
        }
        for (i = w * 4; i < w * 4 + 4; i++) {
            now = g_CastleFlags[i];
            was = s_Flags[i];
            if (now == was) {
                continue;
            }
            if (!IsExcluded(i) && (IsCounter(i) ? now > was : (now & ~was) != 0)) {
                if (!Emit(EV_FLAG, i, now)) {
                    return; // ring full: retry next frame
                }
            }
            s_Flags[i] = now;
        }
    }
}

static void DetectMap(void) {
    u32* cur = (u32*)g_CastleMap;
    u32* old = (u32*)s_Map;
    s32 w, i;
    u8 added;

    for (w = 0; w < LEN(g_CastleMap) / 4; w++) {
        if (cur[w] == old[w]) {
            continue;
        }
        for (i = w * 4; i < w * 4 + 4; i++) {
            added = g_CastleMap[i] & ~s_Map[i];
            if (added && !Emit(EV_MAP, i, added)) {
                return;
            }
            s_Map[i] = g_CastleMap[i];
        }
    }
}

static void DetectRecords(void) {
    s32 i;

    for (i = 0; i < TIMEATTACK_EVENT_END; i++) {
        if (g_Settings.timeAttackRecords[i] != s_Records[i]) {
            if (g_Settings.timeAttackRecords[i] && !Emit(EV_RECORD, i, g_Settings.timeAttackRecords[i])) {
                return;
            }
            if (!s_Records[i] && s_RecordsSettled) {
                BossRecorded(i);
            }
            s_Records[i] = g_Settings.timeAttackRecords[i];
        }
    }
    s_RecordsSettled = true;
    if (g_Settings.D_8003CB00 != s_Visited && Emit(EV_RECORD, RECORD_VISITED, g_Settings.D_8003CB00)) {
        s_Visited = g_Settings.D_8003CB00;
    }
}

static void DetectGold(void) {
    if (RULE_OFF(RULE_NO_SHARED_GOLD)) {
        s_Gold = g_Status.gold; // turned back on: only what changes from then on is shared
    } else if (g_Status.gold != s_Gold && Emit(EV_GOLD, 0, g_Status.gold - s_Gold)) {
        s_Gold = g_Status.gold;
    }
}

// Relics found (#356): live finds go as EV_GRANT from GrantWrap; this also sends what a resync
// sends, so a player back from an older save, or a new game, gets the relics found meanwhile.
static void DetectRelics(void) {
    s32 i;
    u8 found;

    for (i = 0; i < LEN(g_Status.relics); i++) {
        found = g_Status.relics[i] & RELIC_FLAG_FOUND;
        if (found && !s_Relics[i] && !Emit(EV_GRANT, GRANT_RELIC, i)) {
            return;
        }
        s_Relics[i] = found;
    }
}

// --- application: the partner's event, through the game's own code

// The partner took something this room still shows: remove it, with no reward.
// (A despawned item drop keeps its icon slot until the next stage load; slots are per stage.)
static void DespawnTaken(void) {
    Entity* e;
    u16 index;

    for (e = &g_Entities[STAGE_ENTITY_START]; e < &g_Entities[TOTAL_ENTITY_COUNT]; e++) {
        if (!e->step || e->step >= 5) { // not initialized yet, or already being collected
            continue;
        }
        if (e->entityId == E_RELIC_ORB) {
            if (g_Status.relics[e->params & 0x7FFF] & RELIC_FLAG_FOUND) {
                DestroyEntity(e);
            }
        } else if (e->entityId == E_PERSISTENT_ITEM_DROP) {
            index = PERSISTENT_DROP_FLAG(e);
            if ((g_CastleFlags[(index >> 3) + FLAG_COLLECTIBLES] >> (index & 7)) & 1) {
                DestroyEntity(e);
            }
        }
    }
}

static void ApplyMap(s32 idx, u8 bits) {
    s32 cell, x, y, inverted;
    u8 added = bits & ~g_CastleMap[idx];

    g_CastleMap[idx] |= bits;
    s_Map[idx] = g_CastleMap[idx];
    inverted = idx >= 0x400;
    for (cell = 0; cell < 4; cell++) {
        u8 explored = 1 << ((3 - cell) * 2); // low bit of the cell's pair
        x = (idx & 15) * 4 + cell;
        y = (idx & 0x3FF) >> 4;
        if (added & explored) {
            g_RoomCount++;
        }
        // Draw it now if it's in the castle being shown; the other castle is redrawn
        // from g_CastleMap when the player gets there.
        if (inverted != !!(g_StageId & STAGE_INVERTEDCASTLE_FLAG)) {
            continue;
        }
        if (added & explored) {
            func_800F1B08(x, y, 0);
            RevealSecretPassageOnMap(x, y, 0xFFFF);
        } else if ((added & (explored << 1)) && !(g_CastleMap[idx] & explored)) {
            func_800F1B08(x, y, 1);
        }
    }
}

// The partner's game has taken placed collectibles this one hasn't (#154): live, or before this
// player reconnected without saving. This player gets their own, as D37 shares every find.
static void Collect(s32 idx, u8 added) {
    s32 bit, flag;
    u16 c;
    const u8* name;

    for (bit = 0; bit < 8; bit++) {
        flag = (idx - FLAG_COLLECTIBLES) * 8 + bit;
        if (!(added & (1 << bit)) || flag >= g_Collectibles.n || !(c = g_Collectibles.table[flag])) {
            continue;
        }
        if (c == COLLECT_LIFE_VESSEL || c == COLLECT_HEART_VESSEL) {
            func_800FE044(5, c == COLLECT_LIFE_VESSEL ? GRANT_LIFE_UP : GRANT_HEART_UP);
            continue;
        }
        AddToInventory(c & 0x3FFF, c & 0x8000 ? EQUIP_HAND : EQUIP_ARMOR);
        name = c & 0x8000 ? (const u8*)g_api.equipDefs[c & 0x3FFF].name : (const u8*)g_api.accessoryDefs[c & 0x3FFF].name;
        CoopMessageName(name);
    }
}

// The partner took boss Life Max Ups this game hasn't: +5 for each, and this room's copy goes.
static void ApplyBossVessels(u32 theirs) {
    s32* bits = &g_Settings.timeAttackRecords[BOSS_VESSELS];
    u32 added = theirs & ~*bits;
    s32 i;

    for (i = 0; i < 32; i++) {
        if (added & (1 << i)) {
            func_800FE044(5, GRANT_LIFE_UP);
        }
    }
    if (added) {
        DespawnVessels();
    }
    *bits |= theirs;
    s_Records[BOSS_VESSELS] = *bits;
}

static void Resync(void);
static void RobbedUpdate(void);

static bool SharedEvent(u8 type) {
    return type == EV_HIT || type == EV_HIT2 || type == EV_SPAWN || type == EV_SPAWN2 || type == EV_SPAWN3 ||
           type == EV_TAKEN || type == EV_ROOMKILLS;
}

static void Apply(const CoopEvent* ev) {
    s32 delta;

    if (g_StageId == STAGE_ST0 && !SharedEvent(ev->type)) {
        return; // the Prologue: sent again once in the castle (RECORD_RESYNC)
    }
    s_Applying = true;
    switch (ev->type) {
    case EV_FLAG:
        if (ev->a < LEN(g_CastleFlags) && !IsExcluded(ev->a)) {
            u8 merged = MergeFlag(ev->a, g_CastleFlags[ev->a], ev->b);
            if (merged != g_CastleFlags[ev->a] && s_NChanged < LEN(s_Changed)) {
                s_Changed[s_NChanged++] = ev->a;
            }
            if (ev->a >= FLAG_COLLECTIBLES && !IsCounter(ev->a)) {
                Collect(ev->a, merged & ~g_CastleFlags[ev->a]);
            }
            g_CastleFlags[ev->a] = merged;
            s_Flags[ev->a] = merged;
        }
        break;
    case EV_MAP:
        if (ev->a < LEN(g_CastleMap)) {
            ApplyMap(ev->a, ev->b);
        }
        break;
    case EV_ITEM:
        AddToInventory(ev->a, ev->b);
        // The game whose copy took it showed its name; here it arrives unannounced (playtest 0.14).
        CoopMessageName(ev->b == EQUIP_HAND ? (const u8*)g_api.equipDefs[ev->a].name
                                            : (const u8*)g_api.accessoryDefs[ev->a].name);
        break;
    case EV_USED: // the partner used it up (M13's fairy revive): one fewer in the shared bag
        if (ev->a < LEN(g_Status.equipHandCount) && g_Status.equipHandCount[ev->a]) {
            g_Status.equipHandCount[ev->a]--;
        }
        break;
    case EV_KILLED:
        BossKilled(ev->a, ev->b);
        break;
    case EV_GRANT:
        if (ev->a == GRANT_LIFE_UP || ev->a == GRANT_HEART_UP) {
            if (s_Frame - s_VesselAt < SAME_VESSEL_FRAMES) {
                break; // both games took it at once: one find, and this player has it
            }
            DespawnVessels();
        }
        if (ev->a == GRANT_RELIC) {
            if (ev->b >= LEN(g_Status.relics) || (g_Status.relics[ev->b] & RELIC_FLAG_FOUND)) {
                break; // already found here (a resync sends every relic)
            }
            s_Relics[ev->b] = RELIC_FLAG_FOUND;
        }
        func_800FE044(ev->b, ev->a);
        // Like the relic orb does: familiar cards arrive switched off.
        if (ev->a == GRANT_RELIC && ev->b >= RELIC_SWORD_CARD && ev->b < RELIC_FAERIE_CARD) {
            g_Status.relics[ev->b] ^= RELIC_FLAG_ACTIVE;
        }
        break;
    case EV_HIT:
    case EV_HIT2:
    case EV_SPAWN:
    case EV_SPAWN2:
    case EV_SPAWN3:
    case EV_TAKEN:
    case EV_ROOMKILLS:
        SharedHit(ev->type, ev->a, ev->b);
        break;
    case EV_RECORD: // the first record stands (it's when the boss was first beaten)
        if (ev->a == RECORD_VISITED) {
            g_Settings.D_8003CB00 |= ev->b;
            s_Visited = g_Settings.D_8003CB00;
        } else if (ev->a == RECORD_EXP) {
            if (ev->b > g_Status.exp && g_Status.level < 99) {
                g_Status.exp = (s32)ev->b > g_ExpNext[99] ? g_ExpNext[99] : ev->b;
            }
        } else if (ev->a == BOSS_VESSELS) {
            ApplyBossVessels(ev->b);
        } else if (ev->a == RECORD_RESYNC) {
            Resync();
            s_SendGold = true;
        } else if (ev->a == RECORD_GOLD) {
            if ((s32)ev->b > g_Status.gold && !RULE_OFF(RULE_NO_SHARED_GOLD)) {
                g_Status.gold = ev->b;
                s_Gold = g_Status.gold;
            }
        } else if (ev->a < TIMEATTACK_EVENT_END && !g_Settings.timeAttackRecords[ev->a]) {
            g_Settings.timeAttackRecords[ev->a] = ev->b;
            s_Records[ev->a] = ev->b;
            BossRecorded(ev->a);
        }
        break;
    case EV_EXP: // the game's own level-up check sees it next frame
        if (g_Status.level < 99) {
            g_Status.exp += ev->b;
            if ((s32)g_Status.exp > g_ExpNext[99]) {
                g_Status.exp = g_ExpNext[99];
            }
        }
        break;
    case EV_GOLD:
        delta = (s32)ev->b;
        g_Status.gold += delta;
        if (g_Status.gold < 0) {
            g_Status.gold = 0;
        }
        s_Gold = g_Status.gold;
        break;
    }
    s_Applying = false;
}

// The partner changed flags that objects in this room were built from (walls, doors,
// switches): run their init again so they read the new state (design/M2, part 3).
static bool ReadsChangedFlag(const FlagGated* g) {
    s32 i, j;

    for (i = 0; i < g->nFlags; i++) {
        for (j = 0; j < s_NChanged; j++) {
            if (g->flags[i] == FLAG_GATED_ANY || g->flags[i] == s_Changed[j]) {
                return true;
            }
        }
    }
    return false;
}

static void RefreshGated(void) {
    const FlagGated* g;
    Entity* e;

    for (e = &g_Entities[STAGE_ENTITY_START]; e < &g_Entities[TOTAL_ENTITY_COUNT]; e++) {
        // Empty, or not initialized yet. (No enemy filter: breakable walls use the enemy fields
        // to be hittable. The table itself only holds flag-reading object types.)
        if (!e->entityId || !e->step) {
            continue;
        }
        for (g = g_FlagGated; g->stage >= 0; g++) {
            if (g->stage == g_CoopStage && g->entityId == e->entityId && ReadsChangedFlag(g)) {
                if (e->flags & FLAG_HAS_PRIMS) {
                    g_api.FreePrimitives(e->primIndex);
                    e->flags &= ~FLAG_HAS_PRIMS;
                }
                e->step = 0;
                e->step_s = 0;
                break;
            }
        }
    }
}

static void ApplyInbox(void) {
    CoopRing* r = &g_CoopLink.in;
    bool any = false;

    while (r->tail != r->head) {
        Apply(&r->ev[r->tail % COOP_RING_SIZE]);
        r->tail++;
        any = true;
    }
    if (any) {
        DespawnTaken();
    }
    if (s_NChanged) {
        RefreshGated();
        s_NChanged = 0;
        RobbedUpdate(); // Death's flag can come after this game came into play (a rejoin, #356)
    }
}

static void Resync(void) {
    s32 i;

    for (i = 0; i < LEN(g_CastleFlags); i++) {
        s_Flags[i] = 0; // flags and map are a union: send everything once
    }
    for (i = 0; i < LEN(g_CastleMap); i++) {
        s_Map[i] = 0;
    }
    s_Gold = g_Status.gold; // gold is a delta: start counting from here
    for (i = 0; i < TIMEATTACK_EVENT_END; i++) {
        s_Records[i] = 0;
    }
    s_Visited = 0;
    s_RecordsSettled = false;
    for (i = 0; i < LEN(s_Relics); i++) {
        s_Relics[i] = 0;
    }
    s_SendExp = true;
}

// What a resync sends besides the shadows' diffs, each until the ring takes it.
static void DetectCatchUp(void) {
    if (s_AskResync && Emit(EV_RECORD, RECORD_RESYNC, 0)) {
        s_AskResync = false;
    }
    if (s_SendExp && (!g_Status.exp || RULE_OFF(RULE_NO_SHARED_LEVEL) || Emit(EV_RECORD, RECORD_EXP, g_Status.exp))) {
        s_SendExp = false;
    }
    if (s_SendGold && (RULE_OFF(RULE_NO_SHARED_GOLD) || Emit(EV_RECORD, RECORD_GOLD, g_Status.gold))) {
        s_SendGold = false;
    }
}

// Death's scene takes Alucard's gear from the players who see it, but the flag it sets also comes
// with a save or a partner's castle: a player joining later kept the set (playtest 0.14). Looked at
// when a game comes into play, and before the inverted castle: it has the pieces to find again.
static void RobbedUpdate(void) {
    const u32* eq = g_Status.equipment;

    if (g_CastleFlags[IVE_BEEN_ROBBED] && !g_CastleFlags[INVERTED_CASTLE_UNLOCKED] && !g_CutsceneHasControl &&
        g_StageId != STAGE_ST0 && !(g_StageId & STAGE_INVERTEDCASTLE_FLAG) &&
        (eq[LEFT_HAND_SLOT] == ITEM_ALUCARD_SWORD || eq[RIGHT_HAND_SLOT] == ITEM_ALUCARD_SHIELD ||
         eq[LEFT_HAND_SLOT] == ITEM_ALUCARD_SHIELD || eq[RIGHT_HAND_SLOT] == ITEM_ALUCARD_SWORD ||
         eq[HEAD_SLOT] == ITEM_DRAGON_HELM || eq[ARMOR_SLOT] == ITEM_ALUCARD_MAIL ||
         eq[CAPE_SLOT] == ITEM_TWILIGHT_CLOAK || eq[ACCESSORY_1_SLOT] == ITEM_NECKLACE_OF_J ||
         eq[ACCESSORY_2_SLOT] == ITEM_NECKLACE_OF_J)) {
        g_api.InitStatsAndGear(1);
    }
}

void ProgressUpdate(void) {
    bool inPlay = g_GameState == Game_Play && g_GameStep == Play_Default;
    s32 k;

    s_Frame++;
    WrapApi();
    if (!inPlay) {
        s_InPlay = false;
        return; // events wait in the inbox until the game is in play again
    }
    if (!s_InPlay) {
        s_InPlay = true;
        Resync();
        RobbedUpdate();
        if (s_PrevStage == STAGE_ST0 && g_StageId != STAGE_ST0) {
            s_AskResync = true;
        }
        s_PrevStage = g_StageId;
    }
    // A partner back after 5 s away may have restarted from an older save: send everything
    // again, so they catch up on what was found meanwhile, or taken and not saved (#154). M17: a
    // player joining mid-session is one back (every partner slot starts gone).
    for (k = 0; k < COOP_PARTNERS; k++) {
        if (PARTNER_AGE(k) > PARTNER_GONE_FRAMES) {
            s_PartnerGone[k] = true;
        } else if (s_PartnerGone[k] && PARTNER_AGE(k) <= 30) {
            s_PartnerGone[k] = false;
            Resync();
        }
    }
    DetectFlags();
    DetectMap();
    DetectRecords();
    if (g_StageId != STAGE_ST0) {
        DetectGold();
        DetectRelics();
        DetectCatchUp();
    } else {
        s_Gold = g_Status.gold;
    }
    ApplyInbox();
}
