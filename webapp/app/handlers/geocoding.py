from urllib.parse import urlsplit

import requests
from flask import current_app

from .db import connection


def fill_destination(order_id):
    with connection() as db:
        order = db.execute("""SELECT address,fulfillment_method,destination_lat,destination_lon
            FROM orders WHERE id=?""", (order_id,)).fetchone()
    if not order or order["fulfillment_method"] != "delivery" or not order["address"].strip():
        return "not_applicable"
    if order["destination_lat"] is not None and order["destination_lon"] is not None:
        return "existing"

    endpoint = current_app.config["GEOCODING_URL"]
    try:
        url = urlsplit(endpoint)
    except ValueError:
        return "unconfigured"
    if url.scheme != "https" or not url.hostname or url.hostname == "nominatim.openstreetmap.org":
        return "unconfigured"

    address = order["address"]
    try:
        response = requests.get(endpoint, timeout=(2, 3), allow_redirects=False, params={
            "q": address, "countrycodes": "il", "format": "jsonv2", "addressdetails": 1, "limit": 5,
        })
        response.raise_for_status()
        results = response.json()
        if response.status_code != 200 or not isinstance(results, list):
            return "unavailable"

        points = set()
        for result in results:
            if not isinstance(result, dict):
                continue
            details = result.get("address")
            if not isinstance(details, dict) or not details.get("house_number"):
                continue
            try:
                lat, lon = float(result["lat"]), float(result["lon"])
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                points.add((lat, lon))
    except (requests.RequestException, ValueError):
        current_app.logger.warning("Destination lookup unavailable for order %s", order_id)
        return "unavailable"

    if len(points) != 1:
        return "no_match"
    lat, lon = points.pop()
    with connection(write=True) as db:
        changed = db.execute("""UPDATE orders SET destination_lat=?,destination_lon=?
            WHERE id=? AND address=? AND fulfillment_method='delivery'
            AND (destination_lat IS NULL OR destination_lon IS NULL)""", (lat, lon, order_id, address)).rowcount
    return "updated" if changed else "existing"
