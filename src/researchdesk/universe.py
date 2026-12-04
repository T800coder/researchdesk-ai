"""Company lists used across the project.

These are configuration (which companies, and what to search for), not data values.
"""

from __future__ import annotations

# D18: the 10 companies used for the news classifier evaluation, with the search phrase
# sent to Google News. Phrases are chosen to be unambiguous ("ITC Limited", not "ITC").
HEADLINE_COMPANIES: dict[str, str] = {
    "INFY": "Infosys",
    "TCS": "Tata Consultancy Services",
    "HDFCBANK": "HDFC Bank",
    "ICICIBANK": "ICICI Bank",
    "RELIANCE": "Reliance Industries",
    "ITC": "ITC Limited",
    "SUNPHARMA": "Sun Pharma",
    "BAJFINANCE": "Bajaj Finance",
    "MARUTI": "Maruti Suzuki",
    "LT": "Larsen & Toubro",
}
