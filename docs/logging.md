# Logging

Memory Palace writes one timestamped operational log for setup, launchers, API requests, background jobs, verification, evaluation, benchmarks, and demo seeding.

## Log location

```text
logs/memory_palace.log
```

Every line starts with a timezone-aware ISO-8601 timestamp:

```text
2026-07-29T08:42:58.713+05:30 | INFO | project | log_file_created purpose=timestamped_runtime_audit
```

The default timezone is `Asia/Kolkata`. Configure it with `LOG_TIMEZONE`.

## What is collected

- `setup.bat`, `setup_venv.py`, dependency commands, and timestamped command output
- `start.bat` and `run.py` lifecycle events
- FastAPI startup, shutdown, and database initialization
- Every HTTP method, path, status, and duration
- Browser route changes, online/offline transitions, and sanitized runtime errors
- Document and YouTube ingestion lifecycle events
- Gemini retry/failure events already emitted by services
- Artifact and audio endpoint execution through HTTP request logs
- Audio generation completion/failure
- Demo seed operations and demo-cache hit/miss state
- Verification command start, completion, and failure
- Evaluation summaries and retrieval hit rate
- Benchmark measurements

## What is deliberately not collected

For privacy and security, the log does not record:

- `GEMINI_API_KEY` or other secrets
- Uploaded document contents
- Retrieved chunk text
- Chat question or answer text
- Artifact Markdown
- Audio dialogue text
- HTTP request bodies or authorization headers

The logger records operational metadata rather than private knowledge content. Common `api_key=...` and bearer-token patterns are redacted before reaching either the file or console handler. This is sufficient to reconstruct what ran, when it ran, whether it succeeded, and how long HTTP operations took.

## Configuration

```dotenv
LOG_LEVEL=INFO
LOG_TIMEZONE=Asia/Kolkata
LOG_FILE=./logs/memory_palace.log
LOG_MAX_BYTES=10485760
LOG_BACKUP_COUNT=5
```

- `LOG_LEVEL`: `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`
- `LOG_TIMEZONE`: IANA timezone such as `Asia/Kolkata` or `UTC`
- `LOG_FILE`: absolute path or path relative to the repository root
- `LOG_MAX_BYTES`: rotate after this size; default 10 MB
- `LOG_BACKUP_COUNT`: number of rotated files retained; default 5

Rotation produces:

```text
memory_palace.log
memory_palace.log.1
memory_palace.log.2
...
```

## Batch-file events

`setup.bat` logs:

```text
setup_invoked
venv_create_start / venv_create_complete / venv_reused
dependency_install_start
setup_complete / setup_failed
```

`setup_venv.py` timestamps the output produced by pip and other setup commands.

`start.bat` logs automatic setup, server start requests, and server termination state.

## Manual event logging

Use the standard-library helper from the repository root:

```bash
python log_event.py INFO manual note="demo laptop prepared"
python log_event.py WARNING demo network_unstable
python log_event.py ERROR operator ffmpeg_check_failed
```

On Windows:

```bat
py -3.11 log_event.py INFO manual demo_ready
```

Do not pass secrets or private source text as arguments.

## View logs

Linux/macOS:

```bash
tail -f logs/memory_palace.log
```

PowerShell:

```powershell
Get-Content .\logs\memory_palace.log -Wait
```

Search errors:

```powershell
Select-String -Path .\logs\memory_palace.log -Pattern "ERROR|failed"
```

## Backup and deletion

Runtime log files are excluded from Git. Include them in a diagnostic archive only after reviewing them for filenames or operational metadata that should remain private.

To reset the active log while the application is stopped:

```bash
rm logs/memory_palace.log
python log_event.py INFO project log_reset
```

The next application or script run also recreates the file automatically.
