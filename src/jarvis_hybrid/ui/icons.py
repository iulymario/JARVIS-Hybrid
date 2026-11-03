"""Vector icons rendered by Qt at the requested resolution, without dependencies."""
import math
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QIconEngine, QPainter, QPainterPath, QPen, QPixmap
from jarvis_hybrid.ui.design import CYAN, GOLD


class HUDIcon(QIconEngine):
    def __init__(self, name):
        super().__init__()
        self.name = name

    def clone(self):
        return HUDIcon(self.name)

    def paint(self, painter, rect, mode, state):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(rect.x(), rect.y())
        painter.scale(rect.width() / 24, rect.height() / 24)
        color = GOLD if state == QIcon.State.On else CYAN
        if mode == QIcon.Mode.Disabled:
            color = "#859BAE"
        painter.setPen(QPen(QColor(color), 1.5, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        name = self.name
        if name == "Dashboard":
            for x, y in ((3, 3), (14, 3), (3, 14), (14, 14)):
                painter.drawRoundedRect(QRectF(x, y, 7, 7), 1, 1)
        elif name == "Chat":
            painter.drawRoundedRect(QRectF(3, 4, 18, 14), 5, 5)
            painter.drawLine(6, 18, 5, 22)
            painter.drawLine(5, 22, 11, 18)
            for x in (7, 12, 17):
                painter.drawPoint(x, 11)
        elif name == "Agents":
            painter.drawRoundedRect(QRectF(4, 7, 16, 13), 3, 3)
            painter.drawLine(12, 3, 12, 7)
            painter.drawEllipse(QPointF(12, 3), 1, 1)
            painter.drawLine(8, 12, 8, 14)
            painter.drawLine(16, 12, 16, 14)
            painter.drawLine(9, 17, 15, 17)
        elif name == "Tasks":
            painter.drawRoundedRect(QRectF(5, 4, 15, 18), 1, 1)
            painter.drawRect(QRectF(9, 2, 7, 4))
            painter.drawLine(8, 12, 10, 14)
            painter.drawLine(10, 14, 15, 9)
            painter.drawLine(9, 18, 16, 18)
        elif name == "Calendar":
            painter.drawRoundedRect(QRectF(3, 5, 18, 16), 2, 2)
            painter.drawLine(3, 10, 21, 10)
            painter.drawLine(7, 2, 7, 7)
            painter.drawLine(17, 2, 17, 7)
            for x in (7, 12, 17):
                painter.drawPoint(x, 14)
                painter.drawPoint(x, 18)
        elif name == "Academic Hub":
            path = QPainterPath(QPointF(2, 8))
            for x, y in ((12, 3), (22, 8), (12, 13), (2, 8)):
                path.lineTo(x, y)
            painter.drawPath(path)
            painter.drawLine(6, 10, 6, 17)
            painter.drawLine(6, 17, 12, 20)
            painter.drawLine(12, 20, 18, 17)
            painter.drawLine(18, 17, 18, 10)
            painter.drawLine(22, 8, 22, 16)
        elif name == "Memory":
            painter.drawEllipse(QRectF(4, 3, 16, 6))
            painter.drawLine(4, 6, 4, 19)
            painter.drawLine(20, 6, 20, 19)
            painter.drawArc(QRectF(4, 9, 16, 6), 180*16, 180*16)
            painter.drawArc(QRectF(4, 16, 16, 6), 180*16, 180*16)
        elif name == "Tools":
            painter.drawArc(QRectF(12, 2, 9, 9), 80*16, 270*16)
            painter.drawLine(13, 9, 3, 19)
            painter.drawLine(3, 19, 6, 22)
            painter.drawLine(6, 22, 17, 11)
        elif name == "ArcReactor":
            painter.drawEllipse(QRectF(3, 3, 18, 18))
            painter.drawEllipse(QRectF(7, 7, 10, 10))
            painter.drawEllipse(QRectF(10, 10, 4, 4))
            for angle in (0, 45, 90, 135):
                rad = angle * 3.14159 / 180
                painter.drawLine(12 - int(8*math.cos(rad)), 12 - int(8*math.sin(rad)),
                                 12 + int(8*math.cos(rad)), 12 + int(8*math.sin(rad)))
        elif name in ("Search", "search"):
            painter.drawEllipse(QRectF(4, 4, 11, 11))
            painter.drawLine(13, 13, 20, 20)
        elif name in ("Bell", "notifications"):
            painter.drawArc(QRectF(6, 4, 12, 12), 0, 180*16)
            painter.drawLine(6, 10, 4, 16)
            painter.drawLine(18, 10, 20, 16)
            painter.drawLine(4, 16, 20, 16)
            painter.drawArc(QRectF(10, 17, 4, 4), 180*16, 180*16)
        elif name in ("Grid", "apps"):
            for gx in (4, 14):
                for gy in (4, 14):
                    painter.drawRoundedRect(QRectF(gx, gy, 6, 6), 1, 1)
        elif name in ("User", "operator"):
            painter.drawEllipse(QRectF(8, 3, 8, 8))
            painter.drawArc(QRectF(4, 12, 16, 14), 0, 180*16)
        elif name == "Code":
            painter.drawLine(8, 8, 4, 12)
            painter.drawLine(4, 12, 8, 16)
            painter.drawLine(16, 8, 20, 12)
            painter.drawLine(20, 12, 16, 16)
            painter.drawLine(14, 6, 10, 18)
        elif name == "Flask":
            painter.drawLine(9, 3, 15, 3)
            painter.drawLine(10, 3, 10, 8)
            painter.drawLine(14, 3, 14, 8)
            painter.drawLine(10, 8, 4, 19)
            painter.drawLine(4, 19, 20, 19)
            painter.drawLine(20, 19, 14, 8)
            painter.drawPoint(10, 15)
            painter.drawPoint(14, 14)
        elif name == "Play":
            path = QPainterPath(QPointF(7, 4))
            path.lineTo(19, 12)
            path.lineTo(7, 20)
            path.closeSubpath()
            painter.drawPath(path)
        elif name == "Folder":
            painter.drawRect(QRectF(3, 7, 18, 13))
            painter.drawLine(3, 7, 9, 7)
            painter.drawLine(9, 4, 14, 4)
            painter.drawLine(14, 7, 21, 7)
        elif name == "Git":
            painter.drawEllipse(QRectF(10, 3, 4, 4))
            painter.drawEllipse(QRectF(6, 17, 4, 4))
            painter.drawEllipse(QRectF(15, 13, 4, 4))
            painter.drawLine(12, 7, 8, 17)
            painter.drawLine(12, 10, 15, 13)
        elif name == "Clip":
            painter.drawArc(QRectF(7, 4, 10, 16), 0, 180*16)
            painter.drawLine(7, 12, 7, 18)
            painter.drawLine(17, 12, 17, 8)
        elif name == "Mic":
            painter.drawRoundedRect(QRectF(9, 3, 6, 11), 3, 3)
            painter.drawArc(QRectF(6, 8, 12, 8), 180*16, 180*16)
            painter.drawLine(12, 16, 12, 20)
            painter.drawLine(8, 20, 16, 20)
        elif name == "Send":
            path = QPainterPath(QPointF(4, 4))
            path.lineTo(21, 12)
            path.lineTo(4, 20)
            path.lineTo(8, 12)
            path.closeSubpath()
            painter.drawPath(path)
        else:
            painter.drawEllipse(QRectF(5, 5, 14, 14))
            painter.drawEllipse(QRectF(9, 9, 6, 6))
            for angle in range(0, 360, 45):
                painter.save()
                painter.translate(12, 12)
                painter.rotate(angle)
                painter.drawLine(0, -7, 0, -10)
                painter.restore()
        painter.restore()

    def pixmap(self, size, mode, state):
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, pixmap.rect(), mode, state)
        painter.end()
        return pixmap


def icon(name):
    return QIcon(HUDIcon(name))
