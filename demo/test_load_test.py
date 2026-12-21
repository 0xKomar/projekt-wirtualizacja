"""Checks the load test exit code against a tiny local HTTP server."""
import contextlib
import io
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import load_test


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == "/ok" else 500)
        self.send_header("X-Backend", "test")
        self.end_headers()

    def log_message(self, *args):
        pass


class LoadTestExitCode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def run_load_test(self, url):
        sys.argv = ["load_test.py", url, "10", "2"]
        with contextlib.redirect_stdout(io.StringIO()):
            return load_test.main()

    def test_all_200_is_success(self):
        self.assertEqual(self.run_load_test(self.base + "/ok"), 0)

    def test_http_error_fails(self):
        self.assertEqual(self.run_load_test(self.base + "/broken"), 1)

    def test_no_server_fails(self):
        self.assertEqual(self.run_load_test("http://127.0.0.1:9/"), 1)


if __name__ == "__main__":
    unittest.main()
