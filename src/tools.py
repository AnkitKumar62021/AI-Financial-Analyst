from datetime import datetime
from langchain_core.tools import tool
from src import guardrails
from src import db


@tool
def validate_sql_tool(sql: str) -> dict:
    """Validates SQL query using AST parser against security rules and permissions."""
    is_safe, error_msg, operation = guardrails.validate_sql(sql)
    return {
        "is_safe": is_safe,
        "error": error_msg,
        "operation": operation
    }


@tool
def execute_sql_tool(sql: str, is_select: bool = False) -> dict:
    """Executes a validated SQL statement in PostgreSQL with transactional safety."""
    return db.execute_query(sql, is_select=is_select)


def get_temporal_context() -> str:
    """Provides real-time timestamp, timezone, and day-of-week context."""
    now = datetime.now().astimezone()
    return now.strftime("%Y-%m-%d %H:%M:%S %Z (Day: %A)")
