import argparse
import json
import re
import uuid
from pathlib import Path

from sacrebleu.metrics import BLEU, CHRF
from subit.config import Settings
from subit.translation import load_translation_provider, translate_payload


def detokenize(text: str) -> str:
    text = re.sub(r"\s+([,.!?;:%)])", r"\1", text)
    text = re.sub(r"([(])\s+", r"\1", text)
    text = text.replace(" n't", "n't").replace(" 's", "'s").replace(" 're", "'re")
    return " ".join(text.split())


def cue(position: int, text: str) -> dict:
    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"subit-mttt-{position}")),
        "position": position,
        "start_ms": position * 2000,
        "end_ms": position * 2000 + 1800,
        "text": detokenize(text),
        "confidence": None,
        "warnings": [],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate TranslateGemma on MTTT EN-to-HE")
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    sources = (args.dataset / "source.en.txt").read_text(encoding="utf-8").splitlines()
    references = (args.dataset / "reference.he.txt").read_text(encoding="utf-8").splitlines()
    if len(sources) != len(references):
        raise RuntimeError("MTTT source and reference lengths differ")
    settings = Settings()
    source_cues = [cue(position, text) for position, text in enumerate(sources, start=1)]
    provider = load_translation_provider(settings)
    translated = []
    try:
        batch_size = settings.translation_batch_size
        context = settings.translation_context_cues
        for start in range(0, len(source_cues), batch_size):
            end = min(start + batch_size, len(source_cues))
            payload = {
                "target_language": "he",
                "context_before": source_cues[max(0, start - context) : start],
                "cues": source_cues[start:end],
                "context_after": source_cues[end : end + context],
            }
            translated.extend(translate_payload(provider, payload))
            print(f"Translated {end} of {len(source_cues)} reference sentences", flush=True)
    finally:
        provider.close()
    hypotheses = [item.text for item in translated]
    clean_references = [detokenize(text) for text in references]
    report = {
        "sentences": len(sources),
        "failed_cues": sum("translation_failed" in cue.warnings for cue in translated),
        "chrf": CHRF(word_order=2).corpus_score(hypotheses, [clean_references]).score,
        "bleu": BLEU(tokenize="intl").corpus_score(hypotheses, [clean_references]).score,
        "samples": [
            {
                "english": detokenize(sources[index]),
                "actual_hebrew": hypotheses[index],
                "reference_hebrew": clean_references[index],
            }
            for index in range(min(20, len(sources)))
        ],
    }
    (args.dataset / "actual.he.txt").write_text("\n".join(hypotheses) + "\n", encoding="utf-8")
    (args.dataset / "evaluation-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
