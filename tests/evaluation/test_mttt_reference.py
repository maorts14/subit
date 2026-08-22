import io
import json
import tarfile

import pytest

from tests.evaluation.prepare_mttt_reference import EXPECTED_SUFFIXES, extract_reference
from tests.evaluation.run_mttt_translation import detokenize


def create_archive(path, sources: list[str], references: list[str]) -> None:
    with tarfile.open(path, "w:gz") as archive:
        for suffix, lines in zip(EXPECTED_SUFFIXES.values(), [sources, references], strict=True):
            content = ("\n".join(lines) + "\n").encode()
            member = tarfile.TarInfo(f"multitarget-ted/{suffix}")
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))


def test_extract_reference_preserves_alignment_and_limit(tmp_path):
    archive = tmp_path / "dataset.tgz"
    destination = tmp_path / "reference"
    create_archive(archive, ["one", "two", "three"], ["אחד", "שתיים", "שלוש"])

    manifest = extract_reference(archive, destination, limit=2)

    assert (destination / "source.en.txt").read_text(encoding="utf-8") == "one\ntwo\n"
    assert (destination / "reference.he.txt").read_text(encoding="utf-8") == "אחד\nשתיים\n"
    assert manifest["available_pairs"] == 3
    assert manifest["retained_pairs"] == 2
    assert json.loads((destination / "manifest.json").read_text())["retained_pairs"] == 2


def test_extract_reference_rejects_misaligned_parallel_files(tmp_path):
    archive = tmp_path / "dataset.tgz"
    create_archive(archive, ["one", "two"], ["אחד"])

    with pytest.raises(RuntimeError, match="different lengths"):
        extract_reference(archive, tmp_path / "reference", limit=2)


def test_detokenize_removes_tokenizer_spacing():
    assert detokenize("It 's ready , is n't it ?") == "It's ready, isn't it?"
    assert detokenize("( hello )") == "(hello)"
