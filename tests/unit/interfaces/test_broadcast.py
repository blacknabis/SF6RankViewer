"""Never contact or change a live OBS instance from these tests."""

import json
from pathlib import Path

import pytest

from sf6viewer.interfaces.runtime import broadcast as b


class FakeOBS:
    collection = "SF6"
    profile = "test"
    studio = False
    scene = b.SCENES["rank"]
    closed = False
    failed = False
    count = 1234

    def __init__(self) -> None:
        self.commands: list[str] = []

    def request(self, kind: str, **params: str) -> b.Data:
        if self.failed:
            raise RuntimeError("private error")
        if kind == "SetCurrentProgramScene":
            self.scene = params["sceneName"]
            self.commands.append(self.scene)
            return {}
        responses: dict[str, b.Data] = {
            "GetSceneCollectionList": {"currentSceneCollectionName": self.collection},
            "GetProfileList": {"currentProfileName": self.profile},
            "GetStudioModeEnabled": {"studioModeEnabled": self.studio},
            "GetCurrentProgramScene": {"currentProgramSceneName": self.scene},
            "GetStats": {"activeFps": 59.999},
            "GetOutputList": {
                "outputs": [
                    {"outputName": o, "outputActive": k != "vertical"} for k, o in b.OUTPUTS.items()
                ]
            },
            "GetOutputStatus": {
                "outputActive": True,
                "outputBytes": self.count,
                "outputSkippedFrames": 1,
                "outputDuration": 30000,
                "outputReconnecting": False,
                "outputCongestion": 0.0,
                "secret": "private setting",
            },
        }
        return responses[kind]

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def obs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeOBS:
    (tmp_path / "scope.json").write_text('{"profile":"test"}')
    (tmp_path / "scenes.log").write_text(
        "2026-12-19 20:45:56,002 INFO Switch to SF6 ② 게임 전체화면 (match)\n", encoding="utf8"
    )
    fake = FakeOBS()
    monkeypatch.setattr(b, "_Link", lambda: fake)
    monkeypatch.setattr(b, "_helper", lambda: tmp_path)
    return fake


def test_status_is_read_only_and_projects_public_fields(
    obs: FakeOBS, monkeypatch: pytest.MonkeyPatch
) -> None:
    monitor = b.Broadcast()
    now = iter([1.0, 1.0, 3.0, 3.0])
    monkeypatch.setattr(b, "monotonic", lambda: next(now))
    first = monitor.poll()
    assert first["outputs"]["cz"]["rate"] is None
    assert first["outputs"]["vertical"] == {"active": False}
    assert first["auto"] == {"running": False, "at": "20:45:56", "reason": "match"}
    assert "private" not in json.dumps(first)
    obs.count += 2_000_000
    assert monitor.poll()["outputs"]["yt"]["rate"] == 8
    obs.failed = True
    assert monitor.poll() == {"state": "offline"}
    assert obs.closed and obs.commands == []


def test_switch_is_limited_to_two_scenes_and_expected_state(obs: FakeOBS) -> None:
    app = b.Broadcast()
    assert app.poll("game", "rank")["action"] == "changed"
    assert app.poll("rank", "game")["scene"] == "rank"
    assert obs.commands == [b.SCENES["game"], b.SCENES["rank"]]
    obs.commands.clear()
    for target, expected in [
        ("other", "rank"),
        ("game", "game"),
        ("rank", "rank"),
        ("game", "other"),
    ]:
        assert app.poll(target, expected)["action"] == "blocked"
    obs.studio = True
    assert app.poll("game", "rank")["action"] == "blocked"
    obs.studio = False
    obs.scene = "Private"
    assert app.poll("game", "rank")["action"] == "blocked"
    obs.scene = b.SCENES["rank"]
    obs.profile = "different"
    assert app.poll("game", "rank")["state"] == "profile"
    obs.collection = "other"
    assert app.poll("game", "rank")["state"] == "collection"
    assert not obs.commands
    app.close()
    assert obs.closed
