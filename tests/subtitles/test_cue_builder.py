from subit.cue_builder import AlignedWord, CueRules, build_cues, render_srt


def words(*values: tuple[str, int, int, float]) -> list[AlignedWord]:
    return [AlignedWord(text, start, end, confidence) for text, start, end, confidence in values]


def test_builds_sentence_aware_non_overlapping_cues() -> None:
    result = build_cues(
        words(
            ("Hello", 500, 900, 0.98),
            ("there.", 950, 1400, 0.97),
            ("This", 2600, 2900, 0.96),
            ("is", 2950, 3100, 0.95),
            ("Subit.", 3150, 3600, 0.94),
        )
    )

    assert [cue.text for cue in result] == ["Hello there.", "This is Subit."]
    assert result[0].end_ms < result[1].start_ms
    assert all(cue.end_ms > cue.start_ms for cue in result)


def test_wraps_at_two_readable_lines_and_flags_low_confidence() -> None:
    result = build_cues(
        words(
            ("Accuracy", 0, 400, 0.4),
            ("matters", 450, 800, 0.5),
            ("more", 850, 1100, 0.45),
            ("than", 1150, 1400, 0.48),
            ("speed", 1450, 1800, 0.42),
            ("for", 1850, 2050, 0.46),
            ("this", 2100, 2300, 0.43),
            ("subtitle", 2350, 2800, 0.41),
            ("workflow.", 2850, 3400, 0.44),
        ),
        CueRules(max_line_length=28, max_cue_characters=56),
    )

    assert all(len(cue.text.splitlines()) <= 2 for cue in result)
    assert all(len(line) <= 28 for cue in result for line in cue.text.splitlines())
    assert "low_confidence" in result[0].warnings


def test_renders_valid_srt_with_windows_line_endings() -> None:
    cues = build_cues(words(("Ready.", 1_000, 1_500, 0.99)))

    rendered = render_srt(cues)

    assert rendered.startswith("1\r\n00:00:00,900 --> 00:00:01,900\r\nReady.")
    assert "\r\n" in rendered


def test_normalizes_whisper_token_spacing_and_hyphens() -> None:
    result = build_cues(
        words(
            (" Welcome", 0, 300, 0.99),
            (" to", 320, 500, 0.99),
            (" end", 520, 700, 0.99),
            ("-to", 710, 850, 0.99),
            ("-end.", 860, 1100, 0.99),
        )
    )

    assert result[0].text == "Welcome to end-to-end."
