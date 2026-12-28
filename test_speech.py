import json
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import patch
import api
import speech


class SpeechTests(unittest.TestCase):
    def test_only_released_counts_leave_server(self):
        speech.render.cache_clear()
        self.addCleanup(speech.render.cache_clear)
        with api.HTTPServer(("127.0.0.1", 0), api.Handler) as server, patch.object(
            speech, "voices", return_value={"demo":"Test"}
        ), patch.object(speech, "request", return_value=b"mp3") as send:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            def post(origin,detail=False):
                conn = HTTPConnection(*server.server_address, timeout=4)
                try:
                    conn.request("POST", "/speech", json.dumps({
                        "question":"How many patients have diabetes?", "voice":"demo","detail":detail
                    }), {"Content-Type":"application/json", "Origin":origin})
                    res = conn.getresponse()
                    return res.status, res.read()
                finally:
                    conn.close()
            local = f"http://127.0.0.1:{server.server_port}"
            try:
                conn = HTTPConnection(*server.server_address, timeout=4)
                conn.request("GET", "/")
                page = conn.getresponse().read().decode("utf8")
                self.assertRegex(page, r'<input id="detail"[^>]* checked')
                conn.request("GET", "/version")
                self.assertEqual(json.loads(conn.getresponse().read())["version"], 3)
                conn.close()
                with patch.object(api, "count", return_value={"count":42}), patch.object(api, "population", return_value=100):
                    conn = HTTPConnection(*server.server_address, timeout=4)
                    conn.request("POST", "/ask", json.dumps("How many patients have diabetes?"))
                    answer = json.loads(conn.getresponse().read())
                    conn.close()
                    self.assertIn("42.0%", answer["answer"])
                    self.assertTrue(answer["methods"])
                    self.assertTrue(answer["interpretation"])
                self.assertEqual(post("https://example.org")[0], 403)
                with patch.object(api, "count", return_value={"error":"suppressed"}):
                    self.assertEqual(post(local)[0], 403)
                send.assert_not_called()
                with patch.object(api, "count", return_value={"count":42}):
                    for _ in range(2):
                        self.assertEqual(post(local), (200,b"mp3"))
                send.assert_called_once()
                self.assertEqual(send.call_args.args[1]["text"], "42 patients match your question.")
                with patch.object(api, "count", return_value={"count":42}), patch.object(api,"population",return_value=100):
                    self.assertEqual(post(local, True), (200,b"mp3"))
                    text = send.call_args.args[1]["text"]
                    self.assertEqual(text, " ".join([answer["answer"], *answer["methods"], answer["interpretation"]]))
                    self.assertIn("42.0%", text)
                    self.assertIn("44054006", text)
                    self.assertNotIn("How many", text)
            finally:
                server.shutdown()
