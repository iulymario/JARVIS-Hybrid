"""Holographic globe built from projected curves; no 3D engine or fake telemetry."""
import math
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget
from jarvis_hybrid.config import CYAN, GOLD
from jarvis_hybrid.ui.operations import State


class AICore(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = State.IDLE
        self.phase = 0.0
        self.setMinimumSize(200, 205)
        self.setAccessibleName("AI Core — IDLE")
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.tick)
        # Unit sphere geometry is reused; only the projection rotates each frame.
        self.curves = []
        for latitude in (-1.2, -0.9, -0.6, -0.3, 0, 0.3, 0.6, 0.9, 1.2):
            self.curves.append([
                (math.cos(latitude) * math.sin(i * math.tau / 64),
                 math.sin(latitude), math.cos(latitude) * math.cos(i * math.tau / 64))
                for i in range(65)])
        for longitude in range(14):
            angle = longitude * math.pi / 14
            self.curves.append([
                (math.cos(i * math.tau / 64) * math.sin(angle),
                 math.sin(i * math.tau / 64),
                 math.cos(i * math.tau / 64) * math.cos(angle))
                for i in range(65)])

    def tick(self):
        if self.isVisible() and not self.window().isMinimized():
            speed = {State.IDLE: 0.008, State.THINKING: 0.026,
                     State.EXECUTING: 0.017, State.ERROR: 0.003, State.STOPPED: 0}
            self.phase += speed[self.state]
            self.update()

    def set_state(self, state):
        self.state = state
        self.setAccessibleName(f"AI Core — {state.value}")
        if state == State.STOPPED:
            self.timer.stop()
        elif self.isVisible():
            self.timer.start()
        self.update()

    def showEvent(self, event):
        if self.state != State.STOPPED:
            self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x, y = self.width() / 2, self.height() / 2
        radius = min(self.width() * 0.31, self.height() * 0.39)
        gold = self.state in {State.EXECUTING, State.ERROR, State.STOPPED}
        accent = QColor(GOLD if gold else CYAN)
        gradient = QRadialGradient(QPointF(x, y), radius * 1.7)
        glow = QColor(accent)
        glow.setAlpha(30 + int(10 * math.sin(self.phase * 2)))
        gradient.setColorAt(0, glow)
        gradient.setColorAt(1, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient)
        p.drawEllipse(QPointF(x, y), radius * 1.7, radius * 1.7)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 217, 255, 15), 1))
        for offset in range(-4, 5):
            p.drawLine(QPointF(0, y + offset * 30), QPointF(self.width(), y + offset * 30))
            p.drawLine(QPointF(x + offset * 45, 0), QPointF(x + offset * 45, self.height()))
        for alpha, width in ((15, 7), (30, 3), (170, 1)):
            line = QColor(accent)
            line.setAlpha(alpha)
            p.setPen(QPen(line, width))
            p.drawEllipse(QPointF(x, y), radius, radius)
        sine, cosine = math.sin(self.phase), math.cos(self.phase)
        for curve in self.curves:
            front, back = QPainterPath(), QPainterPath()
            previous_front = None
            previous = None
            for a, b, c in curve:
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
            p.setPen(QPen(QColor(0, 217, 255, 27), 0.7))
            p.drawPath(back)
            p.setPen(QPen(QColor(0, 217, 255, 130), 0.8))
            p.drawPath(front)
        # Elliptical orbital rings and deterministic decorative nodes.
        for i, tilt in enumerate((-13, 23, 70)):
            p.save()
            p.translate(x, y)
            p.rotate(tilt)
            r = radius * (1.30 + i * 0.05)
            color = QColor(GOLD if i == 1 or gold else CYAN)
            color.setAlpha(175 if self.state == State.THINKING else 95)
            p.setPen(QPen(color, 1.1))
            p.drawEllipse(QRectF(-r, -radius * 0.24, 2*r, radius * 0.48))
            for j in range(4):
                angle = self.phase * (2 + i) + j * math.tau / 4
                point = QPointF(r * math.cos(angle), radius * 0.24 * math.sin(angle))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color)
                p.drawEllipse(point, 2, 2)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.restore()
        for i in range(3):
            r = radius * (1.06 + 0.05 * i)
            color = QColor(GOLD if (self.state == State.THINKING and i == 1) or gold else CYAN)
            color.setAlpha(150 if self.state == State.THINKING else 75)
            p.setPen(QPen(color, 2 if i == 0 else 1))
            angle = int((self.phase * (35 if i % 2 else -30) + i * 120) * 16)
            p.drawArc(QRectF(x - r, y - r, 2 * r, 2 * r), angle, 65 * 16)
        # Text is branding, not an invented processing or voice signal.
        p.fillRect(QRectF(x-radius*0.7, y-24, radius*1.4, 48), QColor(5, 10, 18, 185))
        font = QFont("Segoe UI", 18, QFont.Weight.DemiBold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 5)
        p.setFont(font)
        p.setPen(QColor(CYAN))
        p.drawText(QRectF(x-radius, y-26, radius*2, 32), Qt.AlignmentFlag.AlignCenter, "JARVIS")
        font.setPointSize(8)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
        p.setFont(font)
        p.drawText(QRectF(x-radius, y+7, radius*2, 19), Qt.AlignmentFlag.AlignCenter, "AI CORE")
        p.end()
