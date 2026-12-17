"""Supported API providers for the prototype."""

PROVIDERS = {
    "calendly": {
        "label": "Calendly",
        "allowed_hosts": {"api.calendly.com"},
        "sample": "samples/calendly_connector.py",
        "ask": "API client, auth setup, users and usage data, error handling, pagination, logging",
        "docs_hint": "Paste Calendly docs for Get current user, List organization memberships, and List scheduled events.",
    },
    "github": {
        "label": "GitHub",
        "allowed_hosts": {"api.github.com"},
        "sample": "samples/github_connector.py",
        "ask": "API client, auth setup, org members and recent activity (last 30 days), error handling, pagination, logging",
        "docs_hint": "Paste GitHub docs for Get the authenticated user / List organization members / List organization events or commits.",
    },
    "openweather": {
        "label": "OpenWeather",
        "allowed_hosts": {"api.openweathermap.org"},
        "sample": "samples/openweather_connector.py",
        "ask": "API client, auth setup, current weather and 5-day forecast for a list of cities, error handling, pagination, logging",
        "docs_hint": "Paste OpenWeather docs for Current Weather Data and 5 Day / 3 Hour Forecast.",
    },
    "notion": {
        "label": "Notion",
        "allowed_hosts": {"api.notion.com"},
        "sample": "samples/notion_connector.py",
        "ask": "API client, auth setup, workspace users and recently edited pages (last 30 days), error handling, pagination, logging",
        "docs_hint": "Paste Notion docs for List users and Search.",
    },
}

DEFAULT_PROVIDER = "calendly"


def get_provider(name):
    return PROVIDERS.get(name) or PROVIDERS[DEFAULT_PROVIDER]


def provider_names():
    return list(PROVIDERS.keys())
