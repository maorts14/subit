# RTX 3060 evaluation results

Run on 2026-08-21 with Whisper Large-v3, CUDA, and `int8_float16`. The five clips
contain 4 minutes 21 seconds of media from *Tears of Steel* and *Sintel*.

| Clip | Content | WER | Timing precision | Timing recall | Timing IoU |
| --- | --- | ---: | ---: | ---: | ---: |
| `tos-opening` | Clean dialogue | 14.3% | 93.6% | 88.4% | 83.4% |
| `sintel-dialogue` | Dialogue and narration | 14.7% | 86.3% | 51.5% | 47.6% |
| `sintel-dragonlands` | Sparse dialogue | 10.5% | 78.0% | 65.6% | 55.4% |
| `tos-control-room` | Music, shouting, overlapping speech | 37.2% | 71.2% | 48.8% | 40.8% |
| `tos-climax` | Effects, shouting, overlapping speech | 20.0% | 92.6% | 61.1% | 58.3% |

Aggregate strict WER is 21.3% (70 word edits across 328 reference words). All runs
completed on the GPU without model fallback, alignment fallback, or overlapping
generated cues. Total end-to-end processing time was 2 minutes 15 seconds, including
the first-run model warm-up.

The official subtitles use broad display windows, while WhisperX aligns generated
cues tightly to spoken words. Timing recall and IoU therefore understate alignment
quality; timing precision is the more useful comparison here. Manual inspection
found that most errors were omitted shouted lines, overlapping speakers, proper
names, and dialogue masked by music or effects. Clean dialogue was substantially
more accurate.

## English-to-Hebrew translation

Run on 2026-08-23/24 with `google/translategemma-4b-it`, CUDA, NF4 4-bit
quantization, and BF16 compute on the same RTX 3060 Laptop GPU.

The four-cue *Sintel* trailer reference translated all cues without fallback and
preserved every source timestamp exactly. The embedded Hebrew track has reversed
visual word order and spelling errors, so its character comparison remains
diagnostic rather than a quality target.

The Johns Hopkins Multitarget TED Talks Task evaluation translated a deterministic
200-sentence English/Hebrew subset with zero failed cues:

| Metric | Result |
| --- | ---: |
| chrF++ | 41.39 |
| BLEU | 16.39 |
| Failed cues | 0 / 200 |

Manual comparison against the human TED references found generally clear meaning,
useful conversational context, and consistent names. The 4B model still made
visible agreement errors and occasionally generalized or mistranslated specific
terms. This is acceptable for the editable POC, but not a production-quality claim.

The saved 1,459-cue movie Cue Set then completed as 92 checkpointed 16-cue batches,
including a cancel/resume cycle, with zero translation failures. The exported SRT
contains 1,459 nonempty consecutive cues and preserves every English source timestamp.
Source transcription warnings are carried into the translated Cue Set for review.

## Hard movie speech coverage

Run on 2026-08-24 using the unchanged Large-v3 pipeline and the prepared 15-minute
`ava-zC5Fh2tTS1U` AVA-Speech sample. The English-language movie excerpt has 10:53 of
human-labeled speech, dominated by strong accents and background noise.

| Measurement | Result |
| --- | ---: |
| End-to-end runtime | 4:56 |
| Generated cues | 123 |
| Current Silero VAD speech coverage | 39.3% |
| Finished subtitle speech coverage | 37.5% |
| Current VAD coverage under music | 20.1% |
| Current VAD coverage under noise | 41.0% |

The similarity between VAD and final subtitle coverage isolates the primary missing-cue
failure before Whisper decoding. Lowering the VAD threshold to 0.35 increased coverage
to 48.3%; threshold 0.25 increased it to 54.7%, but also increased activity inside
human-labeled no-speech from 10.1% to 24.4%. The next implementation should therefore use
permissive VAD to generate targeted rescue regions rather than globally replacing the
current precision pass.
