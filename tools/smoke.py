"""Prueba de humo del juego, sin cámara ni ventana real.

Ejecutar:  python tools/smoke.py
"""

from __future__ import annotations

import csv
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402
from pygame import Vector2  # noqa: E402

from handcart import config as C  # noqa: E402
from handcart import ui  # noqa: E402
from handcart.game import Game  # noqa: E402
from handcart.recorder import COLUMNAS, Recorder  # noqa: E402
from handcart.tracking import HandSample  # noqa: E402

DT = 1 / 60


def feed(game, seconds, pos, present=True, open_amount=0.0):
    nx, ny = (pos.x / game.w, pos.y / game.h) if pos else (0.5, 0.5)
    for _ in range(max(1, int(seconds / DT))):
        game.set_hand(present, nx, ny, open_amount)
        game.update(DT)


def find(game, pid, state="shelf"):
    for item in game.items:
        if item.pid == pid and item.state == state:
            return item
    raise AssertionError(f"no encontré {pid} en estado {state}")


def wanted(game):
    """Primer producto de la lista al que todavía le faltan unidades."""
    return next(pid for pid in game.order if game.needs[pid] > 0)


def decoy(game):
    """Un producto de la góndola que NO está en la lista."""
    return next(i.pid for i in game.items
                if i.state == "shelf" and i.pid not in game.needs)


def grab(game, pid):
    item = find(game, pid)
    feed(game, 3.25, item.home)
    assert game.dragging is item, f"no agarré {pid}"
    return item


def drop_in_cart(game, pid):
    item = grab(game, pid)
    feed(game, 0.9, Vector2(*game.basket.center))
    assert game.dragging is None, f"no solté {pid}"
    return item


def finish_round(game):
    """Completa la lista de la jugada actual usando la mecánica real."""
    guard = 0
    while game.state == "play" and any(v > 0 for v in game.needs.values()):
        drop_in_cart(game, wanted(game))
        guard += 1
        assert guard <= 10, "la lista no termina"
    feed(game, 1.0, Vector2(*game.basket.center))


# ---------------------------------------------------------------- pruebas
def test_roll_level():
    seen_lists, seen_firsts = set(), set()
    for _ in range(400):
        lv = C.roll_level()
        pids = [pid for pid, _ in lv.needs]
        assert len(pids) == C.LIST_SIZE and len(set(pids)) == C.LIST_SIZE
        assert sum(1 for _, q in lv.needs if q == 2) == C.DOUBLES
        assert len(lv.shelf) == C.SHELF_SLOTS
        for pid, qty in lv.needs:
            assert lv.shelf.count(pid) == qty, "la góndola no trae lo justo"
        decoys = [p for p in lv.shelf if p not in pids]
        assert len(decoys) == C.SHELF_SLOTS - sum(q for _, q in lv.needs)
        assert all(p in C.CATALOG for p in lv.shelf)
        seen_lists.add(tuple(sorted(lv.needs)))
        seen_firsts.add(pids[0])
    assert len(seen_lists) > 50, f"poca variedad de listas: {len(seen_lists)}"
    assert len(seen_firsts) > 6, "el orden de las tarjetas no se mezcla"
    print(f"listas aleatorias OK  ({len(seen_lists)} combinaciones en 400 tiradas)")


def test_round_mechanics(game):
    # inicio con palma abierta
    assert game.state == "intro"
    feed(game, 1.2, Vector2(640, 360), open_amount=0.9)
    assert game.state == "play", f"no arrancó: {game.state}"
    assert game.round_no == 1 and game.history == []

    # agarrar con dwell y soltar sobre el carrito
    a = wanted(game)
    before = game.needs[a]
    drop_in_cart(game, a)
    assert game.needs[a] == before - 1, game.needs
    assert game.score == C.POINTS_GOOD, game.score

    # producto que no está en la lista
    snapshot = dict(game.needs)
    drop_in_cart(game, decoy(game))
    assert game.errors == 1, game.errors
    assert game.needs == snapshot

    # soltar fuera del carrito: vuelve a la góndola, sin penalizar
    pid = wanted(game)
    grab(game, pid)
    feed(game, 0.5, Vector2(game.w * 0.5, game.h * 0.36))
    feed(game, 0.35, Vector2(game.w * 0.5, game.h * 0.36), open_amount=0.95)
    assert game.dragging is None
    assert game.errors == 1, "cancelar no debe penalizar"
    feed(game, 1.0, Vector2(game.w * 0.5, game.h * 0.36))
    assert find(game, pid).state == "shelf", f"{pid} no volvió"

    # perder la mano mientras arrastra
    grab(game, wanted(game))
    feed(game, 1.2, Vector2(640, 360), present=False)
    assert game.dragging is None, "debería soltarse al perder la mano"
    assert game.errors == 1
    feed(game, 0.5, Vector2(640, 360), present=False)

    # completar la lista -> fin de la jugada 1 (no de la partida)
    finish_round(game)
    assert game.state == "won", game.state
    assert game.total == len(game.collected), (game.total, game.collected)
    assert len(game.history) == 1 and game.history[0].errors == 1
    assert game.final_score() > 0 and 1 <= game.stars() <= 3
    print("jugada 1 OK  (dwell, arrastre, error, cancelar, mano perdida, victoria)")


def test_session(game):
    # la palma no cuenta antes de END_PALM_DELAY y después avanza sola
    first_list = game.level.needs
    feed(game, 0.5, Vector2(*game.basket.center), open_amount=0.95)
    assert game.state == "won", "la palma no debería avanzar tan rápido"
    feed(game, 3.0, Vector2(*game.basket.center), open_amount=0.95)
    assert game.state == "play" and game.round_no == 2, (game.state, game.round_no)
    assert game.elapsed < 2.0 and game.score == 0 and game.errors == 0
    assert game.needs == dict(game.level.needs)
    assert all(i.state == "shelf" for i in game.items)
    assert len(game.items) == C.SHELF_SLOTS

    lists = [first_list, game.level.needs]
    feed(game, 0.3, Vector2(640, 360))

    # jugadas 2..5 completas
    while True:
        finish_round(game)
        if game.state == "final":
            break
        assert game.state == "won", game.state
        assert game.round_no < C.ROUNDS
        game.next_round()
        assert game.state == "play"
        lists.append(game.level.needs)
        assert game.first_pick is True, "el aviso inicial no debe repetirse"

    assert game.round_no == C.ROUNDS, game.round_no
    assert game.state == "final", game.state
    assert len(game.history) == C.ROUNDS
    assert game.session_score() == sum(r.score for r in game.history) > 0
    assert len(set(lists)) > 1, "las listas no cambian entre jugadas"
    print(f"partida OK  {C.ROUNDS} jugadas, puntaje total={game.session_score()}, "
          f"listas distintas={len(set(lists))}")

    # next_round() no hace nada en la pantalla final
    game.next_round()
    assert game.state == "final" and game.round_no == C.ROUNDS

    # la palma en la pantalla final reinicia la partida completa
    feed(game, 3.5, Vector2(640, 360), open_amount=0.95)
    assert game.state == "play" and game.round_no == 1 and game.history == []
    assert game.first_pick is False

    # R / restart a mitad de partida
    game.restart()
    assert game.state == "play" and game.round_no == 1 and game.elapsed == 0
    assert all(i.state == "shelf" for i in game.items)
    print("fin de partida y reinicio OK")


def test_drawing(game):
    screen = pygame.Surface((1024, 600))
    game.resize((1024, 600))
    screen.blit(ui.background((1024, 600)), (0, 0))
    game.draw(screen)
    game.state = "won"
    game.draw(screen)
    game.state = "final"
    game.history = game.history or []
    game.draw(screen)
    game.state = "intro"
    game.draw(screen)

    rect = ui.text(screen, "Góndola, carrito y corazón", 14, (255, 255, 255), (10, 10))
    assert rect.w > 100, rect
    apple = ui.emoji("🍎", 64)
    assert apple.get_width() > 20 and apple.get_height() > 20
    colors = pygame.surfarray.array3d(apple)
    red = int(((colors[:, :, 0] > 120) & (colors[:, :, 1] < 110)).sum())
    assert red > 100, f"el emoji parece no tener color (rojos={red})"
    assert pygame.font.get_init()
    print("dibujo, tipografías con acentos y emojis a color OK")


def test_recorder():
    """Un CSV por partida, con eventos, objetos y los 21 landmarks."""
    with tempfile.TemporaryDirectory() as temporal:
        recorder = Recorder(carpeta=temporal)
        game = Game((1280, 720))

        recorder.capture(game, None)  # en intro todavía no hay archivo
        assert recorder.ruta is None

        game.start()
        recorder.capture(game, None)
        primero = recorder.ruta
        assert primero is not None and primero.name == "sujeto_01.csv"

        muestra = HandSample(
            present=True, x=0.4, y=0.5, open_amount=0.2, stamp=1.0,
            landmarks=[(i / 20.0, 0.5, 0.01) for i in range(21)],
            visibilities=[0.9] * 21, extended=0.5,
        )
        game.set_hand(True, 0.4, 0.5, 0.2)
        game.update(DT)
        recorder.capture(game, muestra)

        game.restart()  # nueva partida => nuevo sujeto
        recorder.capture(game, None)
        segundo = recorder.ruta
        assert segundo is not None and segundo.name == "sujeto_02.csv"
        recorder.close()

        with primero.open(encoding="utf-8-sig", newline="") as archivo:
            filas = list(csv.DictReader(archivo))
        assert len(filas) == 2, len(filas)
        assert set(COLUMNAS).issubset(filas[0].keys())
        assert filas[0]["sujeto"] == "1"
        assert filas[0]["item_00_pid"]
        assert filas[1]["lm_20_vis"] == "0.9", filas[1]["lm_20_vis"]
        assert filas[1]["dedos_extendidos"] == "0.5"
        assert "inicio_sesion" in filas[0]["eventos"], filas[0]["eventos"]

        with segundo.open(encoding="utf-8-sig", newline="") as archivo:
            finales = list(csv.DictReader(archivo))
        assert len(finales) == 2, len(finales)
        assert finales[0]["sujeto"] == "2"
        assert "fin_sesion" in finales[-1]["eventos"]
    print("CSV por partida OK  (sujeto_01.csv, sujeto_02.csv, landmarks y eventos)")


def main():
    pygame.init()
    pygame.display.set_mode((1280, 720))
    test_roll_level()
    game = Game((1280, 720))
    test_round_mechanics(game)
    test_session(game)
    test_drawing(game)
    test_recorder()
    print("OK — lógica de 5 jugadas, listas aleatorias, emojis, textos y CSV verificados.")
    pygame.quit()


if __name__ == "__main__":
    main()
