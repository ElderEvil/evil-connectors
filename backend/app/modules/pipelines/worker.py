"""Poll for due transfers. Multiple workers may share the application database."""

import logging
import time
from threading import Thread

from sqlmodel import Session

from app.core.db import engine
from app.modules.pipelines.service import heartbeat, run_due


def pulse() -> None:
    while True:
        try:
            with Session(engine) as session:
                heartbeat(session)
        except Exception:
            logging.error("Worker heartbeat unavailable")
        time.sleep(15)


def main() -> None:
    Thread(target=pulse, daemon=True).start()
    while True:
        try:
            with Session(engine) as session:
                if run_due(session):
                    continue
        except Exception:
            logging.error("Pipeline worker failed to process a job")
        time.sleep(15)


if __name__ == "__main__":
    main()
