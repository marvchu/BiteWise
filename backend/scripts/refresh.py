"""Run independently of API processes. Ctrl+C drains in-flight jobs."""

import argparse
import logging
import signal
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from db.session import SessionLocal, engine
from ingestion.jobs import run_one

stop = threading.Event()


def loop(once):
    while not stop.is_set():
        try:
            busy = run_one(SessionLocal)
        except Exception as exc:
            logging.error("worker failure %s", type(exc).__name__)
            if once:
                raise
            busy = False
        if once:
            return
        if not busy:
            stop.wait(15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=1)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if engine.dialect.name != "postgresql":
        parser.error("worker requires PostgreSQL")
    logging.basicConfig(level=logging.INFO)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(loop, [args.once] * args.workers))
