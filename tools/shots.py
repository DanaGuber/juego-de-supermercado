"""Genera capturas del juego sin cámara (para revisar el diseño).

Uso:  python tools/shots.py [carpeta]
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from handcart import config as C  # noqa: E402
from handcart import ui  # noqa: E402
from handcart.game import Game, RoundResult  # noqa: E402

W, H = 1280, 720


def feed(game: Game, seconds: float, pos=None, present=True, open_amount=0.0):
    nx, ny = (pos.x / game.w, pos.y / game.h) if pos else (0.5, 0.5)
    steps = max(1, int(seconds * 60))
    for _ in range(steps):
        game.set_hand(present, nx, ny, open_amount)
        game.update(1 / 60)


def shot(game: Game, path: Path):
    screen = pygame.display.get_surface()
    screen.blit(ui.background(screen.get_size()), (0, 0))
    game.draw(screen)
    pygame.image.save(screen, str(path))
    print("guardado", path)


def first_needed(game: Game):
    for item in game.items:
        if item.state == "shelf" and game.needs.get(item.pid, 0) > 0:
            return item
    return None


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs"
    out.mkdir(parents=True, exist_ok=True)

    pygame.init()
    pygame.display.set_mode((W, H))

    game = Game((W, H))
    game.set_status("mano detectada", "ok")
    feed(game, 0.4, pygame.Vector2(W * 0.5, H * 0.55), open_amount=0.25)
    shot(game, out / "01-intro.png")

    game.start()
    game.set_status("mano detectada", "ok")
    apple = first_needed(game)
    feed(game, 1.95, apple.home)
    shot(game, out / "02-dwell.png")

    feed(game, 1.3, apple.home)
    mid = apple.home.lerp(pygame.Vector2(*game.basket.center), 0.55)
    feed(game, 0.42, mid)
    shot(game, out / "03-drag.png")

    feed(game, 0.42, pygame.Vector2(*game.basket.center))
    shot(game, out / "04-cart.png")

    game.collected = [pid for pid, qty in game.level.needs for _ in range(qty)]
    game.needs = {pid: 0 for pid, _ in game.level.needs}
    game.elapsed = 42.4
    game.score = 500
    game.errors = 0
    game.state = "play"
    game._win()
    feed(game, 1.1, pygame.Vector2(*game.basket.center))
    shot(game, out / "05-win.png")

    # fin de partida (jugada 5 de 5)
    game.restart()
    game.round_no = C.ROUNDS
    game.history = [RoundResult(score=470 + 15 * i, time=36.0 + 3 * i, errors=i % 3,
                                stars=3 - (i % 3)) for i in range(C.ROUNDS - 1)]
    game.collected = [pid for pid, qty in game.level.needs for _ in range(qty)]
    game.needs = {pid: 0 for pid, _ in game.level.needs}
    game.elapsed = 41.0
    game.score = 500
    game.errors = 0
    game._win()
    feed(game, 1.1, pygame.Vector2(*game.basket.center))
    shot(game, out / "06-final.png")

    pygame.quit()


if __name__ == "__main__":
    main()
