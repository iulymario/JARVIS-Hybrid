# JARVIS Hybrid — Development Roadmap Complet

Acest document definește fazele rămase până la un **JARVIS Hybrid utilizabil, sigur și stabil pe Windows 11**.
> **Regulă critică:** Nicio fază nu este considerată finalizată doar pentru că testele unitare cu mock-uri trec. Fiecare fază necesită validare reală în mediul local Windows 11, dovezi în `artifacts/` și aprobarea utilizatorului.

---

## 1. Separarea Nivelurilor de Produs

1. **Nivelul 1 — MVP Developer & Core Stabil (Fazele 1.5, 2.0, 2.1, 2.2, 2.3)**:
   - Consolidarea întregului cod necomis actual (327 teste), rezolvarea calității limbii române pentru conversațiile zilnice, extragerea orchestratorului Coder/Tester în `src/`, `ToolRegistry` read-only + `WorkspacePolicy`, și implementarea `WindowsTestSandbox` (AppContainer + Job Object) urmată de fluxul complet Coder (diff) → Tester (execuție izolată cu aprobare) în HUD.
2. **Nivelul 2 — Versiunea Stabilă Locală pe Windows 11 (Fazele 3.0, 3.1, 3.2)**:
   - Control vocal local (Push-to-Talk STT cu faster-whisper/whisper.cpp + TTS local Piper/SAPI), memorie semantică/căutare avansată în SQLite (FTS5), editor UI pentru setări și planificator local de task-uri/alerte cu aprobare.
3. **Nivelul 3 — Funcționalități Avansate / Opționale (Faza 4.0+)**:
   - Wake-word continuu cu consum redus, izolare Hyper-V / Windows Sandbox pentru cod extern neîncrezut, integrare Git avansată (multi-file refactoring) și conectori opționali izolați.

---

## 2. Fazele Detaliate de Dezvoltare

### FAZA 1.5 — Consolidare Working Tree, Igienă Git și Calitate Lingvistică RO (MVP)
- **Obiectiv**: Verificarea completă a celor 327 de teste din working tree, curățarea fișierelor accidentale, stabilizarea unui nou commit/checkpoint verificat și rezolvarea calității limbii române în modurile FAST și DEEP.
- **Funcționalități**:
  1. Rularea și validarea întregii suite de 17 fișiere de test (327 funcții `def test_`) și a verificării bytecode (`compileall`).
  2. Eliminarea artefactului accidental din rădăcină (`tTemp = Join-Path $env...`) și revizuirea `.gitignore`.
  3. Evaluarea și selectarea unor modele Ollama locale superioare pentru limba română (ex. testare comparativă pe `tools/benchmark_language.py` cu modele Qwen2.5-14B / Gemma-3-4B/12B / Llama-3.1-8B sau ajustarea modului `think` pe Qwen3) astfel încât răspunsurile RO să nu mai conțină cuvinte inventate, iar modul DEEP să nu atingă prematur limita de tokenuri.
- **Dependențe**: Starea actuală din working tree peste `bf564b0` + serverul local Ollama.
- **Prioritate**: **CRITICĂ (P0 — Primul pas obligatoriu)**.
- **Grad de dificultate**: Mediu.
- **Estimare orientativă de durată**: **1–2 zile lucrătoare** (2–4 ore pentru auditul de execuție a testelor și curățare + 4–8 ore pentru benchmark-ul și calibrarea modelelor Ollama).
- **Criterii concrete de finalizare**:
  - `tools/run_tests.py` trece 100% (toate cele 327+ teste verzi, 0 erori).
  - `compileall -q src tests tools jarvis.py` returnează exit code 0.
  - `tools/benchmark_language.py` demonstrează 28/28 răspunsuri complete în FAST și >=90% răspunsuri complete în DEEP, fără cuvinte inventate și fără raționament în engleză scurs în `content`.
- **Teste necesare**: Rularea `tools/run_tests.py`, `tools/validate_language_ui.py` și `tools/benchmark_language.py`.
- **Riscuri de securitate**: Scăzute; nu se modifică `SecurityGate`, iar modelele rulate în Ollama rămân strict pe loopback (`127.0.0.1:11434`).

---

### FAZA 2.0 — Extragerea Serviciului de Orchestrare Coder/Tester în `src/` și Integrare Read-Only HUD (MVP)
- **Obiectiv**: Mutarea logicii de coordonare, diagnosticare și reconciliere din scriptul [`tools/test_coder_tester.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/tools/test_coder_tester.py) într-un modul de producție (`src/jarvis_hybrid/core/agent_orchestrator.py`) și expunerea stării reale a sarcinilor Coder/Tester în panoul `AGENTS` din HUD (în modul `ai_static_review_only`).
- **Funcționalități**:
  1. Extragerea funcțiilor `run_tracked_task`, `reserve_agent_operation`, `prepare_agent_dispatch`, `verify_agent_operation_response`, `reconcile_agent_operation_to_task` și `diagnose_agent_operation` în `src/jarvis_hybrid/core/`.
  2. Conectarea `AgentTaskStore` și `AgentOperationStore` la `Controller.snapshot()` și la panoul `AGENTS` din HUD pentru vizualizarea task-urilor AI și a rapoartelor statice.
  3. Păstrarea interdicției stricte de modificare fișiere (`edit: deny`, `bash: deny`, `tools: False`) și a blocării `tests.execute`.
- **Dependențe**: Faza 1.5.
- **Prioritate**: **RIDICATĂ (P1)**.
- **Grad de dificultate**: Mediu.
- **Estimare orientativă de durată**: **2–3 zile lucrătoare**.
- **Criterii concrete de finalizare**:
  - `tools/test_coder_tester.py` devine un simplu wrapper CLI peste modulul din `src/jarvis_hybrid/core/`.
  - Utilizatorul poate iniția și inspecta din HUD o analiză read-only Coder → Tester cu aprobare `SecurityGate` (`opencode.read`), anulabilă oricând prin `Emergency Stop`.
  - La întrerupere sau restart, operațiile în starea `dispatching`/`unknown` sunt reconciliate fără retransmitere duplicată către OpenCode.
- **Teste necesare**: Cele 78 de teste din `tests/test_coder_tester.py` + teste noi de integrare `Controller` / HUD pentru afișarea stării `AgentTask`.
- **Riscuri de securitate**: Risc de blocare a firului UI (prevenit prin rularea exclusivă în `Operations`) și risc de retransmitere accidentală a prompturilor la eroare de rețea (prevenit de indexul unic `(task_id, agent_role)` din `AgentOperationStore`).

---

### FAZA 2.1 — Contracte Developer, `WorkspacePolicy` și `ToolRegistry` Read-Only (MVP)
- **Obiectiv**: Implementarea fundației deterministe pentru lucrul pe proiecte locale conform [`docs/jarvis-developer-roadmap.md`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/docs/jarvis-developer-roadmap.md): contracte imutabile, politici de cale/secrete și instrumente locale read-only cu jurnalizare de audit.
- **Funcționalități**:
  1. `src/jarvis_hybrid/developer/contracts.py`: `WorkspaceGrant`, `RunContext`, `ToolSpec`, `ToolCall`, `ToolResult`, `PatchProposal`, `ApprovalGrant` (`@dataclass(frozen=True, slots=True)`).
  2. `src/jarvis_hybrid/security/workspace_policy.py`: validare căi relative în interiorul unui `WorkspaceGrant`, respingere ADS (`file:stream`), UNC, nume rezervate Windows (`NUL`, `CON`), symlink/junction/reparse points, hardlinks (`st_nlink > 1`) și blocare acces la `.env*`, `.ssh`, `.git/config`, chei private.
  3. `src/jarvis_hybrid/developer/registry.py` + instrumente read-only (`repo.list`, `repo.read`, `repo.status`, `repo.diff`) și `patch.validate` (parser unified diff în memorie, fără scriere pe disc).
  4. `src/jarvis_hybrid/developer/audit.py`: jurnal persistent fail-closed (dacă scrierea în audit eșuează, operația este refuzată).
- **Dependențe**: Faza 2.0.
- **Prioritate**: **RIDICATĂ (P1)**.
- **Grad de dificultate**: Ridicat.
- **Estimare orientativă de durată**: **2–3 zile lucrătoare**.
- **Criterii concrete de finalizare**:
  - Niciun instrument nu acceptă căi în afara `WorkspaceGrant` sau fișiere sensibile.
  - `patch.validate` verifică sintaxa unified diff și hash-urile SHA-256 ale fișierelor țintă fără a modifica discul.
- **Teste necesare**: Suită dedicată `tests/security/test_workspace_policy.py` și `tests/developer/test_registry.py` pe repository-uri temporare (`tmp_path`) cu atacuri simulate (path traversal, symlink, ADS, hardlink, `.env`, prompt injection în README).
- **Riscuri de securitate**: Cursele TOCTOU la citire și exfiltrarea de secrete în contextul LLM (mitigate prin verificare `fstat` pe descriptorul deschis, allowlist de extensii și limite stricte de dimensiune).

---

### FAZA 2.2 — `WindowsTestSandbox` (AppContainer + Job Object) și Deblocarea Controlată `tests.execute` (MVP)
- **Obiectiv**: Implementarea izolării la nivel de sistem de operare Windows 11 conform specificației din [`docs/windows-test-isolation.md`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/docs/windows-test-isolation.md), permițând rularea sigură a testelor unitare aprobate.
- **Funcționalități**:
  1. `src/jarvis_hybrid/security/sandbox_runner.py` (`WindowsTestSandbox`):
     - Creare director de staging efemer (`<sandbox_root>\run_<request_id>\workspace` și `tmp`) prin copiere curată, fără `.git` și fără reparse points/hardlinks.
     - Lansare proces Python cu token **AppContainer (Lowbox)** fără capabilități (`Capabilities = NULL`), blocând în kernel accesul la `%USERPROFILE%` și orice conexiune de rețea (inclusiv loopback `127.0.0.1`).
     - Setare ACL temporar `RX` pe staging/Python și `RW` doar pe `tmp`, revocat la finalizare.
     - Atașare proces suspendat (`CREATE_SUSPENDED`) la un **Windows Job Object** cu `ActiveProcessLimit = 1`, `JobMemoryLimit = 256 MiB`, `JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP`, `JOB_OBJECT_UILIMIT_*` și `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`.
  2. Integrarea cu `TestApprovalStore` (`consume_registered_test_approval`), revalidarea amprentei SHA-256 chiar înainte de `ResumeThread` și oprirea instantanee (`TerminateJobObject`) la `Emergency Stop` sau timeout.
- **Dependențe**: Faza 2.1 + [`core/test_execution_policy.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/core/test_execution_policy.py) + [`storage/test_approval_store.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/storage/test_approval_store.py).
- **Prioritate**: **RIDICATĂ (P1 — Condiție obligatorie pentru Tester executabil)**.
- **Grad de dificultate**: Foarte ridicat (Win32 API prin `ctypes` / `WinDLL`: `userenv.dll`, `advapi32.dll`, `kernel32.dll`).
- **Estimare orientativă de durată**: **3–5 zile lucrătoare**.
- **Criterii concrete de finalizare**:
  - Toate cele 5 criterii de penetrare locală din [`docs/windows-test-isolation.md`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/docs/windows-test-isolation.md#L79-L87) trec pe Windows 11.
  - Dacă oricare dintre cele 5 bariere (AppContainer, ACL, Job Object, staging, SHA-256) nu poate fi inițializată, runner-ul eșuează *fail-closed* fără a porni procesul.
- **Teste necesare**: Suită de penetrare locală `tests/security/test_windows_sandbox.py` care execută teste ostile reale în sandbox (citire `Desktop`/`jarvis_memory.sqlite3` → `PermissionError`, socket către `127.0.0.1:4101`/`11434` → `OSError`, `subprocess.run("cmd.exe")` → eșec prin `ActiveProcessLimit=1`, alocare `600MB` → `MemoryError`, `while True: pass` → terminat la timeout/Stop).
- **Riscuri de securitate**: Configurarea greșită a DACL-urilor pe directorul de staging sau scurgerea de handle-uri moștenite (`bInheritHandles` trebuie să fie strict limitat la pipe-urile `stdout`/`stderr`).

---

### FAZA 2.3 — Aplicare Tranzacțională Patch-uri și Bucla Completă Coder → Tester în HUD (MVP Final)
- **Obiectiv**: Completarea ciclului de dezvoltare asistată: Coder propune un unified diff → utilizatorul îl aprobă → patch-ul se aplică într-un worktree/snapshot izolat → Tester execută testele în `WindowsTestSandbox` → utilizatorul revizuiește raportul și aprobă separat integrarea.
- **Funcționalități**:
  1. `patch.apply` și `integration.apply` cu verificare SHA-256 before/after, backup atomic și rollback fără pierderea modificărilor utilizatorului.
  2. Mașina de stări completă în orchestrator (`PLANNING → PROPOSING → AWAITING_PATCH_APPROVAL → APPLYING_SANDBOX → AWAITING_TEST_APPROVAL → TESTING → REVIEW_REQUIRED → AWAITING_INTEGRATION_APPROVAL → COMPLETED`), cu maximum 2 tentative (`max_attempts=2`).
  3. Activarea panoului `AGENTS` în HUD cu vizualizare diff, butoane de aprobare separate pentru patch / test / integrare și raportare reală `TestResult`.
- **Dependențe**: Fazele 2.1 și 2.2.
- **Prioritate**: **MEDIE-RIDICATĂ (P2)**.
- **Grad de dificultate**: Ridicat.
- **Estimare orientativă de durată**: **4–6 zile lucrătoare**.
- **Criterii concrete de finalizare**:
  - Demonstrație end-to-end pe un repository de test: rezolvarea unui task de codare, rularea testelor în `WindowsTestSandbox`, refacerea după un test picat (retry cu aprobare nouă) și aplicarea finală a patch-ului.
  - Zero commit-uri sau reset-uri Git automate pe repository-ul utilizatorului.
- **Teste necesare**: Teste end-to-end pentru întregul ciclu de stări, teste de rollback la conflict de hash și teste de anulare prin `Emergency Stop` în fiecare stare.
- **Riscuri de securitate**: Suprascrierea unor fișiere modificate concurent de utilizator (prevenită prin revalidarea hash-urilor SHA-256 chiar înainte de scriere).

---

### FAZA 3.0 — Control Vocal Local: Push-to-Talk STT și Sinteza Vocală TTS (Versiunea Stabilă Locală)
- **Obiectiv**: Adăugarea interacțiunii vocale 100% offline în Windows 11, fără servicii cloud și fără execuție directă a comenzilor vocale fără verificare.
- **Funcționalități**:
  1. Modul `src/jarvis_hybrid/voice/stt.py`: captură audio doar la apăsarea butonului **Push-to-Talk** în HUD (fără ascultare ambientală permanentă în prima etapă) și transcriere locală (ex. `faster-whisper` / `whisper.cpp` pe model `base`/`small` pentru RO/EN).
  2. Modul `src/jarvis_hybrid/voice/tts.py`: sinteză vocală locală (ex. `piper-tts` sau Windows SAPI offline) pentru citirea răspunsurilor `final_text` (niciodată a blocului `thinking`), oprită instantaneu la `Emergency Stop`.
  3. Regula de securitate vocală: textul transcris de STT este inserat în câmpul de input sau tratat ca prompt de conversație; orice comandă `/open` sau acțiune sensibilă necesită în continuare confirmarea vizuală în `SecurityGate`.
- **Dependențe**: Faza 1.5 (calitatea limbii RO) + worker asincron dedicat pentru audio.
- **Prioritate**: **MEDIE (P2)**.
- **Grad de dificultate**: Mediu-Ridicat (gestionare dispozitive audio Windows, latență și memorie VRAM în paralel cu Ollama).
- **Estimare orientativă de durată**: **3–4 zile lucrătoare**.
- **Criterii concrete de finalizare**:
  - Transcriere locală RO/EN sub 2 secunde după eliberarea butonului Push-to-Talk, fără înghețarea HUD-ului.
  - `Emergency Stop` oprește imediat atât înregistrarea microfonului, cât și redarea audio TTS.
- **Teste necesare**: Teste unitare cu fișiere WAV preînregistrate (fără dependență de microfon fizic în CI/pytest), teste de concurență worker audio + `Emergency Stop`.
- **Riscuri de securitate**: Comenzi vocale accidentale sau injectate audio (mitigate prin plasarea transcrierii în input pentru revizuire și interzicerea auto-aprobării dialogurilor `SecurityGate` prin voce).

---

### FAZA 3.1 — Memorie Semantică, Căutare Istoric (SQLite FTS5) și Editor Setări în HUD (Versiunea Stabilă Locală)
- **Obiectiv**: Extinderea memoriei persistente cu căutare rapidă full-text în conversații și proiecte, plus posibilitatea de a configura preferințele din interfața HUD.
- **Funcționalități**:
  1. Index SQLite **FTS5** peste istoric și note/fapte aprobate de utilizator, cu căutare din panoul `MEMORY`.
  2. Editor validat în secțiunea `Settings` din HUD pentru `jarvis_personality.toml` și parametrii siguri din `jarvis_ai.toml` (salvare atomică cu validare `EngineConfig` / `Personality`).
  3. Export și backup local verificat al bazei `jarvis_memory.sqlite3`.
- **Dependențe**: Faza 1.5.
- **Prioritate**: **MEDIE (P3)**.
- **Grad de dificultate**: Scăzut-Mediu.
- **Estimare orientativă de durată**: **2–3 zile lucrătoare**.
- **Criterii concrete de finalizare**:
  - Căutarea în istoric returnează rezultate relevante în <50ms folosind interogări parametrizate.
  - Modificarea personalității din HUD se aplică imediat și persistă în `jarvis_personality.toml`.
- **Teste necesare**: Teste SQLite FTS5, teste de validare și salvare atomică a setărilor din UI.
- **Riscuri de securitate**: SQL injection în interogările FTS5 (prevenit prin sanitizarea strictă a operatorilor FTS și folosirea exclusivă a parametrilor `?`).

---

### FAZA 3.2 — Planificator Local, Calendar și Automatizări cu Aprobare (Versiunea Stabilă Locală)
- **Obiectiv**: Activarea secțiunii `Calendar` din HUD și a unui sistem de remindere și rutine locale (ex. briefing matinal, scanare periodică read-only a proiectului activ).
- **Funcționalități**:
  1. Tabel SQLite `events` și panou `CALENDAR` funcțional în HUD pentru evenimente, deadline-uri și remindere locale.
  2. Scheduler intern bazat pe `QTimer` (activ doar cât timp aplicația rulează) pentru notificări și briefinguri locale.
  3. Orice rutină care implică o acțiune externă cere aprobarea explicită a utilizatorului la momentul declanșării.
- **Dependențe**: Faza 3.1.
- **Prioritate**: **SCĂZUTĂ-MEDIE (P3)**.
- **Grad de dificultate**: Mediu.
- **Estimare orientativă de durată**: **2–3 zile lucrătoare**.
- **Criterii concrete de finalizare**:
  - Creare, vizualizare și finalizare evenimente în `Calendar` + notificare punctuală în HUD.
- **Teste necesare**: Teste CRUD pentru evenimente și teste deterministe pentru declanșarea scheduler-ului.
- **Riscuri de securitate**: Execuția neasistată a unor acțiuni în fundal (interzisă prin politică: scheduler-ul poate declanșa doar notificări sau cereri de aprobare `SecurityGate`).

---

### FAZA 4.0 — Funcționalități Avansate / Opționale (Post-V1.0)
- **Obiectiv**: Extinderea capabilităților după stabilizarea completă a versiunii locale.
- **Funcționalități opționale**:
  1. **Wake-Word Local („Hey JARVIS”)** cu model ultra-ușor (`openWakeWord`) și indicator vizual permanent de microfon activ.
  2. **Izolare Hyper-V / Windows Sandbox** pentru analiza de cod sau rularea de proiecte externe cu dependențe complexe/rețea simulată.
  3. **Asistent Multi-Fișier Avansat** cu indexare AST a repository-ului autorizat.
- **Prioritate**: **OPȚIONALĂ (P4)**.
- **Estimare orientativă de durată**: **5–10 zile lucrătoare** (modular).
