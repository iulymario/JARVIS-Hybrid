"""Holographic globe built from projected curves; no 3D engine or fake telemetry."""
from __future__ import annotations

import math
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget
from jarvis_hybrid.ui.design import CYAN, GOLD, tint
from jarvis_hybrid.ui.operations import State


class AICore(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = State.IDLE
        self.phase = 0.0
        self._reduce_motion = False
        self.setMinimumSize(210, 210)
        self.setAccessibleName("AI Core — IDLE")
        self.timer = QTimer(self)
        self.timer.setInterval(45)
        self.timer.timeout.connect(self.tick)

        # Unit sphere geometry is reused; only the projection rotates each frame.
        self.curves = []
        for latitude in (-1.25, -0.95, -0.65, -0.35, 0, 0.35, 0.65, 0.95, 1.25):
            self.curves.append([
                (math.cos(latitude) * math.sin(i * math.tau / 64),
                 math.sin(latitude), math.cos(latitude) * math.cos(i * math.tau / 64))
                for i in range(65)])
        for longitude in range(16):
            angle = longitude * math.pi / 16
            self.curves.append([
                (math.cos(i * math.tau / 64) * math.sin(angle),
                 math.sin(i * math.tau / 64),
                 math.cos(i * math.tau / 64) * math.cos(angle))
                for i in range(65)])

        # 32 deterministic orbital particles
        self.particles = []
        for i in range(32):
            lat = ((i * 43) % 180 - 90) * math.pi / 180.0
            lon = (i * 137.5) * math.pi / 180.0
            dist = 1.12 + (i % 6) * 0.07
            self.particles.append((lat, lon, dist, (i % 3 != 0)))

    @property
    def reduce_motion(self) -> bool:
        return self._reduce_motion

    @reduce_motion.setter
    def reduce_motion(self, value: bool) -> None:
        self._reduce_motion = bool(value)
        if self._reduce_motion:
            self.timer.stop()
        elif self.state != State.STOPPED and self.isVisible():
            self.timer.start()
        self.update()

    def tick(self):
        if self._reduce_motion:
            return
        if self.isVisible() and not self.window().isMinimized():
            speed = {
                State.IDLE: 0.009,
                State.THINKING: 0.028,
                State.RESPONDING: 0.022,
                State.EXECUTING: 0.017,
                State.ERROR: 0.003,
                State.STOPPED: 0.0,
            }
            self.phase += speed.get(self.state, 0.009)
            self.update()

    def wheelEvent(self, event):
        # Decorative canvas has no zoom. Accept event to avoid bubbling to window.
        event.accept()

    def set_state(self, state):
        if isinstance(state, str):
            try:
                state = State(state)
            except ValueError:
                state = State.IDLE
        self.state = state
        self.setAccessibleName(f"AI Core — {state.value}")
        if state == State.STOPPED or self._reduce_motion:
            self.timer.stop()
        elif self.isVisible():
            self.timer.start()
        self.update()

    def showEvent(self, event):
        if self.state != State.STOPPED and not self._reduce_motion:
            self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x, y = self.width() / 2, self.height() / 2
        radius = min(self.width() * 0.40, self.height() * 0.46)
        gold = self.state in {State.EXECUTING, State.ERROR, State.STOPPED}
        accent = QColor(GOLD if gold else CYAN)

        # 1. Outer ambient radial aura with golden contrast nebula matching Imaginea A
        ambient = QRadialGradient(QPointF(x, y), radius * 1.95)
        glow_alpha = 30 if self._reduce_motion else int(38 + 16 * math.sin(self.phase * 2.2))
        outer_color = QColor(accent)
        outer_color.setAlpha(max(18, glow_alpha))
        ambient.setColorAt(0, outer_color)
        ambient.setColorAt(0.35, QColor(0, 190, 240, 22))
        ambient.setColorAt(0.65, QColor(243, 189, 56, 12))  # warm golden cosmic dust
        ambient.setColorAt(1, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ambient)
        p.drawEllipse(QPointF(x, y), radius * 1.95, radius * 1.95)

        # 2. Inner radiant core nucleus
        inner_core = QRadialGradient(QPointF(x, y), radius * 0.60)
        inner_alpha = 100 if self._reduce_motion else int(125 + 30 * math.sin(self.phase * 3.0))
        inner_core.setColorAt(0, QColor(230, 252, 255, inner_alpha if not gold else 80))
        inner_core.setColorAt(0.35, QColor(accent.red(), accent.green(), accent.blue(), 65))
        inner_core.setColorAt(1, QColor(0, 0, 0, 0))
        p.setBrush(inner_core)
        p.drawEllipse(QPointF(x, y), radius * 0.60, radius * 0.60)
        p.setBrush(Qt.BrushStyle.NoBrush)

        # 3. Fine background grid lines
        p.setPen(QPen(tint(CYAN, 14), 1))
        for offset in range(-4, 5):
            p.drawLine(QPointF(0, y + offset * 32), QPointF(self.width(), y + offset * 32))
            p.drawLine(QPointF(x + offset * 45, 0), QPointF(x + offset * 45, self.height()))

        # 4. Circular bounding rings with dual glow
        for alpha, width in ((20, 6), (45, 2.5), (200, 1)):
            line = QColor(accent)
            line.setAlpha(alpha)
            p.setPen(QPen(line, width))
            p.drawEllipse(QPointF(x, y), radius, radius)

        # 5. Wireframe 3D sphere curves & constellation star nodes
        sine, cosine = math.sin(self.phase), math.cos(self.phase)
        nodes_to_draw = []
        for c_idx, curve in enumerate(self.curves):
            front, back = QPainterPath(), QPainterPath()
            previous_front = None
            previous = None
            for pt_idx, (a, b, c) in enumerate(curve):
                horizontal = a * cosine + c * sine
                depth = c * cosine - a * sine
                vertical = b * 0.96 - depth * 0.22
                point = QPointF(x + horizontal * radius, y + vertical * radius)
                visible = depth > 0
                path = front if visible else back
                if previous_front is not visible:
                    path.moveTo(previous if previous is not None else point)
                path.lineTo(point)
                previous, previous_front = point, visible

                # Constellation star nodes on front wireframe intersections
                if visible and depth > 0.35 and pt_idx % 8 == 0 and c_idx % 2 == 0:
                    nodes_to_draw.append((point, depth))

            p.setPen(QPen(QColor(0, 150, 210, 40), 0.75))
            p.drawPath(back)
            p.setPen(QPen(QColor(0, 235, 255, 175), 1.05))
            p.drawPath(front)

        # Draw constellation star nodes
        for n_pt, n_depth in nodes_to_draw:
            n_alpha = int(180 + 75 * n_depth)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 240, 255, min(255, n_alpha)))
            p.drawEllipse(n_pt, 1.8, 1.8)
            p.setBrush(QColor(255, 255, 255, min(255, n_alpha + 20)))
            p.drawEllipse(n_pt, 0.9, 0.9)
        p.setBrush(Qt.BrushStyle.NoBrush)

        # 6. Ambient 3D floating particles
        for lat, lon, dist, is_cyan in self.particles:
            p_lon = lon + self.phase * (0.85 if is_cyan else -0.65)
            pa = math.cos(lat) * math.sin(p_lon) * dist
            pb = math.sin(lat) * dist
            pc = math.cos(lat) * math.cos(p_lon) * dist
            horizontal = pa * cosine + pc * sine
            depth = pc * cosine - pa * sine
            vertical = pb * 0.96 - depth * 0.22
            if depth > -0.35:
                pt = QPointF(x + horizontal * radius, y + vertical * radius)
                pt_col = QColor(CYAN if is_cyan and not gold else GOLD)
                alpha = int(150 + 95 * depth) if depth > 0 else 60
                pt_col.setAlpha(max(35, min(255, alpha)))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(pt_col)
                p.drawEllipse(pt, 1.6, 1.6)
                if depth > 0.4:
                    p.setBrush(QColor(255, 255, 255, 180))
                    p.drawEllipse(pt, 0.7, 0.7)
        p.setBrush(Qt.BrushStyle.NoBrush)

        # 7. Elliptical orbital rings and glowing orbital satellites
        # Orbit 0: Horizontal Cyan | Orbit 1: Tilted Amber/Gold | Orbit 2: Gyroscope Cyan
        for i, (tilt, is_gold_ring) in enumerate(((-8, False), (22, True), (68, False))):
            p.save()
            p.translate(x, y)
            p.rotate(tilt)
            r = radius * (1.38 + i * 0.08)
            color = QColor(GOLD if (is_gold_ring or gold or (self.state == State.RESPONDING and i == 2)) else CYAN)

            # Soft glow underlay for rings
            glow_col = QColor(color)
            glow_col.setAlpha(35 if self.state != State.THINKING else 60)
            p.setPen(QPen(glow_col, 4.0))
            p.drawEllipse(QRectF(-r, -radius * 0.26, 2 * r, radius * 0.52))

            # Crisp primary ring stroke
            ring_alpha = 210 if is_gold_ring else (190 if self.state == State.THINKING else 150)
            color.setAlpha(ring_alpha)
            p.setPen(QPen(color, 1.8 if is_gold_ring else 1.3))
            p.drawEllipse(QRectF(-r, -radius * 0.26, 2 * r, radius * 0.52))

            # Coordinate tick marks on the primary golden orbital ring
            if is_gold_ring:
                p.setPen(QPen(tint(color, 140), 1))
                for deg in range(0, 360, 15):
                    trad = deg * math.pi / 180.0
                    px = r * math.cos(trad)
                    py = radius * 0.26 * math.sin(trad)
                    p.drawLine(QPointF(px, py - 2.5), QPointF(px, py + 2.5))

            # Orbiting glowing satellite beads with bright corona
            for j in range(4 if is_gold_ring else 3):
                angle = self.phase * (2.0 + i * 0.7) + j * math.tau / (4 if is_gold_ring else 3)
                point = QPointF(r * math.cos(angle), radius * 0.26 * math.sin(angle))
                # Outer glow corona
                sat_glow = QColor(color)
                sat_glow.setAlpha(60)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(sat_glow)
                p.drawEllipse(point, 4.5, 4.5)
                # Satellite body
                p.setBrush(color)
                p.drawEllipse(point, 2.6, 2.6)
                # Bright white nucleus
                p.setBrush(QColor("#FFFFFF"))
                p.drawEllipse(point, 1.1, 1.1)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.restore()

        # 8. Dynamic orbit arcs
        for i in range(3):
            r = radius * (1.06 + 0.05 * i)
            color = QColor(GOLD if ((self.state in (State.THINKING, State.RESPONDING) and i == 1) or gold) else CYAN)
            color.setAlpha(175 if self.state in (State.THINKING, State.RESPONDING) else 90)
            p.setPen(QPen(color, 2 if i == 0 else 1.2))
            angle = int((self.phase * (36 if i % 2 else -32) + i * 120) * 16)
            p.drawArc(QRectF(x - r, y - r, 2 * r, 2 * r), angle, 68 * 16)

        # 9. Centered core badge with glowing typography and audio visualizer wave
        badge_w = min(self.width() * 0.75, radius * 1.48)
        badge_h = 58
        badge_rect = QRectF(x - badge_w / 2.0, y - badge_h / 2.0, badge_w, badge_h)

        p.fillRect(badge_rect, QColor(3, 9, 16, 220))
        p.setPen(QPen(tint(CYAN, 60), 1))
        p.drawRoundedRect(badge_rect, 7, 7)

        font = QFont("Segoe UI", 18, QFont.Weight.Bold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 5)
        p.setFont(font)
        p.setPen(QColor(CYAN))
        p.drawText(QRectF(x - radius, y - 28, radius * 2, 28), Qt.AlignmentFlag.AlignCenter, "JARVIS")

        font.setPointSize(8)
        font.setWeight(QFont.Weight.DemiBold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
        p.setFont(font)
        p.setPen(QColor(GOLD if gold else "#859BAE"))
        p.drawText(QRectF(x - radius, y + 2, radius * 2, 14), Qt.AlignmentFlag.AlignCenter, "AI CORE")

        # 10. Audio frequency equalizer visualizer (animated cyan/gold wave bars)
        bar_count = 13
        bar_spacing = 6.0
        center_idx = (bar_count - 1) / 2.0
        for b_i in range(bar_count):
            dist = abs(b_i - center_idx)
            max_h = 16.0 * (1.0 - dist * 0.09)
            if self.state == State.STOPPED or self._reduce_motion:
                osc = 0.12
            elif self.state == State.IDLE:
                osc = 0.28 + 0.32 * math.sin(self.phase * 2.2 + b_i * 0.5)
            elif self.state == State.THINKING:
                osc = 0.35 + 0.65 * abs(math.sin(self.phase * 5.0 + b_i * 0.9))
            elif self.state == State.RESPONDING:
                osc = 0.40 + 0.60 * abs(math.sin(self.phase * 4.2 + b_i * 0.75) * math.cos(self.phase * 1.8 + b_i * 0.3))
            elif self.state == State.EXECUTING:
                osc = 0.35 + 0.55 * abs(math.sin(self.phase * 3.5 + b_i * 0.6))
            else:  # ERROR
                osc = 0.20 + 0.20 * math.sin(self.phase * 1.5 + b_i)
            bh = max(2.5, max_h * osc)
            bx = x + (b_i - center_idx) * bar_spacing
            bar_gold = (gold or (self.state == State.RESPONDING and b_i % 3 == 0) or
                        (self.state == State.THINKING and b_i % 4 == 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(GOLD if bar_gold else CYAN))
            p.drawRoundedRect(QRectF(bx - 1.5, y + 20 - bh / 2.0, 3.0, bh), 1.5, 1.5)
        p.end()
