import socket
import sys
import webbrowser

import uvicorn

from . import config, db, inbox, pipeline
from .sources import ALL_SOURCES

ADDRESS = f"http://localhost:{config.APP_PORT}"


def already_running() -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", config.APP_PORT)) == 0


def main() -> None:
    if sys.stderr is None:
        config.OUTPUT_DIR.mkdir(exist_ok=True)
        sys.stdout = sys.stderr = open(config.OUTPUT_DIR / "app.log", "a", encoding="utf-8", buffering=1)
    if "--once" in sys.argv:
        db.initialize(ALL_SOURCES)
        pipeline.recover()
        pipeline.start(background=False)
        inbox.check()
        return
    if "--open" in sys.argv:
        webbrowser.open(ADDRESS)
    if not already_running():
        uvicorn.run("offer_checker.main:app", host="127.0.0.1", port=config.APP_PORT)


if __name__ == "__main__":
    main()
