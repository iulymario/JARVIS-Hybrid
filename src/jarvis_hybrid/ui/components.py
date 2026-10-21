"""Reusable, lightweight HUD surfaces. All content remains ordinary Qt widgets."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout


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

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, cut = self.width() - 1, self.height() - 1, 12
        outline = QPainterPath(QPointF(cut, 1))
        for x, y in ((w-cut, 1), (w, cut), (w, h-cut), (w-cut, h),
                     (cut, h), (1, h-cut), (1, cut)):
            outline.lineTo(x, y)
        outline.closeSubpath()
        painter.fillPath(outline, QColor("#0A1421"))
        for width, alpha in ((5, 9), (2, 22), (1, 100)):
            painter.setPen(QPen(QColor(255, 200, 61, alpha), width))
            painter.drawPath(outline)
        painter.setPen(QPen(QColor("#FFC83D"), 1.2))
        for x, y, direction in ((cut, 1, 1), (w-cut, h, -1)):
            painter.drawLine(QPointF(x, y), QPointF(x + direction * 34, y))
        painter.setPen(QPen(QColor(0, 217, 255, 85), 1))
        painter.drawLine(QPointF(8, 24), QPointF(8, 46))
        painter.drawLine(QPointF(w-8, h-46), QPointF(w-8, h-24))
        painter.drawLine(QPointF(18, 42), QPointF(w-18, 42))
        painter.end()


def panel(title):
    frame = HUDPanel()
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 12, 16, 14)
    layout.setSpacing(10)
    title_widget = label(title, "panelTitle")
    title_widget.setMinimumHeight(23)
    layout.addWidget(title_widget)
    return frame, layout
