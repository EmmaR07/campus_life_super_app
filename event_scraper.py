import json
import re
import sqlite3
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup


class EventScraperError(Exception):
    pass


class CampusEventScraper:
    def __init__(self, url: str):
        self.url = url

    def fetch_and_parse(self) -> list[dict[str, str]]:
        response = self._get_page(self.url)
        soup = BeautifulSoup(response.text, 'html.parser')
        event_cards = soup.select(
            ".event-card, .event-item, .event, [data-event-id], [itemtype*='Event']"
        )
        if not event_cards:
            event_cards = soup.select("article")
        if not event_cards:
            raise EventScraperError(
                "No event listings were found. Check that the URL is public "
                "and that its HTML uses supported event selectors."
            )

        events = []
        for item in event_cards:
            title = self._extract_text(
                item, ".event-title, .title, [itemprop='name'], h1, h2, h3"
            )
            date = item.get("data-date") or self._extract_text(
                item,
                ".event-date, .date, [itemprop='startDate'], time, [class*='date']",
            )
            location = self._extract_text(
                item,
                ".event-location, [itemprop='location'], "
                "[class*='location'], [class*='venue']",
            )
            description = self._extract_text(
                item,
                ".event-description, [itemprop='description'], [class*='description']",
            )

            if not location or not description:
                details = self._fetch_event_details(item, response.url)
                title = details.get("name") or title
                date = date or details.get("startDate", "")
                location = location or details.get("location", "")
                description = description or details.get("description", "")

            if not title or not date:
                continue
            events.append(
                {
                    'title': title,
                    'date': date,
                    'location': location,
                    'description': description,
                }
            )

        if not events:
            raise EventScraperError(
                "No complete event listings were found. Check the page's event selectors."
            )

        return events

    def _get_page(self, url):
        try:
            response = requests.get(url, timeout=15)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise EventScraperError(
                f"Could not fetch campus events from {url}: {exc}"
            ) from exc

        if re.search(r"/(?:webapp/)?auth/login(?:/|$)", urlparse(response.url).path, re.I):
            raise EventScraperError(
                "The campus events URL redirected to a login page. "
                "Use a publicly accessible events URL."
            )

        return response

    def _fetch_event_details(self, item, calendar_url):
        href = item.get("href")
        if not href:
            return {}

        detail_url = urljoin(calendar_url, href)
        if urlparse(detail_url).netloc != urlparse(calendar_url).netloc:
            return {}

        soup = BeautifulSoup(self._get_page(detail_url).text, 'html.parser')
        event_data = self._find_event_schema(soup)
        if event_data:
            location = event_data.get("location", "")
            if isinstance(location, dict):
                address = location.get("address", {})
                if isinstance(address, dict):
                    location = ", ".join(
                        part
                        for part in (
                            location.get("name", ""),
                            address.get("streetAddress", ""),
                            address.get("addressLocality", ""),
                            address.get("addressRegion", ""),
                        )
                        if part
                    )
                else:
                    location = location.get("name", "")
            return {
                "name": self.clean_text(event_data.get("name") or ""),
                "startDate": self.clean_text(event_data.get("startDate") or ""),
                "location": self.clean_text(location) if isinstance(location, str) else "",
                "description": self.clean_text(event_data.get("description") or ""),
            }

        return {
            "name": self._extract_text(soup, "h1"),
            "startDate": self._extract_text(soup, ".dates, time"),
            "location": self._extract_text(
                soup, ".event-location, [itemprop='location'], [class*='location']"
            ),
            "description": self._extract_text(
                soup, "[itemprop='description'], .event-description"
            ),
        }

    @classmethod
    def _find_event_schema(cls, soup):
        for script in soup.select("script[type='application/ld+json']"):
            try:
                data = json.loads(script.string or script.get_text())
            except json.JSONDecodeError:
                continue
            event_data = cls._find_event_dict(data)
            if event_data is not None:
                return event_data
        return {}

    @classmethod
    def _find_event_dict(cls, data):
        if isinstance(data, dict):
            event_type = data.get("@type", [])
            if event_type == "Event" or (
                isinstance(event_type, list) and "Event" in event_type
            ):
                return data
            for value in data.values():
                event_data = cls._find_event_dict(value)
                if event_data is not None:
                    return event_data
        elif isinstance(data, list):
            for value in data:
                event_data = cls._find_event_dict(value)
                if event_data is not None:
                    return event_data
        return None

    @staticmethod
    def clean_text(text):
        return re.sub(r'\s+', ' ', text).strip()

    @classmethod
    def _extract_text(cls, item, selector):
        element = item.select_one(selector)
        if element is None:
            return ""
        return cls.clean_text(
            element.get("datetime") or element.get_text(" ", strip=True)
        )

    def store_events(
        self, events: list[dict[str, str]], db_connection: sqlite3.Connection
    ) -> None:
        cursor = db_connection.cursor()
        with db_connection:
            cursor.execute("DELETE FROM external_events")
            cursor.executemany(
                """
                INSERT INTO external_events (title, date, location, description)
                VALUES (?, ?, ?, ?)
                """,
                [
                    (
                        event['title'],
                        event['date'],
                        event['location'],
                        event['description'],
                    )
                    for event in events
                ],
            )
