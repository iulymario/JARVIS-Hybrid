# Faza 1.4.10 — audit și metodă

Actualizare 22 octombrie 2026: vezi [revizuirea și rezultatele verificate](phase1410-review.md). Benchmarkul agregat este `language-benchmark-complete-1410.jsonl`. Faza nu este declarată finalizată: calitatea românei rămâne nesatisfăcătoare.

Punct de plecare: `bf564b0`, tag `jarvis-v1.4-stable`. Nu s-au schimbat commitul, tagul, modelele implicite sau schema SQLite. Datele utilizatorului nu sunt folosite de benchmark sau de verificarea UI.

## Traseul și defectele demonstrate

1. `MainWindow.submit` creează un `ChatRequest` cu UUID, revizie, cont, conversație, mod și model. `Operations` rulează controllerul pe worker; evenimentele ajung în UI prin coadă și semnale Qt. Verificările de identitate și anulare existau deja și rămân active.
2. Controllerul salva întrebarea înainte de generare. La eroare/anulare rămânea numai întrebarea. Citirea următoare trimitea inclusiv acele întrebări fără răspuns modelului. Testul `test_cancelled_question_not_replayed` reproduce situația CPU/RAM → amfibieni. Acum contextul conține perechi complete, cronologice și întrebarea curentă exact o dată; rândurile istorice rămân în SQLite.
3. Filtrul Academic Hub includea obiectivele proiectului pentru orice întrebare sub 300 de caractere dacă o întrebare recentă menționa proiectul. Acum adăugarea faptelor cere menționarea explicită în întrebarea curentă. Continuitatea normală poate folosi perechile din istoric. Un test verifică schimbarea Academic Hub → amfibieni.
4. Trunchierea veche număra caractere și mesaje, fără mesajul system și fără un buget de tokenuri. Acum păstrează perechi întregi și rezervă până la 512 tokenuri pentru generare. Estimarea UTF-8/3 + overhead este aproximativă, nu tokenizerul Qwen. Un mesaj curent prea mare produce eroare explicită înainte de scriere; nu este eliminat în tăcere.
5. UI afișa câmpul `thinking` atât la streaming, cât și la restaurarea istoricului. Acum îl afișează numai într-o fereastră diagnostică distinctă, închisă implicit. Se separă și un înveliș explicit `<think>…</think>` aflat la începutul conținutului. Textul obișnuit, exemplele de cod și frazele presupuse a fi raționament nu sunt filtrate euristic. Raționamentul nemarcat nu poate fi identificat sigur.
6. Clientul decodifică fiecare record NDJSON complet ca UTF-8. Un test cu diacritice verifică reconstrucția exactă. Benchmarkul păstrează recordurile originale și reproduce vocabularul inventat direct în răspunsurile Ollama, fără UI sau SQLite. Nu s-a demonstrat o problemă de codificare care să explice acele cuvinte.
7. `done_reason=length`, lipsa `done`, lipsa răspunsului final, erorile și întreruperile refuză persistarea unui assistant final. Fragmentele deja vizibile primesc avertizare; Emergency Stop adaugă explicit marcaj de răspuns anulat/incomplet. Nu se pretinde că Stop oprește procese necontrolate sau că întrerupe instantaneu generarea pe server: rezultatele târzii sunt ignorate, iar workerul se încheie la următorul fragment/timeout.
8. SQLite separă contul și conversația prin `history_meta`; interogările sunt parametrizate. Câmpul `thinking` nu era inclus în contextul obișnuit nici înainte. Schimbarea modului/scope invalidează cererea. Nu există autentificare multiutilizator implementată; scope este o delimitare logică, nu o barieră de acces între utilizatori Windows.

Perechile istorice complete nu sunt șterse doar fiindcă subiectul pare nou: ar distruge continuări legitime. Promptul precizează că numai întrebarea curentă trebuie rezolvată. Reapariția unui subiect vechi în textul generat rămâne o posibilă eroare semantică a modelului; nu reprezintă, singură, amestecarea tehnică între conturi/conversații.

## Configurație și siguranță

`jarvis_personality.toml` permite `language=Auto/Română/English`, `style=Professional/Natural/JARVIS`, `sarcasm=Off/Low/Medium`, `length=Short/Balanced/Detailed`. Se citește la pornire, din directorul de date. În modul Auto, detectarea lexicală RO/EN este orientativă; cererile explicite sunt prioritare, iar mesajele ambigue rămân Auto. Instrucțiunea interzice sarcasmul în contexte medicale, urgente sau sensibile; aceasta este o politică de generare, nu un clasificator infailibil.

Modelele rămân FAST=`qwen2.5:7b-instruct`, DEEP=`qwen3:4b`. Parametrii de producție rămân temperatura 0,4, context 2048, FAST 384, DEEP 2048, keep-alive 2m și timeout total 180s. DEEP păstrează `think=true`. Nu s-a mărit contextul pentru a ascunde răspunsurile incomplete. Un buget de generare nu garantează terminarea raționamentului.

Security Gate, aprobările pentru acțiuni Windows, separarea textului generat de execuție, refuzul redirecturilor HTTP și ignorarea proxy-urilor din mediu rămân active. Nu există chei/cloud, instalări de modele, modificări Academic Hub sau commit nou.

## Benchmark reproductibil

`tools/benchmark_language.py` execută 20 întrebări RO, secvența CPU → amfibieni → ADN → relații și 4 probe suplimentare (engleză, două schimbări explicite de limbă, răspuns mai lung). Fiecare model disponibil are profil baseline și revised. Baseline reproduce promptul vechi și selectarea veche a istoricului; nu este rularea întregului checkout vechi. Cazurile de anulare sunt testate separat offline.

Parametri comuni expliciți: context 2048, predicție 384, temperatură 0,4, seed 42. Qwen3 se testează cu `think=false`, separat de DEEP în producție. Alte valori implicite de sampling și template diferă între modelele Ollama; acestea sunt salvate în `model_details`. Modelele sunt Q4_K_M: Qwen2.5 7,6B, Qwen3 4,0B. Nu sunt arhitecturi identice și un seed comun nu produce eșantioane identice.

Timpul primului fragment și durata includ încărcarea/eliberarea modelului, dacă este necesară. Viteza folosește `eval_count/eval_duration` raportate de Ollama. RAM este utilizarea întregului sistem după răspuns, nu RAM atribuită modelului și nu vârf. VRAM este alocarea raportată de `/api/ps`, nu utilizarea GPU și nu vârf. Nu se pretinde măsurarea memoriei maxime.

Fișiere JSONL cu recorduri brute și payload exact: `language-benchmark-1410.jsonl` (pilot, întrerupt după regresii de lungime) și `language-benchmark-final-1410.jsonl` (prompt cu lungime explicită). Cele 28 probe baseline Qwen2.5 sunt reutilizate fără modificarea răspunsurilor; proveniența apare în `reused_from`. Nicio conversație personală nu este trimisă în benchmark. Gemma3:4b și Qwen3:8b lipsesc; nu au fost descărcate.

Evaluarea editorială se face independent de modelele testate, citind răspunsurile brute. Scara: 1=eroare majoră/inutilizabil; 2=probleme importante; 3=mixt; 4=minor/imprecis; 5=corect și natural în proba respectivă. Nu este evaluare umană oarbă și nu reprezintă o măsurătoare obiectivă a inteligenței. Continuitatea se notează numai pentru secvența de 4 întrebări; pentru probe independente este N/A. Calitatea limbii se apreciază în limba solicitată; agregatul gramatical românesc exclude probele 25 și 26 (index 24/25).

Repere independente: 25×16=400; 3x+7=22 → x=5; Pitagora se aplică triunghiurilor dreptunghice; derivata măsoară variația locală/panta tangentei; ADN are două catene, schelet zahăr-fosfat, perechi A–T/C–G; bacteriile nu au nucleu delimitat, virusurile depind de celule pentru multiplicare; circulația pulmonară și sistemică sunt distincte; RAM este memorie de lucru volatilă; amfibienii includ broaște, salamandre și cecilii; «decât» restrictiv cere de regulă negație, spre deosebire de «doar». Pentru relații și formule de politețe nu există un singur răspuns factual obligatoriu.

## Verificare manuală

Din rădăcina proiectului:

```powershell
.\.venv\Scripts\python.exe -m compileall -q src\jarvis_hybrid
.\.venv\Scripts\python.exe tools/run_tests.py -p no:cacheprovider
.\start_jarvis.bat --smoke-test
.\.venv\Scripts\python.exe -X utf8 tools/validate_language_ui.py
.\.venv\Scripts\python.exe -X utf8 tools/benchmark_language.py --output artifacts/benchmark-nou.jsonl
.\.venv\Scripts\python.exe jarvis.py
```

Benchmarkul refuză suprascrierea fișierului de ieșire. Nu rula simultan două validări Ollama. Testele folosesc directoare unice în `.test-runs`, evitând directorul `.pytest_temp_faza14` existent și inaccesibil. Lansarea normală din ultima comandă folosește istoricul real; verificările automate folosesc exclusiv date temporare.

În UI: verifică secvența celor patru subiecte, «Answer in Romanian: what is RAM?», apoi «Răspunde în engleză: ce este un API?». Schimbă FAST/DEEP numai când workerul este liber. La DEEP, raționamentul trebuie să lipsească din chat și să fie disponibil în «Diagnostic AI…». Trimite o cerere mai lungă, apasă Emergency Stop, verifică blocarea Send, lipsa fragmentelor târzii și resetarea explicită. Repornește aplicația pentru verificarea istoricului, fără ștergerea bazei.
