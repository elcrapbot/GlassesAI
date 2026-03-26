from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, AsyncIterator, Iterator, Sequence

from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
    get_checkpoint_metadata,
)

from app.logging_utils import JsonLogger

RUNTIME_STATE_KEYS = {"browser", "connection", "engines", "logger", "persistence"}


class SQLiteLangGraphSaver(BaseCheckpointSaver[str]):
    """Minimal SQLite-backed LangGraph checkpoint saver.

    This keeps checkpoint persistence in the same SQLite-oriented style as the rest
    of the project without pulling in an extra checkpointer package.
    """

    def __init__(self, path: Path, *, output_dir: Path | None = None, serde=None) -> None:
        super().__init__(serde=serde)
        self.path = path
        self.output_dir = output_dir
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def has_checkpoint(self, thread_id: str, *, checkpoint_ns: str = "") -> bool:
        with self._connect() as connection:
            row = connection.execute(
                """
                select 1
                from langgraph_checkpoints
                where thread_id = ? and checkpoint_ns = ?
                limit 1
                """,
                (thread_id, checkpoint_ns),
            ).fetchone()
        return row is not None

    def latest_config(self, thread_id: str, *, checkpoint_ns: str = "") -> dict[str, object] | None:
        tuple_ = self.get_tuple({"configurable": {"thread_id": thread_id, "checkpoint_ns": checkpoint_ns}})
        return tuple_.config if tuple_ is not None else None

    def get_tuple(self, config) -> CheckpointTuple | None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        checkpoint_id = get_checkpoint_id(config)
        with self._connect() as connection:
            if checkpoint_id:
                row = connection.execute(
                    """
                    select *
                    from langgraph_checkpoints
                    where thread_id = ? and checkpoint_ns = ? and checkpoint_id = ?
                    """,
                    (thread_id, checkpoint_ns, checkpoint_id),
                ).fetchone()
            else:
                row = connection.execute(
                    """
                    select *
                    from langgraph_checkpoints
                    where thread_id = ? and checkpoint_ns = ?
                    order by created_at desc, checkpoint_id desc
                    limit 1
                    """,
                    (thread_id, checkpoint_ns),
                ).fetchone()
            if row is None:
                return None
            writes = connection.execute(
                """
                select task_id, idx, channel, value_type, value_blob, task_path
                from langgraph_checkpoint_writes
                where thread_id = ? and checkpoint_ns = ? and checkpoint_id = ?
                order by task_id, idx
                """,
                (thread_id, checkpoint_ns, row["checkpoint_id"]),
            ).fetchall()
        checkpoint = self.serde.loads_typed((row["checkpoint_type"], row["checkpoint_blob"]))
        metadata = self.serde.loads_typed((row["metadata_type"], row["metadata_blob"]))
        pending_writes = [
            (write["task_id"], write["channel"], self.serde.loads_typed((write["value_type"], write["value_blob"])))
            for write in writes
        ]
        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": row["checkpoint_id"],
                }
            },
            checkpoint=checkpoint,
            metadata=metadata,
            parent_config=(
                {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": row["parent_checkpoint_id"],
                    }
                }
                if row["parent_checkpoint_id"]
                else None
            ),
            pending_writes=pending_writes,
        )

    def list(self, config, *, filter: dict[str, Any] | None = None, before=None, limit: int | None = None) -> Iterator[CheckpointTuple]:
        thread_id = str(config["configurable"]["thread_id"]) if config else None
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", "")) if config else None
        before_id = get_checkpoint_id(before) if before else None
        query = """
            select *
            from langgraph_checkpoints
            where (? is null or thread_id = ?)
              and (? is null or checkpoint_ns = ?)
        """
        params: list[object] = [thread_id, thread_id, checkpoint_ns, checkpoint_ns]
        if before_id:
            query += " and checkpoint_id < ?"
            params.append(before_id)
        query += " order by created_at desc, checkpoint_id desc"
        if limit is not None:
            query += f" limit {int(limit)}"
        with self._connect() as connection:
            rows = connection.execute(query, tuple(params)).fetchall()
        for row in rows:
            tuple_ = self.get_tuple(
                {
                    "configurable": {
                        "thread_id": row["thread_id"],
                        "checkpoint_ns": row["checkpoint_ns"],
                        "checkpoint_id": row["checkpoint_id"],
                    }
                }
            )
            if tuple_ is None:
                continue
            if filter and not all(tuple_.metadata.get(key) == value for key, value in filter.items()):
                continue
            yield tuple_

    def put(self, config, checkpoint: Checkpoint, metadata: CheckpointMetadata, new_versions: ChannelVersions) -> dict[str, object]:
        del new_versions
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        checkpoint_id = str(checkpoint["id"])
        parent_checkpoint_id = config["configurable"].get("checkpoint_id")
        clean_checkpoint = _sanitize_checkpoint_payload(checkpoint)
        checkpoint_type, checkpoint_blob = self.serde.dumps_typed(clean_checkpoint)
        metadata_type, metadata_blob = self.serde.dumps_typed(get_checkpoint_metadata(config, metadata))
        with self._connect() as connection:
            connection.execute(
                """
                insert or replace into langgraph_checkpoints (
                    thread_id,
                    checkpoint_ns,
                    checkpoint_id,
                    parent_checkpoint_id,
                    checkpoint_type,
                    checkpoint_blob,
                    metadata_type,
                    metadata_blob
                )
                values (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    thread_id,
                    checkpoint_ns,
                    checkpoint_id,
                    str(parent_checkpoint_id) if parent_checkpoint_id else None,
                    checkpoint_type,
                    sqlite3.Binary(checkpoint_blob),
                    metadata_type,
                    sqlite3.Binary(metadata_blob),
                ),
            )
            connection.commit()
        self._log_checkpoint_event(
            thread_id,
            "graph_checkpoint_saved",
            checkpoint_id=checkpoint_id,
            checkpoint_ns=checkpoint_ns,
            parent_checkpoint_id=str(parent_checkpoint_id) if parent_checkpoint_id else None,
        )
        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }

    def put_writes(self, config, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str = "") -> None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        checkpoint_id = str(config["configurable"]["checkpoint_id"])
        with self._connect() as connection:
            for idx, (channel, value) in enumerate(writes):
                write_idx = WRITES_IDX_MAP.get(channel, idx)
                existing = connection.execute(
                    """
                    select 1
                    from langgraph_checkpoint_writes
                    where thread_id = ? and checkpoint_ns = ? and checkpoint_id = ? and task_id = ? and idx = ?
                    """,
                    (thread_id, checkpoint_ns, checkpoint_id, task_id, write_idx),
                ).fetchone()
                if existing is not None and write_idx < 0:
                    continue
                value_type, value_blob = self.serde.dumps_typed(value)
                connection.execute(
                    """
                    insert or replace into langgraph_checkpoint_writes (
                        thread_id,
                        checkpoint_ns,
                        checkpoint_id,
                        task_id,
                        idx,
                        channel,
                        value_type,
                        value_blob,
                        task_path
                    )
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        thread_id,
                        checkpoint_ns,
                        checkpoint_id,
                        task_id,
                        write_idx,
                        channel,
                        value_type,
                        sqlite3.Binary(value_blob),
                        task_path,
                    ),
                )
            connection.commit()

    def delete_thread(self, thread_id: str) -> None:
        with self._connect() as connection:
            connection.execute("delete from langgraph_checkpoints where thread_id = ?", (thread_id,))
            connection.execute("delete from langgraph_checkpoint_writes where thread_id = ?", (thread_id,))
            connection.commit()

    def delete_for_runs(self, run_ids: Sequence[str]) -> None:
        for run_id in run_ids:
            self.delete_thread(str(run_id))

    def copy_thread(self, source_thread_id: str, target_thread_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                insert into langgraph_checkpoints (
                    thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id,
                    checkpoint_type, checkpoint_blob, metadata_type, metadata_blob, created_at
                )
                select ?, checkpoint_ns, checkpoint_id, parent_checkpoint_id,
                       checkpoint_type, checkpoint_blob, metadata_type, metadata_blob, created_at
                from langgraph_checkpoints
                where thread_id = ?
                """,
                (target_thread_id, source_thread_id),
            )
            connection.execute(
                """
                insert into langgraph_checkpoint_writes (
                    thread_id, checkpoint_ns, checkpoint_id, task_id, idx,
                    channel, value_type, value_blob, task_path, created_at
                )
                select ?, checkpoint_ns, checkpoint_id, task_id, idx,
                       channel, value_type, value_blob, task_path, created_at
                from langgraph_checkpoint_writes
                where thread_id = ?
                """,
                (target_thread_id, source_thread_id),
            )
            connection.commit()

    def prune(self, thread_ids: Sequence[str], *, strategy: str = "keep_latest") -> None:
        for thread_id in thread_ids:
            if strategy == "delete":
                self.delete_thread(thread_id)
                continue
            tuple_ = self.get_tuple({"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}})
            if tuple_ is None:
                continue
            latest_checkpoint_id = tuple_.config["configurable"]["checkpoint_id"]
            with self._connect() as connection:
                connection.execute(
                    """
                    delete from langgraph_checkpoints
                    where thread_id = ? and checkpoint_id != ?
                    """,
                    (thread_id, latest_checkpoint_id),
                )
                connection.execute(
                    """
                    delete from langgraph_checkpoint_writes
                    where thread_id = ? and checkpoint_id != ?
                    """,
                    (thread_id, latest_checkpoint_id),
                )
                connection.commit()

    async def aget_tuple(self, config) -> CheckpointTuple | None:
        return self.get_tuple(config)

    async def alist(self, config, *, filter: dict[str, Any] | None = None, before=None, limit: int | None = None) -> AsyncIterator[CheckpointTuple]:
        for item in self.list(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(self, config, checkpoint: Checkpoint, metadata: CheckpointMetadata, new_versions: ChannelVersions) -> dict[str, object]:
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str = "") -> None:
        self.put_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        self.delete_thread(thread_id)

    async def adelete_for_runs(self, run_ids: Sequence[str]) -> None:
        self.delete_for_runs(run_ids)

    async def acopy_thread(self, source_thread_id: str, target_thread_id: str) -> None:
        self.copy_thread(source_thread_id, target_thread_id)

    async def aprune(self, thread_ids: Sequence[str], *, strategy: str = "keep_latest") -> None:
        self.prune(thread_ids, strategy=strategy)

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                create table if not exists langgraph_checkpoints (
                    thread_id text not null,
                    checkpoint_ns text not null default '',
                    checkpoint_id text not null,
                    parent_checkpoint_id text,
                    checkpoint_type text not null,
                    checkpoint_blob blob not null,
                    metadata_type text not null,
                    metadata_blob blob not null,
                    created_at text default current_timestamp,
                    primary key (thread_id, checkpoint_ns, checkpoint_id)
                );
                create table if not exists langgraph_checkpoint_writes (
                    thread_id text not null,
                    checkpoint_ns text not null default '',
                    checkpoint_id text not null,
                    task_id text not null,
                    idx integer not null,
                    channel text not null,
                    value_type text not null,
                    value_blob blob not null,
                    task_path text not null default '',
                    created_at text default current_timestamp,
                    primary key (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
                );
                create index if not exists idx_langgraph_checkpoints_thread_created
                    on langgraph_checkpoints (thread_id, checkpoint_ns, created_at);
                create index if not exists idx_langgraph_writes_thread_checkpoint
                    on langgraph_checkpoint_writes (thread_id, checkpoint_ns, checkpoint_id);
                """
            )
            connection.commit()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path))
        connection.row_factory = sqlite3.Row
        return connection

    def _log_checkpoint_event(self, thread_id: str, event: str, **payload: object) -> None:
        if self.output_dir is None:
            return
        job_dir = self.output_dir / thread_id
        if not job_dir.exists():
            return
        logger = JsonLogger(job_dir / "logs" / "job.jsonl")
        logger.log(event, job_id=thread_id, checkpoint_db=str(self.path), **payload)


def _sanitize_checkpoint_payload(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sanitize_checkpoint_payload(item) for key, item in value.items() if key not in RUNTIME_STATE_KEYS}
    if isinstance(value, list):
        return [_sanitize_checkpoint_payload(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_sanitize_checkpoint_payload(item) for item in value)
    return value
