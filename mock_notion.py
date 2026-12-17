"""A fake Notion API used as the sandbox. No real data, no real token."""
import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

GOOD_TOKEN = "sandbox-token"
PAGE_SIZE = 2

USERS = [
    {"id": "u1", "name": "Alice Lee", "person": {"email": "alice@example.com"}, "type": "person"},
    {"id": "u2", "name": "Bob Kim", "person": {"email": "bob@example.com"}, "type": "person"},
    {"id": "u3", "name": "Carol Diaz", "person": {"email": "carol@example.com"}, "type": "person"},
    {"id": "u4", "name": "Dave Patel", "person": {"email": "dave@example.com"}, "type": "person"},
    {"id": "u5", "name": "Erin Park", "person": {"email": "erin@example.com"}, "type": "person"},
]

# pages edited in last 30 days per user (usage count)
EDIT_COUNTS = {"u1": 3, "u2": 2, "u3": 1, "u4": 1, "u5": 0}
EXPECTED_USAGE = dict(EDIT_COUNTS)


def make_pages(user_id):
    now = datetime.now(timezone.utc)
    count = EDIT_COUNTS.get(user_id, 0)
    pages = []
    for i in range(count):
        ts = (now - timedelta(days=i + 1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        pages.append({"id": f"p-{user_id}-{i}", "last_edited_time": ts,
                      "last_edited_by": {"id": user_id}})
    return pages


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

    def page_notion(self, items, query):
        # Notion uses start_cursor/page_size and returns has_more/next_cursor
        start = int(query.get("start_cursor", ["0"])[0] or "0")
        size = min(int(query.get("page_size", [str(PAGE_SIZE)])[0]), PAGE_SIZE)
        end = start + size
        chunk = items[start:end]
        has_more = end < len(items)
        next_cursor = str(end) if has_more else None
        self.reply(200, {"results": chunk, "has_more": has_more, "next_cursor": next_cursor})

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        auth = self.headers.get("Authorization", "")
        if auth != f"Bearer {GOOD_TOKEN}":
            return self.reply(401, {"object": "error", "status": 401, "message": "unauthorized"})
        if url.path == "/v1/users":
            if not self.server.sent_429:
                self.server.sent_429 = True
                return self.reply(429, {"object": "error", "status": 429, "message": "rate limited"},
                                  {"Retry-After": "1"})
            return self.page_notion(USERS, query)
        if url.path == "/v1/pages":
            if not self.server.sent_500:
                self.server.sent_500 = True
                return self.reply(500, {"object": "error", "status": 500, "message": "server error"})
            user_id = query.get("user_id", [None])[0]
            items = make_pages(user_id) if user_id else []
            return self.page_notion(items, query)
        self.reply(404, {"object": "error", "status": 404, "message": "Not Found"})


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
