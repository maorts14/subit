# ADR 0002: Local provider-neutral subtitle translation

Status: Accepted for the POC

## Context

Subit must translate a saved English Cue Set without repeating transcription. The first
target is Hebrew, quality is preferred over speed, the workstation has an RTX 3060 with
6 GB VRAM, and the POC must not depend on a paid translation API. Translation attempts
must survive cancellation, model errors, and later manual editing.

## Decision

- Treat Translation Runs and Translation Batches as first-class persisted workflow data.
- Snapshot the exact source Cue Set revision and batch payloads when a run starts.
- Keep the provider behind a small translation interface.
- Use `google/translategemma-4b-it` as the first provider with deterministic decoding and
  NF4 4-bit loading through BitsAndBytes.
- Translate consecutive tagged cue batches with four neighboring context cues and recover
  missing boundaries through same-provider individual cue retries.
- Preserve source timing, ordering, confidence, and cue provenance in the translated Cue Set.
- Serialize transcription and translation with one process-local GPU lock.
- Allow export with warnings only when fewer than 5% of cues failed. Preserve English text
  in failed cues and make those cues editable and retryable.

## Consequences

- The first model download requires a Hugging Face account and Gemma license acceptance.
- The 4-bit model should fit the POC GPU, but inference is deliberately slower than a paid
  hosted API and must be verified on the real workstation.
- A process-local lock is sufficient for the single-service POC. Temporal workers will own
  GPU queue serialization when that deferred architecture is introduced.
- The schema and API can add providers and target languages without changing cue editing or
  export behavior.
- The HPLT English-to-Hebrew provider remains a research alternative tracked in GitHub issue
  [#2](https://github.com/maorts14/subit/issues/2).

## References

- [TranslateGemma 4B model card](https://huggingface.co/google/translategemma-4b-it)
- [BitsAndBytes installation support](https://huggingface.co/docs/bitsandbytes/installation)
