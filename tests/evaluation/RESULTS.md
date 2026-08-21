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
