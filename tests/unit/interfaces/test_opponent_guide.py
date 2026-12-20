"""Local guide controls and the frozen December patch data."""

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from sf6viewer.infrastructure.db.engine import create_engine_for, create_session_factory
from sf6viewer.infrastructure.storage.app_paths import AppPaths
from sf6viewer.interfaces.runtime.desktop import NativeLoginBridge


def test_guide_preferences_are_opt_in_and_independent(tmp_path: Path) -> None:
    paths = AppPaths.from_root(tmp_path.resolve())
    paths.ensure_directories()
    engine = create_engine_for(paths)
    bridge = NativeLoginBridge(paths, create_session_factory(engine))
    app = FastAPI()
    bridge._viewer_updates.attach(app)
    file = paths.root / "opponent-guide.json"
    defaults = {"viewer": False, "overlay": False, "unverified": False}
    try:
        assert bridge.guide_preferences() == defaults
        assert not file.exists()
        file.write_bytes(b'{"viewer":true,"overlay":true}')
        assert bridge.guide_preferences() == {**defaults, "viewer": True, "overlay": True}
        file.write_bytes(b'{"viewer":true,"overlay":true,"unverified":"true"}')
        assert not bridge.guide_preferences()["unverified"]
        with TestClient(app) as client:
            url = "/api/v1/guide-overlay"
            assert client.get(url).json() == {"enabled": False, "unverified": False}
            assert client.post(url).status_code == 405
            for viewer, overlay in ((True, False), (False, True), (True, True), (False, False)):
                assert bridge.set_guide_preferences(viewer, overlay)
                assert bridge.guide_preferences() == {
                    "viewer": viewer, "overlay": overlay, "unverified": False,
                }
                assert client.get(url).json() == {"enabled": overlay, "unverified": False}
            assert bridge.set_guide_preferences(False, True, True)
            assert bridge.guide_preferences()["unverified"]
            assert client.get(url).json() == {"enabled": True, "unverified": True}
            assert bridge.set_guide_preferences(False, False, True)
            assert client.get(url).json() == {"enabled": False, "unverified": False}
        for damaged in (b"{", b'{"viewer":"false","overlay":true}', b"null"):
            file.write_bytes(damaged)
            assert bridge.guide_preferences() == defaults
        file.unlink()
        file.mkdir()
        assert not bridge.set_guide_preferences(True, True)
        assert bridge._viewer_updates.guide_overlay == (False, True)
    finally:
        bridge.close()
        engine.dispose()


def test_local_matchup_data() -> None:
    path = Path("src/sf6viewer/interfaces/web/opponent-data.json")
    data = json.loads(path.read_bytes())
    chars = data["characters"]
    assert data["date"] == "2026-12-17"
    assert len(chars) == 32
    assert len(data["common"]["notes"]) + sum(len(c["notes"]) for c in chars.values()) == 153
    for char in chars.values():
        assert char["notes"] and char["setups"] and char["summary"]
        assert 1 <= len(char["broadcast"]) <= 3
        assert all(line.strip() for line in char["broadcast"])
        assert all(len(row) == 5 for row in char["setups"])
        assert len({row[0] for row in char["frames"][:12]}) == 12
    assert chars["류"]["frames"][2][5] == -3
    assert chars["릴리"]["frames"][7][2:6:3] == [7, -2]
    assert chars["장기에프"]["frames"][-1][2] == 8
    assert "+38F" in chars["야스민"]["setups"][0][0]
    assert "헛침" in chars["야스민"]["setups"][0][3]
    assert "+37F" in chars["야스민"]["setups"][1][0]


def test_match_cues_hide_cards_without_changing_preferences() -> None:
    from sf6viewer.interfaces.runtime.updates import ViewerUpdates

    updates = ViewerUpdates()
    app = FastAPI()
    updates.attach(app)
    url = "/api/v1/guide-overlay"
    with TestClient(app) as client:
        updates.observe_bout("begin", 10000)
        assert updates.revision == 1
        updates.guide_overlay = (True, True)
        assert client.get(url).json() == {"enabled": False, "unverified": False}
        for cue, when in (("result", 20000), ("rematch", 24000), ("finish", 31000)):
            before = updates.revision
            updates.observe_bout(cue, when)
            updates.observe_bout(cue, when)
            assert updates.revision == before + 1
            assert updates.guide_overlay == (True, True)
            assert not client.get(url).json()["enabled"]
            if cue == "result":
                updates.match_committed(8000, "stale")
                assert not client.get(url).json()["enabled"]
                updates.match_committed(19000, "first")
                assert client.get(url).json()["matchId"] == "first"
            if cue == "rematch":
                updates.match_committed(21000, "late-first")
        updates.match_committed(30000, "second")
        updates.match_committed(29000, "backfill")
        assert client.get(url).json() == {"enabled": True, "unverified": True, "matchId": "second"}
        updates.observe_bout("begin", 40000)
        updates.match_committed(41000, "early")
        assert not client.get(url).json()["enabled"]
        updates.observe_bout("result", 42000)
        assert client.get(url).json()["matchId"] == "early"
        updates.observe_bout("offline", 43000)
        assert client.get(url).json() == {"enabled": True, "unverified": True}
        updates.observe_bout("result", 50000)
        assert not client.get(url).json()["enabled"]
        updates.match_committed(50000, "result-only")
        assert client.get(url).json()["matchId"] == "result-only"


def test_broadcast_quick_guide_matches_viewer_frames() -> None:
    web = Path("src/sf6viewer/interfaces/web")
    local = json.loads((web / "matchup-data.json").read_bytes())
    broadcast = json.loads((web / "opponent-data.json").read_bytes())["characters"]
    for name, char in local.items():
        pressure, punish, _ = (char["moves"][i] for i in char["focus"])
        quick = broadcast[name]["quickGuide"]
        assert quick[:4] == [pressure[1], pressure[6], punish[1], punish[6]]
        assert quick[4].strip()
