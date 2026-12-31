"""Piezas de dibujo: tipografías, paneles, emojis y adornos."""

from __future__ import annotations

import math
import os
from functools import lru_cache

import numpy as np
import pygame

from . import config as C

WINDIR = os.environ.get("WINDIR", r"C:\Windows")
FONT_DIR = os.path.join(WINDIR, "Fonts")

_REGULAR = ("segoeui.ttf", "arial.ttf")
_BOLD = ("segoeuib.ttf", "arialbd.ttf")
_EMOJI = ("seguiemj.ttf", "NotoColorEmoji.ttf", "AppleColorEmoji.ttc")


# ---------------------------------------------------------------- colores


def blend(a, b, t: float):
    """Mezcla dos colores (3 o 4 componentes)."""
    t = max(0.0, min(1.0, t))
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


# ---------------------------------------------------------------- fuentes


def _font_path(names, fallback: str | None = None):
    for name in names:
        path = os.path.join(FONT_DIR, name)
        if os.path.exists(path):
            return path
    return pygame.font.match_font(fallback) if fallback else None


@lru_cache(maxsize=64)
def font(size: int, bold: bool = False) -> pygame.font.Font:
    size = max(8, int(size))
    path = _font_path(_BOLD if bold else _REGULAR, "segoeui")
    try:
        if path:
            return pygame.font.Font(path, size)
    except Exception:
        pass
    return pygame.font.SysFont("Segoe UI", size, bold=bold)


_text_cache: dict[tuple, pygame.Surface] = {}


def text(surf, s, size, color, pos, anchor="topleft", bold=False, alpha=255):
    size = max(8, int(size))
    key = (str(s), size, tuple(color), bool(bold))
    img = _text_cache.get(key)
    if img is None:
        img = font(size, bold).render(str(s), True, color)
        if len(_text_cache) > 700:
            _text_cache.clear()
        _text_cache[key] = img
    if alpha < 255:
        img = img.copy()
        img.set_alpha(alpha)
    rect = img.get_rect(**{anchor: (int(pos[0]), int(pos[1]))})
    surf.blit(img, rect)
    return rect


def text_width(s, size, bold=False) -> int:
    return font(max(8, int(size)), bold).size(str(s))[0]


@lru_cache(maxsize=256)
def _label_image(s: str, size: int, color: tuple, bold: bool, tracking: int):
    f = font(size, bold)
    glyphs = [f.render(ch, True, color) for ch in s]
    if not glyphs:
        return pygame.Surface((1, 1), pygame.SRCALPHA)
    width = sum(g.get_width() for g in glyphs) + tracking * (len(glyphs) - 1)
    height = max(g.get_height() for g in glyphs)
    img = pygame.Surface((max(1, width), max(1, height)), pygame.SRCALPHA)
    x = 0.0
    for g in glyphs:
        img.blit(g, (int(x), 0))
        x += g.get_width() + tracking
    return img


def label(surf, s, size, color, pos, tracking=2, bold=True, anchor="topleft"):
    size = max(8, int(size))
    img = _label_image(str(s), size, tuple(color), bool(bold), int(tracking))
    rect = img.get_rect(**{anchor: (int(pos[0]), int(pos[1]))})
    surf.blit(img, rect)
    return rect


# ---------------------------------------------------------------- paneles


@lru_cache(maxsize=96)
def _panel_sprite(w, h, radius, fill, border, shadow):
    pad = 14 if shadow else 0
    surf = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
    rect = pygame.Rect(pad, pad, w, h)
    if shadow:
        for off, alpha in ((12, 34), (8, 24), (4, 18)):
            pygame.draw.rect(
                surf, (0, 0, 0, alpha), pygame.Rect(rect.x, rect.y + off, w, h),
                border_radius=radius,
            )
    pygame.draw.rect(surf, fill, rect, border_radius=radius)
    if w > radius * 2 + 8:
        pygame.draw.line(
            surf, (255, 255, 255, 18),
            (rect.x + radius, rect.y + 1), (rect.right - radius, rect.y + 1), 1,
        )
    if border:
        pygame.draw.rect(surf, border, rect, width=1, border_radius=radius)
    return surf, pad


def panel(surf, rect, fill=C.PANEL, border=C.LINE, radius=18, shadow=True):
    w, h = max(2, int(rect.w)), max(2, int(rect.h))
    spr, pad = _panel_sprite(
        w, h, int(radius), tuple(fill),
        tuple(border) if border else None, bool(shadow),
    )
    surf.blit(spr, (int(rect.x) - pad, int(rect.y) - pad))


def bar(surf, rect, progress, color, track=(28, 40, 58), radius=None):
    r = pygame.Rect(rect)
    radius = r.h // 2 if radius is None else int(radius)
    pygame.draw.rect(surf, track, r, border_radius=radius)
    if progress > 0:
        fill = pygame.Rect(r.x, r.y, max(2, int(r.w * min(1.0, progress))), r.h)
        pygame.draw.rect(surf, color, fill, border_radius=radius)


def chip(surf, rect, text_value, color=C.TEXT, fill=C.PANEL_SOFT, border=None,
         size=13, bold=True, pad=12):
    panel(surf, rect, fill=fill, border=border, radius=rect.h // 2, shadow=False)
    text(surf, text_value, size, color, rect.center, "center", bold=bold)


# ---------------------------------------------------------------- emojis


@lru_cache(maxsize=320)
def emoji(ch: str, size: int) -> pygame.Surface:
    size = max(10, int(size))
    path = None
    for name in _EMOJI:
        candidate = os.path.join(FONT_DIR, name)
        if os.path.exists(candidate):
            path = candidate
            break
    if path:
        try:
            from PIL import Image, ImageDraw, ImageFont

            pil_font = ImageFont.truetype(path, size)
            pad = int(size * 0.55) + 4
            img = Image.new("RGBA", (size + pad * 2, size + pad * 2), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            draw.text((img.width // 2, img.height // 2 + 1), ch, font=pil_font,
                      embedded_color=True, anchor="mm")
            bbox = img.getbbox()
            if bbox:
                img = img.crop(bbox)
                return pygame.image.frombuffer(img.tobytes(), img.size, "RGBA").convert_alpha()
        except Exception:
            pass
    # sin fuente de color: letra como último recurso
    return font(int(size * 0.8), bold=True).render(ch, True, C.TEXT)


def emoji_at(surf, ch, size, center, alpha=255):
    spr = emoji(ch, size)
    if alpha < 255:
        spr = spr.copy()
        spr.set_alpha(alpha)
    surf.blit(spr, spr.get_rect(center=(int(center[0]), int(center[1]))))
    return spr.get_rect(center=(int(center[0]), int(center[1])))


# ---------------------------------------------------------------- brillos


@lru_cache(maxsize=128)
def _glow_sprite(radius, color, strength):
    radius = max(2, int(radius))
    size = radius * 2
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dist = np.sqrt((xx - radius + 0.5) ** 2 + (yy - radius + 0.5) ** 2) / max(1.0, radius - 1)
    a = np.clip(1.0 - dist, 0.0, 1.0)
    a = a * a * (3.0 - 2.0 * a) * strength
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    for i in range(3):
        arr[..., i] = np.clip(color[i] * a, 0, 255).astype(np.uint8)
    arr[..., 3] = np.clip(a * 255, 0, 255).astype(np.uint8)
    return pygame.image.frombuffer(arr.tobytes(), (size, size), "RGBA").convert_alpha()


def glow(surf, center, radius, color, strength=1.0, add=True):
    spr = _glow_sprite(int(max(2, radius)), tuple(color), round(float(strength), 2))
    flags = pygame.BLEND_RGBA_ADD if add else 0
    surf.blit(spr, spr.get_rect(center=(int(center[0]), int(center[1]))), special_flags=flags)


# ---------------------------------------------------------------- anillos


@lru_cache(maxsize=64)
def _ring_sprite(radius, width, color):
    ss = 3
    span = radius + width + 2
    size = span * 2 * ss
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.circle(surf, color, (size // 2, size // 2), radius * ss, width * ss)
    return pygame.transform.smoothscale(surf, (size // ss, size // ss))


def ring(surf, center, radius, color, width=4):
    spr = _ring_sprite(int(radius), max(1, int(width)), tuple(color))
    surf.blit(spr, spr.get_rect(center=(int(center[0]), int(center[1]))))


def arc(surf, center, radius, progress, color, width=5, start=-90):
    """Arco de progreso suave dibujado como puntos superpuestos."""
    if progress <= 0:
        return
    progress = min(1.0, progress)
    segments = max(8, int(120 * progress))
    last = None
    for i in range(segments + 1):
        ang = math.radians(start + 360.0 * progress * i / segments)
        p = (center[0] + math.cos(ang) * radius, center[1] + math.sin(ang) * radius)
        pygame.draw.circle(surf, color, (int(p[0]), int(p[1])), max(1, int(width / 2)))
        last = p
    if last:
        glow(surf, last, width * 3, color, 0.9)


# ---------------------------------------------------------------- fondo


@lru_cache(maxsize=4)
def background(size):
    w, h = int(size[0]), int(size[1])
    surf = pygame.Surface((w, h)).convert()
    for y in range(h):
        surf.fill(blend(C.BG_TOP, C.BG_BOTTOM, y / max(1, h - 1)), (0, y, w, 1))
    glow(surf, (int(w * 0.18), int(-h * 0.05)), int(w * 0.55), (20, 96, 88), 0.55)
    glow(surf, (int(w * 0.95), int(h * 1.05)), int(w * 0.5), (58, 38, 104), 0.6)
    glow(surf, (int(w * 0.6), int(h * 0.55)), int(w * 0.4), (18, 44, 74), 0.35)
    return surf


@lru_cache(maxsize=8)
def dim_overlay(size, alpha=180):
    surf = pygame.Surface((int(size[0]), int(size[1])), pygame.SRCALPHA)
    surf.fill((6, 10, 18, int(alpha)))
    return surf


@lru_cache(maxsize=4)
def camera_shade(size):
    """Veladura para que la cámara de fondo no compita con la interfaz."""
    w, h = int(size[0]), int(size[1])
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    surf.fill((10, 15, 26, 168))
    top = pygame.Surface((w, max(1, int(h * 0.26))), pygame.SRCALPHA)
    for y in range(top.get_height()):
        top.fill((5, 8, 14, int(90 * (1 - y / top.get_height()))), (0, y, w, 1))
    surf.blit(top, (0, 0))
    bottom = pygame.Surface((w, max(1, int(h * 0.3))), pygame.SRCALPHA)
    for y in range(bottom.get_height()):
        bottom.fill((4, 7, 12, int(120 * (y / bottom.get_height()))), (0, y, w, 1))
    surf.blit(bottom, (0, h - bottom.get_height()))
    return surf


# ---------------------------------------------------------------- carrito


def cart_basket_rect(area: pygame.Rect) -> pygame.Rect:
    bw = area.w * 0.74
    bh = area.h * 0.5
    return pygame.Rect(int(area.centerx - bw / 2), int(area.y + area.h * 0.22), int(bw), int(bh))


def draw_cart(surf, area: pygame.Rect, color, fill=(40, 120, 105), width=4, alpha=52):
    """Carrito de supermercado dibujado con primitivas."""
    b = cart_basket_rect(area)
    top_w = b.w
    bot_w = b.w * 0.82
    lw = max(2, int(width))
    layer = pygame.Surface((area.w, area.h), pygame.SRCALPHA)
    ox, oy = area.x, area.y

    def pts():
        return [
            (b.left - ox, b.top - oy),
            (b.right - ox, b.top - oy),
            (b.centerx + bot_w / 2 - ox, b.bottom - oy),
            (b.centerx - bot_w / 2 - ox, b.bottom - oy),
        ]

    pygame.draw.polygon(layer, (*fill, alpha), pts())
    pygame.draw.polygon(layer, (*color, 255), pts(), lw)

    # varillas
    for t in (0.25, 0.5, 0.75):
        x_top = b.left - ox + t * top_w
        x_bot = b.centerx - ox - bot_w / 2 + t * bot_w
        pygame.draw.line(layer, (*color, 150), (x_top, b.top - oy),
                         (x_bot, b.bottom - oy), max(1, lw - 2))
    y_mid = b.top - oy + (b.bottom - b.top) * 0.55
    half = top_w / 2 + (bot_w - top_w) / 2 * 0.55
    pygame.draw.line(layer, (*color, 150), (b.centerx - ox - half, y_mid),
                     (b.centerx - ox + half, y_mid), max(1, lw - 2))

    # manija
    hx = b.left - ox
    hy = b.top - oy
    pygame.draw.line(layer, (*color, 255), (hx + 4, hy + 2),
                     (hx - area.w * 0.11, hy - area.h * 0.19), lw)
    pygame.draw.line(layer, (*color, 255),
                     (hx - area.w * 0.11, hy - area.h * 0.19),
                     (hx - area.w * 0.02, hy - area.h * 0.19), lw)

    # ruedas
    wr = max(4, int(area.w * 0.036))
    wy = b.bottom - oy + wr + 2
    for wx in (b.centerx - ox - bot_w * 0.32, b.centerx - ox + bot_w * 0.32):
        pygame.draw.circle(layer, (*color, 255), (int(wx), int(wy)), wr, lw)
    # brillo
    pygame.draw.line(layer, (255, 255, 255, 46),
                     (b.left - ox + 10, b.top - oy + 5),
                     (b.centerx - ox + bot_w * 0.28, b.top - oy + 5), max(1, lw - 2))

    surf.blit(layer, (area.x, area.y))
    return b
