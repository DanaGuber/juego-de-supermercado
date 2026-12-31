"""Ajustes generales, catálogo de productos y nivel del juego."""

from __future__ import annotations

import random
from dataclasses import dataclass

WINDOW_TITLE = "Manos al Carrito"
WINDOW_W = 1280
WINDOW_H = 720

# ---------------------------------------------------------------- paleta
INK = (8, 12, 20)
BG_TOP = (12, 19, 32)
BG_BOTTOM = (5, 9, 16)
PANEL = (16, 24, 38)
PANEL_SOFT = (23, 34, 52)
LINE = (54, 72, 100)
TEXT = (234, 242, 255)
MUTED = (140, 158, 185)
MINT = (52, 224, 176)
MINT_DIM = (28, 126, 103)
GOLD = (255, 198, 88)
CORAL = (255, 108, 112)
BLUE = (108, 168, 255)
PURPLE = (176, 150, 255)
DIM = (6, 10, 18, 172)

# ---------------------------------------------------------------- tiempos
DWELL_SELECT = 3.0      # segundos con el dedo apoyado para agarrar
DWELL_DECAY = 2.6       # qué tan rápido se pierde el progreso al salir
DROP_HOLD = 0.55        # segundos sobre el carrito para soltar
PALM_HOLD = 0.22        # segundos con la palma abierta para soltar
OPEN_THRESHOLD = 0.72   # 0..1, cuánto tiene que abrirse la mano
HAND_LOST_GRACE = 0.9   # segundos sin mano antes de soltar el objeto
DRAG_GRACE = 0.35       # evita soltar sin querer justo al agarrar

# ---------------------------------------------------------------- partida
ROUNDS = 5              # jugadas por partida; al terminar la última se acaba el juego
LIST_SIZE = 4           # productos distintos en cada lista de compra
DOUBLES = 1             # cuántos de esos productos piden 2 unidades
SHELF_SLOTS = 8         # tarjetas en la góndola (2 filas x 4)
END_PALM_DELAY = 1.2    # segundos de espera antes de aceptar la palma en pantallas finales
END_PALM_HOLD = 1.0     # segundos con la palma abierta para seguir

# ---------------------------------------------------------------- puntaje
POINTS_GOOD = 100
POINTS_BAD = 25
TIME_BONUS_BASE = 420
TIME_BONUS_RATE = 4.0

# ---------------------------------------------------------------- catálogo
@dataclass(frozen=True)
class Product:
    id: str
    name: str
    emoji: str
    tint: tuple[int, int, int]


CATALOG: dict[str, Product] = {
    "manzana": Product("manzana", "Manzana", "🍎", (255, 112, 112)),
    "banana": Product("banana", "Banana", "🍌", (255, 210, 96)),
    "leche": Product("leche", "Leche", "🥛", (140, 190, 255)),
    "pan": Product("pan", "Pan", "🍞", (232, 176, 116)),
    "queso": Product("queso", "Queso", "🧀", (255, 204, 92)),
    "atun": Product("atun", "Atún", "🥫", (120, 196, 216)),
    "detergente": Product("detergente", "Detergente", "🧴", (120, 228, 190)),
    "chocolate": Product("chocolate", "Chocolate", "🍫", (196, 146, 112)),
    "huevo": Product("huevo", "Huevos", "🥚", (246, 236, 214)),
    "zanahoria": Product("zanahoria", "Zanahoria", "🥕", (255, 160, 92)),
    "uva": Product("uva", "Uvas", "🍇", (172, 152, 255)),
    "papel": Product("papel", "Papel", "🧻", (208, 216, 234)),
}


@dataclass(frozen=True)
class Level:
    name: str
    needs: tuple[tuple[str, int], ...]
    shelf: tuple[str, ...]


LEVEL_NAME = "Compra rápida"


def roll_level(rng=random) -> Level:
    """Arma una lista de compra y una góndola nuevas al azar.

    - La lista tiene LIST_SIZE productos distintos (DOUBLES de ellos x2),
      en orden aleatorio.
    - La góndola trae justo las unidades pedidas más distractores que no
      están en la lista, todo mezclado.
    """
    if not 0 <= DOUBLES <= LIST_SIZE:
        raise ValueError("DOUBLES debe estar entre 0 y LIST_SIZE")
    ids = list(CATALOG)
    wanted = rng.sample(ids, LIST_SIZE)
    doubles = set(rng.sample(wanted, DOUBLES))
    needs = tuple((pid, 2 if pid in doubles else 1) for pid in wanted)

    units = [pid for pid, qty in needs for _ in range(qty)]
    fillers_n = SHELF_SLOTS - len(units)
    if fillers_n < 0:
        raise ValueError("SHELF_SLOTS es menor que las unidades de la lista")
    others = [pid for pid in ids if pid not in wanted]
    shelf = units + rng.sample(others, min(fillers_n, len(others)))
    rng.shuffle(shelf)
    return Level(name=LEVEL_NAME, needs=needs, shelf=tuple(shelf))
