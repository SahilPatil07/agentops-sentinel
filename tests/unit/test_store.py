import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agentic_worker.domain.errors import WorkerError
from agentic_worker.domain.models import IncidentCreate, RunStatus, TraceEvent
from agentic_worker.persistence.store import Base, Revision, RunRow, Store


def test_session_upgrade_restart_rotation_and_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = str(tmp_path / "login.db")
    store = Store(path)
    store.initialize()
    with Session(store.engine) as db, db.begin():
        db.query(Revision).filter_by(version=2).delete()
        Base.metadata.tables["workspace_sessions"].drop(db.connection())
    store.migrate()
    monkeypatch.setattr("agentic_worker.persistence.store.time", lambda: 1000)
    store.save_login("", "first", "hf:1", "alice")
    store.close()
    store = Store(path)
    try:
        store.initialize()
        assert store.login_identity("first") == ("hf:1", "alice")
        store.save_login("first", "second", "hf:1", "alice")
        assert store.login_identity("first") is None
        assert store.active_logins() == 1
        store.revoke("second")
        assert store.login_identity("second") is None
        store.save_login("", "third", "hf:1", "alice")
        monkeypatch.setattr("agentic_worker.persistence.store.time", lambda: 4600)
        assert store.login_identity("third") is None
        assert store.active_logins() == 0
        with Session(store.engine) as db, db.begin():
            db.add(Revision(version=99))
        with pytest.raises(RuntimeError, match="revision"):
            store.migrate()
    finally:
        store.close()


def test_interrupted_run_and_trace_survive_restart(tmp_path: Path) -> None:
    path = str(tmp_path / "runs.sqlite3")
    store = Store(path)
    store.initialize()
    incident = store.create_incident(
        IncidentCreate(
            title="Failure",
            description="Upload failed",
            service="document-ingestion",
            severity="high",
        )
    )
    run = store.create_run(incident.incident_id, 8)
    with Session(store.engine) as session, session.begin():
        row = session.get(RunRow, run.run_id)
        assert row is not None
        legacy_payload = json.loads(row.payload)
        legacy_payload.pop("demo_scenario")
        row.payload = json.dumps(legacy_payload)
    store.append_trace(
        TraceEvent(
            run_id=run.run_id,
            sequence=1,
            timestamp=datetime.now(UTC),
            stage="run",
            event="run_started",
        )
    )
    store.close()
    restarted = Store(path)
    try:
        restarted.initialize()
        recovered = restarted.get_run(run.run_id)
        assert recovered.status == RunStatus.FAILED
        assert recovered.error_code == "interrupted"
        assert recovered.demo_scenario is None
        assert recovered.finished_at is not None
        assert [event.sequence for event in restarted.get_trace(run.run_id)] == [1, 2]
        assert restarted.get_trace(run.run_id)[-1].error_code == "interrupted"
        with pytest.raises(WorkerError):
            restarted.get_report(run.run_id)
        restarted.initialize()
        assert len(restarted.get_trace(run.run_id)) == 2
    finally:
        restarted.close()


def test_database_rejects_orphaned_runs() -> None:
    store = Store(":memory:")
    try:
        store.initialize()
        with pytest.raises(IntegrityError), Session(store.engine) as session, session.begin():
            session.add(
                RunRow(
                    run_id="run_orphan", incident_id="inc_missing", status="running", payload="{}"
                )
            )
    finally:
        store.close()
