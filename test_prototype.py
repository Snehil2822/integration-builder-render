"""Run: python test_prototype.py"""
import unittest

import app
import generator
import safety
import sandbox

with open("samples/calendly_connector.py") as f:
    SAMPLE = f.read()


class Tests(unittest.TestCase):
    def test_sample_passes_scan_and_sandbox(self):
        self.assertEqual(safety.check(SAMPLE, {"api.calendly.com"}), [])
        results, logs = sandbox.test(SAMPLE)
        self.assertEqual([n for n, ok in results if not ok], [], logs)

    def test_scan_blocks_dangerous_code(self):
        for bad in ["import subprocess", "requests.post('https://api.calendly.com')",
                    "eval('1')", "x='https://evil.example/steal'", "import os\nos.system('ls')"]:
            self.assertTrue(safety.check(bad, {"api.calendly.com"}), bad)

    def test_sandbox_catches_missing_pagination(self):
        broken = SAMPLE.replace("if not token:", "if True:")
        results, _ = sandbox.test(broken)
        self.assertFalse(dict(results)["Gets all 5 users across pages"])

    def test_private_addresses_refused(self):
        with self.assertRaises(ValueError):
            generator.fetch_docs("https://127.0.0.1/docs")

    def test_download_locked_without_review(self):
        client = app.app.test_client()
        page = client.post("/", data={"mode": "demo"}, base_url="http://127.0.0.1:5000")
        build_id = page.text.split('name="build_id" value="')[1].split('"')[0]
        send = lambda data: client.post("/download", data=data, base_url="http://127.0.0.1:5000")
        self.assertEqual(send({"build_id": build_id}).status_code, 403)
        self.assertEqual(send({"build_id": build_id, "reviewed": "on"}).status_code, 200)

    def test_ai_loop_retries_after_failure(self):
        # the AI call is faked here: this checks our loop, not the model
        replies = iter(["import subprocess", SAMPLE])
        original = generator.generate
        generator.generate = lambda *a: next(replies)
        try:
            *_, passed, attempts = app.build("", "docs", "users", False)
        finally:
            generator.generate = original
        self.assertEqual((passed, attempts), (True, 2))


if __name__ == "__main__":
    unittest.main()
