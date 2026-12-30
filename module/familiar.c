// M13 step 4: the partner's familiar on this screen (design/M13-partner-player.md). The familiar
// runs in the partner's own game (its overlay is one per game, at 0x80170000): its sprites and
// primitives come with presence (sprites.c's capture), and this game draws them beside the
// partner's body, from a copy of its overlay's frame table and its graphics in VRAM's second bank
// (the weapons' way: weapons.c). Each game copies its familiar when it loads; the host sends it.
#define COOP_MODULE
#include <game.h>
#include "link.h"
#include "partner.h"
#include "familiar.h"
#include "character.h"

void RenderEntities(void);   // DRA
void RenderPrimitives(void); // DRA

#define FAMILIAR_PRG 0x80170000
#define FAM_BANK 0x14  // the familiars' sprite bank (ANIMSET_OVL(0x14))
#define FAM_FRAMES 256 // frames in its table, at most
#define SHEET_X 0x2C0  // where DRA loads its graphics (src/dra/cd.c: LoadTPage)
#define SHEET_Y 0x100
#define PAL_FIRST 0x140
#define N_PAL (FAMILIAR_CLUT_SIZE / 32)
#define COPY_DELAY 30 // frames after it loads: its init uploads its palettes

static CoopFamiliar* Self(void) { return (CoopFamiliar*)FAMILIAR_SELF_ADDR; }
static const CoopFamiliar* Partner(s32 k) {
    return (const CoopFamiliar*)(k ? FAMILIAR_MORE_ADDR(k) : FAMILIAR_PARTNER_ADDR);
}

static s32 s_Have = -1; // g_ServantLoaded when this game's copy was made
static s16 s_CopyIn;

// The sheet out of the first bank (store), or into `bank`.
static void SheetAt(u16* dst, bool store, s16 x, u32 bank) {
    RECT r;

    r.x = x;
    r.y = SHEET_Y | (store ? 0 : VRAM_BANK_OF(bank));
    r.w = 0x40;
    r.h = 0x80;
    DrawSync(0);
    store ? StoreImage(&r, (u_long*)dst) : LoadImage(&r, (u_long*)dst);
    r.y = (SHEET_Y + 0x80) | (store ? 0 : VRAM_BANK_OF(bank));
    r.w = 0x20;
    DrawSync(0);
    store ? StoreImage(&r, (u_long*)(dst + 0x40 * 0x80)) : LoadImage(&r, (u_long*)(dst + 0x40 * 0x80));
    DrawSync(0);
}

static void Sheet(u16* dst, bool store, u32 bank) { SheetAt(dst, store, SHEET_X, bank); }

// Co-op Maria keeps her HUD set (0x2C0,0x100), turtle (0x2E0,0x100) and cat (0x2C0,0x180) in the
// familiar's texture page, and her init puts the HUD set back at every stage: her familiar came out
// garbled, or her guardians did (issue 208). Co-op Richter's HUD set is there too (DRA draws his HUD
// from tpage 0x1B), and any familiar card scrambled his HUD (#454). The first bank has no other
// free page, so in their games the familiar's graphics go to page 0x100,0x100 of the second bank
// (nothing uses it there: the partner's graphics are at 0x200 and up, its sprite slots in page
// 0,0x100) and are drawn from there.
#define OWN_X 0x100
#define FAM_PAGE 0x1B // (0x2C0, 0x100): texture page numbers, as a tpage's low 5 bits
#define OWN_PAGE 0x14 // (0x100, 0x100)
#define OWN_SHIFT ((OWN_PAGE - FAM_PAGE) * 4) // to an entity's unk5A (its parts' tpage << 2)
#define IS_FAMILIAR(e) ((e)->entityId >= 0xD0 && (e)->entityId < 0xE0)
static bool s_InBank; // this game's familiar draws from the second bank

// Co-op Maria's and Co-op Richter's games: their HUD set is in the familiar's page.
bool FamiliarInBank(void) { return CharacterLoaded() == CHAR_MARIA || CharacterLoaded() == CHAR_RICHTER; }

void FamiliarToBank(void) {
    s_InBank = FamiliarInBank();
    if (s_InBank) {
        Sheet(Self()->sheet, true, 0);
        SheetAt(Self()->sheet, false, OWN_X, 1);
    }
}

// Her Cardinal's wings draw from the familiars' sprite bank (ANIMSET_WPN_CARDINAL, src/maria/maria.h):
// with a familiar out they were its frames, so nothing showed (#510). The bank stays hers; the
// familiar's table goes in only for its own pass (FamiliarDrawOwn) and the partner's copy.
#define PLAYER_PRG 0x8013C000 // where her program and its tables are
static u32 s_HerBank, s_FamBank;
static u32 s_FamBankOf; // g_ServantLoaded when s_FamBank was taken (the sword sets none)

static bool KeepsBank(void) {
    return CharacterLoaded() == CHAR_MARIA && g_StageId != STAGE_ST0 && g_GameState == Game_Play;
}

static void KeepHerBank(void) {
    u32* bank = &((u32*)g_api.o.spriteBanks)[FAM_BANK];

    if (!KeepsBank()) {
        return;
    }
    if (*bank >= PLAYER_PRG && *bank < FAMILIAR_PRG) {
        s_HerBank = *bank;
    } else if (*bank >= FAMILIAR_PRG && *bank < FAMILIAR_PRG + FAMILIAR_OVL_SIZE && s_HerBank) {
        s_FamBank = *bank;
        s_FamBankOf = g_ServantLoaded;
        *bank = s_HerBank;
    }
}

static u32 FamiliarBank(void) {
    if (KeepsBank() && s_FamBank && s_FamBankOf == g_ServantLoaded) {
        return s_FamBank;
    }
    return ((u32*)g_api.o.spriteBanks)[FAM_BANK];
}

static u8 s_Own[STAGE_ENTITY_START]; // the familiar's slots this frame, out of the game's pass
static u16 s_OwnFrames[STAGE_ENTITY_START];

void FamiliarHideOwn(void) {
    s32 i;

    KeepHerBank();
    for (i = 0; i < STAGE_ENTITY_START; i++) {
        s_Own[i] = s_InBank && FamiliarInBank() && IS_FAMILIAR(&g_Entities[i]) &&
                   g_Entities[i].animSet && g_Entities[i].animCurFrame;
        if (s_Own[i]) {
            s_OwnFrames[i] = g_Entities[i].animCurFrame;
            g_Entities[i].animCurFrame = 0;
        }
    }
}

void FamiliarDrawOwn(void) {
    static u16 s_All[256];
    u32 gt4 = g_GpuUsage.gt4, gt3 = g_GpuUsage.gt3;
    u32 *banks = (u32*)g_api.o.spriteBanks, saved;
    s32 i, n = 0;

    for (i = 0; i < STAGE_ENTITY_START; i++) {
        n += s_Own[i];
    }
    if (!n) {
        return;
    }
    for (i = 0; i < 256; i++) {
        s_All[i] = g_Entities[i].animCurFrame;
        g_Entities[i].animCurFrame = 0;
    }
    for (i = 0; i < STAGE_ENTITY_START; i++) {
        if (s_Own[i]) {
            g_Entities[i].animCurFrame = s_OwnFrames[i];
            g_Entities[i].unk5A += OWN_SHIFT;
        }
    }
    saved = banks[FAM_BANK];
    banks[FAM_BANK] = FamiliarBank();
    RenderEntities();
    banks[FAM_BANK] = saved;
    for (; gt4 < g_GpuUsage.gt4; gt4++) {
        if ((g_CurrentBuffer->polyGT4[gt4].tpage & 0x1F) == OWN_PAGE) {
            g_CurrentBuffer->polyGT4[gt4].tpage |= TPAGE_BANK;
        }
    }
    for (; gt3 < g_GpuUsage.gt3; gt3++) {
        if ((g_CurrentBuffer->polyGT3[gt3].tpage & 0x1F) == OWN_PAGE) {
            g_CurrentBuffer->polyGT3[gt3].tpage |= TPAGE_BANK;
        }
    }
    for (i = 0; i < 256; i++) {
        g_Entities[i].animCurFrame = s_All[i];
    }
    for (i = 0; i < STAGE_ENTITY_START; i++) {
        if (s_Own[i]) {
            g_Entities[i].animCurFrame = s_OwnFrames[i];
            g_Entities[i].unk5A -= OWN_SHIFT;
        }
    }
}

// Its primitives (the sword familiar is only primitives): each of its entities' chain, from
// FamiliarOwnPrims to FamiliarOwnPrimsBack (after the partner's copy of them was taken).
#define OWN_PRIMS 64
static s16 s_OwnPrims[OWN_PRIMS];
static s32 s_OwnPrimCount;

void FamiliarOwnPrims(void) {
    Primitive* p;
    s32 i;

    s_OwnPrimCount = 0;
    if (!s_InBank || !FamiliarInBank()) {
        return;
    }
    for (i = 0; i < STAGE_ENTITY_START; i++) {
        if (!IS_FAMILIAR(&g_Entities[i]) || !(g_Entities[i].flags & FLAG_HAS_PRIMS)) {
            continue;
        }
        for (p = &g_PrimBuf[g_Entities[i].primIndex]; p && s_OwnPrimCount < OWN_PRIMS; p = p->next) {
            if ((p->type == PRIM_GT4 || p->type == PRIM_GT3) && (p->tpage & 0x1F) == FAM_PAGE &&
                !(p->tpage & TPAGE_BANK)) {
                p->tpage = (p->tpage & ~0x1F) | OWN_PAGE | TPAGE_BANK;
                s_OwnPrims[s_OwnPrimCount++] = p - g_PrimBuf;
            }
        }
    }
}

void FamiliarOwnPrimsBack(void) {
    Primitive* p;

    while (s_OwnPrimCount) {
        p = &g_PrimBuf[s_OwnPrims[--s_OwnPrimCount]];
        p->tpage = (p->tpage & ~(0x1F | TPAGE_BANK)) | FAM_PAGE;
    }
}

// This game's: once per frame. A copy a little after a familiar loads (or none, when it goes).
void FamiliarUpdate(void) {
    CoopFamiliar* f = Self();

    if (g_GameState != Game_Play || g_IsUsingCd) {
        return;
    }
    if ((s32)g_ServantLoaded != s_Have) {
        s_Have = g_ServantLoaded;
        s_CopyIn = COPY_DELAY;
    }
    if (!s_CopyIn || --s_CopyIn) {
        return;
    }
    f->servant = s_Have;
    if (s_Have) {
        __builtin_memcpy(f->ovl, (const void*)FAMILIAR_PRG, FAMILIAR_OVL_SIZE);
        if (!s_InBank) { // in Co-op Maria's and Richter's games it was taken as it loaded (FamiliarToBank)
            Sheet(f->sheet, true, 0);
        }
        __builtin_memcpy(f->clut, (u16*)g_Clut + PAL_FIRST * COLORS_PER_PAL, FAMILIAR_CLUT_SIZE);
        f->bank = FamiliarBank();
    }
    f->magic = FAMILIAR_MAGIC;
    f->seq++;
}

// --- the partners' (M17: each from its body's bank) ---------------------------------------------
static u32 s_Seen[COOP_PARTNERS];  // partner k's copy in its bank (its seq + 1; 0: none)
static u32 s_Table[COOP_PARTNERS][FAM_FRAMES]; // its frame table, rebased onto the copy

void FamiliarReload(s32 k) { s_Seen[k] = 0; }

static bool Ready(s32 p) {
    const CoopFamiliar* f = Partner(p);
    const u32* table;
    u32 i, v, delta = (u32)f->ovl - FAMILIAR_PRG;
    RECT r;

    if (f->magic != FAMILIAR_MAGIC || !f->servant) {
        return false;
    }
    if (s_Seen[p] == f->seq + 1) {
        return true;
    }
    // its frame table (the sword has none: it's primitives, and its bank is someone else's)
    table = (const u32*)(f->bank + delta);
    for (i = 0; i < FAM_FRAMES; i++) {
        v = f->bank >= FAMILIAR_PRG && (u32)&table[i] < (u32)f->ovl + FAMILIAR_OVL_SIZE ? table[i] : 0;
        s_Table[p][i] = v >= FAMILIAR_PRG && v < FAMILIAR_PRG + FAMILIAR_OVL_SIZE ? v + delta : 0;
    }
    Sheet((u16*)f->sheet, false, p + 1);
    for (i = 0; i < N_PAL; i++) {
        u16 clut = g_ClutIds[PAL_FIRST + i];
        r.x = (clut & 0x3F) * 16;
        r.y = ((clut >> 6) & 0x1FF) | VRAM_BANK_OF(p + 1);
        r.w = 16;
        r.h = 1;
        LoadImage(&r, (u_long*)(f->clut + i * COLORS_PER_PAL));
        DrawSync(0);
    }
    s_Seen[p] = f->seq + 1;
    return true;
}

u32 g_CoopFamiliarDrawn[COOP_PARTNERS]; // each partner's sprites and primitives drawn last frame (tests read it: coop.map)

// Its primitives (the sword's): replayed in a pool of this game's own (as sprites.c's, allocated
// once per stage), drawn in a pass of their own from the second bank, hidden from the game's.
#define FAM_PRIMS 16
#define FAM_MARK 0xC6 // the pool's mark in each one's p3 (sprites.c's way)
static s16 s_Pool = -1;

static bool PoolIntact(void) {
    Primitive* p;
    s32 k;

    if (s_Pool < 0) {
        return false;
    }
    for (k = 0, p = &g_PrimBuf[s_Pool]; k < FAM_PRIMS; k++, p = p->next) {
        if (!p || p->type == PRIM_NONE || p->p3 != FAM_MARK) {
            return false;
        }
    }
    return true;
}

static s32 DrawPrims(s32 who, s16 dx, s16 dy) {
    static u8 s_Shown[MAX_PRIM_COUNT];
    u32 gt4 = g_GpuUsage.gt4, gt3 = g_GpuUsage.gt3;
    Primitive* p;
    s32 i, k, n = 0;

    if (!PoolIntact()) {
        s_Pool = g_api.AllocPrimitives(PRIM_GT4, FAM_PRIMS);
        if (s_Pool < 0) {
            return 0;
        }
    }
    p = &g_PrimBuf[s_Pool];
    for (k = 0; k < (s32)PARTNER_PRIM_COUNT(who) && k < COOP_PRIMS && p; k++) {
        const u8* q = PARTNER_PRIMS(who)[k];
        if (q[PRIM_TAG] != FAMILIAR_TAG || q[3] == PRIM_NONE) {
            continue;
        }
        {
            Primitive* next = p->next;
            __builtin_memcpy((u8*)p + 4, q, COOP_PRIM_SIZE);
            p->next = next;
        }
        for (i = 0; i < 4; i++) {
            s16* xy = (s16*)((u8*)p + 0x08 + i * 0x0C);
            xy[0] += dx - g_Tilemap.scrollX.i.hi;
            xy[1] += dy - g_Tilemap.scrollY.i.hi;
        }
        p->p3 = FAM_MARK;
        p = p->next;
        n++;
    }
    for (; p; p = p->next) { // the rest of the pool: kept, hidden
        p->type = PRIM_GT4;
        p->drawMode = DRAW_HIDE;
        p->p3 = FAM_MARK;
    }
    if (n) {
        for (i = 0; i < MAX_PRIM_COUNT; i++) {
            s_Shown[i] = !(g_PrimBuf[i].drawMode & DRAW_HIDE);
            g_PrimBuf[i].drawMode |= DRAW_HIDE;
        }
        for (k = 0, p = &g_PrimBuf[s_Pool]; k < n; k++, p = p->next) {
            if (s_Shown[p - g_PrimBuf]) {
                p->drawMode &= ~DRAW_HIDE;
            }
        }
        RenderPrimitives();
        PartnerBankPolys(gt4, gt3);
        for (i = 0; i < MAX_PRIM_COUNT; i++) {
            if (s_Shown[i]) {
                g_PrimBuf[i].drawMode &= ~DRAW_HIDE;
            }
        }
    }
    for (k = 0, p = &g_PrimBuf[s_Pool]; p && k < FAM_PRIMS; k++, p = p->next) {
        p->drawMode |= DRAW_HIDE; // not in the game's pass
    }
    return n;
}

// In partner `who`'s drawing pass (partner.c, its slots in): its familiar's sprites, by themselves,
// moved with the body (dx, dy: the body's spot minus the partner's real one).
void FamiliarDraw(s32 who, s16 dx, s16 dy) {
    static u16 s_Frames[256];
    static u8 s_Placed[COOP_SPRITES];
    const CoopSprite* s;
    Entity* e;
    u32* banks;
    u32 saved, gt4 = g_GpuUsage.gt4, gt3 = g_GpuUsage.gt3;
    s32 i, k, n = 0, slot = 63;

    g_CoopFamiliarDrawn[who] = 0;
    if (!Ready(who)) {
        return;
    }
    for (i = 0; i < 256; i++) {
        s_Frames[i] = g_Entities[i].animCurFrame;
        g_Entities[i].animCurFrame = 0;
    }
    for (k = 0; k < PARTNER_SPRITE_COUNT(who) && k < COOP_SPRITES; k++) {
        s = &PARTNER_SPRITES(who)[k];
        s_Placed[k] = 0;
        if ((u16)s->animSet != ANIMSET_OVL(FAM_BANK) || s->weapon) {
            continue;
        }
        while (slot >= 4 && g_Entities[slot].entityId) {
            slot--;
        }
        if (slot < 4) {
            break;
        }
        e = &g_Entities[slot];
        for (i = 0; i < (s32)(sizeof(Entity) / 4); i++) {
            ((u32*)e)[i] = 0;
        }
        e->entityId = 0x7F; // never updated: only drawn
        e->animSet = s->animSet;
        e->animCurFrame = s->animCurFrame;
        e->posX.i.hi = s->x - g_Tilemap.scrollX.i.hi + dx;
        e->posY.i.hi = s->y - g_Tilemap.scrollY.i.hi + dy;
        e->palette = s->palette;
        e->facingLeft = s->facingLeft;
        e->blendMode = s->blendMode;
        e->zPriority = s->zPriority;
        e->drawFlags = s->drawFlags;
        e->unk5A = s->unk5A;
        s_Placed[k] = slot--;
        n++;
    }
    if (g_GameStep != Play_Default) {
        s_Pool = -1; // a load frees every primitive
    } else {
        g_CoopFamiliarDrawn[who] = DrawPrims(who, dx, dy);
    }
    if (n) {
        banks = (u32*)g_api.o.spriteBanks;
        saved = banks[FAM_BANK];
        banks[FAM_BANK] = (u32)s_Table[who];
        RenderEntities();
        banks[FAM_BANK] = saved;
        PartnerBankPolys(gt4, gt3);
    }
    for (k = 0; k < COOP_SPRITES; k++) {
        if (s_Placed[k]) {
            e = &g_Entities[s_Placed[k]];
            for (i = 0; i < (s32)(sizeof(Entity) / 4); i++) {
                ((u32*)e)[i] = 0;
            }
            s_Placed[k] = 0;
        }
    }
    for (i = 0; i < 256; i++) {
        g_Entities[i].animCurFrame = s_Frames[i];
    }
    g_CoopFamiliarDrawn[who] += n;
}
