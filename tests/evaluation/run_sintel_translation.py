import argparse
import json
import re
from collections import Counter
from pathlib import Path

from subit.config import Settings
from subit.translation import load_translation_provider, translate_payload

from tests.evaluation.evaluate_srt import SubtitleCue, parse_srt, render_srt


def character_ngrams(text: str, size: int = 3) -> Counter[str]:
    normalized = re.sub(r"\s+", " ", text.strip())
    return Counter(normalized[index : index + size] for index in range(len(normalized) - size + 1))


def character_f1(reference: str, actual: str) -> float:
    reference_ngrams = character_ngrams(reference)
    actual_ngrams = character_ngrams(actual)
    overlap = sum((reference_ngrams & actual_ngrams).values())
    precision = overlap / sum(actual_ngrams.values()) if actual_ngrams else 0
    recall = overlap / sum(reference_ngrams.values()) if reference_ngrams else 0
    return 2 * precision * recall / (precision + recall) if precision + recall else 0


def reverse_visual_word_order(text: str) -> str:
    return " ".join(reversed(text.split()))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run TranslateGemma on the Sintel EN/HE set")
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    english = parse_srt(args.dataset / "expected.en.srt")
    official_hebrew = parse_srt(args.dataset / "expected.he.srt")
    payload = {
        "target_language": "he",
        "context_before": [],
        "cues": [
            {
                "id": f"00000000-0000-0000-0000-{position:012d}",
                "position": position,
                "start_ms": cue.start_ms,
                "end_ms": cue.end_ms,
                "text": cue.text,
                "confidence": None,
                "warnings": [],
            }
            for position, cue in enumerate(english, start=1)
        ],
        "context_after": [],
    }
    provider = load_translation_provider(Settings())
    try:
        translated = translate_payload(provider, payload)
    finally:
        provider.close()
    actual = [
        SubtitleCue(start_ms=cue.start_ms, end_ms=cue.end_ms, text=cue.text) for cue in translated
    ]
    (args.dataset / "actual.he.srt").write_text(render_srt(actual), encoding="utf-8", newline="")
    actual_text = " ".join(cue.text for cue in actual)
    normalized_reference = " ".join(reverse_visual_word_order(cue.text) for cue in official_hebrew)
    hebrew_characters = len(re.findall(r"[\u0590-\u05ff]", actual_text))
    report = {
        "source_cues": len(english),
        "translated_cues": len(actual),
        "timing_preserved": all(
            source.start_ms == result.start_ms and source.end_ms == result.end_ms
            for source, result in zip(english, actual, strict=True)
        ),
        "failed_cues": sum("translation_failed" in cue.warnings for cue in translated),
        "hebrew_character_ratio": hebrew_characters / len(actual_text) if actual_text else 0,
        "reversed_official_reference_character_f1": character_f1(normalized_reference, actual_text),
        "reference_limitation": (
            "The embedded 2010 Hebrew track stores visual word order in reverse and contains "
            "typos, so its character score is diagnostic rather than a quality target."
        ),
        "cues": [
            {
                "english": source.text,
                "translated": result.text,
                "official_hebrew_raw": reference.text,
                "official_hebrew_visual_order_normalized": reverse_visual_word_order(
                    reference.text
                ),
            }
            for source, result, reference in zip(english, actual, official_hebrew, strict=True)
        ],
    }
    (args.dataset / "translation-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
