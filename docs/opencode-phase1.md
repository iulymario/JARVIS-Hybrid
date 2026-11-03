# JARVIS → OpenCode: faza 1

Integrarea HUD folosește `bridges/opencode_safe.py`. Modulul experimental
`bridges/opencode.py` și demonstrațiile anterioare sunt păstrate, dar nu sunt
folosite de comenzile noi. Baza rămâne bf564b0 / jarvis-v1.4-stable.

## Domeniu și permisiuni

- Unicul workspace: `C:\Users\Naum Roxana\Desktop\OpenCode_Test`, fără
  symlink/junction în traseul rădăcinii. JARVIS nu este un workspace permis.
- `read`: aprobarea explicită Security Gate permite numai taskul fix de probă,
  fără citirea fișierelor de către agent. Nu există prompt arbitrar din chat.
- `edit` și `bash`: deny chiar cu confirmare. Nu sunt implementate aprobări
  de patch/comandă; acestea cer izolarea și verificările din roadmap.
- Sesiune nouă per task; permisiune wildcard deny și fiecare instrument
  enumerat de server dezactivat în payload. Fără endpoint de permission reply,
  fără `always`, fără auto-approve, fără lansare de shell prin bridge.
- Model explicit `ollama/jarvis-coder-test`; server local exact
  `http://127.0.0.1:4101`, healthy, versiunea exactă 1.19.4; HTTP Basic auth,
  fără redirecturi, proxy-uri sau credențiale moștenite din netrc.
- ID sesiune validat și director reverificat înainte de citire/anulare.
  Se anulează numai sesiunea creată de instanța curentă; fără atașare automată
  la sesiuni vechi, retry sau reluare după restart.

## Pornire manuală

Nu instala nimic. Folosește OpenCode 1.19.4 și modelele Ollama existente.
Într-un PowerShell nou, pentru server:

```powershell
Set-Location 'C:\Users\Naum Roxana\Desktop\OpenCode_Test'
$bridgeSecret = Read-Host 'Parola temporară OpenCode' -AsSecureString
$env:OPENCODE_SERVER_PASSWORD = [System.Net.NetworkCredential]::new('', $bridgeSecret).Password
opencode.cmd serve --pure --hostname 127.0.0.1 --port 4101
```

În alt PowerShell, introdu aceeași parolă și pornește JARVIS:

```powershell
Set-Location 'C:\Users\Naum Roxana\Desktop\JARVIS_Faza1'
$bridgeSecret = Read-Host 'Aceeași parolă OpenCode' -AsSecureString
$env:OPENCODE_TEST_PASSWORD = [System.Net.NetworkCredential]::new('', $bridgeSecret).Password
.\.venv\Scripts\python.exe jarvis.py
```

În Agents: **Verifică OpenCode**, apoi **Task de probă…**. Comenzile echivalente
sunt `/opencode status` și `/opencode probe`. Dialogul arată workspace-ul,
modelul, promptul fix și run ID; butonul implicit este No. Fiecare task nou
cere o confirmare nouă. Status nu trimite taskuri și nu activează agenți.

Auditul separat de chat este `opencode-audit.jsonl` în `settings.data_dir`.
Înregistrează UTC, run/session ID, aprobări/refuzuri, dispatch, rezultat și abort,
fără parolă, surse, prompt brut sau output brut. Audit indisponibil blochează
dispatchul. Timeout HTTP: 5 s pe request; deadline task: 120 s între requesturi.
Un request în curs poate adăuga până la timeoutul HTTP la timpul de anulare.
Verificarea apartenenței sesiunii și cererea abort au fiecare propriul timeout
HTTP; confirmarea opririi poate necesita încă două requesturi (maximum 10 s).

Emergency Stop anulează tokenul, blochează Gate și solicită abort pe server;
HUD arată ANULARE SOLICITATĂ până când workerul se încheie. Reset nu reia
taskuri. Dacă abortul nu poate fi confirmat, starea internă/auditul arată
UNCONFIRMED; oprirea serverului gestionat de operator rămâne necesară.
La reset se afișează ultimul rezultat intern. Verifică OpenCode recitește API-ul.

## Verificare manuală pentru operator

1. Fără server/parolă: eroare explicită; nu afișează conectat.
2. Verifică serverul: CONNECTED; rulează taskul și alege No: fără sesiune nouă.
3. Repetă, alege Yes: RUNNING → COMPLETED, cu ID real. Status: SESSION / idle.
4. În timpul unui task alege Emergency Stop: abort, operații blocate;
   Reset numai după încheierea workerului, fără reluare automată.
5. Server oprit sau director greșit: eroare; nu presupune succes.
6. Nicio opțiune pentru edit/bash ori proiectul JARVIS; FAST/DEEP funcționează
   independent. Coder/Tester rămân INACTIVE / NOT IMPLEMENTED.

## Limite

Acestea sunt controale în aplicație/API, nu sandbox Windows. Serverul OpenCode
rulează cu drepturile utilizatorului. Nu activa instrumente de fișiere/shell
în această etapă. Configurația OpenCode existentă poate avea permisiuni mai
largi pentru alte sesiuni; bridge-ul creează sesiuni proprii cu deny explicit.
Sesiunile de probă rămân în baza OpenCode, fără ștergere automată. SQLite
personal și configurația FAST/DEEP nu sunt migrate ori rescrise.

Testele noi folosesc un server HTTP mock local, fără modele. Suita:
`.\.venv\Scripts\python.exe -m pytest -q` (alege un `--basetemp` nou și writable
dacă directorul temporar Windows nu este disponibil).
