"""Poll for due transfers. Multiple workers may share the application database."""

import logging
import time

from sqlmodel import Session

from app.core.db import engine
from app.modules.pipelines.service import run_due


def main() -> None:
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
