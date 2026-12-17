"""Calendly connector: users + meeting usage. Read-only (GET requests only).

Settings come from environment variables:
  INTEGRATION_TOKEN     Calendly personal access token (admin or owner)
  INTEGRATION_BASE_URL  optional, used to point at the sandbox
"""
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

log = logging.getLogger("calendly")

DEFAULT_URL = "https://api.calendly.com"
MAX_TRIES = 5


class ApiError(Exception):
    pass


class CalendlyClient:
    def __init__(self, token, base_url=DEFAULT_URL):
        if not token:
            raise ApiError("INTEGRATION_TOKEN is not set")
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {token}"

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
                raise ApiError("403: token lacks a scope, or is not an admin/owner")
            if r.status_code == 429:
                wait = int(r.headers.get("Retry-After")
                           or r.headers.get("X-RateLimit-Reset") or 60)
                log.warning("rate limited, waiting %ss", wait)
                time.sleep(wait)
                continue
            if r.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            raise ApiError(f"{r.status_code} from {path}")
        raise ApiError(f"gave up on {path} after {MAX_TRIES} tries")

    def paginate(self, path, params):
        params = dict(params, count=100)
        seen = set()
        while True:
            body = self.get(path, params)
            yield from body["collection"]
            token = body["pagination"].get("next_page_token")
            if not token:
                return
            if token in seen:
                raise ApiError("pagination is looping, stopping")
            seen.add(token)
            params["page_token"] = token


def get_organization(client):
    return client.get("/users/me")["resource"]["current_organization"]


def get_users(client, org):
    rows = client.paginate("/organization_memberships", {"organization": org})
    return [{"id": m["user"]["uri"], "name": m["user"]["name"],
             "email": m["user"]["email"], "role": m["role"]} for m in rows]


def get_usage(client, org, users, days=30):
    """Calendly has no usage endpoint, so we count meetings each user hosted."""
    now = datetime.now(timezone.utc)
    usage = {u["id"]: {"user_id": u["id"], "meetings": 0, "last_meeting_at": None}
             for u in users}
    events = client.paginate("/scheduled_events", {
        "organization": org,
        "status": "active",
        "min_start_time": (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "max_start_time": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    for event in events:
        for host in event.get("event_memberships", []):
            row = usage.get(host.get("user"))
            if row is None:
                continue  # host has since left the organization
            row["meetings"] += 1
            if not row["last_meeting_at"] or event["start_time"] > row["last_meeting_at"]:
                row["last_meeting_at"] = event["start_time"]
    return list(usage.values())


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        client = CalendlyClient(os.environ.get("INTEGRATION_TOKEN"),
                                os.environ.get("INTEGRATION_BASE_URL", DEFAULT_URL))
        org = get_organization(client)
        users = get_users(client, org)
        usage = get_usage(client, org, users)
    except ApiError as e:
        log.error("%s", e)
        sys.exit(1)
    log.info("done: %d users", len(users))
    print(json.dumps({"users": users, "usage": usage}, indent=2))


if __name__ == "__main__":
    main()
