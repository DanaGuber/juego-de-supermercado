"""Efectos de sonido sintetizados en memoria (sin archivos de audio)."""

from __future__ import annotations

import numpy as np
import pygame

SR = 44100


def _env(n: int, attack=0.005, release=0.06) -> np.ndarray:
    e = np.ones(n, dtype=np.float32)
    a = max(1, min(n, int(attack * SR)))
    r = max(1, min(n, int(release * SR)))
    e[:a] = np.linspace(0.0, 1.0, a, dtype=np.float32)
    e[-r:] = np.linspace(1.0, 0.0, r, dtype=np.float32)
    return e


def _tone(f0, f1, dur, kind="sine", vol=0.4, attack=0.004, release=0.05):
    n = max(1, int(SR * dur))
    t = np.arange(n, dtype=np.float32) / SR
    freq = np.linspace(float(f0), float(f1), n, dtype=np.float32)
    phase = 2.0 * np.pi * np.cumsum(freq) / SR
    if kind == "sine":
        wave = np.sin(phase)
    elif kind == "tri":
        wave = 2.0 / np.pi * np.arcsin(np.sin(phase))
    elif kind == "square":
        wave = np.sign(np.sin(phase)) * 0.6
    elif kind == "noise":
        wave = np.random.uniform(-1.0, 1.0, n)
    else:
        wave = np.sin(phase)
    return (wave * _env(n, attack, release) * vol).astype(np.float32)


def _cat(*parts):
    return np.concatenate([p for p in parts if p is not None])


def _silence(dur=0.01):
    return np.zeros(max(1, int(SR * dur)), dtype=np.float32)


def _mix(*parts):
    n = max(len(p) for p in parts)
    out = np.zeros(n, dtype=np.float32)
    for p in parts:
        out[: len(p)] += p
    return out


class Sfx:
    def __init__(self, enabled=True, volume=0.75):
        self.enabled = bool(enabled)
        self.volume = float(volume)
        self.ok = False
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        if not self.enabled:
            return
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=SR, size=-16, channels=2, buffer=512)
            self.ok = True
        except Exception:
            self.ok = False
            return
        try:
            self._build()
        except Exception:
            self.ok = False

    # ----------------------------------------------------------------
    def _sound(self, wave: np.ndarray) -> pygame.mixer.Sound:
        init = pygame.mixer.get_init() or (SR, -16, 2)
        channels = init[2]
        data = np.clip(wave * 32767.0, -32768, 32767).astype(np.int16)
        if channels == 2:
            data = np.ascontiguousarray(np.column_stack([data, data]))
        else:
            data = np.ascontiguousarray(data)
        return pygame.sndarray.make_sound(data)

    def _build(self):
        pick = _cat(
            _tone(560, 820, 0.085, "sine", 0.30),
            _tone(300, 200, 0.03, "noise", 0.05),
        )
        self.sounds["pick"] = self._sound(pick)

        place = _cat(
            _tone(440, 320, 0.10, "sine", 0.28),
            _tone(220, 160, 0.06, "tri", 0.12),
        )
        self.sounds["place"] = self._sound(place)

        good = _cat(
            _tone(880, 880, 0.10, "sine", 0.26),
            _silence(0.02),
            _mix(
                _tone(1318, 1318, 0.20, "sine", 0.22),
                _tone(1760, 1760, 0.20, "sine", 0.07),
            ),
        )
        self.sounds["good"] = self._sound(good)

        bad = _mix(
            _tone(190, 120, 0.24, "square", 0.22),
            _tone(140, 96, 0.24, "tri", 0.16),
        )
        self.sounds["bad"] = self._sound(bad)

        cancel = _tone(520, 300, 0.13, "sine", 0.20)
        self.sounds["cancel"] = self._sound(cancel)

        start = _cat(
            _tone(392, 392, 0.10, "sine", 0.18),
            _silence(0.03),
            _tone(587, 587, 0.12, "sine", 0.20),
        )
        self.sounds["start"] = self._sound(start)

        win = _cat(
            _tone(523.25, 523.25, 0.10, "sine", 0.22),
            _tone(659.25, 659.25, 0.10, "sine", 0.22),
            _tone(783.99, 783.99, 0.10, "sine", 0.22),
            _mix(
                _tone(1046.5, 1046.5, 0.55, "sine", 0.22),
                _tone(1568.0, 1568.0, 0.55, "sine", 0.06),
                _tone(523.25, 523.25, 0.55, "tri", 0.06),
            ),
        )
        self.sounds["win"] = self._sound(win)

    # ----------------------------------------------------------------
    def play(self, name: str, vol=1.0):
        if not self.ok or not self.enabled:
            return
        snd = self.sounds.get(name)
        if snd is None:
            return
        try:
            snd.set_volume(max(0.0, min(1.0, self.volume * vol)))
            snd.play()
        except Exception:
            pass
