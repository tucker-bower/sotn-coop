// Our Richter's co-op additions (design/M8b): his power grows like Alucard's.
#include "ric.h"
#include "../coop_attack.h"

// Richter's frame tables (his animSets 0x8010-0x8013), at a fixed place in the file (ric.ld:
// right after richter_sprites, 0x8013C334), so another character's game can draw him from its
// copy of this file (module/puppet.c).
extern s16* spritebank0[];
extern s16* spritebank1[];
extern s16* spritebank2[];
extern s16* spritebank3[];
s16** CoopRicBanks[4] = {spritebank0, spritebank1, spritebank2, spritebank3};

// Tuning knobs (M8b §5: the balance runs set them).
#define SUBWPN_INT_DIV 50  // subweapons and crashes: × (1 + INT / this)

#define SUBWPN_WHIP 14       // gen/subweapons.h: the whip (32)
#define SUBWPN_FLAME_WHIP 15 // △ with no subweapon (64)
#define SUBWPN_HOLY_WATER 3  // and its flames (11) and crash, Hydro Storm (16)
#define SUBWPN_HOLY_FLAMES 11
#define SUBWPN_HYDRO_STORM 16
// His body's attacks (issue 190): Blade Dash (it uses the Bible crash beam's entry: told apart by
// its entity), the slide, the slide kick and the high jump. They do the whip's damage times their
// own attack over the whip's, his own game's ratios (Blade Dash and the high jump 2.5 times the
// whip), so they grow with STR as it does, not INT.
#define SUBWPN_BIBLE_BEAM 17
#define SUBWPN_SLIDE 18
#define SUBWPN_HIGH_JUMP 22
#define SUBWPN_SLIDE_KICK 23
#define BODY_ATTACK(e, id) \
    ((id) == SUBWPN_SLIDE || (id) == SUBWPN_HIGH_JUMP || (id) == SUBWPN_SLIDE_KICK || \
     ((id) == SUBWPN_BIBLE_BEAM && (e)->entityId == E_BLADE_DASH))

// RicSetSubweaponParams's attack, for every attack Richter makes (the whip is a "subweapon").
int g_CoopAirJumps; // D122: jumps in the air used since the ground (coop_ric.h)

// Gear on his sub-weapons, as DRA's func_800FE3C4 gives Alucard's (src/dra/5D5BC.c), with the
// castle's gear effects on (#202): a Heart Broach halves their heart cost (a third with two),
// Brilliant Mail adds 10 to their attack, a Staurolite doubles holy water's and its flames' (triples with two).
#define GEAR_ON (!(g_CoopOptions & OPT_NO_GEAR_EFFECTS))

s32 CoopRicHeartCost(s32 cost) {
    s32 n = GEAR_ON ? g_api.CheckEquipmentItemCount(ITEM_HEART_BROACH, EQUIP_ACCESSORY) : 0;

    cost = n == 1 ? cost / 2 : n == 2 ? cost / 3 : cost;
    return cost < 1 ? 1 : cost;
}

static s32 SubweaponGear(s32 id, s32 attack) {
    s32 n;

    if (!GEAR_ON || !attack) {
        return attack;
    }
    if (g_api.CheckEquipmentItemCount(ITEM_BRILLIANT_MAIL, EQUIP_ARMOR)) {
        attack += 10;
    }
    if (id == SUBWPN_HOLY_WATER || id == SUBWPN_HOLY_FLAMES) { // Alucard's 4 and 12: the vial and its flames
        n = g_api.CheckEquipmentItemCount(ITEM_STAUROLITE, EQUIP_ACCESSORY);
        attack *= n == 2 ? 3 : n == 1 ? 2 : 1;
    }
    return attack;
}

s32 CoopRicAttack(Entity* entity, s32 id, s32 attack) {
    if (!(id == SUBWPN_WHIP || id == SUBWPN_FLAME_WHIP) && !BODY_ATTACK(entity, id)) {
        attack = SubweaponGear(id, attack);
    }
    if (g_CoopOptions & OPT_NO_ALUCARD_STATS) {
        return attack; // the castle's rules: his attacks as in his own game
    }
    if (g_Status.D_80097BF8 & 1) {
        attack /= 2; // poisoned (module/character.c)
    }
    if (id == SUBWPN_WHIP || id == SUBWPN_FLAME_WHIP) {
        attack = attack * WHIP_BASE_PCT / 100 + g_Status.statsTotal[STAT_STR] * WHIP_STR_PCT / 100;
        if (id == SUBWPN_WHIP && COOP_CAN(RELIC_FIRE_OF_BAT)) {
            attack = attack * FIRE_WHIP_PCT / 100;
            entity->attackElement |= ELEMENT_FIRE;
        }
        if (COOP_CAN(RELIC_FORCE_OF_ECHO)) {
            attack = attack * ECHO_WHIP_PCT / 100;
        }
    } else if (BODY_ATTACK(entity, id)) {
        attack = (WHIP_ATTACK * WHIP_BASE_PCT / 100 + g_Status.statsTotal[STAT_STR] * WHIP_STR_PCT / 100) * attack /
                 WHIP_ATTACK;
    } else if (attack) {
        attack += attack * g_Status.statsTotal[STAT_INT] / SUBWPN_INT_DIV;
    }
    // Gas Cloud: holy water and its crash poison (M8b §3).
    if ((id == SUBWPN_HOLY_WATER || id == SUBWPN_HOLY_FLAMES || id == SUBWPN_HYDRO_STORM) &&
        COOP_CAN(RELIC_GAS_CLOUD)) {
        entity->attackElement |= ELEMENT_POISON;
    }
    return attack;
}

// His dive kick (#433, D244): with Power of Wolf, ↓ + ✕ during a jump, Maria's (src/maria pl_steps.c,
// MarStepJump's 0x70 and func_pspeu_092BFD30), unless the castle's rule turns it off. He has no dive
// kick of his own, so it's his slide kick's step and hit entity (BP_31: func_80160D2C, which lives
// while he's in PL_S_SLIDE_KICK) with step_s DIVE_KICK, and his slide kick's pose turned a quarter
// clockwise, feet down. As hers:
// - down at 6 and forward at 4.5 if a direction is held, then the jump's gravity (to 7) and landing
//   (RicCheckInput, his copy of hers); attacks still cut in;
// - from any jump, rising or falling but not attacking (Maria's only after her double jump: Tucker
//   chose any jump for him, so ↓ + ✕ in the air is his dive, not a backflip, once he has the relic),
//   and not again off its own bounce until another jump in the air;
// - her hitbox under the feet (9 forward, 21 down, 4 by 5 each way) and her attack, 30, scaled as
//   his slide kick is (CoopRicAttack);
// - on a hit, a bounce up at 4.25 (a full jump while ✕ is held).
// RicMain calls CoopRicDiveKick every frame before its step dispatch: true when it ran the step.
#define DIVE_KICK 1        // PLAYER.step_s in PL_S_SLIDE_KICK: a dive kick (his slide kick's is 0)
#define DIVE_TURN 0x400    // a quarter turn (0x1000: a full one)
#define DIVE_PIVOT_Y 12    // the turn's pivot, below his position: the kick pose's middle
#define DIVE_ATTACK 30     // Maria's (func_pspeu_092BFD30)
#define DIVE_ON (!(g_CoopOptions & OPT_NO_DIVE_KICK))
void RicSetStep(s16 step);
void RicSetJump(void);
void func_8015CC28(void);

// his slide kick's two poses (D_8015577C: 140, then 141 kicking), with Maria's dive's timing
static AnimationFrame s_DiveAnim[] = {POSE(5, 140, 17), POSE(0x80, 141, 17), POSE_END};
static u8 s_Turned;  // his sprite is turned for the dive: put back when it ends, however it ends
static s16 s_PivotY; // and the turn's pivot (his feet, standing)
static u8 s_Bounced; // a dive bounced him: no dive again until he jumps again or lands
static s32 s_JumpsAtBounce;

static void Unturn(void) {
    if (s_Turned) {
        PLAYER.drawFlags &= ~ENTITY_ROTATE;
        PLAYER.rotate = 0;
        PLAYER.rotPivotY = s_PivotY;
        s_Turned = 0;
    }
}

// a quarter clockwise facing right; facing left, the game mirrors the turn with the sprite
static void Turn(void) {
    if (!s_Turned) {
        s_PivotY = PLAYER.rotPivotY;
        PLAYER.rotPivotY = DIVE_PIVOT_Y;
        s_Turned = 1;
    }
    PLAYER.drawFlags |= ENTITY_ROTATE;
    PLAYER.rotate = DIVE_TURN;
}

static void DiveKickStart(void) {
    RicSetStep(PL_S_SLIDE_KICK);
    PLAYER.step_s = DIVE_KICK;
    RicSetAnimation(s_DiveAnim);
    RicCreateEntFactoryFromEntity(g_CurrentEntity, BP_31, 0);
    g_Player.unk44 &= ~0x80;
    PLAYER.velocityY = FIX(6);
    if (RicCheckFacing()) {
        RicSetSpeedX(FIX(4.5));
    }
    func_8015CC28();
    g_api.PlaySfx(SFX_VO_RIC_ATTACK_B);
    Turn();
}

static void DiveKickStep(void) {
    if (RicCheckInput(CHECK_GROUND | CHECK_FACING | CHECK_ATTACK | CHECK_GRAVITY_JUMP)) {
        Unturn(); // landed, or attacked
        return;
    }
    if (g_Player.unk44 & 0x80) { // the kick hit (func_80160D2C)
        Unturn();
        RicSetJump();
        if (!(g_Player.padPressed & PAD_CROSS)) {
            PLAYER.velocityY = FIX(-4.25);
        }
        g_Player.unk44 |= 0x40; // RicStepJump: no cut short when ✕ isn't held
        s_Bounced = 1;
        s_JumpsAtBounce = g_CoopAirJumps;
        return;
    }
    Turn(); // (he may have turned round)
}

int CoopRicDiveKick(void) {
    if (PLAYER.step == PL_S_SLIDE_KICK && PLAYER.step_s == DIVE_KICK) {
        DiveKickStep();
        return 1;
    }
    Unturn();
    if (PLAYER.step != PL_S_JUMP || g_CoopAirJumps != s_JumpsAtBounce) {
        s_Bounced = 0;
    }
    if (DIVE_ON && COOP_CAN(RELIC_POWER_OF_WOLF) && PLAYER.step == PL_S_JUMP &&
        (PLAYER.step_s == 0 || PLAYER.step_s == 1) && !s_Bounced && !g_Player.unk72 &&
        (g_Player.padPressed & PAD_DOWN) && (g_Player.padTapped & PAD_CROSS)) {
        DiveKickStart();
        return 1;
    }
    return 0;
}

// func_80160D2C, his slide kick's hit entity, every frame: in a dive, Maria's hitbox and attack.
void CoopRicDiveHitbox(Entity* self) {
    if (PLAYER.step_s != DIVE_KICK) {
        return;
    }
    self->hitboxOffX = 9;
    self->hitboxOffY = 21;
    self->hitboxWidth = 4;
    self->hitboxHeight = 5;
    self->attackElement = ELEMENT_HIT;
    self->nFramesInvincibility = 16;
    self->stunFrames = 16;
    self->hitEffect = 1;
    self->attack = g_api.func_800FD664(CoopRicAttack(self, SUBWPN_SLIDE_KICK, DIVE_ATTACK));
}

// His directional whip (#439): □ with a direction held lashes that way, unless the castle's rule turns
// it off. It's his own lash with its last two poses (the chain flying out, then out) turned: the hand,
// arm and body are those of his held whip, whose sprites already point 8 ways, and the chain is pulled
// as hard, so its reach, timing, links' hitboxes and damage are the forward lash's.
// - The direction is the last one pressed up to AIM_LOCK (8 frames in); letting go keeps it, so a
//   quick tap aims too. Forward, or none, is his own lash untouched.
// - Down and its diagonals only in the air: on the ground ↓ + □ is the crouching lash.
// - Back turns him, as ever, in the lash's first 3 poses. After that it's no direction.
#define AIM_DIRS (PAD_UP | PAD_DOWN | PAD_LEFT | PAD_RIGHT)
#define AIM_LOCK 4  // PLAYER.pose: folded in front of him, the direction set and the arm on its way
#define AIM_POSE 5  // flying out
#define AIM_DIAG(v) ((v) * 181 / 256)
#define WHIP_AIM_ON (!(g_CoopOptions & OPT_NO_WHIP_AIM))
// The directions as RicEntityWhip numbers them (D_80155B2C_*): 0 is none
enum { AIM_NONE, AIM_UP, AIM_RIGHT, AIM_LEFT, AIM_DOWN, AIM_UP_RIGHT, AIM_UP_LEFT, AIM_DOWN_RIGHT, AIM_DOWN_LEFT };
static s32 s_AimPad;  // the direction buttons this lash took
static s32 s_AimHeld; // those down last frame
u8 g_CoopWhipAim;     // set at AIM_LOCK
static u8 s_AimSet;

static bool InAir(void) { return PLAYER.step == PL_S_JUMP || PLAYER.step == PL_S_FALL; }

static s32 AimFromPad(s32 pad) {
    s32 forward = PLAYER.facingLeft ? PAD_LEFT : PAD_RIGHT;

    if (!InAir()) {
        pad &= ~PAD_DOWN;
    }
    if (pad & PAD_UP) {
        return !(pad & forward) ? AIM_UP : PLAYER.facingLeft ? AIM_UP_LEFT : AIM_UP_RIGHT;
    }
    if (pad & PAD_DOWN) {
        return !(pad & forward) ? AIM_DOWN : PLAYER.facingLeft ? AIM_DOWN_LEFT : AIM_DOWN_RIGHT;
    }
    return AIM_NONE;
}

// The direction of the lash he's in, from AIM_POSE on (0: straight ahead, or not yet). The whip's
// first link calls it with update set (2 on its first frame) while he lashes: it reads the buttons,
// then makes the arm, and shows the body that goes with it (UpdateAnim sets the lash's own each frame).
int CoopRicWhipAim(int update) {
    s32 pad = g_Player.padPressed & AIM_DIRS;

    if (update) {
        if (PLAYER.pose < AIM_LOCK) {
            if (update == 2 || (pad & ~s_AimHeld)) {
                s_AimPad = pad;
            }
            s_AimSet = g_CoopWhipAim = 0;
        } else if (!s_AimSet) {
            s_AimSet = 1;
            g_CoopWhipAim = WHIP_AIM_ON ? AimFromPad(s_AimPad) : AIM_NONE;
            if (g_CoopWhipAim) {
                RicCreateEntFactoryFromEntity(g_CurrentEntity, FACTORY(BP_ARM_BRANDISH_WHIP, 1), 0);
            }
        } else if (PLAYER.pose < AIM_POSE && !InAir() && (g_CoopWhipAim == AIM_DOWN || g_CoopWhipAim >= AIM_DOWN_RIGHT)) {
            g_CoopWhipAim = AIM_NONE; // landed before it flew out
        }
        s_AimHeld = pad;
    }
    if (!g_CoopWhipAim || PLAYER.pose < AIM_POSE) {
        return AIM_NONE;
    }
    if (update) { // his held whip's armless body, as D_80155738, ric_anim_brandish_whip and D_80155740
        PLAYER.animCurFrame = PLAYER.step == PL_S_CROUCH ? 0xD1 : PLAYER.step == PL_S_STAND ? 0xD0 : 0xD2;
    }
    return g_CoopWhipAim;
}

// A link's pull in an aimed lash: the forward one's (D_80155AAC, halved as RicEntityWhip does), turned.
void CoopRicWhipPull(Entity* self, int aim) {
    s32 pull = PLAYER.pose == AIM_POSE ? FIX(16) : FIX(26);
    s32 x = aim == AIM_UP || aim == AIM_DOWN ? 0 : AIM_DIAG(pull);

    self->velocityX = PLAYER.facingLeft ? -x : x;
    self->velocityY = x ? x : pull;
    if (aim == AIM_UP || aim == AIM_UP_RIGHT || aim == AIM_UP_LEFT) {
        self->velocityY = -self->velocityY;
    }
}
