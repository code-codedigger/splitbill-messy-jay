import re

_RUPEE_AMOUNT = re.compile(r"^\d+\.\d{2}$")


def parse_rupee_cents(value):
    if not isinstance(value, str):
        raise ValueError("amount")
    match = _RUPEE_AMOUNT.fullmatch(value)
    if match is None:
        raise ValueError("amount")
    rupees, paise = value.split(".")
    cents = int(rupees) * 100 + int(paise)
    if cents <= 0:
        raise ValueError("amount")
    return cents


def to_float(value):
    if not isinstance(value, str):
        return float(value)
    cents = parse_rupee_cents(value)
    return cents / 100


def round_rupees(value):
    if isinstance(value, str):
        cents = parse_rupee_cents(value)
        return cents / 100
    return round(float(value), 2)


def as_money(value):
    if isinstance(value, str):
        cents = parse_rupee_cents(value)
    elif isinstance(value, int):
        cents = value
    else:
        cents = int(round(float(value) * 100))
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"
