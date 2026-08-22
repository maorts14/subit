# Subtitle Generation

This context turns one movie soundtrack into editable, timed subtitle cues while preserving every transcription, translation, and correction.

## Media

**Project**:
One source movie path, its selected main audio track, settings, and subtitle work across processing runs.
_Avoid_: Job, movie upload

**Audio Track**:
A complete alternative soundtrack embedded in a movie, such as the main English mix or director commentary.
_Avoid_: Speaker, channel

## Processing

**Processing Run**:
One attempt to generate subtitles for a Project with a specific configuration and source version.
_Avoid_: Project, job

**Artifact**:
A durable output of a processing stage, such as extracted audio, a transcript, aligned words, or an export.
_Avoid_: Result, blob

**Word**:
A recognized token with media-timeline timestamps, confidence, and optional alignment status.
_Avoid_: Cue, segment

## Subtitles

**Cue**:
One editable subtitle block with start time, end time, text, confidence, and review warnings.
_Avoid_: Word, transcript segment

**Cue Set**:
An ordered, editable collection of Cues in one language, including its revision position.
_Avoid_: Transcript, SRT

**Cue Revision**:
One reversible editing operation over one or more Cues.
_Avoid_: Cue version, audit log

## Translation

**Translation Run**:
One attempt to translate an exact Cue Set revision into one target language.
_Avoid_: Processing Run, live translation

**Source Cue Set**:
The immutable Cue Set revision selected as the input to a Translation Run.
_Avoid_: Current cues, English file

**Translated Cue Set**:
The editable target-language Cue Set produced by a Translation Run while preserving the source cue order and timing.
_Avoid_: Translation batch, translated SRT

**Translation Batch**:
A checkpointed consecutive range of source Cues translated together with nearby context.
_Avoid_: Cue Set, request
