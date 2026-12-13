import os

from fastapi.testclient import TestClient

from app.config import currency_label, database_path
from app.currency_utils import as_money, parse_rupee_cents, round_rupees, to_float
from app.db import get_group, insert_expense, insert_group, list_expenses
from app.exceptions import swallow
from app.main import create_app
from app.models import expense_payload, group_payload, transfer_payload
from app.notifications import format_summary
from app.routes_expenses import _check_expense
from app.routes_groups import _require_name
from app.settlement_engine import balances_for, settle


def make_client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", os.path.join(tmp_path, "contract.db"))
    return TestClient(create_app())


def test_group_contract_and_apostrophe_name(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    response = client.post(
        "/groups",
        json={"name": "Dinner", "participants": ["O'Brien", "Dev", "Rhea"]},
    )
    assert response.status_code == 201
    assert response.json() == {
        "id": response.json()["id"],
        "name": "Dinner",
        "participants": ["O'Brien", "Dev", "Rhea"],
    }
    assert client.get(f"/groups/{response.json()['id']}").status_code == 200


def test_settlement_contract_with_omitted_participants(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    group = client.post(
        "/groups",
        json={"name": "Dinner", "participants": ["Dev", "Rhea", "Asha"]},
    ).json()
    response = client.post(
        f"/groups/{group['id']}/expenses",
        json={"payer": "Asha", "amount": "100.00", "description": "dinner"},
    )
    assert response.status_code == 201
    settlement = client.get(f"/groups/{group['id']}/settlement").json()
    assert settlement == {
        "transfers": [
            {"from": "Dev", "to": "Asha", "amount": "34.00"},
            {"from": "Rhea", "to": "Asha", "amount": "33.00"},
        ]
    }


def test_selected_participants_and_self_payment(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    group = client.post(
        "/groups",
        json={"name": "Lunch", "participants": ["Asha", "Dev", "Rhea"]},
    ).json()
    group_id = group["id"]
    response = client.post(
        f"/groups/{group_id}/expenses",
        json={
            "payer": "Asha",
            "amount": "30.00",
            "description": "lunch",
            "participants": ["Asha"],
        },
    )
    assert response.status_code == 201
    assert client.get(f"/groups/{group_id}/settlement").json()["transfers"] == []


def test_invalid_requests_are_not_server_errors(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    group = client.post(
        "/groups",
        json={"name": "Dinner", "participants": ["Asha", "Dev"]},
    ).json()
    group_id = group["id"]

    assert client.get("/groups/999/settlement").status_code == 404
    assert client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "bad", "description": "dinner"},
    ).status_code in (400, 422)
    assert client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Nobody", "amount": "10.00", "description": "dinner"},
    ).status_code in (400, 422)
    assert client.post("/groups", json={"name": "", "participants": ["Asha"]}).status_code in (400, 422)
    assert client.post("/groups", json={"name": "Dinner", "participants": [" "]}).status_code in (400, 422)


def test_currency_and_configuration(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", str(tmp_path / "db.sqlite"))
    monkeypatch.setenv("SPLITBILL_CURRENCY", "₹")
    assert database_path().endswith("db.sqlite")
    assert currency_label() == "₹"
    assert parse_rupee_cents("100.00") == 10000
    assert to_float("100.00") == 100.0
    assert round_rupees("100.00") == 100.0
    assert round_rupees(100.001) == 100.0
    assert as_money(3400) == "34.00"
    assert as_money("34.00") == "34.00"


def test_bad_currency_inputs():
    bad_values = [None, 100, "", "100", "100.0", "-1.00", "NaN", " 100.00"]
    for value in bad_values:
        try:
            parse_rupee_cents(value)
        except ValueError:
            pass
        else:
            raise AssertionError(f"accepted invalid amount: {value!r}")


def test_db_crud_and_models(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", str(tmp_path / "storage.db"))
    group_id = insert_group("O'Brien Dinner", ["O'Brien", "Dev"])
    group = get_group(group_id)
    assert group["participants"] == ["O'Brien", "Dev"]
    expense_id = insert_expense(group_id, "O'Brien", "20.00", "dinner", ["O'Brien", "Dev"])
    expenses = list_expenses(group_id)
    assert expenses[0]["id"] == expense_id
    assert group_payload(group_id, "O'Brien Dinner", ["O'Brien", "Dev"])["name"] == "O'Brien Dinner"
    assert expense_payload(expense_id, "O'Brien", "20.00", "dinner", ["O'Brien", "Dev"])["amount"] == "20.00"
    assert transfer_payload("Dev", "O'Brien", "10.00")["amount"] == "10.00"


def test_settlement_unit_and_summary():
    expenses = [{"payer": "Asha", "amount": "100.00", "participants": ["Dev", "Rhea", "Asha"]}]
    balances = balances_for(expenses, ["Dev", "Rhea", "Asha"])
    assert balances == {"Dev": -3400, "Rhea": -3300, "Asha": 6700}
    transfers = settle(expenses, ["Dev", "Rhea", "Asha"])
    assert transfers[0]["amount"] == "34.00"
    assert format_summary("Dinner", transfers).startswith("Dinner | ")
    assert format_summary("Dinner", []) == "Dinner is settled"


def test_exception_decorator_branches():
    @swallow
    def missing():
        raise LookupError("missing")

    @swallow
    def invalid():
        raise ValueError("bad")

    @swallow
    def failed():
        raise RuntimeError("boom")

    assert missing().status_code == 404
    assert invalid().status_code == 422
    assert failed().status_code == 500


def test_additional_currency_and_settlement_branches():
    assert to_float(12) == 12.0
    assert as_money(34.001) == "34.00"
    assert as_money(-34) == "-0.34"

    expenses = [{"payer": "Asha", "amount": "100.01", "participants": ["Dev", "Rhea", "Asha"]}]
    balances = balances_for(expenses, ["Dev", "Rhea", "Asha"])
    assert sum(balances.values()) == 0
    assert settle([], ["Asha", "Dev"]) == []


def test_group_validation_and_summary_routes(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    assert client.post("/groups", json=None).status_code in (400, 422)
    assert client.post("/groups", json={"name": "Dinner", "participants": []}).status_code in (400, 422)
    assert client.post("/groups", json={"name": "Dinner", "participants": ["Asha", "Asha"]}).status_code in (400, 422)

    group = client.post("/groups", json={"name": "Dinner", "participants": ["Asha", "Dev"]}).json()
    group_id = group["id"]
    assert client.get(f"/groups/{group_id}/summary").status_code == 200
    assert client.get("/groups/999").status_code == 404


def test_expense_validation_branches(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    group = client.post("/groups", json={"name": "Dinner", "participants": ["Asha", "Dev"]}).json()
    group_id = group["id"]

    assert client.post(f"/groups/{group_id}/expenses", json=None).status_code in (400, 422)
    assert client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "", "amount": "10.00", "description": "dinner"},
    ).status_code in (400, 422)
    assert client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "10.00"},
    ).status_code in (400, 422)
    assert client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "10.00", "description": "dinner", "participants": []},
    ).status_code in (400, 422)
    assert client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "10.00", "description": "dinner", "participants": ["Nobody"]},
    ).status_code in (400, 422)
    assert client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "10.00", "description": "dinner", "participants": ["Asha", "Asha"]},
    ).status_code in (400, 422)


def test_direct_validation_and_missing_resources(tmp_path, monkeypatch):
    direct_cases = [
        None,
        {"payer": "Asha", "amount": "10.00", "description": None},
        {"payer": "Asha", "amount": "10.00", "description": "dinner", "participants": [""]},
    ]
    for case in direct_cases:
        try:
            _check_expense(case, ["Asha", "Dev"])
        except (ValueError, TypeError):
            pass
        else:
            raise AssertionError("invalid expense accepted")

    for case in [
        None,
        {},
        {"name": "Dinner", "participants": []},
        {"name": "Dinner", "participants": ["Asha", "Asha"]},
    ]:
        try:
            _require_name(case)
        except (ValueError, TypeError):
            pass
        else:
            raise AssertionError("invalid group accepted")

    try:
        parse_rupee_cents("0.00")
    except ValueError:
        pass
    else:
        raise AssertionError("zero amount accepted")

    client = make_client(tmp_path, monkeypatch)
    missing_expense = client.post(
        "/groups/999/expenses",
        json={"payer": "Asha", "amount": "10.00", "description": "x"},
    )
    assert missing_expense.status_code == 404
    assert client.get("/groups/999/summary").status_code == 404
