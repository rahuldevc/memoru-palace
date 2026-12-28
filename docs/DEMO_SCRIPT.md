# Memory Palace — Examiner Demo Script

Target duration: 8–10 minutes.

## Before the session

```bash
cd memory-palace
python3.11 setup_venv.py              # first run only
# Configure an AI provider key and model name in .env or Settings
.venv/bin/python backend/scripts/seed_demo.py
./start.sh
```

On Windows, use `.venv\Scripts\python.exe` for the seed command and `start.bat` to launch Next.js plus FastAPI.

Open <http://localhost:3000> and confirm <http://localhost:8000/health> reports `ok`.

## 1. Establish the problem (30 seconds)

Explain that general chatbots may answer from training knowledge without traceable evidence. Memory Palace creates local source vaults and constrains generated output to retrieved chunks.

## 2. Multi-format ingestion (90 seconds)

1. Open the pre-seeded **Research Demo** palace.
2. Show the three ready Markdown sources.
3. Upload one PDF and point out `Queued → Processing → Ready` polling.
4. Optionally add a short YouTube URL and explain local Whisper transcription.

## 3. Cited RAG chat (2 minutes)

Ask:

- `What does ACID stand for?`
- `What is the time complexity of binary search?`
- `How does hybrid retrieval combine BM25 and vector search?`

Click a citation chip and show filename, page number, and the raw retrieved chunk.

## 4. Zero-hallucination behavior (45 seconds)

Ask `What is the capital of France?` and show the exact response:

```text
Not found in source documents.
```

Explain that uncited or partially unresolved answers are also converted to this refusal.

## 5. Immersive 3D palace (90 seconds)

1. Open **3D Palace**.
2. Enter the walkthrough and move through the grand interior gallery with WASD.
3. Show the generated visual mnemonic, source plinths, room narration, and source-page drawer.
4. Use **Ask about this room** to return to grounded chat.

## 6. Study artifacts (90 seconds)

1. Open **Artifacts**.
2. Generate a Study Guide.
3. Show citations, past artifact history, Copy, and Download Markdown.
4. Briefly show FAQ and Briefing Document options.

## 7. Audio overview (90 seconds)

1. Open **Audio**.
2. Use a pre-generated overview if demo time is limited.
3. Play 20–30 seconds.
4. Change playback speed and show the Alex/Jordan transcript.

## 8. Evaluation and architecture (60 seconds)

Show:

- `tests/eval_dataset.json` with 30 hand-written QA pairs.
- RAGAS targets and the retrieval-only score.
- Local MiniLM embeddings, per-vault ChromaDB, SQLite metadata, and the selected AI provider for generation.

## 9. Close (30 seconds)

Summarize the demonstrated properties: local ingestion, hybrid retrieval, strict grounding, traceable citations, reusable artifacts, and audio learning output.
