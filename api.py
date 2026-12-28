"""Count-only local API. CLI accepts the same JSON object as POST /count."""
import json
import sqlite3
import sys
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer

from pipeline import DB, ROOT
from cohort import compile_query
from questions import parse


def count(q, database=DB):
    try:
        sql, params = compile_query(q)
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            total = db.execute(sql, params).fetchone()[0]
    except (KeyError, ValueError, TypeError, OverflowError):
        return {"error": "invalid query"}
    except sqlite3.Error:
        return {"error": "unavailable"}
    return {"count": total} if total >= 10 else {"error": "suppressed"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_error(self, code, *args):
        self.send_response(code)
        self.end_headers()

    def do_GET(self):
        if self.path not in ("/", "/catalog.json"):
            return self.send_error(404)
        data = (ROOT / ("index.html" if self.path == "/" else "catalog.json")).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8" if self.path == "/" else "application/json")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.path not in ("/count", "/ask") or not 0 < length <= 8192:
                raise ValueError
            body = json.loads(self.rfile.read(length))
            if self.path == "/ask":
                query, summary = parse(body)
                result = count(query)
                if "error" not in result or result["error"] == "suppressed":
                    result["criteria"] = summary
            else:
                result = count(body)
        except (ValueError, RecursionError):
            result = {"error": "invalid query"}
        status = {"invalid query": 400, "suppressed": 403, "unavailable": 503}
        self.send_response(status.get(result.get("error"), 200))
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        HTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
    else:
        try:
            query = json.loads(sys.stdin.read()) if len(sys.argv) > 1 else {"research": True}
            print(json.dumps(count(query)))
        except (ValueError, RecursionError):
            print('{"error":"invalid query"}')
