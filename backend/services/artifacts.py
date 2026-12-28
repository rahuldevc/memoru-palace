"""Grounded study artifact generation."""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata

from services.extractive import extractive_points
from services.llm import NOT_FOUND_RESPONSE, GeminiService, get_llm_service
from services.retriever import HybridRetriever, get_retriever

ARTIFACT_TYPES = {"study_guide", "faq", "briefing"}
logger = logging.getLogger(__name__)
# A filename may carry one level of square brackets ("Lecture 1 [HD]"), which video
# titles often do.
CITATION_PATTERN = re.compile(
    r"\[(?P<filename>(?:[^\[\]]|\[[^\[\]]*\])+?),\s*(?:p\.?|page)\s*(?P<page>\d+)\]",
    re.IGNORECASE,
)
_BRACKETED_PATTERN = re.compile(r"\[(?P<body>(?:[^\[\]]|\[[^\[\]]*\])+)\]")
_PAGE_REF = r"(?:p\.?|page)\s*\d+"
# One "filename, p.1, p.2" run inside a bracket that may hold several of them.
_GROUP_ITEM_PATTERN = re.compile(
    rf"\s*(?P<filename>.+?),\s*(?P<pages>{_PAGE_REF}(?:\s*[,;]\s*{_PAGE_REF})*)\s*(?:[,;]|$)",
    re.IGNORECASE,
)

ARTIFACT_QUERIES = {
    "study_guide": "key concepts main themes important definitions and overall summary",
    "faq": "important questions explanations details and answers",
    "briefing": "executive summary key findings implications takeaways and document gaps",
}

ARTIFACT_PROMPTS = {
    "study_guide": """Using ONLY the provided source chunks, generate a structured study guide with:
1. Key Concepts (bulleted, with source citations)
2. Main Themes (2-3 sentences each, cited)
3. Important Definitions (term: definition format, cited)
4. Summary (max 200 words, cited)

Format in Markdown. Every point must cite [filename, p.N].
Do not include any information not present in the chunks.""",
    "faq": """Using ONLY the provided source chunks, generate 10 frequently asked questions
with detailed answers. Format:
Q: [question]
A: [answer] [filename, p.N]

Questions must be answerable from the source material only.
Do not include any information not present in the chunks.""",
    "briefing": """Using ONLY the provided chunks, generate an executive briefing document:
- Executive Summary (3 sentences, cited)
- Key Findings (5 bullet points, cited)
- Implications / Takeaways (3 points, cited)
- Open Questions (what the documents do NOT address)

Format in Markdown. Use [filename, p.N] citations for every factual claim.
Do not include any information not present in the chunks.""",
}


class ArtifactGenerationError(RuntimeError):
    pass


class ArtifactGenerator:
    def __init__(self, *, retriever: HybridRetriever, llm: GeminiService) -> None:
        self.retriever = retriever
        self.llm = llm

    async def generate(self, vault_id: int, artifact_type: str) -> str:
        if artifact_type not in ARTIFACT_TYPES:
            raise ValueError(f"Unsupported artifact type: {artifact_type}")

        chunks = await asyncio.to_thread(
            self.retriever.retrieve,
            vault_id,
            ARTIFACT_QUERIES[artifact_type],
            top_k=20,
        )
        if not chunks:
            raise ArtifactGenerationError("Add at least one ready source before generating")

        instruction = ARTIFACT_PROMPTS[artifact_type]
        last_error: ArtifactGenerationError | None = None
        for attempt in range(2):
            content = await self.llm.generate_from_context(instruction, chunks)
            try:
                return validate_artifact_citations(content, chunks)
            except ArtifactGenerationError as exc:
                last_error = exc
                if attempt == 0:
                    allowed = sorted(
                        {
                            f"[{chunk['metadata']['filename']}, "
                            f"p.{chunk['metadata']['page_num']}]"
                            for chunk in chunks
                        }
                    )
                    instruction = (
                        f"{ARTIFACT_PROMPTS[artifact_type]}\n\n"
                        "Your previous response used an invalid citation. Regenerate the entire "
                        "artifact and use ONLY these exact citation markers:\n"
                        + "\n".join(allowed)
                    )
        logger.warning(
            "artifact_citation_repair_failed type=%s fallback=local error=%s",
            artifact_type,
            type(last_error).__name__,
        )
        return validate_artifact_citations(
            build_local_artifact(artifact_type, chunks),
            chunks,
        )


def build_local_artifact(artifact_type: str, chunks: list[dict]) -> str:
    """Create a citation-safe extractive artifact when model citation repair fails."""

    points = extractive_points(chunks, max_points=10)
    if not points:
        raise ArtifactGenerationError("The source documents did not contain enough information")

    def cited(point: dict) -> str:
        metadata = point["metadata"]
        filename = str(metadata.get("filename") or "source")
        page_num = int(metadata.get("page_num") or 1)
        return f"{point['text']} [{filename}, p.{page_num}]"

    if artifact_type == "faq":
        sections = ["# Frequently Asked Questions", ""]
        for index, point in enumerate(points, start=1):
            sections.extend(
                [
                    f"## Q{index}: What key point is presented in this section?",
                    "",
                    f"A: {cited(point)}",
                    "",
                ]
            )
        return "\n".join(sections).strip()

    if artifact_type == "briefing":
        findings = "\n".join(f"- {cited(point)}" for point in points[:5])
        takeaways = "\n".join(f"- {cited(point)}" for point in points[5:8] or points[:3])
        summary = " ".join(cited(point) for point in points[:3])
        return (
            "# Executive Briefing\n\n"
            f"## Executive Summary\n\n{summary}\n\n"
            f"## Key Findings\n\n{findings}\n\n"
            f"## Implications / Takeaways\n\n{takeaways}\n\n"
            "## Open Questions\n\n"
            "- The retrieved source chunks do not explicitly address questions beyond "
            "the cited findings above."
        )

    concepts = "\n".join(f"- {cited(point)}" for point in points[:6])
    themes = "\n\n".join(cited(point) for point in points[:3])
    summary = " ".join(cited(point) for point in points[:3])
    definitions = "\n".join(
        f"- **Source concept {index}:** {cited(point)}"
        for index, point in enumerate(points[:5], start=1)
    )
    return (
        "# Study Guide\n\n"
        f"## Key Concepts\n\n{concepts}\n\n"
        f"## Main Themes\n\n{themes}\n\n"
        f"## Important Definitions\n\n{definitions}\n\n"
        f"## Summary\n\n{summary}"
    )


def _citation_key(filename: str, page_num: int | str) -> tuple[str, int]:
    normalized = unicodedata.normalize("NFKC", filename)
    return " ".join(normalized.split()).strip().casefold(), int(page_num)


def expand_grouped_citations(text: str) -> str:
    """Split "[a.pdf, p.1; p.2]" into one marker per page so each is validated."""

    def expand(match: re.Match) -> str:
        body = match.group("body")
        markers: list[str] = []
        position = 0
        while position < len(body):
            item = _GROUP_ITEM_PATTERN.match(body, position)
            if item is None:
                return match.group(0)
            filename = item.group("filename").strip()
            markers.extend(
                f"[{filename}, p.{page}]" for page in re.findall(r"\d+", item.group("pages"))
            )
            position = item.end()
        return " ".join(markers) if len(markers) > 1 else match.group(0)

    return _BRACKETED_PATTERN.sub(expand, text)


def validate_artifact_citations(content: str, chunks: list[dict]) -> str:
    """Validate every citation and return canonicalized Markdown."""

    if not content.strip() or content.strip() == NOT_FOUND_RESPONSE:
        raise ArtifactGenerationError("The source documents did not contain enough information")

    available: dict[tuple[str, int], tuple[str, int]] = {}
    for chunk in chunks:
        metadata = chunk.get("metadata", {})
        if metadata.get("filename") is None or metadata.get("page_num") is None:
            continue
        filename = str(metadata["filename"])
        page_num = int(metadata["page_num"])
        available[_citation_key(filename, page_num)] = (filename, page_num)

    content = expand_grouped_citations(content)
    matches = list(CITATION_PATTERN.finditer(content))
    if not matches:
        raise ArtifactGenerationError("Gemini returned an artifact without resolvable citations")
    emitted = {
        _citation_key(match.group("filename"), match.group("page")) for match in matches
    }
    unresolved = emitted.difference(available)
    if unresolved:
        raise ArtifactGenerationError("Gemini returned unresolved artifact citations")

    def canonical_marker(match: re.Match) -> str:
        filename, page_num = available[
            _citation_key(match.group("filename"), match.group("page"))
        ]
        return f"[{filename}, p.{page_num}]"

    return CITATION_PATTERN.sub(canonical_marker, content)


async def get_artifact_generator() -> ArtifactGenerator:
    """Resolve model-backed singleton services outside the request event loop."""

    retriever, llm = await asyncio.gather(
        asyncio.to_thread(get_retriever),
        asyncio.to_thread(get_llm_service),
    )
    return ArtifactGenerator(retriever=retriever, llm=llm)
