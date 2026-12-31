"""Who plays, and as whom: a card for each player here (and, online, one for the partner). A
player joins with any button on their controller, or Enter, and picks a character with left and
right. An available character shows their portrait, from the player's own disc; one whose disc
isn't attached shows an empty frame and the disc that unlocks them. Online, the host's room code is
on the partner's card. A room of 3 or 4 (its castle's Max players) has a box for each seat instead:
who's in it, whom they picked and whether they're playing, or "Open". This draws a frame of it: the app's lobby keeps the players and their input."""

import pygame

from ..theme import DIM, GOLD, GREEN, INK, shorten, wrap

HEAD = (8, 6, 464, 22)
CARD_Y, CARD_H = 34, 200
FRAME_W, FRAME_H = 66, 98
SIDE_GAP = 6
YOU_W = 196          # a room of 3 or 4: this player's card, wider than the others' seats
SEATS_H = 154        # ...the seats, once anyone's in one, with the room's code under them...
OPEN_H = 44          # ...and before, with the code large under them (or why someone was refused)
# Each character's portrait (the Saturn two have the PlayStation pair's)
PORTRAITS = ("alucard", "richter", "maria", "maria", "maria", "richter")


def portrait(m, character):
    """The character's portrait (Tucker, 2026-11-11: as it is, no tint)."""
    return m.theme.pictures[PORTRAITS[character]]


def draw_lobby(m, heading, about, cards, partner, footer, room=None):
    """cards: [{"title", "joined", "device", "ready", "character", "name", "playable", "note",
    "needs", "controls"}]. partner: None, or (lines, connected, code or None). footer: (pad text,
    keyboard text). room: a room of 3 or 4, {"seats": [{"title", "in", "character", "playable",
    "name", "state", "ping"}], "notice"}: its seats instead of the partner's card."""
    t, s = m.theme, m.s
    m.begin("Press a button to join", about)
    m.window(HEAD)
    t.text(s, heading, HEAD[0] + 8, HEAD[1] + 7, GOLD)
    if about:
        t.text_right(s, shorten(about, 38), HEAD[0] + HEAD[2] - 8, HEAD[1] + 7, DIM)
    if room:
        box = pygame.Rect(8, CARD_Y, YOU_W, CARD_H)
        m.window(box)
        card(m, box, cards[0])
        draw_room(m, pygame.Rect(box.right + 8, CARD_Y, 464 - YOU_W - 8, CARD_H), room, *partner)
        m.footer(*footer)
        m.show()
        return
    n = len(cards) + (1 if partner else 0)
    gap = 8
    w = (464 - gap * (n - 1)) // n
    for k in range(n):
        x = 8 + k * (w + gap)
        box = pygame.Rect(x, CARD_Y, w, CARD_H)
        m.window(box)
        if k < len(cards):
            card(m, box, cards[k])
        else:
            partner_card(m, box, *partner)
    m.footer(*footer)
    m.show()


def card(m, box, c):
    t, s, cx = m.theme, m.s, box.centerx
    t.text_centre(s, c["title"], cx, box.y + 7, GOLD if c["joined"] else DIM)
    if not c["joined"]:
        for k, line in enumerate(("Press any button", "on a controller", "", "(or Enter:", "the keyboard)")):
            t.text_centre(s, line, cx, box.y + 60 + k * 11, DIM)
        return
    t.text_centre(s, shorten(c["device"], (box.w - 12) // 8), cx, box.y + 19, DIM)
    frame = pygame.Rect(0, 0, FRAME_W, FRAME_H)
    frame.midtop = (cx, box.y + 32)
    # The carousel (issue 252): the characters either side, dimmed, where the card has room
    if not c["ready"] and box.w >= 3 * FRAME_W + 2 * SIDE_GAP + 12:
        for (other, playable), dx in zip(c.get("neighbours", ()), (-1, 1)):
            side = frame.move(dx * (FRAME_W + SIDE_GAP), 0)
            pygame.draw.rect(s, (0, 0, 16), side)
            if playable:
                picture = portrait(m, other)
                s.blit(picture, picture.get_rect(center=side.center))
            veil = pygame.Surface(side.size, pygame.SRCALPHA)
            veil.fill((0, 0, 16, 150))
            s.blit(veil, side)
            pygame.draw.rect(s, DIM, side, 1)
    pygame.draw.rect(s, (0, 0, 16), frame)
    pygame.draw.rect(s, GREEN if c["ready"] else INK, frame, 1)
    if c["playable"]:
        picture = portrait(m, c["character"])
        s.blit(picture, picture.get_rect(center=frame.center))
    y = frame.bottom + 6
    name = shorten(c["name"], (box.w - 36) // 8)
    t.text_centre(s, name, cx, y, INK if c["playable"] else DIM)
    if not c["ready"]:  # the arrows: left and right change it
        half = len(name) * 4
        t.text(s, "{<}", cx - half - 14, y)
        t.text(s, "{>}", cx + half + 6, y)
    y += 12
    if c.get("version"):  # up and down: their versions
        version = shorten(c["version"], (box.w - 36) // 8)
        t.text_centre(s, version, cx, y, GOLD if c["playable"] else DIM)
        if not c["ready"] and c.get("versions", 1) > 1:
            half = len(version) * 4
            t.text(s, "{^}", cx - half - 14, y)
            t.text(s, "{v}", cx + half + 6, y)
        y += 12
    if c["playable"]:
        for line in wrap(c["note"], (box.w - 12) // 8)[:2] if c["note"] and not c["controls"] else []:
            t.text_centre(s, line, cx, y, DIM)
            y += 10
        if c["controls"]:
            t.text_centre(s, shorten(c["controls"], (box.w - 12) // 8), cx, box.bottom - 30, INK if c["shortcuts"] else DIM)
    else:
        for line in wrap(c["needs"], (box.w - 12) // 8)[:3]:
            t.text_centre(s, line, cx, y - 2, DIM)
            y += 9
    if c["ready"]:
        t.text_centre(s, "Ready!", cx, box.bottom - 16, GREEN)
    elif c["playable"]:
        t.text_centre(s, "{x} when ready" if m.device == "pad" else "Enter when ready", cx, box.bottom - 16, DIM)
    else:
        t.text_centre(s, "{x} attach it" if m.device == "pad" else "Enter: attach it", cx, box.bottom - 16, INK)


def draw_room(m, area, room, lines, connected, code):
    """The other seats side by side, and the room's code and how it's going under them."""
    t, s = m.theme, m.s
    seats, gap = room["seats"], 8
    anyone = any(p["in"] for p in seats) and not room["notice"]
    w, h = (area.w - gap * (len(seats) - 1)) // len(seats), SEATS_H if anyone else OPEN_H
    for k, p in enumerate(seats):
        box = pygame.Rect(area.x + k * (w + gap), area.y, w, h)
        m.window(box)
        seat(t, s, box, p)
    under = pygame.Rect(area.x, area.y + h + 6, area.w, area.h - h - 6)
    m.window(under)
    columns = (under.w - 12) // 8
    if anyone:
        text = ("Everyone's in!" if all(p["in"] for p in seats) else
                "More can join with the code, during the game too.")
        for k, line in enumerate(wrap(text, columns)):
            t.text_centre(s, line, under.centerx, under.y + 10 + k * 11, DIM)
        return
    y = under.y + 14
    if code:
        t.text_centre(s, "Room code", under.centerx, y, DIM)
        t.text_big(s, code, under.centerx, y + 14, GOLD)
        y += 42
    for line in ["Someone couldn't join.", "", room["notice"]] if room["notice"] else lines:
        for part in wrap(line, columns):
            t.text_centre(s, part, under.centerx, y, INK)
            y += 11


def seat(t, s, box, p):
    """Another player's place in the room."""
    cx = box.centerx
    t.text_centre(s, p["title"], cx, box.y + 7, GOLD if p["in"] else DIM)
    if not p["in"]:
        t.text_centre(s, "Open", cx, box.centery if box.h > OPEN_H else box.y + 24, DIM)
        return
    if box.h == OPEN_H:
        t.text_centre(s, p["state"], cx, box.y + 24, GREEN if p["state"] == "Playing" else INK)
        return
    frame = pygame.Rect(0, 0, FRAME_W, FRAME_H)
    frame.midtop = (cx, box.y + 19)
    pygame.draw.rect(s, (0, 0, 16), frame)
    pygame.draw.rect(s, GREEN if p["state"] == "Playing" else INK, frame, 1)
    if p["playable"]:
        picture = t.pictures[PORTRAITS[p["character"]]]
        s.blit(picture, picture.get_rect(center=frame.center))
    y = frame.bottom + 5
    for text, colour in ((p["name"], INK), (p["state"], GREEN if p["state"] == "Playing" else DIM), (p["ping"], DIM)):
        if text:
            t.text_centre(s, text, cx, y, colour)
        y += 10


def partner_card(m, box, lines, connected, code):
    t, s, cx = m.theme, m.s, box.centerx
    t.text_centre(s, "Your partner", cx, box.y + 7, GOLD)
    y = box.y + 30
    if code and not connected:
        t.text_centre(s, "Room code", cx, y, DIM)
        t.text_big(s, code, cx, y + 14, GOLD)
        y += 42
    for line in lines:
        for part in wrap(line, (box.w - 12) // 8):
            t.text_centre(s, part, cx, y, GREEN if connected and y < box.y + 50 else INK)
            y += 11
