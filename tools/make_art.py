"""글에 넣을 일러스트(SVG)를 직접 그린다. 사진을 퍼오지 않으므로 저작권 걱정이 없다.

    python tools/make_art.py apartments OUT.svg [--sky]      # 아파트 단지 (노을 하늘 포함 여부)
    python tools/make_art.py newyear OUT.svg [--sky] [--gifts]  # 새해 해돋이·불꽃놀이 (선물 상자 포함 여부)

render_cards.js 의 cover(art=...) / art 카드에서 불러 PNG·JPG 로 만든다.
"""

from __future__ import annotations

import math
import random
import sys

W, H = 1200, 630


def _window_grid(x, y, w, h, cols, rows, rnd, lit_ratio=0.45):
    out = []
    pad_x, pad_y = w * 0.12, 26
    cw = (w - pad_x * 2) / cols
    rh = (h - pad_y - 18) / rows
    for r in range(rows):
        for c in range(cols):
            lit = rnd.random() < lit_ratio
            color = "#ffd166" if lit else "#7f97bf"
            op = "1" if lit else "0.55"
            out.append(
                f'<rect x="{x + pad_x + c * cw + cw * 0.18:.1f}" y="{y + pad_y + r * rh + rh * 0.22:.1f}" '
                f'width="{cw * 0.64:.1f}" height="{rh * 0.5:.1f}" rx="2" fill="{color}" opacity="{op}"/>'
            )
    return out


def apartments(sky: bool, seed: int = 7) -> str:
    rnd = random.Random(seed)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">', "<defs>",
             '<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
             '<stop offset="0" stop-color="#1d3f86"/><stop offset="0.55" stop-color="#5b6fb4"/>'
             '<stop offset="0.8" stop-color="#f3a683"/><stop offset="1" stop-color="#ffd3a5"/></linearGradient>',
             '<linearGradient id="facade" x1="0" y1="0" x2="1" y2="0">'
             '<stop offset="0" stop-color="#f4f7fc"/><stop offset="1" stop-color="#dbe4f2"/></linearGradient>',
             '<linearGradient id="side" x1="0" y1="0" x2="1" y2="0">'
             '<stop offset="0" stop-color="#b9c7de"/><stop offset="1" stop-color="#9fb1cf"/></linearGradient>',
             "</defs>"]
    if sky:
        parts.append(f'<rect width="{W}" height="{H}" fill="url(#sky)"/>')
        parts.append('<circle cx="960" cy="150" r="46" fill="#fff4d6" opacity="0.95"/>')
        for _ in range(26):  # 별
            parts.append(f'<circle cx="{rnd.randint(20, W - 20)}" cy="{rnd.randint(14, 220)}" r="{rnd.choice([1.2, 1.6, 2])}" fill="#fff" opacity="{rnd.uniform(0.4, 0.9):.2f}"/>')
    # 뒤쪽 낮은 건물 실루엣
    x = -20
    while x < W:
        w = rnd.randint(60, 120)
        h = rnd.randint(140, 260)
        parts.append(f'<rect x="{x}" y="{H - 90 - h}" width="{w}" height="{h + 90}" fill="#3a5a9c" opacity="0.45"/>')
        x += w + rnd.randint(-10, 14)
    # 아파트 동
    towers = [(70, 150, 380), (250, 135, 450), (420, 150, 330), (610, 140, 470), (790, 150, 400), (980, 140, 350)]
    for i, (tx, tw, th) in enumerate(towers):
        top = H - 70 - th
        side_w = tw * 0.22
        parts.append(f'<rect x="{tx + tw}" y="{top + 10}" width="{side_w:.1f}" height="{th}" fill="url(#side)"/>')
        parts.append(f'<rect x="{tx}" y="{top}" width="{tw}" height="{th + 10}" fill="url(#facade)"/>')
        parts.append(f'<rect x="{tx - 4}" y="{top - 8}" width="{tw + side_w + 8:.1f}" height="12" rx="3" fill="#c3cfe3"/>')
        parts.extend(_window_grid(tx, top, tw, th, 4, max(6, th // 38), rnd))
        parts.append(f'<text x="{tx + tw / 2:.1f}" y="{top + 20}" font-family="Pretendard, sans-serif" font-size="15" '
                     f'font-weight="800" fill="#5b6c8f" text-anchor="middle">{101 + i}동</text>')
    # 땅과 나무
    parts.append(f'<rect x="0" y="{H - 72}" width="{W}" height="72" fill="#4f9a6f"/>')
    parts.append(f'<rect x="0" y="{H - 30}" width="{W}" height="30" fill="#3f8460"/>')
    for k in range(22):
        cx = 20 + k * 56 + rnd.randint(-8, 8)
        r = rnd.randint(18, 28)
        cy = H - 70 - r * 0.4
        parts.append(f'<rect x="{cx - 3}" y="{cy:.1f}" width="6" height="{r + 6}" fill="#6b4f3a"/>')
        parts.append(f'<circle cx="{cx}" cy="{cy - r * 0.3:.1f}" r="{r}" fill="{rnd.choice(["#2f7f55", "#3c9d6a", "#46a873"])}"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def _firework(cx, cy, r, color, rnd):
    out = []
    n = 16
    for k in range(n):
        a = 2 * math.pi * k / n + rnd.uniform(-0.05, 0.05)
        x1, y1 = cx + math.cos(a) * r * 0.25, cy + math.sin(a) * r * 0.25
        x2, y2 = cx + math.cos(a) * r, cy + math.sin(a) * r
        out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="3" stroke-linecap="round" opacity="0.9"/>')
        out.append(f'<circle cx="{x2 + math.cos(a) * 8:.1f}" cy="{y2 + math.sin(a) * 8:.1f}" r="3.2" fill="{color}"/>')
    out.append(f'<circle cx="{cx}" cy="{cy}" r="5" fill="#fff"/>')
    return out


def _gift(x, y, w, h, color, ribbon, label):
    return [
        f'<rect x="{x}" y="{y + h * 0.28:.1f}" width="{w}" height="{h * 0.72:.1f}" rx="10" fill="{color}"/>',
        f'<rect x="{x - 8}" y="{y + h * 0.16:.1f}" width="{w + 16}" height="{h * 0.16:.1f}" rx="8" fill="{color}" opacity="0.92"/>',
        f'<rect x="{x + w / 2 - 9:.1f}" y="{y + h * 0.16:.1f}" width="18" height="{h * 0.84:.1f}" fill="{ribbon}"/>',
        f'<path d="M{x + w / 2:.1f},{y + h * 0.16:.1f} C{x + w / 2 - 50:.1f},{y - 20:.1f} {x + w / 2 - 60:.1f},{y + h * 0.18:.1f} {x + w / 2:.1f},{y + h * 0.16:.1f} Z" fill="{ribbon}"/>',
        f'<path d="M{x + w / 2:.1f},{y + h * 0.16:.1f} C{x + w / 2 + 50:.1f},{y - 20:.1f} {x + w / 2 + 60:.1f},{y + h * 0.18:.1f} {x + w / 2:.1f},{y + h * 0.16:.1f} Z" fill="{ribbon}"/>',
        f'<rect x="{x + 12}" y="{y + h * 0.56:.1f}" width="{w - 24}" height="44" rx="22" fill="#ffffff" opacity="0.95"/>',
        f'<text x="{x + w / 2:.1f}" y="{y + h * 0.56 + 30:.1f}" font-family="Pretendard, sans-serif" font-size="23" font-weight="800" fill="#1b2a4a" text-anchor="middle">{label}</text>',
    ]


def newyear(sky: bool, gifts: bool, seed: int = 27) -> str:
    rnd = random.Random(seed)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">', "<defs>",
             '<linearGradient id="dawn" x1="0" y1="0" x2="0" y2="1">'
             '<stop offset="0" stop-color="#0d1f4f"/><stop offset="0.5" stop-color="#2b4c9b"/>'
             '<stop offset="0.78" stop-color="#e98a6b"/><stop offset="1" stop-color="#ffc98b"/></linearGradient>',
             '<radialGradient id="sun" cx="0.5" cy="0.5" r="0.5"><stop offset="0" stop-color="#fff1c1"/>'
             '<stop offset="0.6" stop-color="#ffb347"/><stop offset="1" stop-color="#ff8c42" stop-opacity="0"/></radialGradient>',
             "</defs>"]
    if sky:
        parts.append(f'<rect width="{W}" height="{H}" fill="url(#dawn)"/>')
        for _ in range(40):
            parts.append(f'<circle cx="{rnd.randint(10, W - 10)}" cy="{rnd.randint(10, 260)}" r="{rnd.choice([1.2, 1.6, 2.2])}" fill="#fff" opacity="{rnd.uniform(0.35, 0.9):.2f}"/>')
    # 해돋이
    parts.append('<circle cx="840" cy="500" r="190" fill="url(#sun)" opacity="0.9"/>')
    parts.append('<circle cx="840" cy="500" r="92" fill="#ffcf6b"/>')
    # 산 능선
    parts.append(f'<path d="M0,{H} L0,470 C140,400 260,430 380,470 C480,505 560,430 680,440 C800,450 860,520 980,470 C1080,430 1140,450 {W},430 L{W},{H} Z" fill="#1d3b7a"/>')
    parts.append(f'<path d="M0,{H} L0,540 C160,500 300,530 460,545 C620,560 760,505 920,530 C1040,550 1120,520 {W},530 L{W},{H} Z" fill="#132b5e"/>')
    # 불꽃놀이
    for cx, cy, r, col in [(820, 150, 82, "#ffd166"), (1010, 250, 58, "#5fe0d2"), (640, 90, 56, "#ff8fab"), (1120, 360, 40, "#ffd166"), (560, 230, 40, "#5fe0d2")]:
        parts.extend(_firework(cx, cy, r, col, rnd))
    if gifts:
        labels = [("혼인지원금", "#ff6b81", "#ffd166"), ("아이맞이지원금", "#5b8def", "#ffd166"),
                  ("아동기본수당", "#2cb67d", "#fff3c4"), ("상품권 할인", "#f59f00", "#ffffff")]
        gw, gh = 230, 200
        for k, (label, col, rib) in enumerate(labels):
            parts.extend(_gift(70 + k * 280, H - gh - 30, gw, gh, col, rib, label))
    parts.append("</svg>")
    return "\n".join(parts)


if __name__ == "__main__":
    kind, out = sys.argv[1], sys.argv[2]
    flags = set(sys.argv[3:])
    if kind == "apartments":
        svg = apartments("--sky" in flags)
    elif kind == "newyear":
        svg = newyear("--sky" in flags, "--gifts" in flags)
    else:
        raise SystemExit(__doc__)
    open(out, "w", encoding="utf-8").write(svg)
    print(out)
