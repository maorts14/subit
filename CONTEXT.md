# Subtitle Generation

This context turns one movie soundtrack into editable, timed English subtitle cues while preserving every processing attempt and correction.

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
The ordered collection of Cues produced by one Processing Run, including its revision position.
_Avoid_: Transcript, SRT

**Cue Revision**:
One reversible editing operation over one or more Cues.
_Avoid_: Cue version, audit log
