"""A fake GitHub API used as the sandbox. No real data, no real token."""
import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

GOOD_TOKEN = "sandbox-token"
PAGE_SIZE = 2

MEMBERS = [
    {"id": 1, "login": "alice", "name": "Alice Lee", "email": "alice@example.com", "role": "admin"},
    {"id": 2, "login": "bob", "name": "Bob Kim", "email": "bob@example.com", "role": "member"},
    {"id": 3, "login": "carol", "name": "Carol Diaz", "email": "carol@example.com", "role": "member"},
    {"id": 4, "login": "dave", "name": "Dave Patel", "email": "dave@example.com", "role": "member"},
    {"id": 5, "login": "erin", "name": "Erin Park", "email": "erin@example.com", "role": "member"},
]

# events per user in last 30 days (used for usage count)
EVENT_COUNTS = {"alice": 3, "bob": 2, "carol": 1, "dave": 1, "erin": 0}
EXPECTED_USAGE = {str(m["id"]): EVENT_COUNTS[m["login"]] for m in MEMBERS}


def make_events(login):
    now = datetime.now(timezone.utc)
    count = EVENT_COUNTS.get(login, 0)
    events = []
    for i in range(count):
        ts = (now - timedelta(days=i + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        events.append({"id": f"{login}-{i}", "type": "PushEvent", "created_at": ts,
                        "actor": {"login": login}})
    return events


class MockServer(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.sent_429 = False
        self.sent_500 = False
        self.log = []

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, headers=None):
        self.server.log.append((self.command, urlparse(self.path).path, status))
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def page(self, items, query):
        page = int(query.get("page", ["1"])[0])
        size = min(int(query.get("per_page", [str(PAGE_SIZE)])[0]), PAGE_SIZE)
        start = (page - 1) * size
        end = start + size
        chunk = items[start:end]
        self.reply(200, chunk)

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        auth = self.headers.get("Authorization", "")
        if auth != f"Bearer {GOOD_TOKEN}" and auth != f"token {GOOD_TOKEN}":
            return self.reply(401, {"message": "Bad credentials"})
        if url.path == "/user":
            return self.reply(200, {"login": "admin", "name": "Admin", "email": "admin@example.com", "type": "User"})
        if url.path == "/orgs/demo/members":
            if not self.server.sent_429:
                self.server.sent_429 = True
                return self.reply(429, {"message": "rate limit"}, {"Retry-After": "1"})
            return self.page(MEMBERS, query)
        if url.path.startswith("/users/") and url.path.endswith("/events"):
            if not self.server.sent_500:
                self.server.sent_500 = True
                return self.reply(500, {"message": "server error"})
            login = url.path.split("/")[2]
            return self.page(make_events(login), query)
        # support /orgs/demo/members/{login} role lookup not needed
        self.reply(404, {"message": "Not Found"})


def start():
    server = MockServer()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def evaluate(good, bad, calls, out):
    try:
        ids = {str(u["id"]) for u in out["users"]}
        meetings = {str(r["user_id"]): int(r["meetings"]) for r in out["usage"]}
    except Exception:
        ids, meetings = set(), {}

    def retried(status):
        for i, (_, path, s) in enumerate(calls):
            if s == status:
                return any(p == path and c == 200 for _, p, c in calls[i + 1:])
        return False

    logs = (good.stderr or "") + (bad.stderr or "")
    return [
        ("Runs without crashing", good.returncode == 0),
        ("Gets all 5 users across pages", len(ids) == 5),
        ("Activity counts are correct", meetings == EXPECTED_USAGE),
        ("Waits and retries after rate limit (429)", retried(429)),
        ("Retries after server error (500)", retried(500)),
        ("Only reads data (GET)", bool(calls) and all(m == "GET" for m, _, _ in calls)),
        ("Stops cleanly on a bad token", bad.returncode != 0 and "401" in (bad.stderr or "")
         and "Traceback" not in (bad.stderr or "")),
        ("Writes logs", "GET" in (good.stderr or "") or "INFO" in (good.stderr or "")),
        ("Token never appears in logs",
         GOOD_TOKEN not in logs and "wrong-token-123" not in logs),
    ]
