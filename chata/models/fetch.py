"""Child process that runs a model download and reports progress as JSON lines on stdout.

    python -m chata.models.fetch REPO_ID [--verify]     (token via the HF_TOKEN environment variable)
"""
import argparse
import json
import os
import sys
import time

from chata.models import downloader


def emit(**msg) -> None:
    print(json.dumps(msg), flush=True)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("repo_id")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()

    last = [0.0, 0]  # time and bytes of the last report, to keep the pipe quiet

    def progress(done: int, total: int) -> None:
        now = time.monotonic()
        if done == total or now - last[0] > 0.1 or done - last[1] > 4_000_000:
            last[:] = [now, done]
            emit(event="progress", done=done, total=total)

    try:
        downloader.download(args.repo_id, progress, lambda name: emit(event="stage", name=name),
                            verify=args.verify, token=os.environ.get("HF_TOKEN") or None)
    except Exception as e:
        emit(event="error", message=str(e))
        return 1
    emit(event="done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
