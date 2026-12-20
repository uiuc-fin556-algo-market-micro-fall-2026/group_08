#!/usr/bin/env python3
"""Start the game: python3 play.py [--port 8812] [--no-browser]. On a first run with no tapes it writes a small invented demo tape."""
import argparse
import threading
import webbrowser

from orderwars import demo, server, tapes

if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--port", type=int, default=server.PORT)
    a.add_argument("--no-browser", action="store_true")
    a = a.parse_args()
    if not tapes.instruments():
        print("No tapes yet: writing an invented demo tape (a few seconds) ...", flush=True)
        demo.make()
    srv = server.serve(a.port)
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Order Wars is running on {url}   (Ctrl+C stops it)", flush=True)
    if not a.no_browser:
        threading.Timer(0.5, webbrowser.open, (url,)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print()
