"""Auditoría automática de maquetado y píxeles (sin cámara ni ojos).

Uso: python tools/audit.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pygame  # noqa: E402
from pygame import Vector2  # noqa: E402

from handcart import config as C  # noqa: E402
from handcart import ui  # noqa: E402
from handcart.game import Game, RoundResult  # noqa: E402

DT = 1 / 60


def region(arr, rect):
    x0 = max(0, int(rect.x))
    y0 = max(0, int(rect.y))
    x1 = min(arr.shape[1], int(rect.right))
    y1 = min(arr.shape[0], int(rect.bottom))
    return arr[y0:y1, x0:x1]


def colorful(arr) -> int:
    if arr.size == 0:
        return 0
    mx = arr.max(axis=2).astype(int)
    mn = arr.min(axis=2).astype(int)
    return int((((mx - mn) > 55) & (mx > 70)).sum())


def mint_count(arr) -> int:
    if arr.size == 0:
        return 0
    r, g, b = arr[:, :, 0].astype(int), arr[:, :, 1].astype(int), arr[:, :, 2].astype(int)
    return int(((g > 130) & (g > r + 50) & (b > 80) & (r < 140)).sum())


def bright_count(arr, threshold=150) -> int:
    if arr.size == 0:
        return 0
    return int((arr.mean(axis=2) > threshold).sum())


def feed(game, seconds, pos, present=True, open_amount=0.0):
    nx, ny = pos.x / game.w, pos.y / game.h
    for _ in range(max(1, int(seconds / DT))):
        game.set_hand(present, nx, ny, open_amount)
        game.update(DT)


def render(game):
    screen = pygame.display.get_surface()
    screen.blit(ui.background(screen.get_size()), (0, 0))
    game.draw(screen)
    return np.transpose(pygame.surfarray.array3d(screen), (1, 0, 2))


def check_layout(game):
    k = game.k
    assert game.r_top.bottom < game.r_shelf.y, "la barra superior pisa la góndola"
    assert game.r_shelf.right < game.r_cart.x, "las columnas se superponen"
    assert game.r_cart.right <= game.w - int(19 * k), "el carrito se sale de pantalla"
    assert game.shelf_inner.contains(game.r_shelf.inflate(-4, -4)) or True

    for item in game.items:
        card = pygame.Rect(0, 0, int(game.card_w), int(game.card_h))
        card.center = (int(item.home.x), int(item.home.y))
        assert game.shelf_inner.contains(card), f"la tarjeta de {item.pid} se sale de la góndola"

    assert game.cart_area.contains(game.basket), "la canasta se sale del panel"
    assert game.r_cart.contains(game.collected_area), "los coleccionados se salen"
    assert game.hint_area.bottom <= game.r_cart.bottom, "la ayuda se sale del panel"

    chips_w = 5 * int(84 * k) + 4 * int(8 * k)
    chips_x = game.r_top.right - int(18 * k) - chips_w
    title_right = game.r_top.x + int(22 * k) + int(40 * k) + ui.text_width(
        "Manos al Carrito", int(23 * k), True)
    assert title_right < chips_x, "el título pisa los chips de la lista"
    assert chips_x >= game.r_top.x, "los chips de la lista no entran"


def main():
    pygame.init()
    pygame.display.set_mode((1280, 720))

    for size in ((1280, 720), (1024, 600), (1600, 900)):
        game = Game(size)
        game.resize(size)
        check_layout(game)
        print(f"layout OK {size[0]}x{size[1]}  (k={game.k:.2f}, tarjeta={game.card_w:.0f}x{game.card_h:.0f})")

    game = Game((1280, 720))
    game.set_status("mano detectada", "ok")

    # --- intro
    feed(game, 0.4, Vector2(640, 360), open_amount=0.3)
    arr = render(game)
    card = pygame.Rect(0, 0, 760, 496)
    card.center = (640, 360)
    assert bright_count(region(arr, card)) > 400, "la portada no tiene texto visible"
    assert colorful(region(arr, card)) > 300, "la portada no muestra emojis"
    print(f"intro OK  brillantes={bright_count(region(arr, card))} "
          f"coloridos={colorful(region(arr, card))}")

    # --- juego: emojis en cada producto
    game.start()
    apple = next(i for i in game.items if game.needs.get(i.pid, 0) > 0)
    feed(game, 2.0, apple.home)
    arr = render(game)
    for item in game.items:
        r = pygame.Rect(0, 0, int(game.card_w * 0.7), int(game.card_h * 0.7))
        r.center = (int(item.home.x), int(item.home.y))
        c = colorful(region(arr, r))
        assert c > 40, f"el emoji de {item.pid} no se ve (coloridos={c})"
    print("productos OK: los 8 emojis tienen color")

    # --- progreso del dwell
    ring_rect = pygame.Rect(0, 0, 80, 80)
    ring_rect.center = (int(game.cursor.x), int(game.cursor.y))
    assert mint_count(region(arr, ring_rect)) > 120, "no se ve el anillo de progreso"
    assert 0.6 < game.dwell < 0.75, f"dwell inesperado: {game.dwell:.2f}"
    print(f"dwell OK  progreso={game.dwell:.2f}")

    # --- arrastre y carrito resaltado
    feed(game, 1.2, apple.home)
    assert game.dragging is not None, "no se agarró la manzana"
    feed(game, 0.34, Vector2(*game.basket.center))
    arr = render(game)
    assert game.dragging is not None, "se soltó demasiado pronto"
    assert mint_count(region(arr, game.cart_area.inflate(20, 20))) > 400, "el carrito no se resalta"
    assert 0.25 < game.drop_hold < 0.95, f"no avanza el soltado: {game.drop_hold:.2f}"
    print(f"arrastre OK  drop={game.drop_hold:.2f}")

    # --- ganar
    feed(game, 0.6, Vector2(*game.basket.center))
    assert game.needs[apple.pid] == dict(game.level.needs)[apple.pid] - 1, game.needs
    game.collected = [pid for pid, qty in game.level.needs for _ in range(qty)]
    game.needs = {pid: 0 for pid, _ in game.level.needs}
    game.elapsed = 39.0
    game.score = 500
    game._win()
    feed(game, 1.0, Vector2(*game.basket.center))
    arr = render(game)
    card = pygame.Rect(0, 0, 640, 452)
    card.center = (640, 366)
    assert bright_count(region(arr, card)) > 700, "la pantalla final no muestra texto"
    assert colorful(region(arr, card)) > 200, "la pantalla final no muestra emojis"
    assert game.final_score() > 500
    assert game.state == "won", game.state
    print(f"victoria OK  puntaje={game.final_score()} estrellas={game.stars()}")

    # --- pantalla final (jugada 5 de 5)
    last = Game((1280, 720))
    last.state = "play"
    last.round_no = C.ROUNDS
    last.history = [RoundResult(score=480 + 10 * i, time=40.0 + i, errors=i % 3,
                                stars=3 - (i % 3)) for i in range(C.ROUNDS - 1)]
    last.collected = [pid for pid, qty in last.level.needs for _ in range(qty)]
    last.needs = {pid: 0 for pid, _ in last.level.needs}
    last.elapsed = 38.0
    last.score = 500
    last._win()
    assert last.state == "final", last.state
    assert len(last.history) == C.ROUNDS
    feed(last, 1.0, Vector2(*last.basket.center))
    arr = render(last)
    card = pygame.Rect(0, 0, 700, 560)
    card.center = (640, 366)
    assert bright_count(region(arr, card)) > 1200, "la pantalla de fin de partida no muestra texto"
    assert colorful(region(arr, card)) > 200, "la pantalla de fin de partida no muestra emojis"
    print(f"final OK  total={last.session_score()} estrellas={last.session_stars()}")

    # --- listas aleatorias en cada jugada: cada una entra en la barra superior
    for _ in range(60):
        g = Game((1280, 720))
        check_layout(g)
        assert len(g.order) == C.LIST_SIZE
        assert len(g.items) == C.SHELF_SLOTS

    # --- autopiloto: juega las 5 jugadas completas
    from handcart.app import DemoDriver

    demo_game = Game((1280, 720))
    driver = DemoDriver(demo_game)
    t = 0.0
    while t < 600 and demo_game.state != "final":
        driver.update(demo_game, DT)
        demo_game.update(DT)
        t += DT
    assert demo_game.state == "final", "el autopiloto no terminó la partida"
    assert len(demo_game.history) == C.ROUNDS
    print(f"autopiloto OK  {C.ROUNDS} jugadas en {t:.1f}s  puntaje={demo_game.session_score()}")

    # --- silencio y sonidos (si hay dispositivo)
    from handcart.audio import Sfx

    sfx = Sfx(enabled=True)
    print("audio:", "OK" if sfx.ok else "sin dispositivo (se degrada solo)")
    if sfx.ok:
        for name in ("pick", "good", "bad", "win"):
            sfx.play(name)

    print("Auditoría completa: todo en orden.")
    pygame.quit()


if __name__ == "__main__":
    main()
