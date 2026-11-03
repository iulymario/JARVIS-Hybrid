"""Loopback HTTP mock, never an Ollama/OpenCode dependency."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import pytest
import requests

from jarvis_hybrid.bridges import opencode_safe as mod
from jarvis_hybrid.core.cancellation import CancellationToken, CancelledError
from jarvis_hybrid.security.gate import SecurityGate


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "DEMO_WORKSPACE", tmp_path)
    calls = []
    state = {"health": {"healthy": True, "version": "1.19.4"}, "complete": True}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self): self.respond()
        def do_POST(self): self.respond()
        def respond(self):
            path=self.path.split('?')[0]
            body=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))) or b'null')
            calls.append((self.command,path,body))
            code=200
            if path=='/global/health': data=state['health']
            elif path=='/path': data={'directory':str(state.get('workspace',tmp_path))}
            elif path=='/session' and self.command=='POST':
                data={'id':'ses_owned','directory':str(tmp_path)}
            elif path=='/session/ses_owned': data={'id':'ses_owned','directory':str(state.get('owner',tmp_path))}
            elif path=='/experimental/tool/ids': data=['read','edit','bash','task','custom_tool']
            elif path.endswith('/prompt_async'):
                state['message']=body['messageID']; code=204; data=None
                if state.get('stop'): state['stop']()
            elif path.endswith('/abort'): data=state.get('abort_result', True)
            elif path=='/session/status': data={}
            elif path.endswith('/message'):
                info={'role':'assistant','parentID':state['message'],'time':{'completed':1}}
                if state.get('model_error'): info['error']={'name':'error'}
                data=[{'info':info,'parts':[{'type':'text','text':'JARVIS_OPEN_CODE_OK'}]}] if state['complete'] else []
            else: code=404; data={}
            if state.get('redirect'): code=302
            self.send_response(code); self.send_header('Content-Type','application/json'); self.end_headers()
            if code!=204: self.wfile.write(json.dumps(data).encode())
    http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=http.serve_forever,daemon=True); thread.start()
    bridge=mod.SafeOpenCode('test-secret',SecurityGate(),tmp_path/'audit.jsonl',workspace=tmp_path,task_timeout=.05)
    original=bridge.http.request
    bridge.http.request=lambda method,url,**kw: original(method,url.replace('http://127.0.0.1:4101',f'http://127.0.0.1:{http.server_port}'),**kw)
    yield bridge, calls, state
    bridge.http.close(); http.shutdown(); http.server_close(); thread.join()


def test_trial_and_session(server):
    b,c,s=server
    assert b.probe(CancellationToken(),lambda a: True)['status']=='COMPLETED'
    assert b.status(CancellationToken())['server_status']=={'type':'idle'}
    create=next(x[2] for x in c if x[1]=='/session' and x[0]=='POST')
    assert create['permission']==[{'permission':'*','pattern':'*','action':'deny'}]
    payload=next(x[2] for x in c if x[1].endswith('prompt_async'))
    assert payload['tools']==dict.fromkeys(['read','edit','bash','task','custom_tool'],False)
    assert payload['model']=={'providerID':'ollama','modelID':'jarvis-coder-test'}
    assert 'test-secret' not in b.audit_path.read_text()
    assert 'JARVIS_OPEN_CODE_OK' not in b.audit_path.read_text()


@pytest.mark.parametrize('answer',[None,False,'yes',1])
def test_no_explicit_approval(server,answer):
    b,c,s=server
    with pytest.raises(PermissionError): b.probe(CancellationToken(),None if answer is None else lambda a:answer)
    assert not c


@pytest.mark.parametrize('capability',['edit','bash','unknown'])
def test_separate_denied_capabilities(server,capability):
    b,c,s=server
    with pytest.raises(PermissionError): b.probe(CancellationToken(),lambda a:True,capability)
    assert not c


def test_stop_during_approval(server):
    b,c,s=server
    def yes(action): b.gate.stop(); return True
    with pytest.raises(PermissionError): b.probe(CancellationToken(),yes)
    assert not c


def test_cancel_aborts_owned_session(server):
    b,c,s=server; token=CancellationToken(); s['stop']=token.cancel
    with pytest.raises(CancelledError): b.probe(token,lambda a:True)
    assert any(x[1]=='/session/ses_owned/abort' for x in c)
    assert b.state['status']=='CANCELLED'


def test_timeout_aborts(server):
    b,c,s=server; s['complete']=False
    with pytest.raises(TimeoutError): b.probe(CancellationToken(),lambda a:True)
    assert b.state['status']=='TIMED OUT'
    assert any(x[1].endswith('/abort') for x in c)


def test_wrong_workspace(server):
    b,c,s=server; s['workspace']=b.workspace/'elsewhere'
    with pytest.raises(mod.BridgeError): b.connect(CancellationToken())
    assert not any(x[0]=='POST' for x in c)


def test_wrong_session_owner(server):
    b,c,s=server; s['owner']=b.workspace/'elsewhere'
    with pytest.raises(mod.BridgeError): b.probe(CancellationToken(),lambda a:True)
    assert not any(x[1].endswith('/prompt_async') or x[1].endswith('/abort') for x in c)


@pytest.mark.parametrize('health',[{},[],{'healthy':False,'version':'1.19.4'},{'healthy':True,'version':'other'}])
def test_health_fail_closed(server,health):
    b,c,s=server; s['health']=health
    with pytest.raises(mod.BridgeError): b.connect(CancellationToken())


def test_redirect_rejected(server):
    b,c,s=server; s['redirect']=True
    with pytest.raises(mod.BridgeError): b.connect(CancellationToken())
    assert len(c)==1


def test_audit_unavailable_blocks_dispatch(server):
    b,c,s=server; b.audit_path=b.workspace/'missing'/'audit'
    with pytest.raises(OSError): b.probe(CancellationToken(),lambda a:True)
    assert not c


def test_model_error_not_success(server):
    b,c,s=server; s['model_error']=True
    with pytest.raises(mod.BridgeError): b.probe(CancellationToken(),lambda a:True)
    assert b.state['status']=='ERROR'


def test_http_timeout_redacted(server):
    b,c,s=server
    b.http.request=lambda *a,**kw: (_ for _ in ()).throw(requests.Timeout('test-secret'))
    with pytest.raises(mod.BridgeError,match='Timeout') as err: b.connect(CancellationToken())
    assert 'test-secret' not in str(err.value)


def test_allowlist_and_bad_timeout(tmp_path):
    with pytest.raises(PermissionError): mod.SafeOpenCode('p',SecurityGate(),tmp_path/'a',workspace=tmp_path)
    for value in [0,-1,float('inf'),float('nan')]:
        with pytest.raises(ValueError): mod.SafeOpenCode('p',SecurityGate(),tmp_path/'a',timeout=value)


def test_probe_rejects_mismatched_message_session_id(server):
    b, c, s = server
    orig_request = b._request

    def patched_request(method, endpoint, payload=None):
        res = orig_request(method, endpoint, payload)
        if endpoint.endswith("/message") and isinstance(res, list) and res:
            res[0]["info"]["sessionID"] = "ses_foreign"
        return res

    b._request = patched_request
    with pytest.raises(mod.BridgeError, match="Session ID"):
        b.probe(CancellationToken(), lambda a: True)


def test_operations_publishes_cancelled_opencode_state_after_emergency_stop():
    from jarvis_hybrid.ui.operations import Operations

    gate = SecurityGate()
    ops = Operations(gate)
    progressed = []
    ops.progress.connect(progressed.append)

    def task(token, confirm):
        token.publish({"opencode": {"status": "RUNNING", "session_id": "ses_1"}})
        ops.stop()
        # Dupa Emergency Stop, fragmentele AI sunt blocate, dar starea finala
        # CANCELLED / ABORT UNCONFIRMED a sesiunii OpenCode este transmisa UI-ului.
        token.publish({"kind": "delta", "field": "content", "text": "secret"})
        token.publish({"opencode": {"status": "CANCELLED", "session_id": "ses_1", "abort": "UNCONFIRMED"}})
        return "done"

    assert ops.start("opencode", task)
    ops.worker.join(timeout=2)
    ops.poll()

    assert not any(item.get("kind") == "delta" for item in progressed)
    assert any(
        item.get("opencode", {}).get("status") == "CANCELLED"
        and item.get("opencode", {}).get("abort") == "UNCONFIRMED"
        for item in progressed
    )
