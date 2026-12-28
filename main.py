"""Open a loopback-only browser session."""
import webbrowser
import json
from http.client import HTTPConnection, HTTPException
from api import Handler, HTTPServer, DB

if __name__ == "__main__":
    if not DB.exists():
        print("Building the local research database. This can take a few minutes.")
        import subprocess
        import sys
        from pipeline import ROOT
        subprocess.run([sys.executable, str(ROOT / "pipeline.py")], check=True)
    try:
        server = HTTPServer(("127.0.0.1", 8765), Handler)
    except OSError:
        conn = HTTPConnection("127.0.0.1", 8765, timeout=2)
        try:
            conn.request("GET", "/version")
            response = conn.getresponse()
            if response.status == 200 and json.loads(response.read(1024)) == {"app":"cohort","version":3}:
                webbrowser.open("http://127.0.0.1:8765/")
                raise SystemExit(0)
        except (OSError, ValueError, HTTPException):
            pass
        finally:
            conn.close()
        server = HTTPServer(("127.0.0.1", 0), Handler)
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print("Open", url, "in your browser. Close this window to stop the app.", flush=True)
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
