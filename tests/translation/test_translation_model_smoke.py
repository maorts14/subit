import os
import re

import pytest
from subit.config import Settings
from subit.translation import load_translation_provider, translate_payload

pytestmark = pytest.mark.model


@pytest.mark.skipif(
    os.environ.get("SUBIT_RUN_TRANSLATION_MODEL_TESTS") != "1",
    reason="Set SUBIT_RUN_TRANSLATION_MODEL_TESTS=1 to load TranslateGemma",
)
def test_translategemma_produces_mapped_hebrew_cues() -> None:
    settings = Settings(_env_file=None)
    provider = load_translation_provider(settings)
    payload = {
        "target_language": "he",
        "context_before": [],
        "cues": [
            {
                "id": f"00000000-0000-0000-0000-{position:012d}",
                "position": position,
                "start_ms": position * 1000,
                "end_ms": position * 1000 + 800,
                "text": text,
                "confidence": 0.9,
                "warnings": [],
            }
            for position, text in enumerate(
                [
                    "What brings you to the land of the gatekeepers?",
                    "I'm searching for someone.",
                    "A dangerous quest for a lone hunter.",
                    "I've been alone for as long as I can remember.",
                ],
                start=1,
            )
        ],
        "context_after": [],
    }
    try:
        translated = translate_payload(provider, payload)
    finally:
        provider.close()

    assert [cue.position for cue in translated] == [1, 2, 3, 4]
    assert all(not cue.warnings for cue in translated)
    assert all(re.search(r"[\u0590-\u05ff]", cue.text) for cue in translated)
