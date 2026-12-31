"""Exportación CSV de cada partida de Manos al Carrito.

Cada archivo representa un sujeto/partida y se guarda como
``registros/sujeto_01.csv``, ``sujeto_02.csv``, etc.

Cada fila es un cuadro del juego e incluye:

- eventos ocurridos en ese cuadro (captura, suelta, cancelación, victoria...);
- estado de la lista y de la puntuación;
- posición, estado y home de los 8 productos de la góndola;
- cursor y rasgos usados para capturar/soltar (dwell, arrastre, palma);
- los 21 landmarks de MediaPipe: x/y/z/visibilidad normalizados y x/y en
  coordenadas de pantalla, más promedios y punta del índice.

Se puede desactivar con ``--no-csv`` o cambiar la carpeta con ``--csv-dir``.
"""

from __future__ import annotations

import csv
import datetime as dt
import math
import re
from pathlib import Path

from . import config as C

CANTIDAD_LANDMARKS = 21
PALMA = (0, 5, 9, 13, 17)

COLUMNAS_BASE = [
    "sujeto",
    "sesion",
    "fecha_hora",
    "ronda",
    "estado",
    "t_sesion_s",
    "t_ronda_s",
    "cuadro",
    "fps",
    "eventos",
    "mano_presente",
    "mano_stamp_s",
    "cursor_x_px",
    "cursor_y_px",
    "mano_objetivo_x_px",
    "mano_objetivo_y_px",
    "mano_objetivo_x_norm",
    "mano_objetivo_y_norm",
    "mano_abierta",
    "mano_perdida_s",
    "dedos_extendidos",
    "mano_promedio_x",
    "mano_promedio_y",
    "mano_promedio_z",
    "mano_promedio_px",
    "mano_promedio_py",
    "palma_x",
    "palma_y",
    "indice_punta_x",
    "indice_punta_y",
    "dwell_frac",
    "dwell_s",
    "dwell_item",
    "arrastrando",
    "arrastre_s",
    "suelta_frac",
    "palma_s",
    "en_zona_carrito",
    "puntaje",
    "errores",
    "total_pedidos",
    "restantes",
    "lista",
    "lista_restante",
    "recogidos",
    "cesta_x",
    "cesta_y",
    "cesta_ancho",
    "cesta_alto",
]

COLUMNAS_ITEM = [
    f"item_{i:02d}_{campo}"
    for i in range(C.SHELF_SLOTS)
    for campo in ("pid", "en_lista", "restantes", "estado",
                  "x_px", "y_px", "home_x_px", "home_y_px", "escala")
]

COLUMNAS_LANDMARK = [
    f"lm_{i:02d}_{campo}"
    for i in range(CANTIDAD_LANDMARKS)
    for campo in ("x", "y", "z", "vis", "px", "py")
]

COLUMNAS = COLUMNAS_BASE + COLUMNAS_ITEM + COLUMNAS_LANDMARK

_PATRON_SUJETO = re.compile(r"^sujeto_(\d+)\.csv$")


def _num(valor, decimales: int = 3):
    """Número limpio para CSV; vacío si no es válido."""
    if valor is None:
        return ""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return ""
    if not math.isfinite(numero):
        return ""
    return round(numero, decimales)


def _txt(valor) -> str:
    """Texto de una celda, sin ; ni saltos que rompan el CSV leído a ojo."""
    if valor is None:
        return ""
    return str(valor).replace(";", "|").replace("\n", " ").replace("\r", " ")


def _lista(needs) -> str:
    try:
        pares = needs.items()
    except AttributeError:
        pares = needs
    return ";".join(f"{_txt(pid)}:{int(cant)}" for pid, cant in pares)


def _evento_txt(evt: dict) -> str:
    nombre = _txt(evt.get("nombre", evt.get("name", "")))
    extras = [f"{k}={_txt(v)}" for k, v in evt.items()
              if k not in ("nombre", "name")]
    return f"{nombre}({','.join(extras)})" if extras else nombre


def carpeta_por_defecto() -> Path:
    return Path(__file__).resolve().parent.parent / "registros"


def siguiente_sujeto(carpeta: Path) -> int:
    """Devuelve el próximo número libre mirando los CSV ya guardados."""
    carpeta = Path(carpeta)
    if not carpeta.exists():
        return 1
    mayor = 0
    for ruta in carpeta.glob("sujeto_*.csv"):
        coincide = _PATRON_SUJETO.match(ruta.name)
        if coincide:
            mayor = max(mayor, int(coincide.group(1)))
    return mayor + 1


def ruta_para(carpeta: Path, sujeto: int | None = None) -> Path:
    """Nombre ``sujeto_NN.csv`` sin sobrescribir archivos anteriores."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    numero = int(sujeto) if sujeto else siguiente_sujeto(carpeta)
    if numero < 1:
        raise ValueError("el número de sujeto debe ser positivo")
    while True:
        ruta = carpeta / f"sujeto_{numero:02d}.csv"
        if not ruta.exists():
            return ruta
        numero += 1


class Recorder:
    """Escribe un CSV por partida; cambia de archivo al reiniciar."""

    def __init__(self, carpeta=None, sujeto: int | None = None,
                 hz: float = 0.0, enabled: bool = True):
        self.carpeta = Path(carpeta) if carpeta else carpeta_por_defecto()
        self.hz = max(0.0, float(hz))
        self.enabled = bool(enabled)
        self._proximo = int(sujeto) if sujeto else None
        self._archivo = None
        self._writer = None
        self._ruta: Path | None = None
        self._sesion: int | None = None
        self._sujeto: int | None = None
        self._cuadro = 0
        self._ultimo_t = -1e9
        self._ultimo_juego = None

    @property
    def ruta(self) -> Path | None:
        return self._ruta

    def _abrir(self, sesion: int):
        if self._proximo is None:
            self._proximo = siguiente_sujeto(self.carpeta)
        self.carpeta.mkdir(parents=True, exist_ok=True)
        while True:
            ruta = self.carpeta / f"sujeto_{self._proximo:02d}.csv"
            if not ruta.exists():
                break
            self._proximo += 1
        self._archivo = ruta.open("w", newline="", encoding="utf-8-sig")
        self._writer = csv.DictWriter(self._archivo, fieldnames=COLUMNAS)
        self._writer.writeheader()
        self._ruta = ruta
        self._sesion = sesion
        self._sujeto = self._proximo
        self._proximo += 1
        self._cuadro = 0
        self._ultimo_t = -1e9
        print(f"[csv] sujeto {self._sujeto}: {ruta}")

    def _cerrar_archivo(self):
        if self._archivo is not None:
            try:
                self._archivo.close()
            except OSError:
                pass
        self._archivo = None
        self._writer = None

    def close(self):
        """Cierra el archivo actual y deja una fila final de resumen."""
        if self._ultimo_juego is not None and self._writer is not None:
            self._cuadro += 1
            self._escribir(self._ultimo_juego, None, self._cuadro,
                           [{"nombre": "fin_sesion"}])
        self._cerrar_archivo()
        if self._ruta is not None:
            print(f"[csv] guardado: {self._ruta}")
        self._ruta = None
        self._sesion = None

    def capture(self, juego, muestra=None):
        """Registra un cuadro si hay una partida en curso."""
        if not self.enabled:
            return
        sesion = int(getattr(juego, "session_id", 0) or 0)
        if sesion < 1 or juego.state == "intro":
            return

        if sesion != self._sesion:
            self._cerrar_archivo()
            self._abrir(sesion)

        self._ultimo_juego = juego
        eventos = list(getattr(juego, "events", []))
        juego.events.clear()

        if (self.hz > 0 and not eventos
                and juego.time - self._ultimo_t < 1.0 / self.hz):
            return
        if self.hz > 0:
            self._ultimo_t = juego.time

        self._cuadro += 1
        self._escribir(juego, muestra, self._cuadro, eventos)

    # ------------------------------------------------------------ fila
    def _escribir(self, juego, muestra, cuadro: int, eventos: list):
        fila = {columna: "" for columna in COLUMNAS}
        fila.update({
            "sujeto": self._sujeto or 0,
            "sesion": self._sesion or 0,
            "fecha_hora": dt.datetime.now().isoformat(timespec="milliseconds"),
            "ronda": juego.round_no,
            "estado": juego.state,
            "t_sesion_s": _num(juego.time),
            "t_ronda_s": _num(juego.elapsed),
            "cuadro": cuadro,
            "fps": _num(juego.fps, 1),
            "eventos": ";".join(_evento_txt(e) for e in eventos),
            "mano_presente": int(bool(juego.hand_present)),
            "cursor_x_px": _num(juego.cursor.x),
            "cursor_y_px": _num(juego.cursor.y),
            "mano_objetivo_x_px": _num(juego.hand_target.x),
            "mano_objetivo_y_px": _num(juego.hand_target.y),
            "mano_objetivo_x_norm": _num(juego.hand_target.x / max(1, juego.w)),
            "mano_objetivo_y_norm": _num(juego.hand_target.y / max(1, juego.h)),
            "mano_abierta": _num(juego.open_amount),
            "mano_perdida_s": _num(juego.lost_t),
            "dwell_frac": _num(juego.dwell),
            "dwell_s": _num(juego.dwell * C.DWELL_SELECT),
            "dwell_item": _txt(juego.dwell_item.pid if juego.dwell_item else ""),
            "arrastrando": _txt(juego.dragging.pid if juego.dragging else ""),
            "arrastre_s": _num(juego.drag_time),
            "suelta_frac": _num(juego.drop_hold),
            "palma_s": _num(juego.palm_t),
            "en_zona_carrito": int(juego.drop_rect.collidepoint(juego.cursor)),
            "puntaje": int(juego.score),
            "errores": int(juego.errors),
            "total_pedidos": int(juego.total),
            "restantes": int(sum(juego.needs.values())),
            "lista": _lista(juego.level.needs if juego.level else ()),
            "lista_restante": _lista(juego.needs),
            "recogidos": ";".join(_txt(p) for p in juego.collected),
            "cesta_x": int(juego.basket.x),
            "cesta_y": int(juego.basket.y),
            "cesta_ancho": int(juego.basket.w),
            "cesta_alto": int(juego.basket.h),
        })

        self._agregar_mano(fila, juego, muestra)

        por_slot = {item.slot: item for item in juego.items}
        original = dict(juego.level.needs) if juego.level else {}
        for i in range(C.SHELF_SLOTS):
            item = por_slot.get(i)
            if item is None:
                continue
            prefijo = f"item_{i:02d}_"
            fila[prefijo + "pid"] = _txt(item.pid)
            fila[prefijo + "en_lista"] = int(item.pid in original)
            fila[prefijo + "restantes"] = int(juego.needs.get(item.pid, 0))
            fila[prefijo + "estado"] = _txt(item.state)
            fila[prefijo + "x_px"] = _num(item.pos.x)
            fila[prefijo + "y_px"] = _num(item.pos.y)
            fila[prefijo + "home_x_px"] = _num(item.home.x)
            fila[prefijo + "home_y_px"] = _num(item.home.y)
            fila[prefijo + "escala"] = _num(item.scale)

        self._writer.writerow(fila)

    def _agregar_mano(self, fila: dict, juego, muestra):
        puntos = list(getattr(muestra, "landmarks", []) or []) if muestra else []
        vis = list(getattr(muestra, "visibilities", []) or []) if muestra else []
        fila["mano_stamp_s"] = _num(getattr(muestra, "stamp", None), 6) if muestra else ""
        fila["dedos_extendidos"] = (
            _num(getattr(muestra, "extended", 0.0)) if puntos else ""
        )

        if not puntos:
            return

        xs = [p[0] for p in puntos]
        ys = [p[1] for p in puntos]
        zs = [p[2] if len(p) > 2 else 0.0 for p in puntos]
        n = len(puntos)
        promedio_x = sum(xs) / n
        promedio_y = sum(ys) / n
        fila["mano_promedio_x"] = _num(promedio_x)
        fila["mano_promedio_y"] = _num(promedio_y)
        fila["mano_promedio_z"] = _num(sum(zs) / n)
        fila["mano_promedio_px"] = _num(promedio_x * juego.w)
        fila["mano_promedio_py"] = _num(promedio_y * juego.h)

        palma = [i for i in PALMA if i < n]
        if palma:
            fila["palma_x"] = _num(sum(xs[i] for i in palma) / len(palma))
            fila["palma_y"] = _num(sum(ys[i] for i in palma) / len(palma))
        if n > 8:
            fila["indice_punta_x"] = _num(xs[8])
            fila["indice_punta_y"] = _num(ys[8])

        for i in range(CANTIDAD_LANDMARKS):
            prefijo = f"lm_{i:02d}_"
            if i >= n:
                continue
            x, y = xs[i], ys[i]
            fila[prefijo + "x"] = _num(x)
            fila[prefijo + "y"] = _num(y)
            fila[prefijo + "z"] = _num(zs[i])
            fila[prefijo + "vis"] = _num(vis[i]) if i < len(vis) else ""
            fila[prefijo + "px"] = _num(x * juego.w)
            fila[prefijo + "py"] = _num(y * juego.h)


__all__ = [
    "COLUMNAS", "Recorder", "carpeta_por_defecto",
    "ruta_para", "siguiente_sujeto",
]
