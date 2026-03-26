from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from app.db import SCHEMA_VERSION
from app.models import Candidate, CropEvidence, CropRecord, EngineRun
from app.utils.files import ensure_dir, write_json


class Persistence:
    def __init__(self, connection: sqlite3.Connection, job_dir: Path) -> None:
        self._connection = connection
        self.job_dir = job_dir
        self.crops_dir = ensure_dir(job_dir / "crops")
        self.artifacts_dir = ensure_dir(job_dir / "artifacts")
        self.evidence_dir = ensure_dir(job_dir / "evidence")
        self.review_packets_dir = ensure_dir(job_dir / "review_packets")
        self.logs_dir = ensure_dir(job_dir / "logs")

    def write_result(self, payload: dict[str, object]) -> Path:
        path = self.job_dir / "final_result.json"
        write_json(path, payload)
        return path

    def save_job(
        self,
        *,
        job_id: str,
        source_image: str,
        status: str,
        failed_at: str | None = None,
        completed_at: str | None = None,
    ) -> None:
        self._execute(
            """
            insert into jobs (job_id, source_image, output_dir, status, failed_at, completed_at, schema_version)
            values (?, ?, ?, ?, ?, ?, ?)
            on conflict(job_id) do update set
                source_image=excluded.source_image,
                output_dir=excluded.output_dir,
                status=excluded.status,
                failed_at=excluded.failed_at,
                completed_at=excluded.completed_at,
                schema_version=excluded.schema_version,
                updated_at=current_timestamp
            """,
            (job_id, source_image, str(self.job_dir), status, failed_at, completed_at, SCHEMA_VERSION),
        )
        self._commit()

    def finalize_job_success(
        self,
        *,
        job_id: str,
        source_image: str,
        final_result_path: Path,
        browser_validation_summary_path: Path | None,
    ) -> dict[str, object]:
        existing_completed_at = self._existing_completed_at(job_id)
        completed_at = existing_completed_at or self._utcnow_iso()
        self.save_job(
            job_id=job_id,
            source_image=source_image,
            status="completed",
            failed_at=None,
            completed_at=completed_at,
        )
        summary = {
            "job_id": job_id,
            "source_image": source_image,
            "completed_at": completed_at,
            "final_result_path": str(final_result_path),
            "browser_validation_summary_path": str(browser_validation_summary_path) if browser_validation_summary_path else None,
        }
        self.save_artifact(
            job_id=job_id,
            crop_id=None,
            engine="runtime",
            kind="final_result_json",
            path=final_result_path,
            payload={"completed_at": completed_at},
            replace_existing=True,
        )
        if browser_validation_summary_path is not None:
            self.save_artifact(
                job_id=job_id,
                crop_id=None,
                engine="runtime",
                kind="browser_validation_summary_json",
                path=browser_validation_summary_path,
                payload={"completed_at": completed_at},
                replace_existing=True,
            )
        return summary

    def finalize_job_failure(
        self,
        *,
        job_id: str,
        source_image: str,
        mode: str,
        stage: str,
        error: BaseException,
        traceback_text: str,
        last_state_summary_path: Path | None,
        browser_validation_summary_path: Path | None = None,
    ) -> dict[str, object]:
        existing_failed_at = self._existing_failed_at(job_id)
        failed_at = existing_failed_at or self._utcnow_iso()
        self.save_job(
            job_id=job_id,
            source_image=source_image,
            status="failed",
            failed_at=failed_at,
            completed_at=None,
        )

        failure_dir = ensure_dir(self.artifacts_dir / "runtime" / "failures")
        traceback_path = failure_dir / "traceback.txt"
        traceback_path.write_text(traceback_text, encoding="utf-8")
        self.save_artifact(
            job_id=job_id,
            crop_id=None,
            engine="runtime",
            kind="failure_traceback_txt",
            path=traceback_path,
            payload={"mode": mode, "stage": stage, "error_type": type(error).__name__},
            replace_existing=True,
        )

        summary = {
            "job_id": job_id,
            "source_image": source_image,
            "mode": mode,
            "stage": stage,
            "failed_at": failed_at,
            "error_type": type(error).__name__,
            "error_message": str(error),
            "traceback_path": str(traceback_path),
            "last_known_state_summary_path": str(last_state_summary_path) if last_state_summary_path is not None else None,
            "browser_validation_summary_path": str(browser_validation_summary_path) if browser_validation_summary_path is not None else None,
            "recorded_at": self._utcnow_iso(),
        }
        path = self.job_dir / "failure_summary.json"
        write_json(path, summary)
        self.save_artifact(
            job_id=job_id,
            crop_id=None,
            engine="runtime",
            kind="failure_summary_json",
            path=path,
            payload={"mode": mode, "stage": stage, "error_type": type(error).__name__},
            replace_existing=True,
        )
        if browser_validation_summary_path is not None:
            self.save_artifact(
                job_id=job_id,
                crop_id=None,
                engine="runtime",
                kind="browser_validation_summary_json",
                path=browser_validation_summary_path,
                payload={"mode": mode, "stage": stage, "error_type": type(error).__name__},
                replace_existing=True,
            )
        return summary

    def save_crop(self, *, job_id: str, crop: CropRecord) -> None:
        record = crop.storage_dict()
        self._execute(
            """
            insert into crop_records (job_id, crop_id, image_path, width, height, phash, source, payload)
            values (?, ?, ?, ?, ?, ?, ?, ?)
            on conflict(job_id, crop_id) do update set
                image_path=excluded.image_path,
                width=excluded.width,
                height=excluded.height,
                phash=excluded.phash,
                source=excluded.source,
                payload=excluded.payload
            """,
            (
                job_id,
                crop.crop_id,
                str(record["image_path"]),
                int(record["width"]),
                int(record["height"]),
                str(record["phash"]),
                str(record["source"]),
                json.dumps(record["payload"]),
            ),
        )
        self._commit()

    def save_engine_run(self, run: EngineRun) -> None:
        self._execute(
            "insert into engine_runs (job_id, crop_id, engine, status, payload) values (?, ?, ?, ?, ?)",
            (run.job_id, run.crop_id, run.engine, run.status, json.dumps(run.as_dict())),
        )
        self._commit()

    def save_candidate(self, *, job_id: str, candidate: Candidate) -> None:
        record = candidate.storage_dict()
        self._execute(
            """
            insert into candidates (
                job_id,
                crop_id,
                engine,
                source,
                query,
                title,
                url,
                image_url,
                price,
                brand,
                model,
                raw_confidence,
                normalized_score,
                payload
            )
            values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                candidate.crop_id,
                candidate.engine,
                record["source"],
                record["query"],
                record["title"],
                record["url"],
                record["image_url"],
                record["price"],
                record["brand"],
                record["model"],
                float(record["raw_confidence"]),
                float(record["normalized_score"]),
                json.dumps(record["payload"]),
            ),
        )
        self._commit()

    def save_artifact(
        self,
        *,
        job_id: str,
        crop_id: str | None,
        engine: str | None,
        kind: str,
        path: Path,
        payload: dict[str, object],
        replace_existing: bool = False,
    ) -> None:
        absolute_path, relative_path = self._artifact_storage_paths(path)
        if replace_existing:
            self._execute(
                "delete from artifacts where job_id = ? and kind = ? and path = ?",
                (job_id, kind, absolute_path),
            )
        self._execute(
            """
            insert into artifacts (job_id, crop_id, engine, kind, path, relative_path, payload)
            values (?, ?, ?, ?, ?, ?, ?)
            """,
            (job_id, crop_id, engine, kind, absolute_path, relative_path, json.dumps(payload)),
        )
        self._commit()

    def save_evidence(self, crop_evidence: CropEvidence) -> None:
        evidence_path = self.evidence_dir / f"{crop_evidence.crop_id}.json"
        write_json(evidence_path, crop_evidence.as_dict())
        self.save_artifact(
            job_id=self.job_dir.name,
            crop_id=crop_evidence.crop_id,
            engine="evidence",
            kind="evidence_json",
            path=evidence_path,
            payload={"crop_id": crop_evidence.crop_id},
        )

    def _artifact_storage_paths(self, path: Path) -> tuple[str, str | None]:
        absolute_path = str(path.resolve())
        try:
            relative_path = str(path.resolve().relative_to(self.job_dir.resolve()))
        except ValueError:
            relative_path = None
        return absolute_path, relative_path

    def _existing_failed_at(self, job_id: str) -> str | None:
        row = self._fetchone("select failed_at from jobs where job_id = ?", (job_id,))
        if row is None:
            return None
        value = row[0]
        return str(value) if value else None

    def _existing_completed_at(self, job_id: str) -> str | None:
        row = self._fetchone("select completed_at from jobs where job_id = ?", (job_id,))
        if row is None:
            return None
        value = row[0]
        return str(value) if value else None

    def _execute(self, sql: str, parameters: tuple[object, ...]) -> sqlite3.Cursor:
        return self._connection.execute(sql, parameters)

    def _fetchone(self, sql: str, parameters: tuple[object, ...]) -> sqlite3.Row | None:
        return self._connection.execute(sql, parameters).fetchone()

    def _commit(self) -> None:
        self._connection.commit()

    def _utcnow_iso(self) -> str:
        return datetime.now(UTC).isoformat()
