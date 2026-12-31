"""Captura de cámara y detección de manos con MediaPipe Tasks.

La captura corre en su propio hilo para que la detección no bloquee el
video y el cursor reciba actualizaciones a la mayor tasa posible.
"""

from __future__ import annotations

import math
import os
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

try:
    import mediapipe as mp
except Exception:  # pragma: no cover
    mp = None

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "hand_landmarker.task"

# resolución interna para la detección (el video se muestra a tamaño completo)
PROCESS_W, PROCESS_H = 512, 288

CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20),
    (0, 17),
)

FINGERS = ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20))


@dataclass
class HandSample:
    present: bool = False
    x: float = 0.5
    y: float = 0.5
    open_amount: float = 0.0
    stamp: float = 0.0
    landmarks: list = field(default_factory=list)
    visibilities: list = field(default_factory=list)
    extended: float = 0.0
    fps: float = 0.0


def _angle(a, b, c) -> float:
    """Ángulo en b (grados) entre los segmentos b->a y b->c."""
    v1 = (a[0] - b[0], a[1] - b[1])
    v2 = (c[0] - b[0], c[1] - b[1])
    n1 = math.hypot(*v1)
    n2 = math.hypot(*v2)
    if n1 < 1e-6 or n2 < 1e-6:
        return 0.0
    cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(cos))


def _extended(pts, base, pip, tip) -> bool:
    straight = _angle(pts[base], pts[pip], pts[tip]) > 150.0
    wrist = pts[0]
    d_tip = math.hypot(pts[tip][0] - wrist[0], pts[tip][1] - wrist[1])
    d_pip = math.hypot(pts[pip][0] - wrist[0], pts[pip][1] - wrist[1])
    return straight and d_tip > d_pip * 1.06


def _ensure_model() -> Path:
    if MODEL_PATH.exists():
        return MODEL_PATH
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = MODEL_PATH.with_suffix(".part")
    urllib.request.urlretrieve(MODEL_URL, tmp)
    tmp.replace(MODEL_PATH)
    return MODEL_PATH


class HandTracker(threading.Thread):
    """Hilo que coordina cámara + detección y publica HandSample."""

    def __init__(self, camera: int = 0, width: int = 1280, height: int = 720,
                 mirror: bool = True):
        super().__init__(daemon=True, name="hand-tracker")
        self.camera_index = int(camera)
        self.width = int(width)
        self.height = int(height)
        self.mirror = bool(mirror)

        self.status = "starting"  # starting | running | camera_error | error
        self.detail = ""
        self._lock = threading.Lock()
        self._sample = HandSample()
        self._frame = None
        self._frame_id = 0
        self._fps = 0.0
        self._stop_evt = threading.Event()
        self._cap = None
        self._capture = None
        self._smooth = None
        self._smooth_open = 0.0

    # ------------------------------------------------------------ público
    def latest(self) -> HandSample:
        with self._lock:
            return self._sample

    def latest_frame(self):
        with self._lock:
            return self._frame, self._frame_id

    @property
    def fps(self) -> float:
        with self._lock:
            return self._fps

    def stop(self):
        self._stop_evt.set()

    def close(self):
        self.stop()
        if self.is_alive():
            self.join(timeout=2.0)
        if self._capture is not None and self._capture.is_alive():
            self._capture.join(timeout=1.0)
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None

    # ------------------------------------------------------------ interno
    def _open_camera(self):
        backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if os.name == "nt" else [cv2.CAP_ANY]
        for backend in backends:
            cap = cv2.VideoCapture(self.camera_index, backend)
            if cap is not None and cap.isOpened():
                return cap
            if cap is not None:
                cap.release()
        return None

    def _publish(self, sample: HandSample):
        with self._lock:
            self._sample = sample
            self._fps = sample.fps

    def run(self):
        if cv2 is None:
            self.status = "error"
            self.detail = "Falta OpenCV (pip install opencv-python)"
            return
        if mp is None:
            self.status = "error"
            self.detail = "Falta MediaPipe (pip install mediapipe)"
            return

        cap = self._open_camera()
        if cap is None:
            self.status = "camera_error"
            self.detail = "No se pudo abrir la cámara. ¿Está en uso por otra app?"
            return
        self._cap = cap
        self._configure_camera(cap)

        self._capture = threading.Thread(target=self._capture_loop, args=(cap,),
                                         name="camera-capture", daemon=True)
        self._capture.start()
        try:
            self._detect_loop()
        except Exception as exc:  # pragma: no cover
            self.status = "error"
            self.detail = f"{type(exc).__name__}: {exc}"
        finally:
            if self._cap is not None:
                try:
                    self._cap.release()
                except Exception:
                    pass

    @staticmethod
    def _configure_camera(cap):
        try:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            cap.set(cv2.CAP_PROP_FPS, 30)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        except Exception:
            pass

    def _capture_loop(self, cap):
        failures = 0
        while not self._stop_evt.is_set():
            ok, frame = cap.read()
            if not ok or frame is None:
                failures += 1
                if failures > 40:
                    self.status = "camera_error"
                    self.detail = "La cámara dejó de entregar imágenes."
                    self._stop_evt.set()
                    return
                time.sleep(0.01)
                continue
            failures = 0
            if self.mirror:
                frame = cv2.flip(frame, 1)
            with self._lock:
                self._frame = frame
                self._frame_id += 1

    def _detect_loop(self):
        model = _ensure_model()
        options = mp.tasks.vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.6,
            min_hand_presence_confidence=0.6,
            min_tracking_confidence=0.6,
        )
        landmarker = mp.tasks.vision.HandLandmarker.create_from_options(options)
        self.status = "running"

        last_frame_id = -1
        last_ts = 0
        frames = 0
        t0 = time.perf_counter()
        fps = 0.0
        try:
            while not self._stop_evt.is_set():
                with self._lock:
                    frame = self._frame
                    frame_id = self._frame_id
                if frame is None or frame_id == last_frame_id:
                    time.sleep(0.002)
                    continue
                last_frame_id = frame_id

                small = cv2.resize(frame, (PROCESS_W, PROCESS_H), interpolation=cv2.INTER_AREA)
                rgb = np.ascontiguousarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
                now = time.monotonic()
                ts = int(now * 1000)
                if ts <= last_ts:
                    ts = last_ts + 1
                last_ts = ts
                result = landmarker.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts
                )

                frames += 1
                span = time.perf_counter() - t0
                if span >= 0.75:
                    fps = frames / span
                    frames = 0
                    t0 = time.perf_counter()

                if result.hand_landmarks:
                    mano = result.hand_landmarks[0]
                    pts = [(lm.x, lm.y, lm.z) for lm in mano]
                    vis = [float(getattr(lm, "visibility", 1.0)) for lm in mano]
                    tip = pts[8]
                    extended = sum(1 for f in FINGERS if _extended(pts, *f)) / 4.0

                    if self._smooth is None:
                        sx, sy = tip[0], tip[1]
                    else:
                        px, py = self._smooth
                        dist = math.hypot(tip[0] - px, tip[1] - py)
                        alpha = 0.8 if dist > 0.035 else 0.42
                        sx = px + (tip[0] - px) * alpha
                        sy = py + (tip[1] - py) * alpha
                    self._smooth = (sx, sy)
                    self._smooth_open += (extended - self._smooth_open) * 0.45

                    self._publish(HandSample(
                        present=True,
                        x=max(-0.05, min(1.05, sx)),
                        y=max(-0.05, min(1.05, sy)),
                        open_amount=max(0.0, min(1.0, self._smooth_open)),
                        stamp=now,
                        landmarks=pts,
                        visibilities=vis,
                        extended=extended,
                        fps=fps,
                    ))
                else:
                    last = self._sample
                    self._publish(HandSample(
                        present=False,
                        x=last.x,
                        y=last.y,
                        open_amount=0.0,
                        stamp=now,
                        landmarks=[],
                        visibilities=[],
                        extended=0.0,
                        fps=fps,
                    ))
        finally:
            try:
                landmarker.close()
            except Exception:
                pass
