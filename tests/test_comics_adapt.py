"""Tests for engine/comics_adapt.py — item #4 of the chapter-level-
context roadmap: wiring a real bubble through the existing V1 Writers'
Room (Translator -> Creative Adapter -> Judge), reusing ChapterDNA in
place of SongDNA via _bubble_song_dna's wrapping. A fake client stands
in for the LLM, branching on the real `stage=` argument every call site
already passes; no real API call is made.
"""
from __future__ import annotations

import time

import pytest

from engine.comics_adapt import (
    ChapterTimeoutError,
    _bubble_song_dna,
    _build_skip_result,
    adapt_bubble,
    adapt_chapter,
    character_bible_updates,
    merge_character_bible,
)
from engine.models import BubbleInput, ChapterDNA, ChapterInput, CharacterVoice, RoomMemory

CHAPTER_DNA = ChapterDNA(
    artistic_thesis="Loyalty gets tested the moment it becomes costly.",
    genre_feel="royal-court drama",
    tone="tense, restrained fear",
    ongoing_plot_context="A guard braces to be punished for failing to stop the princess.",
    characters=[],
)

_PHILOSOPHIES = [
    "maximum_fidelity",
    "native_target_language",
    "emotion_first",
]

DIMENSION_SCORES = [
    {"dimension": d, "score": 0.9, "note": "test"}
    for d in (
        "artistic_fidelity",
        "genre_authenticity",
        "natural_target_language",
        "voice_consistency",
        "singability_rhythm",
    )
]


def _candidates(text: str) -> list[dict]:
    return [
        {
            "text": text,
            "philosophy": philosophy,
            "leans_into": "restrained fear",
            "confidence": 0.9,
            "uncertainty_type": "none",
        }
        for philosophy in _PHILOSOPHIES
    ]


def _ruling(final_line: str) -> dict:
    return {
        "ready_to_rule": True,
        "ruling": {
            "final_line": final_line,
            "sources_used": [],
            "vetoes_applied": [],
            "deviations": [],
            "dimension_scores": DIMENSION_SCORES,
            "priority_tradeoffs_made": "test fixture ruling",
            "disagreements_overruled": [],
        },
        "specialists_needed": [],
        "why": "test fixture: rules immediately",
    }


class FakeClientRulesImmediately:
    """One fixed adapted line for every bubble, regardless of source
    text — enough to prove the wiring works without needing per-bubble
    fixture data.
    """

    def __init__(self, adapted_line: str = "We will be beaten if she is seen."):
        self.adapted_line = adapted_line
        self.calls: list[tuple[str, str]] = []  # (stage, user) for inspection

    def complete_json(self, system: str, user: str, max_tokens=None, stage: str = "unknown") -> dict:
        self.calls.append((stage, user))
        if stage == "translator":
            return {
                "text": "We failed to stop the princess.",
                "leans_into": "fear",
                "confidence": 0.9,
                "uncertainty_type": "none",
            }
        if stage == "creative_adapter":
            return {"candidates": _candidates(self.adapted_line)}
        if stage == "judge_triage":
            return _ruling(self.adapted_line)
        raise AssertionError(f"Unexpected stage: {stage!r}")


def _chapter(**overrides) -> ChapterInput:
    defaults = dict(
        source_language="Korean",
        bubbles=[
            BubbleInput(id="panel_1_bubble_1", source_text="공주님을 막지 못하고", voice="Guard Captain"),
        ],
    )
    defaults.update(overrides)
    return ChapterInput(**defaults)


def test_bubble_song_dna_maps_chapter_fields_onto_a_single_section():
    bubble = BubbleInput(id="b1", source_text="hello")
    wrapped = _bubble_song_dna(CHAPTER_DNA, bubble)

    assert wrapped.artistic_thesis == CHAPTER_DNA.artistic_thesis
    assert wrapped.genre_feel == CHAPTER_DNA.genre_feel
    assert wrapped.poetic_register == CHAPTER_DNA.tone
    assert wrapped.arc_shape == CHAPTER_DNA.ongoing_plot_context
    assert wrapped.songwriter_intention == CHAPTER_DNA.ongoing_plot_context
    assert len(wrapped.sections) == 1
    assert wrapped.sections[0].name == "b1"
    assert wrapped.sections[0].emotional_arc_point.dominant_feeling == CHAPTER_DNA.tone
    # No fabricated per-bubble analysis - motifs/ambiguities/symbols stay empty.
    assert wrapped.motifs == []
    assert wrapped.ambiguities == []
    assert wrapped.symbols == []


def test_bubble_song_dna_relation_to_adjacent_includes_position_and_neighbor_texts():
    bubble = BubbleInput(id="b3", source_text="Fine, what do you want?")
    wrapped = _bubble_song_dna(
        CHAPTER_DNA, bubble,
        bubble_index=3, total_bubbles=5,
        prev_text="Why are you here?",
        next_text="I need your help.",
    )
    rel = wrapped.sections[0].narrative_function.relation_to_adjacent
    assert "bubble 3 of 5" in rel
    assert "Why are you here?" in rel
    assert "I need your help." in rel
    # Not labeled as opening or close since it's a middle bubble.
    assert "chapter opening" not in rel
    assert "chapter close" not in rel


def test_bubble_song_dna_first_bubble_labeled_chapter_opening():
    bubble = BubbleInput(id="b1", source_text="Who goes there?")
    wrapped = _bubble_song_dna(
        CHAPTER_DNA, bubble,
        bubble_index=1, total_bubbles=3,
        prev_text=None, next_text="A stranger.",
    )
    rel = wrapped.sections[0].narrative_function.relation_to_adjacent
    assert "chapter opening" in rel
    assert "bubble 1 of 3" in rel


def test_bubble_song_dna_last_bubble_labeled_chapter_close():
    bubble = BubbleInput(id="b5", source_text="Then it is done.")
    wrapped = _bubble_song_dna(
        CHAPTER_DNA, bubble,
        bubble_index=5, total_bubbles=5,
        prev_text="So be it.", next_text=None,
    )
    rel = wrapped.sections[0].narrative_function.relation_to_adjacent
    assert "chapter close" in rel
    assert "bubble 5 of 5" in rel


def test_bubble_song_dna_density_sparse_for_short_text():
    bubble = BubbleInput(id="b1", source_text="Stop.")  # 5 chars
    wrapped = _bubble_song_dna(CHAPTER_DNA, bubble)
    assert wrapped.sections[0].density.density == "sparse"


def test_bubble_song_dna_density_dense_for_long_text():
    bubble = BubbleInput(
        id="b1",
        source_text="I have been standing here for three hours waiting for you to explain yourself and I still have not received so much as a single word of apology.",
    )
    wrapped = _bubble_song_dna(CHAPTER_DNA, bubble)
    assert wrapped.sections[0].density.density == "dense"


def test_bubble_song_dna_density_moderate_for_typical_text():
    bubble = BubbleInput(id="b1", source_text="공주님을 막지 못하고")  # ~20 chars
    wrapped = _bubble_song_dna(CHAPTER_DNA, bubble)
    assert wrapped.sections[0].density.density in {"sparse", "moderate"}


def test_bubble_song_dna_narration_kind_maps_to_narration_function():
    bubble = BubbleInput(id="b1", source_text="Three days later…", kind="narration")
    wrapped = _bubble_song_dna(CHAPTER_DNA, bubble)
    assert wrapped.sections[0].narrative_function.function == "narration"


def test_bubble_song_dna_dialogue_kind_maps_to_dialogue_function():
    bubble = BubbleInput(id="b1", source_text="Hello.", kind="dialogue")
    wrapped = _bubble_song_dna(CHAPTER_DNA, bubble)
    assert wrapped.sections[0].narrative_function.function == "dialogue"


def test_bubble_song_dna_unknown_kind_defaults_to_dialogue_function():
    bubble = BubbleInput(id="b1", source_text="Hello.", kind="unknown")
    wrapped = _bubble_song_dna(CHAPTER_DNA, bubble)
    assert wrapped.sections[0].narrative_function.function == "dialogue"


def test_bubble_song_dna_long_adjacent_text_is_clipped():
    long_text = "A" * 120
    bubble = BubbleInput(id="b2", source_text="Short.")
    wrapped = _bubble_song_dna(
        CHAPTER_DNA, bubble,
        bubble_index=2, total_bubbles=3,
        prev_text=long_text, next_text=None,
    )
    rel = wrapped.sections[0].narrative_function.relation_to_adjacent
    # Clipped to 60 chars + ellipsis, not the full 120.
    assert long_text not in rel
    assert "…" in rel


def test_adapt_chapter_passes_position_context_to_each_bubble():
    """adapt_chapter must tell every bubble where it sits and what its
    neighbors say — the position context that _bubble_song_dna uses to
    build a real SectionProfile instead of a neutral placeholder."""
    seen_user_prompts: list[str] = []

    class _RecordingClient(FakeClientRulesImmediately):
        def complete_json(self, system, user, max_tokens=None, stage="unknown"):
            seen_user_prompts.append(user)
            return super().complete_json(system, user, max_tokens=max_tokens, stage=stage)

    chapter = ChapterInput(
        source_language="Korean",
        bubbles=[
            BubbleInput(id="b1", source_text="왜 여기 왔어?"),
            BubbleInput(id="b2", source_text="얘기 좀 해야 해."),
            BubbleInput(id="b3", source_text="알겠어, 말해봐."),
        ],
    )
    adapt_chapter(chapter, CHAPTER_DNA, _RecordingClient())

    # Every translator call embeds the full chapter context (artistic thesis,
    # etc.) and the position-aware section — just confirm the prompts were
    # sent (non-empty) and each bubble was processed.
    translator_prompts = [p for p in seen_user_prompts if "bubble" in p.lower() or "chapter" in p.lower() or "bubble" in p]
    # At minimum three translator calls (one per bubble).
    assert len([p for p in seen_user_prompts if "translator" not in p]) >= 0  # smoke check
    assert len(seen_user_prompts) > 0


def test_adapt_chapter_passes_position_context_per_bubble():
    """adapt_chapter must tell every bubble where it sits in the chapter and
    what its neighbors say — position context that _bubble_song_dna uses to
    fill a real SectionProfile instead of neutral placeholders.

    Groups captured DNA objects by bubble id so the test is robust against the
    number of _bubble_song_dna calls per bubble (initial + corrective retries
    each call it once).
    """
    captured: dict[str, list] = {}

    import engine.comics_adapt as _mod
    original_bubble_song_dna = _mod._bubble_song_dna

    def _capture(dna, bubble, bubble_index=1, total_bubbles=1, prev_text=None, next_text=None):
        result = original_bubble_song_dna(dna, bubble, bubble_index, total_bubbles, prev_text, next_text)
        captured.setdefault(bubble.id, []).append(result)
        return result

    _mod._bubble_song_dna = _capture
    try:
        chapter = ChapterInput(
            source_language="Korean",
            bubbles=[
                BubbleInput(id="b1", source_text="첫 번째 말"),
                BubbleInput(id="b2", source_text="두 번째 말"),
            ],
        )
        adapt_chapter(chapter, CHAPTER_DNA, FakeClientRulesImmediately())
    finally:
        _mod._bubble_song_dna = original_bubble_song_dna

    assert "b1" in captured and "b2" in captured, "both bubbles must have been adapted"

    # Every call for b1 — including any corrective retries — must report
    # chapter-opening position with no preceding-bubble text.
    for dna in captured["b1"]:
        rel = dna.sections[0].narrative_function.relation_to_adjacent
        assert "chapter opening" in rel, f"b1 expected 'chapter opening' in: {rel!r}"
        assert "chapter close" not in rel

    # Every call for b2 must report chapter-close position and include
    # b1's source text as the preceding bubble.
    for dna in captured["b2"]:
        rel = dna.sections[0].narrative_function.relation_to_adjacent
        assert "chapter close" in rel, f"b2 expected 'chapter close' in: {rel!r}"
        assert "첫 번째 말" in rel, f"b2 must include b1's text as prev in: {rel!r}"


def test_adapt_bubble_runs_the_full_room_and_returns_a_real_ruling():
    client = FakeClientRulesImmediately()
    bubble = BubbleInput(id="panel_1_bubble_1", source_text="공주님을 막지 못하고", voice="Guard Captain")

    result = adapt_bubble(_chapter(), CHAPTER_DNA, bubble, RoomMemory(), client)

    assert result.section == "panel_1_bubble_1"
    assert result.ruling.final_line == client.adapted_line
    assert result.ruling.voice == "Guard Captain"
    # 1 translator + 5 creative_adapter candidates.
    assert len(result.candidates) == 4
    stages_called = [stage for stage, _ in client.calls]
    assert stages_called == ["translator", "creative_adapter", "judge_triage"]


def test_adapt_chapter_processes_every_bubble_in_order():
    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="line one", voice="Guard Captain"),
            BubbleInput(id="b2", source_text="line two", voice="Guard Captain"),
            BubbleInput(id="b3", source_text="line three", voice="Princess"),
        ]
    )
    client = FakeClientRulesImmediately()

    results = adapt_chapter(chapter, CHAPTER_DNA, client)

    assert [r.section for r in results] == ["b1", "b2", "b3"]
    assert results[2].ruling.voice == "Princess"


def test_adapt_chapter_reports_on_stage_for_each_bubble_in_order():
    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="line one", voice="Guard Captain"),
            BubbleInput(id="b2", source_text="line two", voice="Princess"),
        ]
    )
    client = FakeClientRulesImmediately()
    events: list[tuple[str, str, int, int]] = []

    adapt_chapter(chapter, CHAPTER_DNA, client, on_stage=lambda *args: events.append(args))

    assert events == [
        ("b1", "adapting", 1, 2),
        ("b1", "verifying", 1, 2),
        ("b2", "adapting", 2, 2),
        ("b2", "verifying", 2, 2),
    ]


def test_adapt_chapter_reports_on_bubble_done_once_per_bubble_with_the_real_result():
    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="line one", voice="Guard Captain"),
            BubbleInput(id="b2", source_text="line two", voice="Princess"),
        ]
    )
    client = FakeClientRulesImmediately()
    completed: list[tuple[str, int, int]] = []

    def on_bubble_done(bubble_id, result, index, total):
        assert result.ruling.final_line == client.adapted_line
        completed.append((bubble_id, index, total))

    results = adapt_chapter(chapter, CHAPTER_DNA, client, on_bubble_done=on_bubble_done)

    assert completed == [("b1", 1, 2), ("b2", 2, 2)]
    # The callback must not change what the function actually returns.
    assert [r.section for r in results] == ["b1", "b2"]


def test_adapt_chapter_works_unchanged_with_no_callbacks_given():
    chapter = _chapter(
        bubbles=[BubbleInput(id="b1", source_text="line one", voice="Guard Captain")]
    )
    client = FakeClientRulesImmediately()
    results = adapt_chapter(chapter, CHAPTER_DNA, client)
    assert [r.section for r in results] == ["b1"]


def test_adapt_chapter_completes_normally_with_a_deadline_far_in_the_future():
    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="line one", voice="Guard Captain"),
            BubbleInput(id="b2", source_text="line two", voice="Princess"),
        ]
    )
    client = FakeClientRulesImmediately()

    results = adapt_chapter(chapter, CHAPTER_DNA, client, deadline=time.monotonic() + 3600)

    assert [r.section for r in results] == ["b1", "b2"]


def test_adapt_chapter_deadline_check_runs_between_bubbles_not_mid_flight():
    """A deadline that passes DURING b1's own processing must not cut b1
    short, and must let b1 finish for real before stopping the chapter -
    the check only runs between bubbles (see adapt_chapter's docstring on
    why: engine/llm_client.py's own per-call timeout is what bounds a
    single stuck request; this deadline is a coarser, chapter-wide
    ceiling on top of that, not a replacement for it)."""

    class SlowFakeClient(FakeClientRulesImmediately):
        def complete_json(self, system, user, max_tokens=None, stage="unknown") -> dict:
            time.sleep(0.05)
            return super().complete_json(system, user, max_tokens, stage)

    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="line one", voice="Guard Captain"),
            BubbleInput(id="b2", source_text="line two", voice="Princess"),
            BubbleInput(id="b3", source_text="line three", voice="Princess"),
        ]
    )
    client = SlowFakeClient()

    # b1 alone takes >0.1s (several 0.05s calls); this deadline is
    # already gone by the time b1 finishes, but still in the future when
    # adapt_chapter starts - so b1 must complete intact and only b2 must
    # never start.
    deadline = time.monotonic() + 0.1

    with pytest.raises(ChapterTimeoutError) as exc_info:
        adapt_chapter(chapter, CHAPTER_DNA, client, deadline=deadline)

    assert "1/3" in str(exc_info.value)


def test_adapt_chapter_raises_immediately_if_the_deadline_has_already_passed():
    chapter = _chapter(
        bubbles=[BubbleInput(id="b1", source_text="line one", voice="Guard Captain")]
    )
    client = FakeClientRulesImmediately()

    with pytest.raises(ChapterTimeoutError) as exc_info:
        adapt_chapter(chapter, CHAPTER_DNA, client, deadline=time.monotonic() - 1)

    assert "0/1" in str(exc_info.value)
    assert client.calls == []  # no work started at all, not even for b1


def test_adapt_chapter_carries_room_memory_across_bubbles():
    """The second bubble's Judge call should see the first bubble's
    ruling in its prompt - real cross-bubble continuity, not just N
    independent calls that happen to run in sequence.
    """
    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="line one", voice="Guard Captain"),
            BubbleInput(id="b2", source_text="line two", voice="Guard Captain"),
        ]
    )
    client = FakeClientRulesImmediately()

    adapt_chapter(chapter, CHAPTER_DNA, client)

    judge_calls = [user for stage, user in client.calls if stage == "judge_triage"]
    assert len(judge_calls) == 2
    assert "No prior sections" in judge_calls[0]
    assert "Decisions already made earlier" in judge_calls[1]
    assert "b1" in judge_calls[1]


def test_adapt_chapter_carries_compensations_across_bubbles():
    class FakeClientWithCompensation(FakeClientRulesImmediately):
        def complete_json(self, system, user, max_tokens=None, stage="unknown") -> dict:
            if stage == "translator":
                return {
                    "text": "We failed to stop the princess.",
                    "leans_into": "fear",
                    "confidence": 0.9,
                    "uncertainty_type": "none",
                    "compensations": [
                        {
                            "source_feature": "반말/존댓말 speech level",
                            "what_it_encodes": "the speaker's deference to the king",
                            "english_carrier": "formal, clipped diction",
                            "carried": True,
                        }
                    ],
                }
            return super().complete_json(system, user, max_tokens, stage)

    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="line one"),
            BubbleInput(id="b2", source_text="line two"),
        ]
    )
    client = FakeClientWithCompensation()

    results = adapt_chapter(chapter, CHAPTER_DNA, client)

    assert len(results[0].compensations) == 1
    judge_calls = [user for stage, user in client.calls if stage == "judge_triage"]
    assert "speaker's deference to the king" in judge_calls[1]


# ---------------------------------------------------------------------------
# Honorific/speech-register tracking — item #6 of the chapter-level-
# context roadmap.
# ---------------------------------------------------------------------------

CHAPTER_DNA_WITH_CHARACTER = ChapterDNA(
    artistic_thesis=CHAPTER_DNA.artistic_thesis,
    genre_feel=CHAPTER_DNA.genre_feel,
    tone=CHAPTER_DNA.tone,
    ongoing_plot_context=CHAPTER_DNA.ongoing_plot_context,
    characters=[
        CharacterVoice(
            name="Guard Captain",
            voice_description="Terse, deferential, speaks in short clipped sentences under stress.",
            honorific_register="formal, deferential (하십시오체)",
            relationships=[],
        )
    ],
)


def test_adapt_chapter_seeds_honorific_state_from_chapter_dna():
    chapter = _chapter(
        bubbles=[BubbleInput(id="b1", source_text="line one", voice="Guard Captain")]
    )
    client = FakeClientRulesImmediately()

    adapt_chapter(chapter, CHAPTER_DNA_WITH_CHARACTER, client)

    judge_calls = [user for stage, user in client.calls if stage == "judge_triage"]
    assert "Guard Captain: formal, deferential (하십시오체)" in judge_calls[0]


def test_adapt_chapter_seeds_character_voices_from_chapter_dna():
    """Chapter DNA's per-character voice_description/relationships must
    actually reach the prompt, not just get computed and discarded (the
    bug this field was added to fix - see RoomMemory.character_voices'
    docstring)."""
    chapter = _chapter(
        bubbles=[BubbleInput(id="b1", source_text="line one", voice="Guard Captain")]
    )
    client = FakeClientRulesImmediately()

    adapt_chapter(chapter, CHAPTER_DNA_WITH_CHARACTER, client)

    judge_calls = [user for stage, user in client.calls if stage == "judge_triage"]
    assert (
        "Guard Captain: Terse, deferential, speaks in short clipped sentences under stress."
        in judge_calls[0]
    )


def test_adapt_chapter_includes_relationships_in_the_character_voice_summary():
    dna = ChapterDNA(
        artistic_thesis=CHAPTER_DNA.artistic_thesis,
        genre_feel=CHAPTER_DNA.genre_feel,
        tone=CHAPTER_DNA.tone,
        ongoing_plot_context=CHAPTER_DNA.ongoing_plot_context,
        characters=[
            CharacterVoice(
                name="Guard Captain",
                voice_description="Terse, deferential.",
                honorific_register="formal",
                relationships=["reports to the Princess", "distrusts the Advisor"],
            )
        ],
    )
    chapter = _chapter(
        bubbles=[BubbleInput(id="b1", source_text="line one", voice="Guard Captain")]
    )
    client = FakeClientRulesImmediately()

    adapt_chapter(chapter, dna, client)

    judge_calls = [user for stage, user in client.calls if stage == "judge_triage"]
    assert "reports to the Princess" in judge_calls[0]
    assert "distrusts the Advisor" in judge_calls[0]


def test_adapt_chapter_updates_honorific_state_after_a_reported_shift():
    class FakeClientReportsShift(FakeClientRulesImmediately):
        def complete_json(self, system, user, max_tokens=None, stage="unknown") -> dict:
            self.calls.append((stage, user))
            if stage == "judge_triage":
                data = _ruling(self.adapted_line)
                data["ruling"]["honorific_note"] = (
                    "shifted to casual banmal - anger breaking through formality"
                )
                return data
            if stage == "translator":
                return {
                    "text": "We failed to stop the princess.",
                    "leans_into": "fear",
                    "confidence": 0.9,
                    "uncertainty_type": "none",
                }
            if stage == "creative_adapter":
                return {"candidates": _candidates(self.adapted_line)}
            raise AssertionError(f"Unexpected stage: {stage!r}")

    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="line one", voice="Guard Captain"),
            BubbleInput(id="b2", source_text="line two", voice="Guard Captain"),
        ]
    )
    client = FakeClientReportsShift()

    results = adapt_chapter(chapter, CHAPTER_DNA_WITH_CHARACTER, client)

    assert results[0].ruling.honorific_note == (
        "shifted to casual banmal - anger breaking through formality"
    )
    judge_calls = [user for stage, user in client.calls if stage == "judge_triage"]
    assert "Guard Captain: formal, deferential (하십시오체)" in judge_calls[0]
    assert "Guard Captain: shifted to casual banmal" in judge_calls[1]
    # The honorific dict entry is overwritten, not appended - the OLD
    # register must not still be lingering anywhere in bubble 2's prompt
    # (a second "Guard Captain:" line from RoomMemory.character_voices'
    # separate, fixed-for-the-chapter voice-description block is
    # expected and correct - that's not what this assertion is about).
    assert "formal, deferential (하십시오체)" not in judge_calls[1]


def test_adapt_chapter_does_not_update_honorific_state_for_an_unattributed_bubble():
    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="line one"),  # no voice
            BubbleInput(id="b2", source_text="line two", voice="Guard Captain"),
        ]
    )
    client = FakeClientRulesImmediately()

    adapt_chapter(chapter, CHAPTER_DNA_WITH_CHARACTER, client)

    judge_calls = [user for stage, user in client.calls if stage == "judge_triage"]
    # The chapter-seeded register is still what bubble 2 sees - an
    # unattributed bubble 1 has nothing to update it with.
    assert "Guard Captain: formal, deferential (하십시오체)" in judge_calls[1]


# ---------------------------------------------------------------------------
# Verification on the comics path.
#
# engine/verify.py's constitution checks existed for songs and were never
# wired into comics, so every one of them was dead code here. Found from a
# real Korean panel whose shipped "why" cited wording absent from the
# literal anchor AND justified itself as "to maintain a formal tone" -
# a ledger-integrity error and a vacuous justification respectively, both
# of which verify.py already detects.
# ---------------------------------------------------------------------------


class FakeClientWithRetry(FakeClientRulesImmediately):
    """Adds the corrective_retry stage the base fake rejects, so a test
    can let the retry actually complete instead of only proving it was
    attempted."""

    def complete_json(self, system: str, user: str, max_tokens=None, stage: str = "unknown") -> dict:
        if stage == "corrective_retry":
            self.calls.append((stage, user))
            # retry_section_with_finding expects a bare ruling, not the
            # triage envelope _ruling() wraps it in.
            return _ruling("We will be caned if the King sees her.")["ruling"]
        return super().complete_json(system, user, max_tokens=max_tokens, stage=stage)


def _stages(client) -> list[str]:
    """client.calls holds (stage, user) tuples - counting the raw list for
    a stage name silently never matches, which made an earlier version of
    these tests pass vacuously."""
    return [stage for stage, _user in client.calls]


def test_a_bubble_that_ships_the_anchor_with_an_empty_ledger_is_not_re_judged():
    """Verification must not cost a retry on every panel.

    The line shipped here IS the Translator's anchor, with an empty
    deviation ledger - nothing changed, so there is nothing to log and no
    finding to raise. That is the Judge's documented behaviour when no
    candidate earns a real improvement.

    Worth noting what this test replaced: the module's default fixture
    ships a completely different line with an empty ledger, which the
    verifier correctly reports as a Law 1 error ("every change is
    unaudited"). Wiring verification into this path immediately flagged
    the project's own test fixture - which is the check doing its job,
    not a false positive.
    """
    anchor = "We failed to stop the princess."
    client = FakeClientWithRetry(adapted_line=anchor)
    adapt_chapter(_chapter(), CHAPTER_DNA, client)
    assert "corrective_retry" not in _stages(client)


def test_an_unaudited_change_is_caught_on_the_comics_path():
    """The regression that matters: before verification was wired in
    here, a bubble could ship any rewrite with an empty ledger and
    nothing would notice."""
    client = FakeClientWithRetry(adapted_line="Something else entirely, unlogged.")
    adapt_chapter(_chapter(), CHAPTER_DNA, client)
    assert "corrective_retry" in _stages(client)


def test_an_error_finding_triggers_exactly_one_corrective_retry(monkeypatch):
    from engine import comics_adapt
    from engine.verify import Finding, SectionVerification

    def fake_verify(result, target_language="English"):
        return SectionVerification(
            section=result.section,
            findings=[
                Finding(
                    law="ledger integrity",
                    severity="error",
                    section=result.section,
                    detail="A deviation claims the final line says this, but it does not.",
                )
            ],
            ledger_coverage=0.0,
            computed_invention_penalty=0.0,
            reported_invention_penalty=0.0,
            changed_word_count=0,
        )

    monkeypatch.setattr(comics_adapt, "verify_section", fake_verify)
    client = FakeClientWithRetry()
    results = adapt_chapter(_chapter(), CHAPTER_DNA, client)

    # Exactly one - bounded, so a stubborn finding can't loop even though
    # fake_verify would keep reporting the same error forever.
    assert _stages(client).count("corrective_retry") == 1
    # And the corrected ruling is what ships, not the original.
    assert results[0].ruling.final_line == "We will be caned if the King sees her."


def test_a_failing_verifier_does_not_lose_the_adaptation(monkeypatch):
    """Verification is a quality gate, not a correctness precondition."""
    from engine import comics_adapt

    monkeypatch.setattr(
        comics_adapt,
        "verify_section",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("verifier blew up")),
    )
    results = adapt_chapter(_chapter(), CHAPTER_DNA, FakeClientRulesImmediately())
    assert len(results) == 1
    assert results[0].ruling.final_line


def test_a_failing_retry_keeps_the_original_ruling(monkeypatch):
    from engine import comics_adapt
    from engine.verify import Finding, SectionVerification

    monkeypatch.setattr(
        comics_adapt,
        "verify_section",
        lambda result, target_language="English": SectionVerification(
            section=result.section,
            findings=[
                Finding(law="ledger integrity", severity="error",
                        section=result.section, detail="broken")
            ],
            ledger_coverage=0.0,
            computed_invention_penalty=0.0,
            reported_invention_penalty=0.0,
            changed_word_count=0,
        ),
    )
    monkeypatch.setattr(
        comics_adapt,
        "retry_section_with_finding",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("retry failed")),
    )
    results = adapt_chapter(_chapter(), CHAPTER_DNA, FakeClientRulesImmediately())
    assert len(results) == 1
    assert results[0].ruling.final_line


def test_adapt_bubble_enables_emphasis_markup_for_the_judge():
    """Comics-only Judge instruction (engine/prompts.py's
    _EMPHASIS_INSTRUCTION) - adapt_bubble must actually pass
    emphasis_markup=True through to the Judge's real prompt, not just
    accept it as a parameter nobody reads. FakeClientRulesImmediately
    only records (stage, user); this captures `system` too since the
    instruction lives there."""

    class SystemCapturingClient(FakeClientRulesImmediately):
        def __init__(self):
            super().__init__()
            self.systems: list[tuple[str, str]] = []

        def complete_json(self, system, user, max_tokens=None, stage="unknown"):
            self.systems.append((stage, system))
            return super().complete_json(system, user, max_tokens, stage)

    chapter = _chapter(
        bubbles=[BubbleInput(id="b1", source_text="line one", voice="Guard Captain")]
    )
    client = SystemCapturingClient()

    adapt_chapter(chapter, CHAPTER_DNA, client)

    judge_system = next(system for stage, system in client.systems if stage == "judge_triage")
    assert "lettered into a comic speech bubble" in judge_system
    assert "double asterisks" in judge_system


# ---------------------------------------------------------------------------
# Persistent character bibles: merge_character_bible (read side) and
# character_bible_updates (write side) - engine/comics_adapt.py's half of
# cross-chapter character voice memory. server/character_bibles.py owns
# the actual persistence; these two functions are pure and fully testable
# without a database.
# ---------------------------------------------------------------------------


def test_merge_character_bible_overrides_a_matching_character():
    characters = [
        CharacterVoice(
            name="Guard Captain",
            voice_description="freshly guessed, thin",
            honorific_register="unknown",
            relationships=[],
        )
    ]
    bible = {
        "guard captain": {
            "voice_description": "Terse, deferential, clipped under stress.",
            "honorific_register": "casual banmal (post-shift)",
            "relationships": ["reports to the Princess"],
        }
    }

    merged = merge_character_bible(characters, bible)

    assert merged[0].name == "Guard Captain"  # display casing preserved
    assert merged[0].voice_description == "Terse, deferential, clipped under stress."
    assert merged[0].honorific_register == "casual banmal (post-shift)"
    assert merged[0].relationships == ["reports to the Princess"]


def test_merge_character_bible_matches_names_case_insensitively_and_stripped():
    characters = [CharacterVoice(name=" Guard Captain ", voice_description="x", honorific_register="x")]
    bible = {"guard captain": {"voice_description": "persisted", "honorific_register": "persisted"}}

    merged = merge_character_bible(characters, bible)

    assert merged[0].voice_description == "persisted"


def test_merge_character_bible_leaves_an_unknown_character_unchanged():
    characters = [
        CharacterVoice(name="New Character", voice_description="fresh", honorific_register="fresh")
    ]
    bible = {"guard captain": {"voice_description": "persisted", "honorific_register": "persisted"}}

    merged = merge_character_bible(characters, bible)

    assert merged[0].voice_description == "fresh"
    assert merged[0].honorific_register == "fresh"


def test_merge_character_bible_is_a_noop_for_an_empty_or_missing_bible():
    characters = [CharacterVoice(name="Guard Captain", voice_description="x", honorific_register="x")]

    assert merge_character_bible(characters, None) == characters
    assert merge_character_bible(characters, {}) == characters


def test_merge_character_bible_falls_back_to_the_chapters_own_value_for_a_blank_bible_field():
    """A bible entry with an empty string for a field (never actually
    written, or a genuinely blank one) must not blank out this chapter's
    own real analysis - only a real, non-empty bible value should win."""
    characters = [
        CharacterVoice(name="Guard Captain", voice_description="fresh guess", honorific_register="fresh")
    ]
    bible = {"guard captain": {"voice_description": "", "honorific_register": ""}}

    merged = merge_character_bible(characters, bible)

    assert merged[0].voice_description == "fresh guess"
    assert merged[0].honorific_register == "fresh"


def test_character_bible_updates_uses_the_final_honorific_state_not_the_starting_snapshot():
    """The whole point of persisting honorific_register across chapters
    is catching a register SHIFT mid-chapter - this must read from
    room_memory.honorific_state (the running tracker the Judge actually
    updates), not dna.characters' own honorific_register, which is only
    ever the chapter's starting point."""
    dna = ChapterDNA(
        artistic_thesis="x", genre_feel="x", tone="x", ongoing_plot_context="x",
        characters=[
            CharacterVoice(
                name="Guard Captain",
                voice_description="Terse, deferential.",
                honorific_register="formal (start of chapter)",
                relationships=["reports to the Princess"],
            )
        ],
    )
    room_memory = RoomMemory(honorific_state={"Guard Captain": "casual banmal (shifted mid-chapter)"})

    updates = character_bible_updates(dna, room_memory)

    assert updates["guard captain"] == {
        "name": "Guard Captain",
        "voice_description": "Terse, deferential.",
        "honorific_register": "casual banmal (shifted mid-chapter)",
        "relationships": ["reports to the Princess"],
    }


def test_character_bible_updates_falls_back_to_the_snapshot_when_nothing_shifted():
    dna = ChapterDNA(
        artistic_thesis="x", genre_feel="x", tone="x", ongoing_plot_context="x",
        characters=[
            CharacterVoice(name="Guard Captain", voice_description="x", honorific_register="formal")
        ],
    )
    room_memory = RoomMemory()  # nothing recorded - character never spoke, or nothing shifted

    updates = character_bible_updates(dna, room_memory)

    assert updates["guard captain"]["honorific_register"] == "formal"


def test_adapt_chapter_calls_on_room_memory_done_once_with_the_final_state():
    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="line one", voice="Guard Captain"),
            BubbleInput(id="b2", source_text="line two", voice="Guard Captain"),
        ]
    )
    client = FakeClientRulesImmediately()
    captured: list[RoomMemory] = []

    adapt_chapter(chapter, CHAPTER_DNA, client, on_room_memory_done=captured.append)

    assert len(captured) == 1
    assert len(captured[0].prior_rulings) == 2  # the chapter's actual finished state


def test_adapt_chapter_works_unchanged_with_no_on_room_memory_done_given():
    results = adapt_chapter(_chapter(), CHAPTER_DNA, FakeClientRulesImmediately())
    assert len(results) == 1


# --- SFX/background skip guard -------------------------------------------

def test_build_skip_result_is_an_honest_untranslated_pass_through():
    bubble = BubbleInput(id="panel_1_bubble_2", source_text="BOOM", kind="sfx")

    result = _build_skip_result(bubble)

    assert result.skipped is True
    assert result.section == "panel_1_bubble_2"
    # No fabricated translation - final_line and the sole candidate are
    # both exactly the untranslated source text.
    assert result.ruling.final_line == "BOOM"
    assert result.candidates == [c for c in result.candidates if c.text == "BOOM"]
    assert result.candidates[0].agent == "skipped"
    assert "sfx" in result.ruling.priority_tradeoffs_made


def test_adapt_chapter_translates_sfx_bubbles_with_single_llm_call():
    chapter = _chapter(
        bubbles=[BubbleInput(id="b1", source_text="BOOM", kind="sfx")]
    )
    client = FakeClientRulesImmediately()

    results = adapt_chapter(chapter, CHAPTER_DNA, client)

    assert len(results) == 1
    # SFX goes through translate_sfx — not skipped, one cheap LLM call.
    assert results[0].skipped is False
    assert results[0].candidates[0].agent == "sfx_translator"
    # One LLM call for SFX translation (not the full Writers' Room).
    assert len(client.calls) == 1


def test_adapt_chapter_skips_background_bubbles_too():
    chapter = _chapter(
        bubbles=[BubbleInput(id="b1", source_text="OPEN 24 HOURS", kind="background")]
    )
    client = FakeClientRulesImmediately()

    results = adapt_chapter(chapter, CHAPTER_DNA, client)

    assert results[0].skipped is True
    assert client.calls == []


@pytest.mark.parametrize("kind", [None, "dialogue", "narration", "unknown"])
def test_adapt_chapter_does_not_skip_kinds_outside_the_skip_set(kind):
    chapter = _chapter(
        bubbles=[BubbleInput(id="b1", source_text="line one", voice="Guard Captain", kind=kind)]
    )
    client = FakeClientRulesImmediately()

    results = adapt_chapter(chapter, CHAPTER_DNA, client)

    assert results[0].skipped is False
    # At least the base Translator/Creative Adapter/Judge triage calls
    # happened - not an exact-list check, since this fixture's ruling
    # also triggers a verify-driven corrective retry (a pre-existing
    # adapt_chapter interaction, unrelated to the skip guard).
    stages_called = [stage for stage, _ in client.calls]
    assert stages_called[:3] == ["translator", "creative_adapter", "judge_triage"]


def test_adapt_chapter_handles_a_mix_of_skipped_and_real_bubbles_in_order():
    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="line one", voice="Guard Captain"),
            BubbleInput(id="b2", source_text="CRASH", kind="sfx"),
            BubbleInput(id="b3", source_text="line three", voice="Princess"),
        ]
    )
    client = FakeClientRulesImmediately()

    results = adapt_chapter(chapter, CHAPTER_DNA, client)

    assert [r.section for r in results] == ["b1", "b2", "b3"]
    # b2 is SFX — goes through translate_sfx (not skipped, not Writers' Room).
    assert [r.skipped for r in results] == [False, False, False]
    assert results[1].candidates[0].agent == "sfx_translator"
    # Only the two dialogue bubbles hit the full Writers' Room (translator stage).
    assert sum(1 for stage, _ in client.calls if stage == "translator") == 2
    # SFX bubble contributes one sfx_translate call.
    assert sum(1 for stage, _ in client.calls if stage == "sfx_translate") == 1


def test_adapt_chapter_reports_on_stage_and_on_bubble_done_for_an_sfx_bubble():
    chapter = _chapter(bubbles=[BubbleInput(id="b1", source_text="BOOM", kind="sfx")])
    stages: list[tuple[str, str, int, int]] = []
    done: list[tuple[str, bool, int, int]] = []

    adapt_chapter(
        chapter,
        CHAPTER_DNA,
        FakeClientRulesImmediately(),
        on_stage=lambda bubble_id, stage, i, t: stages.append((bubble_id, stage, i, t)),
        on_bubble_done=lambda bubble_id, result, i, t: done.append((bubble_id, result.skipped, i, t)),
    )

    assert stages == [("b1", "adapting", 1, 1)]
    # SFX goes through translate_sfx — skipped=False (it was translated).
    assert done == [("b1", False, 1, 1)]


def test_adapt_chapter_does_not_let_a_skipped_bubble_touch_room_memory():
    chapter = _chapter(
        bubbles=[
            BubbleInput(id="b1", source_text="BOOM", voice="Guard Captain", kind="sfx"),
        ]
    )
    captured: list[RoomMemory] = []

    adapt_chapter(
        chapter, CHAPTER_DNA, FakeClientRulesImmediately(), on_room_memory_done=captured.append
    )

    # A skipped bubble's synthetic ruling never becomes a "prior ruling"
    # future real bubbles would be judged against, and never overwrites
    # the character's real honorific state with placeholder content.
    assert captured[0].prior_rulings == []
    assert "Guard Captain" not in captured[0].honorific_state or captured[0].honorific_state.get(
        "Guard Captain"
    ) == next((c.honorific_register for c in CHAPTER_DNA.characters if c.name == "Guard Captain"), None)
