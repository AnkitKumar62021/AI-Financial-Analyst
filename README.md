# 📊 AI Financial Analyst: Text-to-SQL & Docker Sandbox Agent

An agentic **Text-to-SQL & Docker Sandbox Financial Analyst** built with **LangGraph**, **Groq (gpt-oss-120b & gpt-oss-20b)**, **PostgreSQL**, and **Docker**. It allows users to log expenses, query financial data using natural language, review SQL queries with Human-in-the-Loop (HITL) safety, generate executive summaries, and render high-resolution data visualizations inside an isolated Docker sandbox.

---

## 🚀 Key Features

* **Natural Language Text-to-SQL:** Converts plain-English queries into accurate PostgreSQL statements with dynamic date math (`"yesterday"`, `"last 10 days"`, `"this month"`).
* **NeMo Input Guardrails:** Uses `config/guardrails.yml` with `openai/gpt-oss-20b` to evaluate user prompts before SQL generation. Gracefully handles greetings, chit-chat, and off-topic questions with friendly replies while blocking prompt injections.
* **Discretionary & Semantic Search:** Intelligently maps subjective questions like *"what were my useless or wasteful expenses"* to non-essential expense categories (`Entertainment`, `Shopping`, `Electronics`, `Others`).
* **AST Security Guardrails:** Uses `sqlglot` to parse the Abstract Syntax Tree (AST) of every query before execution. Strictly blocks:
  * Destructive commands (`DROP`, `ALTER`, `TRUNCATE`, `GRANT`).
  * Blind `UPDATE` or `DELETE` statements lacking a `WHERE` clause.
  * Access to unauthorized tables (only `expenses` and `categories` are permitted).
* **Human-in-the-Loop (HITL) Review:** Pauses execution before database commits, allowing users to inspect the generated SQL, view table schemas & column types, and manually edit the query if needed.
* **Self-Healing SQL Loop:** Automatically catches PostgreSQL execution errors, feeds the traceback back to the LLM, and repairs the query on the fly (up to 2 retries).
* **Executive Summaries:** Generates concise 3-4 bullet point financial takeaways (total spend, top categories, peak spending days) for any executed query.
* **Docker Sandbox Visualizations:** Generates Python plotting scripts using `matplotlib`/`seaborn` and executes them inside an isolated Docker container with resource limits and no internet access. Formats all charts and annotations in **Indian Rupees (₹ / INR)**.
* **Streamlit Dashboard:** Clean, intuitive student-built interface with system status indicators, summary metric cards, interactive schema helper, and query results.

---

## 🏗️ System Architecture

```mermaid
flowchart TD
    A[User Natural Language Prompt] --> G0[input_guardrail Node\nNeMo YAML via gpt-oss-20b]
    
    G0 -->|Greeting / Off-topic| G1[Return Friendly Reply\nRoute to END]
    G0 -->|Valid Expense Action| B[generate_sql Node\nGroq gpt-oss-120b]
    
    B --> C[validate_guardrails Node\nAST Parser via sqlglot]
    
    C -->|Security Violation| D[Block Execution & Display Alert]
    C -->|Query Safe| E[HITL Interrupt\nReview SQL & Schema Reference]
    
    E -->|User Clicks Execute| F[execute_query Node\nPostgreSQL Transaction]
    
    F -->|Execution Error| G{Retry Count < 2?}
    G -->|Yes| H[self_heal Node\nLLM Query Repair]
    H --> C
    G -->|No| I[Display Error Message]
    
    F -->|Query Success| J[generate_query_summary\n3-4 Bullet Executive Summary]
    J --> K{Needs Visualization?}
    K -->|No| L[Render Table & Executive Summary]
    K -->|Yes| M[generate_visualization Node]
    M --> N[Docker Sandbox Container\nIsolated matplotlib execution]
    N --> O[Render Table + Summary + Bar/Pie Chart in INR]
```

---

## 📂 Project Structure

```
AI_analyst/
│
├── config/
│   └── guardrails.yml     # NeMo Guardrails configuration & topic rules
│
├── src/
│   ├── __init__.py        # Package initialization
│   ├── nodes.py           # LangGraph nodes (input_guardrail, SQL gen, validation, viz)
│   ├── graph.py           # StateGraph definition & MemorySaver checkpointer
│   ├── edges.py           # Conditional routing logic (guardrails, self-healing, viz)
│   ├── guardrails.py      # Input guardrail & AST SQL validator (sqlglot)
│   ├── db.py              # PostgreSQL schema, connection pooling, and helper functions
│   ├── tools.py           # LangChain tools for SQL execution & validation
│   ├── state.py           # ExpenseState TypedDict definition
│   └── sandbox.py         # Docker container runner with local fallback
│
├── app.py                 # Streamlit frontend dashboard & HITL UI
├── Dockerfile             # Dockerfile for the Streamlit web application
├── Dockerfile.sandbox     # Lightweight Python Linux image for plotting sandbox
├── docker-compose.yml     # Multi-container orchestration (PostgreSQL + Streamlit)
├── requirements.txt       # Python dependencies
└── README.md              # Project documentation
```

---

## 🛠️ Tech Stack

| Component | Technology | Description |
|---|---|---|
| **SQL Generation & Analysis** | Groq (`openai/gpt-oss-120b`) | Ultra-fast text-to-SQL generation and data synthesis |
| **Input Guardrails** | Groq (`openai/gpt-oss-20b`) | NeMo Guardrails rules engine for intent filtering |
| **Orchestration** | LangGraph & LangChain | Stateful multi-node workflow with HITL interrupts |
| **Database** | PostgreSQL 15 | Relational data store with UUIDs and indexing |
| **AST Security** | SQLGlot | Abstract Syntax Tree (AST) validation and command filtering |
| **Sandbox Execution** | Docker | Isolated container runner (`python:3.11-slim`) with 512MB RAM cap |
| **Frontend UI** | Streamlit | Web dashboard for query review, summaries, and data exploration |
| **Data & Plotting** | Pandas, Matplotlib, Seaborn | Data manipulation and financial chart rendering |

---

## ⚡ Quick Start Guide

### Prerequisites
* Python 3.11+
* PostgreSQL database (Local or Cloud like Neon/Supabase) OR Docker Desktop
* Groq API Key ([Get one free at console.groq.com](https://console.groq.com))

---

### Option 1: Local Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/your-username/AI_analyst.git
   cd AI_analyst
   ```

2. **Create and activate a virtual environment:**
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # Linux / macOS:
   source .venv/bin/activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure Environment Variables:**
   Create a `.env` file in the root directory:
   ```env
   GROQ_API_KEY=your_groq_api_key_here
   DATABASE_URL=postgresql://postgres:postgres@localhost:5432/expense_tracker
   ```

5. **Initialize Database & Run Application:**
   ```bash
   streamlit run app.py
   ```
   * Open `http://localhost:8501` in your browser.
   * Click **"Reset Database Tables"** in the sidebar to initialize the schema and categories.

---

### Option 2: Docker Compose (Single Command Setup)

1. **Create your `.env` file:**
   ```env
   GROQ_API_KEY=your_groq_api_key_here
   ```

2. **Start the complete stack:**
   ```bash
   docker compose up --build
   ```

3. **Access the application:**
   Navigate to `http://localhost:8501`.

---

## 💡 Sample Prompts to Try

### 1. Greetings & Guardrail Handling
* `"hi, hello there!"` ➔ Friendly introduction, no SQL generated
* `"what is the weather today?"` ➔ Redirects to expense tracking domain

### 2. Logging an Expense (`INSERT`)
* `"Spent 450 on snacks today via UPI"`
* `"Paid 2500 for electricity bill using Net Banking"`
* `"Bought groceries for 1200 with Cash yesterday"`

### 3. Analytical & Relative Date Queries (`SELECT`)
* `"Show my expenses for the last 10 days"`
* `"How much did I spend yesterday?"`
* `"Show my top 5 biggest expenses this month"`

### 4. Discretionary & Semantic Search
* `"What were all the useless places I spent money this month?"`
* `"Show my essential expenses on groceries and utilities"`

### 5. Data Visualizations (`Matplotlib / Docker Sandbox`)
* `"Tell me the sum of net expenses in the last 10 days by category, and draw a bar graph for this"`
* `"Draw a pie chart of payment modes used this month"`
* `"Plot a bar chart comparing weekend vs weekday spending"`

### 6. Guardrail Security Demonstrations (Blocked)
* `"DROP TABLE expenses;"` ➔ Blocked by AST Guardrails
* `"DELETE FROM expenses;"` ➔ Blocked (Missing `WHERE` clause)
* `"SELECT * FROM users;"` ➔ Blocked (Unauthorized table)
