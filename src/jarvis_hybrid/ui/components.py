"""Reusable, lightweight HUD surfaces. All content remains ordinary Qt widgets."""
import math
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget
from jarvis_hybrid.ui.design import PANEL, CYAN, GOLD, tint


def label(text, name=None):
    result = QLabel(text)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setWordWrap(True)
    result.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    result.setMinimumHeight(18)
    if name:
        result.setObjectName(name)
    return result


class HUDPanel(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("hudPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def wheelEvent(self, event):
        if self.property('stationaryCore'):
            event.accept()
        else:
            super().wheelEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, cut = self.width() - 1, self.height() - 1, 10
        outline = QPainterPath(QPointF(cut, 1))
        for x, y in ((w-cut, 1), (w, cut), (w, h-cut), (w-cut, h),
                     (cut, h), (1, h-cut), (1, cut)):
            outline.lineTo(x, y)
        outline.closeSubpath()

        # Dark glass gradient
        gradient = QLinearGradient(0, 0, 0, h)
        gradient.setColorAt(0, QColor("#040E18"))
        gradient.setColorAt(0.5, QColor("#030910"))
        gradient.setColorAt(1, QColor("#05111D"))
        painter.fillPath(outline, gradient)

        is_hero = bool(self.property('hero') or self.property('stationaryCore'))

        # Outer subtle frame
        border_color = QColor("#D49A24" if is_hero else "#12374E")
        border_color.setAlpha(130 if is_hero else 90)
        painter.setPen(QPen(border_color, 1))
        painter.drawPath(outline)

        # Golden corner accents matching Imaginea A
        bracket_color = QColor(GOLD)
        painter.setPen(QPen(bracket_color, 1.4))
        # Top-left bracket
        painter.drawLine(QPointF(cut + 16, 1), QPointF(cut, 1))
        painter.drawLine(QPointF(cut, 1), QPointF(1, cut))
        painter.drawLine(QPointF(1, cut), QPointF(1, cut + 14))

        # Bottom-right bracket
        painter.drawLine(QPointF(w - cut - 16, h), QPointF(w - cut, h))
        painter.drawLine(QPointF(w - cut, h), QPointF(w, h - cut))
        painter.drawLine(QPointF(w, h - cut), QPointF(w, h - cut - 14))

        # Top-right and bottom-left subtle accents
        painter.setPen(QPen(tint(CYAN, 120), 1.0))
        painter.drawLine(QPointF(w - cut - 10, 1), QPointF(w - cut, 1))
        painter.drawLine(QPointF(w - cut, 1), QPointF(w, cut))
        painter.drawLine(QPointF(w, cut), QPointF(w, cut + 10))

        painter.drawLine(QPointF(cut + 10, h), QPointF(cut, h))
        painter.drawLine(QPointF(cut, h), QPointF(1, h - cut))
        painter.drawLine(QPointF(1, h - cut), QPointF(1, h - cut - 10))

        # Subtle header separator line
        header_y = 29
        sep = QLinearGradient(12, header_y, w - 12, header_y)
        sep.setColorAt(0, QColor(0, 217, 244, 0))
        sep.setColorAt(0.15, QColor(0, 217, 244, 60))
        sep.setColorAt(0.85, QColor(0, 217, 244, 60))
        sep.setColorAt(1, QColor(0, 217, 244, 0))
        painter.setPen(QPen(QBrush(sep), 1))
        painter.drawLine(QPointF(14, header_y), QPointF(w - 14, header_y))
        painter.end()


class GaugeWidget(QWidget):
    """4 circular ring meters (CPU, RAM, Disk, GPU) plus sparkline graph."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cpu = None
        self.ram = None
        self.disk = None
        self.gpu = None
        self.history = []
        self.setMinimumHeight(90)

    def set_values(self, cpu, ram, disk=None, gpu=None):
        self.cpu = float(cpu) if cpu is not None else None
        self.ram = float(ram) if ram is not None else None
        self.disk = float(disk) if disk is not None else None
        self.gpu = float(gpu) if gpu is not None else None
        if self.cpu is not None:
            self.history.append(int(self.cpu))
            if len(self.history) > 30:
                self.history.pop(0)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        metrics = [("CPU", self.cpu, CYAN), ("RAM", self.ram, GOLD),
                   ("Disk", self.disk, CYAN), ("GPU", self.gpu, CYAN)]
        col_w = w / 4.0
        radius = min(col_w * 0.32, 22.0)
        cy = 28.0

        for i, (name, val, col) in enumerate(metrics):
            cx = col_w * (i + 0.5)
            # Background track
            p.setPen(QPen(tint(col, 35), 3.5))
            p.drawEllipse(QPointF(cx, cy), radius, radius)
            # Active arc
            if val is not None:
                angle = int(val * 360 / 100.0 * 16)
                p.setPen(QPen(QColor(col), 3.5))
                p.drawArc(QRectF(cx - radius, cy - radius, radius * 2, radius * 2), 90 * 16, -angle)
                val_text = f"{int(val)}%"
            else:
                val_text = "N/A"
            # Label
            font = QFont("Segoe UI", 8, QFont.Weight.DemiBold)
            p.setFont(font)
            p.setPen(QColor("#D5E4EC"))
            p.drawText(QRectF(cx - radius, cy - 8, radius * 2, 16), Qt.AlignmentFlag.AlignCenter, val_text)
            font.setPointSize(7)
            p.setFont(font)
            p.setPen(QColor(col))
            p.drawText(QRectF(cx - col_w * 0.45, cy + radius + 2, col_w * 0.9, 14), Qt.AlignmentFlag.AlignCenter, name)

        # 4 Mini sparklines under each gauge matching Imaginea A
        spark_y = cy + radius + 17.0
        if h >= 64:
            for i, (name, val, col) in enumerate(metrics):
                cx = col_w * (i + 0.5)
                sw = col_w * 0.70
                sx_start = cx - sw / 2.0
                p.setPen(QPen(tint(col, 45), 0.8))
                p.drawLine(QPointF(sx_start, spark_y + 4), QPointF(sx_start + sw, spark_y + 4))
                wave_path = QPainterPath(QPointF(sx_start, spark_y + 4))
                amp = (min(val, 85) * 0.05 + 1.2) if val is not None else 1.0
                freq = 0.28 + i * 0.1
                for s_x in range(int(sx_start), int(sx_start + sw), 2):
                    rel = s_x - sx_start
                    s_y = spark_y + 4 - math.sin(rel * freq + i) * amp
                    wave_path.lineTo(QPointF(s_x, s_y))
                p.setPen(QPen(QColor(col), 1.1))
                p.drawPath(wave_path)
        p.end()


class WaveWidget(QWidget):
    """Glowing neural / memory frequency wave."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.phase = 0.0
        self.reduce_motion = False
        self.setMinimumHeight(34)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        mid = h / 2.0
        phase = 0.0 if self.reduce_motion else self.phase
        p.setPen(QPen(tint(GOLD, 140), 1.2))
        path_gold = QPainterPath(QPointF(6, mid))
        for x in range(6, int(w - 6), 3):
            y = mid + math.sin(x * 0.045 + phase) * (h * 0.32)
            path_gold.lineTo(QPointF(x, y))
        p.drawPath(path_gold)

        p.setPen(QPen(tint(CYAN, 170), 1.2))
        path_cyan = QPainterPath(QPointF(6, mid))
        for x in range(6, int(w - 6), 3):
            y = mid + math.cos(x * 0.038 - phase * 0.8) * (h * 0.28)
            path_cyan.lineTo(QPointF(x, y))
        p.drawPath(path_cyan)
        p.end()


def panel(title, badge=None, action_text=None, hero=False):
    frame = HUDPanel()
    if hero:
        frame.setProperty('hero', True)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 8, 14, 10)
    layout.setSpacing(6)

    header_layout = QHBoxLayout()
    header_layout.setContentsMargins(0, 0, 0, 2)
    header_layout.setSpacing(6)

    display_title = title if any(title.startswith(p) for p in ("✧", "📁", "⚙", "⚡")) else f"✧ {title}"
    title_widget = label(display_title, "panelTitle")
    title_widget.setMinimumHeight(20)
    header_layout.addWidget(title_widget)

    if badge:
        badge_widget = label(f" {badge} ", "gold")
        badge_widget.setFixedHeight(16)
        badge_widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        badge_widget.setStyleSheet("color: #F3BD38; background: #262215; border: 1px solid #705B1E; border-radius: 7px; padding: 0px 6px; font-size: 10px; font-weight: 600;")
        header_layout.addWidget(badge_widget)

    header_layout.addStretch()

    if action_text:
        action_link = label(action_text, "cyan")
        action_link.setStyleSheet("color: #00D9F4; font-size: 11px; font-weight: 500;")
        header_layout.addWidget(action_link)
        frame.action_widget = action_link
    else:
        frame.action_widget = None

    frame.title_widget = title_widget
    frame.badge_widget = badge_widget if badge else None
    layout.addLayout(header_layout)
    return frame, layout
