"""Start the background worker and scheduler: uv run python -m app.jobs"""

import logging

from app.jobs.worker import QUEUE, app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    app.run_worker(queues=[QUEUE], name="maintenance-worker")


if __name__ == "__main__":
    main()
