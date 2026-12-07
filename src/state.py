from typing import TypedDict, Optional, Any, Dict


class ExpenseState(TypedDict):
    prompt: str
    sql: str
    operation: str
    explanation: str
    is_safe: bool
    guardrail_error: Optional[str]
    db_result: Optional[Dict[str, Any]]
    db_error: Optional[str]
    retry_count: int
    needs_visualization: bool
    python_code: Optional[str]
    chart_base64: Optional[str]
    chart_summary: Optional[str]
    query_summary: Optional[str]
    chat_reply: Optional[str]
