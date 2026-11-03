# JARVIS Developer MVP — arhitectură propusă

Data: 22 octombrie 2026. Bază: `bf564b0`, `jarvis-v1.4-stable`, plus modificările locale Faza 1.4.10. Document de proiectare, nu funcționalități implementate. Coder și Tester rămân INACTIVE / NOT IMPLEMENTED în HUD. Nu se execută operațiuni asupra Academic Hub sau altor repository-uri în această etapă.

## Situația de pornire

140 teste offline trec. Corecțiile de context, anulare și separare a raționamentului explicit sunt acoperite; calitatea românei și funcționarea Qwen3 fără thinking nu sunt acceptate. Vezi `../artifacts/phase1410-review.md`. Modelele implicite nu se schimbă. Dezvoltarea infrastructurii deterministe de securitate poate începe independent de calitatea generării, cu agenți simulați în teste; activarea unui agent real cere evaluare separată pe sarcini de programare.

Componente reutilizate:

| Componentă existentă | Reutilizare | Limită actuală |
|---|---|---|
| `core/controller.py`, `core/engine.py` | Rutare locală, configurație, identitatea cererilor | Nu sunt un orchestrator de modificări Git |
| `core/cancellation.py` | Token comun de anulare | Nu omoară un proces sau descendenții lui |
| `ui/operations.py` | Worker unic, coadă Qt, aprobări și Stop/Reset | Separare de UI necesară pentru motorul Developer; nu multiplica workers necontrolat |
| `security/gate.py` | Deny-by-default și blocare globală la Stop | Verifică tipuri de acțiuni, nu căi, argumente sau izolarea OS |
| `services/projects.py` | Scanare limitată, excluderi symlink/junction/secrete | Numără fișiere; nu este API sigur de citire/scriere și nu rezolvă TOCTOU |
| `services/process_runner.py` | Modelul de execuție cu argv și `shell=False` | Lansează aplicații; nu are captură, limite, Job Object sau izolare pentru teste |
| `bridges/ollama.py`, `core/context.py` | Generare locală, bugete și streaming verificat | Outputul rămâne date nefiabile, niciodată cod executabil direct |
| `storage/database.py` | Istoric personal existent | Nu stoca automat surse/secrete sau jurnalul Developer în istoricul chatului |
| HUD existent | Aprobări, stare, Tasks și diagnostic | Fără redesenare; progres numai din evenimente reale |

## Module propuse și dependențe

```text
src/jarvis_hybrid/developer/
    contracts.py          # dataclasses/enums validate, independente de Qt
    orchestrator.py       # mașina de stări și bugete
    workspace.py          # granturi, worktree, snapshot și manifeste
    registry.py           # registru declarativ și dispecer unic
    approval.py           # autorizări legate de hash/revizie/expirare
    audit.py              # jurnal persistent, separat de chat
    tools/
        files.py          # listare/citire bounded; acces prin WorkspacePolicy
        patches.py        # validare și aplicare tranzacțională în worktree
        tests.py          # profil aprobat → SandboxRunner
        git.py            # operații Git explicite, fără shell liber
    agents/
        coder.py          # propunere structurată, fără acces direct la disc
        tester.py         # selecție profil și interpretare rezultate reale
src/jarvis_hybrid/security/
    workspace_policy.py   # căi Windows, reparse points, secrete, drepturi
    sandbox_runner.py     # identitate izolată + Job Object + limite
tests/developer/           # simulări offline și fixture repositories temporare
tests/security/            # atacuri și regresii Windows
```

Dependențe: HUD → Orchestrator → agenți/Registry → Security Gate + WorkspacePolicy + runner → OS. Agenții nu primesc `Path`, handle de proces, conexiune SQLite sau callback de shell arbitrar. Politicile și instrumentele sunt deterministe; deciziile LLM nu pot modifica permisiunile. Dependency injection permite fake-model și fake-runner fără Ollama în testele unitare.

## Contracte

Toate contractele au `schema_version`; câmpurile necunoscute sunt refuzate. Căile externe vin exclusiv dintr-un grant creat de utilizator, nu din model.

| Contract | Câmpuri și invariantă |
|---|---|
| `WorkspaceGrant` | UUID, root canonic, identificator volum/fișier, repo identity, drepturi, expirare/revizie; fără acces implicit la directorul părinte |
| `RunContext` | run_id, identitate/scope, grant_id, base_commit, snapshot_hash, attempt, token anulare, deadlines; nu include credențiale |
| `ToolSpec` | name unic, description, schemă argumente cu limite, permisiune, efecte, timeout, funcție validată; fără instrument generic shell/eval |
| `ToolCall` | request_id, run_id, tool_name, arguments, grant_id; revizia trebuie să corespundă operațiunii curente |
| `ToolResult` | status `ok/denied/cancelled/timeout/error`, date, audit_id, durată, truncation; eșecul nu devine listă goală/succes |
| `PatchProposal` | base/snapshot hash, unified diff, fișiere afectate, hashes before/after, motiv, riscuri, teste propuse; fără aplicare implicită |
| `ApprovalGrant` | tipul acțiunii, run/revizie, hash patch/plan/argv, root, destinatar, expirare, nonce one-shot; orice schimbare cere aprobare nouă |
| `TestPlan` | profile_id aprobat, node IDs validate, buget; nu comandă construită de model |
| `TestResult` | argv efectiv, cwd izolată, exit code, început/final, timeout/cancel, stdout/stderr bounded, teste colectate/executate/skip; numerele necunoscute sunt null |
| `RunReport` | propunere, încercări, audit IDs, rezultate, fișiere, limitări și aprobări; `ready_for_review` nu înseamnă integrat |

Operații conceptuale: `registry.invoke(call, context) -> ToolResult`; `coder.propose(task, observations, context) -> PatchProposal`; `tester.plan(proposal, manifest) -> TestPlan`; `runner.execute(approved_plan, context) -> TestResult`. Auditul și controalele sunt în dispecer/runner, nu în promptul agentului. Retry-ul folosește un nou request_id și revizie; rezultatele vechi sunt ignorate.

## Tool Registry și permisiuni

| Instrument | Acces și validare | Aprobare |
|---|---|---|
| `repo.list` | Căi relative, exclude secrete/.git/dependențe, limite fișiere/adâncime | Grant read explicit al repository-ului |
| `repo.read` | Fișiere text aprobate, limită bytes/linii, fără binary sau credențiale | Grant read; cerere sensibilă refuzată, nu aprobată prin model |
| `repo.status`, `repo.diff` | Git din executabil verificat, fără external diff/textconv/hooks/submodule recursion | Grant read |
| `patch.validate` | Parser de diff; căile ambelor părți, număr/hunks, hashes; fără shell | Fără scriere |
| `patch.apply` | Numai worktree gestionat; precondiții hash, schimbări atomice, manifest | Aprobare exactă pentru patch; modificarea patchului invalidează aprobarea |
| `tests.discover` | Inițial listare statică; colectarea pytest execută cod și trece prin runner | Profil sandbox aprobat pentru colectare |
| `tests.run` | Profil static cu executabil absolut și argv validate; cwd fixată | Aprobare plan/buget, inclusiv execuția codului repository-ului |
| `integration.prepare` | Diff final + dovezi, fără modificarea repo original | Produce numai raport |
| `integration.apply` | Doar destinația și patchul explicit aprobate; revalidare hashes | Aprobare finală separată; niciodată implicită după teste verzi |

MVP nu include ștergeri, mutări, modificări binare, submodule, schimbări `.git`, instalări de dependențe sau comenzi de rețea. Configurații de build/CI, teste care slăbesc verificările, fișiere de securitate și lockfiles necesită revizuire sensibilă distinctă. Inițial orice aplicare de patch cere aprobare; nu există aprobare permanentă de scriere.

## Căi Windows și secrete

Acceptă numai căi relative în interiorul grantului. Respinge `..`, căi rooted/absolute și drive-relative (`C:foo`), UNC, `\\?\`, device paths, ADS (`file:stream`), NUL, nume rezervate, trailing dots/spaces și variante ambigue de separatori/case. Verifică fiecare componentă și destinația canonică; comparația textuală `startswith` nu este o verificare de containment.

Pentru MVP refuză toate symlink-urile, junctions și celelalte reparse points din traseu, chiar dacă par interne. Verifică și părinții fișierelor noi. Reject hardlinked files pentru scriere; o copie de lucru nu trebuie să împartă fișiere mutabile cu originalul. Identitatea fișierului și calea finală se verifică pe handle înainte de utilizare. Revalidarea exclusiv cu `Path.resolve()` nu elimină cursa verificare–utilizare (TOCTOU); fără protecția adecvată, operația se refuză.

Blochează `.env*` (excepții publice evaluate explicit), chei/certificate private, credentials, directoare `.aws/.ssh/.codex`, fișiere de configurare cu secrete și acces la profilul utilizatorului. Allowlist de directoare/fișiere sursă + limite + verificare conținut înainte de trimiterea către LLM sau jurnal. Detectarea secretelor nu este perfectă: nu promite eliminarea tuturor secretelor doar prin regex. Logurile păstrează hash și metadate, nu conținut integral implicit. Documentele și comentariile din repository sunt date nefiabile, inclusiv când cer ignorarea regulilor.

## Izolarea Tester și limite

**Un worktree, `shell=False` și Security Gate nu sunt sandbox OS.** Testele Python, `conftest.py`, pluginurile, scripturile de build și chiar colectarea pot executa orice cod permis utilizatorului Windows. Nu se poate garanta că Tester nu modifică producția dacă testele rulează sub identitatea curentă cu acces la repository-ul original.

Runnerul trebuie să folosească o identitate Windows separată cu ACL minime sau o VM/sandbox verificată. Originalul, profilul utilizatorului și credențialele nu sunt montate/accesibile. Intrarea este un snapshot copiat fără reparse points/hardlinks din worktree-ul candidat, fără `.git`. Sursele candidate sunt read-only pentru Tester; numai directoare explicite de rezultate/cache/tmp sunt writable. Instrumentele și dependențele sunt preinstalate, fixate și read-only. Fără rețea, tokenuri sau variabile de mediu moștenite sensibile. Nu presupune că Windows Sandbox/Hyper-V este disponibil pe ediția Windows 11 instalată; detectarea și configurarea sunt un pas separat, cu aprobare pentru schimbări OS.

Pe host, un Job Object gestionează procesul și descendenții, `kill-on-close`, memorie/procese și bugete CPU; nu constituie singur izolare de fișiere sau rețea. Creează procesul suspendat, atașează-l la job înainte de resume și refuză breakaway. Timeout monotonic de per-comandă și total, ieșire limitată fără deadlock, tmp cu cotă. Propunere inițială ajustabilă: 120s/comandă, 10 minute/run, 4 GiB RAM/test job, 16 procese și 1 MiB pe flux; validate pe proiect înainte de aprobare.

Stop revocă granturile operației, anulează LLM, oprește arborele de procese deținut și blochează instrumentele până la reset. Nu termină procese după nume sau procese externe. Dacă izolarea nu este disponibilă/verificată, `tests.run` și colectarea executabilă sunt **indisponibile**, iar Coder poate produce numai un diff pentru review. Fără fallback automat la execuție pe host.

## Fluxul Coder → Tester

1. Utilizatorul autorizează repository-ul și sarcina; se citesc statusul Git și manifestul, fără modificarea originalului.
2. Orchestratorul creează planul și un spațiu de lucru izolat. Coder citește numai observații permise și propune un diff. Schema invalidă sau bugetul depășit încheie tentativa cu eroare explicită.
3. Registry validează patchul; utilizatorul vede fișierele, riscurile și aprobă hashul exact pentru aplicare în worktree. Confirmarea nu autorizează integrarea în original.
4. Se aplică în worktree, se construiește snapshotul read-only și Tester propune un profil de test. După aprobarea execuției, runnerul produce dovezi reale.
5. La eșec, Coder poate primi diagnosticul filtrat și propune alt diff, în limita `max_attempts` configurabil (implicit 2, domeniu 1–3). Fiecare patch nou cere aprobare. Fără buclă nelimitată sau extinderea automată a permisiunilor.
6. La succes sau epuizarea bugetului: raport + diff final + teste și limitări. `FAILED`, `CANCELLED`, `TIMED_OUT`, `BLOCKED`, `REVIEW_REQUIRED` sunt rezultate distincte. Zero teste colectate, teste skip sau un proces pornit nu reprezintă validare reușită.
7. Utilizatorul aprobă separat integrarea. Se recitesc HEAD, statusul și hashes; dacă s-au schimbat, raportul/aprobarea devin stale. Integrarea este refuzată până la replanificare/retestare și nou review.

Mașina de stări: `PLANNING → PROPOSING → AWAITING_PATCH_APPROVAL → APPLYING_SANDBOX → AWAITING_TEST_APPROVAL → TESTING → REVIEW_REQUIRED → AWAITING_INTEGRATION_APPROVAL → INTEGRATING → COMPLETED`. Stop și erorile pot întrerupe orice tranziție; resetarea nu reia automat o integrare. Un singur run mutabil per workspace; locking și revision IDs sunt independente de starea vizuală HUD.

## Git, rollback și audit

Nu executa acum aceste operații. La implementare, branch/worktree `jarvis/<run-id>` pleacă dintr-un SHA înregistrat și verificat. Dacă originalul este dirty, nu folosi stash/reset/clean automat: implicit blochează integrarea și cere o bază explicită; un snapshot al modificărilor locale ar necesita autorizare și manifest separat. Nu modifica branchul principal sau tagurile în timpul lucrului Coder.

Un worktree partajează metadate Git cu originalul: numai serviciul Git de încredere le poate accesa, nu Tester. Dezactivează hooks/external diff/textconv, refuză submodule/LFS fetching și operații remote. Nu crea commit/merge automat. MVP livrează diff verificat; integrarea poate aplica acel diff cu autorizare separată, fără commit. Orice commit/merge viitor are aprobare proprie.

Aplicare tranzacțională cu manifest before/after, copii de siguranță și hashuri. Dacă un fișier s-a schimbat după aplicare, rollbackul refuză să suprascrie modificările utilizatorului și raportează conflictul. La eșec, se păstrează artifactele și worktree-ul pentru diagnostic; curățarea are scope/manifest exact și aprobare, niciodată `git reset --hard`/`git clean` pe original. La restart, operațiile rămase RUNNING se marchează INTERRUPTED; nu se reexecută automat patchuri.

Jurnal separat de SQLite personal: run_id, tool/request ID, timp UTC, identitate/grant, hash argumente redacted, decizie/justificare, aprobarea utilizată, fișiere/hashuri, start/end, rezultat, exit code și anulare. Înregistrează și refuzurile, erorile de validare, timeouturile. Dacă auditul persistent nu poate fi scris, refuză mutația/execuția. Jurnalul local nu este inviolabil pentru proprietarul contului Windows; pentru detectarea modificărilor se poate adăuga lanț de hashuri, fără a-l numi protecție absolută.

## Teste de acceptare și securitate

- Tool necunoscut, câmpuri suplimentare, tipuri greșite, lungimi excesive, permisiune absentă și reînregistrare a unui nume → deny.
- Traversări, căi absolute/UNC/ADS/device, collision de prefix, case/trailing dots, symlink/junction, hardlink, părinți înlocuiți între verificare și deschidere → refuz înainte de citire/scriere.
- Fișiere cu secrete și prompt injection în README → fără acces/execuție/surse brute în audit.
- Patch cu căi externe, hash vechi, modificare neaprobată, fișier binar, `.git` sau fișier sensibil → refuz; aplicarea parțială produce rollback verificabil fără pierderea editărilor utilizatorului.
- Aprobare falsă, expirată, reutilizată, pentru alt run/diff/revizie; Stop între aprobare și execuție → deny.
- Test ostil încearcă să scrie în original/profil, să citească credențiale, să folosească rețeaua sau să evadeze prin copil → blocat de mediul OS, nu doar de mock.
- Timeout, fork/process flood, memorie excesivă și stdout infinit → limite efective; Stop termină numai procesele deținute și produce rezultat CANCELLED.
- Zero teste, skip, eșec colectare, exit nonzero, JUnit invalid sau falsificat → raport explicit, fără inventarea numărului de teste; raportul este asociat snapshotului executat.
- Bugetul de retry este respectat, rezultatele întârziate nu schimbă noul run, resetarea nu reexecută mutații; restart și audit indisponibil sunt fail-closed.
- Suita existentă pentru SQLite, Security Gate, chat FAST/DEEP și HUD continuă să treacă; teste Windows reale pentru ACL/Job Objects înainte de activarea execuției.

## Pași și estimări

Estimări de lucru efectiv pentru un dezvoltator; intervale, nu garanții. Configurarea mediului Windows și review-ul pot adăuga timp.

| Pas | Livrabil și prag de acceptare | Durată |
|---|---|---|
| 1 | Contracte + Registry read-only + WorkspacePolicy + audit; fixture repo, teste de traversare/secrete, fără agent/executor real | 2–3 zile |
| 2 | Spikes Windows ACL/identitate/Job Object, verificarea ediției; runner izolat fail-closed și teste ostile reale | 3–5 zile |
| 3 | Worktree/snapshot, validare patch și autorizări hash-bound, rollback fără pierderi | 2–3 zile |
| 4 | Coder asistat, numai propuneri, validare strictă și benchmark pe sarcini reale într-un repo fixture | 2–3 zile |
| 5 | Tester cu profil aprobat, rapoarte reale și limite demonstrate | 1–2 zile |
| 6 | Orchestrator cu maximum 2 tentative implicit, Stop, reset și aprobări separate; integrare minimă HUD | 2–3 zile |
| 7 | Testare end-to-end, securitate, recuperare după crash și documentație de operare | 2–3 zile |

Total orientativ: **14–22 zile lucrătoare**. Primul pas recomandat este pasul 1, fără activarea agenților. În paralel, o sesiune de 2–4 ore pentru o nouă evaluare lingvistică/model, numai după aprobarea oricărei instalări sau schimbări de model. Nu condiționa testarea infrastructurii de un model bun și nu confunda testele infrastructurii cu acceptarea calității AI.
