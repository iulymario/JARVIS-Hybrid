# JARVIS Hybrid — Project Overview

## 1. Viziune și Scop Final
**JARVIS Hybrid** este un asistent AI personal și de dezvoltare software care rulează **100% local pe Windows 11**, construit în **Python 3.14** cu interfață grafică **PySide6 (HUD Command Center)**, motor de inferență **Ollama**, memorie persistentă **SQLite**, control vocal local (STT/TTS), automatizări Windows securizate și agenți AI specializați (**Coder** și **Tester** prin **OpenCode** / orchestrator propriu) guvernați de aprobări umane explicite (`SecurityGate`) și mecanism de oprire imediată (`Emergency Stop`).

## 2. Principii Arhitecturale Invariante
1. **Local Intelligence / Human Authority**: Modelele LLM (Ollama / OpenCode) generează exclusiv date și propuneri neîncrezute (`untrusted output`). Textul generat de model nu este niciodată interpretat sau executat direct ca o comandă de sistem.
2. **Deny-by-Default (`SecurityGate`)**: Orice acțiune cu efecte în Windows (lansare aplicații, selectare proiect, aprobare teste, interogare OpenCode) trece prin [`SecurityGate`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/security/gate.py). Acțiunea `tests.execute` este blocată necondiționat (`PermissionError`) până la implementarea completă a `WindowsTestSandbox` (AppContainer + Job Object).
3. **Protecție la Traversare și Reparse Points**: Toate căile de disc sunt validate prin [`reject_link_chain`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/security/paths.py#L23-L34) și [`is_link_like`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/security/paths.py#L15-L20), respingând symlink-uri, NTFS junctions și orice `FILE_ATTRIBUTE_REPARSE_POINT` înainte de `resolve()`.
4. **UI Thread Safety**: Fereastra principală PySide6 nu execută niciodată I/O blocant (HTTP sau subprocese) pe firul UI; toate operațiunile rulează pe worker-ul gestionat de [`Operations`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/ui/operations.py) cu comunicare prin coadă (`queue.Queue`) și semnale Qt.
5. **Izolare Rețea pentru Servicii Locale**: Conexiunile către Ollama (`127.0.0.1:11434`) și OpenCode (`127.0.0.1:4101`) sunt restricționate strict la loopback, cu `session.trust_env = False` (fără proxy din mediu), `allow_redirects = False` și timeout-uri explicite.

## 3. Stack Tehnologic și Configurații
- **OS & Runtime**: Windows 11, Python `>=3.14,<3.15` ([`pyproject.toml`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/pyproject.toml))
- **Dependențe principale**: `PySide6==6.12.0`, `requests==2.34.2`, `psutil==7.2.2`, `pytest==9.1.1` (dev)
- **Modele Ollama (configurate în [`jarvis_ai.toml`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/jarvis_ai.toml))**:
  - `FAST`: `qwen2.5:7b-instruct` (`num_ctx=2048`, `num_predict=384`, `temperature=0.4`)
  - `DEEP`: `qwen3:4b` (`num_ctx=2048`, `deep_num_predict=2048`, `think=True`)
- **Preferințe Personalitate ([`jarvis_personality.toml`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/jarvis_personality.toml))**: `language="Auto"`, `style="Natural"`, `sarcasm="Off"`, `length="Balanced"`
- **Stocare**: SQLite 3 local (`jarvis_memory.sqlite3`) + jurnal JSONL (`opencode-audit.jsonl`)

## 4. Structura Repository-ului
- [`jarvis.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/jarvis.py) / `start_jarvis.bat`: Punctele de intrare în aplicație.
- `src/jarvis_hybrid/core/`: Motorul de cereri (`engine.py`), orchestratorul principal (`controller.py`), bugetul de context (`context.py`), personalitate (`personality.py`), separare raționament (`reasoning.py`), task-uri agenți (`agent_tasks.py`), politici și aprobări de testare (`test_execution_policy.py`, `test_approval_service.py`).
- `src/jarvis_hybrid/bridges/`: Clienți HTTP izolați pentru Ollama (`ollama.py`) și OpenCode (`opencode.py`, `opencode_safe.py`).
- `src/jarvis_hybrid/security/`: `SecurityGate` (`gate.py`) și validarea anti-reparse/symlink (`paths.py`).
- `src/jarvis_hybrid/storage/`: `Database` (`database.py`), `AgentTaskStore` (`agent_task_store.py`), `AgentOperationStore` (`agent_operation_store.py`), `TestApprovalStore` (`test_approval_store.py`).
- `src/jarvis_hybrid/services/`: `process_runner.py` (lansare binare Windows validate), `projects.py` (scanare proiecte cu limită de timp și fișiere), `system_monitor.py` (metrici CPU/RAM prin `psutil`).
- `src/jarvis_hybrid/ui/`: Interfața HUD PySide6 (`main_window.py`, `command_center.py`, `operations.py`, `globe.py`, `navigation.py`, `components.py`, `theme.qss`).
- `tests/`: 17 fișiere de test (327 funcții `def test_`), rulate izolat prin [`tools/run_tests.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/tools/run_tests.py).
