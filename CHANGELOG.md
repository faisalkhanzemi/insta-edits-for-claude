# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Documentation
- The skill tells Claude about Edits 458: dry runs that work, `applyEdits` for batches, and quirks measured on 16 Dec 2026 (a grouped element doesn't move until it's ungrouped; removing a speed curve can leave the clip and music one frame short; Edits may change other elements, listed under `alsoChanged`). It also warns that `undo` covers a whole earlier message, per Edits' description, and no longer says Edits never announces tool changes.

## [0.1.4] - 2026-12-16

### Fixed
- Calls that include `dryRun` no longer fail on Edits 455 and 457 ([#1](https://github.com/faisalkhanzemi/insta-edits-for-claude/issues/1), reported by @BadgerLoaf). Ten Edits tools list a `dryRun` argument, but those builds reject every call that includes it, `true` or `false` (`Unexpected argument 'false'` on 457, all ten tested 8 Dec 2026; `ArgumentParser.CommandError` on 455; 456 wasn't tested). Clients that fill in schema defaults, such as the Claude desktop app, send `dryRun: false`, so those calls always failed. Edits 458 accepts the argument, and `dryRun: true` checks a call without applying it (tested 16 Dec 2026), so the bridge passes `dryRun` through unchanged. Only when Edits rejects it does the bridge step in: it sends a `dryRun: false` call again without the argument, and answers a `dryRun: true` call with an error that says nothing changed, because sending it without the argument would make the change for real.

### Changed
- `doctor` no longer says Edits "never sends" tool-change notifications: it says Edits doesn't send them on the connection's stream.
- Corrected the docs, the guide page and the listings. Edits 457 does send `tools/list_changed` to clients on the newer MCP protocol (2026-07-28; measured 7 Dec 2026), so "Edits never tells Claude" was too broad. It holds on the older protocol (the notification stream is refused on Edits 454 to 457), which is the one Claude Code uses with a stdio server such as this bridge. Edits 458 behaves the same (measured 16 Dec 2026; its stream now answers 405, which the bridge already treats as no stream). Whether Claude Code's direct connection to Edits 457 or 458 picks up the notification is not yet tested, and the docs say so. Tool counts are updated for Edits 458 (31 at home, 280 in the editor), and the listings no longer name a fixed count.

### Tests
- End-to-end tests against both behaviours: Edits 458 (`dryRun` passes through once, unchanged) and Edits 455 and 457 (`false` sent again without it, `true` answered and never sent again). Unit tests for recognising both rejection messages, ignoring other failures, and leaving tool schemas alone. The fake Edits server now names itself `edits` like Edits 457 and honours `dryRun`, or rejects it with `rejects_dry_run`.
- CI runs the Python 3.9 tests on Ubuntu 24.04, because GitHub's `ubuntu-latest` (now 26.04) has no Python 3.9. macOS keeps testing 3.9 too.

### Documentation
- Tested with Edits 454 to 458.2.0 and Claude Code 2.1.337.
- The `doctor` sample is a fresh run of 0.1.4 on Edits 458 with a project open. Edits 458 names `setSpeedCurve` in its own speed-curve catalog, so the bridge's speed-curve fix now only matters on older builds; the README says so.

## [0.1.3] - 2026-11-20

### Added
- `edits_status`: while Edits isn't reachable, the bridge lists this one read-only tool instead of an empty list. Calling it checks Edits right away and connects if it answers (then Edits' own tools replace it and the client is told to reload the list); otherwise it says how to turn on the Automation Server, or that the access token was rejected. Before, a client connected while Edits was closed saw no tools at all and no hint, and directory scanners that run the server without Edits (LobeHub, Glama) found nothing to check. Once Edits is connected, a stale call to `edits_status` is answered by the bridge and never forwarded to Edits.

### Tests
- The status tool while Edits is closed, connecting through it the moment Edits appears (with background retries turned off), and answering it locally once Edits is connected.

### Documentation
- A guide page on GitHub Pages: https://faisalkhanzemi.github.io/insta-edits-for-claude/ (demo, install steps, why Claude only sees 32 tools, FAQ). It's also the repo's homepage.
- FAQ: Claude can't post through the automation server, because Edits 454 and 455 have no posting tool. The old answer mentioned share tools that don't exist.
- FAQ: why Claude only sees 32 tools, whether there's an official integration, what it costs, and what to do if you connected with the command in Edits' Settings.
- New "Built with it" section, starting with Erivaldo Dantas's video-edit skill.
- New "Listed on" section with the LobeHub and Glama badges (this also claims the LobeHub listing).

## [0.1.2] - 2026-11-10

### Fixed
- Speed curves: Edits' catalog (`getCapabilities`, `listCatalogKinds`, `getCatalogItem`, `listCatalog`) names `selectSpeedPanelPreset` as the tool for speed-curve presets, but that tool's own description says it is deprecated, refused and crashed the app. The bridge now points those entries at `setSpeedCurve`, which takes the same preset and works (tested on Edits 455), so any client that follows the catalog lands on the working tool. `doctor` reports which tool Edits names, so it shows when Edits fixes this itself.
- The bridge no longer retries Edits' notification stream forever. Edits answers the stream request with 403 even with a valid token (measured on 7 Nov 2026; the spec suggests 405), so 403 now means "no stream", like 404 and 405. Before, the bridge asked again every 30 seconds for the whole session. Tool changes were never affected, because the bridge checks the tools itself.

### Added
- `doctor` shows the installed Edits version, for example `455.0.0 at /Applications/Edits.app`, which makes bug reports and before/after checks of an Edits update easier.

### Tests
- Unit tests for the speed-curve catalog fix (catalog lists, single items, structured content, and mentions that must pass through), an end-to-end test through the bridge, and a `doctor` check of it. The fake Edits server's `getCapabilities` now carries the speed-curve catalog entry like the real app.
- `doctor` reads the version from a stand-in app bundle, and still passes when it can't read one.
- The fake Edits server answers the stream request with 403, the way the real app does, and a new test checks the bridge asks only once.

### Documentation
- Install: each `/plugin` command in its own copy box, a "before you start" line, and a plain-English install request for people who'd rather ask Claude.
- New "Update or uninstall" section.
- The `doctor` example shows the current version.
- Skill: apply speed curves with `setSpeedCurve`. Edits' catalog points speed-curve presets at `selectSpeedPanelPreset`, a tool whose own description says it is deprecated, refused and crashed the app (seen on 454 and 455). Tested on 455: `setSpeedCurve` with `HERO` applied the 8-point curve, shortened the clip and moved the next clips up.
- Skill: the automation server has no tool that posts, so posting is handed to the user in Edits' share screen (checked on 454 and 455).
- Tested with Edits 455.0.0: same 274 editor tools, descriptions and arguments as 454, notification stream still refused with 403.

## [0.1.1] - 2026-11-07

### Added
- Start in any order: if Edits isn't reachable when the client initializes, the bridge answers `initialize` itself, reports no tools, retries Edits in the background (every 5 s, `INSTA_EDITS_OFFLINE_POLL`) and sends `notifications/tools/list_changed` once Edits answers. Directories that start the server to list its tools, such as Glama, now work without Edits.

### Changed
- `doctor` says when a project is open instead of promising more tools.

## [0.1.0] - 2026-11-07

### Added
- Stdio MCP bridge to the Edits for Mac automation server (Streamable HTTP), standard library only, Python 3.9+.
- Tool-set sync: Edits declares `tools.listChanged` but never sends it, so the bridge re-lists tools after every call and sends `notifications/tools/list_changed` when Edits moves between home (32 tools) and the editor (274 tools). `serve --no-sync` turns it off.
- Reply normalisation: drops `"resultType": "complete"` when Edits sends it without `ttlMs`/`cacheScope`, which some Claude Code builds rejected with `Invalid result for tools/list`.
- Forwarding of a server-to-client notification stream if Edits ever offers one (`serve --no-stream` turns it off).
- Session and `MCP-Protocol-Version` header handling, JSON and event-stream replies, batch requests.
- Clear JSON-RPC errors when Edits is closed or the token is rejected; the token is never logged.
- `doctor` command (with `--json` for bug reports) and `set-token` (hidden prompt, file saved with 0600 permissions).
- Claude Code plugin with a keychain-stored token prompt, a marketplace manifest, and an `edits` skill with notes measured against Edits 454: sandboxed import folders, absolute paths, HDR projects, beat detection fallback, keyframe and export formats, and library music in automation exports.

[0.1.4]: https://github.com/faisalkhanzemi/insta-edits-for-claude/releases/tag/v0.1.4
[0.1.3]: https://github.com/faisalkhanzemi/insta-edits-for-claude/releases/tag/v0.1.3
[0.1.2]: https://github.com/faisalkhanzemi/insta-edits-for-claude/releases/tag/v0.1.2
[0.1.1]: https://github.com/faisalkhanzemi/insta-edits-for-claude/releases/tag/v0.1.1
[0.1.0]: https://github.com/faisalkhanzemi/insta-edits-for-claude/releases/tag/v0.1.0
