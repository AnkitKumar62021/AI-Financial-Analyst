import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"expenses", "categories"}
DISALLOWED = (
    exp.Drop, exp.Alter, exp.Create, exp.TruncateTable, 
    exp.Grant, exp.Revoke, exp.Command, exp.Pragma
)


def validate_sql(sql: str) -> tuple[bool, str | None, str]:
    if not sql or not sql.strip():
        return False, "Query is empty.", "UNKNOWN"

    try:
        parsed = sqlglot.parse_one(sql, read="postgres")
    except Exception as e:
        return False, f"SQL Syntax Error: {e}", "UNKNOWN"

    if isinstance(parsed, DISALLOWED):
        return False, f"Dangerous command '{parsed.key.upper()}' is not allowed.", "BLOCKED"

    if isinstance(parsed, exp.Select):
        op = "SELECT"
    elif isinstance(parsed, exp.Insert):
        op = "INSERT"
    elif isinstance(parsed, exp.Update):
        op = "UPDATE"
        if not parsed.find(exp.Where):
            return False, "UPDATE query must have a WHERE clause.", "UPDATE"
    elif isinstance(parsed, exp.Delete):
        op = "DELETE"
        if not parsed.find(exp.Where):
            return False, "DELETE query must have a WHERE clause.", "DELETE"
    else:
        return False, f"Unsupported SQL operation '{parsed.key.upper()}'.", "UNKNOWN"

    # Check table access
    tables = {t.name.lower() for t in parsed.find_all(exp.Table)}
    bad_tables = tables - ALLOWED_TABLES
    if bad_tables:
        return False, f"Access to table '{', '.join(bad_tables)}' is not allowed.", op

    return True, None, op


def validate_input_rails(prompt: str) -> dict:
    """Evaluates input prompt against NeMo Guardrails rules in config/guardrails.yml using gpt-oss-20b."""
    import os
    import json
    from pathlib import Path
    from dotenv import load_dotenv
    load_dotenv()
    from langchain_groq import ChatGroq
    from langchain_core.messages import SystemMessage, HumanMessage

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return {"is_allowed": True, "reply": None}

    # Fast bypass for obvious financial keywords
    quick_words = ["spent", "bought", "paid", "expense", "cost", "rupee", "inr", "upi", "cash", "chart", "graph", "plot", "sum", "total", "category"]
    prompt_lower = prompt.lower().strip()
    if any(w in prompt_lower for kw in quick_words for w in [kw]):
        return {"is_allowed": True, "reply": None}

    # Load instructions from YAML config
    yaml_path = Path(__file__).parent.parent / "config" / "guardrails.yml"
    if not yaml_path.exists():
        yaml_path = Path("config/guardrails.yml")

    yaml_instructions = ""
    if yaml_path.exists():
        with open(yaml_path, "r", encoding="utf-8") as f:
            yaml_instructions = f.read()

    system_prompt = f"""You are an input guardrail configured via NeMo Guardrails for an AI Financial Analyst & Expense Assistant project.
Evaluate the user prompt against the following guardrail configuration:

GUARDRAIL SPECIFICATION:
{yaml_instructions}

Determine if the input is an allowed expense action or if it should be rejected/intercepted with a specific reply.

Return JSON ONLY:
{{
  "is_allowed": true/false,
  "reply": "Specific helpful reply if not allowed, otherwise null"
}}
"""
    try:
        llm = ChatGroq(
            api_key=api_key,
            model="openai/gpt-oss-20b",
            temperature=0.0,
            response_format={"type": "json_object"}
        )
        res = llm.invoke([SystemMessage(content=system_prompt), HumanMessage(content=prompt)])
        data = json.loads(res.content)
        is_allowed = data.get("is_allowed", True)
        reply = data.get("reply")
        return {"is_allowed": is_allowed, "reply": reply}
    except Exception:
        return {"is_allowed": True, "reply": None}
