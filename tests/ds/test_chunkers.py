"""Tests for chunkers."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from digisearch.core.models import Document
from digisearch.ingestion.chunkers.fixed import FixedSizeChunker
from digisearch.ingestion.chunkers.recursive import RecursiveChunker

# Multi-paragraph, multi-section document used to characterize existing chunk
# boundaries/counts on normally-delimited text (issue #2180 regression net).
_CHARACTERIZATION_DOC = (
    """# Title

Paragraph one has a few sentences. It talks about nothing in particular. This is
just filler content meant to exercise the recursive chunker's delimiter search
across paragraph, sentence, and word boundaries in a realistic way.

Paragraph two continues the document. It also has multiple sentences within it.
Some of these sentences are a bit longer than others, to vary the rhythm of the
text and make sure the chunker handles ordinary prose correctly.

## Section heading

Paragraph three starts a new section. It discusses a different topic entirely,
spanning several lines of text that wrap naturally without any unusual
formatting or embedded binary content.

Paragraph four wraps up the section with a short summary sentence. Then it adds
one more sentence for good measure, so the paragraph is not too short.

## Another section

Paragraph five is the final paragraph in this characterization fixture. It is
here to ensure the chunker exercises its merge-and-overlap logic across more
than a handful of paragraphs before the document ends.
"""
    * 20
)


@pytest.mark.unit
def test_fixed_chunker() -> None:
    doc = Document(id="d1", content="a" * 1000, source="x", doc_type="txt")
    ch = FixedSizeChunker(chunk_size=100)
    chunks = ch.chunk(doc)
    assert len(chunks) >= 10
    assert all(c.doc_id == "d1" for c in chunks)


@pytest.mark.unit
def test_recursive_chunker() -> None:
    doc = Document(
        id="d1", content="Para one.\n\nPara two.\n\nPara three.", source="x", doc_type="txt"
    )
    ch = RecursiveChunker(chunk_size=512, chunk_overlap=64)
    chunks = ch.chunk(doc)
    assert len(chunks) >= 1
    assert chunks[0].content


@pytest.mark.unit
def test_recursive_chunker_default_size_is_token_scaled() -> None:
    from digisearch.ingestion.chunkers.recursive import (
        DEFAULT_CHUNK_CHARS,
        DEFAULT_CHUNK_OVERLAP,
    )

    assert DEFAULT_CHUNK_CHARS == 2000
    assert DEFAULT_CHUNK_OVERLAP == 250
    ch = RecursiveChunker()
    assert ch.chunk_size == DEFAULT_CHUNK_CHARS
    assert ch.chunk_overlap == DEFAULT_CHUNK_OVERLAP


@pytest.mark.unit
def test_recursive_chunker_respects_larger_default() -> None:
    doc = Document(id="d2", content="word " * 600, source="x", doc_type="txt")
    chunks = RecursiveChunker().chunk(doc)
    assert all(len(c.content) <= 2000 for c in chunks)
    assert len(chunks) <= 3


@pytest.mark.unit
def test_recursive_chunker_delimiter_free_run_does_not_recurse_forever() -> None:
    """Issue #2180: a run longer than chunk_size with none of the separators
    (no \\n\\n\\n, \\n\\n, \\n, '. ', or ' ') must be hard-split, not crash with
    RecursionError."""
    doc = Document(id="d3", content="A" * 6000, source="x", doc_type="txt")
    chunks = RecursiveChunker().chunk(doc)
    assert len(chunks) > 0
    assert all(len(c.content) <= 2000 for c in chunks)
    assert all(c.doc_id == "d3" for c in chunks)


@pytest.mark.unit
def test_recursive_chunker_characterization_normal_text_unchanged() -> None:
    """Regression net for issue #2180: pins the exact chunk count and content
    the recursive chunker produces on ordinary delimited prose today. Confirmed
    to pass against the pre-fix implementation — must still pass byte-identical
    after the delimiter-free-run fix lands."""
    doc = Document(id="arch", content=_CHARACTERIZATION_DOC, source="x", doc_type="md")
    chunks = RecursiveChunker().chunk(doc)

    assert len(chunks) == 13

    expected_hashes = [
        "95c1562430ae9551b6114aa451f248ac770b43c27d4004e16f0c78c7b5666c49",
        "c54eafffd6e2d1e31697c41f9a34a81d0711753d6c4d571613281004b0fdfde1",
        "dd1da227862f5d576ab23f0051acd912a5440583d94970aaeed5aa5781597284",
        "4c2451590f2e8360e00b3ce0173f4b6991635135eb8a8af89755420d199ddb1c",
        "aa17fd4a330a2422f95ffe8df5b3f5797bf10ce5af0ec66e7083f62299ac6848",
        "952ef1a3de4bd9d24645cb9996056ba74606315a68dab610a7d4a28a5ab93f51",
        "c54eafffd6e2d1e31697c41f9a34a81d0711753d6c4d571613281004b0fdfde1",
        "dd1da227862f5d576ab23f0051acd912a5440583d94970aaeed5aa5781597284",
        "4c2451590f2e8360e00b3ce0173f4b6991635135eb8a8af89755420d199ddb1c",
        "aa17fd4a330a2422f95ffe8df5b3f5797bf10ce5af0ec66e7083f62299ac6848",
        "952ef1a3de4bd9d24645cb9996056ba74606315a68dab610a7d4a28a5ab93f51",
        "c54eafffd6e2d1e31697c41f9a34a81d0711753d6c4d571613281004b0fdfde1",
        "c6c2614b710deca843a14a7182a0a6cb8515e6c19ee723f20b9470111aeba0a6",
    ]
    actual_hashes = [hashlib.sha256(c.content.encode()).hexdigest() for c in chunks]
    assert actual_hashes == expected_hashes

    # Indices are sequential with no gaps, and ids follow doc_id_idx.
    assert [c.metadata["chunk_index"] for c in chunks] == list(range(len(chunks)))
    assert [c.id for c in chunks] == [f"arch_{i}" for i in range(len(chunks))]


@pytest.mark.unit
def test_recursive_chunker_oversized_part_after_nonempty_current_is_split() -> None:
    """Issue #2153 follow-up: a markdown table (or other delimiter-sparse run)
    longer than chunk_size must be sub-split even when it arrives while
    `current` already holds buffered prior text. Previously this path
    concatenated the oversized part directly into `current` with no size
    check, so it (or the merged result) was later flushed verbatim, exceeding
    chunk_size."""
    intro = "Intro paragraph before the table talks about nothing in particular.\n\n"
    header = "| Col A | Col B | Col C | Col D |\n"
    sep_row = "| --- | --- | --- | --- |\n"
    rows = "".join(
        f"| value-a-{i} | value-b-{i} | value-c-{i} | value-d-{i} |\n" for i in range(120)
    )
    table = header + sep_row + rows
    assert len(table) > 2000, "fixture table must exceed chunk_size to exercise the bug"

    doc = Document(id="d", content=intro + table, source="x", doc_type="md")
    chunks = RecursiveChunker().chunk(doc)

    assert len(chunks) > 1
    assert all(len(c.content) <= 2000 for c in chunks)
    assert [c.metadata["chunk_index"] for c in chunks] == list(range(len(chunks)))
    assert [c.id for c in chunks] == [f"d_{i}" for i in range(len(chunks))]


@pytest.mark.unit
def test_real_markdown_file_chunking_matches_recorded_fingerprint() -> None:
    """Chunks digisearch/ARCHITECTURE.md and pins count + per-chunk hashes. This
    is the byte-identical-behavior proof required by issue #2180: run against
    the old and new implementation and diff the fingerprints.

    digisearch/ARCHITECTURE.md contains three sections (heading blocks with no
    blank line inside) that pre-#2153-fix produced oversized chunks (2999,
    3616, 2149 chars) via the concatenate-into-`current` bug. The fingerprint
    was first recorded post-fix at count 36 (up from 35, as those three
    sections sub-split into within-budget pieces) — and the size assertion
    pins that fixed invariant going forward. Count and hashes were
    re-recorded at 42 for #2201 (Vectorize backend docs added to
    ARCHITECTURE.md), then again at 43 for the #2201 final-review fixes (the
    index-naming-coupling and fetch-all-clamp paragraphs added to the
    Vectorize section), then hashes only (count unchanged at 43) when the
    same #2201 branch corrected the index-naming caveat from "unresolved" to
    "verified 2026-08-11 against the live account", then to count 44 when the
    same branch reworded that caveat again to fix a false claim about
    Cloudflare's docs (advisory naming guidance is stated in prose, not
    silent) — the reworded paragraph pushed the same chunk over the size
    budget and it split into two: the chunker did not change, only the
    fixture content changed, so this fingerprint is expected to be
    regenerated whenever ARCHITECTURE.md's prose changes materially — it is
    not itself a chunker-behavior assertion beyond the ``<= 2000`` size
    invariant.     Hashes only (count unchanged at 44) re-recorded for #2239's
    Cloudflare credential rename (VECTORIZE_ACCOUNT_ID/VECTORIZE_API_TOKEN ->
    CLOUDFLARE_ACCOUNT_ID/CLOUDFLARE_API_TOKEN with legacy fallback) --
    prose-only changes to the Vectorize section and the env var reference table.
    Hashes only again (count still 44) for #2330's CodeRabbit body follow-up:
    the production-inventory paragraph now documents the D1_ACCOUNT_ID /
    D1_API_TOKEN credential fallback chain — fixture prose only.
    Re-recorded at count 46 for CHR-88 / #403 (Chonkie chunking docs + module
    map in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 46) for #2225 embedder-lock note in the Vectorize
    operational section — fixture prose only.
    Hashes only (count still 46) for #2219 Vectorize fail-loud docs — multi-tenant
    / Vectorize filter paragraphs in ARCHITECTURE.md; RecursiveChunker unchanged.
    Hashes only (count still 46) for #2437 Chroma EmbeddingProvider / schema
    versioning docs in §(f) — fixture prose only.
    Re-recorded at count 45 for #1189 (canonical ``pipeline/ingest.py`` docs +
    module map in ARCHITECTURE.md) — fixture prose only; RecursiveChunker
    unchanged.
    Re-recorded at count 46 for #1177 (embed pipeline factory + query.mode
    semantics docs in ARCHITECTURE.md) — fixture prose only; RecursiveChunker
    unchanged.
    Re-recorded at count 47 for #2441 (DIGISEARCH_RERANK_ENABLED / BGE v2-m3
    wiring docs in ARCHITECTURE.md) — fixture prose only; RecursiveChunker
    unchanged.
    Re-recorded at count 48 for #402 (RetrievalBackend protocol + pgvector /
    LightRAG docs in ARCHITECTURE.md) — fixture prose only; RecursiveChunker
    unchanged.
    Re-recorded at count 53 for #3853 (web_search section + searxng sidecar
    docs in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 53) re-recorded for the cloudflare/ directory rename (#3854) plus web_search docs (#3856) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 54 for #3854 Phase 2 Track A (digisearch MCP backend-gate + supervisord docs in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 57 for #3859 (Task 9 web_search docs: recency buckets, rollout-ops rewrite) plus merged develop prose — fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 57) re-recorded for #3871 (tool-only cost-win rewrite + searxng floats-on-latest owner decision in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 58 for #3909 (backend fail-loud + research workspace scoping + raw filter gate docs in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 59 for #3934 (SSRF fetch-guard paragraph in the web_search section + DIGISEARCH_FETCH_ALLOWED_HOSTS env-table row in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 60 for #4055 (POST /ingest/url subsection + URL-ingest clause in the POST /ingest section of ARCHITECTURE.md), re-recorded again over the union with the #4059 module/digisearch sync (Azure workspace-scoping fix prose) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 67 for #4064 (Phase B web-branch ARCH section in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 80 for #4065 (Phase C monitors ARCH section + ops record) — fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 80) re-recorded for #4065 (Phase C docs corrections) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 82 for #4065 (Task 8c EXA adapter + webhook translation docs in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 83 for #4065 (final-review docs touches: exa_adapter.py module-map row + #4123 pin citation in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 93 for #4066 (Phase D websets ARCH section + orchestrator/MCP tool docs in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 96 for #4066 (Phase D live-record block + EXA-shim human-precondition / MCP-driver (#4170) deferral notes + webset env-table rows in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 97 for #4066 (final-review docs wave: wired-webhook-delivery paragraph + library-only v1 enrich scope + live-record wording corrections in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 100 for #4123 (EXA live pin: `exa_adapter.py` module-map
    row + pinned-shapes paragraph in ARCHITECTURE.md) — fixture prose only;
    RecursiveChunker unchanged.
    Re-recorded at count 102 for #4170 (shared webset driver docs:
    `websets/driver.py` module-map row + FastMCP-lifespan / MCP-process-driving
    resolution notes in ARCHITECTURE.md) — fixture prose only; RecursiveChunker
    unchanged.
    Hashes only (count still 102) re-recorded for the #4170 follow-up docs
    correction (per-session MCP lifespan caveat + #4189 citation across
    ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 105 for #4184 (`monitors/provisioning.py` module-map
    rows + EXA provisioning / rotation-refusal / broadened-non-terminal-ack
    docs in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 105) re-recorded for #4189 (per-process
    reference-counted MCP webset driver wording in ARCHITECTURE.md) — fixture
    prose only; RecursiveChunker unchanged.
    Re-recorded at count 107 for #4196 (watch-backend-immutable /
    remote-presence rotation guard / best-effort remote DELETE notes in
    ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 108 for #4196 (server-owned `exa_monitor_id` note
    + `monitor_exa_monitor_id_immutable` row in ARCHITECTURE.md) — fixture
    prose only; RecursiveChunker unchanged.
    Re-recorded at count 109 for #4202 (per-window / per-running-loop webset
    driver install wording in ARCHITECTURE.md) — fixture prose only;
    RecursiveChunker unchanged.
    Hashes only (count still 109) re-recorded for the #4202 fix wave
    (cross-loop install startup guard + the `websets/driver.py` module-map row
    reworded to per-install-window semantics) — fixture prose only;
    RecursiveChunker unchanged.
    Hashes only (count still 109) re-recorded for #4084 (web-branch
    `pages=` single-retrieval-round wording replacing the old double-retrieval
    limitation note in ARCHITECTURE.md) — fixture prose only; RecursiveChunker
    unchanged.
    Re-recorded at count 110 for #4221 (scheduled webset tick driver paragraph
    + monitor pause route/table rows in ARCHITECTURE.md) — fixture prose only;
    RecursiveChunker unchanged.
    Re-recorded at count 111 for #4226 (automated webhook re-delivery paragraph,
    retired deferral entry, and module-map rows in ARCHITECTURE.md) — fixture
    prose only; RecursiveChunker unchanged.
    Hashes only (count still 111) re-recorded for the #4226 review-fix wave
    (re-delivery cap/full-ladder wording in ARCHITECTURE.md) — fixture prose
    only; RecursiveChunker unchanged.
    Hashes only (count still 111) re-recorded for #4234 (shallow-recall paging
    row in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 111) re-recorded for #4192 (web_search provider
    soft-error envelope sentence in ARCHITECTURE.md) — fixture prose only;
    RecursiveChunker unchanged.
    Re-recorded at count 112 for #4241 (offset rows in the EXA web-search table
    + monitors recall-path offset sentence in ARCHITECTURE.md) — fixture prose
    only; RecursiveChunker unchanged.
    Re-recorded at count 113 for the #4241 docs note (EXA hosted Websets API
    subscription surface in ARCHITECTURE.md) — fixture prose only;
    RecursiveChunker unchanged.
    Re-recorded at count 114 for the #4249–#4252 docs wave (C↔D bridge + bridge
    ledger notes, research-mode watch digests, effort-normalized spend scoring,
    and the re-measured anchor receipt pointer in ARCHITECTURE.md) — fixture
    prose only; RecursiveChunker unchanged.
    Hashes only (count still 59) re-recorded for #4063 (hosted search.digithings.ai route note in the REST Endpoints section, including its auth-exempt-allowlist wording fix) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 60 for #4106 (identity-aware rate limiting: the rate-limiting section,
    the /v1/orchestrator_invoke entry, and two env-table rows in ARCHITECTURE.md) — fixture
    prose only; RecursiveChunker unchanged.
    Hashes only (count still 60) re-recorded for #4165 (orchestrator web_search recency_days
    mapping note in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 60) for the hosted-MCP docs pass: the digisearch MCP tool-table rows (digisearch_query -> semantic, digisearch_research_turn -> research_turn) and     the digibot attachment prose in ARCHITECTURE.md — fixture prose only.
    Re-recorded at count 61 for #4246 (MCP tool-table naming corrections plus merged
    develop prose in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 115 for the promotion sync union (module/digisearch <- develop):
    MCP tool-name absorption (`digisearch_web_search` -> `exa_web_search`,
    `digisearch_research_turn` -> `research_turn`) plus conflict-resolution prose in
    ARCHITECTURE.md — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 116 for #4297 (in-house web-search prose edit in
    ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 115) re-recorded for #4306 (the JS workspaces moved to
    apps/ + packages/): three `cloudflare/...` path references in ARCHITECTURE.md became
    `apps/...`, which re-split three chunks without changing their count, so the
    `<= 2000` invariant still holds — fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 116) re-recorded for the chore/sync-digisearch-develop-2
    merge-forward (module/digisearch <- develop): the #4297 in-house web-search prose and
    the #4306 `apps/` + `packages/` path renames blend into the merged ARCHITECTURE.md,
    so three chunk hashes differ while the count and the `<= 2000` invariant hold —
    fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 119 for #4711 (unified web_search provider docs in ARCHITECTURE.md) —
    fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 117 for #4717 (generic Polars table-ops section in
    ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 120 for the develop merge-forward (promotion #4745
    prep): merged ARCHITECTURE.md carries both #4717 and #4711 prose —
    fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 120) re-recorded for #4823 (cross-namespace
    twin-dedupe behavior note in the POST /query section of ARCHITECTURE.md) —
    fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 122 for #4826 (luxalgo market-trackers ingest
    section + url_ingest JSON-helper tree note in ARCHITECTURE.md) — fixture
    prose only; RecursiveChunker unchanged.
    Re-recorded at count 125 for #4849 (luxalgo market-trackers wave-2
    expansion table + trackers_wave2_ingest.py tree note in ARCHITECTURE.md)
    — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 126 for merge of #4849 (luxalgo wave-2, +3) and
    #4856 (twin-identity priority note, +1) prose — fixture prose only;
    RecursiveChunker unchanged.
    Re-recorded at count 127 for #4756 (MultilingualEmbedder provider-table
    row + DIGISEARCH_EMBEDDING_PROVIDER multilingual value in ARCHITECTURE.md)
    — fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 127) re-recorded for this module/digisearch <-
    develop sync: merged ARCHITECTURE.md carries both #4756 multilingual-embedder
    prose and the #4929 digismith→digitrace rename — fixture prose only;
    RecursiveChunker unchanged.
    Hashes only (count still 127) re-recorded for #4756 (model-id provider
    value in ARCHITECTURE.md) — fixture prose only; RecursiveChunker unchanged.
    Hashes only (count still 127) re-recorded for #4973 (grokipedia MCP tool
    rows + module-map / digibot-attach notes in ARCHITECTURE.md) — fixture
    prose only; RecursiveChunker unchanged.
    Hashes only (count still 127) re-recorded for REF-1464 (LuxAlgo trackers
    data-licence classification: the module-map row and the CC0 public-records
    layer note now read CC0-1.0, the licence Security classified against the
    upstream LICENSE file) — fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 128 for the REF-1464 review follow-up (the
    ARCHITECTURE.md trackers section now carries the per-family
    congress-trades/short-volume limits, and the module-map row says
    so). The added prose pushed one chunk over the split boundary, so
    this is a count change as well as a hash re-record; the size
    invariant (max chunk 1997 <= 2000) and RecursiveChunker are unchanged.
    Re-recorded at count 132 for the batch/digiquant fold (REF-3137): the
    ARCHITECTURE.md trackers section now carries HEAD's REF-1307 refusal
    Re-recorded for the develop merge (REF-3137 follow-up): chunk 9 covers
    the /query route docs after #5183/#5045 prose moves — fixture prose only;
    RecursiveChunker unchanged.
    framing plus REF-1464's CC0-1.0 precision and per-family limits — fixture
    prose only; RecursiveChunker unchanged.
    Re-recorded at count 133 for REF-3239 (searxng tag-pin record: the
    "floats on latest" sentences corrected in the web_search sidecar section of
    ARCHITECTURE.md) — chunks 0-111 byte-identical, 112-115 re-chunked by the
    added prose, the 17-chunk tail after them preserved verbatim and in
    order, net +1, max chunk 1994 of the 2000 budget — fixture prose only;
    RecursiveChunker unchanged.
    Hashes only (count still 133) re-recorded for the http_client tree line
    in ARCHITECTURE.md (query helpers removed; format_results_table stays) —
    fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 134 for the REF-2203 ACME census re-cut (PR #5937):
    ARCHITECTURE.md now carries the multi-index fan-out paragraph and the
    trackers-ingest CC0-1.0 row, which added one chunk — fixture prose only;
    RecursiveChunker unchanged.
    Re-recorded at count 135 for REF-4657 (the per-index bge-m3 override prose in the
    Vectorize section and the three env-table rows in ARCHITECTURE.md) —
    fixture prose only; RecursiveChunker unchanged.
    Re-recorded for REF-4602 (PR #5441) merged onto develop: the renamed
    module's prose and develop's newer REF-2203 / REF-4657 paragraphs changed
    the chunk boundaries from index 125 on — count 135, hashes re-recorded —
    fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 136 for REF-3585 (tenant-scoped index section,
    index-name allowlist paragraph and module-map row in ARCHITECTURE.md) —
    fixture prose only; RecursiveChunker unchanged.
    Re-recorded at count 138 for REF-3585 (the ingest rows and the Azure
    single-index limitation in ARCHITECTURE.md) — fixture prose only;
    RecursiveChunker unchanged.

    Frozen since #6751: the input is now ``fixtures/chunker_fingerprint.md``, a
    snapshot of digisearch/ARCHITECTURE.md, so prose edits to the live doc no
    longer re-record this pin. Re-record only when RecursiveChunker changes.

    Exception: re-recorded (hashes only, count still 138) for the #214 legacy-key
    sweep. The snapshot was renamed ``DIG-``→``REF-`` in step with the live docs,
    so 8 of the 138 chunks moved while RecursiveChunker itself did not. Leaving
    the old keys in a snapshot of a document that no longer carries them would
    have been worse than the re-record.
    """
    arch_path = Path(__file__).resolve().parent / "fixtures" / "chunker_fingerprint.md"
    content = arch_path.read_text(encoding="utf-8")
    doc = Document(id="arch", content=content, source=str(arch_path), doc_type="md")
    chunks = RecursiveChunker().chunk(doc)

    assert len(chunks) == 138
    assert all(len(c.content) <= 2000 for c in chunks)
    hashes = [hashlib.sha256(c.content.encode()).hexdigest()[:16] for c in chunks]
    assert hashes == [
        "97d6dbc8aeba1662",
        "a5e3d5fc972070ef",
        "7e6b7b2044358888",
        "cea76b9e90df056e",
        "a08e55912a60920e",
        "e673e138be63fb36",
        "2d89279e6be2ef3c",
        "5e56abec972125d1",
        "5eaa545f6fd87479",
        "c1b340d871d4f198",
        "35bae5b21ed48559",
        "4b248d7f42def28f",
        "5ed382a8f54b00aa",
        "835637cf4772f008",
        "8135b004b65f5e71",
        "0dc944d1f2f84fbf",
        "601b25fe802c685b",
        "a06a6367c5f045a2",
        "c7b7c5126c015722",
        "a94797156eb57efd",
        "58efb49707626f90",
        "cd6a3f2ea2f1a0d0",
        "48f193019781f717",
        "b2016910798a9ca4",
        "a97ff971bc77b148",
        "8d09b13135b889c0",
        "2725c7d48d4faade",
        "bb2fa2b90c61ccb2",
        "bce6ea9103afbf3d",
        "7973399b6e155051",
        "e0ed75d4b266835e",
        "12be2d128694d8bb",
        "a6b1c3726b837288",
        "62e24ed27153c8a1",
        "0ab88c4d28e41b7d",
        "ebd46ff18db018b4",
        "7af3cdc7d42ec69e",
        "a3b047cd3ed1947b",
        "35d304250e94973f",
        "7de224687f0a43ea",
        "8685a691c30714f9",
        "ce691515430dae1f",
        "73d141db4779c6b1",
        "167b81ebf198af11",
        "cd07a7d19166471f",
        "d43b29499a454968",
        "0fdafef266e479fd",
        "4d46ce009fe0a623",
        "1aeab2419bd68c64",
        "d168142221e6f74f",
        "a73404f288469603",
        "c04217b55eeb446e",
        "8f4e8eebefd18c3d",
        "6de35d68bea0e990",
        "c5776a6b47ee3e04",
        "3aed1b59bbde9920",
        "cfa29423e1c162b3",
        "6a63644b4172ab06",
        "ededb80c2b37cacb",
        "ee316e7423bacefa",
        "329e5a341505a1dd",
        "72568219da973da4",
        "de89c8dbadfec2f2",
        "0829e8e08028f967",
        "4741cf750a9a20e6",
        "80578aa2dbbb641d",
        "1f9fe54a7f6c6f25",
        "251b9d95af36661e",
        "4919fce1aa644520",
        "a1c847c4b61b430e",
        "c8935c81b3be7fd1",
        "e0faa8234a76d0e4",
        "a62e91e93bcec9eb",
        "f43d0ada51eca8e3",
        "0bf590b652b0098e",
        "919b1f9a58b35212",
        "5cf91f78fb02b9ba",
        "3a7227218b39ba70",
        "3a83dc1ad17132cd",
        "ef6a144c2e1e109e",
        "f27dfd53b2cda272",
        "d90f1ea6b18577c2",
        "6603c2da6eeb5309",
        "e2b54412efce6ab0",
        "f0439ec87bbd8a5c",
        "b7e1cecf1ef6eb41",
        "06ba55aa13191afa",
        "533d598598a15fa9",
        "ec4e79e9d9714f36",
        "06c67939e09598f9",
        "7027eed499bd04aa",
        "61717abdfc68080c",
        "f5c40564fff17696",
        "e92e969e19149e44",
        "093be204348ac4c4",
        "8c4f082527d91953",
        "548549263c2a7f16",
        "367d6f1945838ddd",
        "2fbb35ca089e6c4e",
        "85cad0d45c341571",
        "d22113bcc2f23495",
        "3ec5f2b1fce1b494",
        "fa14fb0b243b1919",
        "26ca223dcbe8b403",
        "ba9435fba301d832",
        "d3566df46fb1e726",
        "c0e9eb6706ab60cc",
        "e33ebeedada29ae9",
        "c68c6371a8457ff8",
        "112fe01c18768a54",
        "cdf4f0c7a56c56e7",
        "8200c214c753f6dd",
        "2c221fc487c50f69",
        "beb390b4885ad1b9",
        "316ba541e626f685",
        "766d2cae1a246072",
        "81d310410772fb3e",
        "e46749bf5ec8f72a",
        "33c23cc6de00eece",
        "4bc7547f9b3e2e61",
        "f596c7ea50835a6b",
        "a3987db99f2b72c5",
        "e35a024e63e94d4d",
        "e9faecf827139411",
        "625781730bb13b6b",
        "a09792cf7a7ae3dc",
        "001c13b0286cffd2",
        "5668e90c11bf9127",
        "64d4a8d12ef0ee1f",
        "05501c10a3d0de0f",
        "166b840aa01714e1",
        "6ffeafba73e75348",
        "79ae674b8661ea64",
        "fc586dc7c2348d1e",
        "ac8dbe83a57bf4f4",
        "8b8c754092fe534f",
        "059d9ccf5c138f8c",
        "22f9d694bae83638",
    ]
