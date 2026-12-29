// Hanging onto Bat Alucard, a castle rule (design/bat-carry.md).
#ifndef CARRY_H
#define CARRY_H
#include "link.h"

void CarryBefore(void);    // once per frame before UpdateGame
void CarryAfter(void);     // once per frame after it
// around the drawing of PLAYER: a carried Maria hangs from the bat by her hands. partner: PLAYER is
// the copy of the partner, whose presence's flipX is flip
void CarryHangStart(u32 chr, bool partner, u32 flip);
void CarryHangEnd(void);
u8 CarryPresence(void);    // FLIP_BAT and FLIP_CARRIED for this player's presence

#endif
