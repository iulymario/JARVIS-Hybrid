# JARVIS Hybrid — Faza 1.3

Command Center local pentru Windows 11: PySide6, Ollama, SQLite, Security Gate.
HUD-ul păstrează cyan `#00D9FF`, galben-auriu `#FFC83D`, fundal navy/negru,
glob QPainter, panouri Academic Hub, Missions/Tasks și System Monitor.
Coder Agent și Tester Agent sunt INACTIVE / NOT IMPLEMENTED. Nu există Codex Bridge.

## Pornire și moduri

Rulează `start_jarvis.bat` sau `.\.venv\Scripts\python.exe jarvis.py`.
Launcherul folosește mediul virtual existent. Nu descarcă modele sau dependențe.
Ollama trebuie să ruleze separat pe endpointul local configurat.

- FAST implicit: `qwen2.5:7b-instruct`, conversație directă.
- DEEP manual: `qwen3:4b`, raționament permis.
- Selectorul este dezactivat în timpul operațiunilor. Schimbarea modului verifică
  disponibilitatea în worker, fără încărcare anticipată în VRAM.
- Ready înseamnă model instalat, verificat prin `/api/tags`; nu presupune că este
  deja încărcat în VRAM. Verificarea este repetată la fiecare cerere.
- Loading: verificare, eliberare model anterior sau așteptarea primului fragment.
- Thinking: Ollama a transmis câmpul `thinking`. Responding: a transmis `content`.
- Error: eroare reală; pentru model absent este afișată comanda `ollama pull ...`.

DEEP nu se bazează pe `think=false`. Câmpul separat `thinking` este afișat și
păstrat separat; textul din `content` nu este filtrat sau rescris. Nici marcajele
`<think>` din content nu sunt eliminate. Statusul reflectă câmpul primit, nu
presupuneri despre ceea ce modelul calculează intern.

## Streaming și Emergency Stop

Clientul citește NDJSON UTF-8 de la `/api/chat`, cu `stream=true`. Workerul
transmite fragmente prin mailbox; semnalele Qt și widgeturile sunt procesate
numai pe firul UI. Un răspuns este salvat ca assistant numai după un record
`done=true`, verificarea identității și verificarea anulării.

Emergency Stop blochează operațiunile noi, suspendă Security Gate și invalidează
rezultatele/fragmentele întârziate. Scanările se anulează cooperativ. La următorul
record de streaming se închide răspunsul HTTP. În timpul unui read blocat,
anularea poate aștepta timeoutul de citire. Nu se pretinde oprirea imediată a
calculului pe serverul Ollama. Reset este disponibil după încheierea workerului.
Aplicațiile Windows deja lansate rămân deschise.

Textul parțial rămâne vizibil cu indicator de eroare/oprire, dar nu este salvat
ca răspuns final. Promptul deja salvat rămâne în istoric. Efectele deja finalizate
nu sunt desfăcute. Interfața poate fi închisă fără acces ulterior la widgeturi din
worker. Nu se termină forțat threaduri.

## Configurație centralizată

Editează `jarvis_ai.toml` înainte de pornire. Valori inițiale:

| Setare | Valoare |
|---|---|
| FAST / DEEP | qwen2.5:7b-instruct / qwen3:4b |
| keep_alive | 2m |
| num_ctx | 2048 |
| num_predict FAST / deep_num_predict DEEP | 384 / 2048 |
| temperature | 0.4 |
| timeout conectare / citire / total | 5 / 60 / 180 secunde |
| istoric trimis modelului | maximum 12 mesaje, 4000 caractere |
| prompt nou | maximum 3000 caractere |

Bugetul în caractere este aproximativ, nu un tokenizer; nu trunchiază mesaje în
mijloc și nu șterge istoricul SQLite. Contextul de sistem este adăugat separat.
Timeoutul total este verificat între recorduri; un read blocat poate întârzia
verificarea până la timeoutul de citire. Dacă limita de generare este atinsă,
răspunsul este marcat incomplet, fără confirmare falsă de succes.

Înainte de generare, `/api/ps` verifică modelele încărcate. Celălalt model din
perechea FAST/DEEP este eliberat prin `keep_alive=0`. Un model terț încărcat nu
este oprit automat: se cere eliberarea manuală. Nu sunt modificate setări globale
Ollama; clienții externi pot încărca separat modele, în afara controlului JARVIS.

`JARVIS_MODEL` rămâne un override pentru modelul FAST. `--data-dir CALE` selectează
un alt director de date și configurație; dacă fișierul TOML lipsește, se folosesc
valorile implicite. Sunt acceptate numai endpointuri HTTP cu IP loopback, fără
proxy, redirecționări sau fallback cloud.

## Context configurabil și date

Faptele publice sunt în `src/jarvis_hybrid/resources/context.json`. Opțional,
`jarvis_context.json` din directorul de date le înlocuiește, fără schimbări în
codul de bază. Sunt permise numai câmpurile `jarvis` și `academic_hub`, maximum
2000 de caractere fiecare. Nu pune parole sau chei în aceste fișiere. Există o
verificare pentru câteva tipare de secrete; nu garantează detectarea oricărui secret.

Contextul JARVIS este scurt. Contextul Academic Hub este adăugat numai pentru
mențiuni explicite ori continuări scurte ale unei discuții recente despre proiect.
Obiectivele SaaS nu sunt prezentate ca funcții implementate. Starea implementării
rămâne neverificată. Nu sunt citite fișiere Academic Hub pentru aceste prompturi.
Mesajele utilizatorului rămân role=user, fără promovare la instrucțiuni de sistem.

`jarvis_memory.sqlite3` și `jarvis_settings.json` rămân în locațiile existente.
Schema history/tasks și datele vechi sunt păstrate. Tabela auxiliară `history_meta`
este creată aditiv la inițializare; leagă mesajele noi de model/mod și identitatea
conversației. Mesajele vechi aparțin implicit local/default. Conturile și sesiunile
noi sunt izolate la citirea istoricului. Nu există încă UI de autentificare sau
selector de conversații; acestea sunt limite interne de identitate pentru cereri.
Fiecare cerere fixează request_id, revision, account, conversation, mode și model.
Schimbarea programatică a identității invalidează generarea existentă.

Datele SQLite sunt necriptate și excluse din Git. Security Gate rămâne deny-by-default.
Textul modelului nu este interpretat ca shell. Acțiunile Windows cer confirmare
nemodală pentru aplicația și argumentele exacte. Academic Hub nu este modificat.

## Comenzi existente

`/help`, `/project`, `/scan`, `/brief`, `/tasks`, `/task add DESCRIERE`,
`/task done ID`, `/open project`, `/open vscode`, `/open notepad`,
`/open calculator`, `/open paint`, `/open explorer` sunt păstrate.
Chatul și Emergency Stop rămân vizibile pe ferestre mici; dashboardul și meniul
pot fi derulate. System Monitor citește CPU/RAM reale din psutil, la 1,5 secunde.

## Testare manuală și automată

```powershell
.\.venv\Scripts\python.exe tools\run_tests.py
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall -q src tests tools jarvis.py
.\start_jarvis.bat --smoke-test
.\.venv\Scripts\python.exe tools\validate_ai.py
```

`run_tests.py` creează un director unic sub `.test-runs`, evitând permisiunile
problematicе ale tempului implicit Windows. Testele unitare folosesc mock-uri
Ollama; validatorul separat folosește serverul local real și SQLite temporar.
Acesta testează FAST, DEEP, streaming, Stop/Reset și salvează capturi plus raport
în `artifacts/phase13-validation.json`. Datele temporare sunt păstrate pentru diagnostic.

Pentru verificare manuală: pornește aplicația, trimite un salut în FAST, selectează
DEEP pentru o întrebare de analiză, apoi oprește o generare mai lungă cu Emergency
Stop. Verifică blocarea Send și a selectorului până la Reset. Testează `/tasks`
și redimensionarea la 1920×1080 și 1280×800. Nu este necesară selectarea Academic Hub.

Mediul actual nu include mypy/pyright sau backendul setuptools pentru build.
`compileall` verifică sintaxa, nu tipurile. Build-ul offline poate fi verificat
numai după disponibilitatea locală a backendului declarat în pyproject.toml.
Nu au fost instalate pachete globale sau modele noi.
