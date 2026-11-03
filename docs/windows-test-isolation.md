# Izolarea Execuției Testelor Python pe Windows 11 — Design Minim (Faza 2.2)

## Stare verificată în Faza 2.2A — 29 octombrie 2026

**Design, nu izolare implementată.** `WindowsTestSandbox` din
`services/windows_test_sandbox.py` verifică numai disponibilitatea unor exporturi
Win32 și refuză necondiționat pregătirea execuției. Nu creează tokenuri, procese,
ACL-uri sau staging. `SecurityGate` refuză explicit `tests.execute`, chiar dacă
acțiunea ar fi adăugată accidental într-o allowlist. Nu există fallback subprocess.

Corecții și precizări față de designul inițial de mai jos:

- AppContainer nu garantează că toate fișierele personale sunt inaccesibile:
  accesul efectiv depinde de ACL-uri/capabilități. Trebuie inspectate ACL-urile
  moștenite și testate fișiere-canary, inclusiv cele accesibile grupului
  `ALL APPLICATION PACKAGES`. Nu se modifică ACL-uri pe întreg profilul utilizatorului.
- Existența API-urilor nu verifică politica OS, tokenul, loopback exemptions,
  restricțiile proceselor sau aplicarea Job Object. Nici un boolean furnizat de
  agent/test nu poate activa runnerul din această fază.
- `KILL_ON_JOB_CLOSE` se aplică la închiderea **ultimului** handle; oprirea trebuie
  confirmată prin așteptarea terminării procesului, apoi închiderea handle-urilor.
  Nu promitem terminare instantanee sau un anumit cod de eroare/MemoryError.
- `--Disable-socket` nu este o opțiune pytest standard. Monkeypatching socket nu
  izolează cod nativ/ctypes. Rețeaua trebuie blocată de OS, inclusiv IPv4, IPv6,
  loopback și proxy. `-S` poate împiedica importul pytest: runtime-ul privat trebuie
  pregătit/verificat explicit, fără autoload de pluginuri externe.
- Constantele Job UI și combinațiile Win32 trebuie verificate în SDK; lista de
  mai jos este intenție de design, nu un set validat de apeluri native.

### Contracte și implementare ulterioară

1. `WindowsTestSandbox.capabilities()` produce diagnostic read-only;
   `SandboxLimits` descrie limitele propuse, nu limite OS aplicate.
2. Backend nativ separat: profil AppContainer fără capabilități, verificarea
   tokenului, ACL-uri strict pentru SID-ul dedicat, runtime privat read-only.
   Eșecul oricărui apel blochează lansarea; fără fallback.
3. Manager staging: director unic într-o rădăcină autorizată, verificată prin
   `reject_link_chain`; copiere doar din manifestul aprobat (teste + cod + importuri),
   fără secrete, linkuri/hardlinkuri sau moștenire de drepturi largi. Manifestul
   trebuie verificat prin handle-uri pentru a închide cursele check-to-use.
4. Manager Job: configurare limite CPU/RAM/procese/UI, creare suspendată,
   asociere înainte de ResumeThread, handles strict controlate, fără breakaway.
   Watchdog independent de event-loop Qt; ieșire stdout/stderr și spațiu disc limitate.
5. `SandboxLease.close()` definește contractul de cleanup: terminate, wait,
   close, revocare ACL, eliminarea exclusivă a propriului staging după verificarea
   identității lui. Eșecurile rămân vizibile și sunt reconciliate la pornire.
   Protocolul actual nu implementează această curățare.
6. SQLite: revalidare approval/expiry/manifest în tranzacție, rezervare unică,
   consum înainte de ResumeThread, identitate operație persistentă. Dacă procesul
   cade între consum și reluare, starea devine unknown, fără retrimitere automată.
   `approve()` legacy nu este dovadă de identitate umană; necesită restrângere înainte
   de folosirea ca sursă de tichete de execuție. DB local nu este protejat de un
   proces compromis care rulează sub același utilizator.
7. Teste native cu probe de securitate revizuite: canary fișiere, conexiuni
   IPv4/IPv6/loopback, creare procese, limite memorie/CPU/timp, Stop, crash și cleanup.
   Numai după toate acestea și aprobarea explicită a utilizatorului se poate
   propune o schimbare separată a politicii `tests.execute`.

Referințe primare:
[AppContainer isolation](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation),
[Job Object limits](https://github.com/MicrosoftDocs/sdk-api/blob/docs/sdk-api-src/content/winnt/ns-winnt-jobobject_basic_limit_information.md).

---

Acest document definește arhitectura minimă de izolare la nivel de sistem de operare (Windows 11) necesară înainte de activarea acțiunii `tests.execute` în `SecurityGate`.

> **Regulă fundamentală:** Un proces `subprocess.Popen` sau `subprocess.run` obișnuit moștenește tokenul de securitate al utilizatorului curent (`%USERPROFILE%`, credențiale, rețea, procese) și **nu reprezintă un sandbox**. Până la implementarea și validarea completă a mecanismelor de mai jos, `tests.execute` rămâne blocat necondiționat (`PermissionError`) în `SecurityGate`.

---

## 1. Modelul de amenințare pentru execuția testelor

Chiar și atunci când comanda este fixată la `[sys.executable, "-I", "-B", "-S", "-m", "pytest", ...]` și fișierul `tests/test_*.py` este verificat prin amprentă SHA-256 (`TestExecutionPolicy` + `TestApprovalStore`), interpretul Python execută cod arbitrar în timpul colectării și rulării testelor (`import`, fixture-uri, apeluri `ctypes`/`os`/`socket`/`subprocess`). Fără izolare la nivel de OS, codul testat sau testul ar putea:

1. Citi sau modifica fișierele personale din `C:\Users\<User>\Desktop`, `Documents`, `AppData`, `.ssh`, `.gitconfig` sau baza de date `jarvis_memory.sqlite3`.
2. Deschide conexiuni de rețea către internet sau către servicii locale (`127.0.0.1:11434` Ollama, `127.0.0.1:4101` OpenCode).
3. Lansa subprocese (`cmd.exe`, `powershell.exe`, `rundll32.exe`) sau procese detașate care supraviețuiesc testului.
4. Traversa directoare în afara workspace-ului prin linkuri simbolice, junctions NTFS sau reparse points.
5. Epuiza memoria RAM, nucleele CPU sau bloca firul de execuție pe termen nedeterminat.

---

## 2. Analiza opțiunilor de izolare pe Windows 11

| Opțiune Windows 11 | Izolare Fișiere | Izolare Rețea | Control Procese | Cost / Cerințe | Recomandare |
|---|---|---|---|---|---|
| **Subprocess standard (`python -I -S`)** | Niciuna (același SID utilizator) | Niciuna | Limitat (`terminate()`) | Zero | **Respins ca sandbox** (doar igienă de interpret) |
| **AppContainer (Lowbox Token) + Job Object** | Implicită (deny-by-default pe profilul utilizatorului; acces doar la căi cu ACL explicit `ALL APPLICATION PACKAGES` / SID AppContainer) | Implicită (fără capabilitatea `internetClient` sau `privateNetworkClientServer`, Winsock este blocat de kernel) | Complet prin Windows Job Object (`ActiveProcessLimit`, `KILL_ON_JOB_CLOSE`) | Nativ Win32 API (`CreateAppContainerProfile`, `InitializeProcThreadAttributeList`, `CreateJobObjectW`), fără privilegii de Administrator | **Recomandat ca design minim obligatoriu** |
| **Windows Sandbox / Hyper-V Micro-VM** | Completă (VM efemer) | Configurabilă | Completă | Necesită virtualizare activă, latență 5–15s la pornire | Opțional pentru Faza 3 (analiză cod neîncrezut) |

---

## 3. Designul minim obligatoriu (`WindowsTestSandbox`)

Pentru a permite `tests.execute` în etapa următoare, executorul trebuie să combine **cinci bariere independente**, în mod *fail-closed* (dacă oricare barieră nu poate fi inițializată, procesul nu pornește):

### 3.1. Protecția fișierelor personale și a directoarelor din afara workspace-ului

1. **Director de staging efemer (copie curată):**
   - Testul nu se execută direct în workspace-ul principal și nu primește acces de scriere în workspace.
   - Înainte de execuție, după validarea amprentei SHA-256 și a absenței reparse points (`reject_link_chain`), numai fișierele necesare rulării sunt copiate într-un director de staging dedicat și gol (`<sandbox_root>\run_<request_id>\workspace`), iar un subdirector `<sandbox_root>\run_<request_id>\tmp` este alocat pentru `TMP`/`TEMP`.
2. **Token AppContainer (Lowbox) fără capabilități:**
   - Procesul Python este lansat cu `PROC_ThreadAttributeSecurityCapabilities` asociat unui SID AppContainer dedicat (`JarvisTestRunnerSandbox`), cu lista de capabilități **goală** (`Capabilities = NULL`, `CapabilityCount = 0`).
   - În Windows 11, un proces AppContainer nu are drept de citire sau scriere asupra `%USERPROFILE%` (`Desktop`, `Documents`, `AppData`, `.ssh`) deoarece DACL-urile acestor directoare acordă acces numai lui `SYSTEM`, `Administrators` și SID-ului utilizatorului interactiv — nu SID-ului AppContainer.
3. **ACL-uri minimale pe staging și runtime Python:**
   - SID-ul AppContainer primește:
     - `RX` (Read & Execute) pe directorul instalării Python de bază și pe directorul de cod din staging;
     - `RW` (Read/Write, fără drept de creare reparse points dacă este posibil) exclusiv pe subdirectorul `tmp` și `pytest_cache` din staging.
   - La finalizarea rulării (sau la anulare), ACL-ul temporar este revocat și directorul de staging este șters complet.

### 3.2. Blocarea accesului la rețea

1. **Absența capabilităților de rețea în AppContainer:**
   - Neacordând `SID`-urile de capabilitate `internetClient`, `internetClientServer` și `privateNetworkClientServer` și fără scutire loopback (`CheckNetIsolation LoopbackExempt`), stiva TCP/IP Windows (`afd.sys`) refuză cu `WSAEACCES` atât conexiunile externe, cât și conexiunile către `127.0.0.1` (inclusiv Ollama `11434` și OpenCode `4101`).
2. **Mediu curat și pluginuri dezactivate:**
   - Variabilele `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `GIT_ASKPASS`, `OPENCODE_TEST_PASSWORD` sunt eliminate complet din blocul de mediu transmis procesului (`env` minimal whitelist: `SYSTEMROOT`, `TMP`, `TEMP`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONNOUSERSITE=1`).
   - Pytest rulează cu `-p no:cacheprovider --Disable-socket` (sau hook `socket.socket` dezactivat în `conftest.py` de izolare ca apărare în adâncime).

### 3.3. Restricționarea proceselor și comenzilor Windows

1. **Windows Job Object cu `ActiveProcessLimit = 1`:**
   - Înainte de reluarea firului principal (`CREATE_SUSPENDED`), procesul Python este asociat unui obiect Job (`AssignProcessToJobObject`) care nu permite desprinderea (`JOB_OBJECT_LIMIT_BREAKAWAY_OK` și `JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK` sunt **dezactivate**).
   - `BasicLimitInformation.ActiveProcessLimit = 1`: orice tentativă din interiorul testului de a apela `subprocess.Popen`, `os.system`, `CreateProcessW` pentru a lansa `cmd.exe`, `powershell.exe` sau un alt proces eșuează la nivel de kernel cu `ERROR_NOT_ENOUGH_QUOTA`.
2. **Restricții UI (`JOB_OBJECT_UILIMIT_*`):**
   - `JobObjectBasicUIRestrictions` este configurat cu `JOB_OBJECT_UILIMIT_HANDLES | JOB_OBJECT_UILIMIT_CLIPBOARD | JOB_OBJECT_UILIMIT_READCLIPBOARD | JOB_OBJECT_UILIMIT_SYSTEMPARAMETERS | JOB_OBJECT_UILIMIT_DESKTOP | JOB_OBJECT_UILIMIT_GLOBALATOMS`, prevenind citirea clipboardului utilizatorului sau injectarea de mesaje către fereastra PySide6 a lui JARVIS.
3. **Moștenire de handle-uri dezactivată:**
   - `CreateProcessW` folosește `bInheritHandles = FALSE` (sau `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` limitat strict la pipe-urile `stdout`/`stderr` anonime), astfel încât socketurile SQLite sau HTTP din procesul părinte să nu fie accesibile în procesul copil.

### 3.4. Limitarea resurselor CPU, memorie și timp

1. **Memorie RAM (`JOB_OBJECT_LIMIT_PROCESS_MEMORY` / `JOB_OBJECT_LIMIT_JOB_MEMORY`):**
   - Limită strictă de memorie virtuală comisă (de exemplu **256 MB** sau **512 MB** per rulare): `JobMemoryLimit = 256 * 1024 * 1024`. Orice alocare peste limită produce `MemoryError` imediat, fără a afecta interfața JARVIS sau serverul Ollama.
2. **CPU (`JOB_OBJECT_CPU_RATE_CONTROL_ENABLE`):**
   - `JobObjectCpuRateControlInformation` cu `JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP` limitat la maximum **25%–50%** din capacitatea procesorului (`CpuRate = 2500`).
3. **Timp și oprire garantată (`KILL_ON_JOB_CLOSE` + Emergency Stop):**
   - `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`: închiderea handle-ului Job Object (la expirarea timeoutului de ex. 15s, la declanșarea `Emergency Stop` sau la oprirea aplicației JARVIS) termină instantaneu procesul în kernel (`TerminateJobObject`).
   - Revalidarea tichetului în `TestApprovalStore` (`revalidate_execution_ticket`) și verificarea `gate.stopped` plus `create_test_file_fingerprint` au loc chiar înainte de `ResumeThread`.

---

## 4. Criterii de acceptare înainte de deblocarea `tests.execute`

`SecurityGate` trebuie să păstreze `tests.execute` interzis până când o suită dedicată de teste de penetrare locală demonstrează că în interiorul runnerului izolat:
1. Citirea `Path.home() / "Desktop"` sau a bazei `jarvis_memory.sqlite3` ridică `PermissionError`.
2. Conectarea `socket.create_connection(("127.0.0.1", 4101))` sau `("127.0.0.1", 11434)` ridică `OSError` / `PermissionError`.
3. Apelul `subprocess.run(["cmd.exe", "/c", "echo", "test"])` eșuează datorită `ActiveProcessLimit = 1`.
4. Alocarea `bytearray(600 * 1024 * 1024)` eșuează cu `MemoryError`.
5. Un ciclu infinit `while True: pass` este terminat de Job Object la expirarea deadline-ului sau la `Emergency Stop`.

