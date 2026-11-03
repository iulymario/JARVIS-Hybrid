# Faza 2.2A — validare și pregătire, 29 octombrie 2026

## Stare inițială și limite

Repository main cu numeroase modificări locale preexistente, păstrate. Tagul
jarvis-v1.4-stable: bf564b0e8ae65333386a13beeac560d62e90922e. Fără commit sau reset.
Baseline real: **399 passed, 1 skipped** (nu 397). Prima rulare în sandboxul
Codex: 393 passed, 6 failed, 1 skipped; HTTP loopback și hardlinkurile au fost
blocate de mediu. Rerularea autorizată a confirmat baseline-ul fără modificări.

## Real versus simulat

- 31 teste native Qt Windows: widgeturi/dialog real QMessageBox, clickuri QtTest,
  worker Operations, Controller, fișiere temporare și SQLite real. Refuz, close,
  Escape, Stop, concurență, replay, fișier modificat și expirare verificate.
- SafeOpenCode a folosit transport HTTP real către un server local **simulat**:
  anulare confirmată/neconfirmată, afișare finală în MainWindow, refuzul unei a doua
  operații și neafișarea unui rezultat final întârziat. Nu s-a folosit serverul real
  pentru a crea/aproba sarcini; nu afirmăm că acesta a anulat o sesiune.
- Testele existente acoperă rezultatele Ollama întârziate și istoricul, precum și
  recuperarea unknown cu SQLite și răspunsuri simulate. Recovery rămâne o funcție
  auxiliară în tools/test_coder_tester.py; nu există reluare automată legată la HUD.
- Nu s-au executat teste/cod produse de Coder/Tester. Testele pytest de infrastructură
  nu sunt dovadă de izolare a unui proces ostil.

## Modificări și constatări

- `storage/test_approval_store.py`: expirare 15 minute generată de store, migrare
  aditivă idempotentă; înregistrările vechi primesc expirare 0, fără reînnoire.
  approve/consume refuză expirarea; UI CAS compară inclusiv expirarea afișată.
- `core/test_approval_service.py`: expirare verificată înainte de dialog și înainte/
  după UPDATE în tranzacție. `ui/main_window.py`: data UTC afișată, design păstrat.
- `security/gate.py`: interdicție explicită tests.execute înaintea allowlisturilor.
- `services/windows_test_sandbox.py`: diagnostic API nativ, contract limite/cleanup,
  preflight fără consum, refuz permanent. Fără staging creat sau executor ascuns.
- Teste noi/extinse: test_windows_sandbox.py, test_sandbox_live_flow.py,
  test_test_approval_ui.py, test_test_approval_store.py, test_opencode_safe.py
  (serverul de test permite răspuns abort neconfirmat).
- `docs/windows-test-isolation.md`: precizează limitele designului și planul nativ.

## Probleme și riscuri rămase

**Blocant pentru execuție:** backendul AppContainer/Job/ACL nu există și nu este
verificat. Disponibilitatea API-urilor nu este izolare. Nicio permisiune nouă
pentru agenți; tests.execute blocat.

**Ridicat înaintea unui executor:** API-ul legacy approve(id) și accesul direct la
SQLite nu autentifică o persoană. Fluxul UI confirmă explicit doar în procesul
JARVIS de încredere. SHA unui singur fișier nu acoperă importurile/runtime-ul.
Verificările de cale nu elimină cursele TOCTOU; manifestul/staging-ul trebuie
fixate prin handle-uri și ACL-uri.

**Mediu:** expirarea persistentă folosește ceasul UTC al hostului; administratorul
sau un proces cu acces la DB poate altera timp/date. Abort OpenCode neconfirmat
este afișat, nu transformat într-o garanție de oprire. Nu se poate garanta cleanup
OS până la implementarea backendului. Testul real symlink este omis din lipsă
de privilegii Windows; nu este înlocuit cu o afirmație de validare nativă.

Nu au fost modificate modelele, configurația OpenCode sau aspectul HUD. Baza reală
nu este migrată în timpul testelor; migrarea se produce când aplicația inițializează
store-ul pentru comenzile /tests. Aprobările vechi vor necesita cereri noi.

## Rezultate finale

- Suita completă headless prin `tools/run_tests.py -p no:cacheprovider`:
  **411 passed, 1 skipped, 0 failed**, 29,14 s. Testul omis este
  `test_test_execution_policy.py:192` (privilegiu creare symlink indisponibil).
- TDD inițial: cele 8 cazuri noi au eșuat conform așteptărilor înainte de codul
  de producție (modul lipsă, expirare lipsă și lipsa interdicției explicite).
- Pornire nativă `start_jarvis.bat --smoke-test`: STARTUP_OK, fereastră vizibilă,
  event-loop activ și /help funcțional, exit 0. Nu echivalează cu un chat AI live.
- Probe read-only real pe Windows: exporturile Win32 verificate sunt disponibile;
  `verified=False` rămâne obligatoriu. Nu s-au creat profile AppContainer sau Job-uri.
- Compileall, pip check și git diff --check au trecut. Importul diagnostic inițial
  din `python -c` a necesitat adăugarea `src` în sys.path, conform layoutului proiectului;
  launcherul existent funcționează fără această intervenție.
- SHA-256 al bazei reale înainte/după:
  `1AD39AB686ACB35B61CE31CD37399DCD83616854B58658338CFC738180D536F3`.

## Următorul pas recomandat

Implementare separată a backendului nativ și probe de izolare revizuite, apoi
integrarea tichetelor SQLite și a cleanup-ului. Estimare: 4–7 zile de dezvoltare
și 2–3 zile de validare Windows, cu posibilă schimbare de strategie dacă ACL/
AppContainer nu poate satisface izolarea. Activarea executorului necesită o nouă
aprobare explicită după probele native, nu doar după testele simulate.
