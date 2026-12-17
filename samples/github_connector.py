"""GitHub connector: org members + recent activity. Read-only (GET requests only).

Settings come from environment variables:
  INTEGRATION_TOKEN     GitHub personal access token
  INTEGRATION_BASE_URL  optional, used to point at the sandbox
"""
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

log = logging.getLogger("github")

DEFAULT_URL = "https://api.github.com"
MAX_TRIES = 5


class ApiError(Exception):
    pass


class GitHubClient:
    def __init__(self, token, base_url=DEFAULT_URL):
        if not token:
            raise ApiError("INTEGRATION_TOKEN is not set")
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {token}"
        self.session.headers["Accept"] = "application/vnd.github+json"

    def get(self, path, params=None):
        for attempt in range(1, MAX_TRIES + 1):
            try:
                r = self.session.get(self.base_url + path, params=params,
                                     timeout=20, allow_redirects=False)
            except requests.RequestException as e:
                log.warning("network problem on %s: %s", path, type(e).__name__)
                time.sleep(2 ** attempt)
                continue

            log.info("GET %s -> %s", path, r.status_code)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 401:
                raise ApiError("401: token is invalid, expired or revoked")
            if r.status_code == 403:
                raise ApiError("403: token lacks a scope or access is forbidden")
            if r.status_code == 429:
                wait = int(r.headers.get("Retry-After") or 60)
                log.warning("rate limited, waiting %ss", wait)
                time.sleep(wait)
                continue
            if r.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            raise ApiError(f"{r.status_code} from {path}")
        raise ApiError(f"gave up on {path} after {MAX_TRIES} tries")

    def paginate(self, path, params=None):
        params = dict(params or {}, per_page=2)
        page = 1
        while True:
            body = self.get(path, dict(params, page=page))
            items = body if isinstance(body, list) else body.get("items", body.get("collection", []))
            if not items:
                return
            yield from items
            if len(items) < params["per_page"]:
                return
            page += 1


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        client = GitHubClient(os.environ.get("INTEGRATION_TOKEN"),
                              os.environ.get("INTEGRATION_BASE_URL", DEFAULT_URL))
        # confirm auth
        client.get("/user")
        rows = list(client.paginate("/orgs/demo/members"))
        users = []
        login_by_id = {}
        for m in rows:
            uid = str(m.get("id", m.get("login")))
            login = m.get("login", uid)
            login_by_id[uid] = login
            users.append({
                "id": uid,
                "name": m.get("name") or login,
                "email": m.get("email") or "",
                "role": m.get("role", "member"),
            })
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        usage = []
        for u in users:
            login = login_by_id[u["id"]]
            count = 0
            last = None
            for ev in client.paginate(f"/users/{login}/events"):
                created = ev.get("created_at")
                if created:
                    try:
                        ts = datetime.strptime(created, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                    except ValueError:
                        ts = None
                    if ts and ts < cutoff:
                        continue
                    if ts and (last is None or created > last):
                        last = created
                count += 1
            usage.append({"user_id": u["id"], "meetings": count, "last_meeting_at": last})
    except ApiError as e:
        log.error("%s", e)
        sys.exit(1)
    log.info("done: %d users", len(users))
    print(json.dumps({"users": users, "usage": usage}, indent=2))


if __name__ == "__main__":
    main()
