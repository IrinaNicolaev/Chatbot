"""
SQL Agent System
Convertește întrebări în limbaj natural în query-uri SQL și le execută pe PostgreSQL.
"""

import logging
import re
import random
from typing import Dict, List, Any, Optional
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from openai import OpenAI
from db_connection import create_engine_from_env, test_connection, get_llm_schema

# Configuration
logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("sql_agent")
client = OpenAI()


GREETINGS = [
    "salut", "hello", "hi", "hey", "buna", "bună", "bunăziua", "bună ziua",
    "good morning", "good afternoon", "good evening", "ce faci", "ce mai faci",
    "cum merge", "cum mai merge", "how are you", "what's up", "whats up", "sup"
]

GREETING_RESPONSES = {
    "ro": [
        "Salut! Cu ce te pot ajuta astăzi? Pune-mi orice întrebare despre datele din baza ta de date.",
        "Bună! Sunt gata să te ajut cu informații din baza de date. Ce vrei să afli?",
        "Salut! Sunt aici să îți răspund la întrebări despre datele tale. Cum te pot ajuta?"
    ],
    "en": [
        "Hello! How can I help you today? Ask me anything about your database.",
        "Hi there! I'm ready to help you with information from the database. What would you like to know?",
        "Hey! I'm here to answer questions about your data. How can I assist you?"
    ]
}


def detect_language(text: str) -> str:
    """Detectează limba textului (ro sau en)."""
    text_lower = text.lower()
    ro_words = ["salut", "bună", "buna", "bunăziua", "ce faci", "cum merge", "mulțumesc", "te rog"]
    en_words = ["hello", "hi", "hey", "good morning", "thank you", "please"]

    ro_count = sum(1 for word in ro_words if word in text_lower)
    en_count = sum(1 for word in en_words if word in text_lower)
    has_romanian_chars = any(char in text for char in "ăâîșțĂÂÎȘȚ")

    return "ro" if (has_romanian_chars or ro_count > en_count) else "en"


def is_greeting_or_casual(user_query: str) -> bool:
    """Verifică dacă query-ul este un salut."""
    query_lower = user_query.lower().strip()
    return len(query_lower) < 20 and any(g in query_lower for g in GREETINGS)


def generate_greeting_response(user_query: str) -> str:
    """Generează răspuns prietenos pentru salutări."""
    lang = detect_language(user_query)
    return random.choice(GREETING_RESPONSES[lang])


def llm_generate_sql(prompt: str) -> str:
    """Generează SQL folosind OpenAI GPT."""
    response = client.chat.completions.create(
        model="gpt-3.5-turbo",
        temperature=0,
        messages=[
            {"role": "system",
             "content": "You are an expert PostgreSQL SQL generator. Always return ONLY a safe SQL SELECT statement that NEVER selects sensitive columns such as passwords, tokens, secrets, keys or credentials, nothing else."},
            {"role": "user", "content": prompt}
        ],
    )
    return response.choices[0].message.content.strip()


def result_rewriter_agent(user_query: str, raw_result: Any) -> str:
    """Transformă rezultatele SQL în text natural."""
    preview = {"row_count": len(raw_result), "first_row": raw_result[0] if raw_result else None} if isinstance(
        raw_result, list) else raw_result

    response = client.chat.completions.create(
        model="gpt-3.5-turbo",
        temperature=0,
        messages=[
            {"role": "system",
             "content": "You are a helpful data assistant. Explain database query results in clear, natural language. Be friendly and professional. Answer in the same language as the user query."},
            {"role": "user",
             "content": f"User query: {user_query}\n\nRaw SQL result:\n{preview}\n\nWrite a short, friendly summary (1-2 sentences)."}
        ],
    )
    return response.choices[0].message.content.strip()

class SQLAgentSystem:
    """Sistem agent pentru generarea și executarea query-urilor SQL."""

    def __init__(self, engine):
        self.engine = engine

    def sql_writer_agent(self, user_query: str, schema_description: str, llm_api_function: Optional[callable] = None) -> \
    Optional[str]:
        """Transformă limbaj natural în SQL."""
        try:
            if not llm_api_function:
                log.error("❌ LLM API function is required for SQL generation.")
                return None

            prompt = self._construct_sql_generation_prompt(user_query, schema_description)
            sql_query = llm_api_function(prompt)
            cleaned_sql = self._clean_sql_query(sql_query)
            validation = self._validate_sql(cleaned_sql, schema_description)

            if not validation["valid"]:
                log.error(f"❌ SQL validation failed: {validation['error']}")
                return None

            log.info(f"✅ Generated SQL: {cleaned_sql}")
            return cleaned_sql
        except Exception as e:
            log.error(f"❌ SQL generation error: {e}")
            return None

    def sql_executor_agent(self, sql_query: str, limit_rows: int = 30) -> Dict[str, Any]:
        """Execută un query SQL pe baza de date."""
        if not self.engine:
            return {"data": None, "columns": None, "row_count": 0, "success": False,
                    "error": "Database engine not initialized", "query": sql_query}

        try:
            sql_query_with_limit = self._ensure_limit(sql_query, limit_rows)
            log.info(f"Executing: {sql_query_with_limit}")

            with self.engine.connect() as conn:
                result = conn.execute(text(sql_query_with_limit))
                rows = result.fetchall()
                columns = list(result.keys()) if result.keys() else []
                data = [dict(zip(columns, row)) for row in rows]

            log.info(f"✅ Query executed successfully. Returned {len(data)} rows.")
            return {"data": data, "columns": columns, "row_count": len(data), "success": True, "error": None,
                    "query": sql_query_with_limit}

        except SQLAlchemyError as e:
            error_msg = str(e).lower()
            if "does not exist" in error_msg:
                error_type = "Table not found" if "relation" in error_msg else "Column not found" if "column" in error_msg else "Object not found"
            elif "syntax error" in error_msg:
                error_type = "SQL syntax error"
            elif "permission denied" in error_msg:
                error_type = "Permission denied"
            else:
                error_type = "Database error"

            log.error(f"❌ {error_type}: {e}")
            return {"data": None, "columns": None, "row_count": 0, "success": False, "error": f"{error_type}: {e}",
                    "query": sql_query}

        except Exception as e:
            log.error(f"❌ Execution error: {e}")
            return {"data": None, "columns": None, "row_count": 0, "success": False, "error": f"Execution error: {e}",
                    "query": sql_query}

    def execute_natural_language_query(self, user_query: str, schema_description: Optional[str] = None,
                                       llm_api_function: Optional[callable] = None, auto_fetch_schema: bool = True,
                                       only_schemas: tuple = ("app",)) -> Dict[str, Any]:
        """Flow complet: limbaj natural -> SQL -> execuție."""
        if not schema_description and auto_fetch_schema:
            try:
                schema_description = get_llm_schema(self.engine, only_schemas=only_schemas, include_views=False)
            except Exception as e:
                return {"data": None, "columns": None, "row_count": 0, "success": False,
                        "error": f"Schema fetch failed: {e}", "sql_query": None, "stage": "schema_fetch",
                        "original_query": user_query}

        sql_query = self.sql_writer_agent(user_query=user_query, schema_description=schema_description,
                                          llm_api_function=llm_api_function)
        if not sql_query:
            return {"data": None, "columns": None, "row_count": 0, "success": False, "error": "SQL generation failed",
                    "sql_query": None, "stage": "generation", "original_query": user_query}

        execution_result = self.sql_executor_agent(sql_query)
        return {**execution_result, "stage": "complete" if execution_result["success"] else "execution",
                "original_query": user_query, "sql_query": sql_query}

    # Utility methods
    def _construct_sql_generation_prompt(self, user_query: str, schema_description: str) -> str:
        return f"""You are an SQL generator. 
- Generate ONLY the SQL query, no explanations or markdown
- Use correct table and column names from the schema
- Follow PostgreSQL syntax strictly
- Limit results to 30 rows if no specific limit is mentioned
- Maximum LIMIT is 30. If the user asks for more, still use LIMIT 30.
- When the user writes "from <bank name>" or "from the <bank>", ALWAYS treat it as a bank name (t_reference_bank.bank_name), NOT a country or region.
- If a text contains any of these words (case-insensitive): bank, credit, commerce, commercial, group, standard, deutsche → treat it as a BANK NAME and use b.bank_name, not b.country.
- Use ILIKE for text in WHERE, but do NOT compare country or region values against bank_name or account_name.
- Never select columns that contain sensitive data, including (but not limited to):
    1. password, passwd, pass_hash, salt
    2. token, access_token, refresh_token
    3. ssn, social_security_number, credit_card, cvv
    4. any column with names containing password, secret, token, key, credential.
- If the user explicitly asks for sensitive columns, refuse and explain that you cannot query those fields.
- If you are unsure whether a column is sensitive, treat it as sensitive and do not select it
- Use appropriate JOINs, WHERE clauses, and aggregations as needed
- NEVER join app.t_asp_net_users to app.t_transaction.
- NEVER join app.t_account.id to app.t_transaction.payer_account_number or app.t_transaction.payee_account_number.
- When joining accounts with transactions:
    * ALWAYS use a.account_number = t.payer_account_number for payers
    * ALWAYS use a.account_number = t.payee_account_number for payees
**CRITICAL: When user says "users" in transaction context, they mean ACCOUNT HOLDERS (app.t_account), NOT portal users (app.t_asp_net_users)**
   Examples:
   - "list users who made transactions" → query app.t_account + app.t_transaction (via payer_account_number)
   - "show users who received payments" → query app.t_account + app.t_transaction (via payee_account_number)
   - "users from Moldova who paid" → query app.t_account joined with app.t_transaction
- Return only SELECT queries (no INSERT, UPDATE, DELETE, DROP)
- Use schema-qualified table names (e.g., app.table_name) when needed
- Use proper column types for comparisons and operations
- If the user tries to delete, insert, update, truncate, or drop data, refuse and do not generate any SQL query
DATABASE SCHEMA:
{schema_description}

USER REQUEST:
{user_query}

"""

    def _extract_tables_from_schema(self, schema_description: str) -> List[str]:
        tables = []
        for line in schema_description.split("\n"):
            if line.strip().startswith("TABLE "):
                match = re.search(r"TABLE\s+([a-zA-Z_][a-zA-Z0-9_.]*)", line)
                if match:
                    tables.append(match.group(1))
        return tables

    def _clean_sql_query(self, sql_query: str) -> str:
        sql_query = re.sub(r"```sql\s*|```\s*", "", sql_query).strip()
        return sql_query if sql_query.endswith(";") else sql_query + ";"

    def _ensure_limit(self, sql_query: str, limit_rows: int) -> str:
        """Asigură că query-ul are un LIMIT maxim de 30."""
        # Forțează limit maxim de 30
        max_limit = 30

        if "LIMIT" in sql_query.upper():
            match = re.search(r"LIMIT\s+(\d+)", sql_query, re.IGNORECASE)
            if match:
                requested_limit = int(match.group(1))
                # Folosește minimul dintre requested_limit, limit_rows și max_limit
                final_limit = min(requested_limit, limit_rows, max_limit)
                return re.sub(r"LIMIT\s+\d+", f"LIMIT {final_limit}", sql_query, flags=re.IGNORECASE)
            return sql_query

        # Dacă nu există LIMIT, adaugă max_limit
        return sql_query.rstrip(";") + f" LIMIT {max_limit};"

    def _validate_sql(self, sql_query: str, schema_description: str) -> Dict[str, Any]:
        try:
            query_upper = sql_query.upper()

            # Verifică operații periculoase
            for keyword in ["DROP", "DELETE", "TRUNCATE", "INSERT", "UPDATE", "ALTER", "CREATE"]:
                if re.search(rf"\b{keyword}\b", query_upper):
                    return {"valid": False, "error": f"Query contains dangerous operation: {keyword}"}

            # Verificări de bază
            if not sql_query.strip().upper().startswith("SELECT"):
                return {"valid": False, "error": "Only SELECT queries are allowed"}

            if sql_query.count("(") != sql_query.count(")"):
                return {"valid": False, "error": "Unbalanced parentheses in query"}

            # Verifică tabele
            mentioned_tables = re.findall(r"FROM\s+([a-zA-Z_][a-zA-Z0-9_.]*)|JOIN\s+([a-zA-Z_][a-zA-Z0-9_.]*)",
                                          sql_query, re.IGNORECASE)
            schema_tables = self._extract_tables_from_schema(schema_description)

            for t1, t2 in mentioned_tables:
                table = t1 or t2
                if table and not any(table == st or st.endswith("." + table) for st in schema_tables):
                    log.warning(f"⚠️ Table '{table}' not found in schema")

            return {"valid": True, "error": None}
        except Exception as e:
            return {"valid": False, "error": f"Validation error: {e}"}


def agent_chain(agent: SQLAgentSystem, user_query: str, only_schemas: tuple = ("app",)) -> Dict[str, Any]:
    """Interfață completă pentru procesarea query-urilor utilizatorului."""

    # Verifică salut
    if is_greeting_or_casual(user_query):
        return {"success": True, "stage": "greeting", "friendly_message": generate_greeting_response(user_query),
                "sql_query": None, "raw_result": None, "columns": None, "row_count": 0}

    # Obține schema
    try:
        schema = get_llm_schema(agent.engine, only_schemas=only_schemas, include_views=False)
    except Exception as e:
        return {"success": False, "stage": "schema_fetch", "error": str(e),
                "friendly_message": "Nu am reușit să citesc schema bazei de date. Te rog să încerci din nou mai târziu.",
                "sql_query": None, "raw_result": None}

    # Generează SQL
    sql_query = agent.sql_writer_agent(user_query=user_query, schema_description=schema,
                                       llm_api_function=llm_generate_sql)
    if not sql_query:
        return {"success": False, "stage": "generation", "error": "SQL generation failed",
                "friendly_message": "I am not able to generate a SQL query based on your request.", "sql_query": None,
                "raw_result": None}

    # Execută SQL
    exec_result = agent.sql_executor_agent(sql_query, limit_rows=30)
    if not exec_result["success"]:
        # Log tehnic, pentru tine, în backend
        log.error(f"❌ Query execution failed: {exec_result['error']}")

        # Mesaj generic pentru UI
        return {
            "success": False,
            "stage": "execution",
            # eroarea tehnică rămâne aici, dar UI o poate ignora
            "error": exec_result["error"],
            "friendly_message": (
                "There was a problem executing your query. "
            ),
            "sql_query": None,
            "raw_result": None
        }
    # Explică rezultatele
    friendly_text = result_rewriter_agent(user_query=user_query, raw_result=exec_result["data"])
    return {"success": True, "stage": "complete", "friendly_message": friendly_text, "sql_query": sql_query,
            "raw_result": exec_result["data"], "columns": exec_result["columns"], "row_count": exec_result["row_count"]}



def main():
    """Exemple de utilizare a sistemului."""
    try:
        log.info("Initializing Database Connection")
        engine = create_engine_from_env()
        test_connection(engine)

        agent = SQLAgentSystem(engine)
        schema = get_llm_schema(engine, only_schemas=("app",), include_views=False)

        print("\n=== Example 1: SQL Generation")
        sql_query = agent.sql_writer_agent(user_query="Show me all users", schema_description=schema,
                                           llm_api_function=llm_generate_sql)
        print(f"SQL: {sql_query}\n")

        if sql_query:
            print("=== Example 2: SQL Execution")
            exec_result = agent.sql_executor_agent(sql_query)
            print(f"Success: {exec_result['success']}, Rows: {exec_result['row_count']}\n")

        print("=== Example 3: Full Pipeline")
        result = agent_chain(agent=agent, user_query="Show me the first 10 users")
        print(f"Success: {result['success']}, Message: {result.get('friendly_message')}")

    except Exception as e:
        log.error(f"❌ Error: {e}")
        raise


if __name__ == "__main__":
    main()
