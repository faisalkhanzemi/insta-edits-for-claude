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
`setSpeedCurve`. Edits 458 names `setSpeedCurve` itself (16 Dec 2026), and then nothing changes.

Ten Edits tools list a `dryRun` argument. Edits 455 (issue #1) and 457 (all ten tested, 8 Dec 2026)
reject every call that includes it, with either value (`Unexpected argument 'false'` / `'true'`), so
clients that fill in schema defaults, such as the Claude desktop app, saw those calls fail. Edits 458
accepts it, and `dryRun: true` checks a call without applying it (tested 16 Dec 2026). The bridge
passes `dryRun` through. Only when Edits rejects it as an unexpected argument does the bridge step
in: a call with `dryRun: false` is sent again without it (the same call), and a call with
`dryRun: true` gets an error saying this Edits build can't do a dry run and nothing changed. Edits
rejects the argument before doing anything, so sending the call again is safe.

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
# How Edits refuses the argument: 457 (measured) and 455 (issue #1).
DRY_RUN_REJECTED = ("Unexpected argument", "ArgumentParser.CommandError")


def asks_for_dry_run(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def _dry_run_value(message: Any) -> Tuple[bool, Any]:
    """(whether a tools/call carries dryRun, its value)."""
    if not isinstance(message, dict) or message.get("method") != "tools/call":
        return False, None
    params = message.get("params")
    arguments = params.get("arguments") if isinstance(params, dict) else None
    if not isinstance(arguments, dict) or DRY_RUN not in arguments:
        return False, None
    return True, arguments[DRY_RUN]


def _texts(reply: Any) -> List[str]:
    if not isinstance(reply, dict):
        return []
    out = []
    error = reply.get("error")
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        out.append(error["message"])
    result = reply.get("result")
    if isinstance(result, dict) and result.get("isError"):
        for block in result.get("content") or []:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                out.append(block["text"])
    return out


def dry_run_rejected(message: Any, replies: List[Any]) -> bool:
    """True when Edits refused this call because it doesn't accept dryRun (Edits 455 and 457)."""
    has, _ = _dry_run_value(message)
    if not has:
        return False
    rid = message.get("id")
    for reply in replies:
        if isinstance(reply, dict) and reply.get("id") == rid:
            return any(marker in text for text in _texts(reply) for marker in DRY_RUN_REJECTED)
    return False


def without_dry_run(message: dict) -> dict:
    params = message["params"]
    arguments = {k: v for k, v in params["arguments"].items() if k != DRY_RUN}
    return dict(message, params=dict(params, arguments=arguments))


def dry_run_unsupported(message: dict) -> dict:
    tool = str(message["params"].get("name", "this tool"))
    text = (
        f"This Edits build doesn't accept dryRun, so a dry run of {tool} isn't possible, and nothing changed. "
        f"Edits 458 and later support it. To make the change, call {tool} again without dryRun."
    )
    return {
        "jsonrpc": "2.0",
        "id": message.get("id"),
        "result": {"content": [{"type": "text", "text": text}], "isError": True},
    }


def retry_for_dry_run(message: Any) -> Tuple[Any, Optional[dict]]:
    """After Edits rejected dryRun: (call to send again, None) for dryRun false, (None, reply) for true."""
    _, value = _dry_run_value(message)
    if asks_for_dry_run(value):
        return None, dry_run_unsupported(message)
    return without_dry_run(message), None


def fix_message(message: Any) -> Any:
    """Return the JSON-RPC message with an unsupported resultType and malformed caching hints removed,
    and speed-curve catalog entries pointed at setSpeedCurve."""
    message = fix_speed_catalog(message)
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
