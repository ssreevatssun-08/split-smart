# SplitSmart: Group Expense & Settlement Manager
#### Video Demo: https://youtu.be/j8eEMlHkqqk

## Overview

SplitSmart is a full-stack web application built with Python, Flask, SQLite, Bootstrap 5, and Chart.js that simplifies shared expense tracking and debt settlement for roommates, study groups, and travel companions. When multiple people pay for shared bills—such as meals, cab rides, rent, or utilities—tracking who owes whom quickly becomes confusing, especially when some bills are split equally while others require custom per-person amounts.

SplitSmart solves this by maintaining a centralized group ledger, validating every split down to the exact currency subunit, computing each member's net financial position, and running a greedy debt-simplification algorithm to reduce circular debts into the minimum number of peer-to-peer repayments.

## Key Features

- **User Authentication:** Secure account registration, login, and session management using Werkzeug password hashing (`generate_password_hash` and `check_password_hash`) and a `@login_required` route decorator.
- **Flexible Group Creation:** Logged-in users can create multiple expense groups and add any number of group members by name without requiring every roommate or trip participant to register an account first.
- **Equal & Custom Bill Splitting:** Supports both equal splits across selected participants and exact custom-amount splits, enforcing server-side validation so custom shares always equal the total bill.
- **Deterministic Subunit Remainder Handling:** When an equal split cannot divide evenly (such as `100.00` split 3 ways), the application distributes the leftover single subunits (`33.34`, `33.33`, `33.33`) so total owed never drifts from total paid.
- **Debt Simplification Engine:** Aggregates every member's payments, shares owed, and past settlements to compute net balances and generate the fewest transfers required to clear all debts.
- **One-Click Settlement Recording:** Clicking **Settle** next to a suggested transfer logs a permanent record in the `settlements` table and immediately recalculates group balances without deleting historical expense records.
- **Interactive Category Analytics:** Fetches aggregated category spending asynchronously from a JSON API endpoint and renders a responsive Chart.js doughnut chart.

## Project Architecture & File Breakdown

- **`app.py`**: The main Flask application containing all HTTP routes, database connection helpers with foreign-key enforcement (`PRAGMA foreign_keys = ON`), input validation, transactional expense insertion, net balance aggregation, settlement recording, and the `/api/group/<int:group_id>/summary` JSON endpoint.
- **`helpers.py`**: Pure Python utility functions separated from web routing logic:
  - `login_required`: Decorator restricting group routes to authenticated sessions.
  - `parse_amount_to_cents`: Uses Python's `Decimal` module to parse user currency inputs into exact integer subunits and reject invalid numbers or more than two decimal places.
  - `calculate_equal_split`: Divides integer amounts across selected members and distributes modulo remainders cleanly.
  - `simplify_debts`: Separates members into debtors and creditors, sorts both lists by magnitude, and greedily pairs the largest debtor with the largest creditor in $O(N \log N)$ time.
  - `format_currency`: Custom Jinja2 filter formatting integer subunits back into comma-separated two-decimal strings.
- **`schema.sql`**: Relational SQLite database definition creating six normalized tables (`users`, `groups`, `members`, `expenses`, `expense_splits`, and `settlements`) with `CHECK` constraints and `ON DELETE CASCADE` referential integrity.
- **`expenses.db`**: The SQLite database storing user accounts, groups, expenses, per-member shares, and completed settlements.
- **`static/charts.js`**: Client-side JavaScript module that reads the active group ID from the `<canvas>` element, fetches category totals from `/api/group/<id>/summary` using the Fetch API, and initializes the Chart.js doughnut visualization.
- **`static/styles.css`**: Custom styling rules supplementing Bootstrap 5, including card elevation and tabular numeral alignment (`font-variant-numeric: tabular-nums`) for currency columns.
- **`templates/layout.html`**: Base Jinja2 template importing Bootstrap 5, custom CSS, the responsive navigation bar, and dismissible flash alert banners.
- **`templates/register.html` & `templates/login.html`**: Authentication forms for creating an account and signing in.
- **`templates/index.html`**: User dashboard featuring a group-creation form alongside responsive cards summarizing each group's member count and participant names.
- **`templates/group.html`**: Main workspace displaying the interactive Equal/Custom expense form, suggested simplified transfers with **Settle** actions, member net balance badges, the Chart.js category breakdown, the itemized expense ledger, and recorded settlement history.

## Database Schema

1. **`users`**: Stores registered application users (`id`, unique `username`, `hash`).
2. **`groups`**: Stores expense groups (`id`, `name`, `created_by` referencing `users.id`, `created_at`).
3. **`members`**: Stores participants belonging to a group (`id`, `group_id`, `name`, optional `user_id`).
4. **`expenses`**: Stores top-level bill records (`id`, `group_id`, `paid_by` referencing `members.id`, `description`, `category`, `amount_cents`, `created_at`).
5. **`expense_splits`**: Stores each participant's share for a given expense (`id`, `expense_id`, `member_id`, `share_cents`).
6. **`settlements`**: Stores completed debt repayments (`id`, `group_id`, `payer_id`, `receiver_id`, `amount_cents`, `settled_at`).

## Design Decisions & Tradeoffs

- **Integer Subunits Instead of Floating-Point Numbers:** Storing money as binary floats (`REAL`) introduces precision errors (such as `0.1 + 0.2 = 0.30000000000000004`), which can cause strict equality checks on custom splits to fail. Storing all values as integer subunits (`amount_cents` and `share_cents`) and parsing inputs via `decimal.Decimal` guarantees exact arithmetic across every transaction.
- **Separating `members` from `users`:** Requiring every participant in a shared trip or hostel room to register an account before logging a single bill creates unnecessary friction. Decoupling group members from authenticated user accounts lets a single organizer manage shared expenses immediately while preserving relational foreign keys.
- **Greedy Debt Simplification vs. Pairwise Tracking:** Tracking debts strictly between individual pairs often forces three people to make multiple circular payments when a single transfer would settle the same net positions. Computing each member's net balance (`total_paid - total_owed + settlements_paid - settlements_received`) and matching largest debtors to largest creditors minimizes the total number of real-world payments.

## How to Run Locally

1. Clone or open the `expense-manager` directory and create a virtual environment:
   ```bash
   python -m venv venv