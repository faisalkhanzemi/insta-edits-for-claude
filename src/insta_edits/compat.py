"""Normalise Edits replies that some MCP clients reject.

Edits for Mac (build 454, November 2026) marks every result `"resultType": "complete"` but does
not send the caching fields (`ttlMs`, `cacheScope`) that newer MCP schemas pair with it. Some
Claude Code builds rejected the whole tool list because of it:

    Invalid result for tools/list:
      "ttlMs"      expected number, received undefined
      "cacheScope" expected one of "public" | "private"

Claude Code 2.1.296 accepts the reply as is. For older clients the bridge drops `resultType`
when the caching fields are missing or malformed, and drops malformed caching fields.

Edits' catalog (`getCapabilities`, `listCatalogKinds`, `getCatalogItem`, `listCatalog`) names
`selectSpeedPanelPreset` as the tool for speed-curve presets, but that tool's own description says
it is deprecated, refused and crashed the app; `setSpeedCurve` takes the same `preset` value and
works (tested on Edits 455, 10 Nov 2026). The bridge points those catalog entries at
`setSpeedCurve`.

Ten Edits tools advertise a `dryRun` argument, but Edits rejects every call that includes it, with
either value (`Unexpected argument 'false'` / `'true'`; all ten tested on Edits 457, 8 Dec 2026).
Clients that fill in schema defaults, such as the Claude desktop app, send `dryRun: false` and every
such call fails (issue #1). The bridge drops `dryRun` from the advertised schemas, drops
`dryRun: false` from calls (the same as leaving it out), and answers `dryRun: true` itself without
sending the call, because sending it without `dryRun` would make the change for real.

Everything else passes through untouched.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

VALID_CACHE_SCOPES = ("public", "private")


def cache_hint_problems(result: Any) -> List[str]:
    """Describe what is wrong with the caching hints in a result, if anything."""
    if not isinstance(result, dict):
        return []
    problems = []
    has_scope = "cacheScope" in result
    has_ttl = "ttlMs" in result
    if has_scope and result["cacheScope"] not in VALID_CACHE_SCOPES:
        problems.append(f"cacheScope={result['cacheScope']!r} (expected 'public' or 'private')")
    if has_ttl and not _is_number(result["ttlMs"]):
        problems.append(f"ttlMs={result['ttlMs']!r} (expected a number)")
    if has_scope and not has_ttl:
        problems.append("ttlMs missing while cacheScope is set")
    return problems


def needs_fix(result: Any) -> bool:
    if not isinstance(result, dict):
        return False
    if cache_hint_problems(result):
        return True
    # Only the plain "complete" marker; other result types (such as async tasks) pass through.
    return result.get("resultType") == "complete" and not ("ttlMs" in result and "cacheScope" in result)


SPEED_KIND = "speedCurvePreset"
BROKEN_SPEED_TOOL = "selectSpeedPanelPreset"
WORKING_SPEED_TOOL = "setSpeedCurve"


def _point_speed_catalog(value: Any) -> Tuple[Any, bool]:
    """Copy of value with speed-curve catalog entries pointed at setSpeedCurve, and whether anything changed."""
    if isinstance(value, dict):
        changed = False
        out: Dict[str, Any] = {}
        for key, item in value.items():
            out[key], item_changed = _point_speed_catalog(item)
            changed = changed or item_changed
        if out.get("kind") == SPEED_KIND and out.get("applyTool") == BROKEN_SPEED_TOOL:
            out["applyTool"] = WORKING_SPEED_TOOL
            changed = True
        return out, changed
    if isinstance(value, list):
        items = [_point_speed_catalog(item) for item in value]
        return [item for item, _ in items], any(c for _, c in items)
    return value, False


def fix_speed_catalog(message: Any) -> Any:
    """Point speed-curve catalog entries in a tool result at setSpeedCurve; anything else is returned as is."""
    if not isinstance(message, dict) or not isinstance(message.get("result"), dict):
        return message
    result = message["result"]
    new_result = dict(result)
    changed = False
    content = result.get("content")
    if isinstance(content, list):
        new_content = []
        for block in content:
            text = block.get("text") if isinstance(block, dict) else None
            if isinstance(text, str) and BROKEN_SPEED_TOOL in text:
                try:
                    data = json.loads(text)
                except ValueError:
                    data = None
                if data is not None:
                    data, block_changed = _point_speed_catalog(data)
                    if block_changed:
                        block = dict(block, text=json.dumps(data, indent=2, ensure_ascii=False))
                        changed = True
            new_content.append(block)
        new_result["content"] = new_content
    if "structuredContent" in result:
        new_result["structuredContent"], structured_changed = _point_speed_catalog(result["structuredContent"])
        changed = changed or structured_changed
    if not changed:
        return message
    message = dict(message)
    message["result"] = new_result
    return message


DRY_RUN = "dryRun"


def without_dry_run(tool: Any) -> Tuple[Any, bool]:
    if not isinstance(tool, dict) or not isinstance(tool.get("inputSchema"), dict):
        return tool, False
    schema = tool["inputSchema"]
    props = schema.get("properties")
    required = schema.get("required")
    has_prop = isinstance(props, dict) and DRY_RUN in props
    has_req = isinstance(required, list) and DRY_RUN in required
    if not (has_prop or has_req):
        return tool, False
    schema = dict(schema)
    if has_prop:
        schema["properties"] = {k: v for k, v in props.items() if k != DRY_RUN}
    if has_req:
        schema["required"] = [r for r in required if r != DRY_RUN]
    return dict(tool, inputSchema=schema), True


def strip_dry_run_schemas(message: Any) -> Any:
    """Remove the dryRun argument from the tools in a tools/list result."""
    if not isinstance(message, dict) or not isinstance(message.get("result"), dict):
        return message
    tools = message["result"].get("tools")
    if not isinstance(tools, list):
        return message
    fixed = [without_dry_run(tool) for tool in tools]
    if not any(changed for _, changed in fixed):
        return message
    return dict(message, result=dict(message["result"], tools=[tool for tool, _ in fixed]))


def _asks_for_dry_run(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def dry_run_refusal(rid: Any, tool: str) -> dict:
    text = (
        f"Not sent to Edits, so nothing changed. Edits rejects every call that includes dryRun, so a dry run "
        f"of {tool} isn't possible. To make the change, call {tool} again without dryRun."
    )
    return {
        "jsonrpc": "2.0",
        "id": rid,
        "result": {"content": [{"type": "text", "text": text}], "isError": True},
    }


def prepare_call(message: Any) -> Tuple[Any, Optional[dict]]:
    """Make a client message safe to send to Edits.

    Returns (message to send, None), or (None, reply) when the bridge answers the call itself.
    """
    if not isinstance(message, dict) or message.get("method") != "tools/call":
        return message, None
    params = message.get("params")
    if not isinstance(params, dict) or not isinstance(params.get("arguments"), dict):
        return message, None
    arguments = params["arguments"]
    if DRY_RUN not in arguments:
        return message, None
    if _asks_for_dry_run(arguments[DRY_RUN]):
        if "id" not in message:
            return None, None
        return None, dry_run_refusal(message["id"], str(params.get("name", "this tool")))
    arguments = {k: v for k, v in arguments.items() if k != DRY_RUN}
    return dict(message, params=dict(params, arguments=arguments)), None


def fix_message(message: Any) -> Any:
    """Return the JSON-RPC message with an unsupported resultType and malformed caching hints removed,
    speed-curve catalog entries pointed at setSpeedCurve, and dryRun removed from tool schemas."""
    message = strip_dry_run_schemas(fix_speed_catalog(message))
    if not isinstance(message, dict):
        return message
    result = message.get("result")
    if not needs_fix(result):
        return message
    drop = {"resultType"} if result.get("resultType") == "complete" else set()
    if cache_hint_problems(result):
        drop |= {"cacheScope", "ttlMs"}
    cleaned: Dict[str, Any] = {k: v for k, v in result.items() if k not in drop}
    message = dict(message)
    message["result"] = cleaned
    return message


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)
