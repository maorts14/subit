import argparse
import json
import time
import urllib.request
from pathlib import Path


def request_json(url: str, method: str = "GET", payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={"Content-Type": "application/json"} if body else {},
    )
    with urllib.request.urlopen(request) as response:
        return json.load(response)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a prepared dataset through Subit's API")
    parser.add_argument("dataset_root", type=Path)
    parser.add_argument("--api", default="http://127.0.0.1:8000/api")
    args = parser.parse_args()
    manifest = json.loads((args.dataset_root / "manifest.json").read_text(encoding="utf-8"))
    reports = {}
    for item in manifest:
        video = (args.dataset_root / item["video"]).resolve()
        project = request_json(f"{args.api}/projects", "POST", {"source_path": str(video)})
        started = time.monotonic()
        run = request_json(
            f"{args.api}/projects/{project['id']}/runs",
            "POST",
            {"audio_track_index": project["selected_audio_track_index"]},
        )
        while run["status"] in {"queued", "running"}:
            print(f"{item['name']:24} {run['progress']:6.1%} {run['stage']}")
            time.sleep(1)
            run = request_json(f"{args.api}/runs/{run['id']}")
        if run["status"] != "ready":
            raise RuntimeError(f"{item['name']} failed: {run['error_message']}")
        result_root = args.dataset_root / "results" / item["name"]
        result_root.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(
            f"{args.api}/runs/{run['id']}/export/srt", result_root / "actual.srt"
        )
        urllib.request.urlretrieve(
            f"{args.api}/runs/{run['id']}/export/json", result_root / "actual.json"
        )
        reports[item["name"]] = {
            "project_id": project["id"],
            "run_id": run["id"],
            "elapsed_seconds": round(time.monotonic() - started, 1),
            "effective_model": run["config"]["effective_model"],
        }
        print(f"{item['name']:24} ready in {reports[item['name']]['elapsed_seconds']}s")
    (args.dataset_root / "run-report.json").write_text(
        json.dumps(reports, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
