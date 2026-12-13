import os
import sqlite3
from flask import Blueprint, render_template

from utils.event_scraper import CampusEventScraper, EventScraperError

event_bp = Blueprint('event', __name__)
DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'db', 'campusconnect.db')
DB_PATH = os.path.abspath(DB_PATH)  # Ensures full absolute path
CAMPUS_EVENTS_URL = os.environ.get(
    "CAMPUS_EVENTS_URL", "https://www.adrian.edu/calendar"
)


@event_bp.route("/events")
def events():
    scrape_error = None
    scraper = CampusEventScraper(CAMPUS_EVENTS_URL)
    try:
        scraped_events = scraper.fetch_and_parse()
        with sqlite3.connect(DB_PATH) as conn:
            scraper.store_events(scraped_events, conn)
    except EventScraperError as exc:
        scrape_error = str(exc)

    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT title, location, date FROM events")
        internal_events = cursor.fetchall()
        cursor.execute(
            "SELECT title, location, date, description FROM external_events"
        )
        external_events = cursor.fetchall()

    return render_template(
        "events.html",
        internal_events=internal_events,
        external_events=external_events,
        scrape_error=scrape_error,
    )