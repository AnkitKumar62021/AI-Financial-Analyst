import os
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

load_dotenv()

SCHEMA_DDL = """
-- PostgreSQL Schema
CREATE TABLE IF NOT EXISTS categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT UNIQUE NOT NULL,
    monthly_budget_limit NUMERIC(10, 2)
);

CREATE TABLE IF NOT EXISTS expenses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0),
    category_id UUID REFERENCES categories(id) ON DELETE SET NULL,
    payment_mode TEXT,
    description TEXT,
    transaction_date TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_expenses_transaction_date ON expenses(transaction_date);
CREATE INDEX IF NOT EXISTS idx_expenses_category_id ON expenses(category_id);
"""

DEFAULT_CATEGORIES = [
    "Food", "Travel", "Utilities", "Groceries", 
    "Shopping", "Entertainment", "Electronics", "Health", "Others"
]


def get_connection():
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL is not set in your .env file.")
    return psycopg2.connect(db_url)


def init_db():
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_DDL)
            for cat in DEFAULT_CATEGORIES:
                cur.execute(
                    "INSERT INTO categories (name) VALUES (%s) ON CONFLICT (name) DO NOTHING;",
                    (cat,)
                )
        conn.commit()
        return True, "Database initialized successfully."
    except Exception as e:
        conn.rollback()
        return False, str(e)
    finally:
        conn.close()


def execute_query(sql: str, is_select: bool = False):
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql)
            if is_select:
                rows = cur.fetchall()
                data = [dict(row) for row in rows]
                return {"success": True, "data": data, "rowcount": len(data), "error": None}
            else:
                affected = cur.rowcount
                conn.commit()
                return {"success": True, "data": None, "rowcount": affected, "error": None}
    except Exception as e:
        conn.rollback()
        return {"success": False, "data": None, "rowcount": 0, "error": str(e)}
    finally:
        conn.close()


def get_recent_expenses(limit: int = 50):
    query = """
    SELECT 
        e.id,
        e.transaction_date,
        e.amount,
        c.name AS category,
        e.payment_mode,
        e.description
    FROM expenses e
    LEFT JOIN categories c ON e.category_id = c.id
    ORDER BY e.transaction_date DESC
    LIMIT %s;
    """
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, (limit,))
            return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def get_all_categories():
    query = "SELECT id, name, monthly_budget_limit FROM categories ORDER BY name ASC;"
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query)
            return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()
