"""Count-only local API. CLI accepts the same JSON object as POST /count."""
import json
import sqlite3
import sys
import speech
from contextlib import closing
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pipeline import DB, ROOT
from cohort import compile_query
from questions import parse
from insights import explain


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


def population():
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT COUNT(*) FROM patients").fetchone()[0]


def answer(query):
    result = count(query)
    if "count" in result:
        result.update(explain(query, result["count"], count, population))
    return result


class HTTPServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_error(self, code, *args):
        self.send_response(code)
        self.end_headers()

    def do_GET(self):
        if self.path == "/version":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b'{"app":"cohort","version":3}')
            return
        if self.path not in ("/", "/catalog.json"):
            return self.send_error(404)
        data = (ROOT / ("index.html" if self.path == "/" else "catalog.json")).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8" if self.path == "/" else "application/json")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def audio_request(self, body):
        status = 200
        try:
            if self.path == "/voices":
                data = json.dumps(speech.voices()).encode()
                mime = "application/json"
            else:
                if not isinstance(body, dict) or set(body) not in ({"question","voice"}, {"question","voice","detail"}):
                    raise ValueError
                query, _ = parse(body["question"])
                result = count(query)
                if "count" not in result:
                    return self.send_error(403)
                if body.get("detail") is True:
                    info = explain(query, result["count"], count, population)
                    narration = " ".join([info["answer"], *info["methods"], info["interpretation"]])
                    data = speech.render(result["count"], body["voice"], narration)
                else:
                    data = speech.render(result["count"], body["voice"])
                mime = "audio/mpeg"
        except speech.SpeechError as exc:
            status = 503
            data = json.dumps({"error": str(exc)}).encode()
            mime = "application/json"
        except Exception:
            return self.send_error(503)
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.path not in ("/count", "/ask", "/voices", "/speech") or not 0 < length <= 8192:
                raise ValueError
            body = json.loads(self.rfile.read(length))
            if self.path in ("/voices", "/speech"):
                local = f"127.0.0.1:{self.server.server_port}"
                if (self.headers.get("Host") != local or self.headers.get("Origin") != "http://" + local
                        or self.headers.get_content_type() != "application/json"):
                    return self.send_error(403)
                return self.audio_request(body)
            if self.path == "/ask":
                query, summary = parse(body)
                result = answer(query)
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
