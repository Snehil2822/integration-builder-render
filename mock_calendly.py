"""A fake Calendly used as the sandbox. No real data, no real token.

It misbehaves on purpose: tiny pages, one 429, one 500, rejects bad tokens.
"""
import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

GOOD_TOKEN = "sandbox-token"
ORG = "https://api.calendly.com/organizations/ORG1"
PAGE_SIZE = 2


def user_uri(i):
    return f"https://api.calendly.com/users/U{i}"


MEMBERS = [{"role": "owner" if i == 1 else "user", "organization": ORG,
            "user": {"uri": user_uri(i), "name": f"Test User {i}",
                     "email": f"user{i}@example.com"}} for i in range(1, 6)]


def make_events():
    now = datetime.now(timezone.utc)
    events = []
    # who hosted how many meetings: U5 hosts none (an unused licence)
    hosts = [1, 1, 1, 2, 2, 3, 4]
    for n, host in enumerate(hosts):
        start = (now - timedelta(days=n + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        events.append({"uri": f"E{n}", "status": "active", "start_time": start,
                       "event_memberships": [{"user": user_uri(host)}]})
    events.append({"uri": "E-cancelled", "status": "canceled",
                   "start_time": events[0]["start_time"],
                   "event_memberships": [{"user": user_uri(4)}]})
    return events


EXPECTED_MEETINGS = {user_uri(1): 3, user_uri(2): 2, user_uri(3): 1,
                     user_uri(4): 1, user_uri(5): 0}

def evaluate(good, bad, calls, out):
    try:
        ids = {u["id"] for u in out["users"]}
        meetings = {r["user_id"]: r["meetings"] for r in out["usage"]}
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
        ("Meeting counts are correct", meetings == EXPECTED_MEETINGS),
        ("Waits and retries after rate limit (429)", retried(429)),
        ("Retries after server error (500)", retried(500)),
        ("Only reads data (GET)", bool(calls) and all(m == "GET" for m, _, _ in calls)),
        ("Stops cleanly on a bad token", bad.returncode != 0 and "401" in (bad.stderr or "")
         and "Traceback" not in (bad.stderr or "")),
        ("Writes logs", "GET" in (good.stderr or "") or "INFO" in (good.stderr or "")),
        ("Token never appears in logs",
         GOOD_TOKEN not in logs and "wrong-token-123" not in logs),
    ]



class MockServer(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.events = make_events()
        self.sent_429 = False
        self.sent_500 = False
        self.log = []  # (method, path, status)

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
        start = int(query.get("page_token", ["0"])[0])
        end = start + PAGE_SIZE
        nxt = str(end) if end < len(items) else None
        self.reply(200, {"collection": items[start:end],
                         "pagination": {"next_page_token": nxt}})

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if self.headers.get("Authorization") != f"Bearer {GOOD_TOKEN}":
            return self.reply(401, {"title": "Unauthenticated"})
        if url.path == "/users/me":
            return self.reply(200, {"resource": {"current_organization": ORG}})
        if url.path == "/organization_memberships":
            if not self.server.sent_429:
                self.server.sent_429 = True
                return self.reply(429, {"title": "Too Many Requests"},
                                  {"X-RateLimit-Reset": "1"})
            return self.page(MEMBERS, query)
        if url.path == "/scheduled_events":
            if not self.server.sent_500:
                self.server.sent_500 = True
                return self.reply(500, {"title": "Server Error"})
            events = self.server.events
            if "status" in query:
                events = [e for e in events if e["status"] == query["status"][0]]
            return self.page(events, query)
        self.reply(404, {"title": "Not Found"})


def start():
    server = MockServer()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
