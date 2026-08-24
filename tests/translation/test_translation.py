from subit.translation import generation_token_limit, parse_tagged_text, translate_payload
from subit.translation_runner import translate_with_retries, translation_completion_status


def cue(position: int, text: str) -> dict:
    return {
        "id": f"00000000-0000-0000-0000-{position:012d}",
        "position": position,
        "start_ms": position * 1000,
        "end_ms": position * 1000 + 900,
        "text": text,
        "confidence": 0.9,
        "warnings": [],
    }


class FakeProvider:
    name = "fake"
    model_id = "fake/model"

    def translate(self, text: str, source_language: str, target_language: str) -> str:
        assert source_language == "en"
        assert target_language == "he"
        return text.replace("Hello", "שלום").replace("world", "עולם")

    def close(self) -> None:
        pass


def test_tagged_batch_preserves_one_result_per_cue() -> None:
    payload = {
        "target_language": "he",
        "context_before": [cue(1, "Context")],
        "cues": [cue(2, "Hello"), cue(3, "world")],
        "context_after": [cue(4, "Context")],
    }

    translated = translate_payload(FakeProvider(), payload)

    assert [item.position for item in translated] == [2, 3]
    assert [item.text for item in translated] == ["שלום", "עולם"]
    assert [item.start_ms for item in translated] == [2000, 3000]
    assert all(not item.warnings for item in translated)


def test_missing_tag_is_retried_as_one_cue() -> None:
    class MissingTagProvider(FakeProvider):
        def translate(self, text: str, source_language: str, target_language: str) -> str:
            if "<subit_" in text:
                return "Malformed model response"
            return "תרגום יחיד"

    payload = {
        "target_language": "he",
        "context_before": [],
        "cues": [cue(1, "One cue")],
        "context_after": [],
    }

    assert translate_payload(MissingTagProvider(), payload)[0].text == "תרגום יחיד"


def test_source_review_warnings_are_preserved() -> None:
    source = cue(1, "Hello")
    source["warnings"] = ["low_confidence"]
    payload = {
        "target_language": "he",
        "context_before": [],
        "cues": [source],
        "context_after": [],
    }

    translated = translate_payload(FakeProvider(), payload)

    assert translated[0].warnings == ["low_confidence"]


def test_gpu_oom_reduces_batch_without_switching_provider() -> None:
    class OomProvider(FakeProvider):
        def translate(self, text: str, source_language: str, target_language: str) -> str:
            if text.count("<subit_") > 2:
                raise RuntimeError("CUDA out of memory")
            return super().translate(text, source_language, target_language)

    payload = {
        "target_language": "he",
        "context_before": [],
        "cues": [cue(1, "Hello"), cue(2, "world"), cue(3, "Hello world")],
        "context_after": [],
    }

    translated, _, error = translate_with_retries(OomProvider(), payload, 2)

    assert [item.position for item in translated] == [1, 2, 3]
    assert error is None


def test_tag_parser_ignores_context_outside_tags() -> None:
    parsed = parse_tagged_text("prefix\n<subit_000007>  שלום   עולם </subit_000007>\nsuffix")
    assert parsed == {7: "שלום עולם"}


def test_generation_budget_scales_with_source_and_honors_cap() -> None:
    assert generation_token_limit(5, 2048) == 64
    assert generation_token_limit(100, 2048) == 232
    assert generation_token_limit(2000, 2048) == 2048


def test_failure_threshold_allows_under_five_percent_only() -> None:
    assert translation_completion_status(0, 100) == "ready"
    assert translation_completion_status(1, 21) == "ready_with_warnings"
    assert translation_completion_status(1, 20) == "failed"
