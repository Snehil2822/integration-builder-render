"""A fake OpenWeather API used as the sandbox. No real data, no real token."""
import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

GOOD_TOKEN = "sandbox-token"
CITIES = [
    {"id": "London", "name": "London", "country": "GB"},
    {"id": "Paris", "name": "Paris", "country": "FR"},
    {"id": "Berlin", "name": "Berlin", "country": "DE"},
    {"id": "Madrid", "name": "Madrid", "country": "ES"},
    {"id": "Rome", "name": "Rome", "country": "IT"},
]
# forecast entries per city (next 24h count) -> used as "meetings"
FORECAST_COUNTS = {"London": 3, "Paris": 2, "Berlin": 1, "Madrid": 1, "Rome": 0}
EXPECTED_USAGE = {c["id"]: FORECAST_COUNTS[c["id"]] for c in CITIES}


def make_forecast(city):
    now = datetime.now(timezone.utc)
    count = FORECAST_COUNTS.get(city, 0)
    items = []
    for i in range(count):
        ts = (now + timedelta(hours=3 * (i + 1))).strftime("%Y-%m-%d %H:%M:%S")
        items.append({"dt_txt": ts, "main": {"temp": 20 + i}, "weather": [{"main": "Clouds"}]})
    return items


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

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        token = query.get("appid", [None])[0] or self.headers.get("Authorization", "").replace("Bearer ", "")
        if token != GOOD_TOKEN:
            return self.reply(401, {"cod": 401, "message": "Invalid API key"})
        if url.path == "/data/2.5/weather":
            if not self.server.sent_429:
                self.server.sent_429 = True
                return self.reply(429, {"cod": 429, "message": "rate limit"}, {"Retry-After": "1"})
            q = (query.get("q", [""])[0]).split(",")[0]
            city = next((c for c in CITIES if c["id"] == q), None)
            if not city:
                return self.reply(404, {"cod": "404", "message": "city not found"})
            return self.reply(200, {"id": city["id"], "name": city["name"], "sys": {"country": city["country"]}, "main": {"temp": 18}})
        if url.path == "/data/2.5/forecast":
            if not self.server.sent_500:
                self.server.sent_500 = True
                return self.reply(500, {"cod": 500, "message": "server error"})
            q = (query.get("q", [""])[0]).split(",")[0]
            city = next((c for c in CITIES if c["id"] == q), None)
            if not city:
                return self.reply(404, {"cod": "404", "message": "city not found"})
            items = make_forecast(q)
            return self.reply(200, {"city": {"name": q}, "list": items})
        if url.path == "/data/2.5/group":
            # list cities current weather
            return self.reply(200, {"list": [{"id": c["id"], "name": c["name"], "sys": {"country": c["country"]}} for c in CITIES]})
        self.reply(404, {"cod": "404", "message": "Not Found"})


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
        ("Gets all 5 locations across pages/requests", len(ids) == 5),
        ("Forecast counts are correct", meetings == EXPECTED_USAGE),
        ("Waits and retries after rate limit (429)", retried(429)),
        ("Retries after server error (500)", retried(500)),
        ("Only reads data (GET)", bool(calls) and all(m == "GET" for m, _, _ in calls)),
        ("Stops cleanly on a bad token", bad.returncode != 0 and "401" in (bad.stderr or "")
         and "Traceback" not in (bad.stderr or "")),
        ("Writes logs", "GET" in (good.stderr or "") or "INFO" in (good.stderr or "")),
        ("Token never appears in logs",
         GOOD_TOKEN not in logs and "wrong-token-123" not in logs),
    ]
