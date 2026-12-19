# AI assistance (Gemini) was used for architectural planning, debugging, and documentation.
import os
import sqlite3
from flask import Flask, flash, jsonify, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from helpers import (
    calculate_equal_split,
    format_currency,
    login_required,
    parse_amount_to_cents,
    simplify_debts,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "cs50-expense-manager-dev-key")
app.jinja_env.filters["currency"] = format_currency

DATABASE = "expenses.db"


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@app.after_request
def after_request(response):
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Expires"] = 0
    response.headers["Pragma"] = "no-cache"
    return response


@app.route("/")
@login_required
def index():
    db = get_db()
    groups = db.execute(
        """
        SELECT g.id, g.name, g.created_at,
               COUNT(m.id) AS member_count,
               GROUP_CONCAT(m.name, ', ') AS member_names
        FROM groups g
        LEFT JOIN members m ON g.id = m.group_id
        WHERE g.created_by = ?
        GROUP BY g.id
        ORDER BY g.created_at DESC
        """,
        (session["user_id"],),
    ).fetchall()
    db.close()
    return render_template("index.html", groups=groups)


@app.route("/groups/create", methods=["POST"])
@login_required
def create_group():
    name = request.form.get("name", "").strip()
    members_raw = request.form.get("members", "").strip()

    if not name:
        flash("Group name is required.", "danger")
        return redirect("/")

    seen = set()
    member_names = []
    for raw in members_raw.split(","):
        cleaned = raw.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            member_names.append(cleaned)

    if len(member_names) < 2:
        flash("Enter at least 2 distinct member names separated by commas.", "danger")
        return redirect("/")

    db = get_db()
    cursor = db.execute(
        "INSERT INTO groups (name, created_by) VALUES (?, ?)",
        (name, session["user_id"]),
    )
    group_id = cursor.lastrowid

    for member_name in member_names:
        db.execute(
            "INSERT INTO members (group_id, name) VALUES (?, ?)",
            (group_id, member_name),
        )

    db.commit()
    db.close()

    flash(f"Group '{name}' created!", "success")
    return redirect("/")


@app.route("/group/<int:group_id>/delete", methods=["POST"])
@login_required
def delete_group(group_id):
    db = get_db()
    group = db.execute(
        "SELECT id, name FROM groups WHERE id = ? AND created_by = ?",
        (group_id, session["user_id"]),
    ).fetchone()

    if group is None:
        db.close()
        flash("Group not found.", "danger")
        return redirect("/")

    db.execute("DELETE FROM groups WHERE id = ?", (group_id,))
    db.commit()
    db.close()

    flash(f"Deleted group '{group['name']}' and all its history.", "info")
    return redirect("/")


@app.route("/group/<int:group_id>")
@login_required
def group_detail(group_id):
    db = get_db()
    group = db.execute(
        "SELECT * FROM groups WHERE id = ? AND created_by = ?",
        (group_id, session["user_id"]),
    ).fetchone()

    if group is None:
        db.close()
        flash("Group not found.", "danger")
        return redirect("/")

    members = db.execute(
        "SELECT * FROM members WHERE group_id = ? ORDER BY id ASC",
        (group_id,),
    ).fetchall()

    raw_expenses = db.execute(
        """
        SELECT id, description, category, amount_cents, created_at
        FROM expenses
        WHERE group_id = ?
        ORDER BY created_at DESC, id DESC
        """,
        (group_id,),
    ).fetchall()

    expenses = []
    for exp in raw_expenses:
        payers = db.execute(
            """
            SELECT m.name, ep.paid_cents
            FROM expense_payers ep
            JOIN members m ON ep.member_id = m.id
            WHERE ep.expense_id = ?
            ORDER BY m.id ASC
            """,
            (exp["id"],),
        ).fetchall()

        if len(payers) == 1:
            paid_summary = payers[0]["name"]
        else:
            paid_summary = ", ".join(
                f"{p['name']} ({format_currency(p['paid_cents'])})" for p in payers
            )

        splits = db.execute(
            """
            SELECT m.name, es.share_cents
            FROM expense_splits es
            JOIN members m ON es.member_id = m.id
            WHERE es.expense_id = ?
            ORDER BY m.id ASC
            """,
            (exp["id"],),
        ).fetchall()
        split_text = ", ".join(
            f"{s['name']} ({format_currency(s['share_cents'])})" for s in splits
        )

        exp_dict = dict(exp)
        exp_dict["paid_by_summary"] = paid_summary
        exp_dict["split_summary"] = split_text
        expenses.append(exp_dict)

    balances = []
    for m in members:
        paid = db.execute(
            """
            SELECT COALESCE(SUM(ep.paid_cents), 0) AS total
            FROM expense_payers ep
            JOIN expenses e ON ep.expense_id = e.id
            WHERE e.group_id = ? AND ep.member_id = ?
            """,
            (group_id, m["id"]),
        ).fetchone()["total"]

        owed = db.execute(
            """
            SELECT COALESCE(SUM(es.share_cents), 0) AS total
            FROM expense_splits es
            JOIN expenses e ON es.expense_id = e.id
            WHERE e.group_id = ? AND es.member_id = ?
            """,
            (group_id, m["id"]),
        ).fetchone()["total"]

        settled_paid = db.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM settlements WHERE group_id = ? AND payer_id = ?",
            (group_id, m["id"]),
        ).fetchone()["total"]

        settled_received = db.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM settlements WHERE group_id = ? AND receiver_id = ?",
            (group_id, m["id"]),
        ).fetchone()["total"]

        net_cents = paid - owed + settled_paid - settled_received
        balances.append({
            "id": m["id"],
            "name": m["name"],
            "net_cents": net_cents,
        })

    transfers = simplify_debts(balances)

    settlements = db.execute(
        """
        SELECT s.id, s.amount_cents, s.settled_at,
               p.name AS payer_name, r.name AS receiver_name
        FROM settlements s
        JOIN members p ON s.payer_id = p.id
        JOIN members r ON s.receiver_id = r.id
        WHERE s.group_id = ?
        ORDER BY s.settled_at DESC, s.id DESC
        """,
        (group_id,),
    ).fetchall()

    db.close()
    return render_template(
        "group.html",
        group=group,
        members=members,
        expenses=expenses,
        balances=balances,
        transfers=transfers,
        settlements=settlements,
    )


@app.route("/group/<int:group_id>/expense", methods=["POST"])
@login_required
def add_expense(group_id):
    db = get_db()
    group = db.execute(
        "SELECT * FROM groups WHERE id = ? AND created_by = ?",
        (group_id, session["user_id"]),
    ).fetchone()

    if group is None:
        db.close()
        flash("Group not found.", "danger")
        return redirect("/")

    members = db.execute(
        "SELECT * FROM members WHERE group_id = ? ORDER BY id ASC",
        (group_id,),
    ).fetchall()
    valid_member_ids = {m["id"] for m in members}

    description = request.form.get("description", "").strip()
    category = request.form.get("category", "Other").strip()
    payer_mode = request.form.get("payer_mode", "single")
    split_type = request.form.get("split_type", "equal")

    if not description:
        db.close()
        flash("Expense description is required.", "danger")
        return redirect(f"/group/{group_id}")

    try:
        amount_cents = parse_amount_to_cents(request.form.get("amount"))
    except ValueError as err:
        db.close()
        flash(str(err), "danger")
        return redirect(f"/group/{group_id}")

    payers = {}
    if payer_mode == "single":
        try:
            paid_by = int(request.form.get("paid_by", 0))
        except ValueError:
            paid_by = 0

        if paid_by not in valid_member_ids:
            db.close()
            flash("Please select a valid payer.", "danger")
            return redirect(f"/group/{group_id}")

        payers[paid_by] = amount_cents

    elif payer_mode == "multiple":
        total_paid = 0
        for m in members:
            raw_paid = request.form.get(f"paid_{m['id']}", "").strip()
            if not raw_paid:
                continue
            try:
                paid_val = parse_amount_to_cents(raw_paid, allow_zero=True)
            except ValueError as err:
                db.close()
                flash(f"Invalid payment amount for {m['name']}: {err}", "danger")
                return redirect(f"/group/{group_id}")
            if paid_val > 0:
                payers[m["id"]] = paid_val
                total_paid += paid_val

        if total_paid != amount_cents:
            db.close()
            flash(
                f"Total paid ({format_currency(total_paid)}) must equal the bill total ({format_currency(amount_cents)}).",
                "danger",
            )
            return redirect(f"/group/{group_id}")
    else:
        db.close()
        flash("Invalid payer mode.", "danger")
        return redirect(f"/group/{group_id}")

    if split_type == "equal":
        raw_ids = request.form.getlist("split_members")
        try:
            selected_ids = [int(mid) for mid in raw_ids if int(mid) in valid_member_ids]
        except ValueError:
            selected_ids = []

        if not selected_ids:
            db.close()
            flash("Select at least one member to split the expense.", "danger")
            return redirect(f"/group/{group_id}")

        splits = calculate_equal_split(amount_cents, selected_ids)

    elif split_type == "custom":
        splits = {}
        total_custom = 0
        for m in members:
            raw_val = request.form.get(f"custom_{m['id']}", "").strip()
            if not raw_val:
                continue
            try:
                share = parse_amount_to_cents(raw_val, allow_zero=True)
            except ValueError as err:
                db.close()
                flash(f"Invalid share for {m['name']}: {err}", "danger")
                return redirect(f"/group/{group_id}")
            if share > 0:
                splits[m["id"]] = share
                total_custom += share

        if total_custom != amount_cents:
            db.close()
            flash(
                f"Custom shares ({format_currency(total_custom)}) must equal the total bill ({format_currency(amount_cents)}).",
                "danger",
            )
            return redirect(f"/group/{group_id}")
    else:
        db.close()
        flash("Invalid split type.", "danger")
        return redirect(f"/group/{group_id}")

    primary_payer_id = next(iter(payers))

    try:
        cursor = db.execute(
            """
            INSERT INTO expenses (group_id, paid_by, description, category, amount_cents)
            VALUES (?, ?, ?, ?, ?)
            """,
            (group_id, primary_payer_id, description, category, amount_cents),
        )
        expense_id = cursor.lastrowid

        for member_id, paid_cents in payers.items():
            db.execute(
                """
                INSERT INTO expense_payers (expense_id, member_id, paid_cents)
                VALUES (?, ?, ?)
                """,
                (expense_id, member_id, paid_cents),
            )

        for member_id, share_cents in splits.items():
            db.execute(
                """
                INSERT INTO expense_splits (expense_id, member_id, share_cents)
                VALUES (?, ?, ?)
                """,
                (expense_id, member_id, share_cents),
            )
        db.commit()
    except sqlite3.Error:
        db.rollback()
        db.close()
        flash("Database error while saving expense.", "danger")
        return redirect(f"/group/{group_id}")

    db.close()
    flash("Expense added!", "success")
    return redirect(f"/group/{group_id}")


@app.route("/group/<int:group_id>/expense/<int:expense_id>/delete", methods=["POST"])
@login_required
def delete_expense(group_id, expense_id):
    db = get_db()
    group = db.execute(
        "SELECT id FROM groups WHERE id = ? AND created_by = ?",
        (group_id, session["user_id"]),
    ).fetchone()

    if group is None:
        db.close()
        flash("Group not found.", "danger")
        return redirect("/")

    db.execute(
        "DELETE FROM expenses WHERE id = ? AND group_id = ?",
        (expense_id, group_id),
    )
    db.commit()
    db.close()

    flash("Expense deleted.", "info")
    return redirect(f"/group/{group_id}")


@app.route("/group/<int:group_id>/settle", methods=["POST"])
@login_required
def settle_debt(group_id):
    db = get_db()
    group = db.execute(
        "SELECT * FROM groups WHERE id = ? AND created_by = ?",
        (group_id, session["user_id"]),
    ).fetchone()

    if group is None:
        db.close()
        flash("Group not found.", "danger")
        return redirect("/")

    members = db.execute(
        "SELECT id FROM members WHERE group_id = ?",
        (group_id,),
    ).fetchall()
    valid_member_ids = {m["id"] for m in members}

    try:
        payer_id = int(request.form.get("payer_id", 0))
        receiver_id = int(request.form.get("receiver_id", 0))
        amount_cents = int(request.form.get("amount_cents", 0))
    except ValueError:
        db.close()
        flash("Invalid settlement data.", "danger")
        return redirect(f"/group/{group_id}")

    if payer_id not in valid_member_ids or receiver_id not in valid_member_ids or payer_id == receiver_id:
        db.close()
        flash("Invalid payer or receiver.", "danger")
        return redirect(f"/group/{group_id}")

    if amount_cents <= 0:
        db.close()
        flash("Settlement amount must be greater than zero.", "danger")
        return redirect(f"/group/{group_id}")

    db.execute(
        """
        INSERT INTO settlements (group_id, payer_id, receiver_id, amount_cents)
        VALUES (?, ?, ?, ?)
        """,
        (group_id, payer_id, receiver_id, amount_cents),
    )
    db.commit()
    db.close()

    flash("Settlement recorded!", "success")
    return redirect(f"/group/{group_id}")


@app.route("/group/<int:group_id>/settlement/<int:settlement_id>/delete", methods=["POST"])
@login_required
def delete_settlement(group_id, settlement_id):
    db = get_db()
    group = db.execute(
        "SELECT id FROM groups WHERE id = ? AND created_by = ?",
        (group_id, session["user_id"]),
    ).fetchone()

    if group is None:
        db.close()
        flash("Group not found.", "danger")
        return redirect("/")

    db.execute(
        "DELETE FROM settlements WHERE id = ? AND group_id = ?",
        (settlement_id, group_id),
    )
    db.commit()
    db.close()

    flash("Settlement removed.", "info")
    return redirect(f"/group/{group_id}")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirmation = request.form.get("confirmation", "")

        if not username or not password:
            flash("Username and password are required.", "danger")
            return render_template("register.html")
        if password != confirmation:
            flash("Passwords do not match.", "danger")
            return render_template("register.html")

        db = get_db()
        try:
            cursor = db.execute(
                "INSERT INTO users (username, hash) VALUES (?, ?)",
                (username, generate_password_hash(password)),
            )
            db.commit()
            session["user_id"] = cursor.lastrowid
        except sqlite3.IntegrityError:
            db.close()
            flash("That username is already taken.", "danger")
            return render_template("register.html")

        db.close()
        flash("Account created!", "success")
        return redirect("/")

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    session.clear()

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            flash("Must provide username and password.", "danger")
            return render_template("login.html")

        db = get_db()
        user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        db.close()

        if user is None or not check_password_hash(user["hash"], password):
            flash("Invalid username or password.", "danger")
            return render_template("login.html")

        session["user_id"] = user["id"]
        return redirect("/")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.route("/api/group/<int:group_id>/summary")
@login_required
def group_summary_api(group_id):
    db = get_db()
    group = db.execute(
        "SELECT id FROM groups WHERE id = ? AND created_by = ?",
        (group_id, session["user_id"]),
    ).fetchone()

    if group is None:
        db.close()
        return jsonify({"error": "Group not found"}), 404

    rows = db.execute(
        """
        SELECT category, COALESCE(SUM(amount_cents), 0) AS total_cents
        FROM expenses
        WHERE group_id = ?
        GROUP BY category
        ORDER BY total_cents DESC
        """,
        (group_id,),
    ).fetchall()
    db.close()

    labels = [row["category"] for row in rows]
    totals = [round(row["total_cents"] / 100, 2) for row in rows]
    return jsonify({"labels": labels, "totals": totals})


if __name__ == "__main__":
    app.run(debug=True)