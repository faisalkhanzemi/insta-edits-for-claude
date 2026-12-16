# Insta Edits for Claude

<!-- mcp-name: io.github.faisalkhanzemi/insta-edits -->

**Let Claude Code edit in Instagram Edits for Mac, with the full editor and not just the home screen.**

Step-by-step guide with the demo: [How to edit Instagram Reels with Claude in Edits for Mac](https://faisalkhanzemi.github.io/insta-edits-for-claude/)

[![CI](https://github.com/faisalkhanzemi/insta-edits-for-claude/actions/workflows/ci.yml/badge.svg)](https://github.com/faisalkhanzemi/insta-edits-for-claude/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/insta-edits)](https://pypi.org/project/insta-edits/)
[![MCP Registry](https://img.shields.io/badge/MCP%20Registry-io.github.faisalkhanzemi%2Finsta--edits-blue)](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.faisalkhanzemi/insta-edits)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](https://github.com/faisalkhanzemi/insta-edits-for-claude/blob/main/LICENSE)

<p align="center"><a href="https://github.com/faisalkhanzemi/insta-edits-for-claude/blob/main/assets/hero.mp4"><img src="https://raw.githubusercontent.com/faisalkhanzemi/insta-edits-for-claude/main/assets/hero.gif" alt="A real Claude Code session making a beat-synced Dubai in 15 seconds reel inside Instagram Edits for Mac: clips cut on the beat, punch-in zooms, a speed ramp, a title and labels, frame checks, then export" width="100%"></a></p>

<p align="center"><sub>One prompt, a real Claude Code session, nothing scripted. Edits found no beats, so Claude analysed the music itself (122 BPM), cut every clip on a beat, checked its own frames and exported the reel. <a href="https://github.com/faisalkhanzemi/insta-edits-for-claude/blob/main/assets/hero.mp4">Watch with sound</a>.</sub></p>

Edits for Mac, which Meta launched on 5 November 2026, has a built-in automation server that speaks MCP: in Meta's words, you can connect AI agents "to the desktop editor through MCP so they can help with your projects". You can point Claude Code at it directly, but you only get part of it.

Edits changes its tools with the screen. The home screen offers **31 tools**: projects, imports and catalogs. Open a project and it offers **280** (Edits 458), with text, captions, effects, transitions, keyframes, audio and export. Edits says it will announce that change (`tools.listChanged: true`), but on the older MCP protocol it doesn't: its notification stream refuses the connection (measured on Edits 454 to 458), so a client on that protocol keeps the home tools for the whole session. Edits 457 and 458 do send the notification to clients that use the newer protocol (MCP 2026-07-28). We haven't yet tested whether Claude Code's direct connection to Edits picks it up.

This bridge sits between the two. After every tool call it asks Edits which tools it offers now. If the set has changed, it tells Claude, and Claude refreshes the list. It also removes an argument that makes Edits reject calls, fixes a reply format that some Claude Code builds reject, gives readable errors, and keeps your token out of config files.

```
Claude Code ──stdio──▶ insta-edits ──HTTP──▶ Edits for Mac (127.0.0.1:19501)
             ◀── tools/list_changed ──┘  checks the tool set after each call
```

**Works with** Claude Code in the terminal and in the Code tab of the Claude desktop app. It's a standard stdio MCP server, so other MCP clients (the Claude desktop chat, Cursor, Codex) can run `insta-edits serve` too, though we've only tested Claude Code.

## What you get

- **The full editor.** Claude receives `notifications/tools/list_changed` as soon as Edits moves between home (31 tools) and the editor (280 in Edits 458), on either MCP protocol.
- **Calls that don't fail on `dryRun`, on any Edits build.** Ten Edits tools list a `dryRun` argument. Edits 455 and 457 reject every call that includes it, so clients that fill in schema defaults, such as the Claude desktop app, saw those calls fail (all ten tested on 457). Edits 458 accepts it, and a dry run really checks the call without applying it (tested 16 Dec 2026). The bridge passes `dryRun` through, and only steps in when Edits rejects it: it sends a `dryRun: false` call again without the argument, and answers a `dryRun: true` call with an error that says nothing changed.
- **Replies that every Claude Code build accepts.** Edits marks each result `"resultType": "complete"` without the caching fields that newer MCP schemas pair with it. Some Claude Code builds then dropped every tool, with `Invalid result for tools/list: ttlMs … cacheScope`. The bridge removes the marker only when those fields are missing.
- **Speed curves that work on older Edits builds.** On Edits 455, Edits' catalog says to apply speed-curve presets with `selectSpeedPanelPreset`, a tool whose own description says it is deprecated, refused and crashed the app. The bridge points those catalog entries at `setSpeedCurve`, which takes the same preset and works (tested on Edits 455). Edits 458 names `setSpeedCurve` itself (checked 16 Dec 2026), so there the bridge leaves the catalog alone.
- **Your token stays private.** The plugin keeps it in the macOS keychain. The CLI keeps it in a `0600` file. It never appears in `~/.claude.json`, in logs or in error messages.
- **Start in any order.** If Edits isn't open yet, the bridge still connects and lists one tool, `edits_status`, that says what to do and connects the moment Edits answers. Then Edits' own tools replace it, without a restart.
- **Errors you can act on.** "Cannot reach Edits: open it and enable the Automation Server" replaces a stack trace. A rejected token says how to update it.
- **`doctor` checks every link** from the app to the sign-in, and `--json` gives you a report to attach to a bug.
- **An `edits` skill** that teaches Claude how the server behaves: discover before guessing, work in normalised canvas coordinates, check rendered frames, and **never publish without your explicit go-ahead**.
- **Python standard library only.** Nothing to `pip install` for the plugin, and it runs on the `python3` that comes with macOS.

## Requirements

- A Mac with Apple silicon (M1 or later) and [Edits for Mac](https://edits.instagram.com/desktop), free and signed in to Instagram
- Claude Code
- `python3` 3.9 or newer. Run `xcode-select --install` if macOS asks for the command line tools.

## Install

**Before you start:** Edits for Mac is open and signed in, and Claude Code is installed. Setup takes about two minutes.

### 1. Turn on the automation server in Edits

Go to **Edits › Settings › Automation**, switch on **Enable Automation Server**, and copy the **Access token**. Keep Edits open while Claude works.

### 2a. As a Claude Code plugin (recommended)

Start `claude` in a terminal and run these two commands, one at a time:

```
/plugin marketplace add faisalkhanzemi/insta-edits-for-claude
```

```
/plugin install insta-edits@insta-edits
```

Claude Code asks for the access token with a masked prompt and stores it in your keychain. Restart Claude Code, then run `/mcp`: `edits` should show as connected. The plugin also installs the `edits` skill.

Rather just ask? Paste this into Claude Code as a normal message:

> Install the Insta Edits plugin from github.com/faisalkhanzemi/insta-edits-for-claude

Claude runs the same two install steps from its terminal. That route can't show the masked token prompt, so finish with `/plugin configure insta-edits@insta-edits` and paste the token there, never into the chat.

<details>
<summary>Installing from a shell script, or using the Claude desktop app</summary>

The shell commands do the same thing but don't prompt for the token, so set it afterwards with `/plugin configure insta-edits@insta-edits` inside Claude Code:

```bash
claude plugin marketplace add faisalkhanzemi/insta-edits-for-claude
```

```bash
claude plugin install insta-edits@insta-edits
```

A plugin installed this way, at user scope, also shows up in the Code tab of the Claude desktop app, which reads the same settings.
</details>

### 2b. As a standalone MCP server

```bash
pipx install insta-edits
```

```bash
insta-edits set-token
```

```bash
claude mcp add --scope user edits -- insta-edits serve
```

`set-token` asks for the token with a hidden prompt and saves it to `~/.config/insta-edits/token` with `0600` permissions. Never put the token itself on the `claude mcp add` line: it would end up in plain text in `~/.claude.json` and in your shell history.

## Check the connection

```bash
insta-edits doctor
```

```
insta-edits 0.1.4 doctor

  ✓ macOS                      27.2.1
  ✓ Edits app installed        458.2.0 at /Applications/Edits.app
  ✓ Automation server          answering at http://127.0.0.1:19501/mcp (HTTP 403 without a token, as expected)
  ✓ Access token               from ~/.config/edits-token
  ✓ Sign-in                    edits 1.0.0, protocol 2025-06-18
  ✓ Tools                      280 on the current screen (a project is open)
  ✓ Reply format               standard; nothing to normalise
  ✓ Edits automation schema    2026.10.19-1
  ✓ Speed-curve catalog        Edits points it at setSpeedCurve; nothing to fix
  ✓ Tool-change notifications  Edits doesn't send them on this connection's stream; the bridge checks after each call and tells Claude

All good. Claude can drive Edits.
```

That's a real run on Edits 458 with a project open (16 Dec 2026), with the home folder shortened to `~`. The token file was set with `EDITS_MCP_TOKEN_FILE`; after `set-token` it's `~/.config/insta-edits/token`. On older Edits builds the `Reply format` and `Speed-curve catalog` lines say what the bridge fixes.

Each `✗` line names its fix. Plugin users who want `doctor` can install the CLI as in 2b. The plugin token lives in the keychain, so without `set-token` the doctor checks stop at the sign-in step.

## Update or uninstall

Plugin:

```bash
claude plugin marketplace update insta-edits && claude plugin update insta-edits@insta-edits
```

```bash
claude plugin uninstall insta-edits@insta-edits && claude plugin marketplace remove insta-edits
```

Standalone server: `pipx upgrade insta-edits` to update; `claude mcp remove edits`, `pipx uninstall insta-edits` and `rm -r ~/.config/insta-edits` to remove it. You can also switch off the automation server in Edits at any time, which cuts the connection.

## Using it

Ask for edits in plain words:

> Open my latest Edits project and tell me what's on the timeline.

> Import `~/Movies/broll/` into a new project, cut it to the beat of the voice-over, and add word-by-word captions in a clean sans.

> Add a soft zoom on every product close-up and a whoosh on each cut, then render a preview so I can check the frames.

Claude opens the project, the editor tools appear, and it works from them. It doesn't post. Publishing stays in the Edits window unless you explicitly tell Claude to share a specific video.

## How it works

| Step | What happens |
| --- | --- |
| Session | The bridge forwards `initialize`, keeps Edits' `Mcp-Session-Id`, and sends `MCP-Protocol-Version` on every request. |
| Replies | It accepts both JSON and `text/event-stream` replies and batch requests, normalises `resultType` only when the caching fields are missing, and points the speed-curve catalog entries at `setSpeedCurve`. |
| Tool sync | After each `tools/call` it sends its own `tools/list` to Edits, using an id Claude never sees, and compares the tool names. If they changed, it writes `notifications/tools/list_changed` to Claude. Turn this off with `serve --no-sync`. |
| Notifications | If Edits opens a server-to-client stream on the protocol in use, the bridge listens on it and forwards what arrives. Edits refuses it on the older protocol (454 to 458), so the bridge stops trying after the first refusal. Turn it off with `serve --no-stream`. |
| Dry runs | It passes `dryRun` through. If Edits rejects it as an unexpected argument (Edits 455 and 457), it sends a `dryRun: false` call again without it, and answers a `dryRun: true` call with an error that says nothing changed. Edits rejects the argument before doing anything, so the second send is safe. |
| Edits closed | The bridge answers `initialize` itself, lists only `edits_status` (read-only: checks Edits now, connects if it answers, else explains how to turn on the Automation Server) and retries Edits every 5 seconds (`INSTA_EDITS_OFFLINE_POLL`). When Edits answers, it opens the session and sends `notifications/tools/list_changed`, and Edits' tools replace `edits_status`. |
| Errors | A tool call while Edits is closed returns JSON-RPC `-32001`. An HTTP error from Edits returns `-32002`. Both carry a one-line fix. |

Settings come from the environment: `EDITS_MCP_URL` (default `http://127.0.0.1:19501/mcp`), `EDITS_MCP_TOKEN`, and `EDITS_MCP_TOKEN_FILE`. Logs go to stderr.

## Tested with

| | Version |
| --- | --- |
| Edits for Mac | 454.0.0 to 458.2.0. Server `metapilot-native` 1.0.0 up to 456, `edits` 1.0.0 from 457. Editor tools: 274 up to 456, 277 in 457, 280 in 458. |
| Claude Code | 2.1.296, 2.1.337 |
| macOS | 27.0.1, 27.2.1 |
| Python | 3.9.6 (system), 3.11, 3.13 in CI |

Edits updates often and its automation server is undocumented. If a new build breaks something, run `insta-edits doctor --json` and [open an issue](https://github.com/faisalkhanzemi/insta-edits-for-claude/issues/new/choose) with the output. It contains no token.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `Cannot reach Edits` | Open Edits and switch on Settings › Automation › Enable Automation Server. |
| HTTP 401 or 403 | The token changed in Edits. Update it in `/plugin`, or run `insta-edits set-token`. |
| Only home tools, even with a project open | Check that `edits` in `/mcp` points to the bridge and not straight at `127.0.0.1:19501`, and that you didn't start it with `--no-sync`. |
| Import fails with `file not found: ~/…` | Edits doesn't expand `~`. Pass the full path, such as `/Users/you/Movies/clip.mp4`. |
| Import fails with `Sandbox bookmark unavailable` | Edits is sandboxed. In our tests it imported from `~/Movies` and refused `~/Downloads`, `~/Desktop`, temp folders and project folders. Move the footage into `~/Movies` and import it from there. |
| Exported video is silent where the song should be | Songs from Edits' music library come in as licensed tracks, and exports started through automation leave them out: the music bed was silent in every test, while our own audio files exported fine. Export or post from the Edits window when a library song matters. |
| `addSongToComposition` adds a different song | Passing a track id sometimes added another track. Passing the exact title added the right song in our test. |

## Security

- The bridge only connects to the URL you configure, which defaults to `127.0.0.1`. It sends nothing anywhere else and has no telemetry.
- The token is redacted in every log line, error message and `repr`. `doctor --json` reports where the token came from, never its value.
- Edits is signed in to your Instagram account. The bundled skill tells Claude never to publish, share or schedule without your explicit go-ahead for that specific post.
- Report vulnerabilities privately as described in [SECURITY.md](https://github.com/faisalkhanzemi/insta-edits-for-claude/blob/main/SECURITY.md).

## FAQ

**How do I connect Claude to Instagram Edits?** Install Edits for Mac, switch on Settings › Automation › Enable Automation Server, then add this plugin with the two `/plugin` lines under [Install](#install). Claude can then open your projects and edit them.

**Why does Claude only see about 30 tools in Edits?** Edits shows 31 tools on its home screen and 280 once a project is open (Edits 458; 32 and 277 in 457). On the older MCP protocol it doesn't tell clients when that changes (measured on Edits 454 to 458), so a client connected straight to Edits that way keeps the home tools for the whole session. Edits 457 and 458 do tell clients that use the newer protocol (MCP 2026-07-28). This plugin checks after every call and tells Claude, so the editor tools appear as soon as a project opens, whichever protocol is in use.

**Can Claude edit Instagram Reels?** Yes, inside Edits for Mac. It can import clips, cut them on the beat, add captions, text, transitions, zooms and speed ramps, check rendered frames and export. You post the reel from Edits yourself.

**Does it work with claude.ai in the browser?** No. Edits runs on your Mac and only listens locally, so it needs Claude Code (or another MCP client) running on the same Mac.

**Is there an official Claude integration for Edits?** No. Meta built the automation server into Edits for any AI agent; in its launch interviews the example was Meta's own Muse agent. There's no Claude plugin from Meta or Anthropic; this is an independent one.

**What does it cost?** The plugin is free and open source (MIT), and Edits for Mac is free. Claude Code needs a Claude plan or an Anthropic API account.

**Is this official?** No. It's an independent open-source project, not affiliated with or endorsed by Meta, Instagram or Anthropic. "Instagram" and "Edits" are trademarks of Meta Platforms, Inc.

**Does it work on Windows or with the Edits phone app?** No. Edits on desktop is only available on macOS, and the automation server only exists there.

**I connected Claude with the command in Edits' Settings. Do I still need this?** That command connects Claude Code straight to Edits. Up to Edits 456, Edits didn't announce tool changes on the protocol we could test, so a direct connection kept the tool set Edits had when it connected: 32 tools if Edits was on the home screen. Edits 457 and 458 announce them to clients on the newer MCP protocol, and we haven't yet tested whether Claude Code's direct connection uses it. To check yours, open a project and run `/mcp`: about 280 Edits tools means the direct connection switches. The plugin also fixes the `dryRun` failures on Edits 455 and 457, lets Claude connect before Edits is open, and keeps the token out of `~/.claude.json`. To switch to the plugin, run `claude mcp list`, remove the entry that points at `127.0.0.1:19501` with `claude mcp remove <name>`, then install it. Keeping both gives Claude two copies of every tool.

**Do I still need this if my Claude Code build accepts Edits' replies?** For the tool list on the older protocol, yes: on it, Edits doesn't announce that its tools changed. On Edits 455 and 457 the plugin also fixes calls that include `dryRun`.

**Can Claude post to Instagram for me?** Not through the automation server: Edits 454 to 458 have no tool that posts, shares or schedules. Claude makes and exports the reel, and you post it from the Edits window.

## Built with it

- [video-edit-skill-instagram-edits](https://github.com/erivaldodantas/video-edit-skill-instagram-edits) by Erivaldo Dantas: a Claude Code skill that turns raw talking-head clips into a finished Reel in Edits. It picks the best take of each line, cuts the dead air and designs the look.

Made something on top of insta-edits? Open a pull request that adds it to this list.

## Listed on

[![LobeHub MCP Badge](https://lobehub.com/badge/mcp/faisalkhanzemi-insta-edits-for-claude)](https://lobehub.com/mcp/faisalkhanzemi-insta-edits-for-claude)
[![Glama MCP server score](https://glama.ai/mcp/servers/faisalkhanzemi/insta-edits-for-claude/badges/score.svg)](https://glama.ai/mcp/servers/faisalkhanzemi/insta-edits-for-claude)

## Development

```bash
git clone https://github.com/faisalkhanzemi/insta-edits-for-claude && cd insta-edits-for-claude
python3 -m venv .venv && . .venv/bin/activate
pip install -e . pytest ruff
pytest && ruff check . && ruff format --check .
```

The tests run against `tests/fake_edits.py`, a stand-in that behaves like the real server: it sends no notifications, changes its tool set when a project opens, can reject calls that include `dryRun` like Edits 455 and 457 or honour them like 458, and replies with `resultType`. You don't need a Mac or Edits to run them. See [CONTRIBUTING.md](https://github.com/faisalkhanzemi/insta-edits-for-claude/blob/main/CONTRIBUTING.md).

## Credits

Demo footage: stock clips from [Pexels](https://www.pexels.com/license/) (Pexels License). Music: "Tech House vibes" by Alejandro Magaña, [Mixkit](https://mixkit.co/license/) (Mixkit License).

## License

[MIT](https://github.com/faisalkhanzemi/insta-edits-for-claude/blob/main/LICENSE) © Faisal Khan
