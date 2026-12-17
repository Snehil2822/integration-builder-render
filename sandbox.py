"""Runs a connector against a fake provider API and reports what passed."""
import json
import os
import subprocess
import sys
import tempfile

import mock_calendly
import mock_github
import mock_openweather
import mock_notion

MOCKS = {
    "calendly": mock_calendly,
    "github": mock_github,
    "openweather": mock_openweather,
    "notion": mock_notion,
}


def run(code, server, token):
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "connector.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        # clean environment: the generated code cannot see our real secrets
        env = {"INTEGRATION_TOKEN": token, "INTEGRATION_BASE_URL": server.url,
               "PATH": os.environ.get("PATH", ""), "NO_PROXY": "127.0.0.1"}
        if "SYSTEMROOT" in os.environ:  # Windows cannot open sockets without it
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        try:
            return subprocess.run([sys.executable, path], cwd=folder, env=env,
                                  capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess([], 1, "", "timed out after 60s")


def test(code, provider="calendly"):
    mock = MOCKS.get(provider, mock_calendly)
    server = mock.start()
    try:
        good = run(code, server, mock.GOOD_TOKEN)
        calls = list(server.log)
        bad = run(code, server, "wrong-token-123")
    finally:
        server.shutdown()
        server.server_close()

    logs = (good.stderr or "") + (bad.stderr or "")
    try:
        out = json.loads(good.stdout)
    except (ValueError, TypeError):
        out = None

    results = mock.evaluate(good, bad, calls, out)
    return results, (good.stderr or "")[-3000:]
