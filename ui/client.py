"""Thin HTTP client for the Daily Tracker API, used by the Streamlit app."""
from __future__ import annotations

import os
from datetime import date

import requests

DEFAULT_API_URL = "http://localhost:8000"


class ApiError(Exception):
    """The API refused a request or could not be reached; the text is for the user."""


def api_url() -> str:
    return os.environ.get("DAILY_TRACKER_API_URL", DEFAULT_API_URL).rstrip("/")


def _explain(response: requests.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        return response.text or f"HTTP {response.status_code}"
    if isinstance(detail, list):  # validation errors
        parts = []
        for item in detail:
            where = ".".join(str(p) for p in item.get("loc", []) if p != "body")
            message = item.get("msg", "").removeprefix("Value error, ")
            parts.append(f"{where}: {message}" if where else message)
        return "; ".join(parts)
    return str(detail)


class ApiClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or api_url()).rstrip("/")
        self.session = requests.Session()

    def _request(self, method: str, path: str, ok_missing: bool = False, **kwargs):
        try:
            response = self.session.request(method, self.base_url + path, timeout=30, **kwargs)
        except requests.RequestException as exc:
            raise ApiError(
                f"Cannot reach the Daily Tracker API at {self.base_url}. Is it running? ({exc})"
            ) from exc
        if ok_missing and response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise ApiError(_explain(response))
        return response.json() if response.content else None

    # entries
    def get_entry(self, day: date) -> dict | None:
        return self._request("GET", f"/api/daily-entries/{day}", ok_missing=True)

    def list_entries(self) -> list[dict]:
        return self._request("GET", "/api/daily-entries")

    def save_entry(self, day: date, payload: dict) -> dict:
        return self._request("PUT", f"/api/daily-entries/{day}", json=payload)

    def delete_entry(self, day: date) -> None:
        self._request("DELETE", f"/api/daily-entries/{day}")

    def entry_history(self, day: date) -> list[dict]:
        return self._request("GET", f"/api/daily-entries/{day}/history")

    # meals
    def list_meals(self, day: date | None = None) -> list[dict]:
        params = {"day": str(day)} if day else None
        return self._request("GET", "/api/meals", params=params)

    def add_meal(self, payload: dict) -> dict:
        return self._request("POST", "/api/meals", json=payload)

    def update_meal(self, meal_id: int, payload: dict) -> dict:
        return self._request("PUT", f"/api/meals/{meal_id}", json=payload)

    def delete_meal(self, meal_id: int) -> None:
        self._request("DELETE", f"/api/meals/{meal_id}")

    # data
    def insights(self, today: date) -> dict:
        return self._request("GET", "/api/insights", params={"today": str(today)})

    def export(self) -> dict:
        return self._request("GET", "/api/export")

    def import_bundle(self, bundle: dict, on_conflict: str = "skip") -> dict:
        return self._request(
            "POST", "/api/import", params={"on_conflict": on_conflict}, json=bundle
        )
