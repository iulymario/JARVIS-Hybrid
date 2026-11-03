from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests

from jarvis_hybrid.bridges.opencode import (
    OpenCodeBridge,
    OpenCodeBridgeError,
)


@pytest.fixture
def bridge(tmp_path):
    return OpenCodeBridge(
        password="test-password",
        workspace=tmp_path,
    )


def mock_response(data, status=200):
    response = Mock()
    response.json.return_value = data
    response.raise_for_status.return_value = None

    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(
            f"HTTP {status}"
        )

    return response


def test_health(bridge):
    with patch("jarvis_hybrid.bridges.opencode.requests.get") as get:
        get.return_value = mock_response({
            "healthy": True,
            "version": "1.19.4",
        })

        assert bridge.health()["healthy"] is True


def test_reject_empty_password(tmp_path):
    with pytest.raises(ValueError):
        OpenCodeBridge(password="", workspace=tmp_path)


def test_reject_remote_server(tmp_path):
    with pytest.raises(ValueError):
        OpenCodeBridge(
            password="test",
            workspace=tmp_path,
            base_url="http://192.168.1.10:4101",
        )


def test_reject_invalid_timeout(tmp_path):
    with pytest.raises(ValueError):
        OpenCodeBridge(
            password="test",
            workspace=tmp_path,
            timeout=0,
        )


def test_workspace_matches(bridge):
    with patch("jarvis_hybrid.bridges.opencode.requests.get") as get:
        get.return_value = mock_response({
            "directory": str(bridge.workspace),
        })

        assert bridge.verify_workspace() is True


def test_workspace_mismatch(bridge, tmp_path):
    other = tmp_path / "other"
    other.mkdir()

    with patch("jarvis_hybrid.bridges.opencode.requests.get") as get:
        get.return_value = mock_response({
            "directory": str(other),
        })

        with pytest.raises(OpenCodeBridgeError):
            bridge.verify_workspace()


def test_connection_timeout(bridge):
    with patch("jarvis_hybrid.bridges.opencode.requests.get") as get:
        get.side_effect = requests.Timeout()

        with pytest.raises(OpenCodeBridgeError):
            bridge.health()


def test_authentication_failure(bridge):
    with patch("jarvis_hybrid.bridges.opencode.requests.get") as get:
        get.return_value = mock_response({}, status=401)

        with pytest.raises(OpenCodeBridgeError):
            bridge.health()


def test_agents(bridge):
    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch.object(bridge, "_get", return_value=[
            {"name": "build", "mode": "primary"},
        ]):
            assert bridge.agents()[0]["name"] == "build"


def test_sessions(bridge):
    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch.object(bridge, "_get", return_value=[]):
            assert bridge.sessions() == []


def test_reject_invalid_health_response(bridge):
    with patch.object(bridge, "_get", return_value=[]):
        with pytest.raises(OpenCodeBridgeError):
            bridge.health()


def test_pending_permissions_empty(bridge):
    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch.object(bridge, "_get", return_value=[]):
            assert bridge.pending_permissions() == []


def test_pending_permissions_with_request(bridge):
    request = {
        "id": "permission-test",
        "sessionID": "session-test",
        "permission": "edit",
    }

    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch.object(bridge, "_get", return_value=[request]):
            assert bridge.pending_permissions() == [request]


def test_pending_permissions_invalid_response(bridge):
    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch.object(bridge, "_get", return_value={}):
            with pytest.raises(OpenCodeBridgeError):
                bridge.pending_permissions()


def test_pending_permissions_reject_wrong_workspace(bridge):
    with patch.object(
        bridge,
        "verify_workspace",
        side_effect=OpenCodeBridgeError("Workspace invalid"),
    ):
        with patch.object(bridge, "_get") as get:
            with pytest.raises(OpenCodeBridgeError):
                bridge.pending_permissions()

            get.assert_not_called()


def test_create_session_success(bridge):
    session = {"id": "ses_test123", "title": "Coder Test"}

    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch("jarvis_hybrid.bridges.opencode.requests.post") as post:
            post.return_value = mock_response(session)

            result = bridge.create_session("Coder Test")

            assert result == session
            assert post.call_args.kwargs["json"] == {
                "title": "Coder Test"
            }


def test_create_session_reject_empty_title(bridge):
    with pytest.raises(ValueError):
        bridge.create_session("  ")


def test_create_session_reject_wrong_workspace(bridge):
    with patch.object(
        bridge,
        "verify_workspace",
        side_effect=OpenCodeBridgeError("Workspace invalid"),
    ):
        with patch("jarvis_hybrid.bridges.opencode.requests.post") as post:
            with pytest.raises(OpenCodeBridgeError):
                bridge.create_session("Coder Test")

            post.assert_not_called()


def test_create_session_http_failure(bridge):
    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch("jarvis_hybrid.bridges.opencode.requests.post") as post:
            post.side_effect = requests.ConnectionError()

            with pytest.raises(OpenCodeBridgeError):
                bridge.create_session("Coder Test")


def test_create_session_invalid_response(bridge):
    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch("jarvis_hybrid.bridges.opencode.requests.post") as post:
            post.return_value = mock_response({"title": "No ID"})

            with pytest.raises(OpenCodeBridgeError):
                bridge.create_session("Coder Test")


def test_send_readonly_message_success(bridge):
    result = {
        "info": {"id": "msg_test"},
        "parts": [{"type": "text", "text": "Salut din OpenCode"}],
    }

    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch("jarvis_hybrid.bridges.opencode.requests.post") as post:
            post.return_value = mock_response(result)

            response = bridge.send_readonly_message(
                "ses_abc123",
                "Salut!",
            )

            assert response == result

            kwargs = post.call_args.kwargs
            assert kwargs["json"]["agent"] == "build"
            assert kwargs["json"]["tools"] == {"*": False}
            assert kwargs["allow_redirects"] is False


def test_send_readonly_message_empty(bridge):
    with pytest.raises(ValueError):
        bridge.send_readonly_message("ses_abc123", "  ")


def test_send_readonly_message_invalid_session(bridge):
    with pytest.raises(ValueError):
        bridge.send_readonly_message("../invalid", "Salut")


def test_send_readonly_message_wrong_workspace(bridge):
    with patch.object(
        bridge,
        "verify_workspace",
        side_effect=OpenCodeBridgeError("Workspace invalid"),
    ):
        with patch("jarvis_hybrid.bridges.opencode.requests.post") as post:
            with pytest.raises(OpenCodeBridgeError):
                bridge.send_readonly_message("ses_abc123", "Salut")

            post.assert_not_called()


def test_send_readonly_message_connection_failure(bridge):
    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch("jarvis_hybrid.bridges.opencode.requests.post") as post:
            post.side_effect = requests.ConnectionError()

            with pytest.raises(OpenCodeBridgeError):
                bridge.send_readonly_message("ses_abc123", "Salut")


def test_get_session_messages_success(bridge):
    messages = [
        {
            "info": {"role": "assistant"},
            "parts": [{"type": "text", "text": "Raport Tester"}],
        }
    ]

    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch.object(bridge, "_get", return_value=messages) as get:
            result = bridge.get_session_messages("ses_test123")

            assert result == messages
            get.assert_called_once_with(
                "/session/ses_test123/message",
                params={"directory": str(bridge.workspace)},
            )


def test_get_session_messages_invalid_id(bridge):
    with patch.object(bridge, "_get") as get:
        with pytest.raises(ValueError):
            bridge.get_session_messages("../invalid")

        get.assert_not_called()


def test_get_session_messages_wrong_workspace(bridge):
    with patch.object(
        bridge,
        "verify_workspace",
        side_effect=OpenCodeBridgeError("Workspace invalid"),
    ):
        with patch.object(bridge, "_get") as get:
            with pytest.raises(OpenCodeBridgeError):
                bridge.get_session_messages("ses_test123")

            get.assert_not_called()


def test_get_session_messages_invalid_response(bridge):
    with patch.object(bridge, "verify_workspace", return_value=True):
        with patch.object(bridge, "_get", return_value={}):
            with pytest.raises(OpenCodeBridgeError):
                bridge.get_session_messages("ses_test123")


def test_bridge_disables_trust_env_and_rejects_reparse_workspace(tmp_path, monkeypatch):
    bridge_instance = OpenCodeBridge(password="test-password", workspace=tmp_path)
    assert bridge_instance.session.trust_env is False

    monkeypatch.setattr(
        "jarvis_hybrid.bridges.opencode.reject_link_chain",
        lambda p, msg="": (_ for _ in ()).throw(PermissionError("Reparse point refuzat.")),
    )
    with pytest.raises(PermissionError, match="Reparse point"):
        OpenCodeBridge(password="test-password", workspace=tmp_path)
