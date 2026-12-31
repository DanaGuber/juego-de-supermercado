"""Bucle principal, ventana y modos de ejecución."""

from __future__ import annotations

import argparse
import math
import os
import sys

import pygame

from . import config as C
from . import ui
from .audio import Sfx
from .game import Game
from .recorder import Recorder
from .tracking import CONNECTIONS, HandTracker


class DemoDriver:
    """Mano virtual para probar el juego sin cámara."""

    def __init__(self, game: Game):
        self.pos = pygame.Vector2(game.w * 0.5, game.h * 0.5)
        self.target = pygame.Vector2(self.pos)
        self.open = 0.0
        self.wait = 0.0

    def update(self, game: Game, dt: float):
        if game.state == "intro":
            self.pos.x += (game.w * 0.5 - self.pos.x) * 0.1
            self.pos.y += (game.h * 0.5 - self.pos.y) * 0.1
            game.set_hand(True, self.pos.x / game.w, self.pos.y / game.h, 0.95)
            return

        if game.state != "play":
            self.open = 0.0
            game.set_hand(True, self.pos.x / game.w, self.pos.y / game.h, 0.0)
            if game.state == "won":
                # entre jugadas: mira el resumen un momento y sigue
                self.wait += dt
                if self.wait > 1.8:
                    self.wait = 0.0
                    game.next_round()
            else:
                self.wait = 0.0
            return

        if game.dragging is not None:
            self.target = pygame.Vector2(game.basket.center)
        else:
            needed = [
                it for it in game.items
                if it.state == "shelf" and game.needs.get(it.pid, 0) > 0
            ]
            if needed:
                self.target = pygame.Vector2(needed[0].home)
            else:
                self.target = pygame.Vector2(game.w * 0.5, game.h * 0.82)

        self.pos += (self.target - self.pos) * (1.0 - math.exp(-dt * 5.0))
        self.open = 0.0
        game.set_hand(True, self.pos.x / game.w, self.pos.y / game.h, 0.0)


def _parse_args(argv):
    p = argparse.ArgumentParser(
        prog="manos-al-carrito",
        description="Juego de supermercado controlado con la mano (MediaPipe).",
    )
    p.add_argument("--camera", type=int, default=0, help="índice de cámara (0 por defecto)")
    p.add_argument("--no-camera", action="store_true", help="no abrir la cámara; usar el mouse")
    p.add_argument("--demo", action="store_true", help="mano virtual automática, sin cámara")
    p.add_argument("--mute", action="store_true", help="arrancar sin sonido")
    p.add_argument("--fullscreen", action="store_true", help="arrancar en pantalla completa")
    p.add_argument("--debug", action="store_true", help="mostrar fps y datos de la mano")
    p.add_argument("--csv-dir", default="", help="carpeta para los CSV (por defecto registros/)")
    p.add_argument("--sujeto", type=int, default=None,
                   help="número inicial de sujeto (por defecto sigue la numeración)")
    p.add_argument("--no-csv", action="store_true", help="no guardar el CSV de la partida")
    p.add_argument("--csv-hz", type=float, default=0.0,
                   help="máximo de filas por segundo; 0 guarda todos los cuadros")
    p.add_argument("--frames", type=int, default=0, help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    if args.sujeto is not None and args.sujeto < 1:
        p.error("--sujeto debe ser 1 o más")
    if args.csv_hz < 0:
        p.error("--csv-hz debe ser 0 o más")
    return args


def _frame_surface(frame, size):
    import cv2

    tw, th = int(size[0]), int(size[1])
    fh, fw = frame.shape[:2]
    scale = max(tw / fw, th / fh)
    nw, nh = max(tw, int(fw * scale + 0.5)), max(th, int(fh * scale + 0.5))
    resized = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
    x0, y0 = max(0, (nw - tw) // 2), max(0, (nh - th) // 2)
    crop = resized[y0:y0 + th, x0:x0 + tw]
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    return pygame.image.frombuffer(rgb, (tw, th), "RGB").copy()


def _draw_skeleton(screen, game, tracker):
    sample = tracker.latest()
    if not sample.landmarks:
        return
    k = game.k
    pts = [(int(x * game.w), int(y * game.h)) for x, y, _ in sample.landmarks]
    for a, b in CONNECTIONS:
        if a < len(pts) and b < len(pts):
            pygame.draw.line(screen, (30, 68, 60), pts[a], pts[b], max(1, int(2 * k)))
    for i, p in enumerate(pts):
        pygame.draw.circle(screen, (44, 92, 80), p, max(1, int(2 * k)))
    tip = pts[8]
    ui.glow(screen, tip, int(26 * k), C.MINT, 0.6)


def _status_for(tracker):
    if tracker is None:
        return "sin cámara · el mouse también juega", "error"
    if tracker.status == "camera_error":
        return "cámara no disponible · usá el mouse", "error"
    if tracker.status == "error":
        return "error de cámara · mirá la consola", "error"
    if tracker.status == "starting":
        return "iniciando cámara…", "wait"
    if tracker.latest().present:
        return "mano detectada", "ok"
    return "mostrá la mano a la cámara", "wait"


def main(argv=None):
    args = _parse_args(argv)
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    pygame.init()
    pygame.display.set_caption(C.WINDOW_TITLE)
    flags = pygame.RESIZABLE
    size = (C.WINDOW_W, C.WINDOW_H)
    screen = pygame.display.set_mode(size, flags, vsync=1)
    try:
        pygame.display.set_icon(ui.emoji("🛒", 64))
    except Exception:
        pass

    sfx = Sfx(enabled=not args.mute)
    tracker = None
    if not args.no_camera and not args.demo:
        tracker = HandTracker(camera=args.camera)
        tracker.start()
        print(f"[cámara] abriendo cámara {args.camera}…")

    game = Game(screen.get_size(), sfx=sfx)
    recorder = Recorder(carpeta=args.csv_dir or None, sujeto=args.sujeto,
                        hz=args.csv_hz, enabled=not args.no_csv)
    demo = DemoDriver(game) if args.demo else None
    if args.fullscreen:
        screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        game.resize(screen.get_size())

    clock = pygame.time.Clock()
    show_camera = not args.demo
    show_skeleton = True
    running = True
    last_status = None
    frame_count = 0

    while running:
        dt = clock.tick(60) / 1000.0
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.VIDEORESIZE:
                w = max(960, event.w)
                h = max(560, event.h)
                screen = pygame.display.set_mode((w, h), pygame.RESIZABLE, vsync=1)
                game.resize(screen.get_size())
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key in (pygame.K_SPACE, pygame.K_RETURN):
                    if game.state == "intro":
                        game.start()
                    elif game.state == "won":
                        game.next_round()
                    elif game.state == "final":
                        game.restart()
                elif event.key == pygame.K_r:
                    if game.state == "intro":
                        game.start()
                    else:
                        game.restart()
                elif event.key == pygame.K_p:
                    if game.state == "play":
                        game.state = "paused"
                    elif game.state == "paused":
                        game.state = "play"
                elif event.key == pygame.K_c:
                    show_camera = not show_camera
                elif event.key == pygame.K_h:
                    show_skeleton = not show_skeleton
                elif event.key == pygame.K_m:
                    sfx.enabled = not sfx.enabled
                    game.notify("Sonido " + ("activado" if sfx.enabled else "silenciado"))
                elif event.key == pygame.K_f:
                    if screen.get_flags() & pygame.FULLSCREEN:
                        screen = pygame.display.set_mode((C.WINDOW_W, C.WINDOW_H),
                                                         pygame.RESIZABLE, vsync=1)
                    else:
                        screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
                    game.resize(screen.get_size())
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if game.state == "intro":
                    game.start()
                elif game.state == "won":
                    game.next_round()
                elif game.state == "final":
                    game.restart()

        # ---------------------------------------------------- entrada
        sample = None
        if demo is not None:
            demo.update(game, dt)
        elif tracker is not None:
            sample = tracker.latest()
            if sample.present:
                game.set_hand(True, sample.x, sample.y, sample.open_amount)
            else:
                game.set_hand(False, 0.0, 0.0, 0.0)
            game.fps = tracker.fps
            if tracker.status in ("camera_error", "error"):
                mx, my = pygame.mouse.get_pos()
                game.set_hand(True, mx / max(1, screen.get_width()),
                              my / max(1, screen.get_height()), 0.0)
        else:
            mx, my = pygame.mouse.get_pos()
            game.set_hand(True, mx / max(1, screen.get_width()),
                          my / max(1, screen.get_height()), 0.0)
            game.fps = 0.0

        status, kind = _status_for(tracker)
        game.set_status(status, kind)
        if tracker is not None and tracker.status == "error" and tracker.detail != last_status:
            last_status = tracker.detail
            print(f"[cámara] {tracker.detail}")

        game.update(dt)
        recorder.capture(game, sample)

        # ---------------------------------------------------- dibujo
        screen_size = screen.get_size()
        painted = False
        if show_camera and tracker is not None:
            frame, _ = tracker.latest_frame()
            if frame is not None:
                screen.blit(_frame_surface(frame, screen_size), (0, 0))
                screen.blit(ui.camera_shade(screen_size), (0, 0))
                painted = True
        if not painted:
            screen.blit(ui.background(screen_size), (0, 0))
        if show_skeleton and tracker is not None:
            _draw_skeleton(screen, game, tracker)

        game.draw(screen)
        pygame.display.flip()

        frame_count += 1
        if args.frames and frame_count >= args.frames:
            running = False

    recorder.close()
    if tracker is not None:
        tracker.close()
    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
