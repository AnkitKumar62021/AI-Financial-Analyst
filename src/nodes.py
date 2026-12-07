import os
import json
import re
import pandas as pd
from langchain_groq import ChatGroq
from langchain_core.messages import SystemMessage, HumanMessage
from src.state import ExpenseState
from src.tools import validate_sql_tool, execute_sql_tool, get_temporal_context
from src.db import SCHEMA_DDL
from src import guardrails
from src import sandbox


def input_guardrail_node(state: ExpenseState) -> dict:
    """Evaluates prompt against NeMo Guardrails configuration using gpt-oss-20b."""
    eval_res = guardrails.validate_input_rails(state["prompt"])
    if not eval_res["is_allowed"]:
        return {
            "is_safe": False,
            "chat_reply": eval_res.get("reply") or "Hello! I am your AI Financial Analyst assistant. You can ask me to log expenses, check spending, or draw graphs."
        }
    return {
        "is_safe": True,
        "chat_reply": None
    }


def get_llm(model_name: str = "openai/gpt-oss-120b"):
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY is not set in .env")
    return ChatGroq(
        api_key=api_key,
        model=model_name,
        temperature=0.0,
        response_format={"type": "json_object"}
    )


def check_visualization_intent(prompt: str) -> bool:
    viz_keywords = [
        r"\bplot\b", r"\bchart\b", r"\bgraph\b", r"\bvisualize\b", 
        r"\btrend\b", r"\bdistribution\b", r"\bbreakdown\b", 
        r"\bcompare\b", r"\bpie\b", r"\bbar\b", r"\bline\b"
    ]
    prompt_lower = prompt.lower()
    return any(re.search(kw, prompt_lower) for kw in viz_keywords)


def generate_query_summary(prompt: str, records: list[dict]) -> str:
    if not records:
        return ""
    
    df = pd.DataFrame(records)
    stats = [f"Total Records: {len(df)}"]
    
    amt_col = next((c for c in ["amount", "total", "sum", "spent"] if c in df.columns), None)
    if amt_col:
        nums = pd.to_numeric(df[amt_col], errors="coerce").dropna()
        if not nums.empty:
            stats.append(f"Total Amount: ₹{nums.sum():,.2f}")
            stats.append(f"Average Spend: ₹{nums.mean():,.2f}")
            stats.append(f"Highest Spend: ₹{nums.max():,.2f}")

    if "category" in df.columns:
        cat_counts = df["category"].value_counts().head(4).to_dict()
        stats.append(f"Top Categories: {cat_counts}")

    llm = get_llm()
    summary_prompt = f"""You are a financial analyst. Analyze these query results for the user's question.

USER QUESTION: "{prompt}"
METRICS:
{chr(10).join(stats)}

SAMPLE DATA (first 5 of {len(records)} rows):
{json.dumps(records[:5], default=str, indent=2)}

INSTRUCTIONS:
Provide an analytical summary in 3-4 bullet points:
1. Total spend and top spending categories.
2. Spending patterns, largest spends, or key takeaways.
- All amounts must be in Indian Rupees (₹ / INR). Never use $.

FORMAT (JSON only):
{{"summary": "• Bullet 1...\n• Bullet 2...\n• Bullet 3..."}}
"""
    try:
        res = llm.invoke([HumanMessage(content=summary_prompt)])
        data = json.loads(res.content)
        return data.get("summary", "") or "\n".join(f"• {s}" for s in stats)
    except Exception:
        return "\n".join(f"• {s}" for s in stats)


def generate_sql_node(state: ExpenseState) -> dict:
    llm = get_llm()
    temporal_context = get_temporal_context()
    
    system_prompt = f"""You are a PostgreSQL expert for an Expense Management database.

DATABASE SCHEMA:
{SCHEMA_DDL}

AVAILABLE CATEGORIES:
- Food (meals, snacks, restaurants, coffee, burger, pizza, swiggy, zomato)
- Travel (cab, uber, ola, flights, train, bus, petrol, fuel, auto)
- Utilities (electricity, wifi, recharge, gas, water bill, rent)
- Groceries (supermarket, vegetables, fruits, milk, blinkit, zepto, instamart)
- Shopping (clothing, footwear, amazon, flipkart, myntra)
- Entertainment (movies, netflix, spotify, gaming, pub, events)
- Electronics (laptop, phone, headphones, hardware, gadgets)
- Health (doctor, medicines, pharmacy, hospital, fitness, gym)
- Others (miscellaneous expenses)

AVAILABLE PAYMENT MODES:
- 'UPI' (UPI, GPay, PhonePe, Paytm)
- 'Cash'
- 'Credit Card'
- 'Debit Card'
- 'Net Banking'

CURRENT TIME:
{temporal_context}

RULES:
1. Output JSON ONLY with keys: "sql", "operation" ("SELECT"|"INSERT"|"UPDATE"|"DELETE"), "explanation", "needs_visualization" (bool).
2. For INSERT:
   - Map user item to one of the 9 AVAILABLE CATEGORIES above.
   - Link category_id via subquery: (SELECT id FROM categories WHERE LOWER(name) = LOWER('CategoryName') LIMIT 1).
   - Set payment_mode to one of the exact 5 payment modes above.
   - Ensure amount > 0.
3. For SELECT:
   - Join categories: LEFT JOIN categories c ON expenses.category_id = c.id
   - Use case-insensitive matching (LOWER() or ILIKE) for text filters like payment_mode, category, and description.
4. For UPDATE/DELETE: Always include an explicit WHERE clause.
5. Reference only 'expenses' and 'categories' tables.
"""
    
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=state["prompt"])
    ]
    
    res = llm.invoke(messages)
    data = json.loads(res.content)
    
    heuristic_viz = check_visualization_intent(state["prompt"])
    needs_viz = data.get("needs_visualization", False) or heuristic_viz
    
    sql = data.get("sql", "")
    sql = re.sub(r"e\.payment_mode\s*=\s*'([^']+)'", lambda m: f"LOWER(e.payment_mode) = '{m.group(1).lower()}'", sql, flags=re.IGNORECASE)
    sql = re.sub(r"expenses\.payment_mode\s*=\s*'([^']+)'", lambda m: f"LOWER(expenses.payment_mode) = '{m.group(1).lower()}'", sql, flags=re.IGNORECASE)
    
    return {
        "sql": sql,
        "operation": data.get("operation", "SELECT").upper(),
        "explanation": data.get("explanation", ""),
        "needs_visualization": needs_viz,
        "retry_count": state.get("retry_count", 0)
    }


def validate_guardrails_node(state: ExpenseState) -> dict:
    validation = validate_sql_tool.invoke({"sql": state["sql"]})
    return {
        "is_safe": validation["is_safe"],
        "guardrail_error": validation["error"],
        "operation": validation["operation"]
    }


def execute_query_node(state: ExpenseState) -> dict:
    is_select = state.get("operation") == "SELECT"
    result = execute_sql_tool.invoke({"sql": state["sql"], "is_select": is_select})
    
    if result["success"]:
        query_summary = None
        if is_select and result.get("data"):
            query_summary = generate_query_summary(state["prompt"], result["data"])
            
        return {
            "db_result": result,
            "db_error": None,
            "query_summary": query_summary
        }
    else:
        return {
            "db_result": None,
            "db_error": result["error"],
            "query_summary": None
        }


def self_heal_node(state: ExpenseState) -> dict:
    llm = get_llm()
    temporal_context = get_temporal_context()
    
    repair_prompt = f"""The previous PostgreSQL query failed with an execution error. Fix the query to satisfy the original user intent.

DATABASE SCHEMA:
{SCHEMA_DDL}

AVAILABLE CATEGORIES: 'Food', 'Travel', 'Utilities', 'Groceries', 'Shopping', 'Entertainment', 'Electronics', 'Health', 'Others'
AVAILABLE PAYMENT MODES: 'UPI', 'Cash', 'Credit Card', 'Debit Card', 'Net Banking'

CURRENT TIME:
{temporal_context}

Original Request: "{state['prompt']}"
Failing SQL: {state['sql']}
PostgreSQL Error: {state['db_error']}

Return the corrected query in JSON format:
{{"sql": "...", "operation": "...", "explanation": "...", "needs_visualization": true/false}}
"""
    res = llm.invoke([HumanMessage(content=repair_prompt)])
    data = json.loads(res.content)
    
    heuristic_viz = check_visualization_intent(state["prompt"])
    needs_viz = data.get("needs_visualization", False) or heuristic_viz
    
    return {
        "sql": data.get("sql", ""),
        "operation": data.get("operation", "SELECT").upper(),
        "explanation": data.get("explanation", ""),
        "needs_visualization": needs_viz,
        "retry_count": state.get("retry_count", 0) + 1
    }


def generate_visualization_node(state: ExpenseState) -> dict:
    db_res = state.get("db_result")
    if not db_res or not db_res.get("data"):
        return {"chart_base64": None, "python_code": None, "chart_summary": None}

    records = db_res["data"]
    llm = get_llm()
    
    viz_prompt = f"""You are a Python data visualization expert.
Generate a clean Python script using pandas and matplotlib/seaborn for the user request.

USER REQUEST: "{state['prompt']}"
SAMPLE DATA (first 5 of {len(records)} rows):
{json.dumps(records[:5], default=str, indent=2)}

RULES:
- Script runs with 'data.json' in current directory.
- Must start with:
  import json, pandas as pd, matplotlib.pyplot as plt, seaborn as sns
  with open('data.json', 'r') as f: data = json.load(f)
  df = pd.DataFrame(data)
- Always convert numeric columns (like 'amount', 'total', 'count') with pd.to_numeric(df['...'], errors='coerce').
- Figure size: plt.figure(figsize=(7, 4.2))
- Style: sns.set_theme(style="whitegrid")
- Currency & Labels:
  * ALL currency amounts are in Indian Rupees (₹ / INR). Never use $.
  * Format bar labels with '₹' (e.g. ax.bar_label(bars, fmt='₹%.0f', padding=3) or similar).
  * For pie charts, use autopct='%1.1f%%', startangle=140.
  * Rotate x-axis labels if needed: plt.xticks(rotation=20, ha='right', fontsize=9)
- Always end script with:
  plt.tight_layout()
  plt.savefig('chart.png', dpi=140, bbox_inches='tight')
  plt.close()

OUTPUT FORMAT (JSON only):
{{
  "python_code": "<python code>",
  "summary": "• Bullet point 1 key finding\n• Bullet point 2 trend or insight"
}}
"""
    try:
        res = llm.invoke([HumanMessage(content=viz_prompt)])
        content = res.content.strip()
        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?\n?", "", content)
            content = re.sub(r"\n?```$", "", content)
        data = json.loads(content)
        python_code = data.get("python_code", "")
        summary_text = data.get("summary", "")
        
        if python_code.startswith("```"):
            python_code = re.sub(r"^```(?:python)?\n?", "", python_code)
            python_code = re.sub(r"\n?```$", "", python_code)
            
        exec_res = sandbox.run_in_sandbox(python_code, records)
        return {
            "python_code": python_code,
            "chart_base64": exec_res.get("image_base64"),
            "chart_summary": summary_text
        }
    except Exception as e:
        return {
            "python_code": None,
            "chart_base64": None,
            "chart_summary": f"Visualization error: {e}"
        }
