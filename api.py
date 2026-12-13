import os
import re
import sqlite3

import requests


class APIClientError(Exception):
    pass


class APIClient:
    def __init__(self, api_url, db_path, location):
        self.api_url = api_url
        self.db_path = db_path
        self.location = location

    def fetch_and_store(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS api_data (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

        api_key = os.environ.get("TOMORROW_IO_API_KEY")
        if not api_key:
            raise APIClientError(
                "Set TOMORROW_IO_API_KEY in the environment to load the forecast."
            )

        params = {
            "location": self.location,
            "apikey": api_key,
            "timesteps": "1d",
            "units": "imperial",
        }
        try:
            response = requests.get(self.api_url, params=params, timeout=15)
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError):
            raise APIClientError(
                "The weather API request failed or returned invalid JSON."
            ) from None

        forecasts = self._extract_forecasts(payload)
        if not forecasts:
            raise APIClientError("The weather API returned no forecast entries.")

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM api_data")
            cursor.executemany(
                "INSERT INTO api_data (title, description) VALUES (?, ?)",
                forecasts,
            )

    @classmethod
    def _extract_forecasts(cls, payload):
        if not isinstance(payload, dict):
            return []

        timelines = payload.get("timelines")
        if not isinstance(timelines, dict):
            return []

        entries = timelines.get("daily") or timelines.get("hourly") or []
        if not isinstance(entries, list):
            return []

        forecasts = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            values = entry.get("values")
            if not isinstance(values, dict):
                continue

            title = cls._clean_text(entry.get("time") or "Weather forecast")
            description = "; ".join(
                f"{cls._clean_text(key)}: {cls._clean_text(value)}"
                for key, value in values.items()
                if value is not None
            )
            forecasts.append((title, description))

        return forecasts

    @staticmethod
    def _clean_text(value):
        without_tags = re.sub(r"<[^>]+>", "", str(value))
        return re.sub(r"\s+", " ", without_tags).strip()
