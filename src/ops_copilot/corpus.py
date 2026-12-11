"""Load the markdown corpus and split it into heading-aware chunks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

MAX_CHARS = 900
MIN_CHARS = 40
_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Chunk:
    """One retrievable piece of a document, anchored to a heading."""

    source: str
    heading: str
    body: str
    ordinal: int

    @property
    def citation(self) -> str:
        return f"{self.source}#{self.heading}"

    @property
    def embedding_text(self) -> str:
        return f"{self.heading}\n{self.body}"


def _split_long(paragraph: str, limit: int) -> list[str]:
    """Break a paragraph larger than ``limit`` on sentence, then word boundaries."""
    pieces: list[str] = []
    current = ""
    for sentence in _SENTENCE.split(paragraph):
        candidate = f"{current} {sentence}".strip()
        if len(candidate) <= limit:
            current = candidate
            continue
        if current:
            pieces.append(current)
        if len(sentence) <= limit:
            current = sentence
            continue
        words = sentence.split()
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if len(candidate) > limit and current:
                pieces.append(current)
                current = word
            else:
                current = candidate
    if current:
        pieces.append(current)
    return pieces


def _windows(body: str, limit: int = MAX_CHARS) -> list[str]:
    """Group paragraphs into windows of at most ``limit`` characters."""
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
    windows: list[str] = []
    current = ""
    for paragraph in paragraphs:
        for piece in _split_long(paragraph, limit) if len(paragraph) > limit else [paragraph]:
            candidate = f"{current}\n\n{piece}".strip()
            if len(candidate) <= limit:
                current = candidate
            else:
                if current:
                    windows.append(current)
                current = piece
    if current:
        windows.append(current)
    return windows


def chunk_markdown(text: str, source: str) -> list[Chunk]:
    """Split one markdown document into chunks, one heading path per chunk."""
    chunks: list[Chunk] = []
    stack: list[tuple[int, str]] = []
    body: list[str] = []
    ordinal = 0

    def flush() -> None:
        nonlocal ordinal
        raw = "\n".join(body).strip()
        if not raw:
            return
        titles = [title for _, title in stack]
        heading = " > ".join(titles[1:]) if len(titles) > 1 else (titles[0] if titles else "Intro")
        for window in _windows(raw):
            if len(window) < MIN_CHARS:
                continue
            chunks.append(Chunk(source=source, heading=heading, body=window, ordinal=ordinal))
            ordinal += 1

    for line in text.splitlines():
        match = _HEADING.match(line)
        if match:
            flush()
            body = []
            level = len(match.group(1))
            title = match.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
        else:
            body.append(line)
    flush()
    return chunks


def load_corpus(docs_dir: Path, root: Path) -> list[Chunk]:
    """Load every markdown file under ``docs_dir``, with repo-relative sources."""
    if not docs_dir.is_dir():
        raise FileNotFoundError(f"docs directory not found: {docs_dir}")
    chunks: list[Chunk] = []
    for path in sorted(docs_dir.rglob("*.md")):
        source = path.relative_to(root).as_posix()
        chunks.extend(chunk_markdown(path.read_text(encoding="utf-8"), source))
    if not chunks:
        raise ValueError(f"no markdown content found under {docs_dir}")
    return chunks
