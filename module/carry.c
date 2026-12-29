// Hanging onto Bat Alucard (design/bat-carry.md): a player presses Up beside the partner's bat and
// hangs on. Each game keeps its own player: the carried one's follows the bat's position in
// presence, with its buttons off, and the bat's game flies slower while presence says it's
// carrying. Cross drops off (their own jump still works), and so does a hit, the bat landing or
// changing form. Through a door, the carried player follows by the teleport path.
#define COOP_MODULE
#include <game.h>
#include "arrive.h"
#include "carry.h"
#include "character.h"
#include "link.h"
#include "partner.h"

void CheckCollision(s32 x, s32 y, Collider* res, s32 unk); // DRA

#define REACH_X 32        // px from the bat to grab it
#define REACH_Y 48
#define HANG_Y 20         // px below the bat, when there's room
#define MAR_HANG_Y 24     // Maria's, who holds on by her hands (below)
#define RAISE_Y 44        // px above that the player can be lifted, over a floor
#define RAISE_STEP 4
#define HEAD 20           // px from the hanging player's center to their head and feet
#define FEET 24
#define BAT_SPEED_PCT 60  // of the bat's speed while carrying
#define FRESH_FRAMES 30   // the partner's presence no older than this
#define DOOR_FRAMES 60    // in different rooms this long: follow (their own door may take them too)
#define LOST_FRAMES 300   // in different rooms this long: let go
#define LANDED_FRAMES 30  // still on the ground this long, the bat has landed: flying up stairs hasn't

static bool s_Carried;
static u16 s_Apart;
static s32 s_Hp;
static s32 s_BatX, s_BatY; // the bat's place in the room before this frame's update, 16.16
static bool s_BatMoved;
static u8 s_OnGround;
static s16 s_LandX, s_LandY;
static s32 s_Raised; // px above the hang the floor lifts this game's player

static bool InPlay(void) {
    return g_GameState == Game_Play && g_GameStep == Play_Default && g_GameEngineStep == Engine_Normal;
}

static bool SameRoom(const CoopPresence* p) {
    return p->stage == g_CoopStage && p->roomLeft == g_Tilemap.left && p->roomTop == g_Tilemap.top;
}

static bool Clear(s32 x, s32 y) {
    Collider col;

    CheckCollision(x, y, &col, 0);
    return !(col.effects & EFFECT_SOLID);
}

static bool BodyFits(s32 x, s32 y) { return Clear(x, y - HEAD) && Clear(x, y) && Clear(x, y + FEET); }

// How far the floor lifts a body from there (on screen): a bat flies lower than a player stands.
// Negative if there's no room for one, as in a gap only the bat fits through.
static s32 Raise(s32 x, s32 y) {
    s32 up;

    for (up = 0; !BodyFits(x, y - up); up += RAISE_STEP) {
        if (up >= RAISE_Y) {
            return -1;
        }
    }
    return up;
}

static bool Follow(const CoopPresence* p) {
    bool maria = CHAR_IS_MARIA(CharacterLoaded());
    s32 x = p->x - g_Tilemap.scrollX.i.hi;
    s32 y = p->y - g_Tilemap.scrollY.i.hi + (maria ? MAR_HANG_Y : HANG_Y);
    s32 up = Raise(x, y);

    if (up < 0) {
        return false;
    }
    y -= up;
    s_Raised = up;
    if (maria && (p->flipX & FLIP_BAT)) {
        PLAYER.facingLeft = p->flipX & 1; // she looks where the bat flies, as under her owl
    }
    PLAYER.posX.val = x << 16;
    PLAYER.posY.val = y << 16;
    g_PlayerX = p->x; // the camera's copy: without it the game puts the player back
    g_PlayerY = y + g_Tilemap.scrollY.i.hi;
    PLAYER.velocityX = 0;
    PLAYER.velocityY = 0;
    return true;
}

static void Grab(const CoopPresence* p) {
    s32 dx = p->x - (PLAYER.posX.i.hi + g_Tilemap.scrollX.i.hi);
    s32 dy = p->y - (PLAYER.posY.i.hi + g_Tilemap.scrollY.i.hi);

    if ((g_pads[0].tapped & PAD_UP) && (p->flipX & FLIP_BAT) && SameRoom(p) && dx >= -REACH_X && dx <= REACH_X &&
        dy >= -REACH_Y && dy <= REACH_Y && !(g_Player.status & (PLAYER_STATUS_TRANSFORM | PLAYER_STATUS_DEAD)) &&
        !ArriveBusy()) {
        s_Carried = true;
        s_Apart = 0;
        s_Hp = g_Status.hp;
    }
}

static void Carried(const CoopPresence* p) {
    if ((g_pads[0].tapped & PAD_CROSS) || g_Status.hp < s_Hp || (g_Player.status & PLAYER_STATUS_DEAD) ||
        ArriveBusy() || g_CoopLink.partnerAge > FRESH_FRAMES || (p->flags & PRESENCE_DEAD)) {
        s_Carried = false;
        return;
    }
    if (SameRoom(p)) {
        // A door walks the bat along the floor: only out in the room does that mean it landed.
        if (!(p->flipX & FLIP_BAT) && !(p->flags & PRESENCE_BUSY)) {
            s_Carried = false;
            return;
        }
        s_Apart = 0;
        if (!Follow(p)) {
            s_Carried = false;
            return;
        }
    } else if (++s_Apart > LOST_FRAMES) {
        s_Carried = false;
        return;
    } else if (s_Apart >= DOOR_FRAMES) {
        ArriveFollow();
    }
    s_Hp = g_Status.hp;
    g_pads[0].pressed &= PAD_START | PAD_SELECT;
    g_pads[0].tapped &= PAD_START | PAD_SELECT;
}

void CarryBefore(void) {
    const CoopPresence* p = &g_CoopLink.partner;

    s_BatMoved = false;
    if (!(g_CoopLink.rulesOff & RULE_BAT_CARRY)) {
        s_Carried = false;
        return;
    }
    if (!InPlay()) {
        return;
    }
    if (s_Carried) {
        Carried(p);
    } else if (g_CoopLink.partnerAge <= FRESH_FRAMES) {
        Grab(p);
    }
    if (p->flipX & FLIP_CARRIED && g_CoopLink.partnerAge <= FRESH_FRAMES && SameRoom(p)) {
        s_BatX = PLAYER.posX.val + g_Tilemap.scrollX.val;
        s_BatY = PLAYER.posY.val + g_Tilemap.scrollY.val;
        s_BatMoved = (g_Player.status & PLAYER_STATUS_BAT_FORM) != 0;
    }
}

// --- Maria hangs from the bat by her hands, as she does from her owl in her high jump. The owl is
// painted into that jump's five frames (mar_anim_high_jump), so these are copies of them, made here
// from the player's own graphics, with the owl left out. Only the drawing changes: her own code
// still thinks she's falling.
#define HANG_FIRST 119  // mar_anim_high_jump's frames, 119-123 (src/maria/pl_anims.c)
#define HANG_FRAMES 5
#define HANG_TOP (-24)  // her hands' top row, from her center
#define HANG_ARMS 5     // rows of hands and arms, where the owl's feet and tail are too
#define HANG_ARM_X 2    // the arms' first column, from her center
#define HANG_ARM_W 6
#define HANG_ARM_COLORS 4 // the arms are colors 1-4 of her palette, the owl 10-15
#define HANG_H 48       // rows of a frame, at most
#define HANG_W 24
#define HANG_LOOSE 12   // px the floor may lift her before her hands are past the bat
#define HANG_FAR 48     // px: a copy further than this from the bat isn't on it
#define ANIMSET_MAR 16
static const u8 s_HangTimes[][2] = {{6, 0}, {4, 1}, {4, 2}, {7, 3}, {4, 4}, {4, 1}}; // frames, which: her owl's
#define HANG_LOOP 29
static u8 s_Hang[HANG_FRAMES][4 + HANG_W / 2 * HANG_H] __attribute__((aligned(4)));
static bool s_HangMade;
static u32 s_HangTime;
u16 g_CoopHangs[2]; // tests (coop.map): frames drawn hanging, this game's Maria and a partner's
static s32 s_OwnX, s_OwnY; // this game's bat in the room, as it's drawn
static bool s_OwnBat;
static struct {
    u8** sheet;
    u8* was;
    s32 x, y;
    u16 frame, z;
    bool on;
} s_Drawn;

static u8** HangSheet(s32 i, const s16** rec) {
    s16** bank = ((s16***)g_api.o.spriteBanks)[ANIMSET_MAR];

    *rec = bank[HANG_FIRST + i];
    return &((u8**)SPRITESHEET_PTR)[(*rec)[0] & 0x7FFF];
}

static u8 Pixel(const u8* sheet, s32 x, s32 y) {
    u8 two = sheet[4 + y * (sheet[0] / 2) + x / 2];
    return x & 1 ? two >> 4 : two & 15;
}

// Her arms are the first frame's in all five: in the fourth the owl is over them.
static bool HangMake(void) {
    const s16 *rec, *armRec;
    const u8* arms = *HangSheet(0, &armRec);
    s32 i, x, y, cut;

    for (i = 0; i < HANG_FRAMES; i++) {
        const u8* from = *HangSheet(i, &rec);
        u8* to = s_Hang[i];
        s32 left = rec[1] + (s8)from[2], top = rec[2] + (s8)from[3];
        s32 armLeft = armRec[1] + (s8)arms[2], armTop = armRec[2] + (s8)arms[3];

        cut = HANG_TOP - top;
        if (cut < 0 || from[0] > HANG_W || from[1] - cut > HANG_H || from[1] - cut <= HANG_ARMS) {
            return false; // not the art we know
        }
        to[0] = from[0];
        to[1] = from[1] - cut;
        to[2] = from[2];
        to[3] = from[3] + cut;
        for (x = 0; x < from[0] / 2 * HANG_ARMS; x++) {
            to[4 + x] = 0;
        }
        for (; x < from[0] / 2 * to[1]; x++) {
            to[4 + x] = from[4 + from[0] / 2 * cut + x];
        }
        for (y = 0; y < HANG_ARMS; y++) {
            for (x = HANG_ARM_X; x < HANG_ARM_X + HANG_ARM_W; x++) {
                u8 c = Pixel(arms, x - armLeft, HANG_TOP + y - armTop);

                if (c <= HANG_ARM_COLORS) {
                    to[4 + y * (from[0] / 2) + (x - left) / 2] |= (x - left) & 1 ? c << 4 : c;
                }
            }
        }
    }
    return true;
}

static s32 Far(s32 d) { return d > HANG_FAR || -d > HANG_FAR; }

const Entity* PartnerBody(void); // partner.c

// Around the drawing of PLAYER: this game's Maria, or (partner) the copy of one, swapped in. She's
// drawn on the bat as this game draws it, not where the other game last said: online that's behind.
void CarryHangStart(u32 chr, bool partner, u32 flip) {
    s32 i, t, dx = 0, dy = 0, up = 0;
    const s16* rec;

    s_Drawn.on = false;
    if (!CHAR_IS_MARIA(chr) || !(partner ? flip & FLIP_CARRIED : s_Carried) || (PLAYER.animSet & 0x7FFF) != ANIMSET_MAR ||
        !PLAYER.animCurFrame) {
        return;
    }
    if (!partner) {
        s16 ox = 0, oy = 0;

        up = s_Raised;
        if (PartnerBody() && SameRoom(&g_CoopLink.partner)) {
            PartnerBodyOffset(&ox, &oy);
        }
        dx = ox;
        dy = oy;
    } else if (s_OwnBat) {
        s32 x = s_OwnX - g_Tilemap.scrollX.i.hi, y = s_OwnY - g_Tilemap.scrollY.i.hi + MAR_HANG_Y;

        up = Raise(x, y);
        if (up < 0) {
            up = 0;
        }
        dx = x - PLAYER.posX.i.hi;
        dy = y - up - PLAYER.posY.i.hi;
    }
    if (Far(dx) || Far(dy)) {
        dx = dy = 0;
    }
    if (!s_HangMade && !(s_HangMade = HangMake())) {
        return;
    }
    s_Drawn.on = true;
    s_Drawn.x = PLAYER.posX.val;
    s_Drawn.y = PLAYER.posY.val;
    s_Drawn.frame = PLAYER.animCurFrame;
    s_Drawn.z = PLAYER.zPriority;
    s_Drawn.sheet = NULL;
    PLAYER.posX.i.hi += dx;
    PLAYER.posY.i.hi += dy;
    if (up > HANG_LOOSE) {
        return; // on her feet, the bat beside her: her own pose
    }
    g_CoopHangs[partner]++;
    t = s_HangTime++ % HANG_LOOP;
    for (i = 0; t >= s_HangTimes[i][0]; i++) {
        t -= s_HangTimes[i][0];
    }
    i = s_HangTimes[i][1];
    PLAYER.animCurFrame = HANG_FIRST + i;
    PLAYER.zPriority++; // in front of the wings, in both games
    s_Drawn.sheet = HangSheet(i, &rec);
    s_Drawn.was = *s_Drawn.sheet;
    *s_Drawn.sheet = s_Hang[i];
}

void CarryHangEnd(void) {
    if (!s_Drawn.on) {
        return;
    }
    if (s_Drawn.sheet) {
        *s_Drawn.sheet = s_Drawn.was;
    }
    PLAYER.posX.val = s_Drawn.x;
    PLAYER.posY.val = s_Drawn.y;
    PLAYER.animCurFrame = s_Drawn.frame;
    PLAYER.zPriority = s_Drawn.z;
    s_Drawn.on = false;
}

// The bat's own code sets its speed and moves it inside UpdateGame, so the share comes off after.
static void SlowDown(void) {
    s32 dx, dy, x, y;

    if (!s_BatMoved || !InPlay()) {
        return;
    }
    dx = PLAYER.posX.val + g_Tilemap.scrollX.val - s_BatX;
    dy = PLAYER.posY.val + g_Tilemap.scrollY.val - s_BatY;
    if (dx < FIX(-16) || dx > FIX(16) || dy < FIX(-16) || dy > FIX(16)) {
        return; // a room change, not a flight
    }
    x = PLAYER.posX.i.hi;
    y = PLAYER.posY.i.hi;
    PLAYER.posX.val -= (dx >> 8) * (100 - BAT_SPEED_PCT) / 100 << 8;
    PLAYER.posY.val -= (dy >> 8) * (100 - BAT_SPEED_PCT) / 100 << 8;
    g_PlayerX += PLAYER.posX.i.hi - x;
    g_PlayerY += PLAYER.posY.i.hi - y;
}

void CarryAfter(void) {
    SlowDown();
    s_OwnBat = (g_Player.status & PLAYER_STATUS_BAT_FORM) != 0;
    s_OwnX = PLAYER.posX.i.hi + g_Tilemap.scrollX.i.hi;
    s_OwnY = PLAYER.posY.i.hi + g_Tilemap.scrollY.i.hi;
}

u8 CarryPresence(void) {
    u8 out = s_Carried ? FLIP_CARRIED : 0;

    if ((g_Player.vram_flag & 1) && PLAYER.posX.i.hi == s_LandX && PLAYER.posY.i.hi == s_LandY) {
        s_OnGround = MIN(s_OnGround + 1, LANDED_FRAMES);
    } else {
        s_OnGround = 0;
    }
    s_LandX = PLAYER.posX.i.hi;
    s_LandY = PLAYER.posY.i.hi;
    if ((g_CoopLink.rulesOff & RULE_BAT_CARRY) && CharacterLoaded() == CHAR_ALUCARD &&
        (g_Player.status & PLAYER_STATUS_BAT_FORM) && s_OnGround < LANDED_FRAMES) {
        out |= FLIP_BAT;
    }
    return out;
}
