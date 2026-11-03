# JARVIS Hybrid — Architectural Decision Records (ADR)

## ADR-001: Separarea strictă între generarea AI și execuția de comenzi (`SecurityGate`)
- **Context**: Un LLM local poate halucina comenzi sau poate fi manipulat prin prompt injection din fișierele unui proiect.
- **Decizie**: Răspunsurile Ollama și OpenCode sunt tratate exclusiv ca text/date. Niciun output al modelului nu este trimis vreodată către `Controller.command()` sau `subprocess`. Toate acțiunile cu efecte locale trec prin [`SecurityGate.authorize()`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/security/gate.py#L43-L51), iar acțiunile din `CONFIRMED_ACTIONS` cer confirmare umană interactivă în UI (cu butonul implicit `No`).
- **Dovezi**: [`security/gate.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/security/gate.py), [`core/controller.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/core/controller.py#L111).

## ADR-002: Blocarea necondiționată a `tests.execute` până la `WindowsTestSandbox`
- **Context**: Rularea `python -m pytest` sau `unittest` printr-un `subprocess.Popen` standard execută cod arbitrar sub tokenul utilizatorului curent Windows, având acces la `%USERPROFILE%`, la baza SQLite și la rețea. Verificarea SHA-256 a fișierului de test previne modificarea neautorizată, dar **nu este un sandbox OS**.
- **Decizie**: Acțiunea `tests.execute` rămâne absentă din listele permise ale `SecurityGate` (ridicând `PermissionError`), iar `AgentTask` refuză inițializarea dacă `tests_executed != False`. Execuția va fi activată numai după implementarea și validarea celor 5 bariere din `WindowsTestSandbox` (AppContainer fără rețea + staging efemer + ACL minimale + Windows Job Object cu `ActiveProcessLimit=1` și `KILL_ON_JOB_CLOSE`).
- **Dovezi**: [`docs/windows-test-isolation.md`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/docs/windows-test-isolation.md), [`core/test_execution_policy.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/core/test_execution_policy.py), [`core/agent_tasks.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/core/agent_tasks.py#L41-L44).

## ADR-003: Protecție anti-symlink, NTFS junction și Reparse Points înainte de `resolve()`
- **Context**: Pe Windows, `Path.resolve()` urmărește link-urile simbolice și NTFS junctions, ceea ce poate permite evadarea dintr-un workspace autorizat sau redirecționarea fișierelor de configurare.
- **Decizie**: Orice cale de proiect, fișier de configurare, workspace OpenCode sau executabil este verificată prin `lstat()` pe fiecare componentă părinte ([`reject_link_chain`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/security/paths.py#L23-L34)) pentru a respinge `S_ISLNK`, `is_junction()` și `FILE_ATTRIBUTE_REPARSE_POINT` (`0x400`). Pentru fișierele de test se verifică suplimentar `st_nlink == 1` și identitatea descriptorului (`fstat`) înainte și după citire.
- **Dovezi**: [`security/paths.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/security/paths.py), [`core/test_execution_policy.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/core/test_execution_policy.py#L25-L45).

## ADR-004: Separarea canalului `thinking` de răspunsul final și bugetarea pe perechi complete
- **Context**: Modelele de raționament (precum `qwen3:4b`) emit gândirea internă fie în câmpul `thinking`, fie în învelișul `<think>…</think>`. În plus, întrebările anulate sau eșuate rămase în SQLite poluau contextul întrebărilor ulterioare.
- **Decizie**:
  1. [`ReasoningSeparator`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/core/reasoning.py) extrage doar învelișul explicit `<think>…</think>` de la începutul fluxului (fără filtre euristice pe proză) și îl direcționează exclusiv către fereastra „Diagnostic AI…”.
  2. Răspunsurile trunchiate (`done_reason == "length"`) sau fără text final după `</think>` ridică `IncompleteResponse` și **nu sunt salvate** ca răspuns final în SQLite.
  3. [`conversation_messages`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/core/context.py#L61-L90) trimite modelului numai perechi adiacente complete `(user, assistant)` + întrebarea curentă exact o singură dată.
- **Dovezi**: [`core/reasoning.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/core/reasoning.py), [`core/context.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/core/context.py), [`artifacts/phase1410-audit.md`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/artifacts/phase1410-audit.md).

## ADR-005: Idempotență și non-retransmitere pentru operațiile OpenCode (`AgentOperationStore`)
- **Context**: Apelurile HTTP către OpenCode pot expira (timeout) sau pot fi întrerupte, lăsând incert dacă serverul a primit și a rulat instrucțiunea. Retransmiterea oarbă poate duplica operațiuni.
- **Decizie**: Înainte de orice apel către un agent OpenCode, operația este rezervată în `AgentOperationStore` cu un index unic pe `(task_id, agent_role)` și marcată `dispatching`. La eroare de transport, operația trece în starea `unknown` (`safe_to_resend: False`) și este reconciliată doar prin inspectarea read-only a istoricului sesiunii OpenCode (`correlate_agent_response` după `parentID == user_message_id` și `finish == "stop"`).
- **Dovezi**: [`storage/agent_operation_store.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/storage/agent_operation_store.py), [`tools/test_coder_tester.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/tools/test_coder_tester.py#L220-L635).
