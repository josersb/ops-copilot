from __future__ import annotations

from pathlib import Path

import pytest

from ops_copilot.corpus import MAX_CHARS, chunk_markdown, load_corpus

SAMPLE = """# Doc title

Intro text that belongs to the document preamble but is long enough to keep.

## Restart a decoder

Restart the decoder from the control host and wait for the health probe.

### Wait for the probe

The probe takes at most 45 seconds to report the new state.

## Nightly checks

Confirm every asset is online and the broker answered the last health probe.
"""


def test_chunks_are_anchored_to_the_deepest_heading() -> None:
    chunks = chunk_markdown(SAMPLE, "docs/sample.md")
    headings = [chunk.heading for chunk in chunks]
    assert headings == [
        "Doc title",
        "Restart a decoder",
        "Restart a decoder > Wait for the probe",
        "Nightly checks",
    ]
    assert chunks[1].citation == "docs/sample.md#Restart a decoder"


def test_long_sections_are_split_under_the_limit() -> None:
    paragraph = " ".join(["word"] * 500)
    chunks = chunk_markdown(f"## Long\n\n{paragraph}\n", "docs/long.md")
    assert len(chunks) > 1
    assert all(len(chunk.body) <= MAX_CHARS for chunk in chunks)


def test_short_fragments_are_dropped() -> None:
    chunks = chunk_markdown("# Title\n\n## Tiny\n\nok\n", "docs/tiny.md")
    assert chunks == []


def test_load_corpus_uses_repo_relative_sources(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(SAMPLE, encoding="utf-8")
    chunks = load_corpus(docs, tmp_path)
    assert {chunk.source for chunk in chunks} == {"docs/a.md"}


def test_load_corpus_rejects_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_corpus(tmp_path / "missing", tmp_path)
