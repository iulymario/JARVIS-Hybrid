"""HUD composition and page routing; does not own AI, persistence or permissions."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QStackedWidget,
    QTextEdit, QVBoxLayout, QWidget, QSizePolicy,
)
from jarvis_hybrid.core.engine import Mode
from jarvis_hybrid.ui.components import GaugeWidget, HUDPanel, WaveWidget, label, panel
from jarvis_hybrid.ui.globe import AICore
from jarvis_hybrid.ui.navigation import SECTIONS, build_navigation
from jarvis_hybrid.ui.design import GAP, SIDEBAR, stylesheet
from jarvis_hybrid.ui.icons import icon


class DashboardScrollArea(QScrollArea):
    """Scroll container with global wheel and scrollbars completely disabled."""
    def __init__(self, content=None, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        if content:
            self.setWidget(content)

    def wheelEvent(self, event):
        # On all main pages, mouse wheel events over canvas/background do NOT shift the window.
        event.accept()


def scroll_area(content):
    scroll = DashboardScrollArea(content)
    return scroll


def action(owner, text, callback, layout):
    button = QPushButton(text)
    button.setMinimumHeight(34)
    button.clicked.connect(callback)
    layout.addWidget(button)
    owner.quick_buttons.append(button)
    return button


def create_task_row(title_txt, sub_txt, pct=None, icon_name="Tasks", col="#00D9F4"):
    row = QFrame()
    row.setFixedHeight(34)
    row.setStyleSheet("background: #061421; border: 1px solid #153347; border-radius: 5px; padding: 2px;")
    r_layout = QHBoxLayout(row)
    r_layout.setContentsMargins(6, 1, 6, 1)
    r_layout.setSpacing(6)
    t_icon = QPushButton()
    t_icon.setIcon(icon(icon_name))
    t_icon.setFixedSize(18, 18)
    t_icon.setStyleSheet(f"border: 1px solid {col}; border-radius: 3px; background: #0A1C2C;")
    r_layout.addWidget(t_icon)
    t_text = QVBoxLayout()
    t_text.setSpacing(0)
    t_title = label(title_txt, "cardHeading")
    t_title.setStyleSheet("font-size: 10px; font-weight: 600; color: #E0EEF8;")
    t_sub = label(sub_txt, "muted")
    t_sub.setStyleSheet("font-size: 8px; color: #6E889C;")
    t_text.addWidget(t_title)
    t_text.addWidget(t_sub)
    r_layout.addLayout(t_text, 1)
    if pct is not None:
        p_bar = QProgressBar()
        p_bar.setRange(0, 100)
        p_bar.setValue(pct)
        p_bar.setFixedWidth(45)
        p_bar.setFixedHeight(4)
        p_bar.setTextVisible(False)
        r_layout.addWidget(p_bar)
        p_lbl = label(f"{pct}%", "muted")
        p_lbl.setStyleSheet("font-size: 8px; color: #6E889C;")
        r_layout.addWidget(p_lbl)
    return row


def build_command_center(w):
    w.selected_section = "Dashboard"
    w.quick_buttons = []
    body = QWidget()
    shell = QHBoxLayout(body)
    shell.setContentsMargins(0, 0, 0, 0)
    shell.setSpacing(0)
    w.setCentralWidget(body)

    # ==========================================
    # SIDEBAR
    # ==========================================
    w.sidebar = QFrame()
    w.sidebar.setObjectName("sidebar")
    w.sidebar.setFixedWidth(SIDEBAR)
    side = QVBoxLayout(w.sidebar)
    side.setContentsMargins(12, 14, 12, 12)
    side.setSpacing(8)

    # Brand header with Arc Reactor logo
    brand_row = QHBoxLayout()
    brand_row.setSpacing(8)
    reactor = QPushButton()
    reactor.setIcon(icon("ArcReactor"))
    reactor.setFixedSize(26, 26)
    reactor.setStyleSheet("border: none; background: transparent;")
    brand_row.addWidget(reactor)
    brand_text = QVBoxLayout()
    brand_text.setSpacing(0)
    brand_title = label("JARVIS", "brand")
    brand_sub = label("COMMAND CENTER", "brandSubtitle")
    brand_text.addWidget(brand_title)
    brand_text.addWidget(brand_sub)
    brand_row.addLayout(brand_text)
    brand_row.addStretch()
    side.addLayout(brand_row)

    sidebar_content = QWidget()
    sidebar_content.setObjectName("sidebarContent")
    menu = QVBoxLayout(sidebar_content)
    menu.setContentsMargins(0, 10, 0, 8)
    menu.setSpacing(4)
    menu.addWidget(label("NAVIGATION", "sectionTitle"))
    build_navigation(w, menu)

    # QUICK COMMANDS Panel matching Imaginea A
    w.quick_panel, quick = panel("QUICK COMMANDS")
    quick_items = [
        ("Command guide", "/help", "Tasks"),
        ("Run Tests", "/tests", "Play"),
        ("Scan project", "/scan", "Search"),
        ("Open Academic Hub", "/open project", "Folder"),
        ("Open VS Code", "/open vscode", "Code"),
        ("Git Status", "/brief", "Git"),
        ("Choose project", "/project", "Folder"),
    ]
    for title, command, icon_name in quick_items:
        button = action(w, title, lambda checked=False, cmd=command: w.submit(cmd), quick)
        button.setObjectName("quickBtn")
        button.setIcon(icon(icon_name))
        button.setToolTip(command)
        button.setMinimumHeight(34)
    w.add_task_button = action(w, "+ New task", w.prepare_task, quick)
    w.add_task_button.setObjectName("quickBtn")
    w.add_task_button.setIcon(icon("Tasks"))
    w.add_task_button.setMinimumHeight(34)

    quick_grid = QGridLayout()
    quick_grid.setSpacing(5)
    buttons = list(w.quick_buttons)
    for index, button in enumerate(buttons):
        quick.removeWidget(button)
        quick_grid.addWidget(button, index // 2, index % 2)
    quick.addLayout(quick_grid)
    quick.addStretch()

    menu.addStretch()
    w.navigation_scroll = scroll_area(sidebar_content)
    side.addWidget(w.navigation_scroll, 1)

    # AI CORE STATUS / Emergency Stop Card matching Imaginea A
    status_card = QFrame()
    status_card.setStyleSheet(
        "background: #040F1A; border: 1px solid #143247; border-radius: 8px; padding: 6px;"
    )
    card_layout = QVBoxLayout(status_card)
    card_layout.setContentsMargins(8, 8, 8, 8)
    card_layout.setSpacing(5)
    card_layout.addWidget(label("AI CORE STATUS", "sectionTitle"))

    status_wave = WaveWidget()
    status_wave.setFixedHeight(22)
    card_layout.addWidget(status_wave)

    caption = label("Idle\nReady for your command", "muted")
    caption.setStyleSheet("font-size: 9px; color: #859BAE;")
    card_layout.addWidget(caption)

    w.voice_button = QPushButton("🎤 Voice Mode")
    w.voice_button.setObjectName("voiceMode")
    w.voice_button.clicked.connect(lambda: w.submit("/help"))
    card_layout.addWidget(w.voice_button)

    w.stop_button = QPushButton("EMERGENCY STOP")
    w.stop_button.setObjectName("stop")
    w.stop_button.clicked.connect(w.emergency_stop)
    card_layout.addWidget(w.stop_button)

    w.reset_button = QPushButton("Reset Operations")
    w.reset_button.clicked.connect(w.reset_operations)
    card_layout.addWidget(w.reset_button)

    side.addWidget(status_card)
    shell.addWidget(w.sidebar)

    # ==========================================
    # WORKSPACE
    # ==========================================
    workspace = QWidget()
    workspace.setObjectName("workspace")
    w.workspace_layout = QVBoxLayout(workspace)
    w.workspace_layout.setContentsMargins(14, 10, 14, 10)
    w.workspace_layout.setSpacing(8)

    # ==========================================
    # HEADER BAR
    # ==========================================
    header_bar = QHBoxLayout()
    header_bar.setContentsMargins(0, 0, 0, 2)
    header_bar.setSpacing(10)

    # Left: SYSTEM STATUS pill
    status_pill = QFrame()
    status_pill.setStyleSheet(
        "background: #061421; border: 1px solid #183C52; border-radius: 12px; padding: 2px 8px;"
    )
    sp_layout = QHBoxLayout(status_pill)
    sp_layout.setContentsMargins(6, 2, 6, 2)
    sp_layout.setSpacing(6)
    sp_layout.addWidget(label("SYSTEM STATUS", "sectionTitle"))
    w.status = label("● OPTIMAL", "stateBadge")
    sp_layout.addWidget(w.status)
    header_bar.addWidget(status_pill)

    w.status_detail = label("Operațiune locală finalizată.", "muted")
    w.status_detail.setMaximumHeight(30)
    w.status_detail.setStyleSheet("color: #6E889C; font-size: 10px;")
    header_bar.addWidget(w.status_detail)
    header_bar.addStretch(1)

    # Center: Date & Large Clock
    clock_box = QVBoxLayout()
    clock_box.setSpacing(0)
    clock_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
    w.date_label = label("Thursday, 16 October 2026", "muted")
    w.date_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    w.date_label.setStyleSheet("color: #859BAE; font-size: 10px;")
    w.clock_label = label("01:24:17", "clock")
    w.clock_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    clock_box.addWidget(w.date_label)
    clock_box.addWidget(w.clock_label)
    header_bar.addLayout(clock_box)
    header_bar.addStretch(1)

    # Right: Search + Quick Tools + Operator pill
    w.search = QLineEdit()
    w.search.setPlaceholderText("Search…")
    w.search.setAccessibleName("Search navigation pages")
    w.search.setMaximumWidth(170)
    w.search.setStyleSheet(
        "color: #E0EEF8; background: #061421; border: 1px solid #183C52; border-radius: 13px; padding: 4px 10px; font-size: 11px;"
    )

    def find_page():
        query = w.search.text().strip().casefold()
        matches = [name for name in SECTIONS if query and query in name.casefold()]
        if matches:
            w.select_nav(matches[0])
        else:
            w.search.setToolTip("Nicio pagină găsită. Caută Dashboard, Chat, Tasks…")
    w.search.returnPressed.connect(find_page)
    header_bar.addWidget(w.search)

    btn_grid = QPushButton()
    btn_grid.setIcon(icon("Grid"))
    btn_grid.setFixedSize(28, 28)
    btn_grid.setStyleSheet("border: 1px solid #183C52; border-radius: 14px; background: #061421;")
    btn_grid.clicked.connect(lambda: w.select_nav("Dashboard"))
    header_bar.addWidget(btn_grid)

    notifications = QPushButton()
    notifications.setIcon(icon("Bell"))
    notifications.setFixedSize(28, 28)
    notifications.setStyleSheet("border: 1px solid #183C52; border-radius: 14px; background: #061421;")
    notifications.setEnabled(False)
    notifications.setToolTip("NOT IMPLEMENTED")
    header_bar.addWidget(notifications)

    w.header_settings = QPushButton()
    w.header_settings.setIcon(icon("Settings"))
    w.header_settings.setFixedSize(28, 28)
    w.header_settings.setStyleSheet("border: 1px solid #183C52; border-radius: 14px; background: #061421;")
    w.header_settings.clicked.connect(lambda: w.select_nav("Settings"))
    header_bar.addWidget(w.header_settings)

    operator_pill = QFrame()
    operator_pill.setStyleSheet(
        "background: #061421; border: 1px solid #183C52; border-radius: 14px; padding: 2px 8px;"
    )
    op_layout = QHBoxLayout(operator_pill)
    op_layout.setContentsMargins(6, 1, 6, 1)
    op_layout.setSpacing(6)
    op_info = QVBoxLayout()
    op_info.setSpacing(0)
    op_tag = label("Operator", "muted")
    op_tag.setStyleSheet("color: #6E889C; font-size: 8px;")
    op_name = label("Naum Mario", "cardHeading")
    op_name.setStyleSheet("color: #E0EEF8; font-size: 11px; font-weight: 600;")
    op_info.addWidget(op_tag)
    op_info.addWidget(op_name)
    op_layout.addLayout(op_info)
    op_avatar = QPushButton()
    op_avatar.setIcon(icon("User"))
    op_avatar.setFixedSize(22, 22)
    op_avatar.setStyleSheet("border: 1px solid #183C52; border-radius: 11px; background: #0A2234;")
    op_layout.addWidget(op_avatar)
    header_bar.addWidget(operator_pill)

    w.workspace_layout.addLayout(header_bar)

    # ==========================================
    # CANVAS & STACKED WIDGETS (NO GLOBAL SCROLL)
    # ==========================================
    w.section_stack = QStackedWidget()
    w.canvas = QWidget()
    w.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
    w.canvas.setObjectName("canvas")
    w.grid = QGridLayout(w.canvas)
    w.grid.setContentsMargins(0, 0, 0, 0)
    w.grid.setSpacing(GAP)

    w.scroll = DashboardScrollArea(w.canvas)
    w.section_stack.addWidget(w.scroll)
    w.page_layouts = {}
    w.section_scrolls = {"Dashboard": w.scroll}

    # All secondary pages wrapped in DashboardScrollArea without global scrollbars
    for name in SECTIONS[1:]:
        page = QWidget()
        page.setObjectName("canvas")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(8)
        layout.addWidget(label(name.upper(), "heading"))
        if name not in ("Agents", "Tasks"):
            layout.addStretch()
        page_scroll = DashboardScrollArea(page)
        w.section_stack.addWidget(page_scroll)
        w.page_layouts[name] = layout
        w.section_scrolls[name] = page_scroll

    w.workspace_layout.addWidget(w.section_stack, 1)

    # ==========================================
    # AI CORE HERO PANEL (Top Center)
    # ==========================================
    w.core_panel, core = panel("AI CORE", hero=True)
    w.core_panel.setProperty("stationaryCore", True)
    w.core_panel.setProperty("hero", True)

    hero = QHBoxLayout()
    hero.setSpacing(10)

    # Left: Vertical state chips rail matching Imaginea A
    rail = QVBoxLayout()
    rail.setSpacing(5)
    rail.setAlignment(Qt.AlignmentFlag.AlignVCenter)
    w.state_labels = {}
    for name in ("IDLE", "THINKING", "RESPONDING", "EXECUTING", "ERROR", "STOPPED"):
        item = label(f"● {name}", "coreState")
        item.setMinimumWidth(92)
        item.setFixedHeight(24)
        item.setProperty("active", name == "IDLE")
        rail.addWidget(item)
        w.state_labels[name] = item
    hero.addLayout(rail)

    # Center: Holographic Animated AI Core
    w.globe = AICore()
    hero.addWidget(w.globe, 1)

    # Right: Quote telemetry card matching Imaginea A
    quote_frame = HUDPanel()
    quote_frame.setMaximumWidth(165)
    quote_layout = QVBoxLayout(quote_frame)
    quote_layout.setContentsMargins(10, 10, 10, 10)
    quote_layout.setSpacing(4)
    quote_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

    q_tag = label("✧ CORE TELEMETRY", "sectionTitle")
    q_tag.setStyleSheet("font-size: 8px; color: #6E889C; font-weight: 700; letter-spacing: 1px;")
    quote_layout.addWidget(q_tag)

    quote_text = label("„Ready when you are.”", "gold")
    quote_text.setStyleSheet("font-style: italic; color: #F3BD38; font-size: 11px; font-weight: 600;")
    quote_layout.addWidget(quote_text)

    quote_wave = WaveWidget()
    quote_wave.setFixedHeight(22)
    quote_layout.addWidget(quote_wave)

    quote_sub = label("● ONLINE • Synchronized\nLatency: 16ms | Local Core", "muted")
    quote_sub.setStyleSheet("font-size: 8px; color: #6E889C;")
    quote_layout.addWidget(quote_sub)
    hero.addWidget(quote_frame)

    core.addLayout(hero, 1)

    # ==========================================
    # ACTIVE TASKS PANEL (Top Right)
    # ==========================================
    w.tasks_panel, tasks = panel("ACTIVE TASKS", badge="0", action_text="View All >")
    w.tasks_badge_label = getattr(w.tasks_panel, "badge_widget", None)
    if getattr(w.tasks_panel, "action_widget", None):
        w.tasks_panel.action_widget.setCursor(Qt.CursorShape.PointingHandCursor)
        w.tasks_panel.action_widget.mousePressEvent = lambda e: w.select_nav("Tasks")

    w.dashboard_tasks_box = QVBoxLayout()
    w.dashboard_tasks_box.setSpacing(4)

    w.dashboard_empty_tasks = QFrame()
    w.dashboard_empty_tasks.setStyleSheet(
        "background: #061421; border: 1px solid #153347; border-radius: 5px; padding: 6px;"
    )
    e_layout = QVBoxLayout(w.dashboard_empty_tasks)
    e_layout.setContentsMargins(6, 4, 6, 4)
    e_layout.setSpacing(2)
    e_title = label("Nu există sarcini active", "muted")
    e_title.setStyleSheet("font-size: 10px; font-weight: 600; color: #859BAE;")
    e_sub = label("Adaugă o sarcină cu + Add task sau /task add", "muted")
    e_sub.setStyleSheet("font-size: 8px; color: #6E889C;")
    e_layout.addWidget(e_title)
    e_layout.addWidget(e_sub)
    w.dashboard_tasks_box.addWidget(w.dashboard_empty_tasks)
    tasks.addLayout(w.dashboard_tasks_box)

    # Legacy tasks_text kept hidden for tests and compatibility
    w.tasks_text = QPlainTextEdit()
    w.tasks_text.setReadOnly(True)
    w.tasks_text.setVisible(False)
    w.tasks_text.setPlainText("Nu există taskuri.")
    tasks.addWidget(w.tasks_text)
    tasks.addStretch()

    task_actions = QHBoxLayout()
    task_actions.setContentsMargins(0, 2, 0, 0)
    w.add_task_button = action(w, "+ Add task", w.prepare_task, task_actions)
    w.add_task_button.setMinimumHeight(34)
    ref_btn = action(w, "Refresh", lambda: w.submit("/tasks"), task_actions)
    ref_btn.setMinimumHeight(34)
    tasks.addLayout(task_actions)

    # ==========================================
    # AGENTS PANEL (Middle Left)
    # ==========================================
    w.agent_panel, agents = panel("AGENTS", badge="4", action_text="Manage >")
    if getattr(w.agent_panel, "action_widget", None):
        w.agent_panel.action_widget.setCursor(Qt.CursorShape.PointingHandCursor)
        w.agent_panel.action_widget.mousePressEvent = lambda e: w.select_nav("Agents")

    agent_body = QWidget()
    w.agent_content_layout = QVBoxLayout(agent_body)
    w.agent_content_layout.setContentsMargins(0, 0, 0, 0)
    w.agent_content_layout.setSpacing(4)

    w.agent_scroll = scroll_area(agent_body)
    w.agent_scroll.setMinimumHeight(65)
    agents.addWidget(w.agent_scroll, 1)
    agents = w.agent_content_layout

    agents_grid = QGridLayout()
    agents_grid.setSpacing(4)

    def create_agent_card(title_txt, status_txt, action_cmd, icon_name):
        card = QFrame()
        card.setStyleSheet("background: #061421; border: 1px solid #153347; border-radius: 6px; padding: 3px 4px;")
        c_layout = QHBoxLayout(card)
        c_layout.setContentsMargins(5, 3, 5, 3)
        c_layout.setSpacing(5)
        a_icon = QPushButton()
        a_icon.setIcon(icon(icon_name))
        a_icon.setFixedSize(20, 20)
        a_icon.setStyleSheet("border: 1px solid #1A4057; border-radius: 4px; background: #0A1C2C;")
        c_layout.addWidget(a_icon)
        a_info = QVBoxLayout()
        a_info.setSpacing(0)
        a_title = label(title_txt, "cardHeading")
        a_title.setStyleSheet("font-size: 10px; font-weight: 600; color: #E0EEF8;")
        a_stat = label(status_txt, "gold")
        a_stat.setStyleSheet("font-size: 8px; color: #F3BD38;")
        a_info.addWidget(a_title)
        a_info.addWidget(a_stat)
        c_layout.addLayout(a_info, 1)
        a_btn = QPushButton("▶")
        a_btn.setFixedSize(20, 18)
        a_btn.setStyleSheet("border: 1px solid #1A4057; border-radius: 3px; background: #081622; color: #00D9F4; font-size: 8px;")
        if action_cmd:
            a_btn.clicked.connect(lambda: w.submit(action_cmd))
        c_layout.addWidget(a_btn)
        return card

    agents_grid.addWidget(create_agent_card("Coder Agent", "Standby", "/help", "Code"), 0, 0)
    agents_grid.addWidget(create_agent_card("Tester Agent", "Standby", "/help", "Flask"), 0, 1)
    agents_grid.addWidget(create_agent_card("Research Agent", "Standby", "/opencode probe", "Search"), 1, 0)
    agents_grid.addWidget(create_agent_card("Task Agent", "Standby", "/tasks", "Tasks"), 1, 1)
    agents.addLayout(agents_grid)

    w.opencode_status = label("● OpenCode • Local Engine | Sandbox • Ready", "muted")
    w.opencode_status.setStyleSheet("font-size: 9px; color: #6E889C;")
    agents.addWidget(w.opencode_status)

    # ==========================================
    # PROJECT / ACADEMIC HUB (Middle Center)
    # ==========================================
    w.project_panel, project = panel("PROJECT / ACADEMIC HUB", action_text="Open >")
    w.project_label = label("Niciun proiect selectat")
    w.project_label.setStyleSheet("color: #6E889C; font-size: 10px;")
    w.project_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    project.addWidget(w.project_label)

    # Real stats grid (4 metrics)
    proj_stats = QGridLayout()
    proj_stats.setSpacing(4)
    w.proj_files_lbl = label("📄 Fișiere: —", "muted")
    w.proj_tests_lbl = label("🧪 Teste: —", "muted")
    w.proj_commit_lbl = label("🕒 Ultimul commit: —", "muted")
    w.proj_branch_lbl = label("🌿 Branch: —", "muted")
    for lbl in (w.proj_files_lbl, w.proj_tests_lbl, w.proj_commit_lbl, w.proj_branch_lbl):
        lbl.setStyleSheet("font-size: 9px; color: #859BAE;")
    proj_stats.addWidget(w.proj_files_lbl, 0, 0)
    proj_stats.addWidget(w.proj_tests_lbl, 0, 1)
    proj_stats.addWidget(w.proj_commit_lbl, 1, 0)
    proj_stats.addWidget(w.proj_branch_lbl, 1, 1)
    project.addLayout(proj_stats)

    # Recent activity
    proj_act = QVBoxLayout()
    proj_act.setSpacing(2)
    act_title = label("Recent Activity", "sectionTitle")
    act_title.setStyleSheet("font-size: 9px; color: #6E889C;")
    proj_act.addWidget(act_title)
    w.proj_act_lbl = label("Nu există activitate înregistrată.", "muted")
    w.proj_act_lbl.setStyleSheet("font-size: 9px; color: #859BAE;")
    proj_act.addWidget(w.proj_act_lbl)
    project.addLayout(proj_act)
    project.addStretch()

    project_actions = QHBoxLayout()
    action(w, "Open", lambda: w.submit("/open project"), project_actions)
    action(w, "Scan", lambda: w.submit("/scan"), project_actions)
    project.addLayout(project_actions)

    # ==========================================
    # CLOUD BRIDGE & TOOLS (Secondary pages)
    # ==========================================
    w.bridge_panel, bridge = panel("CLOUD BRIDGE")
    bridge.addWidget(label("NOT IMPLEMENTED", "gold"))
    bridge.addWidget(label("Codex nu este conectat.\nNu se trimit date în cloud.", "muted"))
    bridge.addStretch()

    # ==========================================
    # SYSTEM MONITOR (Bottom Left)
    # ==========================================
    w.system_panel, system = panel("SYSTEM MONITOR")
    w.gauge_widget = GaugeWidget()
    system.addWidget(w.gauge_widget)

    w.cpu_label, w.ram_label = label("CPU —"), label("RAM —")
    w.cpu_label.setVisible(False)
    w.ram_label.setVisible(False)
    w.cpu_bar, w.ram_bar = QProgressBar(), QProgressBar()
    w.cpu_bar.setVisible(False)
    w.ram_bar.setVisible(False)
    w.memory_label = label("0.0 / 0.0 GB utilizați", "muted")
    w.memory_label.setStyleSheet("font-size: 10px; color: #859BAE;")
    w.monitor_detail = label("psutil / actual system measurements", "muted")
    w.monitor_detail.setStyleSheet("font-size: 9px; color: #6E889C;")
    for widget in (w.cpu_label, w.cpu_bar, w.ram_label, w.ram_bar, w.memory_label, w.monitor_detail):
        system.addWidget(widget)
    system.addStretch()

    # ==========================================
    # MEMORY PANEL (Bottom Right)
    # ==========================================
    w.memory_panel, memory = panel("MEMORY", badge="0 items", action_text="View >")
    w.memory_badge_label = getattr(w.memory_panel, "badge_widget", None)
    w.memory_wave = WaveWidget()
    memory.addWidget(w.memory_wave)

    mem_list = QVBoxLayout()
    mem_list.setSpacing(3)
    w.mem_conversations_lbl = label("💬 Mesaje istoric: 0", "muted")
    w.mem_tasks_lbl = label("📋 Sarcini: 0", "muted")
    w.mem_ops_lbl = label("⚡ Operațiuni / Execuții: 0", "muted")
    w.mem_dbsize_lbl = label("💾 Dimensiune DB: 0.0 KB", "muted")
    for lbl in (w.mem_conversations_lbl, w.mem_tasks_lbl, w.mem_ops_lbl, w.mem_dbsize_lbl):
        lbl.setStyleSheet("font-size: 10px; color: #A0B8C8;")
        mem_list.addWidget(lbl)
    memory.addLayout(mem_list)

    w.history_count_label = label("0 mesaje în ultima citire", "muted")
    w.history_count_label.setStyleSheet("font-size: 9px; color: #6E889C;")
    memory.addWidget(w.history_count_label)
    memory.addStretch()

    # ==========================================
    # CONVERSATION / COMMAND LINK (Bottom Center)
    # ==========================================
    w.chat_panel, chat_layout = panel("CONVERSATION", action_text="Clear")
    model_controls = QHBoxLayout()
    model_controls.setSpacing(6)
    w.mode_selector = QComboBox()
    w.mode_selector.addItems(["FAST", "DEEP"])
    w.mode_selector.setCurrentText(getattr(w.controller, "mode", Mode.FAST).value)
    w.mode_selector.setAccessibleName("Mod AI FAST sau DEEP")

    model = getattr(getattr(w.controller, "settings", None), "model", "qwen2.5:7b-instruct")
    w.model_label = label(model, "muted")
    w.model_label.setStyleSheet("color: #6E889C; font-size: 10px;")
    w.generation_status = label("Verificare necesară", "gold")
    w.generation_status.setStyleSheet("color: #F3BD38; font-size: 10px;")
    model_controls.addWidget(w.mode_selector)
    model_controls.addWidget(w.model_label, 1)
    model_controls.addWidget(w.generation_status)
    chat_layout.addLayout(model_controls)

    w.chat = QTextEdit()
    w.chat.setReadOnly(True)
    w.chat.setMinimumHeight(45)
    w.chat.setStyleSheet(
        "background: #050E17; border: 1px solid #143247; border-radius: 6px; padding: 6px; font-size: 12px; color: #D5E4EC;"
    )
    chat_layout.addWidget(w.chat, 1)

    composer = QHBoxLayout()
    composer.setSpacing(6)
    w.entry = QLineEdit()
    w.entry.setAccessibleName("Prompt")
    w.entry.setPlaceholderText("Type your message to JARVIS…")
    w.entry.setStyleSheet(
        "color: #E0EEF8; background: #061421; border: 1px solid #183C52; border-radius: 6px; padding: 6px 10px; font-size: 12px;"
    )

    btn_clip = QPushButton()
    btn_clip.setIcon(icon("Clip"))
    btn_clip.setFixedSize(28, 28)
    btn_clip.setStyleSheet("border: 1px solid #183C52; border-radius: 4px; background: #061421;")

    w.button = QPushButton("Send")
    w.button.setObjectName("primary")
    w.button.setIcon(icon("Send"))

    btn_mic = QPushButton()
    btn_mic.setIcon(icon("Mic"))
    btn_mic.setFixedSize(28, 28)
    btn_mic.setStyleSheet("border: 1px solid #183C52; border-radius: 4px; background: #061421;")

    composer.addWidget(btn_clip)
    composer.addWidget(w.entry, 1)
    composer.addWidget(w.button)
    composer.addWidget(btn_mic)
    chat_layout.addLayout(composer)

    w.chat_panel.setMinimumHeight(140)
    w.chat_panel.setMaximumHeight(260)

    # Bottom strip holds bottom row
    w.bottom_strip = QWidget()
    w.bottom_layout = QGridLayout(w.bottom_strip)
    w.bottom_layout.setContentsMargins(0, 0, 0, 0)
    w.bottom_layout.setSpacing(GAP)
    w.workspace_layout.addWidget(w.bottom_strip)

    shell.addWidget(workspace, 1)

    # ==========================================
    # SECONDARY PAGE WORKSPACES
    # ==========================================

    # --- AGENTS PAGE WORKSPACE ---
    w.agents_workspace_panel = HUDPanel()
    w.agents_workspace_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    aw_layout = QHBoxLayout(w.agents_workspace_panel)
    aw_layout.setContentsMargins(12, 10, 12, 10)
    aw_layout.setSpacing(10)

    aw_left = QVBoxLayout()
    aw_left.setSpacing(8)
    aw_left.addWidget(label("✧ REGISTRU APROBĂRI ȘI IZOLARE", "sectionTitle"))

    aw_sec_box = QFrame()
    aw_sec_box.setStyleSheet("background: #040E18; border: 1px solid #143247; border-radius: 6px; padding: 8px;")
    sec_layout = QVBoxLayout(aw_sec_box)
    sec_layout.setSpacing(4)
    sec_layout.addWidget(label("Izolare WindowsTestSandbox (Faza 2.2D)", "cardHeading"))
    sec_desc = label("• AppContainer: fără capabilități de rețea sau fișiere externe\n"
                     "• Job Object: limită 25% CPU, 256 MiB RAM, 1 proces activ\n"
                     "• Staging SHA-256: copiere verificată pre/post-execuție\n"
                     "• SecurityGate: tests.execute unconditionally BLOCKED\n"
                     "• Execuție aprobată: inițiată exclusiv manual de operator", "muted")
    sec_desc.setStyleSheet("font-size: 9px; color: #859BAE;")
    sec_layout.addWidget(sec_desc)
    aw_left.addWidget(aw_sec_box)

    aw_appr_box = QFrame()
    aw_appr_box.setStyleSheet("background: #040E18; border: 1px solid #143247; border-radius: 6px; padding: 8px;")
    appr_layout = QVBoxLayout(aw_appr_box)
    appr_layout.setSpacing(5)
    appr_layout.addWidget(label("Aprobare Umană Activă & Execuție", "cardHeading"))
    w.agents_active_approval_label = label("Nicio cerere de aprobare în așteptare.", "gold")
    w.agents_active_approval_label.setStyleSheet("color: #F3BD38; font-size: 10px;")
    appr_layout.addWidget(w.agents_active_approval_label)

    # Dedicated sandbox execution controls wired directly on window
    w.test_execution_status = label("Test Sandbox • Idle", "gold")
    w.test_execution_status.setStyleSheet("font-size: 10px; color: #F3BD38; font-weight: 600;")
    w.test_execution_detail = label("tests.execute blocat în SecurityGate (Faza 2.2D)", "muted")
    w.test_execution_detail.setStyleSheet("font-size: 9px; color: #859BAE;")
    w.execute_approved_button = QPushButton("Execută test aprobat…")
    w.execute_approved_button.setEnabled(False)
    w.execute_approved_button.setToolTip("Execută testul aprobat uman în AppContainer + Job Object")
    w.execute_approved_button.setStyleSheet(
        "background: #0D2436; border: 1px solid #00D9F4; color: #00D9F4; font-weight: 600; border-radius: 4px; padding: 6px 10px;"
    )
    if hasattr(w, "run_approved_test"):
        w.execute_approved_button.clicked.connect(w.run_approved_test)

    appr_layout.addWidget(w.test_execution_status)
    appr_layout.addWidget(w.test_execution_detail)
    appr_layout.addWidget(w.execute_approved_button)
    aw_left.addWidget(aw_appr_box)

    aw_bridge_box = QFrame()
    aw_bridge_box.setStyleSheet("background: #040E18; border: 1px solid #143247; border-radius: 6px; padding: 8px;")
    bb_layout = QVBoxLayout(aw_bridge_box)
    bb_layout.setSpacing(4)
    bb_layout.addWidget(label("Bridges Locale & Fleet Status", "cardHeading"))
    bb_desc = label("• OpenCode CLI: http://127.0.0.1:4096 (local bridge)\n"
                    "• Ollama Engine: http://127.0.0.1:11434 (Qwen 2.5 7B)\n"
                    "• Izolare Sandbox: Job Object activ, Staging protejat", "muted")
    bb_desc.setStyleSheet("font-size: 9px; color: #859BAE;")
    bb_layout.addWidget(bb_desc)
    bb_btns = QHBoxLayout()
    btn_oc_st = QPushButton("OpenCode Status")
    btn_oc_st.clicked.connect(lambda: w.submit("/opencode status"))
    btn_oc_pb = QPushButton("Probă OpenCode")
    btn_oc_pb.clicked.connect(lambda: w.submit("/opencode probe"))
    bb_btns.addWidget(btn_oc_st)
    bb_btns.addWidget(btn_oc_pb)
    bb_layout.addLayout(bb_btns)
    aw_left.addWidget(aw_bridge_box)
    aw_left.addStretch()
    aw_layout.addLayout(aw_left, 2)

    aw_right = QVBoxLayout()
    aw_right.setSpacing(6)
    aw_right.addWidget(label("✧ ISTORIC OPERAȚIUNI & EXECUȚII REALE (SQLITE)", "sectionTitle"))

    w.agents_history_tabs = QPlainTextEdit()
    w.agents_history_tabs.setReadOnly(True)
    w.agents_history_tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    w.agents_history_tabs.setStyleSheet(
        "background: #040E18; border: 1px solid #143247; border-radius: 6px; "
        "color: #C8DCE8; font-family: 'Consolas', 'Segoe UI Monospace', monospace; font-size: 11px; padding: 8px;"
    )
    w.agents_history_tabs.setPlainText("Se încarcă istoricul operațiunilor din SQLite…")
    aw_right.addWidget(w.agents_history_tabs, 1)

    aw_hist_actions = QHBoxLayout()
    aw_refresh_btn = QPushButton("🔄 Reîmprospătează registru")
    aw_refresh_btn.setFixedHeight(24)
    aw_refresh_btn.clicked.connect(lambda: w.refresh_agents_workspace() if hasattr(w, "refresh_agents_workspace") else None)
    aw_hist_actions.addWidget(aw_refresh_btn)
    aw_hist_actions.addStretch()
    aw_right.addLayout(aw_hist_actions)
    aw_layout.addLayout(aw_right, 3)

    w.page_layouts["Agents"].insertWidget(1, w.agents_workspace_panel)

    # --- TASKS PAGE WORKSPACE ---
    w.tasks_workspace_panel = HUDPanel()
    w.tasks_workspace_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    tw_layout = QHBoxLayout(w.tasks_workspace_panel)
    tw_layout.setContentsMargins(12, 10, 12, 10)
    tw_layout.setSpacing(10)

    tw_left = QVBoxLayout()
    tw_left.setSpacing(6)
    tw_left.addWidget(label("✧ REGISTRU SARCINI SQLITE", "sectionTitle"))

    tw_filter_row = QHBoxLayout()
    tw_filter_row.setSpacing(4)
    w.tasks_search = QLineEdit()
    w.tasks_search.setPlaceholderText("Filtrează sarcini…")
    w.tasks_search.setStyleSheet("color: #E0EEF8; background: #061421; border: 1px solid #183C52; border-radius: 4px; padding: 4px 8px; font-size: 11px;")
    w.tasks_search.textChanged.connect(lambda txt: w.filter_tasks(txt) if hasattr(w, "filter_tasks") else None)
    tw_filter_row.addWidget(w.tasks_search, 1)

    w.tasks_filter_all = QPushButton("Toate")
    w.tasks_filter_active = QPushButton("Active")
    w.tasks_filter_done = QPushButton("Finalizate")
    for btn, flt in ((w.tasks_filter_all, "all"), (w.tasks_filter_active, "active"), (w.tasks_filter_done, "done")):
        btn.setFixedHeight(24)
        btn.clicked.connect(lambda checked=False, f=flt: w.set_task_filter(f) if hasattr(w, "set_task_filter") else None)
        tw_filter_row.addWidget(btn)
    tw_left.addLayout(tw_filter_row)

    w.tasks_view = QPlainTextEdit()
    w.tasks_view.setReadOnly(True)
    w.tasks_view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    w.tasks_view.setStyleSheet(
        "background: #040E18; border: 1px solid #143247; border-radius: 6px; "
        "color: #C8DCE8; font-family: 'Consolas', 'Segoe UI Monospace', monospace; font-size: 11px; padding: 8px;"
    )
    tw_left.addWidget(w.tasks_view, 1)

    tw_actions = QHBoxLayout()
    tw_add_btn = QPushButton("+ Adaugă sarcină")
    tw_add_btn.setFixedHeight(26)
    tw_add_btn.clicked.connect(w.prepare_task)
    tw_refresh_btn = QPushButton("🔄 Reîmprospătează")
    tw_refresh_btn.setFixedHeight(26)
    tw_refresh_btn.clicked.connect(lambda: w.submit("/tasks"))
    tw_actions.addWidget(tw_add_btn)
    tw_actions.addWidget(tw_refresh_btn)
    tw_actions.addStretch()
    tw_left.addLayout(tw_actions)
    tw_layout.addLayout(tw_left, 1)

    tw_right = QVBoxLayout()
    tw_right.setSpacing(6)
    tw_right.addWidget(label("✧ DETALII ȘI EXECUȚIE SARCINĂ", "sectionTitle"))
    w.task_inspector = QPlainTextEdit()
    w.task_inspector.setReadOnly(True)
    w.task_inspector.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    w.task_inspector.setStyleSheet(
        "background: #040E18; border: 1px solid #143247; border-radius: 6px; "
        "color: #D5E4EC; font-size: 11px; padding: 8px; line-height: 1.4;"
    )
    w.task_inspector.setPlainText(
        "Selectează sau adaugă o sarcină cu /task add <descriere>.\n\n"
        "Comenzi disponibile:\n"
        "• /tasks — afișează toate sarcinile locale din SQLite\n"
        "• /task add <descriere> — adaugă o sarcină nouă\n"
        "• /task done <id> — marchează sarcina ca finalizată\n\n"
        "Informații execuție:\n"
        "• Sarcinile active pot fi atribuite agenților Coder, Tester sau Research.\n"
        "• Toate execuțiile de cod necesită aprobare umană prealabilă și validare SHA-256.\n"
        "• Rulările de test se desfășoară exclusiv în WindowsTestSandbox (AppContainer + Job Object)."
    )
    tw_right.addWidget(w.task_inspector, 1)
    tw_layout.addLayout(tw_right, 1)

    w.page_layouts["Tasks"].insertWidget(1, w.tasks_workspace_panel)

    # --- CALENDAR PAGE ---
    calendar, layout = panel("CALENDAR")
    layout.addWidget(label("NOT IMPLEMENTED", "gold"))
    layout.addWidget(label("Programarea și sincronizarea evenimentelor nu sunt implementate.\n"
                           "Data și ora din header provin din ceasul local al sistemului.", "muted"))
    w.page_layouts["Calendar"].insertWidget(1, calendar)

    # --- TOOLS PAGE ---
    tools, layout = panel("LOCAL TOOLS")
    layout.addWidget(label("Acțiunile Windows necesită confirmare Security Gate.", "muted"))
    for title, command in (("Notepad", "/open notepad"), ("Calculator", "/open calculator"),
                           ("Paint", "/open paint"), ("Explorer", "/open explorer"),
                           ("Command guide", "/help")):
        action(w, title, lambda checked=False, cmd=command: w.submit(cmd), layout)
    w.page_layouts["Tools"].insertWidget(1, tools)
    w.page_layouts["Tools"].insertWidget(2, w.bridge_panel)

    # --- SETTINGS PAGE ---
    settings, layout = panel("SETTINGS / LOCAL ENGINE")
    w.reduce_motion_checkbox = QCheckBox("Reduce Motion (Oprește rotația și pulsația AI Core)")
    w.reduce_motion_checkbox.setStyleSheet("color: #E0EEF8; font-size: 11px;")
    w.reduce_motion_checkbox.toggled.connect(lambda checked: setattr(w, "reduce_motion", checked))
    layout.addWidget(w.reduce_motion_checkbox)

    engine = getattr(getattr(w.controller, "settings", None), "engine", None)
    text = (f"FAST: {engine.fast_model}\nDEEP: {engine.deep_model}\n"
            f"Endpoint: {engine.endpoint}\nContext: {engine.num_ctx}\n"
            f"keep_alive: {engine.keep_alive}\nConfigurație: jarvis_ai.toml"
            if engine else "Configurație indisponibilă.")
    layout.addWidget(label(text, "muted"))
    layout.addWidget(label("Editarea setărilor din UI nu este permisă. Modificările se fac în jarvis_ai.toml.", "gold"))
    w.page_layouts["Settings"].insertWidget(1, settings)

    w.detail_panels = {"Agents": w.agent_panel, "Tasks": w.tasks_panel,
                       "Academic Hub": w.project_panel, "Memory": w.memory_panel}


def reflow_dashboard(w):
    bucket = 0 if w.width() < 1050 else (1 if w.width() < 1280 else 2)
    short = w.height() < 900
    key = (bucket, short, w.selected_section)
    if w.compact == key:
        return
    w.compact = key
    w.setStyleSheet(stylesheet(compact=short))

    w.globe.setMinimumHeight(130 if short else 185)
    w.core_panel.setMinimumHeight(180 if short else 240)
    w.sidebar.setFixedWidth(172 if bucket == 0 else SIDEBAR)
    w.agent_scroll.setMinimumHeight(60 if short else 75)

    panels = (w.core_panel, w.tasks_panel, w.agent_panel, w.project_panel,
              w.quick_panel, w.system_panel, w.memory_panel)

    for widget in (*panels, w.chat_panel):
        widget.layout().setContentsMargins(10 if short else 14, 5 if short else 8,
                                           10 if short else 14, 7 if short else 10)
        widget.layout().setSpacing(3 if short else 6)

    for widget in (*panels, w.chat_panel):
        w.grid.removeWidget(widget)
        w.bottom_layout.removeWidget(widget)
        for layout in w.page_layouts.values():
            layout.removeWidget(widget)

    for column in range(3):
        w.grid.setColumnStretch(column, 0)
        w.bottom_layout.setColumnStretch(column, 0)

    if bucket == 0:
        for row, widget in enumerate(panels):
            w.grid.addWidget(widget, row, 0)
        w.grid.setColumnStretch(0, 1)
    else:
        # Top Row: AI Core (Hero panel, 2 cols) + Active Tasks (1 col)
        w.grid.addWidget(w.core_panel, 0, 0, 1, 2)
        w.grid.addWidget(w.tasks_panel, 0, 2)
        # Middle Row: Agents (1 col) + Project (1 col) + Quick Commands (1 col)
        w.grid.addWidget(w.agent_panel, 1, 0)
        w.grid.addWidget(w.project_panel, 1, 1)
        w.grid.addWidget(w.quick_panel, 1, 2)
        for column, stretch in enumerate((4, 4, 3)):
            w.grid.setColumnStretch(column, stretch)

    wide_dashboard = bucket == 2 and w.selected_section == "Dashboard"
    if wide_dashboard:
        # Bottom Row: System Monitor (1 col) + Conversation (1 col) + Memory (1 col)
        w.bottom_layout.addWidget(w.system_panel, 0, 0)
        w.bottom_layout.addWidget(w.chat_panel, 0, 1)
        w.bottom_layout.addWidget(w.memory_panel, 0, 2)
        for column, stretch in enumerate((3, 6, 3)):
            w.bottom_layout.setColumnStretch(column, stretch)
    else:
        if bucket != 0:
            w.grid.addWidget(w.system_panel, 2, 0)
            w.grid.addWidget(w.memory_panel, 2, 1, 1, 2)
        w.bottom_layout.addWidget(w.chat_panel, 0, 0)
        w.bottom_layout.setColumnStretch(0, 1)

    if w.selected_section in w.detail_panels:
        widget = w.detail_panels[w.selected_section]
        w.grid.removeWidget(widget)
        w.bottom_layout.removeWidget(widget)
        w.page_layouts[w.selected_section].insertWidget(1, widget)
        if w.selected_section in ("Agents", "Tasks"):
            w.page_layouts[w.selected_section].setStretch(1, 0)
            w.page_layouts[w.selected_section].setStretch(2, 1)

    w.section_stack.setVisible(w.selected_section != "Chat")
    if w.selected_section == "Chat":
        w.chat_panel.setMaximumHeight(16777215)
        w.chat.setMinimumHeight(100)
    elif w.selected_section == "Dashboard":
        w.chat_panel.setMaximumHeight(175 if short else 235)
        w.chat.setMinimumHeight(40 if short else 55)
    else:
        # Compact conversation strip on secondary pages so main workspace doesn't scroll
        w.chat_panel.setMaximumHeight(125 if short else 140)
        w.chat.setMinimumHeight(35)

    w.workspace_layout.setStretch(1, 1 if w.selected_section != "Chat" else 0)
    w.workspace_layout.setStretch(2, 1 if w.selected_section == "Chat" else 0)

    for widget in (*panels, w.chat_panel):
        widget.show()
