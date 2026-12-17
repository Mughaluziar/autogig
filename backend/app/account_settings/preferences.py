"""Display preferences: the time zone dates are shown in, and the currency amounts are shown in.

Stored on the account as `preferences` ({timeZone, currency}). Nothing is charged or paid out in the display currency:
payments stay in USD, and the page converts only for display. New Agent Fleet schedules start in this time zone.
"""
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIME_ZONE = "UTC"
DEFAULT_CURRENCY = "USD"
SETTLEMENT_CURRENCY = "USD"

# ISO 4217 codes offered for display, with their English names.
CURRENCIES: dict[str, str] = {
    "USD": "US dollar", "EUR": "Euro", "GBP": "British pound", "CAD": "Canadian dollar", "AUD": "Australian dollar",
    "NZD": "New Zealand dollar", "CHF": "Swiss franc", "JPY": "Japanese yen", "CNY": "Chinese yuan",
    "INR": "Indian rupee", "BDT": "Bangladeshi taka", "PKR": "Pakistani rupee", "LKR": "Sri Lankan rupee",
    "NPR": "Nepalese rupee", "PHP": "Philippine peso", "IDR": "Indonesian rupiah", "MYR": "Malaysian ringgit",
    "SGD": "Singapore dollar", "THB": "Thai baht", "VND": "Vietnamese dong", "AED": "UAE dirham",
    "SAR": "Saudi riyal", "TRY": "Turkish lira", "EGP": "Egyptian pound", "NGN": "Nigerian naira",
    "KES": "Kenyan shilling", "ZAR": "South African rand", "BRL": "Brazilian real", "MXN": "Mexican peso",
    "ARS": "Argentine peso", "COP": "Colombian peso", "PLN": "Polish zloty", "UAH": "Ukrainian hryvnia",
    "SEK": "Swedish krona", "NOK": "Norwegian krone", "DKK": "Danish krone",
}


class PreferenceError(ValueError):
    pass


def valid_time_zone(name: str) -> str:
    name = (name or "").strip()
    if not name or len(name) > 64 or name.startswith(("/", ".")) or ".." in name:
        raise PreferenceError("Choose a time zone from the list, for example Europe/London.")
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise PreferenceError("Choose a time zone from the list, for example Europe/London.") from None
    return name


def valid_currency(code: str) -> str:
    code = (code or "").strip().upper()
    if code not in CURRENCIES:
        raise PreferenceError("Choose a currency from the list.")
    return code


def of(doc: dict | None) -> dict:
    stored = (doc or {}).get("preferences") or {}
    return {"timeZone": stored.get("timeZone") or DEFAULT_TIME_ZONE,
            "currency": stored.get("currency") or DEFAULT_CURRENCY}


def out(doc: dict) -> dict:
    return {**of(doc), "settlementCurrency": SETTLEMENT_CURRENCY,
            "currencies": [{"code": c, "name": n} for c, n in CURRENCIES.items()]}
