"""One exclusive navigation owner and one connection for all nine buttons."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QButtonGroup, QPushButton
from jarvis_hybrid.ui.icons import icon

SECTIONS = ("Dashboard", "Chat", "Agents", "Tasks", "Calendar",
            "Academic Hub", "Memory", "Tools", "Settings")


def build_navigation(owner, layout):
    owner.nav_group = QButtonGroup(owner)
    owner.nav_group.setExclusive(True)
    owner.nav_buttons = []
    for index, name in enumerate(SECTIONS):
        button = QPushButton(name)
        button.setObjectName("navButton")
        button.setCheckable(True)
        button.setMinimumHeight(20)
        button.setIcon(icon(name))
        button.setIconSize(QSize(20, 20))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(name)
        button.setAccessibleName(name)
        owner.nav_group.addButton(button, index)
        layout.addWidget(button)
        owner.nav_buttons.append(button)
    owner.nav_group.idClicked.connect(lambda index: owner.select_nav(SECTIONS[index]))
    owner.nav_buttons[0].setChecked(True)
