"""check.py を、本物の Apify ではなく手元の小さな偽サーバーで試す。"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
ITEMS = [
    {"url": "https://example.com/", "category": "ok", "statusCode": 200, "redirects": 0, "source": "input"},
    {"url": "http://example.com/old", "category": "ok", "statusCode": 200, "redirects": 1, "source": "input"},
    {"url": "https://example.com/missing", "category": "client_error", "statusCode": 404, "error": "Not Found", "source": "https://example.com/sitemap.xml"},
    {"url": "https://down.example.com/", "category": "unreachable", "statusCode": None, "error": "DNS lookup failed", "source": "input"},
]


class Fake(BaseHTTPRequestHandler):
    seen = []
    polls = 0

    def log_message(self, *a):
        pass

    def _send(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        Fake.seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": json.loads(self.rfile.read(n))})
        if self.headers.get("Authorization") != "Bearer good":
            return self._send(401, {"error": {"message": "invalid token"}})
        self._send(201, {"data": {"id": "run1", "status": "RUNNING", "defaultDatasetId": "ds1"}})

    def do_GET(self):
        if self.path.startswith("/actor-runs/run1"):
            Fake.polls += 1
            st = "SUCCEEDED" if Fake.polls >= 2 else "RUNNING"
            return self._send(200, {"data": {"id": "run1", "status": st, "defaultDatasetId": "ds1"}})
        if self.path.startswith("/datasets/ds1/items"):
            return self._send(200, ITEMS if "offset=0" in self.path else [])
        self._send(404, {})


class CheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.api = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def run_check(self, **env):
        tmp = tempfile.mkdtemp()
        e = {**os.environ, "BLC_API": self.api, "GITHUB_OUTPUT": f"{tmp}/out", "GITHUB_STEP_SUMMARY": f"{tmp}/sum",
             "BLC_REPORT": f"{tmp}/report.json", **env}
        Fake.polls = 0
        p = subprocess.run([sys.executable, str(HERE / "check.py")], env=e, capture_output=True, text=True, encoding="utf-8", timeout=60)
        read = lambda n: Path(tmp, n).read_text(encoding="utf-8") if Path(tmp, n).exists() else ""  # noqa: E731
        return p, read("out"), read("sum"), read("report.json")

    def test_broken_fails_the_job(self):
        p, out, summ, rep = self.run_check(BLC_TOKEN="good", BLC_SITEMAPS="https://example.com/sitemap.xml", BLC_URLS="https://example.com/, http://example.com/old")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("broken=2", out)
        self.assertIn("checked=4", out)
        self.assertIn("2 broken", summ)
        self.assertIn("https://example.com/missing", summ)
        self.assertIn("1 redirected", summ)
        self.assertEqual(len(json.loads(rep)), 4)
        body = Fake.seen[-1]["body"]
        self.assertEqual(body["sitemapUrls"], ["https://example.com/sitemap.xml"])
        self.assertEqual(body["urls"], ["https://example.com/", "http://example.com/old"])
        self.assertEqual(body["maxUrls"], 500)
        self.assertIn("::warning title=Broken link::404 https://example.com/missing", p.stdout)

    def test_fail_off_passes(self):
        p, out, _, _ = self.run_check(BLC_TOKEN="good", BLC_URLS="https://example.com/", BLC_FAIL="false", BLC_MAX_URLS="20")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(Fake.seen[-1]["body"]["maxUrls"], 20)

    def test_bad_token_message(self):
        p, _, _, _ = self.run_check(BLC_TOKEN="bad", BLC_URLS="https://example.com/")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("invalid token", p.stdout + p.stderr)

    def test_missing_inputs(self):
        p, _, _, _ = self.run_check(BLC_TOKEN="", BLC_URLS="https://example.com/")
        self.assertEqual(p.returncode, 2)
        self.assertIn("apify-token is empty", p.stdout)
        p, _, _, _ = self.run_check(BLC_TOKEN="good", BLC_URLS="", BLC_SITEMAPS="")
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
