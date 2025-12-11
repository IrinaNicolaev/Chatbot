import os
import logging
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.exc import SQLAlchemyError
from dotenv import load_dotenv

# incarca variabilele din  .env 
load_dotenv()

# log doar text
logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("db")

# Engine din variabile de mediu + search_path
def create_engine_from_env():
    user = os.getenv("DB_USER")
    password = os.getenv("DB_PASSWORD")
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "5432")
    database = os.getenv("DB_NAME")
    db_schemas = os.getenv("DB_SCHEMAS", "app")

    if not all([user, password, database]):
        raise ValueError("Missing required environment variables!")

    url = f"postgresql://{user}:{password}@{host}:{port}/{database}"
    log.info(f"Connecting to {database} as {user} on {host}:{port} (search_path={db_schemas})...")

    connect_args = {"options": f"-csearch_path={db_schemas}"}
    engine = create_engine(url, connect_args=connect_args)
    return engine

#  Connectivity validation
def test_connection(engine):
    log.info("Testing connection...")
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            sp = conn.execute(text("SHOW search_path")).scalar()
            log.info(f"search_path: {sp}")
        log.info(" Connection successful!")
    except SQLAlchemyError as e:
        log.error(f" Connection failed: {e}")
        raise

# Schema retrieval (tables, columns, PK, FK) + views
def get_llm_schema(engine, only_schemas=("app",), include_views=False):
    if not only_schemas:
        env_schemas = os.getenv("DB_SCHEMAS", "app")
        only_schemas = tuple(s.strip() for s in env_schemas.split(",") if s.strip())

    log.info(f"Retrieving schema for: {', '.join(only_schemas)} ...")
    try:
        insp = inspect(engine)
        out = []

        for schema in only_schemas:
            tables = sorted(insp.get_table_names(schema=schema))

            for t in tables:
                cols = insp.get_columns(t, schema=schema)
                pk = insp.get_pk_constraint(t, schema=schema) or {}
                fks = insp.get_foreign_keys(t, schema=schema) or []

                header = f"TABLE {schema}.{t}"
                lines = [header, "-" * len(header)]

                for c in cols:
                    col_line = f"- {c['name']} {c['type']} "
                    col_line += "NULL" if c.get("nullable", True) else "NOT NULL"
                    if c.get("default") is not None:
                        col_line += f" DEFAULT {c['default']}"
                    lines.append(col_line)

                if pk.get("constrained_columns"):
                    lines.append(f"PRIMARY KEY: ({', '.join(pk['constrained_columns'])})")

                for fk in fks:
                    cols_ = ", ".join(fk.get("constrained_columns", []))
                    ref_table = fk.get("referred_table")
                    ref_schema = fk.get("referred_schema")
                    ref_cols = ", ".join(fk.get("referred_columns", []) or [])
                    ref = f"{ref_schema+'.' if ref_schema else ''}{ref_table}({ref_cols})"
                    lines.append(f"FOREIGN KEY: ({cols_}) -> {ref}")

                out.append("\n".join(lines))

            if include_views:
                try:
                    view_names = sorted(insp.get_view_names(schema=schema))
                except Exception:
                    view_names = []

                for v in view_names:
                    header = f"VIEW {schema}.{v}"
                    lines = [header, "-" * len(header)]
                    try:
                        v_cols = insp.get_columns(v, schema=schema)
                        for c in v_cols:
                            col_line = f"- {c['name']} {c['type']} "
                            col_line += "NULL" if c.get("nullable", True) else "NOT NULL"
                            lines.append(col_line)
                    except Exception:
                        pass
                    try:
                        definition = insp.get_view_definition(v, schema=schema)
                        if definition:
                            lines.append("DEFINITION:")
                            lines.append(definition)
                    except Exception:
                        pass
                    out.append("\n".join(lines))

        schema_text = "\n\n".join(out) if out else "/* No tables/views found in selected schemas */"
        log.info("Schema retrieval done.")
        return schema_text

    except SQLAlchemyError as e:
        log.error(f" Schema retrieval failed: {e}")
        raise

if __name__ == "__main__":
    eng = create_engine_from_env()
    test_connection(eng)
    schema = get_llm_schema(eng, only_schemas=("app",), include_views=False)
    print("\nSCHEMA (app) \n")
    print(schema)

