
from functools import wraps
from datetime import date
from pathlib import Path
import sys
import os
import sqlite3
import uuid

from receipt_ocr import extract_receipt_text
from receipt_parser import parse_receipt_text

from flask import (
    Flask, render_template, request, redirect, url_for,
    send_from_directory, session, flash
)

from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash


# Application folder
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = BASE_DIR


# Persistent data folders
UPLOAD_FOLDER = str(BASE_DIR / "uploads" / "receipts")
DATABASE = str(BASE_DIR / "instance" / "expenses.db")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(BASE_DIR / "instance", exist_ok=True)


# Flask application
app = Flask(
    __name__,
    template_folder=str(RESOURCE_DIR / "templates"),
    static_folder=str(RESOURCE_DIR / "static")
)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "dev-secret-key-change-this"
)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024



def get_db():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection

def login_required(route_function):
    @wraps(route_function)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to access this page.")
            return redirect(url_for("login"))
        return route_function(*args, **kwargs)
    return wrapper

def init_db():
    connection = get_db()

    connection.execute("""
        CREATE TABLE IF NOT EXISTS receipts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            filename TEXT NOT NULL,
            merchant TEXT NOT NULL,
            receipt_date TEXT,
            subtotal REAL NOT NULL DEFAULT 0,
            tax REAL NOT NULL DEFAULT 0,
            total REAL NOT NULL DEFAULT 0
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS receipt_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            receipt_id INTEGER NOT NULL,
            item_name TEXT NOT NULL,
            quantity REAL NOT NULL,
            unit_price REAL NOT NULL,
            item_total REAL NOT NULL,
            category TEXT,
            description TEXT,
            FOREIGN KEY (receipt_id) REFERENCES receipts(id)
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS manual_expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            expense_name TEXT NOT NULL,
            amount REAL NOT NULL,
            category TEXT NOT NULL,
            expense_date TEXT NOT NULL,
            description TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # Add new receipt columns to existing database if missing
    connection.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL
        )
    """)

    columns = [
        row["name"]
        for row in connection.execute(
            "PRAGMA table_info(receipts)"
        ).fetchall()
    ]

    if "user_id" not in columns:
        connection.execute(
            "ALTER TABLE receipts ADD COLUMN user_id INTEGER"
        )

    if "subtotal" not in columns:
        connection.execute(
            "ALTER TABLE receipts ADD COLUMN subtotal REAL NOT NULL DEFAULT 0"
        )

    if "tax" not in columns:
        connection.execute(
            "ALTER TABLE receipts ADD COLUMN tax REAL NOT NULL DEFAULT 0"
        )

    user_columns = [
        row["name"]
        for row in connection.execute(
            "PRAGMA table_info(users)"
        ).fetchall()
    ]

    if "username" not in user_columns:
        connection.execute(
            "ALTER TABLE users ADD COLUMN username TEXT"
        )

    connection.execute("""
        UPDATE users
        SET username = name
        WHERE username IS NULL OR username = ''
    """)

    connection.commit()
    connection.close()

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            flash("Please enter your ID and password.")
            return redirect(url_for("register"))

        connection = get_db()

        existing_user = connection.execute(
            "SELECT id FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if existing_user:
            connection.close()
            flash("This ID is already registered.")
            return redirect(url_for("register"))

        hashed_password = generate_password_hash(password)

        connection.execute("""
            INSERT INTO users (username, name, email, password)
            VALUES (?, ?, ?, ?)
        """, (username, username, username, hashed_password))

        connection.commit()
        connection.close()

        flash("Registration successful. Please log in.")
        return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        connection = get_db()

        user = connection.execute(
            "SELECT * FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        connection.close()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["user_name"] = user["username"]

            flash("Login successful.")
            return redirect(url_for("dashboard"))

        flash("Invalid ID or password.")
        return redirect(url_for("login"))

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("login"))



@app.route("/")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db()

    # Total spending from receipts and manual expenses
    total_expenses = connection.execute("""
        SELECT
            (
                SELECT COALESCE(SUM(total), 0)
                FROM receipts
                WHERE user_id = ?
            )
            +
            (
                SELECT COALESCE(SUM(amount), 0)
                FROM manual_expenses
                WHERE user_id = ?
            ) AS total
    """, (
        session["user_id"],
        session["user_id"]
    )).fetchone()["total"]

    # Number of uploaded receipts
    receipts_uploaded = connection.execute("""
        SELECT COUNT(*) AS count
        FROM receipts
        WHERE user_id = ?
    """, (session["user_id"],)).fetchone()["count"]

    # Spending this month from both sources
    current_month = date.today().strftime("%Y-%m")

    monthly_expenses = connection.execute("""
        SELECT
            (
                SELECT COALESCE(SUM(total), 0)
                FROM receipts
                WHERE user_id = ?
                AND SUBSTR(receipt_date, 1, 7) = ?
            )
            +
            (
                SELECT COALESCE(SUM(amount), 0)
                FROM manual_expenses
                WHERE user_id = ?
                AND SUBSTR(expense_date, 1, 7) = ?
            ) AS total
    """, (
        session["user_id"],
        current_month,
        session["user_id"],
        current_month
    )).fetchone()["total"]

    connection.close()

    return render_template(
        "dashboard.html",
        total_expenses=total_expenses,
        receipts_uploaded=receipts_uploaded,
        monthly_expenses=monthly_expenses
    )


@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload_receipt():
    if request.method == "POST":
        file = request.files.get("receipt")

        if not file or file.filename == "":
            return "Please select a receipt image."

        extension = file.filename.rsplit(".", 1)[-1].lower()

        if extension not in {"png", "jpg", "jpeg", "pdf"}:
            return "Only PNG, JPG, JPEG, and PDF files are allowed."

        filename = secure_filename(file.filename)
        filename = f"{uuid.uuid4().hex}_{filename}"

        session["pending_receipt"] = filename
        file.save(os.path.join(UPLOAD_FOLDER, filename))

        return redirect(url_for("review_receipt", filename=filename))

    return render_template("upload_receipt.html")


@app.route("/review/<filename>", methods=["GET", "POST"])
@login_required
def review_receipt(filename):
    if session.get("pending_receipt") != filename:
        return "Unauthorized receipt access.", 403
    if request.method == "POST":
        merchant = request.form.get("merchant", "").strip()
        receipt_date = request.form.get("receipt_date", "")

        names = request.form.getlist("item_name")
        quantities = request.form.getlist("quantity")
        prices = request.form.getlist("unit_price")
        categories = request.form.getlist("category")
        descriptions = request.form.getlist("description")

        if not merchant:
            return "Please enter the merchant name."

        items = []
        receipt_total = 0
        detected_total = request.form.get("detected_total", "")

        for i in range(len(names)):
            name = names[i].strip()

            if not name:
                continue

            try:
                quantity = float(quantities[i])
                unit_price = float(prices[i])
            except (ValueError, IndexError):
                return "Please enter valid item quantities and prices."

            if quantity <= 0 or unit_price < 0:
                return "Quantity must be positive and price cannot be negative."

            item_total = round(quantity * unit_price, 2)
            receipt_total += item_total

            items.append((
                name,
                quantity,
                unit_price,
                item_total,
                categories[i],
                descriptions[i]
            ))

        if not items:
            return "Please add at least one receipt item."

        subtotal = round(receipt_total, 2)

        tax_input = request.form.get("tax", "").strip()

        try:
            tax = float(tax_input) if tax_input else 0
        except ValueError:
            tax = 0

        total_input = request.form.get("receipt_total", "").strip()
        detected_total = request.form.get("detected_total", "").strip()

        try:
            if total_input:
                saved_total = float(total_input)
            elif detected_total:
                saved_total = float(detected_total)
            else:
                saved_total = subtotal + tax
        except ValueError:
            saved_total = subtotal + tax

        connection = get_db()

        cursor = connection.execute("""
            INSERT INTO receipts
            (user_id, filename, merchant, receipt_date, subtotal, tax, total)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            session["user_id"],
            filename,
            merchant,
            receipt_date,
            subtotal,
            round(tax, 2),
            round(saved_total, 2)
        ))

        receipt_id = cursor.lastrowid

        for item in items:
            connection.execute("""
                INSERT INTO receipt_items
                (receipt_id, item_name, quantity, unit_price,
                 item_total, category, description)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (receipt_id, *item))

        connection.commit()
        connection.close()
        session.pop("pending_receipt", None)
        return redirect(url_for("expenses"))

    image_path = os.path.join(UPLOAD_FOLDER, filename)

    text = extract_receipt_text(image_path)

    print("===== RAW OCR TEXT =====")
    print(text)

    parsed = parse_receipt_text(text)

    parsed_items = parsed["items"]

    items = []

    for item in parsed_items:
        quantity = item["quantity"]
        item_total = item["item_total"]

        items.append({
            "item_name": item["item_name"],
            "quantity": quantity,
            "unit_price": round(item_total / quantity, 2),
            "category": item.get("category", "Other")
        })

    return render_template(
        "review_receipt.html",
        filename=filename,
        merchant=parsed["merchant"],
        receipt_date=parsed["receipt_date"],
        total=parsed["total"],
        items=items
    )



@app.route("/receipt-image/<filename>")
@login_required
def receipt_image(filename):
    # Allow the current user's pending receipt during review
    if session.get("pending_receipt") == filename:
        return send_from_directory(UPLOAD_FOLDER, filename)

    # Otherwise, check ownership of the saved receipt
    connection = get_db()

    receipt = connection.execute("""
        SELECT id
        FROM receipts
        WHERE filename = ? AND user_id = ?
    """, (filename, session["user_id"])).fetchone()

    connection.close()

    if receipt is None:
        return "Receipt not found.", 404

    return send_from_directory(UPLOAD_FOLDER, filename)



@app.route("/analysis")
@login_required
def analysis():
    connection = get_db()

    # Spending by category from receipts and manual expenses
    category_rows = connection.execute("""
        SELECT category, SUM(total) AS total
        FROM (
            SELECT
                COALESCE(NULLIF(TRIM(ri.category), ''), 'Other') AS category,
                ri.item_total AS total
            FROM receipt_items ri
            JOIN receipts r ON ri.receipt_id = r.id
            WHERE r.user_id = ?

            UNION ALL

            SELECT
                COALESCE(NULLIF(TRIM(category), ''), 'Other') AS category,
                amount AS total
            FROM manual_expenses
            WHERE user_id = ?
        )
        GROUP BY category
        ORDER BY total DESC
    """, (session["user_id"], session["user_id"])).fetchall()

    category_grand_total = sum(
        row["total"] or 0 for row in category_rows
    )

    category_totals = []

    for row in category_rows:
        amount = row["total"] or 0

        percentage = (
            amount / category_grand_total * 100
            if category_grand_total > 0
            else 0
        )

        category_totals.append({
            "category": row["category"],
            "total": amount,
            "percentage": round(percentage, 1)
        })

    # Monthly spending from receipts and manual expenses
    monthly_totals = connection.execute("""
        SELECT month, SUM(total) AS total
        FROM (
            SELECT
                SUBSTR(receipt_date, 1, 7) AS month,
                total
            FROM receipts
            WHERE user_id = ?
            AND receipt_date IS NOT NULL
            AND receipt_date != ''

            UNION ALL

            SELECT
                SUBSTR(expense_date, 1, 7) AS month,
                amount AS total
            FROM manual_expenses
            WHERE user_id = ?
        )
        GROUP BY month
        ORDER BY month
    """, (session["user_id"], session["user_id"])).fetchall()

    connection.close()

    return render_template(
        "analysis.html",
        category_totals=category_totals,
        monthly_totals=monthly_totals
    )

@app.route("/add-expense", methods=["GET", "POST"])
@login_required
def add_expense():
    if request.method == "POST":
        expense_name = request.form.get("expense_name", "").strip()
        amount = request.form.get("amount", "").strip()
        category = request.form.get("category", "").strip()
        expense_date = request.form.get("expense_date", "").strip()
        description = request.form.get("description", "").strip()

        if not expense_name or not amount or not category or not expense_date:
            flash("Please complete all required fields.")
            return redirect(url_for("add_expense"))

        try:
            amount = float(amount)
        except ValueError:
            flash("Please enter a valid amount.")
            return redirect(url_for("add_expense"))

        if amount <= 0:
            flash("Amount must be greater than zero.")
            return redirect(url_for("add_expense"))

        connection = get_db()

        connection.execute("""
            INSERT INTO manual_expenses
            (user_id, expense_name, amount, category, expense_date, description)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            session["user_id"],
            expense_name,
            amount,
            category,
            expense_date,
            description
        ))

        connection.commit()
        connection.close()

        flash("Expense added successfully.")
        return redirect(url_for("expenses"))

    return render_template("add_expense.html")

@app.route("/delete-expense/<int:expense_id>", methods=["POST"])
@login_required
def delete_expense(expense_id):
    connection = get_db()

    connection.execute("""
        DELETE FROM manual_expenses
        WHERE id = ? AND user_id = ?
    """, (expense_id, session["user_id"]))

    connection.commit()
    connection.close()

    flash("Expense deleted successfully.")
    return redirect(url_for("expenses"))

@app.route("/edit-expense/<int:expense_id>", methods=["GET", "POST"])
@login_required
def edit_expense(expense_id):
    connection = get_db()

    expense = connection.execute("""
        SELECT *
        FROM manual_expenses
        WHERE id = ? AND user_id = ?
    """, (expense_id, session["user_id"])).fetchone()

    if expense is None:
        connection.close()
        return "Expense not found.", 404

    if request.method == "POST":
        expense_name = request.form.get("expense_name", "").strip()
        amount = request.form.get("amount", "").strip()
        category = request.form.get("category", "").strip()
        expense_date = request.form.get("expense_date", "").strip()
        description = request.form.get("description", "").strip()

        if not expense_name or not amount or not category or not expense_date:
            connection.close()
            flash("Please complete all required fields.")
            return redirect(url_for("edit_expense", expense_id=expense_id))

        try:
            amount = float(amount)
        except ValueError:
            connection.close()
            flash("Please enter a valid amount.")
            return redirect(url_for("edit_expense", expense_id=expense_id))

        if amount <= 0:
            connection.close()
            flash("Amount must be greater than zero.")
            return redirect(url_for("edit_expense", expense_id=expense_id))

        connection.execute("""
            UPDATE manual_expenses
            SET expense_name = ?,
                amount = ?,
                category = ?,
                expense_date = ?,
                description = ?
            WHERE id = ? AND user_id = ?
        """, (
            expense_name,
            amount,
            category,
            expense_date,
            description,
            expense_id,
            session["user_id"]
        ))

        connection.commit()
        connection.close()

        flash("Expense updated successfully.")
        return redirect(url_for("expenses"))

    connection.close()
    return render_template("edit_expense.html", expense=expense)

@app.route("/expenses")
@login_required
def expenses():
    connection = get_db()

    receipts = connection.execute("""
        SELECT *
        FROM receipts
        WHERE user_id = ?
        ORDER BY id DESC
    """, (session["user_id"],)).fetchall()

    manual_expenses = connection.execute("""
        SELECT *
        FROM manual_expenses
        WHERE user_id = ?
        ORDER BY expense_date DESC, id DESC
    """, (session["user_id"],)).fetchall()

    connection.close()

    return render_template(
        "expenses.html",
        receipts=receipts,
        manual_expenses=manual_expenses
    )


@app.route("/receipt/<int:receipt_id>")
@login_required
def receipt_detail(receipt_id):
    connection = get_db()

    receipt = connection.execute("""
        SELECT *
        FROM receipts
        WHERE id = ? AND user_id = ?
    """, (receipt_id, session["user_id"])).fetchone()

    if receipt is None:
        connection.close()
        return "Receipt not found.", 404

    items = connection.execute("""
        SELECT *
        FROM receipt_items
        WHERE receipt_id = ?
        ORDER BY id
    """, (receipt_id,)).fetchall()

    connection.close()

    return render_template(
        "expense_item.html",
        receipt=receipt,
        items=items
    )

@app.route("/edit-receipt/<int:receipt_id>", methods=["GET", "POST"])
@login_required
def edit_receipt(receipt_id):
    connection = get_db()

    receipt = connection.execute("""
        SELECT * FROM receipts
        WHERE id = ? AND user_id = ?
    """, (receipt_id, session["user_id"])).fetchone()

    if receipt is None:
        connection.close()
        return "Receipt not found.", 404

    items = connection.execute("""
        SELECT * FROM receipt_items
        WHERE receipt_id = ?
        ORDER BY id
    """, (receipt_id,)).fetchall()

    if request.method == "POST":
        merchant = request.form.get("merchant", "").strip()
        receipt_date = request.form.get("receipt_date", "").strip()
        tax_input = request.form.get("tax", "0").strip()
        total_input = request.form.get("receipt_total", "").strip()

        names = request.form.getlist("item_name")
        quantities = request.form.getlist("quantity")
        prices = request.form.getlist("unit_price")
        categories = request.form.getlist("category")
        descriptions = request.form.getlist("description")

        if not merchant:
            connection.close()
            flash("Please enter the merchant name.")
            return redirect(url_for("edit_receipt", receipt_id=receipt_id))

        try:
            tax = float(tax_input) if tax_input else 0.0
            if tax < 0:
                raise ValueError
        except ValueError:
            connection.close()
            flash("Please enter a valid non-negative tax amount.")
            return redirect(url_for("edit_receipt", receipt_id=receipt_id))

        updated_items = []
        subtotal = 0.0

        for i, raw_name in enumerate(names):
            name = raw_name.strip()
            if not name:
                continue
            try:
                quantity = float(quantities[i])
                unit_price = float(prices[i])
            except (ValueError, IndexError):
                connection.close()
                flash("Please enter valid quantities and unit prices.")
                return redirect(url_for("edit_receipt", receipt_id=receipt_id))

            if quantity <= 0 or unit_price < 0:
                connection.close()
                flash("Quantity must be greater than zero and unit price cannot be negative.")
                return redirect(url_for("edit_receipt", receipt_id=receipt_id))

            item_total = round(quantity * unit_price, 2)
            subtotal += item_total
            category = categories[i].strip() if i < len(categories) else "Other"
            description = descriptions[i].strip() if i < len(descriptions) else ""
            updated_items.append((name, quantity, unit_price, item_total, category or "Other", description))

        if not updated_items:
            connection.close()
            flash("Please keep at least one receipt item.")
            return redirect(url_for("edit_receipt", receipt_id=receipt_id))

        try:
            saved_total = float(total_input) if total_input else round(subtotal + tax, 2)
            if saved_total < 0:
                raise ValueError
        except ValueError:
            connection.close()
            flash("Please enter a valid receipt total.")
            return redirect(url_for("edit_receipt", receipt_id=receipt_id))

        try:
            connection.execute("""
                UPDATE receipts
                SET merchant = ?, receipt_date = ?, subtotal = ?, tax = ?, total = ?
                WHERE id = ? AND user_id = ?
            """, (merchant, receipt_date, round(subtotal, 2), round(tax, 2),
                  round(saved_total, 2), receipt_id, session["user_id"]))

            connection.execute("DELETE FROM receipt_items WHERE receipt_id = ?", (receipt_id,))
            connection.executemany("""
                INSERT INTO receipt_items
                (receipt_id, item_name, quantity, unit_price, item_total, category, description)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [(receipt_id, *item) for item in updated_items])

            connection.commit()
        except Exception:
            connection.rollback()
            connection.close()
            raise

        connection.close()
        flash("Receipt updated successfully.")
        return redirect(url_for("receipt_detail", receipt_id=receipt_id))

    connection.close()
    return render_template("edit_receipt.html", receipt=receipt, items=items)


@app.route("/delete-receipt/<int:receipt_id>", methods=["POST"])
@login_required
def delete_receipt(receipt_id):
    connection = get_db()

    receipt = connection.execute("""
        SELECT filename
        FROM receipts
        WHERE id = ? AND user_id = ?
    """, (receipt_id, session["user_id"])).fetchone()

    if receipt is None:
        connection.close()
        return "Receipt not found.", 404

    connection.execute("""
        DELETE FROM receipt_items
        WHERE receipt_id = ?
    """, (receipt_id,))

    connection.execute("""
        DELETE FROM receipts
        WHERE id = ? AND user_id = ?
    """, (receipt_id, session["user_id"]))

    connection.commit()
    connection.close()

    image_path = os.path.join(UPLOAD_FOLDER, receipt["filename"])

    if os.path.exists(image_path):
        os.remove(image_path)

    flash("Receipt deleted successfully.")
    return redirect(url_for("expenses"))

if __name__ == "__main__":
    import webbrowser
    from threading import Timer

    init_db()

    Timer(
        1.5,
        lambda: webbrowser.open("http://127.0.0.1:5000")
    ).start()

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
        use_reloader=False
    )
