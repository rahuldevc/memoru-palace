# Testing and Evaluation

## One-command verification

```bash
python verify.py
```

On Windows, you can run `verify.bat` instead.

The command checks the required tools and configuration, then runs:

```text
python -m ruff check backend tests
python -m pytest -q
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build
```

The suite covers ingestion, retrieval, providers, App Router contracts, audio, settings, deployment, and 3D palace clustering.

## Test groups

| Area | Representative files |
|---|---|
| Parsing/OCR | `test_parser.py` |
| Ingestion/metadata/SQLite/Chroma | `test_ingestion.py` |
| Hybrid retrieval | `test_retrieval.py` |
| Grounding, citation validation, retries, SSE | `test_rag_grounding.py` |
| YouTube validation/pagination | `test_youtube.py` |
| Artifacts | `test_artifacts.py` |
| Dialogue and TTS contracts | `test_audio_script.py`, `test_audio_pipeline.py` |
| Frontend and API contracts | `test_frontend_static.py`, `test_api_contracts.py` |
| Evaluation dataset/pipeline | `test_eval_dataset.py`, `test_evaluation_pipeline.py` |
| Deployment and demo readiness | `test_deployment_files.py`, `test_demo_readiness.py` |
| Virtual environment launch flow | `test_venv_launchers.py` |

## Run selected tests

```bash
.venv/bin/python -m pytest -q tests/test_retrieval.py
.venv/bin/python -m pytest -q tests/test_audio_pipeline.py
.venv/bin/python -m pytest -q -k grounding
```

Windows uses `.venv\Scripts\python.exe`.

## Evaluation dataset

`tests/eval_dataset.json` contains 30 hand-written pairs across:

```text
algorithms.md   10
databases.md    10
rag_systems.md  10
```

Each item has `question`, `ground_truth_answer`, `source_doc`, and `source_page`.

## Retrieval-only evaluation

No API key is required:

```bash
.venv/bin/python backend/scripts/evaluate_rag.py --retrieval-only
```

The verified fixture result is:

```json
{
  "items": 30,
  "retrieval_hit_rate": 1.0
}
```

Retrieval hit rate checks whether the expected source and page appear in the top 12; it does not judge generated answer quality.

## Full RAGAS evaluation

Full evaluation needs extra packages that the normal setup does not install, and it always uses Gemini. Configure `GEMINI_API_KEY` and `GEMINI_MODEL`, then run:

```bash
.venv/bin/python -m pip install -r backend/requirements-eval.txt
.venv/bin/python backend/scripts/evaluate_rag.py
```

Metrics:

- Faithfulness
- Answer relevancy
- Context precision

Target scores:

```text
faithfulness       > 0.80
answer relevancy   > 0.75
context precision  > 0.70
```

The script uses Gemini through `LangchainLLMWrapper` and local MiniLM through `LangchainEmbeddingsWrapper`. It writes `tests/ragas_results.json` by default. Full evaluation consumes API quota and should not run immediately before a live demo.

## Performance benchmark

```bash
.venv/bin/python backend/scripts/benchmark_pipeline.py
```

It measures model load, parsing, chunking, embedding, Chroma upsert, and retrieval. Week 11 targets are:

- Embedding under 2 seconds for up to 100 chunks
- Mean retrieval under 500 ms

Treat model load separately from per-request embedding time.

## Tests that use doubles

External services are replaced by deterministic doubles where required:

- AI provider generation and rate limits
- YouTube transcription
- edge-tts synthesis
- MP3 stitching contract

This makes CI deterministic. Before release, also perform target-machine smoke tests with a valid API key and model name, internet, Tesseract, ffmpeg, one YouTube URL, and one real audio generation.

## Adding tests

Every new feature should include:

1. Happy path
2. Input validation
3. External-service failure
4. Persistence or cleanup behavior
5. Metadata/citation preservation when relevant
6. Frontend loading and error-state coverage
