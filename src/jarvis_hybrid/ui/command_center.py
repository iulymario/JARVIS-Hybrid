"""HUD composition and page routing; does not own AI, persistence or permissions."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QPlainTextEdit,
    QProgressBar, QPushButton, QScrollArea, QStackedWidget, QTextEdit,
    QVBoxLayout, QWidget,
)
from jarvis_hybrid.core.engine import Mode
from jarvis_hybrid.ui.components import label, panel
from jarvis_hybrid.ui.globe import AICore
from jarvis_hybrid.ui.navigation import SECTIONS, build_navigation


def scroll_area(content):
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidget(content)
    return scroll


def action(owner, text, callback, layout):
    button = QPushButton(text)
    button.clicked.connect(callback)
    layout.addWidget(button)
    owner.quick_buttons.append(button)
    return button


def build_command_center(w):
    w.selected_section = "Dashboard"
    w.quick_buttons = []
    body = QWidget()
    shell = QHBoxLayout(body)
    shell.setContentsMargins(0, 0, 0, 0)
    shell.setSpacing(0)
    w.setCentralWidget(body)

    w.sidebar = QFrame()
    w.sidebar.setObjectName("sidebar")
    w.sidebar.setFixedWidth(210)
    side = QVBoxLayout(w.sidebar)
    side.setContentsMargins(14, 20, 14, 14)
    side.setSpacing(10)
    side.addWidget(label("J A R V I S", "brand"))
    side.addWidget(label("COMMAND CENTER", "brandSubtitle"))
    sidebar_content = QWidget()
    sidebar_content.setObjectName("sidebarContent")
    menu = QVBoxLayout(sidebar_content)
    menu.setContentsMargins(0, 16, 0, 12)
    menu.setSpacing(5)
    menu.addWidget(label("NAVIGATION", "sectionTitle"))
    build_navigation(w, menu)
    menu.addSpacing(18)
    menu.addWidget(label("QUICK COMMANDS", "sectionTitle"))
    for title, command in (("Command guide", "/help"), ("Choose project", "/project"),
                           ("Scan project", "/scan"), ("Local briefing", "/brief"),
                           ("Show tasks", "/tasks"), ("Open project", "/open project"),
                           ("Open VS Code", "/open vscode")):
        button = action(w, title, lambda checked=False, cmd=command: w.submit(cmd), menu)
        button.setToolTip(command)
    w.add_task_button = action(w, "+ New task", w.prepare_task, menu)
    menu.addStretch()
    menu.addSpacing(16)
    menu.addWidget(label("PERMISSION GATE", "sectionTitle"))
    menu.addWidget(label("Deny by default\nWindows actions require approval.", "muted"))
    w.navigation_scroll = scroll_area(sidebar_content)
    side.addWidget(w.navigation_scroll, 1)
    w.stop_button = QPushButton("EMERGENCY STOP")
    w.stop_button.setObjectName("stop")
    w.stop_button.clicked.connect(w.emergency_stop)
    side.addWidget(w.stop_button)
    w.reset_button = QPushButton("Reset Operations")
    w.reset_button.clicked.connect(w.reset_operations)
    side.addWidget(w.reset_button)
    side.addWidget(label("Oprește operațiunile gestionate.\nAplicațiile deja deschise rămân deschise.", "muted"))
    shell.addWidget(w.sidebar)

    workspace = QWidget()
    workspace.setObjectName("workspace")
    w.workspace_layout = QVBoxLayout(workspace)
    w.workspace_layout.setContentsMargins(16, 12, 16, 14)
    w.workspace_layout.setSpacing(10)
    header = QHBoxLayout()
    titles = QVBoxLayout()
    titles.setSpacing(2)
    titles.addWidget(label("COMMAND CENTER", "heading"))
    titles.addWidget(label("LOCAL INTELLIGENCE / HUMAN AUTHORITY", "muted"))
    header.addLayout(titles, 1)
    clock = QVBoxLayout()
    clock.setSpacing(0)
    w.date_label = label("", "muted")
    w.clock_label = label("", "clock")
    clock.addWidget(w.date_label)
    clock.addWidget(w.clock_label)
    header.addLayout(clock)
    w.status = label("IDLE", "stateBadge")
    w.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
    w.status.setMinimumWidth(85)
    header.addWidget(w.status)
    w.workspace_layout.addLayout(header)
    w.status_detail = label("Pregătit pentru operațiuni locale.", "muted")
    w.status_detail.setMaximumHeight(42)
    w.status_detail.setToolTip("Starea operațiunii reale; navigarea nu modifică această stare.")
    w.workspace_layout.addWidget(w.status_detail)

    w.section_stack = QStackedWidget()
    w.canvas = QWidget()
    w.canvas.setObjectName("canvas")
    w.grid = QGridLayout(w.canvas)
    w.grid.setContentsMargins(0, 0, 3, 0)
    w.grid.setSpacing(12)
    w.scroll = scroll_area(w.canvas)
    w.section_stack.addWidget(w.scroll)
    w.page_layouts = {}
    w.section_scrolls = {"Dashboard": w.scroll}
    for name in SECTIONS[1:]:
        page = QWidget()
        page.setObjectName("canvas")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(12)
        layout.addWidget(label(name.upper(), "heading"))
        layout.addStretch()
        page_scroll = scroll_area(page)
        w.section_stack.addWidget(page_scroll)
        w.page_layouts[name] = layout
        w.section_scrolls[name] = page_scroll
    w.workspace_layout.addWidget(w.section_stack, 1)

    w.core_panel, core = panel("AI CORE")
    hero = QHBoxLayout()
    hero.setSpacing(8)
    rail = QVBoxLayout()
    rail.setSpacing(6)
    w.state_labels = {}
    for name in ("IDLE", "THINKING", "EXECUTING", "ERROR", "STOPPED"):
        item = label(name, "coreState")
        item.setMinimumWidth(83)
        item.setProperty("active", name == "IDLE")
        rail.addWidget(item)
        w.state_labels[name] = item
    rail.addStretch()
    hero.addLayout(rail)
    w.globe = AICore()
    hero.addWidget(w.globe, 1)
    core.addLayout(hero, 1)

    w.agent_panel, agents = panel("AGENTS")
    for name, detail in (("Coder Agent", "Coding / debugging"), ("Tester Agent", "Testare / verificare")):
        agents.addWidget(label(name, "cardHeading"))
        agents.addWidget(label("INACTIVE / NOT IMPLEMENTED", "gold"))
        agents.addWidget(label(detail + " — disponibil într-o fază ulterioară.", "muted"))
    agents.addStretch()

    w.tasks_panel, tasks = panel("ACTIVE TASKS / MISSIONS")
    w.tasks_text = QPlainTextEdit()
    w.tasks_text.setReadOnly(True)
    w.tasks_text.setMinimumHeight(85)
    w.tasks_text.setPlaceholderText("Se citesc taskurile locale…")
    tasks.addWidget(w.tasks_text, 1)
    task_actions = QHBoxLayout()
    action(w, "+ Add task", w.prepare_task, task_actions)
    action(w, "Refresh", lambda: w.submit("/tasks"), task_actions)
    tasks.addLayout(task_actions)

    w.project_panel, project = panel("PROJECT / ACADEMIC HUB")
    w.project_label = label("Se citește configurația locală…")
    w.project_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    project.addWidget(w.project_label)
    project.addWidget(label("Inventar local, read-only.\nProgresul dezvoltării nu este verificat.", "muted"))
    project.addStretch()
    project_actions = QHBoxLayout()
    action(w, "Open", lambda: w.submit("/open project"), project_actions)
    action(w, "Scan", lambda: w.submit("/scan"), project_actions)
    project.addLayout(project_actions)

    w.bridge_panel, bridge = panel("CLOUD BRIDGE")
    bridge.addWidget(label("NOT IMPLEMENTED", "gold"))
    bridge.addWidget(label("Codex nu este conectat.\nNu se trimit date în cloud.", "muted"))
    bridge.addWidget(label("VOICE / AUTONOMOUS AGENTS", "sectionTitle"))
    bridge.addWidget(label("NOT IMPLEMENTED", "gold"))
    bridge.addStretch()

    w.system_panel, system = panel("SYSTEM MONITOR")
    w.cpu_label, w.ram_label = label("CPU —"), label("RAM —")
    w.cpu_bar, w.ram_bar = QProgressBar(), QProgressBar()
    for bar in (w.cpu_bar, w.ram_bar):
        bar.setTextVisible(False)
    w.ram_bar.setObjectName("goldBar")
    w.memory_label = label("Se măsoară…", "muted")
    w.monitor_detail = label("psutil / actual system measurements", "muted")
    for widget in (w.cpu_label, w.cpu_bar, w.ram_label, w.ram_bar, w.memory_label, w.monitor_detail):
        system.addWidget(widget)
    system.addStretch()

    w.memory_panel, memory = panel("MEMORY")
    w.history_count_label = label("Se citește istoricul local…")
    memory.addWidget(w.history_count_label)
    memory.addWidget(label("SQLite local • istoric păstrat", "cardHeading"))
    memory.addWidget(label("Ultima citire: maximum 100 de mesaje.\nNu reprezintă totalul bazei de date.", "muted"))
    memory.addWidget(label("Stocare necriptată. Fără sincronizare cloud.", "muted"))
    memory.addStretch()

    w.chat_panel, chat_layout = panel("COMMAND LINK / CONVERSATION")
    model_controls = QHBoxLayout()
    w.mode_selector = QComboBox()
    w.mode_selector.addItems(["FAST", "DEEP"])
    w.mode_selector.setCurrentText(getattr(w.controller, "mode", Mode.FAST).value)
    w.mode_selector.setAccessibleName("Mod AI FAST sau DEEP")
    w.mode_selector.setToolTip("FAST: conversație directă. DEEP: raționament permis.")
    model = getattr(getattr(w.controller, "settings", None), "model", "local")
    w.model_label = label(model, "muted")
    w.generation_status = label("Verificare necesară", "gold")
    model_controls.addWidget(w.mode_selector)
    model_controls.addWidget(w.model_label, 1)
    model_controls.addWidget(w.generation_status)
    chat_layout.addLayout(model_controls)
    w.chat = QTextEdit()
    w.chat.setReadOnly(True)
    w.chat.setMinimumHeight(68)
    chat_layout.addWidget(w.chat, 1)
    composer = QHBoxLayout()
    w.entry = QLineEdit()
    w.entry.setAccessibleName("Prompt")
    w.entry.setPlaceholderText("Mesaj pentru JARVIS sau /help…")
    w.button = QPushButton("Send")
    w.button.setObjectName("primary")
    composer.addWidget(w.entry, 1)
    composer.addWidget(w.button)
    chat_layout.addLayout(composer)
    w.chat_panel.setMinimumHeight(225)
    w.chat_panel.setMaximumHeight(280)

    w.bottom_strip = QWidget()
    w.bottom_layout = QGridLayout(w.bottom_strip)
    w.bottom_layout.setContentsMargins(0, 0, 0, 0)
    w.bottom_layout.setSpacing(12)
    w.workspace_layout.addWidget(w.bottom_strip)
    shell.addWidget(workspace, 1)

    # Informational pages are explicit about what has not been implemented.
    calendar, layout = panel("CALENDAR")
    layout.addWidget(label("NOT IMPLEMENTED", "gold"))
    layout.addWidget(label("Programarea și sincronizarea evenimentelor nu sunt implementate.\n"
                           "Data și ora din header provin din ceasul local al sistemului.", "muted"))
    w.page_layouts["Calendar"].insertWidget(1, calendar)
    tools, layout = panel("LOCAL TOOLS")
    layout.addWidget(label("Acțiunile Windows necesită confirmare Security Gate.", "muted"))
    for title, command in (("Notepad", "/open notepad"), ("Calculator", "/open calculator"),
                           ("Paint", "/open paint"), ("Explorer", "/open explorer"),
                           ("Command guide", "/help")):
        action(w, title, lambda checked=False, cmd=command: w.submit(cmd), layout)
    w.page_layouts["Tools"].insertWidget(1, tools)
    settings, layout = panel("SETTINGS / READ ONLY")
    engine = getattr(getattr(w.controller, "settings", None), "engine", None)
    text = (f"FAST: {engine.fast_model}\nDEEP: {engine.deep_model}\n"
            f"Endpoint: {engine.endpoint}\nContext: {engine.num_ctx}\n"
            f"keep_alive: {engine.keep_alive}\nConfigurație: jarvis_ai.toml"
            if engine else "Configurație indisponibilă.")
    layout.addWidget(label(text, "muted"))
    layout.addWidget(label("Editarea setărilor din UI nu este implementată.", "gold"))
    w.page_layouts["Settings"].insertWidget(1, settings)
    w.detail_panels = {"Agents": w.agent_panel, "Tasks": w.tasks_panel,
                       "Academic Hub": w.project_panel, "Memory": w.memory_panel}


def reflow_dashboard(w):
    bucket = 0 if w.width() < 1050 else (1 if w.width() < 1280 else 2)
    key = (bucket, w.selected_section)
    if w.compact == key:
        return
    w.compact = key
    w.sidebar.setFixedWidth(178 if bucket == 0 else 210)
    panels = (w.core_panel, w.tasks_panel, w.agent_panel, w.project_panel,
              w.bridge_panel, w.system_panel, w.memory_panel)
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
        w.grid.addWidget(w.core_panel, 0, 0, 1, 2)
        w.grid.addWidget(w.tasks_panel, 0, 2)
        w.grid.addWidget(w.agent_panel, 1, 0)
        w.grid.addWidget(w.project_panel, 1, 1)
        w.grid.addWidget(w.bridge_panel, 1, 2)
        for column, stretch in enumerate((4, 4, 3)):
            w.grid.setColumnStretch(column, stretch)
    wide_dashboard = bucket == 2 and w.selected_section == "Dashboard"
    if wide_dashboard:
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
    w.section_stack.setVisible(w.selected_section != "Chat")
    w.chat_panel.setMaximumHeight(16777215 if w.selected_section == "Chat" else 280)
    w.workspace_layout.setStretch(3, 1 if w.selected_section == "Chat" else 0)
    # Reparenting between layouts must not retain an explicit hidden flag.
    for widget in (*panels, w.chat_panel):
        widget.show()
