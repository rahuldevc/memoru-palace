# Architecture

Memory Palace is a single-user, local-first RAG application. The interface is a Next.js App Router application using React 19, Zustand, React Three Fiber, and @react-three/drei. FastAPI runs separately on port 8000 and Next.js proxies `/api` requests from port 3000.

## System overview

```mermaid
flowchart LR
    UI[Next.js App Router + Zustand] --> R3F[React Three Fiber / Drei]
    UI -->|/api proxy| API[FastAPI]
    API --> SQLite[(SQLite)]
    API --> Parser[PDF/DOCX/MD/TXT parser]
    Parser --> OCR[Tesseract fallback]
    API --> YouTube[yt-dlp + Whisper]
    OCR --> Chunker[LlamaIndex SentenceSplitter]
    Parser --> Chunker
    YouTube --> Chunker
    Chunker --> Embedder[MiniLM 384-dim]
    Embedder --> Chroma[(Per-vault ChromaDB)]
    Chroma --> Retriever[BM25 + vector fusion]
    Chroma --> Clusters[Adaptive cosine topic rooms]
    Clusters --> Three[Three.js palace + mnemonic images]
    Retriever --> Gemini[Selected AI provider]
    Gemini --> Chat[Cited chat]
    Gemini --> Artifacts[Study artifacts]
    Gemini --> Script[Alex/Jordan script]
    Script --> TTS[edge-tts]
    TTS --> MP3[pydub + ffmpeg]
    MP3 --> UI
```

## Ingestion flow

```text
Upload or YouTube URL
  → SQLite document row: queued
  → background job: processing
  → parse/transcribe into source units
  → SentenceSplitter(200, overlap=30)
  → MiniLM batch embeddings
  → Chroma collection vault_{vault_id}
  → SQLite status: ready or error
```

Chunks are kept small because MiniLM ignores input past 256 word pieces. Sources indexed with the earlier 512-token chunks keep working, but the tail of each long chunk only becomes searchable by meaning after the source is uploaded again.

Digital PDFs use PyMuPDF text extraction. Pages under the text threshold are rendered and passed to Tesseract. YouTube audio is converted by ffmpeg, transcribed by Whisper, and grouped into approximately 300-word page equivalents.

## Metadata contract

Every retrievable chunk must retain:

```text
filename
page_num
chunk_id
vault_id
```

Additional fields such as `source_url`, `start_time`, and `end_time` are preserved when scalar and available. The chunker, embedder, vector store, retriever, prompt formatter, and citation validator all enforce this contract.

## Retrieval

At query time:

1. All vault chunks form a small MVP-sized BM25 index.
2. The query is embedded with MiniLM.
3. Chroma returns cosine distances.
4. Scores are normalized and fused:

```text
final_score = 0.4 × bm25_norm + 0.6 × vector_similarity
```

Chat uses the top five chunks. Artifact and audio-script generation use a broader top-20 retrieval.

## Grounding boundary

The selected AI provider receives source-labelled context and a locked grounding instruction. The server validates every emitted `[filename, p.N]` marker against retrieved chunks. An uncited or partially unresolved chat answer is replaced by:

```text
Not found in source documents.
```

Artifacts with unresolved citations are rejected and are not persisted. SSE chat validates the complete answer before releasing display chunks, preventing an unsafe partial answer from reaching the frontend.

## Persistence

SQLite stores:

- Vaults and documents
- Chat sessions and messages
- Artifact history
- Audio-job state and scripts

ChromaDB stores chunk documents, vectors, and scalar metadata. Uploads and generated MP3s remain in local directories.

## Background execution

FastAPI `BackgroundTasks` handles document ingestion, YouTube transcription, and audio generation. This is suitable for the single-process MVP but does not provide durable queue retries. A process restart can interrupt active work.

## Frontend

The frontend uses App Router paths:

```text
/
/settings
/palace/{id}
/palace/{id}/3d
/palace/{id}/chat
/palace/{id}/artifacts
/palace/{id}/audio
```

`frontend/lib/api.ts` owns typed REST/SSE transport. `frontend/store/useAppStore.ts` owns shared palace, document, chat, and 3D state. React components render the workspace, while the 3D page uses `Canvas`, `PointerLockControls`, `KeyboardControls`, `Text`, and `Html` from React Three Fiber and drei. Next.js rewrites `/api/*` to FastAPI and `/generated/*` to backend static audio.
