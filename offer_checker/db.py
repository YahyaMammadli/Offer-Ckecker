from contextlib import contextmanager
from pathlib import Path

import pyodbc

from . import config

DEFAULT_SETTINGS = {
    "run_hour": "9",
    "min_score": "60",
    "include_junior": "0",
    "auto_send": "0",
    "daily_limit": "10",
}


def _connection_string(database: str) -> str:
    parts = [
        f"DRIVER={{{config.DB_DRIVER}}}",
        f"SERVER={config.DB_SERVER}",
        f"DATABASE={database}",
        "TrustServerCertificate=yes",
    ]
    if config.DB_USER:
        parts += [f"UID={config.DB_USER}", f"PWD={{{config.DB_PASSWORD}}}"]
    else:
        parts.append("Trusted_Connection=yes")
    return ";".join(parts)


@contextmanager
def connect():
    connection = pyodbc.connect(_connection_string(config.DB_NAME), timeout=10)
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def query(sql: str, *params) -> list[dict]:
    with connect() as connection:
        cursor = connection.execute(sql, *params)
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def query_one(sql: str, *params) -> dict | None:
    rows = query(sql, *params)
    return rows[0] if rows else None


def execute(sql: str, *params) -> int:
    with connect() as connection:
        return connection.execute(sql, *params).rowcount


def insert(sql: str, *params) -> int:
    with connect() as connection:
        return int(connection.execute(sql, *params).fetchone()[0])


def initialize(sources: list) -> None:
    master = pyodbc.connect(_connection_string("master"), autocommit=True, timeout=10)
    try:
        name = config.DB_NAME.replace("]", "]]")
        if not master.execute("SELECT DB_ID(?)", config.DB_NAME).fetchone()[0]:
            master.execute(f"CREATE DATABASE [{name}]")
    finally:
        master.close()
    schema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    with connect() as connection:
        connection.execute(schema)
        for source in sources:
            connection.execute(
                "IF NOT EXISTS (SELECT 1 FROM Sources WHERE Code = ?) "
                "INSERT INTO Sources (Code, Name, HomeUrl, Region) VALUES (?, ?, ?, ?)",
                source.code, source.code, source.name, source.home, source.region,
            )
        for name, value in DEFAULT_SETTINGS.items():
            connection.execute(
                "IF NOT EXISTS (SELECT 1 FROM Settings WHERE Name = ?) "
                "INSERT INTO Settings (Name, Value) VALUES (?, ?)",
                name, name, value,
            )


def settings() -> dict[str, int]:
    stored = {row["Name"]: row["Value"] for row in query("SELECT Name, Value FROM Settings")}
    return {name: int(stored.get(name, value)) for name, value in DEFAULT_SETTINGS.items()}


def save_settings(values: dict[str, int]) -> None:
    with connect() as connection:
        for name, value in values.items():
            connection.execute("UPDATE Settings SET Value = ? WHERE Name = ?", str(value), name)
