"""Contract tests for the character-aligned OBS viewer projection."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from sqlalchemy.orm import Session, sessionmaker

from sf6viewer.infrastructure.db.engine import create_engine_for, create_session_factory
from sf6viewer.infrastructure.db.models import (
    AccountModel,
    Base,
    IngestionRunModel,
    JobModel,
    MatchModel,
    ProfileSnapshotModel,
    RawRecordModel,
    SettingsModel,
)
from sf6viewer.infrastructure.storage.app_paths import AppPaths
from sf6viewer.interfaces.api import create_read_api, viewer_projection


@pytest.fixture
def viewer_database(
    tmp_path: Path,
) -> Iterator[tuple[sessionmaker[Session], Engine]]:
    paths = AppPaths.from_root(tmp_path.resolve())
    paths.ensure_directories()
    engine = create_engine_for(paths)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    session = session_factory()
    try:
        session.add(
            AccountModel(
                id=1,
                user_code="1234567890",
                display_name="Account Player",
                main_character="RYU",
                rank_name="MASTER",
                current_mr=1500,
                current_lp=None,
                auth_state="VALID",
                created_at_ms=1,
                updated_at_ms=1,
            )
        )
        session.commit()
    finally:
        session.close()
    yield session_factory, engine
    engine.dispose()


def _add_profile(
    session: Session,
    *,
    suffix: str,
    observed_at_ms: int,
    display_name: str | None,
    character: str | None,
    rank_name: str | None,
    mr: int | None,
    lp: int | None,
) -> None:
    job_id = f"job-{suffix}"
    ingestion_id = f"ingestion-{suffix}"
    raw_id = f"raw-{suffix}"
    session.add(
        JobModel(
            id=job_id,
            type="COLLECT",
            reason="MANUAL",
            state="SUCCEEDED",
            requested_at_ms=observed_at_ms,
        )
    )
    session.flush()
    session.add(
        IngestionRunModel(
            id=ingestion_id,
            job_id=job_id,
            account_id=1,
            kind="LIVE",
            parser_version="1",
            state="COMPLETED",
            started_at_ms=observed_at_ms,
            finished_at_ms=observed_at_ms,
            raw_count=1,
            normalized_count=1,
            duplicate_count=0,
            quarantine_count=0,
        )
    )
    session.flush()
    session.add(
        RawRecordModel(
            id=raw_id,
            ingestion_id=ingestion_id,
            ordinal=0,
            record_type="PROFILE",
            payload_json=b"{}",
            payload_sha256="a" * 64,
            fetched_at_ms=observed_at_ms,
            disposition="NORMALIZED",
            disposed_at_ms=observed_at_ms,
        )
    )
    session.flush()
    session.add(
        ProfileSnapshotModel(
            id=f"profile-{suffix}",
            account_id=1,
            ingestion_id=ingestion_id,
            raw_record_id=raw_id,
            display_name=display_name,
            character=character,
            rank_name=rank_name,
            mr=mr,
            lp=lp,
            observed_at_ms=observed_at_ms,
        )
    )


def _add_match(
    session: Session,
    *,
    suffix: str,
    occurred_at_ms: int,
    character: str,
    mr: int | None,
    lp: int | None,
    result: str = "WIN",
    opponent_name: str | None = None,
    opponent_character: str = "KEN",
) -> None:
    session.add(
        MatchModel(
            id=f"match-{suffix}",
            account_id=1,
            identity_key=f"source:{suffix}",
            identity_kind="SOURCE_ID",
            content_sha256="b" * 64,
            occurred_at_ms=occurred_at_ms,
            occurred_at_source="2026-08-29T00:00:00+09:00",
            my_character=character,
            my_mr=mr,
            my_lp=lp,
            opponent_name=opponent_name or f"Opponent {suffix}",
            opponent_character=opponent_character,
            opponent_mr=1500,
            opponent_lp=None,
            result=result,
            created_at_ms=occurred_at_ms,
        )
    )


def test_last_stream_report_uses_play_time_and_refreshes_after_late_capture(
    viewer_database: tuple[sessionmaker[Session], Engine], tmp_path: Path,
) -> None:
    from sf6viewer.interfaces.runtime.session_report import SessionReport

    factory, _ = viewer_database
    report = SessionReport(tmp_path, factory)
    report.observe({"outputActive": True, "outputDuration": 300}, now=1300)
    report.observe({"outputActive": False, "outputReconnecting": True}, now=1500)
    assert report.read() == {"state": "empty", "live": True}
    report.observe({"outputActive": False}, now=2000)
    assert report.latest() == 2000
    assert report.read()["count"] == 0
    with factory() as session:
        for i, stamp in enumerate((999, 1010, 1800, 2001)):
            _add_match(session, suffix=str(i), occurred_at_ms=stamp, character="RYU",
                       mr=1500, lp=None, opponent_name="secret", result="WIN" if i < 2 else "LOSE")
        _add_profile(session, suffix="end", observed_at_ms=1900, display_name="secret",
                     character="RYU", rank_name=None, mr=1492, lp=None)
        session.commit()
    data = SessionReport(tmp_path, factory).read()
    assert (data["start"], data["end"], data["count"]) == (1000, 2000, 2)
    assert data["versus"] == [{"name": "KEN", "wins": 1, "losses": 1, "count": 2}]
    assert data["fighters"][0]["mr"] == {"start": 1500, "end": 1492, "delta": -8}
    assert "secret" not in str(data)
    with factory() as session:
        session.add(SettingsModel(id=1, match_reset_at_ms=1800))
        session.commit()
    assert report.read()["count"] == 0 and report.read()["reset"]


@pytest.mark.parametrize("duration", [5000, 120000])
def test_missed_stop_splits_streams_even_when_new_duration_is_longer(
    viewer_database: tuple[sessionmaker[Session], Engine], tmp_path: Path, duration: int,
) -> None:
    from sf6viewer.interfaces.runtime.session_report import SessionReport

    report = SessionReport(tmp_path, viewer_database[0])
    report.observe({"outputActive": True, "outputDuration": 60000}, now=1060000)
    report.observe({"outputActive": True, "outputDuration": duration}, now=4600000 + duration)
    assert report.read()["start"] == 1000000 and report.read()["live"]
    report.observe({"outputActive": False}, now=4600500 + duration)
    data = report.read()
    assert data["start"] == 4600000 and data["end"] == 4600500 + duration


def test_report_uses_latest_compatible_mr_before_next_match(
    viewer_database: tuple[sessionmaker[Session], Engine], tmp_path: Path,
) -> None:
    from sf6viewer.interfaces.runtime.session_report import SessionReport

    factory, _ = viewer_database
    report = SessionReport(tmp_path, factory)
    report.observe({"outputActive": True, "outputDuration": 0}, now=1000)
    report.observe({"outputActive": False}, now=2000)
    with factory() as db:
        for stamp in (1100, 2050):
            _add_match(db, suffix=str(stamp), occurred_at_ms=stamp, character="RYU",
                       mr=1500, lp=None, result="WIN")
        for stamp, rating in [(1500, 1501), (1600, 1508), (2100, 1516)]:
            _add_profile(db, suffix=str(stamp), observed_at_ms=stamp, display_name=None,
                         character="RYU", rank_name=None, mr=rating, lp=None)
        db.commit()
        assert report.read()["fighters"][0]["mr"]["delta"] == 8
        _add_profile(db, suffix="conflict", observed_at_ms=1600, display_name=None,
                     character="RYU", rank_name=None, mr=1504, lp=None)
        db.commit()
        assert report.read()["fighters"][0]["mr"] is None


def test_diagnostic_log_never_exports_raw_messages_or_names(
    viewer_database: tuple[sessionmaker[Session], Engine], tmp_path: Path,
) -> None:
    import json

    from sf6viewer.interfaces.runtime.obs_setup import ObsSetup
    from sf6viewer.interfaces.runtime.viewer_tools import export_diagnostics

    factory, _ = viewer_database
    with factory() as db:
        db.add(JobModel(id="secret", type="COLLECT", reason="MANUAL", state="FAILED",
                        error_code="secret", phase="secret", summary_json='{"raw":"secret"}',
                        requested_at_ms=123))
        db.commit()
        name = export_diagnostics(db, tmp_path, ObsSetup(tmp_path), {"viewer": "secret"})
    raw = (tmp_path / "diagnostics" / name).read_text()
    assert "secret" not in raw and "1234567890" not in raw
    assert json.loads(raw)["jobs"][0]["state"] == "FAILED"


def _obs_payload(session_factory: sessionmaker[Session]) -> dict[str, object]:
    with TestClient(create_read_api(session_factory)) as client:
        response = client.get("/api/v1/obs")
    assert response.status_code == 200
    return response.json()


def _client_obs_payload(client: TestClient) -> dict[str, object]:
    response = client.get("/api/v1/obs")
    assert response.status_code == 200
    return response.json()


def test_empty_viewer_response_shape_and_nullability(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database

    payload = _obs_payload(session_factory)

    assert payload["schema_version"] == "2"
    assert payload["viewer_profile"] is None
    assert payload["session"]["boundary_kind"] == "APP_START"
    assert isinstance(payload["session"]["started_at_ms"], int)
    assert payload["session"] | {"started_at_ms": 0} == {
        "started_at_ms": 0,
        "boundary_kind": "APP_START",
        "baseline_mr": None,
        "current_mr": None,
        "delta": None,
        "decisive_matches": 0,
    }
    assert payload["streak"] is None
    assert payload["matchups"] == []
    assert payload["mr_history"] == []


def test_profile_only_viewer_profile_uses_latest_tie_and_profile_values(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        _add_profile(
            session,
            suffix="a",
            observed_at_ms=100,
            display_name="Older Tie",
            character="RYU",
            rank_name="DIAMOND",
            mr=1400,
            lp=20000,
        )
        _add_profile(
            session,
            suffix="b",
            observed_at_ms=100,
            display_name="Latest Profile",
            character="GUILE",
            rank_name="MASTER",
            mr=1666,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    payload = _obs_payload(session_factory)

    assert payload["profile"] == {
        "id": "profile-b",
        "display_name": "Latest Profile",
        "character": "GUILE",
        "rank_name": "MASTER",
        "mr": 1666,
        "lp": None,
        "observed_at_ms": 100,
    }
    assert payload["viewer_profile"] == {
        "display_name": "Latest Profile",
        "character": "GUILE",
        "rank_name": "MASTER",
        "mr": 1666,
        "lp": None,
    }


def test_match_only_viewer_profile_uses_latest_match_tie_even_when_values_null(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="a",
            occurred_at_ms=200,
            character="RYU",
            mr=1700,
            lp=22000,
        )
        _add_match(
            session,
            suffix="b",
            occurred_at_ms=200,
            character="JURI",
            mr=None,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    payload = _obs_payload(session_factory)

    assert payload["latest_match"]["id"] == "match-b"
    assert payload["viewer_profile"] == {
        "display_name": None,
        "character": "JURI",
        "rank_name": None,
        "mr": None,
        "lp": None,
    }


def test_mismatched_latest_profile_and_match_character_profile_is_character_aligned(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        _add_profile(
            session,
            suffix="latest",
            observed_at_ms=300,
            display_name="Profile Name",
            character="RYU",
            rank_name="MASTER",
            mr=1900,
            lp=30000,
        )
        _add_match(
            session,
            suffix="older-juri",
            occurred_at_ms=400,
            character="JURI",
            mr=1600,
            lp=21000,
        )
        _add_match(
            session,
            suffix="latest-juri",
            occurred_at_ms=500,
            character="JURI",
            mr=None,
            lp=21500,
        )
        session.commit()
    finally:
        session.close()

    payload = _obs_payload(session_factory)

    assert payload["viewer_profile"] == {
        "display_name": "Profile Name",
        "character": "JURI",
        "rank_name": None,
        "mr": None,
        "lp": 21500,
    }


def test_session_captures_startup_baseline_and_reports_delta(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="startup",
            occurred_at_ms=900,
            character="RYU",
            mr=1500,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    app = create_read_api(session_factory, started_at_ms=1000)
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="after-start",
            occurred_at_ms=1100,
            character="RYU",
            mr=1525,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    with TestClient(app) as client:
        payload = _client_obs_payload(client)

    assert payload["session"] == {
        "started_at_ms": 1000,
        "boundary_kind": "APP_START",
        "baseline_mr": 1500,
        "current_mr": 1525,
        "delta": 25,
        "decisive_matches": 1,
    }


def test_session_absent_character_uses_oldest_of_multiple_arrivals_as_baseline(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    app = create_read_api(session_factory, started_at_ms=1000)
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="juri-newer",
            occurred_at_ms=1200,
            character="JURI",
            mr=1430,
            lp=None,
        )
        _add_match(
            session,
            suffix="juri-oldest",
            occurred_at_ms=1100,
            character="JURI",
            mr=1400,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    with TestClient(app) as client:
        payload = _client_obs_payload(client)

    assert payload["session"] == {
        "started_at_ms": 1000,
        "boundary_kind": "APP_START",
        "baseline_mr": 1400,
        "current_mr": 1430,
        "delta": 30,
        "decisive_matches": 2,
    }


def test_session_excludes_delayed_pre_start_match_from_current_and_delta(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="startup",
            occurred_at_ms=800,
            character="RYU",
            mr=1500,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    app = create_read_api(session_factory, started_at_ms=1000)
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="delayed-pre-start",
            occurred_at_ms=900,
            character="RYU",
            mr=1600,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    with TestClient(app) as client:
        payload = _client_obs_payload(client)

    assert payload["session"] == {
        "started_at_ms": 1000,
        "boundary_kind": "APP_START",
        "baseline_mr": 1500,
        "current_mr": 1500,
        "delta": 0,
        "decisive_matches": 0,
    }


def test_session_includes_delayed_post_start_match(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="startup",
            occurred_at_ms=900,
            character="RYU",
            mr=1500,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    app = create_read_api(session_factory, started_at_ms=1000)
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="delayed-post-start",
            occurred_at_ms=1100,
            character="RYU",
            mr=1530,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    with TestClient(app) as client:
        payload = _client_obs_payload(client)

    assert payload["session"] == {
        "started_at_ms": 1000,
        "boundary_kind": "APP_START",
        "baseline_mr": 1500,
        "current_mr": 1530,
        "delta": 30,
        "decisive_matches": 1,
    }


def test_session_decisive_match_count_is_unbounded_over_recent_100(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="startup",
            occurred_at_ms=900,
            character="RYU",
            mr=1500,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    app = create_read_api(session_factory, started_at_ms=1000)
    session = session_factory()
    try:
        for offset in range(101):
            _add_match(
                session,
                suffix=f"session-{offset:03d}",
                occurred_at_ms=1100 + offset,
                character="RYU",
                mr=1501 + offset,
                lp=None,
                result="WIN" if offset % 2 == 0 else "LOSE",
            )
        session.commit()
    finally:
        session.close()

    with TestClient(app) as client:
        payload = _client_obs_payload(client)

    assert payload["session"]["decisive_matches"] == 101
    assert payload["session"]["baseline_mr"] == 1500
    assert payload["session"]["current_mr"] == 1601


def test_session_in_process_reset_clears_and_reseeds_baseline(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="startup",
            occurred_at_ms=900,
            character="RYU",
            mr=1500,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    app = create_read_api(session_factory, started_at_ms=1000)
    with TestClient(app) as client:
        session = session_factory()
        try:
            _add_match(
                session,
                suffix="before-reset",
                occurred_at_ms=1100,
                character="RYU",
                mr=1520,
                lp=None,
            )
            session.commit()
        finally:
            session.close()

        assert _client_obs_payload(client)["session"]["delta"] == 20

        session = session_factory()
        try:
            session.add(SettingsModel(id=1, match_reset_at_ms=1200))
            _add_match(
                session,
                suffix="after-reset-oldest",
                occurred_at_ms=1300,
                character="RYU",
                mr=1400,
                lp=None,
            )
            _add_match(
                session,
                suffix="after-reset-newest",
                occurred_at_ms=1400,
                character="RYU",
                mr=1450,
                lp=None,
            )
            session.commit()
        finally:
            session.close()

        payload = _client_obs_payload(client)

    assert payload["session"] == {
        "started_at_ms": 1200,
        "boundary_kind": "MATCH_RESET",
        "baseline_mr": 1400,
        "current_mr": 1450,
        "delta": 50,
        "decisive_matches": 2,
    }


def test_session_startup_seed_projects_one_latest_baseline_per_character_without_entities(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="ryu-a",
            occurred_at_ms=900,
            character="RYU",
            mr=1500,
            lp=None,
        )
        _add_match(
            session,
            suffix="ryu-z",
            occurred_at_ms=900,
            character="RYU",
            mr=1550,
            lp=None,
        )
        _add_match(
            session,
            suffix="juri-old",
            occurred_at_ms=700,
            character="JURI",
            mr=1300,
            lp=None,
        )
        _add_match(
            session,
            suffix="juri-new",
            occurred_at_ms=800,
            character="JURI",
            mr=1400,
            lp=None,
        )
        session.commit()
    finally:
        session.close()

    hydrated_match_ids: list[str] = []

    def record_match_load(match: MatchModel, _context: object) -> None:
        hydrated_match_ids.append(match.id)

    event.listen(MatchModel, "load", record_match_load)
    try:
        app = create_read_api(session_factory, started_at_ms=1000)
    finally:
        event.remove(MatchModel, "load", record_match_load)

    assert hydrated_match_ids == []

    with TestClient(app) as client:
        session = session_factory()
        try:
            _add_match(
                session,
                suffix="juri-session",
                occurred_at_ms=1100,
                character="JURI",
                mr=1410,
                lp=None,
            )
            session.commit()
        finally:
            session.close()
        juri_session = _client_obs_payload(client)["session"]

        session = session_factory()
        try:
            _add_match(
                session,
                suffix="ryu-session",
                occurred_at_ms=1200,
                character="RYU",
                mr=1560,
                lp=None,
            )
            session.commit()
        finally:
            session.close()
        ryu_session = _client_obs_payload(client)["session"]

    assert juri_session["baseline_mr"] == 1400
    assert juri_session["current_mr"] == 1410
    assert ryu_session["baseline_mr"] == 1550
    assert ryu_session["current_mr"] == 1560


def test_session_baseline_stays_immutable_for_delayed_older_post_start_draw(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    app = create_read_api(session_factory, started_at_ms=1000)
    with TestClient(app) as client:
        session = session_factory()
        try:
            _add_match(
                session,
                suffix="first-observed",
                occurred_at_ms=1200,
                character="RYU",
                mr=1500,
                lp=None,
                result="WIN",
            )
            session.commit()
        finally:
            session.close()

        first_session = _client_obs_payload(client)["session"]
        assert first_session["baseline_mr"] == 1500
        assert first_session["decisive_matches"] == 1

        session = session_factory()
        try:
            _add_match(
                session,
                suffix="delayed-draw",
                occurred_at_ms=1100,
                character="RYU",
                mr=1400,
                lp=None,
                result="DRAW",
            )
            _add_match(
                session,
                suffix="latest-loss",
                occurred_at_ms=1300,
                character="RYU",
                mr=1450,
                lp=None,
                result="LOSE",
            )
            session.commit()
        finally:
            session.close()

        payload = _client_obs_payload(client)

    assert payload["session"] == {
        "started_at_ms": 1000,
        "boundary_kind": "APP_START",
        "baseline_mr": 1500,
        "current_mr": 1450,
        "delta": -50,
        "decisive_matches": 2,
    }


def test_streak_reports_winning_and_losing_runs_with_draw_termination(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    app = create_read_api(session_factory, started_at_ms=1000)

    with TestClient(app) as client:
        session = session_factory()
        try:
            _add_match(
                session,
                suffix="a-draw-before-wins",
                occurred_at_ms=200,
                character="RYU",
                mr=1500,
                lp=None,
                result="DRAW",
            )
            for offset in range(2):
                _add_match(
                    session,
                    suffix=f"z-win-{offset}",
                    occurred_at_ms=200 + offset,
                    character="RYU",
                    mr=1501 + offset,
                    lp=None,
                    result="WIN",
                )
            session.commit()
        finally:
            session.close()

        assert _client_obs_payload(client)["streak"] == {"result": "WIN", "count": 2}

        session = session_factory()
        try:
            _add_match(
                session,
                suffix="a-draw-before-losses",
                occurred_at_ms=400,
                character="RYU",
                mr=1502,
                lp=None,
                result="DRAW",
            )
            for offset in range(2):
                _add_match(
                    session,
                    suffix=f"z-loss-{offset}",
                    occurred_at_ms=400 + offset,
                    character="RYU",
                    mr=1501 - offset,
                    lp=None,
                    result="LOSE",
                )
            session.commit()
        finally:
            session.close()

        assert _client_obs_payload(client)["streak"] == {"result": "LOSE", "count": 2}


def test_streak_is_not_capped_at_recent_100_matches(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        for offset in range(105):
            _add_match(
                session,
                suffix=f"long-win-{offset:03d}",
                occurred_at_ms=100 + offset,
                character="RYU",
                mr=1500 + offset,
                lp=None,
                result="WIN",
            )
        session.commit()
    finally:
        session.close()

    assert _obs_payload(session_factory)["streak"] == {"result": "WIN", "count": 105}


def test_matchup_window_uses_newest_100_decisive_matches_without_draw_slots(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        _add_match(
            session,
            suffix="excluded-oldest-decisive",
            occurred_at_ms=100,
            character="RYU",
            mr=1400,
            lp=None,
            result="WIN",
            opponent_character="KEN",
        )
        for offset in range(100):
            _add_match(
                session,
                suffix=f"included-loss-{offset:03d}",
                occurred_at_ms=200 + offset,
                character="RYU",
                mr=1499 - offset,
                lp=None,
                result="LOSE",
                opponent_character="GUILE",
            )
        _add_match(
            session,
            suffix="newest-draw",
            occurred_at_ms=400,
            character="RYU",
            mr=1400,
            lp=None,
            result="DRAW",
            opponent_character="JP",
        )
        session.commit()
    finally:
        session.close()

    assert _obs_payload(session_factory)["matchups"] == [
        {"character": "GUILE", "wins": 0, "losses": 100, "total": 100}
    ]


def test_matchup_order_is_total_descending_then_character_ascending(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    session_factory, _ = viewer_database
    session = session_factory()
    try:
        occurred_at_ms = 100
        for character, results in (
            ("KEN", ("WIN", "WIN", "LOSE")),
            ("AKUMA", ("WIN", "LOSE", "LOSE")),
            ("JURI", ("WIN", "LOSE")),
        ):
            for index, result in enumerate(results):
                _add_match(
                    session,
                    suffix=f"{character.lower()}-{index}",
                    occurred_at_ms=occurred_at_ms,
                    character="RYU",
                    mr=1500,
                    lp=None,
                    result=result,
                    opponent_character=character,
                )
                occurred_at_ms += 1
        session.commit()
    finally:
        session.close()

    assert _obs_payload(session_factory)["matchups"] == [
        {"character": "AKUMA", "wins": 1, "losses": 2, "total": 3},
        {"character": "KEN", "wins": 2, "losses": 1, "total": 3},
        {"character": "JURI", "wins": 1, "losses": 1, "total": 2},
    ]


def test_history_projects_newest_100_non_null_points_chronologically_and_securely(
    viewer_database: tuple[sessionmaker[Session], Engine],
) -> None:
    history_builder = getattr(viewer_projection, "build_mr_history", None)
    assert callable(history_builder)

    session_factory, _ = viewer_database
    session = session_factory()
    try:
        for offset in range(102):
            _add_match(
                session,
                suffix=f"history-{offset:03d}",
                occurred_at_ms=100 + offset // 2,
                character="RYU",
                mr=1400 + offset,
                lp=None,
                result=("WIN", "LOSE", "DRAW")[offset % 3],
                opponent_name=f"Source token raw auth hash {offset}",
                opponent_character="CHUN-LI",
            )
        _add_match(
            session,
            suffix="newest-null-mr",
            occurred_at_ms=1000,
            character="RYU",
            mr=None,
            lp=None,
            result="WIN",
        )
        session.commit()
    finally:
        session.close()

    history = _obs_payload(session_factory)["mr_history"]

    assert [point["match_id"] for point in history] == [
        f"match-history-{offset:03d}" for offset in range(2, 102)
    ]
    assert all(
        list(point) == [
            "match_id",
            "occurred_at_ms",
            "mr",
            "opponent_name",
            "opponent_character",
            "result",
        ]
        for point in history
    )
    forbidden_keys = {
        "account_id",
        "auth_state",
        "content_sha256",
        "identity_key",
        "identity_kind",
        "ingestion_id",
        "occurred_at_source",
        "payload_json",
        "payload_sha256",
        "raw_record_id",
        "source_id",
        "source_reference",
    }

    def nested_keys(value: object) -> set[str]:
        keys: set[str] = set()
        if isinstance(value, dict):
            keys.update(value)
            for nested in value.values():
                keys.update(nested_keys(nested))
        elif isinstance(value, list):
            for nested in value:
                keys.update(nested_keys(nested))
        return keys

    assert forbidden_keys.isdisjoint(nested_keys(history))


@pytest.mark.parametrize(("result", "end"), [("WIN", 1678), ("LOSE", 1663)])
def test_last_game_profile_mr_and_restart(
    viewer_database: tuple[sessionmaker[Session], Engine], result: str, end: int
) -> None:
    factory, _ = viewer_database
    with TestClient(create_read_api(factory, started_at_ms=1000)) as client:
        with factory() as db:
            _add_match(db, suffix="last", occurred_at_ms=1100, character="야스민",
                       mr=1670, lp=None, result=result)
            db.commit()
        waiting = client.get("/api/v1/obs").json()
        assert waiting["latest_match"]["mr_delta_status"] == "pending"
        assert waiting["statistics"]["opponent_player"]["losses"] == int(result == "LOSE")
        with factory() as db:
            _add_profile(db, suffix="later", observed_at_ms=1200, display_name="Player",
                         character="야스민", rank_name="MASTER", mr=end, lp=None)
            db.commit()
        data = client.get("/api/v1/obs").json()
        feed = client.get("/api/v1/matches/latest").json()["items"][0]
        assert feed == data["latest_match"]
        assert feed["mr_delta_status"] == "profile" and feed["mr_delta"] == end - 1670
        assert feed["my_mr"] == data["mr_history"][-1]["mr"] == 1670
        assert data["viewer_profile"]["mr"] == data["session"]["current_mr"] == end
        assert data["session"]["delta"] == end - 1670
        assert data["statistics"] == waiting["statistics"]
    with TestClient(create_read_api(factory, started_at_ms=2000)) as client:
        session = client.get("/api/v1/obs").json()["session"]
        assert session["current_mr"] == session["baseline_mr"] == end
        assert session["delta"] == 0


@pytest.mark.parametrize(("name", "at", "rating"), [
    ("류", 1200, 1678), ("야스민", 1099, 1678), ("야스민", 1200, 1670),
    ("야스민", 1200, 1662), ("야스민", 1200, None)
])
def test_unconfirmed_profile_does_not_create_delta(
    viewer_database: tuple[sessionmaker[Session], Engine], name: str, at: int, rating: int | None
) -> None:
    factory, _ = viewer_database
    with factory() as db:
        _add_match(db, suffix="last", occurred_at_ms=1100, character="야스민",
                   mr=1670, lp=None, result="WIN")
        _add_profile(db, suffix="unverified", observed_at_ms=at, display_name="Player",
                     character=name, rank_name="MASTER", mr=rating, lp=None)
        db.commit()
    with TestClient(create_read_api(factory, started_at_ms=2000)) as client:
        data = client.get("/api/v1/obs").json()
        assert data["latest_match"]["mr_delta_status"] == "pending"
        assert data["latest_match"]["mr_delta"] is None
