"""Lightweight wireframe globe: a single painter at 25 frames per second."""
import math
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget
from jarvis_hybrid.config import CYAN, GOLD
from jarvis_hybrid.ui.operations import State


class AICore(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = State.IDLE
        self.phase = 0.0
        self.setMinimumSize(200, 230)
        self.setAccessibleName("AI Core — IDLE")
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def tick(self):
        if self.isVisible() and not self.window().isMinimized():
            self.phase += 0.018 if self.state == State.IDLE else 0.04
            self.update()

    def set_state(self, state):
        self.state = state
        self.setAccessibleName(f"AI Core — {state.value}")
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x, y = self.width() / 2, self.height() / 2
        radius = min(self.width(), self.height()) * 0.34
        gold = self.state in {State.EXECUTING, State.ERROR, State.STOPPED}
        accent = QColor(GOLD if gold else CYAN)
        gradient = QRadialGradient(QPointF(x, y), radius * 1.6)
        glow = QColor(accent)
        glow.setAlpha(20 + int(8 * math.sin(self.phase * 2)))
        gradient.setColorAt(0, glow)
        gradient.setColorAt(1, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient)
        p.drawEllipse(QPointF(x, y), radius * 1.6, radius * 1.6)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#163B4C"), 1))
        p.drawLine(QPointF(x - radius * 1.5, y), QPointF(x + radius * 1.5, y))
        p.drawLine(QPointF(x, y - radius * 1.45), QPointF(x, y + radius * 1.45))
        for alpha, width in ((15, 7), (30, 3), (170, 1)):
            line = QColor(accent)
            line.setAlpha(alpha)
            p.setPen(QPen(line, width))
            p.drawEllipse(QPointF(x, y), radius, radius)
        line = QColor(accent)
        line.setAlpha(100)
        p.setPen(QPen(line, 1))
        for latitude in (-0.72, -0.4, 0, 0.4, 0.72):
            r = radius * math.sqrt(1 - latitude * latitude)
            p.drawEllipse(QRectF(x - r, y + latitude * radius - r * 0.17, 2 * r, r * 0.34))
        for i in range(8):
            width = abs(math.cos(self.phase + i * math.pi / 8)) * radius
            p.drawEllipse(QRectF(x - width, y - radius, 2 * width, 2 * radius))
        for i in range(3):
            r = radius * (1.14 + 0.11 * i)
            color = QColor(GOLD if (self.state == State.THINKING and i == 1) or gold else CYAN)
            color.setAlpha(150 if self.state == State.THINKING else 75)
            p.setPen(QPen(color, 2 if i == 0 else 1))
            angle = int((self.phase * (35 if i % 2 else -30) + i * 120) * 16)
            p.drawArc(QRectF(x - r, y - r, 2 * r, 2 * r), angle, 65 * 16)
        p.setPen(QPen(accent, 2))
        p.drawEllipse(QPointF(x, y), 3, 3)
        p.end()
