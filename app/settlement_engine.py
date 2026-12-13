from app.currency_utils import as_money, parse_rupee_cents


def balances_for(expenses, members):
    balances = {member: 0 for member in members}
    for expense in expenses:
        cents = parse_rupee_cents(expense["amount"])
        participants = expense["participants"] or list(members)

        whole_rupees = cents // 100
        leftover_paise = cents % 100
        base_rupees, leftover_rupees = divmod(whole_rupees, len(participants))

        shares = {person: base_rupees * 100 for person in participants}
        for person in participants[:leftover_rupees]:
            shares[person] += 100

        if leftover_paise:
            base_paise, leftover_paise_units = divmod(leftover_paise, len(participants))
            for person in participants:
                shares[person] += base_paise
            for person in participants[:leftover_paise_units]:
                shares[person] += 1

        balances[expense["payer"]] += cents
        for person in participants:
            balances[person] -= shares[person]
    return balances


def settle(expenses, members):
    balances = balances_for(expenses, members)
    member_positions = {name: index for index, name in enumerate(members)}

    debtors = [
        (-balances[name], name)
        for name in members
        if balances[name] < -1
    ]
    creditors = [
        (balances[name], name)
        for name in members
        if balances[name] > 1
    ]

    debtors.sort(key=lambda item: member_positions[item[1]])
    creditors.sort(key=lambda item: member_positions[item[1]])

    transfers = []
    i = 0
    j = 0
    while i < len(debtors) and j < len(creditors):
        owed, debtor = debtors[i]
        due, creditor = creditors[j]
        paid = min(owed, due)
        transfers.append({"from": debtor, "to": creditor, "amount": as_money(paid)})
        owed -= paid
        due -= paid
        debtors[i] = (owed, debtor)
        creditors[j] = (due, creditor)
        if owed <= 0:
            i += 1
        if due <= 0:
            j += 1
    return transfers
