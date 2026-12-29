import sqlite3
from datetime import datetime

DB_NAME = "auditflow.db"

def get_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT,
            invoice_number TEXT,
            vendor_name TEXT,
            invoice_date TEXT,
            gst_number TEXT,
            subtotal REAL,
            tax_amount REAL,
            total_amount REAL,
            status TEXT,
            created_at TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER,
            risk_reason TEXT,
            severity TEXT,
            FOREIGN KEY (invoice_id) REFERENCES invoices(id) ON DELETE CASCADE
        )
    """)

    conn.commit()
    conn.close()

def check_duplicate(invoice_number: str, vendor_name: str) -> bool:
    if not invoice_number or invoice_number.strip().upper() in ("UNKNOWN", "N/A", ""):
        return False
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id FROM invoices
        WHERE LOWER(invoice_number) = LOWER(?) AND LOWER(vendor_name) = LOWER(?)
        """,
        (invoice_number.strip(), vendor_name.strip()),
    )
    exists = cursor.fetchone() is not None
    conn.close()
    return exists

def save_invoice_and_logs(filename: str, data: dict, status: str, risks: list) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    cursor.execute(
        """
        INSERT INTO invoices (
            filename, invoice_number, vendor_name, invoice_date,
            gst_number, subtotal, tax_amount, total_amount, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            filename,
            data["invoice_number"],
            data["vendor_name"],
            data["invoice_date"],
            data["gst_number"],
            data["subtotal"],
            data["tax_amount"],
            data["total_amount"],
            status,
            created_at,
        ),
    )
    invoice_id = cursor.lastrowid

    for risk in risks:
        cursor.execute(
            "INSERT INTO audit_logs (invoice_id, risk_reason, severity) VALUES (?, ?, ?)",
            (invoice_id, risk["reason"], risk["severity"]),
        )

    conn.commit()
    conn.close()
    return invoice_id

def get_all_invoices(status_filter: str = None):
    conn = get_connection()
    cursor = conn.cursor()

    if status_filter and status_filter in ("Approved", "Flagged"):
        cursor.execute("SELECT * FROM invoices WHERE status = ? ORDER BY id DESC", (status_filter,))
    else:
        cursor.execute("SELECT * FROM invoices ORDER BY id DESC")

    rows = cursor.fetchall()
    results = []

    for row in rows:
        item = dict(row)
        cursor.execute(
            "SELECT risk_reason, severity FROM audit_logs WHERE invoice_id = ?",
            (item["id"],),
        )
        item["risks"] = [dict(r) for r in cursor.fetchall()]
        results.append(item)

    conn.close()
    return results

def get_dashboard_stats():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*), COALESCE(SUM(total_amount), 0) FROM invoices")
    total_invoices, total_spend = cursor.fetchone()

    cursor.execute("SELECT COUNT(*) FROM invoices WHERE status = 'Flagged'")
    flagged_count = cursor.fetchone()[0]

    approved_count = total_invoices - flagged_count
    pass_rate = round((approved_count / total_invoices) * 100, 1) if total_invoices > 0 else 100.0

    conn.close()
    return {
        "total_invoices": total_invoices,
        "total_spend": round(total_spend, 2),
        "flagged_count": flagged_count,
        "approved_count": approved_count,
        "pass_rate": pass_rate,
    }

def delete_invoice(invoice_id: int):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM audit_logs WHERE invoice_id = ?", (invoice_id,))
    cursor.execute("DELETE FROM invoices WHERE id = ?", (invoice_id,))
    conn.commit()
    conn.close()