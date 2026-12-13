import os
import sqlite3

from flask import Blueprint, render_template
from utils.api_client import APIClient, APIClientError

api_bp = Blueprint('api', __name__)
DB_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'db', 'campusconnect.db')
)
API_URL = os.environ.get(
    "TOMORROW_IO_API_URL", "https://api.tomorrow.io/v4/weather/forecast"
)
LOCATION = os.environ.get("TOMORROW_IO_LOCATION", "42.3478,-71.0466")


@api_bp.route("/api")
def api():
    api_error = None
    api_client = APIClient(API_URL, DB_PATH, LOCATION)
    try:
        api_client.fetch_and_store()
    except APIClientError as exc:
        api_error = str(exc)

    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        api_data = conn.execute(
            "SELECT title, description, created_at FROM api_data ORDER BY id"
        ).fetchall()

    return render_template(
        "api.html", api_data=api_data, api_error=api_error
    )
