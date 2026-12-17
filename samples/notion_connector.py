"""Notion connector: workspace users + recently edited pages. Read-only (GET requests only).

Settings come from environment variables:
  INTEGRATION_TOKEN     Notion integration token
  INTEGRATION_BASE_URL  optional, used to point at the sandbox

Note: real Notion search uses POST; this demo uses simplified GET endpoints for the sandbox.
"""
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

log = logging.getLogger("notion")

DEFAULT_URL = "https://api.notion.com"
MAX_TRIES = 5


class ApiError(Exception):
    pass


class NotionClient:
    def __init__(self, token, base_url=DEFAULT_URL):
        if not token:
            raise ApiError("INTEGRATION_TOKEN is not set")
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {token}"
        self.session.headers["Notion-Version"] = "2022-06-28"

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
                raise ApiError("401: token is invalid or missing")
            if r.status_code == 403:
                raise ApiError("403: token lacks access to this resource")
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
        params = dict(params or {}, page_size=2)
        while True:
            body = self.get(path, params)
            results = body.get("results", [])
            yield from results
            if not body.get("has_more"):
                return
            nxt = body.get("next_cursor")
            if not nxt:
                return
            params["start_cursor"] = nxt


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        client = NotionClient(os.environ.get("INTEGRATION_TOKEN"),
                              os.environ.get("INTEGRATION_BASE_URL", DEFAULT_URL))
        users = []
        for u in client.paginate("/v1/users"):
            if u.get("type") != "person":
                continue
            users.append({
                "id": u["id"],
                "name": u.get("name") or u["id"],
                "email": (u.get("person") or {}).get("email", ""),
                "role": "member",
            })
        usage = []
        for u in users:
            count = 0
            last = None
            for page in client.paginate("/v1/pages", {"user_id": u["id"]}):
                count += 1
                ts = page.get("last_edited_time")
                if ts and (last is None or ts > last):
                    last = ts
            usage.append({"user_id": u["id"], "meetings": count, "last_meeting_at": last})
    except ApiError as e:
        log.error("%s", e)
        sys.exit(1)
    log.info("done: %d users", len(users))
    print(json.dumps({"users": users, "usage": usage}, indent=2))


if __name__ == "__main__":
    main()
