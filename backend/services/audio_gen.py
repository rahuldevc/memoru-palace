"""Grounded dual-host dialogue generation and audio synthesis utilities."""

from __future__ import annotations

import asyncio
import gc
import logging
import os
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import edge_tts
from pydub import AudioSegment

from services.extractive import ordered_chunks, select_key_sentences
from services.llm import GeminiService, LLMConfigurationError, get_llm_service
from services.paths import configured_path
from services.retriever import HybridRetriever, get_retriever
from services.showcase import showcase_document_chunks, showcase_filenames

SCRIPT_RETRIEVAL_QUERY = (
    "key concepts main themes explanations examples important findings and takeaways"
)
SCRIPT_PROMPT = """You are writing a podcast script for two hosts:
HOST_A (Alex) and HOST_B (Jordan).
Using ONLY the following source chunks, create a 5-7 minute discussion that:
- Explains the key concepts naturally in conversation
- Has HOST_A introduce topics and HOST_B provide depth/examples
- Stays strictly factual to the source material
- Follows the source's page/timestamp progression where possible
- Summarizes and connects ideas instead of reading long source passages verbatim
- Flows naturally without sounding like a recitation
Format EXACTLY as:
HOST_A: [line]
HOST_B: [line]
HOST_A: [line]
...
Do not include any stage directions, music cues, or content outside the sources."""

SPEAKER_PATTERN = re.compile(r"^(HOST_A|HOST_B):\s*(.+)$")
CITATION_PATTERN = re.compile(r"\s*\[(?:[^\[\]]|\[[^\[\]]*\])+,\s*p\.\d+\]")
VOICE_A = os.getenv("AUDIO_VOICE_A", "en-US-GuyNeural")
VOICE_B = os.getenv("AUDIO_VOICE_B", "en-US-JennyNeural")
AUDIO_OUTPUT_DIR = configured_path("AUDIO_OUTPUT_DIR", "backend/static/audio")
KOKORO_VOICE_A = "am_adam"
KOKORO_VOICE_B = "af_heart"
logger = logging.getLogger(__name__)
_kokoro_pipeline = None
_kokoro_lock = threading.Lock()


class ScriptFormatError(RuntimeError):
    pass


class DialogueScriptGenerator:
    def __init__(
        self,
        *,
        retriever: HybridRetriever,
        llm: GeminiService | None,
        provider: str = "auto",
    ) -> None:
        self.retriever = retriever
        self.llm = llm
        self.provider = provider

    async def generate(self, vault_id: int) -> list[dict[str, str]]:
        chunks = await asyncio.to_thread(
            self.retriever.retrieve,
            vault_id,
            SCRIPT_RETRIEVAL_QUERY,
            top_k=50,
        )
        if not chunks:
            # Showcase sources are bundled excerpts, never indexed, so retrieval is empty.
            chunks = _showcase_chunks(vault_id)
        if not chunks:
            raise ScriptFormatError("Add at least one ready source before generating audio")
        if self.provider == "local" or self.llm is None:
            logger.info("audio_script_local_fallback vault_id=%s chunks=%s", vault_id, len(chunks))
            return build_local_dialogue(chunks)

        last_error: Exception | None = None
        for _attempt in range(2):
            try:
                raw_script = await self.llm.generate_from_context(SCRIPT_PROMPT, chunks)
                return parse_dialogue_script(raw_script)
            except Exception as exc:
                last_error = exc
        if self.provider == "auto":
            logger.warning(
                "audio_script_gemini_failed_using_local error_type=%s",
                type(last_error).__name__,
            )
            return build_local_dialogue(chunks)
        raise ScriptFormatError(f"Gemini returned a malformed script twice: {last_error}")


def _showcase_chunks(vault_id: int) -> list[dict]:
    return [
        {"text": chunk["text"], "metadata": {"filename": filename, "page_num": chunk["page_num"]}}
        for filename in showcase_filenames()
        for chunk in showcase_document_chunks(vault_id, filename) or []
    ]


def build_local_dialogue(chunks: list[dict], target_words: int = 650) -> list[dict[str, str]]:
    """Build a concise source-ordered extractive dialogue without an LLM."""

    dialogue: list[dict[str, str]] = [
        {
            "speaker": "A",
            "text": "Welcome. Today we are exploring the main ideas in this Memory Palace.",
        }
    ]
    spoken_words = len(dialogue[0]["text"].split())
    ordered = ordered_chunks(chunks)
    # Transitions stay topic-neutral: anything more specific would be a claim the
    # user's source never made.
    transitions = (
        "Here is another key point from the source.",
        "Let us look at the next passage.",
        "The source continues with this.",
        "Here is what comes next in the material.",
    )
    summaries = [
        summary
        for chunk in ordered
        if (summary := select_key_sentences(chunk["text"], max_sentences=3, max_words=115))
    ]

    for index, summary in enumerate(summaries):
        if dialogue[-1]["speaker"] == "B":
            is_last = (
                index == len(summaries) - 1
                or spoken_words + len(summary.split()) >= target_words
            )
            transition = (
                "Finally, here is the last point for this overview."
                if is_last
                else transitions[(index - 1) % len(transitions)]
            )
            dialogue.append({"speaker": "A", "text": transition})
            spoken_words += len(transition.split())
        dialogue.append({"speaker": "B", "text": summary})
        spoken_words += len(summary.split())
        if spoken_words >= target_words:
            break

    if len(dialogue) < 4:
        raise ScriptFormatError("The indexed sources do not contain enough text for audio")
    dialogue.append(
        {
            "speaker": "A",
            "text": (
                "That concludes our source-grounded overview. Return to the citations "
                "in the palace to explore each point in detail."
            ),
        }
    )
    return dialogue


def parse_dialogue_script(raw_script: str) -> list[dict[str, str]]:
    """Parse and validate the exact alternating HOST_A/HOST_B format."""

    lines = [line.strip() for line in raw_script.splitlines() if line.strip()]
    dialogue: list[dict[str, str]] = []

    for line in lines:
        match = SPEAKER_PATTERN.fullmatch(line)
        if match is None:
            raise ScriptFormatError(f"Malformed dialogue line: {line[:80]}")
        speaker = "A" if match.group(1) == "HOST_A" else "B"
        text = CITATION_PATTERN.sub("", match.group(2)).strip()
        if not text:
            raise ScriptFormatError("Dialogue contains an empty line")
        dialogue.append({"speaker": speaker, "text": text})

    if len(dialogue) < 4:
        raise ScriptFormatError("Dialogue must contain at least four lines")
    if dialogue[0]["speaker"] != "A":
        raise ScriptFormatError("HOST_A must open the dialogue")
    for previous, current in zip(dialogue, dialogue[1:], strict=False):
        if previous["speaker"] == current["speaker"]:
            raise ScriptFormatError("Dialogue speakers must alternate")
    return dialogue


async def get_dialogue_generator() -> DialogueScriptGenerator:
    provider = os.getenv("AUDIO_SCRIPT_PROVIDER", "auto").lower()
    if provider not in {"auto", "gemini", "local"}:
        provider = "auto"
    retriever = await asyncio.to_thread(get_retriever)
    if provider == "local":
        return DialogueScriptGenerator(retriever=retriever, llm=None, provider=provider)
    try:
        llm = await asyncio.to_thread(get_llm_service)
    except LLMConfigurationError:
        if provider == "gemini":
            raise
        logger.info("audio_script_no_gemini_using_local")
        llm = None
    return DialogueScriptGenerator(retriever=retriever, llm=llm, provider=provider)


class AudioGenerationError(RuntimeError):
    pass


def ensure_audio_encoder_available() -> None:
    """Fail before any paid work when the MP3 encoder is missing.

    Stitching exports through pydub, which shells out to FFmpeg. Without it the job
    used to die on the final step, after the script generation and every TTS call
    had already been spent, and surfaced an opaque pydub error.
    """

    if shutil.which("ffmpeg") or shutil.which("avconv"):
        return
    raise AudioGenerationError(
        "FFmpeg was not found on PATH. It is required to encode the audio overview. "
        "Install FFmpeg and restart the backend."
    )


def resolve_tts_provider() -> str:
    provider = os.getenv("TTS_PROVIDER", "edge").lower()
    if provider == "auto":
        try:
            import kokoro  # noqa: F401
        except ImportError:
            return "edge"
        return "kokoro"
    return provider if provider in {"edge", "kokoro"} else "edge"


async def synthesize_line(text: str, voice: str, output_path: str | Path) -> None:
    if resolve_tts_provider() == "kokoro":
        await asyncio.to_thread(_synthesize_kokoro_sync, text, voice, output_path)
        return
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(output_path))


def _synthesize_kokoro_sync(text: str, voice: str, output_path: str | Path) -> None:
    global _kokoro_pipeline
    try:
        import numpy as np
        import soundfile as sf
        from kokoro import KPipeline
    except ImportError as exc:
        raise AudioGenerationError(
            "Kokoro is not installed. Run setup_kokoro.bat or install "
            "backend/requirements-kokoro.txt."
        ) from exc

    with _kokoro_lock:
        if _kokoro_pipeline is None:
            _kokoro_pipeline = KPipeline(
                lang_code=os.getenv("KOKORO_LANG_CODE", "a")
            )
            logger.info("kokoro_pipeline_loaded")
        audio_parts = [
            audio
            for _graphemes, _phonemes, audio in _kokoro_pipeline(text, voice=voice)
        ]
        if not audio_parts:
            raise AudioGenerationError("Kokoro returned no audio")
        audio = np.concatenate(audio_parts)
        sf.write(str(output_path), audio, 24_000)


async def synthesize_dialogue(
    dialogue: list[dict[str, str]],
    output_path: str | Path,
    *,
    pause_ms: int = 400,
    concurrency: int = 8,
    synthesize_func: Callable[[str, str, str | Path], Awaitable[None]] = synthesize_line,
) -> Path:
    """Synthesize dialogue lines concurrently and stitch them in source order."""

    if not dialogue:
        raise AudioGenerationError("Cannot synthesize an empty dialogue")
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    provider = resolve_tts_provider()
    extension = ".wav" if provider == "kokoro" else ".mp3"
    effective_concurrency = 1 if provider == "kokoro" else max(1, concurrency)
    semaphore = asyncio.Semaphore(effective_concurrency)
    temp_dir = Path(tempfile.mkdtemp(prefix="memory-palace-audio-"))
    chunk_paths = [temp_dir / f"{index:03d}{extension}" for index in range(len(dialogue))]

    failed = False
    try:
        async def synthesize_one(index: int, line: dict[str, str]) -> None:
            nonlocal failed
            if provider == "kokoro":
                voice = (
                    os.getenv("KOKORO_VOICE_A", KOKORO_VOICE_A)
                    if line["speaker"] == "A"
                    else os.getenv("KOKORO_VOICE_B", KOKORO_VOICE_B)
                )
            else:
                voice = (
                    os.getenv("AUDIO_VOICE_A", VOICE_A)
                    if line["speaker"] == "A"
                    else os.getenv("AUDIO_VOICE_B", VOICE_B)
                )
            async with semaphore:
                # The next waiter can wake before the cancellation below reaches it.
                if failed:
                    return
                try:
                    await synthesize_func(line["text"], voice, chunk_paths[index])
                except Exception:
                    failed = True
                    raise

        tasks = [
            asyncio.create_task(synthesize_one(index, line))
            for index, line in enumerate(dialogue)
        ]
        try:
            await asyncio.gather(*tasks)
        except BaseException:
            # gather leaves siblings running; stop them before the job is reported failed.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        await asyncio.to_thread(stitch_audio, chunk_paths, destination, pause_ms)
    except Exception as exc:
        destination.unlink(missing_ok=True)
        if provider == "edge" and getattr(exc, "status", None) == 403:
            # The raw message is a long websocket URL that does not help the user.
            raise AudioGenerationError(
                "The online voice service refused the request (403). Update edge-tts, "
                "or choose Kokoro as the TTS provider in Settings."
            ) from exc
        raise AudioGenerationError(f"Audio synthesis failed: {exc}") from exc
    finally:
        await _cleanup_temp_audio(temp_dir)
    logger.info("audio_synthesis_complete provider=%s lines=%s", provider, len(dialogue))
    return destination


async def _cleanup_temp_audio(directory: Path) -> None:
    """Best-effort Windows-safe cleanup that never invalidates a finished MP3."""

    gc.collect()
    for attempt in range(6):
        try:
            await asyncio.to_thread(shutil.rmtree, directory)
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if attempt < 5:
                await asyncio.sleep(0.35 * (attempt + 1))
    logger.warning("audio_temp_cleanup_deferred directory=%s", directory)


def stitch_audio(
    chunk_paths: list[str | Path],
    output_path: str | Path,
    pause_ms: int = 400,
) -> None:
    silence = AudioSegment.silent(duration=pause_ms)
    combined = AudioSegment.empty()
    for chunk_path in chunk_paths:
        segment = None
        for attempt in range(5):
            try:
                segment = AudioSegment.from_file(str(chunk_path))
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.25 * (attempt + 1))
        if segment is None:
            raise AudioGenerationError(f"Could not read synthesized chunk: {chunk_path.name}")
        combined += segment + silence
    combined.export(str(output_path), format="mp3")


def reset_audio_models() -> None:
    global _kokoro_pipeline
    with _kokoro_lock:
        _kokoro_pipeline = None


DialogueLine = dict[str, Any]
