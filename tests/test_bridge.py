"""End-to-end: run the real bridge process against the fake Edits server, speak MCP over stdio."""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from fake_edits import TOKEN, FakeEdits

SRC = str(Path(__file__).resolve().parents[1] / "src")

INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}},
}
INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}


class BridgeProcess:
    def __init__(self, url, token=TOKEN, extra_args=()):
        env = dict(os.environ, PYTHONPATH=SRC, EDITS_MCP_URL=url, EDITS_MCP_TOKEN_FILE="/nonexistent")
        env.pop("EDITS_MCP_TOKEN", None)
        if token:
            env["EDITS_MCP_TOKEN"] = token
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "insta_edits", "serve", *extra_args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        self.lines = []
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        for line in self.proc.stdout:
            self.lines.append(json.loads(line))

    def send(self, msg):
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def wait_for(self, predicate, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            for m in self.lines:
                if predicate(m):
                    return m
            time.sleep(0.02)
        raise AssertionError(f"no matching message; got {self.lines}")

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)
        return self.proc.stderr.read()


@pytest.mark.parametrize("sse", [False, True], ids=["json-replies", "sse-replies"])
def test_tools_list_is_normalised_and_session_is_kept(sse):
    with FakeEdits(sse_replies=sse) as edits:
        b = BridgeProcess(edits.url)
        b.send(INIT)
        init = b.wait_for(lambda m: m.get("id") == 1)
        assert init["result"]["serverInfo"]["name"] == "edits"
        b.send(INITIALIZED)
        b.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = b.wait_for(lambda m: m.get("id") == 2)
        assert "resultType" not in tools["result"]
        assert [t["name"] for t in tools["result"]["tools"]] == ["appState", "openProject", "getCapabilities"]
        b.close()
        later = [r for r in edits.received if r["msg"].get("method") != "initialize"]
        assert all(r["session"] == edits.session for r in later), "session id must be sent after initialize"
        assert all(r["protocol"] == "2025-06-18" for r in later), (
            "protocol version header must be sent after initialize"
        )


def _open_project_and_expect_list_changed(b):
    b.send(INIT)
    b.wait_for(lambda m: m.get("id") == 1)
    b.send(INITIALIZED)
    b.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    b.wait_for(lambda m: m.get("id") == 2)
    b.send({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "appState", "arguments": {}}})
    b.wait_for(lambda m: m.get("id") == 3)
    b.send(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "openProject", "arguments": {"name": "demo"}},
        }
    )
    b.wait_for(lambda m: m.get("id") == 4)
    return b.wait_for(lambda m: m.get("method") == "notifications/tools/list_changed")


def test_bridge_announces_tool_changes_edits_doesnt_send_on_this_protocol():
    with FakeEdits() as edits:  # like the real Edits: no stream, no notification
        b = BridgeProcess(edits.url)
        _open_project_and_expect_list_changed(b)
        changes = [m for m in b.lines if m.get("method") == "notifications/tools/list_changed"]
        assert len(changes) == 1, "a call that doesn't change the screen must not trigger a notification"
        b.send({"jsonrpc": "2.0", "id": 5, "method": "tools/list"})
        tools = b.wait_for(lambda m: m.get("id") == 5)
        assert "addText" in [t["name"] for t in tools["result"]["tools"]]
        internal = [r for r in edits.received if str(r["msg"].get("id", "")).startswith("insta-edits:")]
        assert internal, "the bridge checks the tool list itself"
        assert not any(str(m.get("id", "")).startswith("insta-edits:") for m in b.lines), (
            "internal replies stay internal"
        )
        b.close()


def _emphasis(rid, dry_run):
    arguments = {"id": "t1", "style": "backgroundPill", "dryRun": dry_run}
    return {
        "jsonrpc": "2.0",
        "id": rid,
        "method": "tools/call",
        "params": {"name": "setEmphasis", "arguments": arguments},
    }


def test_dry_run_passes_through_when_edits_accepts_it():
    # Edits 458 accepts dryRun and checks the call without applying it (tested 16 Dec 2026).
    with FakeEdits() as edits:
        b = BridgeProcess(edits.url)
        _open_project_and_expect_list_changed(b)
        b.send({"jsonrpc": "2.0", "id": 5, "method": "tools/list"})
        tools = {t["name"]: t for t in b.wait_for(lambda m: m.get("id") == 5)["result"]["tools"]}
        assert "dryRun" in tools["setEmphasis"]["inputSchema"]["properties"], "the schema is left as Edits sends it"
        before = len(edits.calls)
        b.send(_emphasis(6, False))
        assert not b.wait_for(lambda m: m.get("id") == 6)["result"].get("isError")
        b.send(_emphasis(7, True))
        assert '"dryRun": true' in b.wait_for(lambda m: m.get("id") == 7)["result"]["content"][0]["text"]
        sent = [c["arguments"].get("dryRun") for c in edits.calls[before:] if c["name"] == "setEmphasis"]
        assert sent == [False, True], "each call reaches Edits once, unchanged"
        b.close()


def test_dry_run_is_retried_or_answered_when_edits_rejects_it():
    # Edits 455 and 457 reject any call that includes dryRun (issue #1).
    with FakeEdits(rejects_dry_run=True) as edits:
        b = BridgeProcess(edits.url)
        _open_project_and_expect_list_changed(b)
        before = len(edits.calls)
        b.send(_emphasis(6, False))
        assert not b.wait_for(lambda m: m.get("id") == 6)["result"].get("isError")
        sent = [c["arguments"] for c in edits.calls[before:] if c["name"] == "setEmphasis"]
        assert sent == [
            {"id": "t1", "style": "backgroundPill", "dryRun": False},
            {"id": "t1", "style": "backgroundPill"},
        ], "sent again without dryRun after the rejection"

        before = len(edits.calls)
        b.send(_emphasis(7, True))
        answer = b.wait_for(lambda m: m.get("id") == 7)["result"]
        assert answer["isError"] is True and "nothing changed" in answer["content"][0]["text"]
        time.sleep(0.2)
        sent = [c["arguments"] for c in edits.calls[before:] if c["name"] == "setEmphasis"]
        assert sent == [{"id": "t1", "style": "backgroundPill", "dryRun": True}], (
            "a dry run is never sent again without dryRun, or the change would be made"
        )
        b.close()


def test_no_sync_flag_turns_the_check_off():
    with FakeEdits() as edits:
        b = BridgeProcess(edits.url, extra_args=("--no-sync",))
        b.send(INIT)
        b.wait_for(lambda m: m.get("id") == 1)
        b.send({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "openProject", "arguments": {}}})
        b.wait_for(lambda m: m.get("id") == 2)
        time.sleep(0.3)
        assert not any(m.get("method") == "notifications/tools/list_changed" for m in b.lines)
        b.close()


def test_tool_list_change_is_forwarded_from_a_stream_when_offered():
    with FakeEdits(stream=True) as edits:
        b = BridgeProcess(edits.url)
        b.send(INIT)
        b.wait_for(lambda m: m.get("id") == 1)
        b.send(INITIALIZED)
        time.sleep(0.3)  # let the notification stream connect
        b.send(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "openProject", "arguments": {"name": "demo"}},
            }
        )
        b.wait_for(lambda m: m.get("method") == "notifications/tools/list_changed")
        b.send({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
        tools = b.wait_for(lambda m: m.get("id") == 4)
        assert "addText" in [t["name"] for t in tools["result"]["tools"]]
        b.close()


def test_no_stream_is_fine():
    with FakeEdits(stream=False) as edits:
        b = BridgeProcess(edits.url)
        b.send(INIT)
        b.wait_for(lambda m: m.get("id") == 1)
        b.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert b.wait_for(lambda m: m.get("id") == 2)["result"]["tools"]
        b.close()


def test_refused_stream_is_asked_for_once_not_retried():
    with FakeEdits() as edits:  # like the real Edits: GET for the stream gets 403
        b = BridgeProcess(edits.url)
        b.send(INIT)
        b.wait_for(lambda m: m.get("id") == 1)
        time.sleep(2.5)  # the retry backoff starts at 1 s, so a retrying bridge would have asked again
        assert edits.stream_requests == 1
        b.close()


def test_speed_catalog_reaches_the_client_pointing_at_set_speed_curve():
    with FakeEdits() as edits:
        b = BridgeProcess(edits.url)
        b.send(INIT)
        b.wait_for(lambda m: m.get("id") == 1)
        b.send(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "getCapabilities", "arguments": {}}}
        )
        caps = json.loads(b.wait_for(lambda m: m.get("id") == 2)["result"]["content"][0]["text"])
        speed = next(c for c in caps["catalogs"] if c["kind"] == "speedCurvePreset")
        assert speed["applyTool"] == "setSpeedCurve"
        assert caps["schemaVersion"] == "2026.10.19-1"
        b.close()


def test_bad_token_becomes_a_clear_jsonrpc_error():
    with FakeEdits() as edits:
        b = BridgeProcess(edits.url, token="wrong")
        b.send(INIT)
        err = b.wait_for(lambda m: m.get("id") == 1)
        assert err["error"]["code"] == -32002
        assert "HTTP 403" in err["error"]["message"] and "set-token" in err["error"]["message"]
        assert "wrong" not in b.close(), "the token must never be logged"


def test_batch_requests_are_split():
    with FakeEdits() as edits:
        b = BridgeProcess(edits.url)
        b.send([INIT, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}])
        b.wait_for(lambda m: m.get("id") == 1)
        assert "cacheScope" not in b.wait_for(lambda m: m.get("id") == 2)["result"]
        b.close()


def _free_port():
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_starts_without_edits_and_picks_it_up_when_it_appears(monkeypatch):
    port = _free_port()
    monkeypatch.setenv("INSTA_EDITS_OFFLINE_POLL", "0.2")
    b = BridgeProcess(f"http://127.0.0.1:{port}/mcp")
    b.send(INIT)
    init = b.wait_for(lambda m: m.get("id") == 1)
    assert init["result"]["serverInfo"]["name"] == "insta-edits"
    assert init["result"]["capabilities"]["tools"]["listChanged"] is True
    assert "isn't reachable" in init["result"]["instructions"]
    b.send(INITIALIZED)
    b.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    offline_tools = b.wait_for(lambda m: m.get("id") == 2)["result"]["tools"]
    assert [t["name"] for t in offline_tools] == ["edits_status"]
    assert offline_tools[0]["inputSchema"]["type"] == "object"
    assert offline_tools[0]["annotations"]["readOnlyHint"] is True
    b.send({"jsonrpc": "2.0", "id": 3, "method": "ping"})
    assert b.wait_for(lambda m: m.get("id") == 3)["result"] == {}

    with FakeEdits(port=port) as edits:
        b.wait_for(lambda m: m.get("method") == "notifications/tools/list_changed", timeout=10)
        b.send({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
        tools = b.wait_for(lambda m: m.get("id") == 4)["result"]["tools"]
        assert {t["name"] for t in tools} >= {"appState", "openProject"}
        assert any(r["msg"].get("method") == "initialize" for r in edits.received)
        b.close()


def test_calls_still_explain_what_to_do_while_edits_is_closed():
    port = _free_port()
    b = BridgeProcess(f"http://127.0.0.1:{port}/mcp")
    b.send(INIT)
    b.wait_for(lambda m: m.get("id") == 1)
    b.send({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "appState", "arguments": {}}})
    err = b.wait_for(lambda m: m.get("id") == 5)["error"]
    assert err["code"] == -32001
    assert "Enable Automation Server" in err["message"]
    b.close()


STATUS_CALL = {"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "edits_status", "arguments": {}}}


def test_status_tool_explains_what_to_do_while_edits_is_closed():
    port = _free_port()
    b = BridgeProcess(f"http://127.0.0.1:{port}/mcp")
    b.send(INIT)
    b.wait_for(lambda m: m.get("id") == 1)
    b.send(INITIALIZED)
    b.send({**STATUS_CALL, "id": 6})
    result = b.wait_for(lambda m: m.get("id") == 6)["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["connected"] is False
    assert "Enable Automation Server" in result["content"][0]["text"]
    b.close()


def test_status_tool_connects_as_soon_as_edits_answers(monkeypatch):
    port = _free_port()
    monkeypatch.setenv("INSTA_EDITS_OFFLINE_POLL", "600")  # only the tool call can connect in this test
    b = BridgeProcess(f"http://127.0.0.1:{port}/mcp")
    b.send(INIT)
    b.wait_for(lambda m: m.get("id") == 1)
    b.send(INITIALIZED)
    with FakeEdits(port=port):
        b.send({**STATUS_CALL, "id": 7})
        result = b.wait_for(lambda m: m.get("id") == 7)["result"]
        assert result["structuredContent"]["connected"] is True
        b.wait_for(lambda m: m.get("method") == "notifications/tools/list_changed")
        b.send({"jsonrpc": "2.0", "id": 8, "method": "tools/list"})
        names = {t["name"] for t in b.wait_for(lambda m: m.get("id") == 8)["result"]["tools"]}
        assert "edits_status" not in names
        assert names >= {"appState", "openProject"}
        b.close()


def test_status_tool_answers_locally_when_edits_is_connected():
    with FakeEdits() as edits:
        b = BridgeProcess(edits.url)
        b.send(INIT)
        b.wait_for(lambda m: m.get("id") == 1)
        b.send(INITIALIZED)
        b.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = {t["name"] for t in b.wait_for(lambda m: m.get("id") == 2)["result"]["tools"]}
        assert "edits_status" not in names, "the status tool is only listed while Edits is unreachable"
        b.send({**STATUS_CALL, "id": 9})
        result = b.wait_for(lambda m: m.get("id") == 9)["result"]
        assert result["structuredContent"]["connected"] is True
        assert not any(
            r["msg"].get("method") == "tools/call" and r["msg"].get("params", {}).get("name") == "edits_status"
            for r in edits.received
        ), "edits_status must not be forwarded to Edits"
        b.close()
