import re
from dataclasses import dataclass

STRONG_PAUSE_MS = 800


@dataclass(frozen=True)
class AlignedWord:
    text: str
    start_ms: int
    end_ms: int
    confidence: float | None
    alignment_fallback: bool = False


@dataclass(frozen=True)
class BuiltCue:
    position: int
    start_ms: int
    end_ms: int
    text: str
    confidence: float | None
    warnings: list[str]


@dataclass(frozen=True)
class CueRules:
    max_line_length: int = 42
    max_cue_characters: int = 84
    min_duration_ms: int = 1000
    max_duration_ms: int = 7000
    max_reading_speed: float = 20.0


def _joined(words: list[AlignedWord]) -> str:
    attached = ("'", ".", ",", "!", "?", ":", ";", "-")
    tokens: list[str] = []
    for word in words:
        token = word.text.strip()
        if not token:
            continue
        if tokens and token.startswith(attached):
            tokens[-1] += token
        else:
            tokens.append(token)
    return " ".join(tokens)


def _line_break(text: str, rules: CueRules) -> str:
    if len(text) <= rules.max_line_length:
        return text
    spaces = [index for index, char in enumerate(text) if char == " "]
    if not spaces:
        return text
    middle = len(text) / 2
    valid = [
        index
        for index in spaces
        if index <= rules.max_line_length and len(text) - index - 1 <= rules.max_line_length
    ]
    split = min(valid or spaces, key=lambda index: abs(index - middle))
    return f"{text[:split]}\n{text[split + 1 :]}"


def _should_split(current: list[AlignedWord], next_word: AlignedWord, rules: CueRules) -> bool:
    if not current:
        return False
    text = _joined(current)
    gap = next_word.start_ms - current[-1].end_ms
    duration = current[-1].end_ms - current[0].start_ms
    projected = _joined([*current, next_word])
    if gap >= STRONG_PAUSE_MS:
        return True
    if len(projected) > rules.max_cue_characters:
        return True
    if duration >= rules.max_duration_ms - 250:
        return True
    return bool(re.search(r"[.!?][\"']?$", text) and duration >= rules.min_duration_ms)


def _warning_codes(
    words: list[AlignedWord],
    text: str,
    start_ms: int,
    end_ms: int,
    rules: CueRules,
) -> tuple[float | None, list[str]]:
    scores = [word.confidence for word in words if word.confidence is not None]
    confidence = sum(scores) / len(scores) if scores else None
    warnings = []
    if confidence is not None and confidence < 0.65:
        warnings.append("low_confidence")
    if any(word.alignment_fallback for word in words):
        warnings.append("alignment_fallback")
    duration_seconds = max((end_ms - start_ms) / 1000, 0.001)
    if len(text.replace("\n", "")) / duration_seconds > rules.max_reading_speed:
        warnings.append("fast_reading")
    if any(len(line) > rules.max_line_length for line in text.splitlines()):
        warnings.append("long_line")
    lowered = re.findall(r"\b[\w']+\b", text.lower())
    if len(lowered) >= 6 and len(set(lowered[-6:])) <= 2:
        warnings.append("suspicious_repetition")
    return confidence, warnings


def build_cues(words: list[AlignedWord], rules: CueRules | None = None) -> list[BuiltCue]:
    rules = rules or CueRules()
    ordered = sorted((word for word in words if word.text.strip()), key=lambda word: word.start_ms)
    groups: list[list[AlignedWord]] = []
    current: list[AlignedWord] = []
    for word in ordered:
        if _should_split(current, word, rules):
            groups.append(current)
            current = []
        current.append(word)
    if current:
        groups.append(current)

    raw: list[dict] = []
    for group in groups:
        text = _line_break(_joined(group), rules)
        start_ms = max(0, group[0].start_ms - 100)
        natural_end = group[-1].end_ms + 250
        end_ms = min(
            start_ms + rules.max_duration_ms,
            max(natural_end, start_ms + rules.min_duration_ms),
        )
        raw.append({"words": group, "text": text, "start_ms": start_ms, "end_ms": end_ms})

    cues = []
    for index, item in enumerate(raw):
        if index + 1 < len(raw):
            next_start = raw[index + 1]["start_ms"]
            item["end_ms"] = min(item["end_ms"], max(item["start_ms"] + 100, next_start - 50))
        confidence, warnings = _warning_codes(
            item["words"], item["text"], item["start_ms"], item["end_ms"], rules
        )
        cues.append(
            BuiltCue(
                position=index + 1,
                start_ms=item["start_ms"],
                end_ms=item["end_ms"],
                text=item["text"],
                confidence=confidence,
                warnings=warnings,
            )
        )
    return cues


def format_srt_timestamp(milliseconds: int) -> str:
    hours, remainder = divmod(max(0, milliseconds), 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


def render_srt(cues: list[BuiltCue]) -> str:
    blocks = []
    for index, cue in enumerate(cues, start=1):
        blocks.append(
            f"{index}\r\n{format_srt_timestamp(cue.start_ms)} --> "
            f"{format_srt_timestamp(cue.end_ms)}\r\n{cue.text}\r\n"
        )
    return "\r\n".join(blocks)
