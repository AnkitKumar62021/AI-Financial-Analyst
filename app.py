import os
import uuid
import base64
import streamlit as st
import pandas as pd
from dotenv import load_dotenv

from src import db, graph, guardrails, sandbox

load_dotenv()

st.set_page_config(page_title="AI Financial Analyst: Text-to-SQL & Docker Sandbox", layout="wide")

# State variables
if "graph_state" not in st.session_state:
    st.session_state.graph_state = None
if "last_prompt" not in st.session_state:
    st.session_state.last_prompt = ""
if "chat_reply" not in st.session_state:
    st.session_state.chat_reply = None
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())

# Load categories and recent records
categories_data = db.get_all_categories()
category_names = [c["name"] for c in categories_data]
recent_records = db.get_recent_expenses(100)
df_recent = pd.DataFrame(recent_records)

# Sidebar
with st.sidebar:
    st.header("System Status")
    
    docker_active, _ = sandbox.is_docker_available()
    st.write(f"**PostgreSQL:** Connected")
    st.write(f"**Groq API:** {'Connected' if os.getenv('GROQ_API_KEY') else 'Missing Key'}")
    st.write(f"**Sandbox:** {'Docker Available' if docker_active else 'Local Python Runner'}")

    st.divider()
    st.subheader("Categories")
    for cat in category_names:
        st.write(f"- {cat}")

    st.divider()
    if st.button("Reset Database Tables", use_container_width=True):
        ok, msg = db.init_db()
        st.success(msg if ok else f"Error: {msg}")
        st.rerun()

# Header
st.title("AI Financial Analyst")
st.caption("Agentic Text-to-SQL analytics, NeMo guardrails, and isolated Docker sandbox visualization powered by LangGraph.")

# Top Metric Cards
col1, col2, col3, col4 = st.columns(4)
with col1:
    total_spend = df_recent["amount"].sum() if not df_recent.empty else 0.0
    st.metric("Total Spend", f"INR {total_spend:,.2f}")
with col2:
    st.metric("Transactions", len(df_recent))
with col3:
    top_cat = df_recent["category"].mode()[0] if not df_recent.empty and not df_recent["category"].dropna().empty else "None"
    st.metric("Top Category", top_cat)
with col4:
    st.metric("Total Categories", len(category_names))

st.divider()

# Question / Prompt Input
st.subheader("Ask a Question or Log an Expense")
prompt_col, btn_col = st.columns([5, 1])

with prompt_col:
    user_prompt = st.text_input(
        "Prompt",
        placeholder="e.g. 'Spent 450 on snacks via UPI' or 'Plot a bar chart of spending by category in last 10 days'",
        label_visibility="collapsed"
    )

with btn_col:
    submit_clicked = st.button("Submit", use_container_width=True, type="primary")

# LangGraph Flow (Entry node is input_guardrail via NeMo YAML config)
if submit_clicked and user_prompt:
    st.session_state.last_prompt = user_prompt
    st.session_state.thread_id = str(uuid.uuid4())
    
    with st.spinner("Analyzing request..."):
        state = graph.run_flow_until_review(user_prompt, thread_id=st.session_state.thread_id)
        st.session_state.graph_state = state

# Display message if intercepted by input guardrail
if st.session_state.graph_state and st.session_state.graph_state.get("chat_reply"):
    st.info(st.session_state.graph_state["chat_reply"])

# Human-In-The-Loop Review Area (shown when SQL is generated)
if st.session_state.graph_state and st.session_state.graph_state.get("sql"):
    state = st.session_state.graph_state
    sql_text = state.get("sql", "")
    op = state.get("operation", "SELECT").upper()
    explanation = state.get("explanation", "")
    is_safe = state.get("is_safe", False)
    guard_err = state.get("guardrail_error")
    
    st.divider()
    st.subheader("Review SQL Query")
    st.write(f"**Operation:** `{op}` | **Description:** {explanation}")
    
    if not is_safe:
        st.error(f"Guardrail Blocked: {guard_err}")
    
    with st.expander("Database Schema Reference", expanded=False):
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("""
**Table: `expenses`**
- `id` (UUID, Primary Key)
- `amount` (NUMERIC)
- `category_id` (UUID -> categories.id)
- `payment_mode` (Cash, UPI, Credit Card, Debit Card, Net Banking)
- `description` (TEXT)
- `transaction_date` (TIMESTAMPTZ)
            """)
        with c2:
            st.markdown("""
**Table: `categories`**
- `id` (UUID, Primary Key)
- `name` (Food, Shopping, Entertainment, Groceries, Utilities, Health, Travel, Electronics, Others)
- `created_at` (TIMESTAMPTZ)
            """)

    edited_sql = st.text_area(
        "SQL to execute:",
        value=sql_text,
        height=90,
        key=f"sql_editor_{st.session_state.thread_id}"
    )
    
    b1, b2, b3, _ = st.columns([1.5, 1.5, 1.5, 3])
    
    with b1:
        if st.button("Execute", type="primary", use_container_width=True, disabled=not is_safe):
            with st.spinner("Running query..."):
                final_state = graph.resume_flow_after_review(edited_sql, thread_id=st.session_state.thread_id)
                st.session_state.graph_state = final_state
                st.rerun()

    with b2:
        if st.button("Regenerate", use_container_width=True):
            if st.session_state.last_prompt:
                st.session_state.thread_id = str(uuid.uuid4())
                with st.spinner("Regenerating..."):
                    state = graph.run_flow_until_review(st.session_state.last_prompt, thread_id=st.session_state.thread_id)
                    st.session_state.graph_state = state
                    st.rerun()

    with b3:
        if st.button("Clear", use_container_width=True):
            st.session_state.graph_state = None
            st.session_state.thread_id = str(uuid.uuid4())
            st.rerun()

    # Query Results
    if state.get("db_result") or state.get("db_error"):
        st.divider()
        if state.get("db_error"):
            st.error(f"Error: {state['db_error']}")
        else:
            db_res = state["db_result"]
            if op == "SELECT":
                # 1. Data table and summary
                st.subheader(f"Query Results ({db_res['rowcount']} rows)")
                if db_res.get("data"):
                    st.dataframe(pd.DataFrame(db_res["data"]), use_container_width=True)
                    if state.get("query_summary"):
                        st.markdown("#### Executive Summary")
                        st.markdown(state["query_summary"])
                else:
                    st.info("No matching records found.")

                # 2. Visualization (if requested)
                if state.get("chart_base64"):
                    st.divider()
                    st.subheader("Visual Analytics")
                    chart_col, summary_col = st.columns([2, 1])
                    
                    with chart_col:
                        img_bytes = base64.b64decode(state["chart_base64"])
                        st.image(img_bytes, use_container_width=True)
                        
                        if state.get("python_code"):
                            with st.expander("View Python Code"):
                                st.code(state["python_code"], language="python")
                                
                    with summary_col:
                        st.markdown("#### Key Insights")
                        st.markdown(state.get("chart_summary") or "Analysis complete.")
            else:
                st.success(f"Operation {op} completed. Rows affected: {db_res['rowcount']}")

# Recent Expenses Table
st.divider()
st.subheader("Recent Expenses")
if not df_recent.empty:
    st.dataframe(df_recent, use_container_width=True, hide_index=True)
else:
    st.info("No expenses found.")
