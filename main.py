"""Open a loopback-only browser session."""
import webbrowser
from api import Handler, HTTPServer, DB

if __name__ == "__main__":
    if not DB.exists():
        print("Building the local research database. This can take a few minutes.")
        import subprocess
        import sys
        from pipeline import ROOT
        subprocess.run([sys.executable, str(ROOT / "pipeline.py")], check=True)
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print("Open", url, "in your browser. Close this window to stop the app.", flush=True)
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
