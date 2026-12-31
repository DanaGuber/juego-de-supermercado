"""Estado y dibujo del juego."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame
from pygame import Vector2

from . import config as C
from . import ui


@dataclass
class Item:
    pid: str
    slot: int
    home: Vector2
    pos: Vector2
    state: str = "shelf"  # shelf | lifted | to_shelf | to_cart | used
    scale: float = 1.0
    fly_to: Vector2 | None = None


@dataclass
class RoundResult:
    score: int
    time: float
    errors: int
    stars: int


@dataclass
class Particle:
    pos: Vector2
    vel: Vector2
    life: float
    max_life: float
    color: tuple
    size: float
    gravity: float = 0.0
    kind: str = "dot"


@dataclass
class Toast:
    msg: str
    color: tuple
    life: float = 2.1
    max_life: float = 2.1


def _fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


class Game:
    def __init__(self, size, sfx=None):
        self.sfx = sfx
        self.w, self.h = int(size[0]), int(size[1])
        self.k = 1.0
        self.state = "intro"
        self.hand_status = "sin cámara"
        self.hand_kind = "error"  # ok | wait | error
        self.fps = 0.0

        self.hand_present = False
        self.hand_target = Vector2(self.w / 2, self.h / 2)
        self.cursor = Vector2(self.w / 2, self.h / 2)
        self.open_amount = 0.0
        self.lost_t = 99.0

        self.time = 0.0
        self.elapsed = 0.0
        self.score = 0
        self.errors = 0
        self.collected: list[str] = []
        self.needs: dict[str, int] = {}
        self.order: list[str] = []
        self.total = 0

        self.level: C.Level | None = None
        self.round_no = 1
        self.history: list[RoundResult] = []
        self.advance = 0.0
        self.end_t = 0.0

        # Registro de eventos para el CSV (el exportador los vacía al leer).
        self.session_id = 0
        self.events: list[dict] = []

        self.dragging: Item | None = None
        self.dwell_item: Item | None = None
        self.dwell = 0.0
        self.drop_hold = 0.0
        self.palm_t = 0.0
        self.drag_time = 0.0
        self.intro_palm = 0.0
        self.pending_win = 0.0
        self.first_pick = False

        self.particles: list[Particle] = []
        self.confetti: list[Particle] = []
        self.toasts: list[Toast] = []
        self.shake = 0.0
        self.flash = 0.0

        self.items: list[Item] = []
        self.slots: list[Vector2] = []
        self._build_layout()
        self._reset_round()

    def _event(self, name: str, **datos):
        """Guarda un evento con marca de tiempo para el archivo CSV."""
        evt = {
            "t": round(self.time, 3),
            "t_ronda": round(self.elapsed, 3),
            "ronda": self.round_no,
            "nombre": name,
        }
        evt.update(datos)
        self.events.append(evt)
        self.events = self.events[-200:]

    # ------------------------------------------------------------ layout
    def resize(self, size):
        self.w, self.h = int(size[0]), int(size[1])
        self._build_layout()

    def _build_layout(self):
        w, h = self.w, self.h
        self.k = max(0.62, min(w / 1280.0, h / 720.0))
        k = self.k
        pad = int(20 * k)
        top_h = int(92 * k)
        gap = int(14 * k)

        self.r_top = pygame.Rect(pad, pad, w - pad * 2, top_h)
        shelf_h = h - (self.r_top.bottom + 14) - pad
        shelf_w = int((w - pad * 2) * 0.66)
        self.r_shelf = pygame.Rect(pad, self.r_top.bottom + 14, shelf_w, shelf_h)
        right_x = self.r_shelf.right + gap
        self.r_cart = pygame.Rect(right_x, self.r_shelf.y, w - pad - right_x, shelf_h)

        head = int(46 * k)
        inner = pygame.Rect(
            self.r_shelf.x + int(16 * k), self.r_shelf.y + head,
            self.r_shelf.w - int(32 * k), self.r_shelf.h - head - int(14 * k),
        )
        gx, gy = int(10 * k), int(16 * k)
        cw = (inner.w - gx * 3) / 4
        ch = (inner.h - gy) / 2
        self.card_w = min(cw - int(10 * k), int(168 * k))
        self.card_h = min(ch - int(12 * k), int(152 * k))
        self.slots = [
            Vector2(inner.x + c * (cw + gx) + cw / 2,
                    inner.y + r * (ch + gy) + ch - int(12 * k) - self.card_h / 2)
            for r in range(2) for c in range(4)
        ]
        self.shelf_inner = inner
        self.shelf_metrics = (cw, ch, gx, gy)

        cart_inner = pygame.Rect(
            self.r_cart.x + int(16 * k), self.r_cart.y + head + int(4 * k),
            self.r_cart.w - int(32 * k), self.r_cart.h - head - int(18 * k),
        )
        self.cart_area = pygame.Rect(
            cart_inner.x, cart_inner.y, cart_inner.w, int(cart_inner.h * 0.54)
        )
        self.collected_area = pygame.Rect(
            cart_inner.x, self.cart_area.bottom + int(6 * k),
            cart_inner.w, int(84 * k),
        )
        self.hint_area = pygame.Rect(
            cart_inner.x, self.collected_area.bottom + int(8 * k),
            cart_inner.w, max(10, cart_inner.bottom - (self.collected_area.bottom + 8 * k)),
        )
        self.basket = ui.cart_basket_rect(self.cart_area)
        self.drop_rect = self.basket.inflate(int(28 * k), int(26 * k))

        for item in self.items:
            if 0 <= item.slot < len(self.slots):
                item.home = self.slots[item.slot].copy()
                if item.state == "shelf":
                    item.pos = item.home.copy()

    # ------------------------------------------------------------ ronda
    def _new_session(self):
        """Empieza una partida nueva: jugada 1 de C.ROUNDS."""
        self.session_id += 1
        self.round_no = 1
        self.history = []
        self.first_pick = False
        self._reset_round()
        self._event("inicio_sesion", sesion=self.session_id)

    def _reset_round(self):
        """Prepara una jugada con lista de compra y góndola al azar."""
        self.level = C.roll_level()
        self.needs = {pid: qty for pid, qty in self.level.needs}
        self.order = [pid for pid, _ in self.level.needs]
        self.total = sum(self.needs.values())
        self.collected = []
        self.items = []
        for i, pid in enumerate(self.level.shelf):
            home = self.slots[i].copy() if i < len(self.slots) else Vector2(self.w / 2, self.h / 2)
            self.items.append(Item(pid=pid, slot=i, home=home, pos=home.copy()))
        self.dragging = None
        self.dwell_item = None
        self.dwell = 0.0
        self.drop_hold = 0.0
        self.palm_t = 0.0
        self.drag_time = 0.0
        self.elapsed = 0.0
        self.score = 0
        self.errors = 0
        self.pending_win = 0.0
        self.advance = 0.0
        self.end_t = 0.0
        self.particles.clear()
        self.confetti.clear()
        self.toasts.clear()
        self.shake = 0.0
        self.flash = 0.0

    def start(self):
        if self.state == "play":
            return
        self._new_session()
        self.state = "play"
        if self.sfx:
            self.sfx.play("start")

    def restart(self):
        """Reinicia la partida completa (vuelve a la jugada 1)."""
        self._new_session()
        self.state = "play"
        if self.sfx:
            self.sfx.play("start")

    def next_round(self):
        """Pasa a la siguiente jugada, con una lista nueva."""
        if self.state != "won":
            return
        self.round_no += 1
        self._reset_round()
        self.state = "play"
        self._event("inicio_ronda", ronda=self.round_no)
        if self.sfx:
            self.sfx.play("start")

    def _advance_screen(self):
        if self.state == "won":
            self.next_round()
        elif self.state == "final":
            self.restart()

    @property
    def is_last_round(self) -> bool:
        return self.round_no >= C.ROUNDS

    def set_hand(self, present: bool, nx: float, ny: float, open_amount: float = 0.0):
        self.hand_present = bool(present)
        if present:
            self.hand_target.x = nx * self.w
            self.hand_target.y = ny * self.h
            self.open_amount = max(0.0, min(1.0, open_amount))
            self.lost_t = 0.0
        else:
            self.open_amount = 0.0

    def set_status(self, text: str, kind: str):
        self.hand_status = text
        self.hand_kind = kind

    def notify(self, msg: str, color: tuple = C.MUTED):
        self._toast(msg, color)

    # ------------------------------------------------------------ update
    def update(self, dt: float):
        dt = min(0.05, max(0.0, dt))
        self.time += dt
        self.lost_t = 0.0 if self.hand_present else self.lost_t + dt
        self._update_cursor(dt)
        self._update_items(dt)
        self._update_fx(dt)
        self.shake = max(0.0, self.shake - dt * 2.2)
        self.flash = max(0.0, self.flash - dt * 3.0)

        if self.state == "intro":
            if self.hand_present and self.open_amount > C.OPEN_THRESHOLD:
                self.intro_palm += dt
                if self.intro_palm >= 1.0:
                    self.start()
            else:
                self.intro_palm = max(0.0, self.intro_palm - dt * 2.0)
        elif self.state == "play":
            self.elapsed += dt
            self._update_play(dt)
        elif self.state in ("won", "final"):
            self.end_t += dt
            if (self.end_t > C.END_PALM_DELAY and self.hand_present
                    and self.open_amount > C.OPEN_THRESHOLD):
                self.advance += dt / C.END_PALM_HOLD
                if self.advance >= 1.0:
                    self.advance = 0.0
                    self._advance_screen()
            else:
                self.advance = max(0.0, self.advance - dt * 2.0)

    def _update_cursor(self, dt):
        if not self.hand_present:
            return
        delta = self.hand_target - self.cursor
        if delta.length() > self.w * 0.4:
            self.cursor = self.hand_target.copy()
            return
        self.cursor += delta * (1.0 - math.exp(-dt * 26.0))

    def _update_play(self, dt):
        if self.dragging is None:
            self._update_dwell(dt)
        else:
            self._update_drag(dt)
        if self.pending_win > 0:
            self.pending_win -= dt
            if self.pending_win <= 0:
                self._win()

    def _update_dwell(self, dt):
        item = self._hovered()
        if item is not self.dwell_item:
            self.dwell_item = item
            self.dwell = 0.0
        if item is not None and self.hand_present:
            self.dwell += dt / C.DWELL_SELECT
            if self.dwell >= 1.0:
                self._pick(item)
        else:
            self.dwell = max(0.0, self.dwell - dt * C.DWELL_DECAY)

    def _update_drag(self, dt):
        self.drag_time += dt
        in_cart = self.drop_rect.collidepoint(self.cursor)
        if in_cart and self.hand_present:
            self.drop_hold = min(1.0, self.drop_hold + dt / C.DROP_HOLD)
            if self.drop_hold >= 1.0:
                self._drop()
                return
        else:
            self.drop_hold = max(0.0, self.drop_hold - dt * 2.6)

        if self.hand_present and self.open_amount >= C.OPEN_THRESHOLD \
                and self.drag_time > C.DRAG_GRACE:
            self.palm_t += dt
            if self.palm_t >= C.PALM_HOLD:
                self._drop()
                return
        else:
            self.palm_t = max(0.0, self.palm_t - dt)

        if not self.hand_present and self.lost_t > C.HAND_LOST_GRACE:
            self._cancel("Se te escapó…")

    def _hovered(self) -> Item | None:
        best, best_d = None, 1e18
        for item in self.items:
            if item.state != "shelf":
                continue
            dx = abs(self.cursor.x - item.home.x)
            dy = abs(self.cursor.y - item.home.y)
            if dx <= self.card_w * 0.52 and dy <= self.card_h * 0.58:
                d = dx * dx + dy * dy
                if d < best_d:
                    best, best_d = item, d
        return best

    # ------------------------------------------------------------ acciones
    def _pick(self, item: Item):
        item.state = "lifted"
        self.dragging = item
        self.drag_time = 0.0
        self.drop_hold = 0.0
        self.palm_t = 0.0
        self.dwell = 0.0
        self.dwell_item = None
        self._event("captura", pid=item.pid, slot=item.slot,
                    x=round(item.pos.x, 1), y=round(item.pos.y, 1))
        if self.sfx:
            self.sfx.play("pick")
        self._burst(item.pos, C.CATALOG[item.pid].tint, 10, 150)
        if not self.first_pick:
            self.first_pick = True
            self._toast("Llevalo al carrito y soltá 🛒", C.MINT)

    def _drop(self):
        item = self.dragging
        if item is None:
            return
        in_cart = self.drop_rect.collidepoint(self.cursor)
        self.dragging = None
        self.drop_hold = 0.0
        self.palm_t = 0.0
        if not in_cart:
            self._cancel("Llevalo hasta el carrito", item, "fuera_del_carrito")
            return

        product = C.CATALOG[item.pid]
        need = self.needs.get(item.pid, 0)
        if item.pid not in self.needs:
            self.errors += 1
            self.score = max(0, self.score - C.POINTS_BAD)
            self.shake = 0.6
            item.state = "to_shelf"
            item.fly_to = item.home.copy()
            self._toast(f"{product.emoji} no está en la lista", C.CORAL)
            self._event("suelta_incorrecta", pid=item.pid, slot=item.slot,
                        x=round(item.pos.x, 1), y=round(item.pos.y, 1),
                        puntaje=self.score, errores=self.errors)
            if self.sfx:
                self.sfx.play("bad")
        elif need <= 0:
            item.state = "to_shelf"
            item.fly_to = item.home.copy()
            self._toast(f"Ya tenés suficiente {product.emoji}", C.GOLD)
            self._event("suelta_duplicada", pid=item.pid, slot=item.slot,
                        x=round(item.pos.x, 1), y=round(item.pos.y, 1))
            if self.sfx:
                self.sfx.play("cancel")
        else:
            self.needs[item.pid] = need - 1
            self.collected.append(item.pid)
            self.score += C.POINTS_GOOD
            self.flash = 1.0
            item.state = "to_cart"
            item.fly_to = Vector2(self.basket.center)
            self._burst(self.basket.center, C.MINT, 22, 280)
            self._toast(f"+{C.POINTS_GOOD}  {product.name}", C.MINT)
            self._event("suelta_correcta", pid=item.pid, slot=item.slot,
                        x=round(item.pos.x, 1), y=round(item.pos.y, 1),
                        restantes=self.needs[item.pid], puntaje=self.score)
            if self.sfx:
                self.sfx.play("good")
            if all(v <= 0 for v in self.needs.values()):
                self.pending_win = 0.7

    def _cancel(self, msg: str, item: Item | None = None,
                motivo: str = "cancelacion"):
        if item is None:
            item = self.dragging
        self.dragging = None
        self.drop_hold = 0.0
        self.palm_t = 0.0
        if item is not None:
            item.state = "to_shelf"
            item.fly_to = item.home.copy()
            self._event("cancelacion", pid=item.pid, slot=item.slot,
                        motivo=motivo, mensaje=msg)
        if msg:
            self._toast(msg, C.GOLD)
        if self.sfx:
            self.sfx.play("cancel")

    def _win(self):
        if self.state in ("won", "final"):
            return
        self.history.append(RoundResult(
            score=self.final_score(), time=self.elapsed,
            errors=self.errors, stars=self.stars(),
        ))
        last = self.is_last_round
        self.state = "final" if last else "won"
        self._event("fin_ronda", ronda=self.round_no,
                    puntaje=self.final_score(), tiempo=round(self.elapsed, 3),
                    errores=self.errors, estrellas=self.stars(),
                    ultima=int(last))
        self.pending_win = 0.0
        self.advance = 0.0
        self.end_t = 0.0
        if self.sfx:
            self.sfx.play("win")
        colors = (C.MINT, C.GOLD, C.BLUE, C.CORAL, C.PURPLE)
        for _ in range(170 if last else 110):
            life = random.uniform(2.4, 4.2)
            self.confetti.append(Particle(
                pos=Vector2(random.uniform(0, self.w), random.uniform(-self.h * 0.4, -10)),
                vel=Vector2(random.uniform(-50, 50), random.uniform(110, 300)),
                life=life, max_life=life, color=random.choice(colors),
                size=random.uniform(4, 9), gravity=420, kind="rect",
            ))

    # ------------------------------------------------------------ efectos
    def _update_items(self, dt):
        for item in self.items:
            if item.state == "lifted":
                item.pos += (self.cursor - item.pos) * (1.0 - math.exp(-dt * 24.0))
                item.scale += (1.1 - item.scale) * (1.0 - math.exp(-dt * 14.0))
            elif item.state == "to_shelf":
                k = 1.0 - math.exp(-dt * 11.0)
                item.pos += (item.home - item.pos) * k
                item.scale += (1.0 - item.scale) * k
                if item.pos.distance_to(item.home) < 2.0:
                    item.pos = item.home.copy()
                    item.state = "shelf"
            elif item.state == "to_cart":
                target = item.fly_to or Vector2(self.basket.center)
                k = 1.0 - math.exp(-dt * 10.0)
                item.pos += (target - item.pos) * k
                item.scale += (0.18 - item.scale) * k
                if item.pos.distance_to(target) < 14.0:
                    item.state = "used"

    def _update_fx(self, dt):
        for p in self.particles:
            p.life -= dt
            p.pos += p.vel * dt
            p.vel.y += p.gravity * dt
        self.particles = [p for p in self.particles if p.life > 0]

        for p in self.confetti:
            p.life -= dt
            p.pos += p.vel * dt
            p.vel.y += p.gravity * dt
            p.vel.x *= 0.995
        self.confetti = [p for p in self.confetti if p.life > 0]

        for t in self.toasts:
            t.life -= dt
        self.toasts = [t for t in self.toasts if t.life > 0]

    def _burst(self, pos, color, count=14, power=240.0):
        for _ in range(count):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(0.25, 1.0) * power
            life = random.uniform(0.35, 0.85)
            self.particles.append(Particle(
                pos=Vector2(pos),
                vel=Vector2(math.cos(ang) * spd, math.sin(ang) * spd - 50),
                life=life, max_life=life, color=color,
                size=random.uniform(2.0, 4.5), gravity=520,
            ))
        self.particles = self.particles[-320:]

    def _toast(self, msg: str, color: tuple):
        self.toasts.append(Toast(msg=msg, color=color))
        self.toasts = self.toasts[-4:]

    # ------------------------------------------------------------ puntaje
    def time_bonus(self) -> int:
        return max(0, int(C.TIME_BONUS_BASE - self.elapsed * C.TIME_BONUS_RATE))

    def final_score(self) -> int:
        return max(0, self.score) + self.time_bonus()

    def session_score(self) -> int:
        return sum(r.score for r in self.history)

    def session_time(self) -> float:
        return sum(r.time for r in self.history)

    def session_errors(self) -> int:
        return sum(r.errors for r in self.history)

    def session_stars(self) -> int:
        return sum(r.stars for r in self.history)

    def stars(self) -> int:
        if self.errors == 0:
            return 3
        if self.errors <= 2:
            return 2
        return 1

    # ------------------------------------------------------------ dibujo
    def draw(self, screen):
        self._draw_shelf(screen)
        self._draw_cart_panel(screen)
        self._draw_top(screen)
        self._draw_items(screen)

        if self.flash > 0:
            ui.glow(screen, self.basket.center, int(180 * self.k),
                    C.MINT, 0.35 * self.flash)

        if self.state in ("won", "final"):
            screen.blit(ui.dim_overlay((self.w, self.h), 176), (0, 0))
            self._draw_confetti(screen)
            if self.state == "final":
                self._draw_final(screen)
            else:
                self._draw_win(screen)
        elif self.state == "intro":
            screen.blit(ui.dim_overlay((self.w, self.h), 186), (0, 0))
            self._draw_intro(screen)
        elif self.state == "paused":
            screen.blit(ui.dim_overlay((self.w, self.h), 168), (0, 0))
            self._draw_pause(screen)

        self._draw_particles(screen)
        self._draw_cursor(screen)
        self._draw_toasts(screen)
        self._draw_status(screen)

    # ---------------------------------------------------------- top bar
    def _draw_top(self, screen):
        k = self.k
        r = self.r_top
        ui.panel(screen, r, fill=(14, 21, 34, 242), border=C.LINE, radius=int(22 * k))

        title_x = r.x + int(22 * k)
        ui.emoji_at(screen, "🛒", int(30 * k), (title_x + int(15 * k), r.centery - int(9 * k)))
        ui.text(screen, "Manos al Carrito", int(23 * k), C.TEXT,
                (title_x + int(40 * k), r.y + int(14 * k)), bold=True)
        ui.label(screen, f"JUGADA {self.round_no}/{C.ROUNDS}  ·  {self.level.name.upper()}", int(9.5 * k),
                 C.MUTED, (title_x + int(41 * k), r.y + int(48 * k)), tracking=int(1.4 * k))

        n = len(self.order)
        chip_w = int(84 * k)
        chip_h = int(56 * k)
        gap = int(8 * k)
        total_w = n * chip_w + (n - 1) * gap
        cx = r.right - int(18 * k) - total_w
        cy = r.centery - chip_h // 2
        for i, pid in enumerate(self.order):
            rect = pygame.Rect(cx + i * (chip_w + gap), cy, chip_w, chip_h)
            rem = self.needs.get(pid, 0)
            done = rem <= 0
            fill = (26, 74, 63) if done else (26, 37, 55)
            border = C.MINT_DIM if done else C.LINE
            ui.panel(screen, rect, fill=fill, border=border, radius=int(16 * k), shadow=False)
            product = C.CATALOG[pid]
            ui.emoji_at(screen, product.emoji, int(27 * k),
                        (rect.x + int(25 * k), rect.centery), alpha=120 if done else 255)
            ui.text(screen, f"×{rem}", int(13 * k), C.MUTED if done else C.TEXT,
                    (rect.x + int(47 * k), rect.centery), "midleft", bold=True)
            if done:
                ui.text(screen, "✓", int(12 * k), C.MINT,
                        (rect.right - int(13 * k), rect.y + int(10 * k)), "center", bold=True)

        pill_w, pill_h = int(92 * k), int(44 * k)
        err_w = int(62 * k)
        gap2 = int(8 * k)
        px = cx - int(12 * k) - pill_w - gap2 - err_w
        py = r.centery - pill_h // 2
        if px > r.x + int(250 * k):
            rect = pygame.Rect(px, py, pill_w, pill_h)
            ui.panel(screen, rect, fill=(22, 32, 48), border=C.LINE,
                     radius=int(13 * k), shadow=False)
            ui.label(screen, "TIEMPO", int(7.5 * k), C.MUTED,
                     (rect.x + int(11 * k), rect.y + int(8 * k)), tracking=int(1.2 * k))
            ui.text(screen, _fmt_time(self.elapsed), int(15 * k), C.TEXT,
                    (rect.x + int(11 * k), rect.bottom - int(9 * k)), "bottomleft", bold=True)

            rect2 = pygame.Rect(px + pill_w + gap2, py, err_w, pill_h)
            ui.panel(screen, rect2, fill=(22, 32, 48), border=C.LINE,
                     radius=int(13 * k), shadow=False)
            ui.label(screen, "ERRORES", int(7.5 * k), C.MUTED,
                     (rect2.x + int(10 * k), rect2.y + int(8 * k)), tracking=int(1.0 * k))
            ui.text(screen, str(self.errors), int(15 * k), C.CORAL if self.errors else C.TEXT,
                    (rect2.x + int(10 * k), rect2.bottom - int(9 * k)), "bottomleft", bold=True)

    # ---------------------------------------------------------- góndola
    def _draw_shelf(self, screen):
        k = self.k
        r = self.r_shelf
        ui.panel(screen, r, fill=(13, 20, 33, 236), border=C.LINE, radius=int(20 * k))
        ui.label(screen, "GÓNDOLA", int(10.5 * k), C.MUTED,
                 (r.x + int(18 * k), r.y + int(15 * k)), tracking=int(1.8 * k))
        hint = "3 s con el índice" if self.dragging is None else "arrastrá al carrito"
        ui.text(screen, hint, int(10.5 * k), C.MINT if self.dragging else C.MUTED,
                (r.right - int(18 * k), r.y + int(14 * k)), "topright")

        cw, ch, gx, gy = self.shelf_metrics
        inner = self.shelf_inner
        for row in range(2):
            y = inner.y + row * (ch + gy) + ch - int(5 * k)
            board = pygame.Rect(inner.x - int(6 * k), int(y), inner.w + int(12 * k), int(9 * k))
            pygame.draw.rect(screen, (31, 45, 66), board, border_radius=int(5 * k))
            pygame.draw.line(screen, (67, 91, 124), (board.x + 6, board.y + 1),
                             (board.right - 6, board.y + 1), 1)

    def _draw_items(self, screen):
        for item in self.items:
            if item.state in ("shelf", "to_shelf"):
                self._draw_item(screen, item)
        for item in self.items:
            if item.state in ("lifted", "to_cart"):
                self._draw_item(screen, item)

    def _draw_item(self, screen, item):
        if item.state == "used":
            return
        k = self.k
        product = C.CATALOG[item.pid]
        w = max(20, self.card_w * item.scale)
        h = max(20, self.card_h * item.scale)
        rect = pygame.Rect(0, 0, int(w), int(h))
        rect.center = (int(item.pos.x), int(item.pos.y - (4 * k if item.state == "lifted" else 0)))

        hovered = item is self.dwell_item
        if item is self.dragging:
            fill = ui.blend(C.PANEL, product.tint, 0.22)
            border = C.MINT
        elif hovered:
            fill = ui.blend(C.PANEL, product.tint, 0.2)
            border = ui.blend(C.LINE, product.tint, 0.6)
        else:
            fill = ui.blend(C.PANEL, product.tint, 0.11)
            border = ui.blend(C.LINE, product.tint, 0.28)

        if item.state == "lifted":
            ui.glow(screen, rect.center, int(self.card_w * 1.05), product.tint, 0.4)
        ui.panel(screen, rect, fill=fill, border=border, radius=int(18 * k),
                 shadow=item.state != "to_cart")

        esize = int(min(66 * k * item.scale, h * 0.44))
        ui.emoji_at(screen, product.emoji, esize,
                    (rect.centerx, rect.centery - int(9 * k)))
        ui.text(screen, product.name, int(12 * k), C.MUTED,
                (rect.centerx, rect.bottom - int(17 * k)), "center", bold=True)

        if hovered and self.dwell > 0.01:
            bar_rect = pygame.Rect(rect.x + int(18 * k), rect.bottom - int(7 * k),
                                   rect.w - int(36 * k), max(2, int(3 * k)))
            ui.bar(screen, bar_rect, self.dwell, C.MINT, track=(44, 60, 82))

        rem = self.needs.get(item.pid, 0)
        if rem > 0 and item.state in ("shelf", "to_shelf") and item is not self.dragging:
            pygame.draw.circle(screen, C.MINT,
                               (rect.right - int(15 * k), rect.y + int(15 * k)),
                               max(2, int(3 * k)))

    # ---------------------------------------------------------- carrito
    def _draw_cart_panel(self, screen):
        k = self.k
        r = self.r_cart
        ui.panel(screen, r, fill=(13, 20, 33, 236), border=C.LINE, radius=int(20 * k))
        ui.label(screen, "CARRITO", int(10.5 * k), C.MUTED,
                 (r.x + int(18 * k), r.y + int(15 * k)), tracking=int(1.8 * k))
        ui.text(screen, f"{len(self.collected)}/{self.total}", int(12 * k), C.MINT,
                (r.right - int(18 * k), r.y + int(13 * k)), "topright", bold=True)

        dragging = self.dragging is not None
        over_cart = dragging and self.drop_rect.collidepoint(self.cursor)
        pulse = 0.5 + 0.5 * math.sin(self.time * 4.2)

        area = self.cart_area.copy()
        if self.shake > 0:
            area.x += int(math.sin(self.time * 64) * 12 * self.shake * k)
        if dragging:
            ui.glow(screen, (area.centerx, area.centery), int(area.w * 0.75),
                    C.MINT, 0.25 + 0.22 * pulse)
        color = C.MINT if dragging else ui.blend(C.MUTED, C.MINT, 0.3)
        alpha = 60 if dragging else 34
        if over_cart:
            alpha = 90
        self.basket = ui.draw_cart(screen, area, color, fill=(38, 128, 106),
                                   width=int(4 * k), alpha=alpha)

        if dragging:
            label = "SOLTÁ ACÁ" if over_cart else "LLEVALO AL CARRITO"
            col = C.MINT if over_cart else C.MUTED
            tw = ui.text_width(label, int(10 * k), True) + int(28 * k)
            pill = pygame.Rect(0, 0, tw, int(28 * k))
            pill.center = (area.centerx, self.basket.top - int(26 * k))
            ui.panel(screen, pill, fill=(18, 42, 40) if over_cart else (24, 34, 50),
                     border=C.MINT_DIM if over_cart else C.LINE,
                     radius=pill.h // 2, shadow=False)
            ui.text(screen, label, int(10 * k), col, pill.center, "center", bold=True)
            if self.drop_hold > 0:
                bar_rect = pygame.Rect(pill.x + int(10 * k), pill.bottom + int(5 * k),
                                       pill.w - int(20 * k), max(2, int(3 * k)))
                ui.bar(screen, bar_rect, self.drop_hold, C.MINT)

        ca = self.collected_area
        ui.label(screen, "EN EL CARRITO", int(8 * k), (92, 108, 132),
                 (ca.x, ca.y), tracking=int(1.4 * k))
        if self.collected:
            gap = int(30 * k)
            start = ca.centerx - (len(self.collected) - 1) * gap / 2
            for i, pid in enumerate(self.collected):
                ui.emoji_at(screen, C.CATALOG[pid].emoji, int(24 * k),
                            (start + i * gap, ca.y + int(36 * k)))
        else:
            ui.text(screen, "Todavía está vacío", int(12 * k), (90, 104, 126),
                    (ca.x, ca.y + int(32 * k)), "midleft")

        ha = self.hint_area
        if ha.h > int(50 * k):
            ui.panel(screen, ha, fill=(20, 30, 46), border=(38, 53, 76),
                     radius=int(14 * k), shadow=False)
            rows = (
                ("☝️", "Apoyá el índice 3 s"),
                ("🖐️", "Abrí la palma para soltar"),
                ("🛒", "o esperá medio segundo"),
            )
            ry = ha.y + int(12 * k)
            for icon, msg in rows:
                ui.emoji_at(screen, icon, int(16 * k), (ha.x + int(18 * k), ry + int(9 * k)))
                ui.text(screen, msg, int(10.5 * k), C.MUTED,
                        (ha.x + int(34 * k), ry + int(9 * k)), "midleft")
                ry += int(30 * k)
                if ry > ha.bottom - int(8 * k):
                    break

    # ---------------------------------------------------------- cursor
    def _draw_cursor(self, screen):
        if not (self.hand_present or self.lost_t < 0.5):
            return
        k = self.k
        pos = (int(self.cursor.x), int(self.cursor.y))
        active = self.hand_present
        col = C.GOLD if self.dragging else C.MINT
        pulse = 0.5 + 0.5 * math.sin(self.time * 6.0)
        ui.glow(screen, pos, int((38 + 7 * pulse) * k), col, 0.62 if active else 0.22)
        pygame.draw.circle(screen, (255, 255, 255), pos, max(3, int(5 * k)))
        pygame.draw.circle(screen, col, pos, max(5, int(7 * k)), max(1, int(2 * k)))

        if self.dragging:
            ui.ring(screen, pos, int(24 * k), ui.blend(C.LINE, C.MINT, 0.5),
                    max(2, int(3 * k)))
            if self.drop_hold > 0:
                ui.arc(screen, pos, int(30 * k), self.drop_hold, C.MINT, max(4, int(5 * k)))
            if self.palm_t > 0:
                ui.arc(screen, pos, int(38 * k), self.palm_t / C.PALM_HOLD, C.GOLD,
                       max(3, int(4 * k)))
        else:
            ui.ring(screen, pos, int(26 * k), (46, 62, 84), max(2, int(3 * k)))
            if self.dwell > 0:
                ui.arc(screen, pos, int(26 * k), self.dwell, C.MINT, max(4, int(6 * k)))

    # ---------------------------------------------------------- adornos
    def _draw_particles(self, screen):
        for p in self.particles:
            t = max(0.0, p.life / p.max_life)
            if p.kind == "rect":
                size = max(1, int(p.size * (0.6 + 0.4 * t)))
                rect = pygame.Rect(int(p.pos.x), int(p.pos.y), size, int(size * 1.6))
                pygame.draw.rect(screen, p.color, rect, border_radius=2)
            else:
                r = max(1, int(p.size * t))
                ui.glow(screen, p.pos, r * 3, p.color, 0.5 * t)
                pygame.draw.circle(screen, p.color, (int(p.pos.x), int(p.pos.y)), r)

    def _draw_confetti(self, screen):
        for p in self.confetti:
            t = max(0.0, min(1.0, p.life / p.max_life))
            size = max(2, int(p.size * (0.5 + 0.5 * t)))
            rect = pygame.Rect(int(p.pos.x), int(p.pos.y), size, int(size * 1.5))
            pygame.draw.rect(screen, p.color, rect, border_radius=2)

    def _draw_toasts(self, screen):
        k = self.k
        y = self.h - int(72 * k)
        for toast in reversed(self.toasts):
            width = ui.text_width(toast.msg, int(12.5 * k), True) + int(38 * k)
            rect = pygame.Rect(0, 0, width, int(38 * k))
            rect.center = (self.w // 2, int(y))
            ui.panel(screen, rect, fill=(19, 28, 43, 246),
                     border=ui.blend(C.LINE, toast.color, 0.35),
                     radius=rect.h // 2, shadow=False)
            pygame.draw.circle(screen, toast.color,
                               (rect.x + int(15 * k), rect.centery), max(2, int(4 * k)))
            ui.text(screen, toast.msg, int(12.5 * k), C.TEXT,
                    (rect.x + int(27 * k), rect.centery), "midleft", bold=True)
            y -= rect.h + int(8 * k)

    def _draw_status(self, screen):
        k = self.k
        col = {"ok": C.MINT, "wait": C.GOLD, "error": C.CORAL}.get(self.hand_kind, C.MUTED)
        x = int(24 * k)
        y = self.h - int(8 * k)
        pygame.draw.circle(screen, col, (x, y - int(4 * k)), max(2, int(3 * k)))
        ui.text(screen, self.hand_status, int(9.5 * k), C.MUTED,
                (x + int(10 * k), y), "bottomleft")
        if self.fps > 0:
            ui.text(screen, f"{int(self.fps)} fps", int(9.5 * k), (78, 92, 116),
                    (self.w - int(22 * k), y), "bottomright")

    # ---------------------------------------------------------- pantallas
    def _draw_intro(self, screen):
        k = self.k
        cw = min(int(760 * k), self.w - int(60 * k))
        chh = min(int(496 * k), self.h - int(40 * k))
        card = pygame.Rect(0, 0, cw, chh)
        card.center = (self.w // 2, self.h // 2)
        ui.panel(screen, card, fill=(15, 23, 38, 246),
                 border=ui.blend(C.LINE, C.MINT, 0.32), radius=int(26 * k))

        ui.emoji_at(screen, "🛒", int(46 * k), (card.centerx, card.y + int(48 * k)))
        ui.text(screen, "Manos al Carrito", int(33 * k), C.TEXT,
                (card.centerx, card.y + int(78 * k)), "midtop", bold=True)
        ui.text(screen, f"{C.ROUNDS} jugadas, {C.ROUNDS} listas distintas, una sola mano.", int(13.5 * k), C.MUTED,
                (card.centerx, card.y + int(120 * k)), "midtop")

        steps = (
            ("1", "Mostrá la mano a la cámara", "La punta del índice es tu cursor."),
            ("2", "Apoyá el índice 3 segundos", "sobre un producto de la lista."),
            ("3", "Arrastralo hasta el carrito", "Soltá abriendo la palma."),
        )
        y = card.y + int(158 * k)
        for num, title, desc in steps:
            pygame.draw.circle(screen, (28, 40, 58),
                               (card.x + int(66 * k), y + int(15 * k)), int(15 * k))
            pygame.draw.circle(screen, C.MINT_DIM,
                               (card.x + int(66 * k), y + int(15 * k)),
                               int(15 * k), max(1, int(1.5 * k)))
            ui.text(screen, num, int(13 * k), C.MINT,
                    (card.x + int(66 * k), y + int(14 * k)), "center", bold=True)
            ui.text(screen, title, int(14.5 * k), C.TEXT,
                    (card.x + int(94 * k), y), bold=True)
            ui.text(screen, desc, int(11.5 * k), C.MUTED,
                    (card.x + int(94 * k), y + int(21 * k)))
            y += int(52 * k)

        status_col = {"ok": C.MINT, "wait": C.GOLD, "error": C.CORAL}.get(self.hand_kind, C.MUTED)
        pill = pygame.Rect(0, 0, int(330 * k), int(30 * k))
        pill.center = (card.centerx, card.y + int(346 * k))
        ui.panel(screen, pill, fill=(20, 29, 44),
                 border=ui.blend(C.LINE, status_col, 0.4),
                 radius=pill.h // 2, shadow=False)
        pygame.draw.circle(screen, status_col,
                           (pill.x + int(17 * k), pill.centery), max(2, int(3.5 * k)))
        ui.text(screen, self.hand_status, int(11 * k), status_col,
                (pill.x + int(28 * k), pill.centery), "midleft", bold=True)

        cta_y = card.bottom - int(72 * k)
        if self.hand_kind == "ok":
            ui.emoji_at(screen, "🖐️", int(22 * k), (card.centerx - int(132 * k), cta_y))
            ui.text(screen, "Abrí la palma para empezar", int(14 * k), C.TEXT,
                    (card.centerx - int(114 * k), cta_y), "midleft", bold=True)
            ui.bar(screen, pygame.Rect(card.centerx - int(136 * k), cta_y + int(16 * k),
                                       int(272 * k), max(3, int(4 * k))),
                   self.intro_palm, C.MINT)
        else:
            ui.text(screen, "ESPACIO o clic para empezar", int(14 * k), C.TEXT,
                    (card.centerx, cta_y), "center", bold=True)
        ui.text(screen, "también podés usar el mouse si no hay cámara", int(9.5 * k),
                (108, 122, 146), (card.centerx, card.bottom - int(30 * k)), "center")

    def _draw_pause(self, screen):
        k = self.k
        card = pygame.Rect(0, 0, int(380 * k), int(190 * k))
        card.center = (self.w // 2, self.h // 2)
        ui.panel(screen, card, fill=(16, 24, 39, 246), border=C.LINE, radius=int(24 * k))
        ui.text(screen, "PAUSA", int(26 * k), C.TEXT,
                (card.centerx, card.centery - int(20 * k)), "center", bold=True)
        ui.text(screen, "P para seguir · R para reiniciar la partida", int(12 * k), C.MUTED,
                (card.centerx, card.centery + int(26 * k)), "center")

    def _draw_advance_cta(self, screen, card, text_y, label):
        """Llamado a la acción de las pantallas finales (palma, espacio o clic)."""
        k = self.k
        if self.hand_kind == "ok":
            ui.emoji_at(screen, "🖐️", int(20 * k), (card.centerx - int(150 * k), text_y))
            ui.text(screen, f"Abrí la palma · {label}", int(13 * k), C.TEXT,
                    (card.centerx - int(132 * k), text_y), "midleft", bold=True)
            ui.bar(screen, pygame.Rect(card.centerx - int(150 * k), text_y + int(16 * k),
                                       int(300 * k), max(3, int(4 * k))),
                   self.advance, C.MINT)
        else:
            ui.text(screen, f"ESPACIO o clic · {label}", int(13 * k), C.TEXT,
                    (card.centerx, text_y), "center", bold=True)

    def _draw_win(self, screen):
        k = self.k
        cw = min(int(640 * k), self.w - int(60 * k))
        chh = min(int(452 * k), self.h - int(40 * k))
        card = pygame.Rect(0, 0, cw, chh)
        card.center = (self.w // 2, self.h // 2 + int(6 * k))
        ui.panel(screen, card, fill=(16, 24, 39, 248),
                 border=ui.blend(C.LINE, C.GOLD, 0.45), radius=int(28 * k))

        ui.emoji_at(screen, "🎉", int(44 * k), (card.centerx, card.y + int(48 * k)))
        ui.text(screen, "¡LISTA COMPLETA!", int(30 * k), C.GOLD,
                (card.centerx, card.y + int(76 * k)), "midtop", bold=True)
        ui.text(screen, f"JUGADA {self.round_no} DE {C.ROUNDS} · {self.level.name.upper()}",
                int(9.5 * k), C.MUTED, (card.centerx, card.y + int(118 * k)), "midtop")

        stars = self.stars()
        total_w = int(3 * 46 * k)
        for i in range(3):
            x = card.centerx - total_w // 2 + int(23 * k) + i * int(46 * k)
            ui.text(screen, "★", int(38 * k), C.GOLD if i < stars else (58, 71, 94),
                    (x, card.y + int(150 * k)), "center")
        ui.text(screen, {3: "¡Sin errores!", 2: "Muy bien", 1: "Lista completa"}[stars],
                int(10.5 * k), C.MUTED, (card.centerx, card.y + int(184 * k)), "midtop")

        bonus = self.time_bonus()
        stats = (
            ("TIEMPO", _fmt_time(self.elapsed)),
            ("ERRORES", str(self.errors)),
            ("PUNTAJE", str(self.final_score())),
        )
        col_w = int(cw * 0.26)
        sy = card.y + int(222 * k)
        for i, (name, value) in enumerate(stats):
            x = card.centerx + (i - 1) * int(col_w * 1.15)
            ui.label(screen, name, int(8.5 * k), C.MUTED, (x, sy),
                     tracking=int(1.4 * k), anchor="center")
            ui.text(screen, value, int(22 * k), C.TEXT,
                    (x, sy + int(30 * k)), "center", bold=True)

        ui.text(screen, f"+{bonus} de bonus por tiempo", int(10.5 * k), C.MINT,
                (card.centerx, card.y + int(292 * k)), "midtop")

        gap = int(30 * k)
        start = card.centerx - max(0, self.total - 1) * gap / 2
        for i, pid in enumerate(self.collected):
            ui.emoji_at(screen, C.CATALOG[pid].emoji, int(24 * k),
                        (start + i * gap, card.y + int(330 * k)))

        self._draw_advance_cta(screen, card, card.bottom - int(58 * k),
                               f"jugada {self.round_no + 1} de {C.ROUNDS}")
        ui.text(screen, "R reinicia la partida   ·   ESC para salir", int(9.5 * k),
                (108, 122, 146), (card.centerx, card.bottom - int(18 * k)), "center")

    def _draw_final(self, screen):
        k = self.k
        cw = min(int(700 * k), self.w - int(60 * k))
        chh = min(int(560 * k), self.h - int(40 * k))
        card = pygame.Rect(0, 0, cw, chh)
        card.center = (self.w // 2, self.h // 2 + int(6 * k))
        ui.panel(screen, card, fill=(16, 24, 39, 248),
                 border=ui.blend(C.LINE, C.GOLD, 0.5), radius=int(28 * k))
        cx = card.centerx

        ui.emoji_at(screen, "🏆", int(44 * k), (cx, card.y + int(46 * k)))
        ui.text(screen, "¡PARTIDA COMPLETA!", int(30 * k), C.GOLD,
                (cx, card.y + int(74 * k)), "midtop", bold=True)
        ui.text(screen, f"{len(self.history)} JUGADAS · {self.level.name.upper()}",
                int(9.5 * k), C.MUTED, (cx, card.y + int(114 * k)), "midtop")

        ui.label(screen, "PUNTAJE TOTAL", int(8.5 * k), C.MUTED,
                 (cx, card.y + int(150 * k)), tracking=int(1.4 * k), anchor="center")
        ui.text(screen, str(self.session_score()), int(40 * k), C.GOLD,
                (cx, card.y + int(182 * k)), "center", bold=True)

        stats = (
            ("TIEMPO TOTAL", _fmt_time(self.session_time())),
            ("ERRORES", str(self.session_errors())),
            ("ESTRELLAS", f"{self.session_stars()}/{3 * max(1, len(self.history))}"),
        )
        col_w = int(cw * 0.26)
        sy = card.y + int(226 * k)
        for i, (name, value) in enumerate(stats):
            x = cx + (i - 1) * int(col_w * 1.15)
            ui.label(screen, name, int(8.5 * k), C.MUTED, (x, sy),
                     tracking=int(1.4 * k), anchor="center")
            ui.text(screen, value, int(19 * k), C.TEXT,
                    (x, sy + int(26 * k)), "center", bold=True)

        row_h = int(30 * k)
        ry = card.y + int(296 * k)
        for i, res in enumerate(self.history):
            row = pygame.Rect(cx - int(300 * k), ry + i * row_h, int(600 * k), row_h - int(5 * k))
            ui.panel(screen, row, fill=(20, 30, 46), border=None,
                     radius=row.h // 2, shadow=False)
            yy = row.centery
            ui.text(screen, f"Jugada {i + 1}", int(11.5 * k), C.MUTED,
                    (row.x + int(18 * k), yy), "midleft", bold=True)
            for j in range(3):
                ui.text(screen, "★", int(13 * k),
                        C.GOLD if j < res.stars else (58, 71, 94),
                        (cx - int(120 * k) + j * int(17 * k), yy), "center")
            ui.text(screen, _fmt_time(res.time), int(11.5 * k), C.TEXT,
                    (cx + int(20 * k), yy), "center")
            ui.text(screen, f"{res.errors} err.", int(11.5 * k),
                    C.CORAL if res.errors else C.MUTED, (cx + int(105 * k), yy), "center")
            ui.text(screen, f"{res.score} pts", int(11.5 * k), C.TEXT,
                    (row.right - int(18 * k), yy), "midright", bold=True)

        self._draw_advance_cta(screen, card, card.bottom - int(58 * k), "jugar de nuevo")
        ui.text(screen, "ESC para salir", int(9.5 * k), (108, 122, 146),
                (cx, card.bottom - int(18 * k)), "center")
