"""Loopback-only launcher. Bind before asking the browser to connect."""
import os
import sys
import threading
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # find ./finos even if Python skips the script folder (PYTHONSAFEPATH)

from werkzeug.serving import make_server
from finos import create_app


def main():
    app = create_app()
    from finos.backup import daily_snapshot
    import sqlite3
    try:
        daily_snapshot(app.config["DATABASE"])
    except (ValueError, OSError, sqlite3.Error):
        print("Daily backup failed. Check database integrity and free disk space.", flush=True)
    try:
        server = make_server("127.0.0.1", 5000, app, threaded=True)
    except SystemExit as exc:
        if exc.code != 1:
            raise
        print("Trying a free local port instead.")
        server = make_server("127.0.0.1", 0, app, threaded=True)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"FinOS is ready at {url}", flush=True)
    threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
