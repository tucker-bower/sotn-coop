// Hand items for Richter and Maria (D105, D209, design/M12b): as Alucard's,
// □ uses what's in the first hand and ○ what's in the second.
//
// Richter's whip and Maria's owl are what □ does with nothing in the first hand (or a shield), and
// ↑+□ still throws their subweapon (Richter's: ↑+○, a castle rule, #37). In Alucard's
// equip menu they put any weapon, food or potion in a hand (a two-handed weapon fills both: no
// whip then), and that hand's button uses it:
// - a weapon works exactly as in Alucard's hands: its own overlay's code, sprites, hitboxes and
//   specials, timed by Alucard's own attack animation run on a virtual Alucard (see below);
// - potions heal as Alucard's do (Potion, High potion, Elixir, Manna prism: DRA's amounts),
//   and food heals by its value, at once. The other potions (resists, stats): not yet;
// - the Library Card takes them to the Library;
// - shields only add their DEF (the equipment totals do that); thrown items: not yet.
//
// The weapon overlays (0x8017A000, 0x8017D000) are loaded by the game when the menu closes;
// after a load (where the game skips them for Richter's player code) the module loads them.
//
// Palettes: a weapon's 24 palettes load over 0x110-0x13F, where Richter's and Maria's own are
// (Alucard has his elsewhere), and those two leave none of theirs empty. So the module puts theirs
// back each time weapon palettes load, and keeps the weapons' in VRAM's second bank. A weapon's
// entities use palette numbers of their own (OFFHAND_PALS), which lead there only in the weapons'
// own drawing pass (OffhandRenderEnd); in the game's pass they're the stage's. The game still adds each frame's palette to the entity's, as in Alucard's hands.
#define COOP_MODULE
#include <game.h>
#include <disk.h>
#include <sfx.h>
#include "coop_api.h"
#include "link.h"
#include "character.h"
#include "offhand.h"
#include "weapons.h"
#include "../characters/coop_attack.h"

// DRA (src/dra/menu.c, 5D5BC.c, 7879C.c)
bool LoadWeaponPrg(s32 equipIndex);
void InitWeapon(s32 itemSlot);
void GetEquipProperties(s32 handId, Equipment* res, s32 equipId);
void func_80118894(Entity* self);
Entity* CreateEntFactoryFromEntity(Entity* source, u32 factoryParams, s16 arg2);
void EntityFactory(Entity* self);
void PlayAnimation(s8* frameProps, AnimationFrame** frames);
void RenderEntities(void);
extern PfnEntityUpdate g_DraEntityTbl[]; // DRA's player entities (src/dra/7879C.c)
extern s8 D_800B0130[];              // Alucard's animation frame properties (src/dra/692E8.c)
extern AnimationFrame* D_800B01B8[]; // ...and his animations
int ReduceWeapon(s32 hand);
s32 GetStatusAilmentTimer(s32 statusAilment, s32 timer);
#define STATUS_AILMENT_POTION 4      // src/dra/dra.h: STATUS_AILMENT_UNK04
#define STATUS_AILMENT_HIGH_POTION 5 // STATUS_AILMENT_UNK05
#define WARP_TO_LIBRARY 6            // D_80097C98: what the Library Card's teleport sets (4 is RTOP)
void PlaySfx(s32 sfxId);
void DestroyEntity(Entity* entity);
extern Equipment g_EquipDefs[];
extern s32 g_EquippedWeaponIds[2];

#define WEAPON_PRG(hand) ((hand) ? 0x8017D000 : 0x8017A000)
#define WEAPON_ANIMSET(hand) ((SpriteParts**)(WEAPON_PRG(hand) + 0x40)) // every w0_/w1_ overlay
#define WEAPON_SIZE 0x3000
#define WBANK 0x17 // the weapon's sprites (stage sprite bank 0x17 is free; Richter uses 0x10-0x13, familiars 0x14, Maria 0x10-0x16)

static s8 s_Loading = -1; // the hand whose weapon is being loaded

#define PAL_WEAPONS 0x110 // a hand's 24 palettes from here (src/weapon/shared.h)
#define N_WEAPON_PAL 24  // include/weapon.h
#define N_PAL 48
#define OFFHAND_PALS 0x2D0 // the weapons' palette numbers, in the table's last 48
#define BANK_PAL_Y 0x1F0  // their rows in the second bank
static u16 s_Own[N_PAL * COLORS_PER_PAL]; // the player's palettes 0x110-0x13F, as loaded
static bool s_HaveOwn;
static u16 s_Bank[N_PAL * COLORS_PER_PAL]; // both hands' weapon palettes, as sent to the second bank
static u16 s_Ids[N_PAL];                    // g_ClutIds, while RenderEntities borrows them
static u8 s_PrevEngine; // g_GameEngineStep last frame

// In play as a character other than Alucard: the menu's weapon loads go over their own palettes
// (0x110-0x13F), which are put back after. Every one of them: Ultimate Richter's and the Marias'
// came out in a weapon's colours, in a box (#338), while only the co-op characters' were.
static bool PalettesKept(void) {
    return g_GameState == Game_Play && g_GameEngineStep == Engine_Normal && g_StageId != STAGE_ST0 &&
           CharacterLoaded() != CHAR_ALUCARD;
}

static bool InPlay(void) {
    // only the co-op characters' overlays run the weapons' entities (COOP_MARIA, COOP_RIC)
    return PalettesKept() && CHAR_COOP(CharacterLoaded());
}

// After a load the game leaves the weapon overlays out for Richter's player code (DRA's
// Play_WaitStagePrg: g_EquippedWeaponIds -1), and the menu loads none for an empty hand (0xFF).
// Its exit still calls through the right hand's table (func_8010A234: GetWeaponId) and both hands'
// InitWeapon (LoadWeaponPalette), and with no overlay there that table is whatever the memory last
// held: Maria's game jumped to 0x2F0F1F00 on unpausing (report 20261104-104320). So a hand with
// no overlay gets a table that does nothing until one loads.
static void NoWeapon(void) {}
static s32 NoWeaponId(void) { return 0; }
#define WEAPON_HDR_WORDS 16 // the Weapon table (include/weapon.h)
#define GET_WEAPON_ID 6     // its word

static void StubUnloaded(void) {
    s32 hand, k;
    u32* hdr;

    for (hand = 0; hand < 2; hand++) {
        if (g_EquippedWeaponIds[hand] != -1) {
            continue;
        }
        hdr = (u32*)WEAPON_PRG(hand);
        for (k = 0; k < WEAPON_HDR_WORDS; k++) {
            hdr[k] = (u32)(k == GET_WEAPON_ID ? (void*)NoWeaponId : (void*)NoWeapon);
        }
    }
}

static u8 Category(s32 hand) { return g_EquipDefs[g_Status.equipment[hand]].itemCategory; }

// Shields too (#214, Tucker 2026-11-19): held, the shield's own guard entity (its weapon overlay)
// stands in front of the player, and its hitbox blocks what can be blocked, as Alucard's does.
static bool IsWeapon(u8 category) {
    return category == ITEM_S_SWORD || category == ITEM_SWORD || category == ITEM_FIST ||
           category == ITEM_CLUB || category == ITEM_TWOHAND || category == ITEM_THROW_1 || category == ITEM_SHIELD;
}

// The weapon overlay of what's in that hand (0xFF: none, e.g. the empty hand).
static u8 WeaponOvl(s32 hand) { return g_EquipDefs[g_Status.equipment[hand]].weaponId; }

// The weapon in that hand is the one in its overlay slot.
static bool Loaded(s32 hand) { return WeaponOvl(hand) != 0xFF && g_EquippedWeaponIds[hand] == WeaponOvl(hand); }

static bool Holds(s32 hand);
static void HandButton(s32 hand);
static u32 s_ThrowTaken;  // the button (□ or ○) an ↑ throw began with (#37), until let go
static bool s_ThrowDrop;  // ...pressed during a hand's swing: dropped, as □ is
static bool s_SquareTaken; // □ went to the first hand: kept from their own code until let go

static u16* Pal(s32 pal) { return (u16*)g_Clut + pal * COLORS_PER_PAL; }

static void Upload(void) {
    RECT rect;

    rect.x = 0;
    rect.y = 0xF1; // palettes 0x110-0x13F (src/weapon/shared.h)
    rect.w = 0x100;
    rect.h = 3;
    LoadImage(&rect, (u_long*)Pal(PAL_WEAPONS));
}

static void UploadBank(void) {
    RECT rect;

    rect.x = 0;
    rect.y = BANK_PAL_Y | VRAM_BANK;
    rect.w = 0x100;
    rect.h = 3;
    LoadImage(&rect, (u_long*)s_Bank);
}

// The player's own palettes, once in play after a load.
static void KeepOwn(void) {
    s32 k;

    s_HaveOwn = true;
    Upload();
    UploadBank();
    for (k = 0; k < N_PAL * COLORS_PER_PAL; k++) {
        s_Own[k] = Pal(PAL_WEAPONS)[k];
    }
}

// While RenderEntities runs, a weapon's palette numbers lead to the second bank.
static void OwlsMoved(void);
static void OwlsBack(void);

// The weapons' entities draw in a pass of their own, with the palette table's last 48 entries
// leading to the second bank. In the game's pass those entries are the stage's own: some stages'
// enemies use them (the Bloody Zombie, 0x2D6), and they came out invisible or in a weapon's
// colours (issues 206, 164).
static u8 s_Weapon[STAGE_ENTITY_START]; // slots with a weapon's palette this frame, out of the game's pass
static u16 s_WeaponFrame[STAGE_ENTITY_START];

static bool OffhandPalette(const Entity* e) {
    return !(e->palette & PAL_UNK_FLAG) && e->palette >= OFFHAND_PALS && e->palette < OFFHAND_PALS + N_PAL;
}

void OffhandRenderStart(void) {
    s32 i;

    if (CharacterLoaded() == CHAR_ALUCARD) {
        return;
    }
    OwlsMoved();
    for (i = 0; i < STAGE_ENTITY_START; i++) {
        s_Weapon[i] = g_Entities[i].entityId && g_Entities[i].animCurFrame && OffhandPalette(&g_Entities[i]);
        if (s_Weapon[i]) {
            s_WeaponFrame[i] = g_Entities[i].animCurFrame;
            g_Entities[i].animCurFrame = 0;
        }
    }
}

void OffhandRenderEnd(void) {
    static u16 s_All[TOTAL_ENTITY_COUNT];
    s32 i, k, n = 0;

    if (CharacterLoaded() == CHAR_ALUCARD) {
        return;
    }
    OwlsBack();
    for (i = 0; i < STAGE_ENTITY_START; i++) {
        n += s_Weapon[i];
    }
    if (!n) {
        return;
    }
    for (i = 0; i < TOTAL_ENTITY_COUNT; i++) {
        s_All[i] = g_Entities[i].animCurFrame;
        g_Entities[i].animCurFrame = 0;
    }
    for (i = 0; i < STAGE_ENTITY_START; i++) {
        if (s_Weapon[i]) {
            g_Entities[i].animCurFrame = s_WeaponFrame[i];
        }
    }
    for (k = 0; k < N_PAL; k++) {
        s_Ids[k] = g_ClutIds[OFFHAND_PALS + k];
        g_ClutIds[OFFHAND_PALS + k] = CLUT_BANK | ((BANK_PAL_Y + k / 16) << 6) | (k % 16);
    }
    RenderEntities();
    for (k = 0; k < N_PAL; k++) {
        g_ClutIds[OFFHAND_PALS + k] = s_Ids[k];
    }
    for (i = 0; i < TOTAL_ENTITY_COUNT; i++) {
        g_Entities[i].animCurFrame = s_All[i];
    }
    for (i = 0; i < STAGE_ENTITY_START; i++) {
        if (s_Weapon[i]) {
            g_Entities[i].animCurFrame = s_WeaponFrame[i];
        }
    }
}

// Weapon palettes for that hand just loaded over the player's: they go to the second bank, and
// the player's come back. Then the three palette rows are sent to VRAM, as the weapon does.
static void FixPalettes(s32 hand) {
    u16* block = Pal(PAL_WEAPONS + hand * N_WEAPON_PAL);
    u16* own = s_Own + hand * N_WEAPON_PAL * COLORS_PER_PAL;
    s32 k;

    for (k = 0; k < N_WEAPON_PAL * COLORS_PER_PAL && block[k] == own[k]; k++) {
    }
    if (k == N_WEAPON_PAL * COLORS_PER_PAL) {
        return; // nothing loaded over them
    }
    WeaponKeepClut(hand, block); // all 24, for the partner to draw this weapon (weapons.c)
    for (k = 0; k < N_WEAPON_PAL * COLORS_PER_PAL; k++) {
        s_Bank[hand * N_WEAPON_PAL * COLORS_PER_PAL + k] = block[k];
    }
    for (k = 0; k < N_WEAPON_PAL * COLORS_PER_PAL; k++) {
        block[k] = own[k];
    }
    Upload();
    UploadBank();
}

bool OffhandLoading(void) { return s_Loading >= 0; }

// After a load, the game didn't load Richter's or Maria's weapons: the module does, one hand at
// a time, the way the menu does when it closes.
static void LoadWeapons(void) {
    s32 hand;

    if (s_Loading >= 0) {
        if (!g_IsUsingCd) {
            InitWeapon(s_Loading);
            FixPalettes(s_Loading);
            s_Loading = -1;
        }
        return;
    }
    for (hand = 0; hand < 2; hand++) {
        if (IsWeapon(Category(hand)) && WeaponOvl(hand) != 0xFF && !Loaded(hand) && !g_IsUsingCd &&
            g_LoadFile == CdFile_None && LoadWeaponPrg(hand)) {
            s_Loading = hand;
            return;
        }
    }
}

// Potions, with DRA's amounts (src/dra/7E4BC.c: GetStatusAilmentTimer adds the Bwaka knife's
// bonus), and food by its value (its ATK).
static void Use(s32 hand) {
    u32 id = g_Status.equipment[hand];
    s32 heal;

    switch (id) {
    case ITEM_POTION:
        heal = GetStatusAilmentTimer(STATUS_AILMENT_POTION, 50);
        break;
    case ITEM_HIGH_POTION:
        heal = GetStatusAilmentTimer(STATUS_AILMENT_HIGH_POTION, 100);
        break;
    case ITEM_ELIXIR:
        heal = g_Status.hpMax;
        break;
    case ITEM_UNCURSE:
        CharacterCureCurse();
        PlaySfx(SFX_HEALTH_PICKUP);
        ReduceWeapon(hand);
        return;
    case ITEM_ANTIVENOM:
        CharacterCurePoison();
        PlaySfx(SFX_HEALTH_PICKUP);
        ReduceWeapon(hand);
        return;
    case ITEM_MANNA_PRISM:
        g_Status.mp = g_Status.mpMax;
        PlaySfx(SFX_MAGIC_WEAPON_APPEAR_A);
        ReduceWeapon(hand);
        return;
    case ITEM_LIBRARY_CARD:
        // Alucard's card plays the teleport (src/dra/7E4BC.c, EntityTeleport), which ends by asking
        // for the Library (D_80097C98 6). That entity is Alucard's: for them, the warp at once (#197).
        D_80097C98 = WARP_TO_LIBRARY;
        PlaySfx(SFX_TRANSFORM);
        ReduceWeapon(hand);
        return;
    default:
        if (g_EquipDefs[id].itemCategory != ITEM_FOOD) {
            return;
        }
        heal = g_EquipDefs[id].attack;
    }
    g_Status.hp = g_Status.hp + heal < g_Status.hpMax ? g_Status.hp + heal : g_Status.hpMax;
    PlaySfx(SFX_HEALTH_PICKUP);
    ReduceWeapon(hand);
}

// --- D105: the weapon's own overlay, as for Alucard (design/M12b) ----------------------------
// ○ starts what Alucard's attack starts (src/dra/6E42C.c): the weapon's blueprint through DRA's
// factory, whose children (0xE0+ / 0xF0+) Richter's and Maria's entity loops send here. Alucard's
// attack animation runs on a virtual Alucard (s_Alu), advanced by DRA's PlayAnimation; while a
// weapon entity updates, PLAYER's animation is that one, so the overlay draws, times and hits as
// in Alucard's hands. Richter's or Maria's own body is untouched.
#define FACTORY_FIRST 8 // DRA's CreateEntFactoryFromEntity takes a free slot in 8-15
#define FACTORY_SLOTS 8
#define E_FACTORY 1     // the factory's entity id in every player entity loop (src/dra/7879C.c)
static Entity s_Alu;
static bool s_Swinging;
static bool s_Fist; // that swing is a fist weapon's: Alucard's own arm is the punch (issue 123)
static s8 s_Shield = -1; // the hand guarding with a shield, while its button is held (#214)
// #310: their swings ran their own time (about 60 frames for Richter, 16 for Maria, against his
// 28 with a Short Sword), and a press meanwhile went to their own attack: a whip or owl hit with
// every swing, 43 damage a second to his 30.
// Their animation's end isn't Alucard's timing, so a swing lasts at least SWING_MIN frames (his
// quickest second swing with a Short Sword is 28) and at most SWING_MAX.
#define SWING_MIN 28
#define SWING_MAX 40
static u8 s_SwingAge;
static u16 s_Unk46;
static bool s_Grounded; // the swing started on the ground

static s8 s_SheetHand;
static void LoadSheet(s32 hand);

u16 OffhandArmFrame(void) { return s_Swinging && s_Fist ? s_Alu.animCurFrame & 0x7FFF : 0; }

static void AluSwing(s32 hand) {
    u32 item = g_Status.equipment[hand];
    Equipment* eq = &g_EquipDefs[item];
    Entity* f;
    Entity* cur = g_CurrentEntity;

    f = CreateEntFactoryFromEntity(&PLAYER, FACTORY(eq->unk13 + ((hand + 1) << 12),
                                                    ((eq->unk14 & 0x7F) + (hand << 7))), item);
    if (!f) {
        return;
    }
    __builtin_memset(&s_Alu, 0, sizeof(s_Alu));
    s_Grounded = g_Player.vram_flag & 1;
    // As his (src/dra/6E42C.c): standing 0, crouching 2, in the air 4. Crouched, Richter and Maria
    // swung at standing height (issue 162).
    s_Alu.ext.player.anim = eq->playerAnim + (!s_Grounded ? 4 : g_pads[0].pressed & PAD_DOWN ? 2 : 0);
    s_Unk46 = eq->unk11 + 0x7FFF + 2;
    s_Swinging = true;
    if (s_SheetHand >= 0 && s_SheetHand != hand) {
        LoadSheet(hand); // one sheet's room: the swinging hand's
    }
    s_Fist = eq->itemCategory == ITEM_FIST;
    s_Shield = eq->itemCategory == ITEM_SHIELD ? hand : -1;
    s_SwingAge = 0;
    g_CurrentEntity = &s_Alu; // DRA advances Alucard's animation in the frame of the press too
    PlayAnimation(D_800B0130, D_800B01B8);
    // Their loops take entity 1 (E_FACTORY) as their own factory while its step is 0: DRA's
    // starts now, so it keeps DRA's update.
    g_CurrentEntity = f;
    EntityFactory(f);
    f->pfnUpdate = EntityFactory;
    g_CurrentEntity = cur;
    g_pads[0].tapped &= ~PAD_SQUARE;
    ReduceWeapon(hand);
}

static void AluAnimate(void) {
    Entity* cur = g_CurrentEntity;

    if (!s_Swinging) {
        return;
    }
    // As Alucard: on the ground, no walking or turning until the swing ends (his attack step)
    if (s_Grounded) {
        g_pads[0].pressed &= ~(PAD_LEFT | PAD_RIGHT);
        g_pads[0].tapped &= ~(PAD_LEFT | PAD_RIGHT);
    }
    g_pads[0].tapped &= ~PAD_SQUARE; // one attack at a time: no whip until the swing ends
    g_CurrentEntity = &s_Alu;
    PlayAnimation(D_800B0130, D_800B01B8);
    g_CurrentEntity = cur;
    if (s_Shield >= 0) { // a guard lasts while its button's held (the shield's entity leaves then too)
        if (!(g_pads[0].pressed & (s_Shield ? PAD_CIRCLE : PAD_SQUARE))) {
            s_Swinging = false;
            s_Shield = -1;
        }
    } else if (++s_SwingAge >= SWING_MAX || (s_Alu.poseTimer < 0 && s_SwingAge >= SWING_MIN)) {
        s_Swinging = false;
    }
}

// --- Maria: the weapon's tile sheet beside her guardians (D106, design/M12b) -------------------
// DRA loads a hand weapon's sheet at 0x240,0x100 (right hand) or 0x240,0x180 (left), over her
// guardians (D104), whose graphics are then put back. Before that, the sheet is copied to the
// 8MB, and the one ○ will swing goes back at 0x240,0x180, over her owl and doll. She can't select
// the doll in our port, but the owl is her attack (□): its graphics move to 0x1C0,0x180, a spot no
// stage uses (vram_survey.window_free), and her owls are drawn from there (issue 203).
#define SHEET_W 0x40 // 16-bit words: 256 4bpp pixels
#define SHEET_H 0x80
#define SHEET_Y(hand) ((hand) ? 0x180 : 0x100)
#define SHEET(hand) ((u_long*)(WEAPON_SHEET_ADDR + (hand) * SHEET_W * SHEET_H * 2))
static s8 s_SheetHand = -1; // the hand whose sheet is at 0x240,0x180 in Maria's game (Richter's: 0x240,0x100)
#define OWL_X 0x1C0 // her owl's copy: the left half of texture page 0x17's lower half
#define OWL_Y 0x180
#define OWL_W 0x20
#define ANIMSET_WPN_OWL 0x8011 // ANIMSET_OVL(17) (src/maria/maria.h)
#define OWL_TP 0x66        // her owl's unk5A (src/maria/pl_blueprints.c): 0x240,0x180
#define OWL_TP_MOVED 0x5E  // ...for 0x1C0,0x180 (pl_subweapons.c's calc_tpage)

void OffhandKeepSheet(s32 hand) {
    RECT r;

    r.x = 0x240;
    r.y = SHEET_Y(hand);
    r.w = SHEET_W;
    r.h = SHEET_H;
    DrawSync(0);
    StoreImage(&r, SHEET(hand));
    DrawSync(0);
}

// Her guardians' upload (MARIA_Load) is queued and runs over the next frames: the weapon's sheet
// goes in after it.
#define SHEET_DELAY 8
static s8 s_PlaceIn;

void OffhandPlaceSheet(void) { s_PlaceIn = SHEET_DELAY; }

// There's room for one hand's sheet: the first hand's with a weapon after a load, then the hand
// that swings (AluSwing), copied in from the 8MB.
static void LoadSheet(s32 hand) {
    RECT r;

    r.x = 0x240;
    r.y = SHEET_Y(CHAR_IS_MARIA(CharacterLoaded()));
    r.w = SHEET_W;
    r.h = SHEET_H;
    LoadImage(&r, SHEET(hand));
    s_SheetHand = hand;
}

static void PlaceSheet(void) {
    RECT r;
    s32 hand;

    for (hand = 0; hand < 2 && !(IsWeapon(Category(hand)) && Loaded(hand)); hand++) {
    }
    if (hand == 2) {
        s_SheetHand = -1;
        return;
    }
    if (CHAR_IS_MARIA(CharacterLoaded())) {
        r.x = 0x240;
        r.y = SHEET_Y(1);
        r.w = OWL_W;
        r.h = SHEET_H;
        DrawSync(0);
        MoveImage(&r, OWL_X, OWL_Y); // her owl, just put back by her guardians' upload
        DrawSync(0);
    }
    LoadSheet(hand);
}

// --- Richter: his graphics in the left hand's sheet area (issue 195) --------------------------
// His whip's links and several of his effects draw from 0x240,0x180 (tpage 0x66/0x67, his
// F_GAME2), where DRA loads the left hand's item: any item there (food, a shield) garbled them.
// They're kept as his load leaves them and put back after each left-hand load; the ○ hand's sheet
// goes to the right hand's area (0x240,0x100), which he doesn't use (PlaceSheet).
#define RIC_LEFT_SAVE 0x80708000 // 16 KB of the 8MB, after the weapon sheets (WEAPON_SHEET_ADDR)
static bool s_RicKept;

void OffhandRicKeep(void) {
    RECT r;

    r.x = 0x240;
    r.y = SHEET_Y(1);
    r.w = SHEET_W;
    r.h = SHEET_H;
    DrawSync(0);
    StoreImage(&r, (u_long*)RIC_LEFT_SAVE);
    DrawSync(0);
    s_RicKept = true;
}

void OffhandRicRestore(void) {
    RECT r;

    if (!s_RicKept) {
        return;
    }
    r.x = 0x240;
    r.y = SHEET_Y(1);
    r.w = SHEET_W;
    r.h = SHEET_H;
    DrawSync(0);
    LoadImage(&r, (u_long*)RIC_LEFT_SAVE);
    DrawSync(0);
}

// While RenderEntities runs, her owls (her attack) are drawn from their copy (OffhandRenderStart).
static s16 s_OwlSlots[STAGE_ENTITY_START];
static s32 s_OwlCount;

static void OwlsMoved(void) {
    s32 i;

    s_OwlCount = 0;
    if (s_SheetHand < 0 || !CHAR_IS_MARIA(CharacterLoaded())) {
        return;
    }
    for (i = 1; i < STAGE_ENTITY_START; i++) {
        if (g_Entities[i].entityId && (u16)g_Entities[i].animSet == ANIMSET_WPN_OWL &&
            g_Entities[i].unk5A == OWL_TP) {
            g_Entities[i].unk5A = OWL_TP_MOVED;
            s_OwlSlots[s_OwlCount++] = i;
        }
    }
}

static void OwlsBack(void) {
    while (s_OwlCount) {
        g_Entities[s_OwlSlots[--s_OwlCount]].unk5A = OWL_TP;
    }
}

// Each weapon entity's bank, palette and hand before they're changed below: the partner draws
// its sprites as Alucard's (weapons.c).
typedef struct {
    u8 set, hand;
    u16 palette;
} Original;
static Original s_Original[STAGE_ENTITY_START];

// An entity the weapon's entities made (CreateEntityFromEntity) inherits the bank without passing
// through here: its hand is in its id (0xE0+ / 0xF0+), its bank the first, its palette the swing's.
bool OffhandOriginal(Entity* e, s32* set, u16* palette, s32* hand) {
    s32 i = e - g_Entities;
    const Original* o = &s_Original[i];

    if (i < 0 || i >= STAGE_ENTITY_START || (u16)e->animSet != ANIMSET_OVL(WBANK) || e->entityId < 0xE0) {
        return false;
    }
    *hand = e->entityId >= 0xF0;
    *set = o->set && o->hand == *hand ? o->set : 0x10 + *hand * 2;
    *palette = o->set && o->hand == *hand ? o->palette : e->palette;
    if (*palette >= OFFHAND_PALS && *palette < OFFHAND_PALS + N_PAL) {
        *palette += PAL_WEAPONS - OFFHAND_PALS; // the partner's game has them where they loaded
    }
    return true;
}

void CoopWeaponEntity(Entity* self) {
    s32 hand = self->entityId >= 0xF0;
    PfnEntityUpdate fn;
    u16 id = self->entityId;

    // As DRA's loop (src/dra/7879C.c): these ids are DRA's own entities, the rest the weapon's
    if (id == 0xEF || id == 0xFF || id == 0xED || id == 0xFD) {
        fn = g_DraEntityTbl[E_FACTORY];
    } else if (id == 0xEE || id == 0xFE) {
        fn = g_DraEntityTbl[15];
    } else {
        fn = ((PfnEntityUpdate*)WEAPON_PRG(hand))[id - (hand ? 0xF0 : 0xE0)];
    }
    SpriteParts** banks = (SpriteParts**)g_api.o.spriteBanks;
    SpriteParts* own[4];
    u16 before[FACTORY_SLOTS];
    u8 anim = PLAYER.ext.player.anim;
    u16 pose = PLAYER.pose;
    s16 timer = PLAYER.poseTimer;
    u16 unk46 = g_Player.unk46;
    u16 drawFlags = PLAYER.drawFlags;
    s16 scaleY = PLAYER.scaleY;
    s32 i, set;

    if (g_Status.D_80097BF8 & 1) {
        g_Player.status |= PLAYER_STATUS_POISON; // for the weapon's attack (GetEquipProperties)
    }
    for (i = 0; i < 4; i++) {
        own[i] = banks[0x10 + i];
    }
    for (i = 0; i < FACTORY_SLOTS; i++) {
        before[i] = g_Entities[FACTORY_FIRST + i].entityId;
    }
    if (s_Swinging) {
        PLAYER.ext.player.anim = s_Alu.ext.player.anim;
        PLAYER.pose = s_Alu.pose;
        PLAYER.poseTimer = s_Alu.poseTimer;
        g_Player.unk46 = s_Unk46;
        PLAYER.drawFlags = 0; // the overlay copies these: Alucard's, not Richter's or Maria's
        PLAYER.scaleY = 0x100;
    } else {
        g_Player.unk46 = 0; // the swing is over: the weapon's entities end themselves
    }
    fn(self);
    // Factories the weapon's entities start (DRA's CreateEntFactoryFromEntity: slots 8-15) are
    // DRA's: their loops would run them as their own (entity 1, step 0) with their blueprints, so
    // DRA's starts now (the katanas' slashes, the brands' trails, the Heaven Sword...).
    for (i = 0; i < FACTORY_SLOTS; i++) {
        Entity* f = &g_Entities[FACTORY_FIRST + i];
        if (f->entityId == E_FACTORY && before[i] != E_FACTORY && f->step == 0) {
            g_CurrentEntity = f;
            EntityFactory(f);
            f->pfnUpdate = EntityFactory;
        }
    }
    g_CurrentEntity = self;
    set = self->animSet & 0x7FFF;
    if (self->entityId && (self->animSet & ANIMSET_OVL_FLAG) && set >= 0x10 && set < 0x14) {
        banks[WBANK] = banks[set]; // the overlay put its sprites in a body bank: ours instead
        self->animSet = ANIMSET_OVL(WBANK);
        s_Original[self - g_Entities].set = set;
        s_Original[self - g_Entities].hand = hand;
        s_Original[self - g_Entities].palette = self->palette;
    }
    if (self->entityId && CHAR_IS_MARIA(CharacterLoaded()) && hand == s_SheetHand) {
        self->unk5A = 0x66; // the left hand's tpage: where her copy of the sheet is
    } else if (self->entityId && !CHAR_IS_MARIA(CharacterLoaded()) && hand == 1 && s_SheetHand == 1) {
        self->unk5A = 0x64; // Richter: the right hand's tpage, where the left hand's sheet went
    }
    if (self->entityId && !(self->palette & PAL_UNK_FLAG) && self->palette >= PAL_WEAPONS &&
        self->palette < PAL_WEAPONS + N_PAL) {
        s_Original[self - g_Entities].palette = self->palette;
        self->palette += OFFHAND_PALS - PAL_WEAPONS; // the player's own palettes are at the old number
    }
    for (i = 0; i < 4; i++) {
        banks[0x10 + i] = own[i];
    }
    PLAYER.ext.player.anim = anim;
    PLAYER.pose = pose;
    PLAYER.poseTimer = timer;
    g_Player.unk46 = unk46;
    PLAYER.drawFlags = drawFlags;
    PLAYER.scaleY = scaleY;
}

// Once per frame, before UpdateGame (the pads are this frame's).
void OffhandUpdate(void) {
    bool circle;

    if (g_GameState == Game_NowLoading) {
        s_HaveOwn = false;
    }
    if (g_GameState == Game_Play && CharacterLoaded() != CHAR_ALUCARD) {
        StubUnloaded();
    }
    if (!PalettesKept()) {
        s_PrevEngine = g_GameEngineStep;
        return;
    }
    if (!s_HaveOwn) {
        KeepOwn();
    }
    if (s_PrevEngine != Engine_Normal) { // the menu just closed: it loads the hands' weapons
        FixPalettes(0);
        FixPalettes(1);
    }
    // The menu's second framebuffer (384x240 at 128,256: src/dra/42398.c SetMenuDisplayBuffer) covers
    // her owl's copy (OWL_X, OWL_Y). A close that loads no weapon (a hand emptied, nothing changed)
    // left her owls drawn from the menu's pixels, unseen (report 20261208-215014): her guardians'
    // upload puts the owl back home, and PlaceSheet copies it again, as after a weapon load.
    if (s_PrevEngine == Engine_Menu && g_GameEngineStep == Engine_Normal && s_SheetHand >= 0 &&
        CHAR_IS_MARIA(CharacterLoaded()) && g_LoadFile == CdFile_None) {
        (*(void (**)(void))MAR_GUARDIANS_HOOK)();
        OffhandPlaceSheet();
    }
    s_PrevEngine = g_GameEngineStep;
    if (!InPlay()) {
        return;
    }
    LoadWeapons();
    AluAnimate();
    if (s_PlaceIn && !--s_PlaceIn) {
        PlaceSheet();
    }
    if (RULE_OFF(RULE_NO_OFFHAND)) {
        return;
    }
    // □ with something in the first hand is that, not the whip or the owl (↑+□: the subweapon
    // still). Their code finds a press in the held buttons (pressed, not tapped: src/ric/pl_main.c),
    // so □ is taken out of them until it's let go, and out of what the partner's copy of us plays.
    if (s_SquareTaken && !(g_pads[0].pressed & PAD_SQUARE)) {
        s_SquareTaken = false;
    }
    if (!s_SquareTaken && s_Swinging && s_Shield != 0 && (g_pads[0].pressed & PAD_SQUARE) && Holds(0)) {
        s_SquareTaken = true; // a press during the swing: dropped, as Alucard's is, not their own attack
    }
    circle = CharacterLoaded() == CHAR_RICHTER && !RULE_OFF(RULE_NO_SUBWPN_CIRCLE);
    // Richter's sub-weapons on ↑+○ (#37, a castle rule): his code throws. ↑+□ does too while the
    // first hand holds something □ uses, not the whip, so his code gets it as ○.
    if (s_ThrowTaken && !(g_pads[0].pressed & s_ThrowTaken)) {
        s_ThrowTaken = 0;
    }
    if (circle && g_Status.subWeapon && (g_pads[0].pressed & PAD_UP) && !s_SquareTaken) {
        if ((g_pads[0].tapped & PAD_SQUARE) && Holds(0)) {
            s_ThrowTaken = PAD_SQUARE;
            s_ThrowDrop = false;
        } else if (g_pads[0].tapped & PAD_CIRCLE) {
            s_ThrowTaken = PAD_CIRCLE;
            s_ThrowDrop = s_Swinging;
        }
    }
    if (s_ThrowTaken == PAD_SQUARE) {
        g_pads[0].pressed = (g_pads[0].pressed & ~PAD_SQUARE) | PAD_CIRCLE;
        g_pads[0].tapped &= ~PAD_SQUARE;
        g_CoopLink.selfPad = (g_CoopLink.selfPad & ~PAD_SQUARE) | PAD_CIRCLE;
    } else if (s_ThrowTaken && s_ThrowDrop) {
        g_pads[0].pressed &= ~PAD_CIRCLE;
        g_CoopLink.selfPad &= ~PAD_CIRCLE;
    }
    if (!s_SquareTaken && (g_pads[0].tapped & PAD_SQUARE) &&
        (circle || !(g_pads[0].pressed & PAD_UP)) && Holds(0)) {
        s_SquareTaken = true;
        HandButton(0);
    }
    if (s_SquareTaken) {
        g_pads[0].pressed &= ~PAD_SQUARE;
        g_pads[0].tapped &= ~PAD_SQUARE;
        g_CoopLink.selfPad &= ~PAD_SQUARE;
    }
    if ((g_pads[0].tapped & PAD_CIRCLE) && !s_ThrowTaken) {
        HandButton(1);
    }
}

// What a hand holds that its button uses: a weapon, the Library Card, food, a potion.
static bool Holds(s32 hand) {
    u8 c = Category(hand);

    return g_Status.equipment[hand] == ITEM_LIBRARY_CARD || (IsWeapon(c) && WeaponOvl(hand) != 0xFF) ||
           c == ITEM_FOOD || (c == ITEM_MEDICINE && WeaponOvl(hand) == 0xFF);
}

// The hand holds something used, not swung (a cursed player can still use it: character.c).
bool OffhandUsesItem(s32 hand) {
    u8 c = Category(hand);

    return g_Status.equipment[hand] == ITEM_LIBRARY_CARD || c == ITEM_FOOD || (c == ITEM_MEDICINE && WeaponOvl(hand) == 0xFF);
}

// That hand's button. g_Player.unk46: an attack of their own is under way, and the hand waits for
// it as a whip does; one swing at a time.
static void HandButton(s32 hand) {
    if (s_Swinging || g_Player.unk46 || !Holds(hand)) {
        return;
    }
    if (IsWeapon(Category(hand))) {
        if (Loaded(hand) && s_Loading < 0) {
            AluSwing(hand);
        }
        return;
    }
    Use(hand);
}

// The status page's ATK for Richter and Maria (#204). DRA's make_att gives each hand Alucard's
// attack with what's in it, drawn beside □ and ○. The □ line is the first hand's, or with nothing
// there their own attack as it hits (coop_ric.c CoopRicAttack, coop_maria.c CoopMarAttack); the ○
// line the second hand's. Display only: a weapon's hit takes CalcAttack itself
// (GetEquipProperties). The equip menu's preview runs make_all with the item tried on, so its
// numbers and arrows follow.
void make_att(void);                                  // DRA (src/dra/menu.c)
#define MOVE_ON(relic) (RULE_OFF(OPT_NO_RELIC_MOVES) || (g_Status.relics[relic] & RELIC_FLAG_ACTIVE))

static s32 SquareAttack(u32 character) {
    bool richter = character == CHAR_RICHTER;
    s32 attack = richter ? WHIP_ATTACK : OWL_ATTACK;

    if (RULE_OFF(OPT_NO_ALUCARD_STATS)) {
        return attack; // their own game's
    }
    attack = attack * (richter ? WHIP_BASE_PCT : BASIC_BASE_PCT) / 100 +
             g_Status.statsTotal[STAT_STR] * (richter ? WHIP_STR_PCT : BASIC_STR_PCT) / 100;
    if (MOVE_ON(RELIC_FIRE_OF_BAT)) {
        attack = attack * (richter ? FIRE_WHIP_PCT : FIRE_PCT) / 100;
    }
    if (MOVE_ON(RELIC_FORCE_OF_ECHO)) {
        attack = attack * (richter ? ECHO_WHIP_PCT : ECHO_PCT) / 100;
    }
    return attack;
}

// A hand's line: Alucard's attack with its weapon (make_att's), or 0 for what doesn't hit.
static s32 HandAttack(s32 hand) {
    return IsWeapon(Category(hand)) && WeaponOvl(hand) != 0xFF ? g_Status.attackHands[hand] : 0;
}

// The Axe Lord Armor (#478): with it on, the menu's close loads its weapon (0xD8) in both hands
// and asks the first hand's (func_8010A234: GetWeaponId) whether to turn the player into an Axe
// Armor, Alucard's sprite and code: Richter became one that couldn't move, and the Marias scrambled
// the screen. make_all runs just before that question; for anyone but Alucard the armor's weapon
// answers "none", and the armor is only armor.
#define AXE_LORD_EQUIP 0xD8 // the armor's stand-in weapon (src/dra/menu.c LoadWeaponPrg)
static void NoAxeArmor(u32 character) {
    if (character != CHAR_ALUCARD && g_Status.wornEquipment[ARMOR_SLOT - HEAD_SLOT] == ITEM_AXE_LORD_ARMOR &&
        g_EquippedWeaponIds[0] == g_EquipDefs[AXE_LORD_EQUIP].weaponId) {
        ((u32*)WEAPON_PRG(0))[GET_WEAPON_ID] = (u32)NoWeaponId;
    }
}

void MakeAttHook(void) {
    u32 character = CharacterLoaded();
    bool hands;

    make_att();
    NoAxeArmor(character);
    if (!CHAR_COOP(character)) {
        return;
    }
    hands = !RULE_OFF(RULE_NO_OFFHAND);
    g_Status.attackHands[0] = hands && Holds(0) ? HandAttack(0) : SquareAttack(character);
    g_Status.attackHands[1] = hands ? HandAttack(1) : 0;
}
