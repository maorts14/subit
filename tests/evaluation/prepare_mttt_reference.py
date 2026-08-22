import argparse
import json
import tarfile
from pathlib import Path

SOURCE_URL = "https://www.cs.jhu.edu/~kevinduh/a/multitarget-tedtalks/multitarget-ted.tgz"
EXPECTED_SUFFIXES = {
    "source.en.txt": "tok/ted_test1_en-he.tok.en",
    "reference.he.txt": "tok/ted_test1_en-he.tok.he",
}


def read_member(archive: tarfile.TarFile, suffix: str) -> str:
    matches = [member for member in archive.getmembers() if member.name.endswith(suffix)]
    if len(matches) != 1:
        raise RuntimeError(f"Expected one archive member ending in {suffix}; found {len(matches)}")
    extracted = archive.extractfile(matches[0])
    if extracted is None:
        raise RuntimeError(f"Could not read {matches[0].name}")
    return extracted.read().decode("utf-8")


def extract_reference(archive_path: Path, destination: Path, limit: int) -> dict:
    if limit < 1:
        raise ValueError("limit must be at least 1")
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path, "r:gz") as archive:
        extracted = {
            output_name: read_member(archive, suffix).splitlines()
            for output_name, suffix in EXPECTED_SUFFIXES.items()
        }
    counts = {name: len(lines) for name, lines in extracted.items()}
    if len(set(counts.values())) != 1:
        raise RuntimeError(f"Parallel files have different lengths: {counts}")
    retained_pairs = min(limit, next(iter(counts.values())))
    if retained_pairs == 0:
        raise RuntimeError("Parallel files are empty")
    for output_name, lines in extracted.items():
        (destination / output_name).write_text(
            "\n".join(lines[:retained_pairs]) + "\n",
            encoding="utf-8",
        )
    manifest = {
        "source_url": SOURCE_URL,
        "license": "TED Creative Commons BY-NC-ND",
        "split": "MTTT test1 English-Hebrew",
        "available_pairs": next(iter(counts.values())),
        "retained_pairs": retained_pairs,
    }
    (destination / "manifest.json").write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract the compact MTTT English/Hebrew test set")
    parser.add_argument("archive", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--limit", type=int, default=200)
    args = parser.parse_args()
    manifest = extract_reference(args.archive, args.destination, args.limit)
    print(
        f"Retained {manifest['retained_pairs']} aligned English/Hebrew TED sentences "
        f"in {args.destination}"
    )


if __name__ == "__main__":
    main()
