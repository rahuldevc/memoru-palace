# Local Codex for Memory Palace

This optional provider uses the official [Codex app-server](https://developers.openai.com/codex/app-server/) over local standard input and output. The CLI runs locally. Model inference uses OpenAI and is subject to your ChatGPT workspace permissions and usage limits. Questions, conversation context and selected document excerpts can leave the computer when you use this provider. Use it only for material you are authorized to share. Keep the single-user backend on loopback.

## Setup

1. Use Python 3.11 or later and a trusted official Codex CLI on the backend user's PATH. Check `codex --version` and `codex app-server --help`. The CLI must support `--forced-login-method chatgpt` and the experimental [isolated dynamic tools protocol](https://github.com/openai/codex/blob/main/codex-rs/app-server/README.md#isolated-dynamic-tools-experimental). The local schema inspected during development was from `0.180.0-alpha.5`. Version alone does not guarantee compatibility.
2. If missing, the official CLI package is [@openai/codex on npm](https://www.npmjs.com/package/@openai/codex). Native binaries are available from [OpenAI Codex releases](https://github.com/openai/codex/releases). Windows requires a native `codex.exe` on PATH. A PowerShell or batch shim alone will not work. Memory Palace installs nothing.
3. Manage [ChatGPT sign-in](https://developers.openai.com/codex/auth/) separately in Codex under the same OS account as FastAPI. If needed, run `codex login` yourself and choose ChatGPT. Follow workspace policy. Memory Palace never initiates login, accepts a Codex token, or grants permissions.
4. Restart the backend after updating the code. On Windows use `start.bat --restart` without reload mode. Use the normal launcher because Windows selector event loops cannot start asyncio subprocesses.
5. In Settings choose **Local Codex (ChatGPT sign-in)**. **Test selected provider** saves the settings and sends a short synthetic request asking for OK. This is a live request that may consume usage. Only use it when authorized. To revert, select your previous provider and save.

## Scope and safety

The provider uses the Codex default model through the OpenAI provider. It handles shared text-generation calls, including grounded and general chat, study artifacts and any script generation routed through the shared model. Streaming chat delivers one completed answer. Embeddings, transcription, local script fallbacks and speech synthesis keep their existing behavior.

Each request starts a separate app-server process in an empty temporary working directory with a restricted environment. Codex manages its own sign-in. The adapter checks the account type without requesting a refresh. It requires an ephemeral read-only thread, no environment selection, no dynamic tools, confirmed tool isolation, no sandbox network access and approval policy `never`. It rejects server requests, including approvals. The model receives text only after the checks pass. There is no shell invocation, command endpoint, MCP integration or fallback to a less restrictive Codex mode. Organization-managed hooks and service retention policies still apply. Ephemeral threads do not guarantee zero logging.

If sign-in, policy, CLI flags or isolation checks fail, use a compatible approved CLI or another provider. Do not weaken the checks. Requests time out after 120 seconds. A passing mock suite does not verify live account eligibility or server behavior.

## Offline verification

From the repository root in PowerShell, with existing project dependencies:

```powershell
.venv\Scripts\python.exe -I -B -c "import sys,unittest;sys.path[:0]=['backend','tests']; unittest.main(module='test_codex_local',verbosity=2)"
Set-Location frontend
.\node_modules\.bin\tsc.cmd --noEmit --incremental false
```

The tests use synthetic JSON-RPC transcripts and mocked process creation. They do not launch Codex, load the application database or call a live provider.
