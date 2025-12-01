import logging
import re
from typing import Dict, List, Any, Optional

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from db_connection import create_engine_from_env, test_connection, get_llm_schema

from openai import OpenAI

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("sql_agent")

client = OpenAI()


def llm_generate_sql(prompt: str) -> str:
    """
    Aici chemăm LLM-ul (OpenAI) ca să ne genereze SQL.
    Primește prompt-ul construit (schema + user query + instrucțiuni)
    și întoarce DOAR stringul cu SQL.
    """
    response = client.chat.completions.create(
        model="gpt-3.5-turbo",
        temperature=0,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are an expert PostgreSQL SQL generator. "
                    "Always return ONLY a valid SQL SELECT statement, nothing else."
                ),
            },
            {"role": "user", "content": prompt},
        ],
    )
    sql = response.choices[0].message.content.strip()
    return sql


class SQLAgentSystem:
    def __init__(self, engine):
        self.engine = engine

    def sql_writer_agent(
        self,
        user_query: str,
        schema_description: str,
        llm_api_function: Optional[callable] = None,
    ) -> Optional[str]:
        """
        Transformă limbaj natural în SQL.

        Input: user_query + schema_description
        Output: SQL string sau None dacă a eșuat
        """
        try:
            # Construim promptul pentru LLM
            prompt = self._construct_sql_generation_prompt(
                user_query,
                schema_description,
            )

            # Folosim LLM dacă a fost dat, altfel fallback simplu
            if llm_api_function:
                sql_query = llm_api_function(prompt)
            else:
                log.warning("No LLM API function provided, using fallback generator.")
                sql_query = self._fallback_sql_generator(
                    user_query, schema_description
                )

            # Curățăm SQL-ul (fără ```sql, spații etc.)
            cleaned_sql = self._clean_sql_query(sql_query)

            # Validăm SQL-ul (doar SELECT, fără DROP, paranteze ok etc.)
            validation_result = self._validate_sql(cleaned_sql, schema_description)

            if not validation_result["valid"]:
                log.error(f"❌ SQL validation failed: {validation_result['error']}")
                return None

            log.info(f"✅ Generated SQL: {cleaned_sql}")
            return cleaned_sql

        except Exception as e:
            log.error(f"❌ SQL generation error: {e}")
            return None

# Generate a valid SQL query based on the user's natural language request.
    def _construct_sql_generation_prompt(
        self,
        user_query: str,
        schema_description: str,
    ) -> str:
        return f"""You are an SQL generator.

1. Generate ONLY the SQL query, no explanations or markdown
2. Use correct table and column names from the schema
3. Follow PostgreSQL syntax strictly
4. Use appropriate JOINs, WHERE clauses, and aggregations as needed
5. Limit results to 30 rows if no specific limit is mentioned
6. Return only SELECT queries (no INSERT, UPDATE, DELETE, DROP)
7. Use schema-qualified table names (e.g., app.table_name) when needed
8. Use proper column types for comparisons and operations
9. If the user tries to delete, insert, update, truncate, or drop data, refuse and do not generate any SQL query
10. If the user explicitly asks for sensitive columns, refuse and explain that you cannot query those fields.

DATABASE SCHEMA:
{schema_description}

USER REQUEST:
{user_query}

"""

    def _fallback_sql_generator(
        self,
        user_query: str,
        schema_description: str,
    ) -> str:
        query_lower = user_query.lower()
        tables = self._extract_tables_from_schema(schema_description)

        if not tables:
            return "SELECT 1;"

        primary_table = tables[0]

        if any(p in query_lower for p in ["show all", "get all", "list all", "select all"]):
            return f"SELECT * FROM {primary_table} LIMIT 30;"

        if "count" in query_lower:
            return f"SELECT COUNT(*) as count FROM {primary_table};"

        if "where" in query_lower:
            parts = query_lower.split("where", 1)
            if len(parts) > 1:
                condition = parts[1].strip()
                return f"SELECT * FROM {primary_table} WHERE {condition} LIMIT 30;"

        return f"SELECT * FROM {primary_table} LIMIT 30;"

    def _extract_tables_from_schema(self, schema_description: str) -> List[str]:
        """Extrage numele de tabele din textul de schemă."""
        tables: List[str] = []
        for line in schema_description.split("\n"):
            if line.strip().startswith("TABLE "):
                match = re.search(r"TABLE\s+([a-zA-Z_][a-zA-Z0-9_.]*)", line)
                if match:
                    tables.append(match.group(1))
        return tables

    def _clean_sql_query(self, sql_query: str) -> str:
        """Curăță SQL-ul (fără ```sql, spații, etc.)."""
        sql_query = re.sub(r"```sql\s*", "", sql_query)
        sql_query = re.sub(r"```\s*", "", sql_query)
        sql_query = sql_query.strip()
        if not sql_query.endswith(";"):
            sql_query += ";"
        return sql_query

    def _validate_sql(
        self,
        sql_query: str,
        schema_description: str,
    ) -> Dict[str, Any]:
        """
        Verifică:
        - să fie doar SELECT
        - să nu aibă DROP/DELETE etc.
        - paranteze balansate
        - tabelele măcar să existe în schema text.
        """
        try:
            query_upper = sql_query.upper()

            for keyword in ["DROP", "DELETE", "TRUNCATE", "INSERT", "UPDATE", "ALTER", "CREATE"]:
                if re.search(rf"\b{keyword}\b", query_upper):
                    return {
                        "valid": False,
                        "error": f"Query contains dangerous operation: {keyword}",
                    }

            if not sql_query.strip().upper().startswith("SELECT"):
                return {
                    "valid": False,
                    "error": "Only SELECT queries are allowed",
                }

            if sql_query.count("(") != sql_query.count(")"):
                return {
                    "valid": False,
                    "error": "Unbalanced parentheses in query",
                }

            mentioned_tables = re.findall(
                r"FROM\s+([a-zA-Z_][a-zA-Z0-9_.]*)|JOIN\s+([a-zA-Z_][a-zA-Z0-9_.]*)",
                sql_query,
                re.IGNORECASE,
            )
            schema_tables = self._extract_tables_from_schema(schema_description)

            for t1, t2 in mentioned_tables:
                table = t1 or t2
                if table and not any(
                    table == st or st.endswith("." + table) for st in schema_tables
                ):
                    log.warning(
                        f"⚠️ Table '{table}' not found in schema (may cause execution error)"
                    )

            return {"valid": True, "error": None}

        except Exception as e:
            return {
                "valid": False,
                "error": f"Validation error: {e}",
            }

    def sql_executor_agent(
        self,
        sql_query: str,
        limit_rows: int = 30,
    ):
        if not self.engine:
            return {
                "data": None,
                "columns": None,
                "row_count": 0,
                "success": False,
                "error": "Database engine not initialized",
                "query": sql_query,
            }

        try:
            sql_query_with_limit = self._ensure_limit(sql_query, limit_rows)
            log.info(f"Executing: {sql_query_with_limit}")

            with self.engine.connect() as conn:
                result = conn.execute(text(sql_query_with_limit))
                rows = result.fetchall()
                columns = list(result.keys()) if result.keys() else []
                data = [dict(zip(columns, row)) for row in rows]

            log.info(f"✅ Query executed successfully. Returned {len(data)} rows.")
            return {
                "data": data,
                "columns": columns,
                "row_count": len(data),
                "success": True,
                "error": None,
                "query": sql_query_with_limit,
            }

        except SQLAlchemyError as e:
            error_msg = str(e)
            log.error(f"❌ Database error: {error_msg}")

            if "does not exist" in error_msg.lower():
                if "relation" in error_msg.lower():
                    error_type = "Table not found"
                elif "column" in error_msg.lower():
                    error_type = "Column not found"
                else:
                    error_type = "Object not found"
            elif "syntax error" in error_msg.lower():
                error_type = "SQL syntax error"
            elif "permission denied" in error_msg.lower():
                error_type = "Permission denied"
            else:
                error_type = "Database error"

            return {
                "data": None,
                "columns": None,
                "row_count": 0,
                "success": False,
                "error": f"{error_type}: {error_msg}",
                "query": sql_query,
            }

        except Exception as e:
            log.error(f"❌ Execution error: {e}")
            return {
                "data": None,
                "columns": None,
                "row_count": 0,
                "success": False,
                "error": f"Execution error: {e}",
                "query": sql_query,
            }

    def _ensure_limit(self, sql_query: str, limit_rows: int) -> str:
        query_upper = sql_query.upper()

        if "LIMIT" in query_upper:
            match = re.search(r"LIMIT\s+(\d+)", sql_query, re.IGNORECASE)
            if match:
                existing_limit = int(match.group(1))
                if existing_limit > limit_rows:
                    sql_query = re.sub(
                        r"LIMIT\s+\d+",
                        f"LIMIT {limit_rows}",
                        sql_query,
                        flags=re.IGNORECASE,
                    )
        else:
            sql_query = sql_query.rstrip(";")
            sql_query += f" LIMIT {limit_rows};"

        return sql_query

    def execute_natural_language_query(
        self,
        user_query: str,
        schema_description: Optional[str] = None,
        llm_api_function: Optional[callable] = None,
        auto_fetch_schema: bool = True,
        only_schemas: tuple = ("app",),
    ) -> Dict[str, Any]:
        """
        Flow complet: limbaj natural -> SQL -> execuție.
        """
        # 1. Schema (dacă nu e dată)
        if not schema_description and auto_fetch_schema:
            try:
                schema_description = get_llm_schema(
                    self.engine,
                    only_schemas=only_schemas,
                    include_views=False,
                )
            except Exception as e:
                return {
                    "data": None,
                    "columns": None,
                    "row_count": 0,
                    "success": False,
                    "error": f"Schema fetch failed: {e}",
                    "sql_query": None,
                    "stage": "schema_fetch",
                    "original_query": user_query,
                }

        # 2. Generăm SQL
        sql_query = self.sql_writer_agent(
            user_query=user_query,
            schema_description=schema_description,
            llm_api_function=llm_api_function,
        )

        if not sql_query:
            return {
                "data": None,
                "columns": None,
                "row_count": 0,
                "success": False,
                "error": "SQL generation failed",
                "sql_query": None,
                "stage": "generation",
                "original_query": user_query,
            }

        # 3. Executăm SQL
        execution_result = self.sql_executor_agent(sql_query)

        return {
            **execution_result,
            "stage": "complete" if execution_result["success"] else "execution",
            "original_query": user_query,
            "sql_query": sql_query,
        }


def main():
    try:
        log.info("Initializing Database Connection")
        engine = create_engine_from_env()
        test_connection(engine)

        log.info("\nFetching Database Schema ")
        schema = get_llm_schema(engine, only_schemas=("app",), include_views=False)
        print("\n--- DATABASE SCHEMA ---")
        print(schema)
        print("\n")

        agent = SQLAgentSystem(engine)

        print("\n=== Example 1: SQL Generation (with LLM)")
        sql_query = agent.sql_writer_agent(
            user_query="Show me all records from the first table",
            schema_description=schema,
            llm_api_function=llm_generate_sql,
        )
        print("SQL Query:", sql_query)
        print()

        if sql_query:
            print("Example 2: SQL Execution ")
            exec_result = agent.sql_executor_agent(sql_query)
            print("Success:", exec_result["success"])
            print("Rows returned:", exec_result["row_count"])
            print("Columns:", exec_result["columns"])
            if exec_result["data"]:
                print("First row:", exec_result["data"][0])
            print("Error:", exec_result["error"])
            print()

        print(" Example 3: End-to-End Natural Language Query (with LLM) ")
        complete_result = agent.execute_natural_language_query(
            user_query="Count all records",
            auto_fetch_schema=True,
            only_schemas=("app",),
            llm_api_function=llm_generate_sql,
        )
        print("Success:", complete_result["success"])
        print("Stage:", complete_result["stage"])
        print("SQL:", complete_result.get("sql_query", "N/A"))
        print("Results:", complete_result["data"])
        print("Error:", complete_result["error"])

        print("\n Example 4: Full agent_chain ")
        chain_result = agent_chain(
            agent=agent,
            user_query="Show me the first 10 records of transactions",
        )
        print("Success:", chain_result["success"])
        print("Stage:", chain_result["stage"])
        print("SQL:", chain_result.get("sql_query"))
        print("Friendly message:", chain_result.get("friendly_message"))
        print("Row count:", chain_result.get("row_count"))

    except Exception as e:
        log.error(f"❌ Error in main: {e}")
        raise

def result_rewriter_agent(user_query: str, raw_result: Any) -> str:
  
    if isinstance(raw_result, list):
        preview = {
            "row_count": len(raw_result),
            "first_row": raw_result[0] if raw_result else None,
        }
    else:
        preview = raw_result

    system_prompt = (
        "You are a helpful data assistant. "
        "Your job is to explain database query results in clear, concise, natural language. "
        "Be friendly, neutral, and professional. "
        "Never invent data that is not in the result. "
        "If the result is empty or None, explain that there are no matching records. "
        "Answer in the same language as the user query if possible."
    )

    user_message = (
        f"User query: {user_query}\n\n"
        f"Raw SQL result (Python object, already evaluated):\n{preview}\n\n"
        "Task: Write a short, friendly summary for the user based on this result. "
        "Do NOT show Python or JSON, just a plain sentence or two."
    )

    response = client.chat.completions.create(
        model="gpt-3.5-turbo",
        temperature=0,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
    )

    text = response.choices[0].message.content.strip()
    return text

def agent_chain(
    agent: SQLAgentSystem,
    user_query: str,
    only_schemas: tuple = ("app",),
) -> Dict[str, Any]:
    try:
        schema = get_llm_schema(
            agent.engine,
            only_schemas=only_schemas,
            include_views=False,
        )
    except Exception as e:
        friendly_error = (
            "Nu am reușit să citesc schema bazei de date. "
            "Te rog să încerci din nou mai târziu."
        )
        return {
            "success": False,
            "stage": "schema_fetch",
            "error": str(e),
            "friendly_message": friendly_error,
            "sql_query": None,
            "raw_result": None,
        }

    sql_query = agent.sql_writer_agent(
        user_query=user_query,
        schema_description=schema,
        llm_api_function=llm_generate_sql,
    )

    if not sql_query:
        friendly_error = (
            "Nu am reușit să generez un query SQL valabil pentru întrebarea ta."
        )
        return {
            "success": False,
            "stage": "generation",
            "error": "SQL generation failed",
            "friendly_message": friendly_error,
            "sql_query": None,
            "raw_result": None,
        }

    exec_result = agent.sql_executor_agent(sql_query)

    if not exec_result["success"]:
        friendly_error = (
            "A apărut o eroare la rularea interogării pe baza de date. "
            "Mesaj tehnic: " + (exec_result["error"] or "unknown error")
        )
        return {
            "success": False,
            "stage": "execution",
            "error": exec_result["error"],
            "friendly_message": friendly_error,
            "sql_query": sql_query,
            "raw_result": None,
        }

    raw_data = exec_result["data"]

    friendly_text = result_rewriter_agent(
        user_query=user_query,
        raw_result=raw_data,
    )

    return {
        "success": True,
        "stage": "complete",
        "friendly_message": friendly_text,
        "sql_query": sql_query,
        "raw_result": raw_data,
        "columns": exec_result["columns"],
        "row_count": exec_result["row_count"],
    }


if __name__ == "__main__":
    main()
