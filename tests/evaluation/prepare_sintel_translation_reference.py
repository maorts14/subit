import argparse
import subprocess
import urllib.request
from pathlib import Path

SOURCE_URL = "https://download.blender.org/durian/trailer/Sintel_Trailer1.480p.DivX_Plus_HD.mkv"


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare the official Sintel EN/HE trailer set")
    parser.add_argument("destination", type=Path)
    parser.add_argument("ffmpeg", type=Path)
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    movie = args.destination / "Sintel_Trailer1.480p.mkv"
    if not movie.is_file():
        print(f"Downloading {SOURCE_URL}")
        urllib.request.urlretrieve(SOURCE_URL, movie)
    for language, filename in (("eng", "expected.en.srt"), ("heb", "expected.he.srt")):
        subprocess.run(
            [
                str(args.ffmpeg),
                "-y",
                "-v",
                "error",
                "-i",
                str(movie),
                "-map",
                f"0:s:m:language:{language}",
                str(args.destination / filename),
            ],
            check=True,
        )
    print(f"Prepared English and Hebrew references in {args.destination}")


if __name__ == "__main__":
    main()
