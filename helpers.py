# AI assistance (Gemini) was used for architectural planning, debugging, and documentation.
from decimal import Decimal, InvalidOperation
from functools import wraps
from flask import redirect, session


def login_required(f):
    """Decorate routes to require login."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get("user_id") is None:
            return redirect("/login")
        return f(*args, **kwargs)
    return decorated_function


def format_currency(cents):
    """Format integer subunits (e.g., 1250) into a 2-decimal string (12.50)."""
    if cents is None:
        return "0.00"
    return f"{cents / 100:,.2f}"


def parse_amount_to_cents(amount_str, allow_zero=False):
    """Convert a decimal string input into exact integer subunits."""
    if amount_str is None or not str(amount_str).strip():
        raise ValueError("Amount is required.")
    try:
        value = Decimal(str(amount_str).strip())
    except InvalidOperation:
        raise ValueError("Invalid numeric amount.")

    if allow_zero:
        if value < 0:
            raise ValueError("Amount cannot be negative.")
    else:
        if value <= 0:
            raise ValueError("Amount must be greater than zero.")

    cents = value * 100
    if cents != int(cents):
        raise ValueError("Amount cannot have more than two decimal places.")
    return int(cents)


def calculate_equal_split(total_cents, member_ids):
    """
    Split total_cents evenly across member_ids.
    Any remainder subunits are distributed 1 unit at a time to the first members
    so the sum always equals total_cents.
    """
    if not member_ids:
        raise ValueError("At least one member must be selected.")

    n = len(member_ids)
    base_share = total_cents // n
    remainder = total_cents % n

    splits = {}
    for index, member_id in enumerate(member_ids):
        splits[member_id] = base_share + (1 if index < remainder else 0)
    return splits


def simplify_debts(member_balances):
    """
    Compute the minimum set of transfers to settle all balances.
    member_balances: list of dicts [{"id": int, "name": str, "net_cents": int}, ...]
    Positive net_cents means owed money; negative net_cents means owes money.
    """
    debtors = []
    creditors = []

    for m in member_balances:
        if m["net_cents"] < 0:
            debtors.append([m["id"], m["name"], -m["net_cents"]])
        elif m["net_cents"] > 0:
            creditors.append([m["id"], m["name"], m["net_cents"]])

    # Sort largest balances first for greedy matching
    debtors.sort(key=lambda x: x[2], reverse=True)
    creditors.sort(key=lambda x: x[2], reverse=True)

    transfers = []
    i, j = 0, 0

    while i < len(debtors) and j < len(creditors):
        debtor_id, debtor_name, debt = debtors[i]
        creditor_id, creditor_name, credit = creditors[j]
        settled = min(debt, credit)

        transfers.append({
            "from_id": debtor_id,
            "from_name": debtor_name,
            "to_id": creditor_id,
            "to_name": creditor_name,
            "amount_cents": settled,
        })

        debtors[i][2] -= settled
        creditors[j][2] -= settled

        if debtors[i][2] == 0:
            i += 1
        if creditors[j][2] == 0:
            j += 1

    return transfers