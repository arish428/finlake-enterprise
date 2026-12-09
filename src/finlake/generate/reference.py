"""Static reference data and the FX curve used by the source generator."""

from __future__ import annotations

import math
from datetime import date, timedelta

BRANCHES = [
    (1, "PAR-OP", "Paris Opera", "Paris", "Ile-de-France", "FR", date(1998, 4, 12)),
    (2, "LYO-PA", "Lyon Part-Dieu", "Lyon", "Auvergne-Rhone-Alpes", "FR", date(2004, 9, 1)),
    (3, "LIL-CE", "Lille Centre", "Lille", "Hauts-de-France", "FR", date(2008, 2, 18)),
    (4, "BRU-EU", "Brussels European", "Brussels", "Brussels", "BE", date(2001, 6, 7)),
    (5, "ANT-ME", "Antwerp Meir", "Antwerp", "Flanders", "BE", date(2011, 11, 3)),
    (6, "GVA-RH", "Geneva Rhone", "Geneva", "Geneva", "CH", date(1994, 1, 20)),
    (7, "ZRH-BA", "Zurich Bahnhof", "Zurich", "Zurich", "CH", date(1996, 5, 14)),
    (8, "LUX-KI", "Luxembourg Kirchberg", "Luxembourg", "Luxembourg", "LU", date(2006, 3, 28)),
]

PRODUCTS = [
    (1, "CHK-EUR", "Everyday Checking", "CHECKING", "EUR"),
    (2, "SAV-EUR", "Savings Account", "SAVINGS", "EUR"),
    (3, "SAV-PRM", "Premium Savings", "SAVINGS", "EUR"),
    (4, "CHK-USD", "USD Checking", "CHECKING", "USD"),
    (5, "CC-STD", "Standard Credit Card", "CREDIT_CARD", "EUR"),
    (6, "CC-PRM", "Premium Credit Card", "CREDIT_CARD", "EUR"),
    (7, "PLN-PER", "Personal Loan", "LOAN", "EUR"),
    (8, "MTG-HOM", "Home Mortgage", "MORTGAGE", "EUR"),
    (9, "CHK-GBP", "GBP Checking", "CHECKING", "GBP"),
    (10, "SAV-CHF", "CHF Savings", "SAVINGS", "CHF"),
]

MERCHANT_CATEGORIES = [
    ("5411", "Groceries", "EVERYDAY"),
    ("5812", "Restaurants", "EVERYDAY"),
    ("4111", "Local transport", "TRAVEL"),
    ("4511", "Airlines", "TRAVEL"),
    ("5541", "Fuel", "EVERYDAY"),
    ("5912", "Pharmacy", "EVERYDAY"),
    ("5732", "Electronics", "RETAIL"),
    ("5651", "Apparel", "RETAIL"),
    ("7011", "Hotels", "TRAVEL"),
    ("4900", "Utilities", "BILLS"),
    ("6011", "ATM", "CASH"),
    ("7995", "Betting", "RESTRICTED"),
]

CITIES = {
    "FR": [("Paris", "Ile-de-France", "75002"), ("Lyon", "Auvergne-Rhone-Alpes", "69003"), ("Lille", "Hauts-de-France", "59000"), ("Bordeaux", "Nouvelle-Aquitaine", "33000")],
    "BE": [("Brussels", "Brussels", "1000"), ("Antwerp", "Flanders", "2000"), ("Ghent", "Flanders", "9000")],
    "CH": [("Geneva", "Geneva", "1204"), ("Zurich", "Zurich", "8001"), ("Lausanne", "Vaud", "1003")],
    "LU": [("Luxembourg", "Luxembourg", "1855"), ("Esch-sur-Alzette", "Luxembourg", "4002")],
    "DE": [("Berlin", "Berlin", "10115"), ("Munich", "Bavaria", "80331"), ("Cologne", "North Rhine-Westphalia", "50667")],
}

FX_BASE = {"EUR": 1.0, "USD": 1.08, "GBP": 0.85, "CHF": 0.96}


def eur_rate(currency: str, day: date) -> float:
    base = FX_BASE[currency]
    if currency == "EUR":
        return 1.0
    wobble = 0.015 * math.sin(day.toordinal() / 11.0)
    return round(base + wobble, 6)


def iter_days(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)
