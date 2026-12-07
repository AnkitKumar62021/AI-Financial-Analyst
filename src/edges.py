from langgraph.graph import END
from src.state import ExpenseState


def route_after_input_guardrail(state: ExpenseState) -> str:
    """Routes to generate_sql if input is an allowed expense query, otherwise terminates at END."""
    if state.get("chat_reply") or not state.get("is_safe", True):
        return END
    return "generate_sql"


def route_after_guardrails(state: ExpenseState) -> str:
    """Routes to execute_query if SQL passes guardrails, otherwise terminates with alert."""
    if not state.get("is_safe", False):
        return END
    return "execute_query"


def route_after_execution(state: ExpenseState) -> str:
    """Routes to self_heal if query failed, to generate_visualization if plotting requested, or END."""
    if state.get("db_error") is not None:
        if state.get("retry_count", 0) < 2:
            return "self_heal"
        return END
    
    if state.get("needs_visualization", False) and state.get("operation") == "SELECT":
        db_res = state.get("db_result")
        if db_res and db_res.get("data"):
            return "generate_visualization"
            
    return END
