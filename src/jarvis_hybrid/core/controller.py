from pathlib import Path
from uuid import uuid4
from jarvis_hybrid.core.cancellation import CancellationToken
from jarvis_hybrid.core.context import ContextProvider, bounded_messages
from jarvis_hybrid.core.engine import ChatRequest, Mode

from jarvis_hybrid.config import load_project, save_project
from jarvis_hybrid.security.gate import Action
from jarvis_hybrid.services.process_runner import open_app
from jarvis_hybrid.services.projects import scan_project

HELP = (
    "/project | /scan | /open project | /open vscode | /open notepad | "
    "/open calculator | /open paint | /open explorer | /task add DESCRIERE | "
    "/task done ID | /tasks | /brief. Textul obișnuit merge la AI local."
)


class Controller:
    def __init__(self, settings, database, model, gate):
        self.settings, self.db, self.model, self.gate = settings, database, model, gate
        self.mode = Mode.FAST
        self.account, self.conversation = "local", "default"
        self.revision = 0
        self.active_token = None
        self.context = ContextProvider(settings.data_dir / "jarvis_context.json")

    @property
    def selected_model(self):
        return self.settings.engine.model_for(self.mode)

    def set_mode(self, mode):
        mode = Mode(mode)
        if mode != self.mode:
            self.invalidate()
            self.mode = mode

    def set_scope(self, account, conversation):
        """Identity boundary for future UI; not an account/login implementation."""
        if not account or not conversation:
            raise ValueError("Identitate conversație invalidă.")
        if (account, conversation) != (self.account, self.conversation):
            self.invalidate()
            self.account, self.conversation = account, conversation

    def invalidate(self):
        self.revision += 1
        if self.active_token:
            self.active_token.cancel()

    def request(self, message):
        if not message.strip() or len(message) > self.settings.engine.max_prompt_chars:
            raise ValueError(f"Promptul trebuie să aibă 1–{self.settings.engine.max_prompt_chars} caractere.")
        return ChatRequest(uuid4().hex, self.revision, self.account, self.conversation,
                           self.mode, self.selected_model, message)

    def request_current(self, request):
        return (request.revision == self.revision and request.account == self.account
                and request.conversation == self.conversation and request.mode == self.mode
                and request.model == self.selected_model)

    def verify_model(self, token):
        model = self.selected_model
        mode, revision = self.mode, self.revision
        self.gate.authorize(Action("chat.local", model))
        self.model.available(model, token)
        if revision != self.revision:
            token.cancel()
        token.check()
        return {"model": model, "mode": mode.value, "revision": revision}

    def command(self, message, choose_project, confirm, token=None):
        token = token or CancellationToken()
        token.check()
        command = message.lower()
        if command == "/help":
            return HELP
        if command == "/project":
            folder = choose_project()
            if not folder:
                return "Selecție anulată."
            self.gate.authorize(Action("project.select", folder), confirm)
            token.check()
            save_project(self.settings.project_config, Path(folder))
            return f"Folder de proiect configurat: {folder}"
        if command in {"/scan", "/brief"}:
            self.gate.authorize(Action("project.scan", str(self.settings.project_config)))
            folder = load_project(self.settings.project_config)
            report = scan_project(folder, token) if folder else "Alege mai întâi folderul cu /project."
            if command == "/brief":
                self.gate.authorize(Action("tasks.read", "local"))
                report += "\nTASKURI\n" + self.db.task_list()
            return report
        if command == "/tasks":
            self.gate.authorize(Action("tasks.read", "local"))
            return self.db.task_list()
        if command.startswith("/task add "):
            self.gate.authorize(Action("tasks.add", "local"))
            self.db.add_task(message[10:].strip(), token)
            return "Task adăugat. /tasks afișează lista."
        if command.startswith("/task done "):
            self.gate.authorize(Action("tasks.done", "local"))
            try:
                task_id = int(message[11:].strip())
            except ValueError:
                return "Folosește /task done ID."
            return "Task finalizat." if self.db.finish_task(task_id, token) else "Task negăsit."
        if command.startswith("/open "):
            open_app(command[6:].strip(), load_project(self.settings.project_config), self.gate, confirm, token)
            return "Aplicație lansată."
        return "Comandă necunoscută. Folosește /help."

    def chat(self, message, token=None, request=None):
        token = token or CancellationToken()
        request = request or self.request(message)
        self.active_token = token

        def check():
            if not self.request_current(request):
                token.cancel()
            token.check()

        def emit(event):
            check()
            token.publish({"request": request, **event})

        try:
            check()
            self.gate.authorize(Action("chat.local", request.model))
            self.db.add_history("user", request.prompt, token, request)
            engine = self.settings.engine
            history = self.db.recent_history(engine.history_messages, request.account, request.conversation)
            history = bounded_messages(history, engine.history_messages, engine.history_chars)
            if hasattr(self.model, "stream"):
                system = self.context.system_message(request.prompt, history[:-1])
                result = self.model.stream([{"role": "system", "content": system}] + history,
                                           request.model, request.mode, token, emit)
                response, thinking = result.content, result.thinking
            else:
                # Injected legacy test clients; real OllamaClient always streams.
                response, thinking = self.model.chat(history), ""
            check()
            self.db.add_history("assistant", response, token, request, thinking)
            return response
        finally:
            if self.active_token is token:
                self.active_token = None

    def snapshot(self, token):
        """Read real persisted data on a worker, never during painting."""
        token.check()
        project = load_project(self.settings.project_config)
        self.gate.authorize(Action("tasks.read", "local"))
        return {"project": str(project) if project else "Niciun proiect selectat",
                "tasks": self.db.task_list(),
                "history": self.db.recent_history(100, self.account, self.conversation, metadata=True)}
