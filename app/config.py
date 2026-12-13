import os


def database_path():
    return os.getenv("SPLITBILL_DB", os.getenv("DB_PATH", "splitbill.db"))


def currency_label():
    return os.getenv("SPLITBILL_CURRENCY", os.getenv("CURRENCY", "Rs"))
