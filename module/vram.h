// VRAM uploads the stage makes on a shared room's authority, replayed on the guest (vram.c).
#ifndef VRAM_H
#define VRAM_H

#define VRAM_UPLOADS_MAX 0x2000 // bytes a frame (RECTs and pixels)
void VramResendIcons(void);     // a guest has just arrived: every icon again

void VramPatch(void);            // once in play: LoadImage comes through the module
void VramRecord(bool on);        // authority: record this frame's stage uploads
s32 VramTake(u8* out, s32 room); // authority: move them into a snapshot; returns bytes
void VramApply(const u8* in, s32 size); // guest
void VramGuest(bool guest);             // each frame: a room's guest keeps the icons it was sent
void VramForgetSent(void);              // a new room: the icons a guest was sent aren't kept
extern u32 g_CoopWeaponUploadBank;      // a partner body's weapons run: their uploads go to its bank (#493)

#endif
