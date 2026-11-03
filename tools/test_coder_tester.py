"""Demonstratie read-only: Coder -> JARVIS -> Tester."""

import os
from pathlib import Path

from jarvis_hybrid.bridges.opencode import OpenCodeBridge


CODER_SESSION = "ses_e812bd7d8ffeTtNDxmlO1jZL56"
TESTER_SESSION = "ses_e81262d1bffeEwok9zPQHmI07P"


def extract_text(response):
    return "\n".join(
        part.get("text", "")
        for part in response.get("parts", [])
        if part.get("type") == "text"
    ).strip()


def _reject_tool_parts(response):
    parts = response.get("parts", []) if isinstance(response, dict) else []
    if any(isinstance(part, dict) and part.get("type") == "tool" for part in parts):
        raise RuntimeError(
            "Raspunsul contine executie de instrument nepermisa."
        )


def main():
    bridge = OpenCodeBridge(
        password=os.environ["OPENCODE_TEST_PASSWORD"],
        workspace=Path.home() / "Desktop" / "OpenCode_Test",
    )

    if not bridge.health().get("healthy"):
        raise RuntimeError("OpenCode nu este disponibil.")

    bridge.verify_workspace()

    coder_prompt = (
        "Esti agentul Coder. Scrie doar cod Python pentru "
        "o functie numita is_even(n), care returneaza True "
        "daca numarul este par si False daca este impar. "
        "Nu folosi instrumente si nu modifica fisiere."
    )

    print("=== CODER ===", flush=True)

    coder_response = bridge.send_readonly_message(
        CODER_SESSION,
        coder_prompt,
    )
    _reject_tool_parts(coder_response)

    code = extract_text(coder_response)

    if not code:
        raise RuntimeError("Coder nu a returnat text.")

    print(code, flush=True)

    tester_prompt = (
        "Esti agentul Tester. Analizeaza codul de mai jos. "
        "Verifica logic cazurile pozitive, negative si zero. "
        "Explica eventualele erori si propune teste unitare. "
        "Nu folosi instrumente, nu executa cod si nu modifica "
        "fisiere. Raspunde in romana.\n\n"
        + code
    )

    print("\n=== TESTER ===", flush=True)

    tester_response = bridge.send_readonly_message(
        TESTER_SESSION,
        tester_prompt,
    )
    _reject_tool_parts(tester_response)

    report = extract_text(tester_response)

    if not report:
        raise RuntimeError("Tester nu a returnat raport.")

    print(report, flush=True)
    print("\n=== ORCHESTRARE FINALIZATA ===", flush=True)


def recover_reports():
    """Afiseaza rapoartele existente, fara a trimite mesaje."""
    bridge = OpenCodeBridge(
        password=os.environ["OPENCODE_TEST_PASSWORD"],
        workspace=Path.home() / "Desktop" / "OpenCode_Test",
    )

    bridge.verify_workspace()

    for role, session_id in (
        ("CODER", CODER_SESSION),
        ("TESTER", TESTER_SESSION),
    ):
        messages = bridge.get_session_messages(session_id)

        reports = []
        for message in messages:
            info = message.get("info", {})
            if info.get("role") != "assistant":
                continue

            text = extract_text(message)
            if text:
                reports.append(text)

        print(f"=== ULTIMUL RAPORT {role} ===", flush=True)

        if reports:
            print(reports[-1], flush=True)
        else:
            print("Nu exista raspuns text.", flush=True)

    print("\n=== RECUPERARE FINALIZATA ===", flush=True)


if __name__ == "__main__":
    import sys

    if "--recover" in sys.argv[1:]:
        recover_reports()
    elif not sys.argv[1:]:
        main()
    else:
        raise SystemExit("Argument invalid. Foloseste --recover.")


def run_tracked_task(bridge, description, coder_session, tester_session, store=None):
    """Coordoneaza Coder si Tester si urmareste starea sarcinii."""
    from jarvis_hybrid.core.agent_tasks import AgentTask, AgentTaskError

    task = AgentTask(description=description)
    if store is not None:
        store.save(task)

    print(f"TASK ID: {task.task_id}", flush=True)
    print(f"STATUS: {task.status.value}", flush=True)

    try:
        task.start_coding(coder_session)
        if store is not None:
            store.save(task)

        coder_response = bridge.send_readonly_message(
            coder_session,
            (
                f"Task ID: {task.task_id}\n"
                "Esti agentul Coder. "
                "Raspunde doar cu cod Python. "
                "Nu folosi instrumente si nu modifica fisiere.\n\n"
                f"Cerinta: {description}"
            ),
        )
        _reject_tool_parts(coder_response)

        code = extract_text(coder_response)

        if not code:
            raise RuntimeError("Coder nu a generat cod.")

        task.start_testing(code, tester_session)
        if store is not None:
            store.save(task)

        tester_response = bridge.send_readonly_message(
            tester_session,
            (
                f"Task ID: {task.task_id}\n"
                "Esti agentul Tester. Analizeaza codul primit. "
                "Verifica logic rezultatele si propune teste unitare. "
                "Nu executa cod si nu modifica fisiere.\n\n"
                f"COD:\n{code}"
            ),
        )
        _reject_tool_parts(tester_response)

        report = extract_text(tester_response)

        if not report:
            raise RuntimeError("Tester nu a generat raport.")

        task.complete(report)
        if store is not None:
            store.save(task)

    except Exception as exc:
        if task.status.value != "completed":
            task.fail()

        storage_error = None

        if store is not None:
            try:
                store.save(task, error_message=str(exc))
            except Exception as save_exc:
                storage_error = save_exc

        error = AgentTaskError(
            f"Task {task.task_id} esuat: {type(exc).__name__}",
            task,
        )

        if storage_error is not None:
            error.storage_error = storage_error
        else:
            error.storage_error = None

        raise error from exc

    print(f"STATUS FINAL: {task.status.value}", flush=True)
    return task


def reserve_agent_operation(store, task_id, role, session_id):
    """Rezerva o operatie inainte de trimiterea catre OpenCode."""
    import sqlite3

    try:
        operation_id = store.reserve(
            task_id=task_id,
            role=role,
            session_id=session_id,
        )
    except sqlite3.IntegrityError as exc:
        raise RuntimeError(
            f"Operatia {role} pentru task-ul {task_id} exista deja. "
            "Nu retrimitem cererea catre OpenCode."
        ) from exc

    operation = store.get(operation_id)

    if operation is None or operation["status"] != "reserved":
        raise RuntimeError("Rezervarea operatiei nu a fost confirmata.")

    return operation_id


def prepare_agent_dispatch(store, operation_id):
    """Inregistreaza intentia de trimitere inainte de apelul HTTP."""
    if not isinstance(operation_id, str) or not operation_id.strip():
        raise ValueError("Operation ID invalid.")

    operation = store.get(operation_id)

    if operation is None:
        raise RuntimeError("Operatia nu exista.")

    if operation["status"] != "reserved":
        raise RuntimeError(
            "Operatia nu este rezervata. Nu retrimitem cererea."
        )

    if not store.mark_dispatching(operation_id):
        raise RuntimeError(
            "Tranzitia dispatching nu a fost confirmata."
        )

    return operation_id


def mark_agent_operation_unknown(store, operation_id):
    """Marcheaza o operatie incerta, fara retransmitere."""
    if not isinstance(operation_id, str) or not operation_id.strip():
        raise ValueError("Operation ID invalid.")

    operation = store.get(operation_id)

    if operation is None:
        raise RuntimeError("Operatia nu exista.")

    if operation["status"] == "unknown":
        return operation

    if operation["status"] != "dispatching":
        raise RuntimeError(
            "Doar operatiile dispatching pot deveni unknown."
        )

    if not store.mark_unknown(operation_id):
        raise RuntimeError(
            "Tranzitia unknown nu a fost confirmata."
        )

    updated = store.get(operation_id)

    if updated is None or updated["status"] != "unknown":
        raise RuntimeError(
            "Starea unknown nu a fost confirmata dupa salvare."
        )

    return updated


def inspect_agent_operation_history(bridge, session_id, operation_id):
    """Cauta o operatie in istoricul OpenCode, fara retransmitere."""
    import re

    if not isinstance(operation_id, str) or not re.fullmatch(
        r"[a-f0-9]{32}", operation_id
    ):
        raise ValueError("Operation ID invalid.")

    messages = bridge.get_session_messages(session_id)

    matches = []

    for message in messages:
        info = message.get("info", {})
        role = info.get("role")
        text = extract_text(message)

        # Evitam potrivirile partiale cu alte identificatoare.
        if re.search(
            rf"(?<![a-fA-F0-9]){re.escape(operation_id)}(?![a-fA-F0-9])",
            text,
            flags=re.IGNORECASE,
        ):
            matches.append({
                "role": role,
                "text": text,
                "message_id": info.get("id"),
            })

    return {
        "operation_id": operation_id,
        "session_id": session_id,
        "found": bool(matches),
        "matches": matches,
    }


def correlate_agent_response(messages, user_message_id):
    """Coreleaza un raspuns assistant cu mesajul user parinte."""
    if not isinstance(user_message_id, str) or not user_message_id.strip():
        raise ValueError("User message ID invalid.")

    user_messages = [
        message
        for message in messages
        if message.get("info", {}).get("role") == "user"
        and message.get("info", {}).get("id") == user_message_id
    ]

    if len(user_messages) != 1:
        return {
            "found": False,
            "completed": False,
            "reason": "user_message_missing_or_ambiguous",
        }

    responses = [
        message
        for message in messages
        if message.get("info", {}).get("role") == "assistant"
        and message.get("info", {}).get("parentID") == user_message_id
    ]

    if len(responses) != 1:
        return {
            "found": False,
            "completed": False,
            "reason": "assistant_missing_or_ambiguous",
        }

    response = responses[0]
    info = response.get("info", {})
    text = extract_text(response)

    completed = info.get("finish") == "stop" and bool(text)

    return {
        "found": True,
        "completed": completed,
        "user_message_id": user_message_id,
        "assistant_message_id": info.get("id"),
        "text": text,
        "reason": "completed" if completed else "incomplete",
    }


def verify_agent_operation_response(bridge, store, operation_id):
    """Verifica metadatele OpenCode fara a modifica SQLite."""
    import re

    if not isinstance(operation_id, str) or not re.fullmatch(
        r"[a-f0-9]{32}", operation_id
    ):
        raise ValueError("Operation ID invalid.")

    operation = store.get(operation_id)

    if operation is None:
        raise RuntimeError("Operatia nu exista.")

    if operation["status"] not in ("dispatching", "unknown"):
        raise RuntimeError("Starea operatiei nu permite verificarea.")

    session_id = operation["session_id"]
    user_id = operation["user_message_id"]

    if not isinstance(session_id, str) or not re.fullmatch(
        r"ses_[A-Za-z0-9]+", session_id
    ):
        raise RuntimeError("Session ID invalid.")

    if not isinstance(user_id, str) or not re.fullmatch(
        r"msg_[A-Za-z0-9]+", user_id
    ):
        raise RuntimeError("User message ID lipseste sau este invalid.")

    messages = bridge.get_session_messages(session_id)

    if not isinstance(messages, list):
        raise RuntimeError("Istoricul OpenCode este invalid.")

    relevant = [
        msg for msg in messages
        if isinstance(msg, dict)
        and isinstance(msg.get("info"), dict)
        and (
            msg["info"].get("id") == user_id
            or msg["info"].get("parentID") == user_id
        )
    ]

    if any(
        msg["info"].get("sessionID") != session_id
        for msg in relevant
    ):
        raise RuntimeError("Session ID nu corespunde.")

    for msg in relevant:
        if msg["info"].get("role") == "assistant":
            _reject_tool_parts(msg)

    result = correlate_agent_response(messages, user_id)

    if not result["found"] or not result["completed"]:
        raise RuntimeError(
            f"Raspuns neconfirmat: {result['reason']}"
        )

    assistant_id = result.get("assistant_message_id")

    if not isinstance(assistant_id, str) or not re.fullmatch(
        r"msg_[A-Za-z0-9]+", assistant_id
    ):
        raise RuntimeError("Assistant message ID invalid.")

    saved_assistant_id = operation["assistant_message_id"]

    if (
        saved_assistant_id is not None
        and saved_assistant_id != assistant_id
    ):
        raise RuntimeError("Assistant message ID nu corespunde.")

    return {
        "operation_id": operation_id,
        "session_id": session_id,
        "user_message_id": user_id,
        "assistant_message_id": assistant_id,
        "verified": True,
        "execution_performed": False,
        "verification_mode": "ai_static_review_only",
        "text": result["text"],
    }


def complete_verified_agent_operation(
    bridge, store, operation_id
):
    """Verifica OpenCode si finalizeaza atomic operatia."""
    result = verify_agent_operation_response(
        bridge, store, operation_id
    )

    if not result.get("verified"):
        raise RuntimeError("Verificarea OpenCode a esuat.")

    if not store.mark_completed_verified(
        result["operation_id"],
        result["session_id"],
        result["user_message_id"],
        result["assistant_message_id"],
    ):
        raise RuntimeError(
            "Finalizarea atomica a fost respinsa."
        )

    return {
        **result,
        "status": "completed",
    }


def reconcile_agent_operation_to_task(
    bridge,
    operation_store,
    task_store,
    operation_id,
    tester_session=None,
):
    """Reconciliaza o operatie recuperata cu AgentTaskStore fara retransmitere.

    Separa explicit generarea unui raspuns AI static de executia verificata
    a testelor (tests_executed ramane intotdeauna False).
    """
    from datetime import datetime
    from jarvis_hybrid.core.agent_tasks import AgentTask, AgentTaskStatus

    operation = operation_store.get(operation_id)
    if operation is None:
        raise RuntimeError("Operatia nu exista.")

    task_record = task_store.get(operation["task_id"])
    if task_record is None:
        raise RuntimeError("Sarcina asociata nu exista.")

    completed = complete_verified_agent_operation(
        bridge, operation_store, operation_id
    )
    text = completed["text"]
    role = operation["agent_role"]

    created_at_raw = task_record.get("created_at")
    created_at = (
        datetime.fromisoformat(created_at_raw)
        if isinstance(created_at_raw, str) and created_at_raw
        else None
    )

    task_kwargs = {
        "description": task_record["description"],
        "task_id": task_record["task_id"],
        "status": AgentTaskStatus(task_record["status"]),
        "coder_session": task_record.get("coder_session"),
        "tester_session": task_record.get("tester_session"),
        "coder_result": task_record.get("coder_result"),
        "tester_report": task_record.get("tester_report"),
    }
    if created_at is not None:
        task_kwargs["created_at"] = created_at

    task = AgentTask(**task_kwargs)

    if role == "coder":
        if task.status == AgentTaskStatus.CREATED:
            task.start_coding(operation["session_id"])
        elif task.status != AgentTaskStatus.CODING:
            raise RuntimeError(
                "Starea sarcinii nu permite reconcilierea Coder."
            )
        next_tester_session = tester_session or task.tester_session
        if next_tester_session:
            task.start_testing(text, next_tester_session)
        else:
            task.coder_result = text
        task_store.save(task)
    elif role == "tester":
        if task.status != AgentTaskStatus.TESTING:
            raise RuntimeError(
                "Starea sarcinii nu permite reconcilierea Tester."
            )
        task.complete(text)
        task_store.save(task)
    else:
        raise RuntimeError("Rol de operatie necunoscut.")

    return {
        "operation_id": operation_id,
        "task_id": task.task_id,
        "agent_role": role,
        "status": "completed",
        "task_status": task.status.value,
        "tests_executed": False,
        "verification_mode": "ai_static_review_only",
        "safe_to_resend": False,
    }


def diagnose_agent_operation(store, operation_id):
    """Clasifica o operatie fara a o retransmite sau modifica."""
    operation = store.get(operation_id)

    if operation is None:
        return {
            "state": "missing",
            "safe_to_resend": False,
            "action": "investigate",
        }

    status = operation["status"]
    user_id = operation["user_message_id"]

    if status == "completed":
        return {
            "state": "completed",
            "safe_to_resend": False,
            "action": "none",
        }

    if status == "reserved":
        return {
            "state": "reserved",
            "safe_to_resend": False,
            "action": "inspect_before_dispatch",
        }

    if status in ("dispatching", "unknown") and not user_id:
        return {
            "state": "unresolved_dispatch",
            "safe_to_resend": False,
            "action": "manual_reconciliation",
        }

    if status in ("dispatching", "unknown") and user_id:
        return {
            "state": "recoverable",
            "safe_to_resend": False,
            "action": "inspect_opencode_history",
        }

    return {
        "state": "invalid",
        "safe_to_resend": False,
        "action": "investigate",
    }


def build_agent_operations_report(operations):
    """Construieste un raport read-only pentru operatiile agentilor."""
    categories = {
        "completed": [],
        "recoverable": [],
        "manual_reconciliation": [],
        "reserved": [],
        "investigate": [],
    }

    for operation in operations:
        status = operation["status"]
        user_id = operation["user_message_id"]

        if status == "completed":
            category = "completed"
        elif status == "reserved":
            category = "reserved"
        elif status in ("dispatching", "unknown"):
            category = (
                "recoverable"
                if user_id
                else "manual_reconciliation"
            )
        else:
            category = "investigate"

        categories[category].append({
            "operation_id": operation["operation_id"],
            "task_id": operation["task_id"],
            "agent_role": operation["agent_role"],
            "session_id": operation["session_id"],
            "status": status,
            "safe_to_resend": False,
        })

    return {
        "total": sum(len(items) for items in categories.values()),
        "counts": {
            category: len(items)
            for category, items in categories.items()
        },
        "categories": categories,
    }


def build_stored_agent_operations_report(store, limit=500):
    """Raport read-only al operatiilor salvate in SQLite."""
    operations = store.list_operations(limit=limit)
    report = build_agent_operations_report(operations)

    return {
        **report,
        "limit": limit,
        "truncated": len(operations) == limit,
        "source": "sqlite",
    }
