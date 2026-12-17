#!/usr/bin/env python3
"""A tiny flour-dusted robot proudly hoisting a hilariously lopsided loaf.

Pure-stdlib renderer: shapes are rasterised on a 2048x2048 supersampled
canvas with scanline fills, box-averaged down to 1024x1024, and encoded
as a PNG with zlib + struct. No assets, no fonts, fully deterministic.
"""
import math
import os
import struct
import zlib

S = 2                 # supersample factor
W = H = 1024          # final size (design space)
CW = CH = W * S       # canvas size


def C(hexstr):
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


class Canvas:
    def __init__(self):
        self.px = bytearray(CW * CH * 3)

    # -- low level ------------------------------------------------------
    def _row_span(self, y, x0, x1, col, alpha):
        if y < 0 or y >= CH:
            return
        x0 = max(0, x0)
        x1 = min(CW - 1, x1)
        if x1 < x0:
            return
        base = y * CW * 3
        if alpha >= 1.0:
            seg = bytes(col) * (x1 - x0 + 1)
            self.px[base + x0 * 3: base + (x1 + 1) * 3] = seg
        else:
            inv = 1.0 - alpha
            r, g, b = col
            i = base + x0 * 3
            for _ in range(x0, x1 + 1):
                self.px[i] = int(self.px[i] * inv + r * alpha)
                self.px[i + 1] = int(self.px[i + 1] * inv + g * alpha)
                self.px[i + 2] = int(self.px[i + 2] * inv + b * alpha)
                i += 3

    # -- shapes (design-space coordinates) ------------------------------
    def rect(self, x, y, w, h, col, alpha=1.0):
        for yy in range(int(y * S), int((y + h) * S)):
            self._row_span(yy, int(x * S), int((x + w) * S) - 1, col, alpha)

    def ellipse(self, cx, cy, rx, ry, col, alpha=1.0):
        y0, y1 = int((cy - ry) * S), int((cy + ry) * S)
        for yy in range(y0, y1 + 1):
            t = ((yy / S) - cy) / ry
            if abs(t) >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            self._row_span(yy, int((cx - dx) * S), int((cx + dx) * S), col, alpha)

    def rrect(self, x, y, w, h, rad, col, alpha=1.0):
        y0, y1 = int(y * S), int((y + h) * S)
        for yy in range(y0, y1):
            dy = yy / S
            inset = 0.0
            if dy < y + rad:
                d = (y + rad) - dy
                inset = rad - math.sqrt(max(0.0, rad * rad - d * d))
            elif dy > y + h - rad:
                d = dy - (y + h - rad)
                inset = rad - math.sqrt(max(0.0, rad * rad - d * d))
            self._row_span(yy, int((x + inset) * S),
                           int((x + w - inset) * S) - 1, col, alpha)

    def poly(self, pts, col, alpha=1.0):
        ys = [p[1] for p in pts]
        y0, y1 = int(min(ys) * S), int(max(ys) * S)
        n = len(pts)
        for yy in range(y0, y1 + 1):
            fy = yy / S
            xs = []
            for i in range(n):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % n]
                if (yy1 <= fy < yy2) or (yy2 <= fy < yy1):
                    xs.append(x1 + (fy - yy1) * (x2 - x1) / (yy2 - yy1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._row_span(yy, int(xs[i] * S), int(xs[i + 1] * S), col, alpha)

    def line(self, x1, y1, x2, y2, width, col, alpha=1.0):
        steps = max(2, int(math.hypot(x2 - x1, y2 - y1) * S))
        r = width / 2.0
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, r, col, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, width, col, alpha=1.0):
        steps = max(8, int(abs(a1 - a0) * max(rx, ry)))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], width, col, alpha)
            prev = p

    def gradient(self, top, bottom, y0=0, y1=H):
        for yy in range(int(y0 * S), int(y1 * S)):
            t = (yy / S - y0) / max(1.0, (y1 - y0))
            col = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            self._row_span(yy, 0, CW - 1, col, 1.0)


# palette -----------------------------------------------------------------
WALL_TOP, WALL_BOT = C("#f7e3c2"), C("#eecfa3")
TILE = C("#e3bd8d")
WOOD, WOOD_D = C("#b97e4e"), C("#96633a")
OVEN, OVEN_GLOW = C("#7a5a48"), C("#ff9a3c")
TEAL, TEAL_D, TEAL_L = C("#3fa7a0"), C("#2b7f7a"), C("#7fd1c8")
CREAM, WHITE = C("#fff6e6"), C("#ffffff")
INK = C("#33302e")
CRUST, CRUST_D, CRUST_L = C("#d98e3b"), C("#b06a24"), C("#f2bc6e")
SCORE = C("#ffe3ae")
CHEEK = C("#f49a8a")
STEEL = C("#8fa3a8")


def backdrop(cv):
    cv.gradient(WALL_TOP, WALL_BOT)
    # faint wall tiles
    for x in range(64, W, 128):
        cv.rect(x, 0, 3, 760, TILE, 0.45)
    for y in range(64, 760, 128):
        cv.rect(0, y, W, 3, TILE, 0.45)
    # hanging utensils, low contrast, upper left
    for i, x in enumerate((92, 168, 244)):
        cv.line(x, 92, x, 168, 7, STEEL, 0.55)
        if i == 0:      # ladle
            cv.ellipse(x, 196, 30, 26, STEEL, 0.55)
            cv.ellipse(x, 192, 20, 16, WALL_TOP, 0.55)
        elif i == 1:    # spatula
            cv.rrect(x - 26, 168, 52, 66, 12, STEEL, 0.55)
        else:           # whisk-ish
            for dx in (-18, 0, 18):
                cv.line(x, 168, x + dx, 238, 6, STEEL, 0.55)
    cv.rect(56, 84, 236, 10, WOOD_D, 0.7)
    # oven with warm glow, right side
    cv.rrect(792, 430, 196, 330, 26, OVEN)
    cv.rrect(816, 486, 148, 168, 18, C("#4a3428"))
    cv.rrect(830, 500, 120, 140, 14, OVEN_GLOW, 0.85)
    cv.ellipse(890, 596, 52, 26, C("#ffc46b"), 0.9)
    cv.rect(816, 452, 148, 14, STEEL)
    for i in range(3):
        cv.ellipse(838 + i * 52, 692, 13, 13, STEEL)
    # shelf with jars, upper right
    cv.rect(800, 250, 188, 12, WOOD_D, 0.8)
    for x, hh, col in ((826, 74, C("#d9a05b")), (884, 96, C("#c97b5a")),
                       (942, 64, C("#a8b87a"))):
        cv.rrect(x, 250 - hh, 44, hh, 10, col, 0.75)
        cv.rect(x - 2, 250 - hh - 10, 48, 12, WOOD_D, 0.75)
    # counter
    cv.rect(0, 762, W, 262, WOOD)
    cv.rect(0, 762, W, 26, C("#cf9a63"))
    for y in (846, 930):
        cv.rect(0, y, W, 5, WOOD_D, 0.6)
    # spilled flour on the counter + a little footprint trail
    cv.ellipse(300, 858, 140, 26, WHITE, 0.38)
    cv.ellipse(720, 884, 160, 30, WHITE, 0.36)
    cv.ellipse(512, 918, 200, 32, WHITE, 0.32)
    for i, (x, y) in enumerate(((196, 946), (262, 972), (332, 946),
                                (690, 972), (760, 946), (828, 972))):
        cv.ellipse(x, y, 20, 11, WHITE, 0.75)


def loaf(cv):
    """Massively lopsided: ballooned left, flat drooping right tail."""
    # soft shadow the loaf casts on the wall
    cv.ellipse(520, 306, 300, 46, C("#caa06e"), 0.3)
    # flat droopy right end first (behind the balloon): thin, sagging tip
    cv.poly([(610, 206), (792, 238), (876, 306), (856, 340),
             (700, 330), (612, 292)], CRUST)
    cv.ellipse(742, 286, 118, 40, CRUST)
    # mid body sloping down
    cv.ellipse(566, 226, 196, 92, CRUST)
    # the great ballooned left side, held high clear of the head
    cv.ellipse(372, 188, 212, 128, CRUST)
    # toasted underside shading, kept soft so it never reads as a brim
    cv.ellipse(430, 290, 220, 34, CRUST_D, 0.32)
    cv.ellipse(740, 318, 104, 20, CRUST_D, 0.35)
    # golden highlight on the balloon
    cv.ellipse(318, 128, 122, 56, CRUST_L, 0.8)
    cv.ellipse(548, 174, 92, 34, CRUST_L, 0.55)
    # scoring slashes, cream, following the slope
    for (x, y, ln) in ((300, 146, 96), (428, 174, 88), (548, 210, 72),
                       (656, 250, 54)):
        cv.line(x - ln // 2, y + 16, x + ln // 2, y - 16, 17, SCORE)
    # light flour dusting on top (small, broken patches, not fried eggs)
    for (x, y, rx, ry) in ((352, 82, 56, 14), (448, 104, 40, 11),
                           (272, 104, 38, 11), (540, 146, 34, 9)):
        cv.ellipse(x, y, rx, ry, WHITE, 0.55)
    # sparkles of triumph
    for (x, y, r) in ((150, 120, 20), (884, 196, 16), (806, 96, 13),
                      (196, 300, 12)):
        cv.poly([(x, y - r), (x + r * 0.28, y - r * 0.28), (x + r, y),
                 (x + r * 0.28, y + r * 0.28), (x, y + r),
                 (x - r * 0.28, y + r * 0.28), (x - r, y),
                 (x - r * 0.28, y - r * 0.28)], C("#ffcf5c"))


def robot(cv):
    cx = 512
    # ground shadow
    cv.ellipse(cx, 872, 250, 40, C("#7c4f2a"), 0.45)
    # raised arms, elbows swung wide so the silhouette reads at thumbnail size
    for sx, ex, hx, hy in ((386, 252, 318, 330), (638, 772, 700, 336)):
        cv.line(sx, 618, ex, 492, 52, TEAL_D)
        cv.line(ex, 492, hx, hy, 46, TEAL)
        cv.ellipse(ex, 492, 30, 30, TEAL_D)      # elbow joint
    # legs + big proud feet, planted wide
    for fx in (428, 596):
        cv.rrect(fx - 30, 786, 60, 62, 18, TEAL_D)
        cv.ellipse(fx, 858, 72, 30, C("#e0654f"))       # shoe
        cv.ellipse(fx, 848, 72, 24, C("#ef7d63"))
    # body, chest puffed out
    cv.rrect(cx - 158, 556, 316, 258, 84, TEAL)
    cv.ellipse(cx, 640, 158, 118, TEAL)                  # chest swell
    cv.ellipse(cx - 60, 596, 84, 52, TEAL_L, 0.7)       # sheen
    # apron
    cv.poly([(cx - 108, 622), (cx + 108, 622), (cx + 128, 796),
             (cx - 128, 796)], CREAM)
    cv.rrect(cx - 52, 716, 104, 62, 14, C("#f3e2c4"))    # pocket
    cv.line(cx - 108, 622, cx - 66, 566, 16, CREAM)      # straps
    cv.line(cx + 108, 622, cx + 66, 566, 16, CREAM)
    # flour handprints on the apron
    for hx, hy in ((cx - 66, 682), (cx + 74, 706)):
        cv.ellipse(hx, hy, 17, 20, WHITE, 0.85)
        for dx in (-14, -5, 5, 14):
            cv.ellipse(hx + dx, hy - 24, 6, 10, WHITE, 0.85)
    cv.ellipse(cx + 20, 772, 56, 18, WHITE, 0.65)       # flour smear
    # neck + head
    cv.rect(cx - 34, 520, 68, 52, TEAL_D)
    cv.rrect(cx - 176, 322, 352, 232, 96, TEAL)
    cv.ellipse(cx - 70, 384, 96, 54, TEAL_L, 0.75)       # head sheen
    # ear knobs + antenna with a proud little bulb
    cv.ellipse(cx - 184, 446, 22, 38, C("#e0654f"))
    cv.ellipse(cx + 184, 446, 22, 38, C("#e0654f"))
    cv.line(cx + 120, 340, cx + 168, 272, 13, TEAL_D)
    cv.ellipse(cx + 174, 262, 24, 24, C("#ffcf5c"))
    cv.ellipse(cx + 166, 254, 8, 8, WHITE)
    # face screen
    cv.rrect(cx - 140, 366, 280, 164, 72, C("#fdf3df"))
    # shining proud eyes, looking up at the loaf
    for ex in (cx - 66, cx + 66):
        cv.ellipse(ex, 438, 27, 36, INK)
        cv.ellipse(ex - 8, 424, 10, 13, WHITE)
        cv.ellipse(ex + 9, 452, 5, 7, WHITE)
    # raised delighted brows
    cv.arc(cx - 66, 420, 34, 26, math.pi * 1.12, math.pi * 1.88, 10, TEAL_D)
    cv.arc(cx + 66, 420, 34, 26, math.pi * 1.12, math.pi * 1.88, 10, TEAL_D)
    # open beaming smile
    cv.ellipse(cx, 494, 46, 34, INK)
    cv.rect(cx - 46, 458, 92, 22, C("#fdf3df"))          # flatten the top
    cv.ellipse(cx, 512, 26, 14, C("#e0654f"))           # tongue
    cv.rrect(cx - 30, 478, 60, 13, 6, WHITE)             # teeth
    # rosy cheeks
    cv.ellipse(cx - 112, 486, 26, 17, CHEEK, 0.85)
    cv.ellipse(cx + 112, 486, 26, 17, CHEEK, 0.85)
    # flour patches: forehead, cheek, chin
    cv.ellipse(cx - 96, 352, 52, 22, WHITE, 0.9)
    cv.ellipse(cx + 132, 512, 24, 15, WHITE, 0.7)
    cv.ellipse(cx - 140, 520, 36, 18, WHITE, 0.8)
    # tiny chef hat slipped askew over the left ear (the one story detail)
    for (x, y, r) in ((cx - 196, 392, 40), (cx - 158, 362, 48),
                      (cx - 112, 378, 38)):
        cv.ellipse(x, y, r, r * 0.85, WHITE)
    cv.poly([(cx - 210, 424), (cx - 96, 392), (cx - 88, 430),
             (cx - 196, 458)], WHITE)                    # tilted hat band
    cv.ellipse(cx - 168, 372, 28, 16, C("#f1e4cd"))      # hat shading
    # hands gripping the loaf from underneath, floury mitts
    for hx, hy in ((318, 330), (700, 336)):
        cv.ellipse(hx, hy, 46, 38, TEAL)
        for dx in (-30, -10, 10, 30):
            cv.ellipse(hx + dx, hy - 34, 13, 20, TEAL)
        cv.ellipse(hx - 8, hy - 6, 30, 20, WHITE, 0.85)  # flour on mitt
    # flour dust puffs drifting off the robot
    for (x, y, r, a) in ((238, 586, 18, 0.35), (792, 606, 20, 0.32),
                         (420, 300, 15, 0.45), (640, 306, 13, 0.45)):
        cv.ellipse(x, y, r, r * 0.7, WHITE, a)


def downscale(cv):
    """Box-average the 2048 canvas to 1024 RGB bytes."""
    src, out = cv.px, bytearray(W * H * 3)
    stride = CW * 3
    for y in range(H):
        srow = (2 * y) * stride
        orow = y * W * 3
        for x in range(W):
            i = srow + x * 6
            j = orow + x * 3
            out[j] = (src[i] + src[i + 3] + src[i + stride] +
                      src[i + stride + 3] + 2) >> 2
            out[j + 1] = (src[i + 1] + src[i + 4] + src[i + stride + 1] +
                          src[i + stride + 4] + 2) >> 2
            out[j + 2] = (src[i + 2] + src[i + 5] + src[i + stride + 2] +
                          src[i + stride + 5] + 2) >> 2
    return bytes(out)


def encode_png(rgb):
    raw = bytearray()
    row = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * row:(y + 1) * row]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    cv = Canvas()
    backdrop(cv)
    robot(cv)      # arms/hands first so the loaf rests on top of them...
    loaf(cv)       # ...then the trophy loaf, then re-grip the fingers
    for hx, hy in ((318, 330), (700, 336)):
        for dx in (-30, -10, 10, 30):
            cv.ellipse(hx + dx, hy - 30, 13, 20, TEAL)
        cv.ellipse(hx - 8, hy - 2, 28, 17, WHITE, 0.8)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as fh:
        fh.write(encode_png(downscale(cv)))
    os.chmod(path, 0o644)


if __name__ == "__main__":
    main()
