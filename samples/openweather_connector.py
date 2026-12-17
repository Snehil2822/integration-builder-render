"""OpenWeather connector: city weather + forecast summary. Read-only (GET requests only).

Settings come from environment variables:
  INTEGRATION_TOKEN     OpenWeather API key
  INTEGRATION_BASE_URL  optional, used to point at the sandbox
"""
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

log = logging.getLogger("openweather")

DEFAULT_URL = "https://api.openweathermap.org"
MAX_TRIES = 5
CITIES = ["London", "Paris", "Berlin", "Madrid", "Rome"]


class ApiError(Exception):
    pass


class WeatherClient:
    def __init__(self, token, base_url=DEFAULT_URL):
        if not token:
            raise ApiError("INTEGRATION_TOKEN is not set")
        self.token = token
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()

    def get(self, path, params=None):
        params = dict(params or {}, appid=self.token)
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
                raise ApiError("403: access denied for this API key")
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


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        client = WeatherClient(os.environ.get("INTEGRATION_TOKEN"),
                               os.environ.get("INTEGRATION_BASE_URL", DEFAULT_URL))
        users = []
        usage = []
        for city in CITIES:
            w = client.get("/data/2.5/weather", {"q": city})
            users.append({
                "id": str(w.get("name", city)),
                "name": w.get("name", city),
                "email": "",
                "role": "location",
            })
            forecast = client.get("/data/2.5/forecast", {"q": city})
            items = forecast.get("list", [])
            last = items[-1].get("dt_txt") if items else None
            usage.append({
                "user_id": str(w.get("name", city)),
                "meetings": len(items),  # count of forecast entries (activity metric)
                "last_meeting_at": last,
            })
    except ApiError as e:
        log.error("%s", e)
        sys.exit(1)
    log.info("done: %d locations", len(users))
    print(json.dumps({"users": users, "usage": usage}, indent=2))


if __name__ == "__main__":
    main()
