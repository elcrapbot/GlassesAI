from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 4
_SCHEMA_SQL = """
create table if not exists meta (
    key text primary key,
    value text not null
);
create table if not exists jobs (
    job_id text primary key,
    source_image text not null,
    output_dir text not null,
    status text not null,
    failed_at text,
    completed_at text,
    created_at text default current_timestamp,
    updated_at text default current_timestamp,
    schema_version integer default 4
);
create table if not exists crops (
    crop_id text primary key,
    job_id text not null,
    payload text not null
);
create table if not exists crop_records (
    id integer primary key autoincrement,
    job_id text not null,
    crop_id text not null,
    image_path text not null,
    width integer not null,
    height integer not null,
    phash text not null,
    source text not null,
    payload text not null,
    created_at text default current_timestamp,
    unique(job_id, crop_id)
);
create table if not exists engine_runs (
    id integer primary key autoincrement,
    job_id text not null,
    crop_id text not null,
    engine text not null,
    status text not null,
    payload text not null,
    created_at text default current_timestamp
);
create table if not exists candidates (
    id integer primary key autoincrement,
    job_id text not null,
    crop_id text not null,
    engine text not null,
    source text,
    query text,
    title text,
    url text,
    image_url text,
    price text,
    brand text,
    model text,
    raw_confidence real,
    normalized_score real,
    payload text not null,
    created_at text default current_timestamp
);
create table if not exists artifacts (
    id integer primary key autoincrement,
    job_id text not null,
    crop_id text,
    engine text,
    kind text not null,
    path text not null,
    relative_path text,
    payload text not null,
    created_at text default current_timestamp
);
"""


def connect_db(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    initialize_db(connection)
    return connection


def initialize_db(connection: sqlite3.Connection) -> None:
    connection.executescript(_SCHEMA_SQL)
    _ensure_schema_columns(connection)
    _set_schema_version(connection)
    _ensure_indexes(connection)
    connection.commit()


def _ensure_schema_columns(connection: sqlite3.Connection) -> None:
    _ensure_column(connection, "jobs", "updated_at", "text default current_timestamp")
    _ensure_column(connection, "jobs", "schema_version", "integer default 4")
    _ensure_column(connection, "jobs", "failed_at", "text")
    _ensure_column(connection, "jobs", "completed_at", "text")
    _ensure_column(connection, "engine_runs", "created_at", "text default current_timestamp")
    _ensure_candidate_columns(connection)
    _ensure_column(connection, "artifacts", "relative_path", "text")
    _ensure_column(connection, "artifacts", "created_at", "text default current_timestamp")


def _ensure_candidate_columns(connection: sqlite3.Connection) -> None:
    for column, definition in (
        ("source", "text"),
        ("query", "text"),
        ("title", "text"),
        ("url", "text"),
        ("image_url", "text"),
        ("price", "text"),
        ("brand", "text"),
        ("model", "text"),
        ("raw_confidence", "real"),
        ("normalized_score", "real"),
        ("created_at", "text default current_timestamp"),
    ):
        _ensure_column(connection, "candidates", column, definition)


def _set_schema_version(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        insert into meta (key, value)
        values ('schema_version', ?)
        on conflict(key) do update set value=excluded.value
        """,
        (str(SCHEMA_VERSION),),
    )


def _ensure_indexes(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        create unique index if not exists idx_crop_records_job_crop
        on crop_records (job_id, crop_id)
        """
    )
    connection.execute(
        """
        create index if not exists idx_candidates_job_crop
        on candidates (job_id, crop_id)
        """
    )
    connection.execute(
        """
        create index if not exists idx_artifacts_job_crop_kind
        on artifacts (job_id, crop_id, kind)
        """
    )


def _ensure_column(connection: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    columns = {row[1] for row in connection.execute(f"pragma table_info({table})")}
    if column in columns:
        return
    try:
        connection.execute(f"alter table {table} add column {column} {definition}")
    except sqlite3.OperationalError as exc:
        lowered = str(exc).lower()
        if "non-constant default" not in lowered:
            raise
        fallback_definition = definition.replace(" default current_timestamp", "")
        connection.execute(f"alter table {table} add column {column} {fallback_definition}")
        if "current_timestamp" in definition.lower():
            connection.execute(
                f"update {table} set {column} = current_timestamp where {column} is null"
            )
