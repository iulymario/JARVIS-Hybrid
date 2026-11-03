from pathlib import Path
from uuid import uuid4
from jarvis_hybrid.core.cancellation import CancellationToken
from jarvis_hybrid.core.context import ContextProvider, conversation_messages
from jarvis_hybrid.core.reasoning import ReasoningSeparator, final_text
from jarvis_hybrid.core.engine import ChatRequest, Mode

from jarvis_hybrid.config import load_project, save_project
from jarvis_hybrid.security.gate import Action
from jarvis_hybrid.services.process_runner import open_app
from jarvis_hybrid.services.projects import scan_project

HELP = (
    "/tests prepare | /tests approve ID (fără execuție) | /opencode status | /opencode probe | /project | /scan | /open project | /open vscode | /open notepad | "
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
        self.opencode = None
        self.context = ContextProvider(settings.data_dir / "jarvis_context.json")
        if hasattr(self.db, "connect"):
            from jarvis_hybrid.storage.test_execution_store import TestExecutionStore
            exec_store = TestExecutionStore(self.db)
            exec_store.initialize()
            exec_store.reconcile_interrupted_executions()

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
        message = message.strip()
        command = message.lower()
        if command in {"/opencode status", "/opencode probe"}:
            import os
            import json
            from jarvis_hybrid.bridges.opencode_safe import SafeOpenCode
            if self.opencode is None:
                self.opencode = SafeOpenCode(os.environ.get("OPENCODE_TEST_PASSWORD", ""),
                    self.gate, self.settings.data_dir / "opencode-audit.jsonl")
            try:
                result = (self.opencode.probe(token, confirm) if command.endswith("probe")
                          else self.opencode.status(token))
                return json.dumps(result, ensure_ascii=False)
            finally:
                if self.opencode is not None:
                    token.publish({"opencode": dict(self.opencode.state)})
        if command == "/help":
            return HELP
        if (
            command == '/tests prepare'
            or command.startswith('/tests approve ')
            or command == '/tests execute'
            or command.startswith('/tests execute ')
        ):
            import json
            from jarvis_hybrid.storage.test_approval_store import TestApprovalStore
            from jarvis_hybrid.storage.test_execution_store import TestExecutionStore
            from jarvis_hybrid.core.test_execution_policy import create_test_approval_request, ALLOWED_TEST_FILE, ALLOWED_COMMAND
            from jarvis_hybrid.core.test_approval_service import issue_execution_ticket, review_registered_test
            from jarvis_hybrid.services.windows_test_sandbox import WindowsTestSandbox
            if self.gate.stopped.is_set():
                raise PermissionError('Emergency Stop activ.')
            store = TestApprovalStore(self.db)
            store.initialize()
            if command == '/tests prepare':
                request = create_test_approval_request(Path.home() / 'Desktop' / 'OpenCode_Test', ALLOWED_TEST_FILE, ALLOWED_COMMAND)
                token.check()
                with self.gate.approval_commit():
                    if not store.register(request):
                        raise ValueError('Cerere duplicată.')
                token.publish({'test_execution': {'status': 'Pending Approval', 'detail': f"ID: {request['request_id']}"}})
                return json.dumps(request, ensure_ascii=False)
            if command.startswith('/tests approve '):
                # Never route model output to this command dispatcher.
                result = review_registered_test(store, command[len('/tests approve '):].strip(), self.gate, token, confirm)
                approved_row = store.get(result['request_id'])
                token.publish({
                    'test_execution': {
                        'status': 'Approved',
                        'detail': f"ID: {result['request_id']} (fără execuție)",
                        'approved_request': approved_row,
                    }
                })
                return json.dumps(result, ensure_ascii=False) + '\nAprobare înregistrată; execuția rămâne blocată.'
            req_id = command[len('/tests execute'):].strip()
            approved = store.get(req_id) if req_id else store.get_latest_valid_approval()
            if approved is None or approved.get('status') != 'approved':
                raise PermissionError('Nu există nicio aprobare validă pentru execuție.')
            exec_store = TestExecutionStore(self.db)
            exec_store.initialize()
            ticket = issue_execution_ticket(
                store,
                approved,
                operation_id=f"op-{uuid4().hex[:12]}",
                gate=self.gate,
                token=token,
                caller_source="local_human_workflow",
            )
            report = WindowsTestSandbox().execute_approved_test(
                ticket,
                gate=self.gate,
                confirm=confirm,
                token=token,
                execution_store=exec_store,
                caller_source="local_human_workflow",
            )
            return json.dumps(report.to_dict(), ensure_ascii=False)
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
        separator = ReasoningSeparator()

        def check():
            if not self.request_current(request):
                token.cancel()
            token.check()

        def emit(event):
            check()
            if event.get('channel') == 'content':
                for channel, text in separator.feed(event['text']):
                    token.publish({'request': request, 'status': 'Thinking' if channel == 'thinking' else 'Responding',
                                   'channel': channel, 'text': text})
            else:
                token.publish({"request": request, **event})

        try:
            check()
            self.gate.authorize(Action("chat.local", request.model))
            engine = self.settings.engine
            history = self.db.recent_history(engine.history_messages, request.account, request.conversation)
            system = self.context.system_message(request.prompt, history)
            messages = conversation_messages(history, request.prompt, system, engine)
            self.db.add_history("user", request.prompt, token, request)
            if hasattr(self.model, "stream"):
                result = self.model.stream(messages,
                                           request.model, request.mode, token, emit)
                response, thinking = result.content, result.thinking
                for channel, text in separator.finish():
                    check()
                    token.publish({'request': request, 'status': 'Responding', 'channel': channel, 'text': text})
            else:
                # Injected legacy test clients; real OllamaClient always streams.
                response, thinking = self.model.chat(messages[1:]), ""
            if not final_text(response).strip():
                from jarvis_hybrid.bridges.ollama import IncompleteResponse
                raise IncompleteResponse('Modelul nu a furnizat un răspuns final.')
            check()
            self.db.add_history("assistant", response, token, request, thinking)
            return final_text(response)
        finally:
            if self.active_token is token:
                self.active_token = None

    def snapshot(self, token):
        """Read real persisted data on a worker, never during painting."""
        from jarvis_hybrid.storage.test_approval_store import TestApprovalStore
        token.check()
        project = load_project(self.settings.project_config)
        self.gate.authorize(Action("tasks.read", "local"))
        approved_test = (
            TestApprovalStore(self.db).get_latest_valid_approval()
            if hasattr(self.db, "connect")
            else None
        )
        return {"project": str(project) if project else "Niciun proiect selectat",
                "opencode": dict(self.opencode.state) if self.opencode else None,
                "approved_test": approved_test,
                "tasks": self.db.task_list(),
                "history": self.db.recent_history(100, self.account, self.conversation, metadata=True)}
