from pathlib import Path
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QSizePolicy, QTextEdit, QVBoxLayout, QWidget,
)
from jarvis_hybrid.security.gate import SecurityGate
from jarvis_hybrid.core.engine import Mode
from jarvis_hybrid.services.system_monitor import SystemMonitor
from jarvis_hybrid.ui.globe import AICore
from jarvis_hybrid.ui.operations import Operations, State


def label(text, name=None):
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    widget.setWordWrap(True)
    widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    widget.setMinimumHeight(18)
    return widget


def panel(title):
    frame = QFrame()
    frame.setObjectName("panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 15, 18, 15)
    layout.setSpacing(10)
    layout.addWidget(label(title, "panelTitle"))
    return frame, layout


class MainWindow(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.operations = Operations(getattr(controller, "gate", SecurityGate()), self)
        self.approval_box = None
        self.approval_request = None
        self.closed = False
        self.history_loaded = False
        self.active_request = None
        self.streamed = False
        self.stream_channel = None
        self.response_started = None
        self.compact = None
        self.setWindowTitle("JARVIS • Command Center — Faza 1.3")
        self.resize(1440, 940)
        self.setMinimumSize(760, 600)
        self.setStyleSheet(Path(__file__).with_name("theme.qss").read_text(encoding="utf-8"))
        body = QWidget()
        shell = QHBoxLayout(body)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.setCentralWidget(body)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(176)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 18, 14, 14)
        side.setSpacing(10)
        side.addWidget(label("JARVIS", "brand"))
        side.addWidget(label("HYBRID / LOCAL CORE", "muted"))
        navigation = QWidget()
        nav = QVBoxLayout(navigation)
        nav.setContentsMargins(0, 12, 0, 8)
        nav.setSpacing(8)
        nav.addWidget(label("QUICK COMMANDS", "panelTitle"))
        navigation_scroll = QScrollArea()
        navigation_scroll.setWidgetResizable(True)
        navigation_scroll.setFrameShape(QFrame.Shape.NoFrame)
        navigation_scroll.setWidget(navigation)
        side.addWidget(navigation_scroll, 1)
        self.quick_buttons = []
        for title, command in [("Command guide", "/help"), ("Choose project", "/project"),
                               ("Scan project", "/scan"), ("Local briefing", "/brief"),
                               ("Show tasks", "/tasks"), ("Open project", "/open project"),
                               ("Open VS Code", "/open vscode")]:
            button = QPushButton(title)
            button.setToolTip(command)
            button.clicked.connect(lambda checked=False, cmd=command: self.submit(cmd))
            nav.addWidget(button)
            self.quick_buttons.append(button)
        self.add_task_button = QPushButton("+ New task")
        self.add_task_button.clicked.connect(self.prepare_task)
        self.quick_buttons.append(self.add_task_button)
        nav.addWidget(self.add_task_button)
        nav.addStretch()
        nav.addWidget(label("PERMISSION GATE", "panelTitle"))
        nav.addWidget(label("Deny by default\nWindows actions require approval.", "muted"))
        self.stop_button = QPushButton("EMERGENCY STOP")
        self.stop_button.setObjectName("stop")
        self.stop_button.clicked.connect(self.emergency_stop)
        side.addWidget(self.stop_button)
        self.reset_button = QPushButton("Reset operations")
        self.reset_button.clicked.connect(self.reset_operations)
        side.addWidget(self.reset_button)
        side.addWidget(label("Stop applies to managed work. Already opened apps remain open.", "muted"))
        shell.addWidget(sidebar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.canvas = QWidget()
        self.canvas.setObjectName("canvas")
        content = QVBoxLayout(self.canvas)
        content.setContentsMargins(22, 20, 22, 20)
        content.setSpacing(14)
        header = QHBoxLayout()
        title = QVBoxLayout()
        title.addWidget(label("COMMAND CENTER", "heading"))
        title.addWidget(label("LOCAL INTELLIGENCE  /  HUMAN AUTHORITY", "muted"))
        header.addLayout(title, 1)
        self.status = label("IDLE", "gold")
        header.addWidget(self.status)
        content.addLayout(header)
        self.status_detail = label("Pregătit pentru operațiuni locale.", "muted")
        content.addWidget(self.status_detail)
        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        content.addLayout(self.grid)

        self.agent_panel, agents = panel("AGENTS")
        agents.addWidget(label("01  Coder Agent"))
        agents.addWidget(label("INACTIVE / NOT IMPLEMENTED", "gold"))
        agents.addWidget(label("Coding și debugging vor fi disponibile într-o fază ulterioară.", "muted"))
        agents.addSpacing(8)
        agents.addWidget(label("02  Tester Agent"))
        agents.addWidget(label("INACTIVE / NOT IMPLEMENTED", "gold"))
        agents.addWidget(label("Nicio execuție de teste autonomă.", "muted"))
        agents.addStretch()

        self.core_panel, core = panel("AI CORE / OLLAMA")
        self.globe = AICore()
        core.addWidget(self.globe, 1)
        model = getattr(getattr(controller, "settings", None), "model", "local")
        self.model_label = label(f"{model}  •  verificare necesară", "muted")
        self.model_label.setWordWrap(True)
        self.model_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        core.addWidget(self.model_label)
        model_controls = QHBoxLayout()
        self.mode_selector = QComboBox()
        self.mode_selector.addItems(["FAST", "DEEP"])
        self.mode_selector.setCurrentText(getattr(controller, "mode", Mode.FAST).value)
        self.mode_selector.setAccessibleName("Mod AI FAST sau DEEP")
        self.mode_selector.setToolTip("FAST: conversație directă. DEEP: analiză cu raționament permis.")
        self.generation_status = label("Verificare necesară", "gold")
        model_controls.addWidget(self.mode_selector)
        model_controls.addWidget(self.generation_status, 1)
        core.addLayout(model_controls)

        self.system_panel, system = panel("SYSTEM MONITOR")
        self.cpu_label = label("CPU  —")
        self.cpu_bar = QProgressBar()
        self.cpu_bar.setTextVisible(False)
        self.ram_label = label("RAM  —")
        self.ram_bar = QProgressBar()
        self.ram_bar.setTextVisible(False)
        self.memory_label = label("Se măsoară…", "muted")
        self.monitor_detail = label("psutil / actual system measurements", "muted")
        for widget in (self.cpu_label, self.cpu_bar, self.ram_label, self.ram_bar,
                       self.memory_label, self.monitor_detail):
            system.addWidget(widget)
        system.addStretch()
        system.addWidget(label("CLOUD BRIDGE", "panelTitle"))
        system.addWidget(label("NOT IMPLEMENTED", "gold"))
        system.addWidget(label("Nu se trimit date către Codex.", "muted"))

        self.project_panel, project = panel("ACADEMIC HUB")
        self.project_label = label("Se citește configurația locală…")
        self.project_label.setTextFormat(Qt.TextFormat.PlainText)
        self.project_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        project.addWidget(self.project_label)
        project.addWidget(label("Inventar read-only. Fără modificări ale proiectului.", "muted"))
        project.addStretch()

        self.tasks_panel, tasks = panel("MISSIONS / TASKS")
        self.tasks_text = QPlainTextEdit()
        self.tasks_text.setReadOnly(True)
        self.tasks_text.setFixedHeight(86)
        self.tasks_text.setPlaceholderText("Se citesc taskurile locale…")
        tasks.addWidget(self.tasks_text)

        self.chat_panel, chat_layout = panel("COMMAND LINK / CONVERSATION")
        self.chat = QTextEdit()
        self.chat.setReadOnly(True)
        self.chat.setMinimumHeight(80)
        chat_layout.addWidget(self.chat, 1)
        toolbar = QHBoxLayout()
        self.entry = QLineEdit()
        self.entry.setPlaceholderText("Mesaj pentru JARVIS sau /help pentru comenzi…")
        self.entry.setAccessibleName("Prompt")
        self.button = QPushButton("Send  →")
        self.button.setObjectName("primary")
        toolbar.addWidget(self.entry, 1)
        toolbar.addWidget(self.button)
        chat_layout.addLayout(toolbar)
        self.chat_panel.setMinimumHeight(210)
        self.chat_panel.setMaximumHeight(270)
        self.scroll.setWidget(self.canvas)
        workspace = QWidget()
        workspace_layout = QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(0)
        workspace_layout.addWidget(self.scroll, 1)
        chat_container = QWidget()
        chat_container_layout = QVBoxLayout(chat_container)
        chat_container_layout.setContentsMargins(22, 0, 22, 16)
        chat_container_layout.addWidget(self.chat_panel)
        workspace_layout.addWidget(chat_container)
        shell.addWidget(workspace, 1)
        self.entry.returnPressed.connect(self.send)
        self.button.clicked.connect(self.send)
        self.operations.state_changed.connect(self.on_state)
        self.operations.result.connect(self.on_result)
        self.operations.failed.connect(self.on_error)
        self.operations.approval.connect(self.show_approval)
        self.operations.progress.connect(self.on_progress)
        self.operations.availability.connect(self.update_controls)
        self.mode_selector.currentTextChanged.connect(self.change_mode)
        self.monitor = SystemMonitor()
        self.monitor_timer = QTimer(self)
        self.monitor_timer.setInterval(1500)
        self.monitor_timer.timeout.connect(self.update_monitor)
        self.monitor_timer.start()
        self.update_monitor()
        self.reflow()
        self.update_controls()
        self.say("JARVIS", "Command Center pregătit. /help afișează comenzile locale.")
        if hasattr(controller, "snapshot"):
            QTimer.singleShot(0, self.load_snapshot)

    @property
    def worker(self):
        return self.operations.worker

    def reflow(self):
        compact = self.width() < 1160
        if compact == self.compact:
            return
        self.compact = compact
        for widget in (self.agent_panel, self.core_panel, self.system_panel,
                       self.project_panel, self.tasks_panel):
            self.grid.removeWidget(widget)
        for column in range(3):
            self.grid.setColumnStretch(column, 0)
        if compact:
            self.grid.addWidget(self.core_panel, 0, 0, 1, 2)
            self.grid.addWidget(self.agent_panel, 1, 0)
            self.grid.addWidget(self.system_panel, 1, 1)
            self.grid.addWidget(self.project_panel, 2, 0)
            self.grid.addWidget(self.tasks_panel, 2, 1)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 1)
        else:
            self.grid.addWidget(self.agent_panel, 0, 0)
            self.grid.addWidget(self.core_panel, 0, 1)
            self.grid.addWidget(self.system_panel, 0, 2)
            self.grid.addWidget(self.project_panel, 1, 0)
            self.grid.addWidget(self.tasks_panel, 1, 1, 1, 2)
            for column, stretch in enumerate((3, 5, 3)):
                self.grid.setColumnStretch(column, stretch)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "grid"):
            self.reflow()

    def say(self, author, text):
        self.chat.moveCursor(QTextCursor.MoveOperation.End)
        self.chat.insertPlainText(f"{author}: {text}\n\n")
        self.chat.ensureCursorVisible()

    def load_snapshot(self):
        if not self.closed:
            controller = self.controller
            def work(token, confirm):
                result = {"snapshot": controller.snapshot(token)}
                if hasattr(controller.model, "available"):
                    try:
                        result["availability"] = controller.verify_model(token)
                    except Exception as exc:
                        token.check()
                        result["model_error"] = str(exc)
                return result
            self.operations.start(State.EXECUTING, work)

    def change_mode(self, mode):
        if not hasattr(self.controller, "set_mode"):
            return
        if self.worker is not None or self.operations.stopped:
            self.mode_selector.blockSignals(True)
            self.mode_selector.setCurrentText(self.controller.mode.value)
            self.mode_selector.blockSignals(False)
            return
        self.controller.set_mode(Mode(mode))
        self.active_request = None
        self.model_label.setText(f"{self.controller.selected_model} • verificare în curs")
        self.generation_status.setText("Loading — verificare")
        controller = self.controller
        self.operations.start(State.EXECUTING, lambda token, confirm:
                              {"availability": controller.verify_model(token)})

    def prepare_task(self):
        self.entry.setText("/task add ")
        self.entry.setFocus()

    def send(self):
        self.submit(self.entry.text())

    def submit(self, message):
        message = message.strip()
        if not message or self.worker is not None or self.operations.stopped:
            return
        folder = ""
        if message.lower() == "/project":
            folder = QFileDialog.getExistingDirectory(self, "Selectează proiectul")
            if not folder:
                return
        self.entry.clear()
        self.active_request = None
        self.streamed = False
        self.stream_channel = None
        if not message.startswith("/") and hasattr(self.controller, "request"):
            try:
                self.active_request = self.controller.request(message)
            except ValueError as exc:
                self.on_error(str(exc))
                self.operations.set_state(State.ERROR)
                return
            self.response_started = time.monotonic()
            self.generation_status.setText("Loading")
            self.model_label.setText(f"{self.active_request.model} • {self.active_request.mode.value}")
        self.say("Tu", message)
        self.status_detail.setText("Comandă locală în curs…" if message.startswith("/") else "Se așteaptă răspunsul modelului local…")
        controller = self.controller
        request = self.active_request
        def work(token, confirm):
            if message.startswith("/"):
                text = controller.command(message, lambda: folder, confirm, token)
            else:
                text = (controller.chat(message, token, request=request) if request
                        else controller.chat(message, token))
            token.check()
            result = {"text": text}
            if request:
                result["request"] = request
            if hasattr(controller, "snapshot"):
                result["snapshot"] = controller.snapshot(token)
            return result
        self.operations.start(State.EXECUTING if message.startswith("/") else State.THINKING, work)

    def on_result(self, result):
        request = result.get("request")
        if request and (request != self.active_request or not self.controller.request_current(request)):
            return
        availability = result.get("availability")
        if availability and availability["revision"] == self.controller.revision:
            self.model_label.setText(f'{availability["model"]} • {availability["mode"]}')
            self.generation_status.setText("Ready — instalat")
        if "model_error" in result:
            self.generation_status.setText("Error")
            self.operations.set_state(State.ERROR)
            self.status_detail.setText(result["model_error"])
        snapshot = result.get("snapshot")
        if snapshot:
            self.project_label.setText(snapshot["project"])
            self.tasks_text.setPlainText(snapshot["tasks"])
            if not self.history_loaded:
                self.history_loaded = True
                if snapshot["history"]:
                    self.say("ISTORIC", "Ultimele mesaje salvate local")
                    for row in snapshot["history"]:
                        if row.get("thinking"):
                            self.say("RAȚIONAMENT SALVAT", row["thinking"])
                        author = "Tu" if row["role"] == "user" else f'JARVIS {row.get("model", "")}'
                        self.say(author, row["content"])
        if "text" in result:
            if not (request and self.streamed):
                self.say("JARVIS", result["text"])
            else:
                self.chat.moveCursor(QTextCursor.MoveOperation.End)
                self.chat.insertPlainText("\n\n")
            if request:
                self.generation_status.setText(f"Ready • {time.monotonic() - self.response_started:.1f}s")
        if "model_error" not in result:
            self.status_detail.setText("Operațiune locală finalizată.")

    def on_progress(self, event):
        request = event.get("request")
        if (not request or request != self.active_request or self.operations.stopped
                or not self.controller.request_current(request)):
            return
        self.generation_status.setText(event["status"])
        fragment = event.get("text")
        if fragment:
            channel = event["channel"]
            self.chat.moveCursor(QTextCursor.MoveOperation.End)
            if not self.streamed:
                self.chat.insertPlainText(f"JARVIS [{request.mode.value} / {request.model}]:\n")
            if channel != self.stream_channel:
                if channel == "thinking":
                    self.chat.insertPlainText("[Raționament transmis de model]\n")
                elif self.stream_channel == "thinking":
                    self.chat.insertPlainText("\n[Răspuns]\n")
            self.chat.insertPlainText(fragment)
            self.chat.ensureCursorVisible()
            self.streamed = True
            self.stream_channel = channel

    def on_error(self, message):
        self.generation_status.setText("Error")
        if self.streamed:
            self.say("SYSTEM", "Răspuns incomplet — nu a fost salvat ca răspuns final.")
        self.say("JARVIS", f"Eroare: {message}")
        self.status_detail.setText(f"Eroare: {message}")

    def on_state(self, state):
        self.status.setText(state.value)
        self.globe.set_state(state)

    def update_controls(self):
        available = not self.operations.stopped and self.worker is None
        self.entry.setEnabled(available)
        self.button.setEnabled(available)
        self.mode_selector.setEnabled(available)
        for button in self.quick_buttons:
            button.setEnabled(available)
        self.reset_button.setEnabled(self.operations.stopped and self.worker is None)
        if self.operations.stopped:
            pending = " Workerul încă se încheie; rezultatul va fi ignorat." if self.worker else " Poți reseta operațiunile."
            self.status_detail.setText("STOPPED — operațiuni noi blocate." + pending)
        if available:
            self.entry.setFocus()

    def show_approval(self, request):
        if self.operations.stopped:
            request.answer(False)
            return
        box = QMessageBox(self)
        box.setWindowTitle("Security Gate / Confirmare")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"{request.action.kind}\n{request.action.target}")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setWindowModality(Qt.WindowModality.NonModal)
        self.approval_box, self.approval_request = box, request
        def answered(result):
            request.answer(result == QMessageBox.StandardButton.Yes and not self.operations.stopped)
            self.approval_box = self.approval_request = None
            box.deleteLater()
        box.finished.connect(answered)
        box.show()

    def emergency_stop(self):
        self.operations.stop()
        self.generation_status.setText("Stopped")
        if self.approval_box:
            self.approval_box.reject()
        self.say("SYSTEM", "Emergency Stop activ. Rezultatele întârziate sunt ignorate. Aplicațiile deja deschise rămân deschise.")

    def reset_operations(self):
        if self.operations.reset():
            self.status_detail.setText("Resetare explicită efectuată. Operațiunile locale sunt disponibile.")
            self.load_snapshot()

    def update_monitor(self):
        try:
            data = self.monitor.sample()
            self.cpu_label.setText("CPU  — prima măsurare" if data["cpu"] is None else f'CPU  {data["cpu"]:.1f}%')
            self.cpu_bar.setValue(round(data["cpu"] or 0))
            self.ram_label.setText(f'RAM  {data["ram"]:.1f}%')
            self.ram_bar.setValue(round(data["ram"]))
            self.memory_label.setText(f'{data["used_gb"]:.1f} / {data["total_gb"]:.1f} GB utilizați')
            self.monitor_detail.setText("psutil / actual system measurements")
        except Exception as exc:
            self.cpu_label.setText("CPU  — indisponibil")
            self.ram_label.setText("RAM  — indisponibil")
            self.cpu_bar.setValue(0)
            self.ram_bar.setValue(0)
            self.memory_label.setText("Măsurători indisponibile")
            self.monitor_detail.setText(str(exc))

    def closeEvent(self, event):
        self.closed = True
        self.operations.close()
        if self.approval_box:
            self.approval_box.reject()
        self.monitor_timer.stop()
        self.globe.timer.stop()
        event.accept()
