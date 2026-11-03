# JARVIS Hybrid — Probleme Cunoscute și Limite Tehnice Actuale

## 1. Calitatea Limbii Române și Fiabilitatea Modelului DEEP (`qwen3:4b`) — DESCHISĂ (Critică)
- **Descriere**: Deși toate corecțiile tehnice ale Fazei 1.4.10 funcționează conform testelor (140/140), modelele curente (`qwen2.5:7b-instruct` pentru FAST și `qwen3:4b` pentru DEEP) produc erori gramaticale și lexicale importante în limba română.
- **Dovezi măsurate ([`artifacts/phase1410-review.md`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/artifacts/phase1410-review.md), [`artifacts/language-benchmark-complete-1410.jsonl`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/artifacts/language-benchmark-complete-1410.jsonl), [`artifacts/deep-language-review.json`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/artifacts/deep-language-review.json))**:
  - `qwen2.5:7b-instruct` (FAST) finalizează 28/28 probe în ~4.4s, dar inventează cuvinte în română („terorezilete”, „skânuri”, „caurelurile”, „păsărele de cor pompăză sângele”, „Sunt bucuros să discu cu tine”).
  - `qwen3:4b` este varianta `Qwen3-4B-Thinking-2507` (`general.finetune=Thinking`): cu `think=false` și 384 tokeni finalizează doar 1/28 probe (și emite raționament în engleză direct în `content`: „Okay, the user…”). Cu setările DEEP de producție (`think=true`, `deep_num_predict=2048`), consumă bugetul pe raționament și atinge limita de generare la 1 din 2 probe complexe (ex. proba despre amfibieni eșuează după 34.32s cu `IncompleteResponse`).
- **Impact**: Faza 1.4.10 **nu este acceptată ca finalizată** pe criteriul lingvistic.
- **Plan de rezolvare**: Evaluarea unor modele alternative în Faza 1.5 (cu aprobarea utilizatorului înainte de orice `ollama pull`).

## 2. Suitele Noi de Teste din Working Tree (~249 teste noi) Nu Au Fost Rulate Încă în Sesiunea Curentă — DESCHISĂ
- **Descriere**: Peste cele 140 de teste validate la 22 octombrie 2026 în `phase1410-review.md`, în working tree au fost adăugate module și teste ample pentru OpenCode, `AgentTaskStore`, `AgentOperationStore`, `TestApprovalStore`, `test_execution_policy` și `test_coder_tester` (totalul ajungând la **327 funcții `def test_`**).
- **Plan de rezolvare**: Rularea `.venv\Scripts\python.exe tools\run_tests.py` imediat după aprobarea utilizatorului (Faza 1.5).

## 3. Orchestratorul Coder/Tester Este Încă în `tools/test_coder_tester.py` — DESCHISĂ
- **Descriere**: Funcțiile de coordonare `run_tracked_task`, reconciliere și diagnosticare pentru Coder/Tester se află în [`tools/test_coder_tester.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/tools/test_coder_tester.py) (importate direct de [`tests/test_coder_tester.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/tests/test_coder_tester.py)), nu într-un pachet din `src/jarvis_hybrid/`. În plus, `CODER_SESSION` și `TESTER_SESSION` sunt constante hardcodate în acel script.
- **Plan de rezolvare**: Extragerea în `src/jarvis_hybrid/core/` în Faza 2.0.

## 4. `TestExecutionPolicy` și `SafeOpenCode` Au Căi Hardcodate Pentru Demo — DESCHISĂ
- **Descriere**:
  - [`core/test_execution_policy.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/core/test_execution_policy.py#L12-L50) permite doar `Path.home() / "Desktop" / "OpenCode_Test"`, fișierul `test_calculator.py` și comanda `python -m unittest discover -p test_calculator.py -v`.
  - [`bridges/opencode_safe.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/bridges/opencode_safe.py#L21-L90) cere exact `DEMO_WORKSPACE = Path(r"C:\Users\Naum Roxana\Desktop\OpenCode_Test")` și versiunea de server OpenCode `1.19.4`.
- **Impact**: Excelent ca gardă strictă pentru Faza 1 / Faza 2.0, dar trebuie generalizat prin `WorkspaceGrant` și `TestPlan` în Fazele 2.1–2.2.

## 5. Limite Arhitecturale Cunoscute și Documentate
- **Estimarea tokenurilor (`estimated_tokens`)**: Folosește formula `len(utf8_bytes) // 3 + 9` ([`core/context.py`](file:///c:/Users/Naum%20Roxana/Desktop/JARVIS_Faza1/src/jarvis_hybrid/core/context.py#L56-L58)), care este o aproximare conservatoare, nu tokenizerul exact al modelului Qwen.
- **Comportamentul `Emergency Stop` pe procese externe**: `Emergency Stop` oprește imediat worker-ul intern, blochează `SecurityGate`, ignoră fragmentele întârziate și trimite `/session/{sid}/abort` către OpenCode, dar **nu închide** aplicațiile Windows deja deschise de utilizator (`Notepad`, `Calculator`, `VS Code`) și nu omoară procesul serverului Ollama.
- **Fișier rezidual în rădăcina proiectului**: Există un fișier untracked de 469 bytes cu numele `tTemp = Join-Path $envTEMP (jarvis_audit_ + [guid]NewGuid().ToString(N))` creat accidental de o comandă PowerShell anterioară; trebuie șters la curățarea working tree-ului.
