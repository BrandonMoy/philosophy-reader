"""Deterministic chunking (FR-005, research R5) and short-chunk batching."""

from philreader.segment.chunking import ChunkingConfig, chunk_block, plan_batches
from philreader.segment.sentences import load_abbreviations, segment
from tests.conftest import ROOT, TEXTS

CFG = ChunkingConfig()  # defaults equal the philosophy profile's [chunking] table
ABBR = load_abbreviations(ROOT / "profiles" / "philosophy" / "abbreviations.txt")


def sentence(words, tag="Word"):
    return " ".join(f"{tag}{i}" for i in range(words - 1)) + " end."


def make_text(word_counts):
    return " ".join(sentence(n) for n in word_counts)


def spans_of(text):
    return segment(text, ABBR)


def assert_cover(chunks, n):
    expected = 0
    for c in chunks:
        assert c.first == expected
        assert c.last >= c.first
        expected = c.last + 1
    assert expected == n


def test_config_defaults_match_profile(profile):
    assert ChunkingConfig.from_profile(profile.chunking) == CFG
    assert CFG.split_over_words == 250
    assert (CFG.group_min_sentences, CFG.group_max_sentences) == (2, 4)
    assert CFG.group_target_words == (90, 180)


def test_short_paragraph_is_one_chunk():
    text = make_text([30, 40, 50, 60, 70])  # 250 words exactly
    spans = spans_of(text)
    chunks = chunk_block(text, spans, CFG)
    assert len(chunks) == 1
    assert (chunks[0].first, chunks[0].last, chunks[0].part_of_split) == (0, 4, False)


def test_long_paragraph_split_into_groups():
    counts = [40] * 10  # 400 words
    text = make_text(counts)
    spans = spans_of(text)
    assert len(spans) == 10
    chunks = chunk_block(text, spans, CFG)
    assert len(chunks) > 1
    assert all(c.part_of_split for c in chunks)
    assert_cover(chunks, 10)
    for c in chunks:
        n = c.last - c.first + 1
        assert 2 <= n <= 4
        words = sum(counts[c.first:c.last + 1])
        assert words <= 180


def test_trailing_single_sentence_merges_backward():
    counts = [60, 60, 60, 60, 60]  # 300 words; greedy gives [3]? then [2]... check single merge
    text = make_text(counts)
    chunks = chunk_block(text, spans_of(text), CFG)
    assert_cover(chunks, 5)
    assert all(c.last - c.first + 1 >= 2 for c in chunks)

    counts = [90, 90, 90]  # 270 words: [2] + [1] -> merged into one group of 3
    text = make_text(counts)
    chunks = chunk_block(text, spans_of(text), CFG)
    assert [(c.first, c.last) for c in chunks] == [(0, 2)]
    assert chunks[0].part_of_split is True


def test_single_huge_sentence_cannot_split():
    text = sentence(300)
    chunks = chunk_block(text, spans_of(text), CFG)
    assert [(c.first, c.last, c.part_of_split) for c in chunks] == [(0, 0, False)]


def test_deterministic():
    text = make_text([25, 70, 33, 81, 12, 64, 90, 41, 15])
    a = chunk_block(text, spans_of(text), CFG)
    b = chunk_block(text, spans_of(text), CFG)
    assert a == b


def test_fixture_paragraphs_cover_all_sentences():
    for path in TEXTS.glob("*.txt"):
        for para in path.read_text(encoding="utf-8").split("\n\n"):
            if not para.strip():
                continue
            spans = spans_of(para)
            chunks = chunk_block(para, spans, CFG)
            assert_cover(chunks, len(spans))
            if len(para.split()) <= 250:
                assert len(chunks) == 1


def test_short_chunk_batching():
    # word counts per chunk in unit order
    words = [10, 20, 30, 200, 5, 5, 5, 5, 5, 5, 39, 100]
    batches = plan_batches(words, CFG)
    assert batches == [[0, 1, 2], [3], [4, 5, 6, 7, 8], [9, 10], [11]]
    # Every chunk appears exactly once, in order; batching never merges chunks.
    assert [i for b in batches for i in b] == list(range(len(words)))


def test_batching_respects_total_under_300():
    words = [39, 39, 39, 39, 39]
    assert plan_batches(words, CFG) == [[0, 1, 2, 3, 4]]  # 195 < 300
    cfg = ChunkingConfig(batch_short_under_words=100, batch_max_chunks=5)
    assert plan_batches([99, 99, 99, 99], cfg) == [[0, 1, 2], [3]]  # 297 < 300; 396 not
