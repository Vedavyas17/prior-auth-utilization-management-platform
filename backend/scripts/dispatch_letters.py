"""Send queued letter faxes and retry failed ones. Run from cron / a scheduled task, or `--loop` as a tiny worker.

    python -m scripts.dispatch_letters            # one pass
    python -m scripts.dispatch_letters --loop 15  # every 15 seconds

Safe to run several at once: deliveries are claimed with FOR UPDATE SKIP LOCKED, so none is sent twice.
"""

import sys
import time

from app.clock import Clock
from app.config import get_settings
from app.db import make_session_factory
from app.services.delivery import LetterDispatcher, SimulatedFaxSender


def run_once(factory, settings) -> None:
    with factory() as session:
        result = LetterDispatcher(
            session, settings, Clock(), SimulatedFaxSender(settings.storage_dir)
        ).dispatch_pending()
        session.commit()
    print(f"attempted={result.attempted} sent={result.sent} failed={result.failed}", flush=True)


def main() -> None:
    settings = get_settings()
    factory = make_session_factory(settings.database_url)
    if "--loop" in sys.argv:
        interval = int(sys.argv[sys.argv.index("--loop") + 1]) if len(sys.argv) > sys.argv.index("--loop") + 1 else 15
        while True:
            run_once(factory, settings)
            time.sleep(interval)
    else:
        run_once(factory, settings)


if __name__ == "__main__":
    main()
