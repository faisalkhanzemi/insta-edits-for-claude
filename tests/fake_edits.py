"""A stand-in for the Edits for Mac automation server (builds 454-457, Nov-Dec 2026), matching its observed behaviour.

- requires `Authorization: Bearer <token>` (403 with JSON instructions otherwise, like Edits)
- issues an Mcp-Session-Id on initialize and declares `tools.listChanged`
- marks every result `"resultType": "complete"` without the caching fields newer schemas expect
- swaps its tool set when a project opens, like Edits (home tools -> editor tools)
- lists speed-curve presets in getCapabilities under selectSpeedPanelPreset, like Edits
- by default has NO notification stream and never sends tools/list_changed, like Edits: a GET for the
  stream gets 403 even with a valid token and session (measured against the real app, 7 Nov 2026)
- lists a `dryRun` argument on setEmphasis and honours it like Edits 458; with `rejects_dry_run` it
  refuses any call that includes it, like Edits 457 (`Unexpected argument 'false'`, measured 8 Dec 2026)
- options: answer in text/event-stream, offer a GET stream that does notify, send bad cacheScope hints
"""

from __future__ import annotations

import json
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

TOKEN = "test-token-123"
HOME_TOOLS = [
    {"name": "appState", "inputSchema": {"type": "object"}},
    {"name": "openProject", "inputSchema": {"type": "object"}},
    {"name": "getCapabilities", "inputSchema": {"type": "object"}},
]
EDITOR_TOOLS = HOME_TOOLS + [
    {"name": "addText", "inputSchema": {"type": "object"}},
    {
        "name": "setEmphasis",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"}, "style": {"type": "string"}, "dryRun": {"type": "boolean"}},
            "required": ["id", "style"],
            "additionalProperties": False,
        },
    },
]
# Like Edits 454/455: the speed-curve catalog points at a tool whose own description says it is refused.
CAPABILITIES = {
    "ok": True,
    "schemaVersion": "2026.10.19-1",
    "catalogs": [
        {"kind": "filter", "applyTool": "applyFilter", "applyParam": "filter", "count": 77},
        {"kind": "speedCurvePreset", "applyTool": "selectSpeedPanelPreset", "applyParam": "preset", "count": 8},
    ],
}


class FakeEdits:
    def __init__(
        self,
        sse_replies: bool = False,
        stream: bool = False,
        cache_scope: Optional[str] = None,
        port: int = 0,
        rejects_dry_run: bool = False,
    ):
        self.rejects_dry_run = rejects_dry_run
        self.sse_replies = sse_replies
        self.stream = stream
        self.cache_scope = cache_scope
        self.screen = "home"
        self.session = "sess-1"
        self.notifications: queue.Queue = queue.Queue()
        self.received = []
        self.stream_requests = 0
        self.calls = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # keep test output quiet
                pass

            def _auth_ok(self) -> bool:
                if self.headers.get("Authorization") == f"Bearer {TOKEN}":
                    return True
                body = json.dumps({"error": "unauthorized", "instructions": "Access token required."}).encode()
                self.send_response(403)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return False

            def do_GET(self):
                if not self._auth_ok():
                    return
                fake.stream_requests += 1
                if not fake.stream:
                    body = json.dumps({"error": "forbidden"}).encode()
                    self.send_response(403)  # what Edits answers, not the 405 the spec suggests
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                while True:
                    try:
                        msg = fake.notifications.get(timeout=5)
                    except queue.Empty:
                        return
                    self.wfile.write(f"event: message\ndata: {json.dumps(msg)}\n\n".encode())
                    self.wfile.flush()

            def do_POST(self):
                if not self._auth_ok():
                    return
                msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.received.append(
                    {
                        "msg": msg,
                        "session": self.headers.get("Mcp-Session-Id"),
                        "protocol": self.headers.get("MCP-Protocol-Version"),
                    }
                )
                reply = fake.answer(msg)
                if reply is None:
                    self.send_response(202)
                    self.end_headers()
                    return
                if fake.sse_replies:
                    body = f"event: message\ndata: {json.dumps(reply)}\n\n".encode()
                    ctype = "text/event-stream"
                else:
                    body = json.dumps(reply).encode()
                    ctype = "application/json"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                if msg.get("method") == "initialize":
                    self.send_header("Mcp-Session-Id", fake.session)
                self.end_headers()
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/mcp"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def answer(self, msg: dict):
        method, mid = msg.get("method"), msg.get("id")
        if mid is None:
            return None
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {"listChanged": True}},
                    "serverInfo": {"name": "edits", "version": "1.0.0"},
                },
            }
        if method == "tools/list":
            tools = EDITOR_TOOLS if self.screen == "editor" else HOME_TOOLS
            result = {"tools": tools, "resultType": "complete"}
            if self.cache_scope is not None:
                result["cacheScope"] = self.cache_scope
            return {"jsonrpc": "2.0", "id": mid, "result": result}
        if method == "tools/call":
            name = msg["params"]["name"]
            self.calls.append(msg["params"])
            arguments = msg["params"].get("arguments") or {}
            if "dryRun" in arguments and self.rejects_dry_run:
                text = json.dumps({"error": f"Unexpected argument '{str(arguments['dryRun']).lower()}'"})
                return {
                    "jsonrpc": "2.0",
                    "id": mid,
                    "result": {"content": [{"type": "text", "text": text}], "isError": True},
                }
            if arguments.get("dryRun") is True:
                text = json.dumps({"ok": True, "dryRun": True})
                return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}]}}
            if name == "openProject":
                self.screen = "editor"
                if self.stream:
                    self.notifications.put({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"})
            if name == "getCapabilities":
                return {
                    "jsonrpc": "2.0",
                    "id": mid,
                    "result": {"content": [{"type": "text", "text": json.dumps(CAPABILITIES, indent=2)}]},
                }
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {"content": [{"type": "text", "text": json.dumps({"ok": True, "screen": self.screen})}]},
            }
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}}

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
