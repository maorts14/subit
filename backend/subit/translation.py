import gc
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from subit.config import Settings

TAG_PATTERN = re.compile(
    r"<subit_(\d{6})>\s*(.*?)\s*</subit_\1>",
    flags=re.IGNORECASE | re.DOTALL,
)


class TranslationProvider(Protocol):
    name: str
    model_id: str

    def translate(self, text: str, source_language: str, target_language: str) -> str: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class TranslatedCue:
    source_id: str
    position: int
    start_ms: int
    end_ms: int
    text: str
    confidence: float | None
    warnings: list[str]


def tagged_text(cues: list[dict]) -> str:
    lines = []
    for cue in cues:
        tag = f"subit_{cue['position']:06d}"
        lines.append(f"<{tag}>{' '.join(cue['text'].split())}</{tag}>")
    return "\n".join(lines)


def parse_tagged_text(text: str) -> dict[int, str]:
    translations = {}
    for position, translated in TAG_PATTERN.findall(text):
        cleaned = " ".join(translated.strip().split())
        if cleaned:
            translations[int(position)] = cleaned
    return translations


def generation_token_limit(source_tokens: int, configured_limit: int) -> int:
    return min(configured_limit, max(64, source_tokens * 2 + 32))


def translate_payload(provider: TranslationProvider, payload: dict) -> list[TranslatedCue]:
    context = [*payload["context_before"], *payload["cues"], *payload["context_after"]]
    translated = provider.translate(tagged_text(context), "en", payload["target_language"])
    parsed = parse_tagged_text(translated)
    results = []
    for cue in payload["cues"]:
        text = parsed.get(cue["position"])
        warnings = list(cue["warnings"])
        if text is None:
            try:
                text = provider.translate(cue["text"], "en", payload["target_language"]).strip()
            except Exception:
                text = ""
        if not text:
            text = cue["text"]
            warnings.append("translation_failed")
        results.append(
            TranslatedCue(
                source_id=cue["id"],
                position=cue["position"],
                start_ms=cue["start_ms"],
                end_ms=cue["end_ms"],
                text=text,
                confidence=cue["confidence"],
                warnings=warnings,
            )
        )
    return results


class TranslateGemmaProvider:
    name = "translategemma"

    def __init__(self, model_id: str, model_dir: Path, max_new_tokens: int):
        import torch
        from transformers import (
            AutoModelForImageTextToText,
            AutoProcessor,
            BitsAndBytesConfig,
        )

        if not torch.cuda.is_available():
            raise RuntimeError("TranslateGemma requires an available NVIDIA GPU for this POC")
        self.model_id = model_id
        self.max_new_tokens = max_new_tokens
        self.torch = torch
        quantization = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
        )
        self.processor = AutoProcessor.from_pretrained(model_id, cache_dir=str(model_dir))
        self.model = AutoModelForImageTextToText.from_pretrained(
            model_id,
            cache_dir=str(model_dir),
            device_map="auto",
            dtype=torch.bfloat16,
            low_cpu_mem_usage=True,
            quantization_config=quantization,
        )
        self.model.eval()

    def translate(self, text: str, source_language: str, target_language: str) -> str:
        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "source_lang_code": source_language,
                        "target_lang_code": target_language,
                        "text": text,
                    }
                ],
            }
        ]
        inputs = self.processor.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_dict=True,
            return_tensors="pt",
        ).to(self.model.device)
        input_length = inputs["input_ids"].shape[-1]
        source_tokens = len(self.processor.tokenizer(text, add_special_tokens=False)["input_ids"])
        with self.torch.inference_mode():
            generation = self.model.generate(
                **inputs,
                do_sample=False,
                max_new_tokens=generation_token_limit(source_tokens, self.max_new_tokens),
                pad_token_id=self.processor.tokenizer.eos_token_id,
            )
        return self.processor.decode(
            generation[0][input_length:],
            skip_special_tokens=True,
        ).strip()

    def close(self) -> None:
        del self.model
        del self.processor
        gc.collect()
        self.torch.cuda.empty_cache()


ProviderFactory = Callable[[Settings], TranslationProvider]


def load_translation_provider(settings: Settings) -> TranslationProvider:
    if settings.translation_provider != "translategemma":
        raise RuntimeError(f"Unknown translation provider: {settings.translation_provider}")
    return TranslateGemmaProvider(
        settings.translation_model,
        settings.model_dir,
        settings.translation_max_new_tokens,
    )


def translation_model_accessible(settings: Settings) -> bool:
    from huggingface_hub import get_token, hf_hub_download, try_to_load_from_cache
    from huggingface_hub.errors import HfHubHTTPError

    cached = try_to_load_from_cache(
        settings.translation_model,
        "config.json",
        cache_dir=str(settings.model_dir),
    )
    if isinstance(cached, str):
        return True
    if get_token() is None:
        return False
    try:
        hf_hub_download(
            settings.translation_model,
            "config.json",
            cache_dir=str(settings.model_dir),
        )
        return True
    except HfHubHTTPError:
        return False
