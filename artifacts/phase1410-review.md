# Revizuire Faza 1.4.10 și pregătire Developer MVP

22 octombrie 2026. **Faza 1.4.10 nu este acceptată ca finalizată.** Corecțiile tehnice sunt validate, dar evaluarea limbii române rămâne nesatisfăcătoare. Nu s-a demonstrat reducerea semnificativă a erorilor gramaticale cerută de criteriile inițiale.

## Validări efectuate

- Comanda solicitată: `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp=.\.pytest_temp_developer` → **140 passed în 10,25s, 0 failed**.
- `python -m compileall -q src\jarvis_hybrid` → exit 0.
- `start_jarvis.bat --smoke-test` → `STARTUP_OK`, exit 0. Date temporare, fără folosirea bazei personale.
- `tools/validate_language_ui.py` → exit 0: FAST și DEEP produc răspuns final, thinking separat și diagnostic închis implicit, Emergency Stop în flux real, respingerea fragmentelor întârziate, blocarea Send și resetarea explicită.
- HUD: 1920×1080, 1366×768, 760×600 fără scroll orizontal în verificare. 1743 tickuri de heartbeat, pauză maximă aproximativ 80 ms în această rulare. CPU/RAM din psutil, fără date simulate. Nu este o garanție de latență pentru orice sarcină viitoare.
- SQLite: SHA256 înainte/după `1AD39AB686ACB35B61CE31CD37399DCD83616854B58658338CFC738180D536F3`, identic cu începutul lucrului Faza 1.4.10. Schema și datele personale nu au fost modificate. Testele folosesc baze temporare.
- HEAD și `refs/tags/jarvis-v1.4-stable`: `bf564b0e8ae65333386a13beeac560d62e90922e`, neschimbate. Nu există commit nou creat de această intervenție.

## Context, streaming și siguranță

Sunt confirmate prin cod și teste: perechi cronologice complete în context, o singură apariție a întrebării curente, excluderea întrebărilor orfane după anulare, izolarea cont/conversație, respingerea evenimentelor vechi după schimbarea modului/scope, buget incluzând system prompt și eroare explicită dacă mesajul curent nu încape. Faptele Academic Hub nu mai sunt inserate pentru orice întrebare scurtă.

`thinking` și învelișul explicit de început `<think>…</think>` nu sunt prezentate drept răspuns final; datele brute istorice rămân salvate. `done_reason=length`, lipsa încheierii fluxului și lipsa conținutului final produc eroare și nu salvează un assistant final. Anularea marchează fragmentele deja afișate. Security Gate și Emergency Stop sunt păstrate; codul generat nu este executat.

Limite nerezolvate: estimarea tokenurilor nu este tokenizerul exact; `final_text` interpretează un înveliș `<think>` la început inclusiv în istoricul legacy, astfel că un exemplu literal care începe exact cu acel înveliș este ambiguu. Raționamentul în proză nemarcată primit în `content` nu poate fi ascuns sigur fără clasificare euristică și pierderea posibilă a textului legitim. Preferințele de limbă și personalitate sunt instrucțiuni, nu garanții. Stop ignoră rezultatele serverului; nu oprește instantaneu orice proces Ollama extern. Security Gate actual nu reprezintă sandbox pentru executarea testelor unui repository.

## Benchmark existent, citit fără regenerarea răspunsurilor

Sursa completă este `language-benchmark-complete-1410.jsonl`: **112 probe**, 28 întrebări × 2 modele × 2 profiluri. Fișierele `language-benchmark-1410.jsonl` și `language-benchmark-final-1410.jsonl` sunt iterații intermediare; răspunsurile Qwen2.5 sunt reutilizate cu proveniență, nu trebuie numărate încă o dată. Configurație comună explicită: context 2048, predicție 384, temperatură 0,4, seed 42. Baseline reproduce promptul/contextul vechi, nu întregul executabil vechi. Samplingul implicit și template diferă între modele.

| Model / profil | Finalizare transport* | Primul fragment, mediană | Durată, mediană | Tokenuri/s, mediană | VRAM alocată |
|---|---:|---:|---:|---:|---:|
| Qwen2.5 7B baseline | 28/28 | 0,25s | 3,83s | 30,64 | 3,94 GiB |
| Qwen2.5 7B revised | 28/28 | 0,29s | 4,44s | 30,20 | 3,94 GiB |
| Qwen3 4B think=false baseline | 2/28 | 0,14s | 6,18s | 63,43 | 2,68 GiB |
| Qwen3 4B think=false revised | 1/28 | 0,17s | 6,41s | 61,57 | 2,68 GiB |

*Flagul `complete` din benchmark înseamnă `done`, fără limită de lungime și conținut nevid. **Nu certifică un răspuns final corect sau lipsa raționamentului.** Inclusiv cele trei probe Qwen3 marcate complete conțin raționament în engleză. 53/56 probe Qwen3 nu îndeplinesc nici măcar criteriul de finalizare al benchmarkului.

RAM totală a sistemului, instantanee după răspuns: 11,52–12,62 GiB pentru Qwen2.5 revised și 12,31–13,93 GiB pentru Qwen3 revised. Nu sunt consumul exclusiv al modelului sau memoria maximă. VRAM este alocarea `/api/ps`, nu procent GPU. Primul fragment poate fi raționament, deci nu echivalează cu latența până la răspunsul util.

### Calitatea reală

Exemple citite direct din răspunsuri brute, fără corectare înainte de evaluare:

- Qwen2.5 baseline, ADN: „pătrate de hidrogen”; circulație: „Păsărele de cor (picărele) pompăză sângele”. Erorile există fără istoric și fără UI, deci nu sunt explicate exclusiv de amestecarea contextului.
- Qwen2.5 revised, amfibieni: „terorezilete”, „skânuri”, „caurelurile”; ADN: „legături hidrofobice” în explicația împerecherii bazelor; gramatică: „o limbaj de programare orientată”. Instrucțiunile noi nu au demonstrat rezolvarea acestor probleme.
- Qwen2.5 revised termină 28/28 răspunsuri, dar descrie și capabilități insuficient fundamentate (gestionarea programării/notelor). Un flux complet nu garantează adevărul sau o descriere corectă a aplicației.
- Secvența CPU → amfibieni → ADN → relații este trimisă cu întrebarea curentă la final. La Qwen2.5 răspunsurile rămân pe subiect în această secvență, dar vocabularul și unele fapte sunt greșite. Testul tehnic nu exclude orice contaminare semantică viitoare.
- Qwen3 cu `think=false` începe răspunsurile prin „Okay, the user…” și trimite predominant raționament englez în `content`. Metadatele `/api/show` păstrate în raport indică `general.finetune=Thinking`, versiunea `2507`, cu referință la Qwen3-4B-Thinking-2507. Eticheta locală `qwen3:4b` nu este dovada unei variante care suportă răspuns fără thinking. Probele separate `/no_think` și prefill nu au corectat comportamentul.

Nu există un scor editorial complet, independent, pe toate cele șapte axe pentru fiecare dintre cele 112 probe. Nu se inventează acum medii sau o reducere procentuală a erorilor. Dovezile negative de mai sus sunt suficiente pentru refuzul acceptării; o evaluare cantitativă completă și repetată rămâne necesară pentru o viitoare declarație de îmbunătățire.

Secvența Qwen3 fără thinking nu validează continuitatea: răspunsurile incomplete nu intră în istoricul probei următoare. În plus, utilitarul permite reutilizarea unor profiluri existente fără verificarea automată a hashului codului/promptului curent; rezultatele reutilizate trebuie comparate prin payload/proveniență, nu tratate automat ca o rulare nouă a codului curent.

### DEEP în configurația de producție

Benchmarkul cu `think=false` și 384 tokenuri **nu este** testul modului DEEP actual, care folosește `think=true` și 2048 tokenuri. În noua validare UI, DEEP răspunde `102` la 17×6 în 12,87s, cu raționamentul numai în diagnostic și SQLite. FAST răspunde în 13,61s „Bună! Sunt bucuros să discu cu tine.”: funcțional tehnic, incorect lingvistic. O înmulțire corectă nu validează proza română sau sarcini complexe. Raportul mai vechi `phase14-validation.json` documentează și o trunchiere DEEP; riscul nu este declarat eliminat.

Două probe suplimentare cu setările DEEP reale, contexte independente și baze temporare sunt salvate în `deep-language-review.json`: amfibieni → **incomplet după 34,32s**, limita de generare atinsă; ADN → răspuns final după **31,53s**, în română, corect în descrierea generală a dublei elice, scheletului zahăr-fosfat și legăturilor de hidrogen, dar cu forma improprie „nucleotiduri”. Rezultat: **1/2 finalizate**, insuficient pentru acceptare lingvistică sau fiabilitate. Prima sondă ad-hoc a avut o eroare de serializare a metadatelor (`AttributeError`); colectorul a fost corectat și probele reluate. Aceasta este o eroare a sondei, nu un test pytest eșuat sau o modificare a aplicației.

Nu recomandăm schimbarea automată a FAST la Qwen3 instalat. FAST existent poate rămâne pentru continuitate tehnică, fără a-l declara acceptat pentru română. DEEP existent este păstrat pentru evaluare, fără certificat de calitate. Gemma3:4b și Qwen3:8b lipsesc și nu au fost instalate. Următoarea evaluare/model nou cere aprobarea utilizatorului.

## Fișiere și domeniu

Modificările necomise Faza 1.4.10 au fost inspectate: `.gitignore`, `core/context.py`, `core/controller.py`, `ui/main_window.py`, `tests/test_engine.py`; adăugirile `core/personality.py`, `core/reasoning.py`, `jarvis_personality.toml`, `tests/test_language_quality.py`, `tools/benchmark_language.py`, `tools/validate_language_ui.py`, auditul, benchmarkurile și probele. Capturile HUD necomise existente sunt artefacte ale fazei anterioare, nu un HUD nou.

În această revizuire: creat `docs/jarvis-developer-roadmap.md` și acest raport; actualizat auditul cu trimitere la concluzii; adăugate excluderi Git pentru directoarele de teste; corectat un comentariu în `core/context.py`. Generat raportul live `language-ui-1410.json` și captura `language-ui-1410.png`. Nu s-au implementat agenți, Tool Registry sau runner de teste pe alte repository-uri.

Generat și `deep-language-review.json`, cu prompturi, evenimente, identitatea cererilor, rezultate și durate ale probelor suplimentare. Toate artifactele sunt locale; niciunul nu conține conversațiile utilizatorului din SQLite personal.

Roadmapul propune Registry/WorkspacePolicy/audit, Coder care livrează diff, Tester într-un mediu OS izolat și orchestrator cu maximum 2 tentative implicit, aprobări separate pentru patch/test/integrare și Stop comun. Primul pas: contracte + Registry read-only + teste de securitate pe repository fixture, **2–3 zile lucrătoare**. Estimarea întregului MVP: **14–22 zile**, dependentă de izolarea Windows și review. Pregătirea arhitecturală este livrată; acceptarea lingvistică a Fazei 1.4.10 rămâne deschisă.
