from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from src.state import ExpenseState
from src.nodes import (
    input_guardrail_node,
    generate_sql_node,
    validate_guardrails_node,
    execute_query_node,
    self_heal_node,
    generate_visualization_node
)
from src.edges import route_after_input_guardrail, route_after_guardrails, route_after_execution


def create_expense_graph():
    builder = StateGraph(ExpenseState)

    # 1. Add Nodes
    builder.add_node("input_guardrail", input_guardrail_node)
    builder.add_node("generate_sql", generate_sql_node)
    builder.add_node("validate_guardrails", validate_guardrails_node)
    builder.add_node("execute_query", execute_query_node)
    builder.add_node("self_heal", self_heal_node)
    builder.add_node("generate_visualization", generate_visualization_node)

    # 2. Fixed Edges
    builder.add_edge(START, "input_guardrail")
    builder.add_edge("generate_sql", "validate_guardrails")
    builder.add_edge("self_heal", "validate_guardrails")
    builder.add_edge("generate_visualization", END)

    # 3. Conditional Edge: Input Guardrail (NeMo Guardrails via gpt-oss-20b)
    builder.add_conditional_edges(
        "input_guardrail",
        route_after_input_guardrail,
        {
            "generate_sql": "generate_sql",
            END: END
        }
    )

    # 4. Conditional Edge: SQL AST Guardrail Routing
    builder.add_conditional_edges(
        "validate_guardrails",
        route_after_guardrails,
        {
            "execute_query": "execute_query",
            END: END
        }
    )

    # 5. Conditional Edge: Execution & Self-Healing / Visualization Routing
    builder.add_conditional_edges(
        "execute_query",
        route_after_execution,
        {
            "self_heal": "self_heal",
            "generate_visualization": "generate_visualization",
            END: END
        }
    )

    # Checkpointer + Native Human-In-The-Loop Interrupt before execute_query
    checkpointer = MemorySaver()
    return builder.compile(
        checkpointer=checkpointer,
        interrupt_before=["execute_query"]
    )


# Compiled LangGraph instance
app_graph = create_expense_graph()


def run_flow_until_review(prompt: str, thread_id: str = "default_thread") -> ExpenseState:
    """Runs generation and validation, interrupting before execute_query for HITL review."""
    config = {"configurable": {"thread_id": thread_id}}
    initial_state: ExpenseState = {
        "prompt": prompt,
        "sql": "",
        "operation": "SELECT",
        "explanation": "",
        "is_safe": False,
        "guardrail_error": None,
        "db_result": None,
        "db_error": None,
        "retry_count": 0,
        "needs_visualization": False,
        "python_code": None,
        "chart_base64": None,
        "chart_summary": None,
        "query_summary": None,
        "chat_reply": None
    }
    
    app_graph.invoke(initial_state, config=config)
    state = app_graph.get_state(config).values
    return state


def resume_flow_after_review(edited_sql: str, thread_id: str = "default_thread") -> ExpenseState:
    """Updates SQL in state with any manual human edits and resumes execution + visualization loop."""
    config = {"configurable": {"thread_id": thread_id}}
    
    app_graph.update_state(config, {"sql": edited_sql}, as_node="validate_guardrails")
    app_graph.invoke(None, config=config)
    final_state = app_graph.get_state(config).values
    return final_state
