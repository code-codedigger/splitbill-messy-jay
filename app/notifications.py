import os


def format_summary(group_name, transfers):
    currency = os.getenv("CURRENCY", "Rs")
    if not transfers:
        return group_name + " is settled"
    bits = [group_name]
    for transfer in transfers:
        bits.append(
            transfer["from"]
            + " pays "
            + transfer["to"]
            + " "
            + currency
            + " "
            + transfer["amount"]
        )
    return " | ".join(bits)
