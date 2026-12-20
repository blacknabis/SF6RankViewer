"""No OBS process, real account, stream keys or external network required."""

import hashlib
import json
from collections import deque
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest

from sf6viewer.interfaces.runtime import automation, broadcast, match_hud, obs_setup, simulcast
from sf6viewer.interfaces.runtime.collection_clock import BroadcastCue, CollectionClock

type Row = dict[str, Any]


def event(state: str = "STARTED", kind: str = "StreamStateChanged") -> Row:
    return {
        "eventType": kind,
        "eventData": {
            "outputState": "OBS_WEBSOCKET_OUTPUT_" + state,
            "outputActive": state == "STARTED",
        },
    }


class Fake:
    def __init__(self) -> None:
        self.events: deque[Row] = deque()
        self.calls: list[str] = []
        self.yt = self.vert = self.reconnecting = self.studio = False
        self.main = True
        self.scene = match_hud.RANK
        self.collection = "SF6"
        self.profile = "sf6-test"
        self.server = "rtmp://example.invalid/live"
        self.fail_vertical = False

    def request(self, kind: str, **p: Any) -> Row:
        if kind == "CallVendorRequest":
            op = p["requestType"]
            if op == "get_outputs":
                return {
                    "responseData": {
                        "success": True,
                        "outputs": [
                            {"name": "YouTube", "vertical": False},
                            {"name": "YouTube Vertical", "vertical": True},
                        ],
                    }
                }
            if op == "status":
                if self.fail_vertical:
                    raise ValueError()
                return {"responseData": {"success": True, "streaming": self.vert}}
            if op.endswith("_output"):
                assert p["vendorName"] == simulcast.HORIZONTAL
                assert p["requestData"] == {"name": "YouTube"}
                self.yt = op == "start_output"
            else:
                assert op in ("start_streaming", "stop_streaming")
                assert p["vendorName"] == simulcast.VERTICAL
                assert p["requestData"] == {"width": 1080, "height": 1920}
                self.vert = op == "start_streaming"
            self.calls.append(op)
            return {"responseData": {"success": True}}
        if kind == "SetCurrentProgramScene":
            self.scene = p["sceneName"]
            self.calls.append(self.scene)
            return {}
        responses: dict[str, Row] = {
            "GetStreamStatus": {"outputActive": self.main, "outputReconnecting": self.reconnecting},
            "GetOutputList": {
                "outputs": [{"outputName": broadcast.OUTPUTS["yt"], "outputActive": self.yt}]
            },
            "GetProfileList": {"currentProfileName": self.profile},
            "GetSceneCollectionList": {"currentSceneCollectionName": self.collection},
            "GetStudioModeEnabled": {"studioModeEnabled": self.studio},
            "GetCurrentProgramScene": {"currentProgramSceneName": self.scene},
            "GetStreamServiceSettings": {
                "streamServiceType": "rtmp_custom",
                "streamServiceSettings": {"server": self.server},
            },
        }
        return responses[kind]

    @property
    def link(self) -> broadcast._Link:
        return cast(broadcast._Link, self)


@pytest.fixture
def pair(tmp_path: Path) -> simulcast.Pairing:
    scope = {
        "collection": "SF6",
        "profile": "sf6-test",
        "host_sha256": hashlib.sha256(b"example.invalid").hexdigest(),
    }
    h = {"name": "YouTube", "stream_server": simulcast.YOUTUBE_SERVER, "stream_key": "dummy-h"}
    v = {**h, "name": "YouTube Vertical", "stream_key": "dummy-v", "enabled": True}
    for name, data in {
        "aitum-multistream": {"profiles": [{"name": scope["profile"], "outputs": [h]}]},
        "vertical-canvas": {
            "canvas": [
                {
                    "width": 1080,
                    "height": 1920,
                    "streaming_match_main": False,
                    "stream_outputs": [v],
                }
            ]
        },
    }.items():
        d = tmp_path / name
        d.mkdir()
        (d / "config.json").write_text(json.dumps(data), encoding="utf8")
    return simulcast.Pairing(tmp_path, tmp_path, scope)


def test_follow_one_new_stream_and_release_both(pair: simulcast.Pairing) -> None:
    obs = Fake()
    obs.main = False
    pair.attach(obs.link)
    obs.main = True
    pair.event(obs.link, event(), 1)
    assert obs.calls == ["start_output"]
    pair.tick(obs.link, True, 2)
    pair.event(obs.link, event(), 3)
    pair.event(obs.link, event("RECONNECTED"), 4)
    pair.tick(obs.link, True, 5)
    assert obs.calls == ["start_output", "start_streaming"]
    pair.event(obs.link, event("STOPPING"), 6)
    pair.tick(obs.link, False, 6)
    pair.tick(obs.link, False, 7)
    assert obs.calls == ["start_output", "start_streaming", "stop_streaming", "stop_output"]
    assert not pair.owned


@pytest.mark.parametrize(
    "case",
    [
        "attach",
        "record",
        "inactive",
        "race",
        "profile",
        "host",
        "collection",
        "reconnecting",
        "disabled",
        "reconnect",
    ],
)
def test_no_start_without_authorized_edge(pair: simulcast.Pairing, case: str) -> None:
    obs = Fake()
    if case == "attach":
        pair.attach(obs.link)
    if case == "record":
        pair.event(obs.link, event(kind="RecordStateChanged"), 0)
    if case == "inactive":
        obs.main = False
    if case == "race":
        obs.events.append(event("STOPPING"))
    if case == "profile":
        obs.profile = "Other"
    if case == "host":
        obs.server = "rtmps://other.invalid/live"
    if case == "collection":
        obs.collection = "Other"
    if case == "reconnecting":
        obs.reconnecting = True
    if case == "disabled":
        (pair.root / "disabled").touch()
    if case == "reconnect":
        pair.event(obs.link, event("RECONNECTED"), 1)
    if case not in ("record", "reconnect"):
        pair.event(obs.link, event(), 2)
    pair.tick(obs.link, obs.main, 3)
    assert not obs.calls


def test_never_take_over_independent_outputs(pair: simulcast.Pairing) -> None:
    obs = Fake()
    obs.yt = obs.vert = True
    pair.event(obs.link, event(), 0)
    pair.tick(obs.link, True, 1)
    pair.tick(obs.link, False, 6)
    assert not obs.calls and obs.yt and obs.vert


@pytest.mark.parametrize("case", ["samekey", "disabled", "timeout", "wrongsize"])
def test_vertical_constraints(pair: simulcast.Pairing, case: str) -> None:
    obs = Fake()
    path = pair.plugins / "vertical-canvas/config.json"
    cfg = json.loads(path.read_text())
    if case == "samekey":
        cfg["canvas"][0]["stream_outputs"][0]["stream_key"] = "dummy-h"
    if case == "wrongsize":
        cfg["canvas"][0]["height"] = 1280
    if case == "disabled":
        (pair.root / "vertical.disabled").touch()
    path.write_text(json.dumps(cfg))
    pair.event(obs.link, event(), 1)
    pair.tick(obs.link, True, 27 if case == "timeout" else 2)
    assert obs.calls == ["start_output"]


@pytest.mark.parametrize("rejected", ["start_output", "start_streaming"])
def test_rejected_start_never_claims_a_manual_stream(
    pair: simulcast.Pairing, rejected: str,
) -> None:
    class Reject(Fake):
        def request(self, kind: str, **p: Any) -> Row:
            if kind == "CallVendorRequest" and p.get("requestType") == rejected:
                return {"responseData": {"success": False}}
            return super().request(kind, **p)

    obs = Reject()
    obs.main = False
    pair.attach(obs.link)
    obs.main = True
    with pytest.raises(ValueError, match="Output request failed"):
        pair.event(obs.link, event(), 1)
        pair.tick(obs.link, True, 2)
    vertical = rejected == "start_streaming"
    assert ("vertical" if vertical else "yt") not in pair.owned
    if vertical:
        obs.vert = True
    else:
        obs.yt = True
    pair.attach(obs.link)
    pair.tick(obs.link, True, 4)
    obs.main = False
    pair.tick(obs.link, False, 5)
    assert obs.vert if vertical else obs.yt
    assert obs.calls == (["start_output", "stop_output"] if vertical else [])


@pytest.mark.parametrize("elapsed", [None, 2, 49])
def test_new_socket_only_stops_outputs_continuous_across_gap(
    pair: simulcast.Pairing, monkeypatch: pytest.MonkeyPatch, elapsed: int | None,
) -> None:
    old = Fake()
    pair.event(old.link, event(), 1)
    pair.tick(old.link, True, 2)
    pair.tick(old.link, True, 30)
    monkeypatch.setattr(simulcast, "monotonic", lambda: 51)

    class Reconnected(Fake):
        def request(self, kind: str, **p: Any) -> Row:
            if kind == "GetOutputStatus":
                if elapsed is None:
                    raise ValueError("duration unavailable")
                return {"outputActive": True, "outputDuration": elapsed * 1000}
            return super().request(kind, **p)

    new = Reconnected()
    new.main = False
    new.yt = new.vert = True
    pair.attach(new.link)
    pair.tick(new.link, False, 51)
    if elapsed == 49:
        assert new.calls == ["stop_streaming", "stop_output"]
        assert not pair.unverified
    else:
        assert new.yt and new.vert and not new.calls
        assert pair.unverified == {"vertical", "yt"} and not pair.owned


def test_horizontal_manual_stop_and_no_automatic_restart(pair: simulcast.Pairing) -> None:
    obs = Fake()
    pair.event(obs.link, event(), 1)
    pair.tick(obs.link, True, 2)
    pair.tick(obs.link, True, 3)
    obs.yt = False
    pair.tick(obs.link, True, 4)
    pair.tick(obs.link, True, 5)
    pair.event(obs.link, event(), 6)
    assert obs.calls == ["start_output", "start_streaming", "stop_streaming"]


def test_late_stop_with_missing_canvas(pair: simulcast.Pairing) -> None:
    obs = Fake()
    pair.event(obs.link, event(), 1)
    pair.tick(obs.link, True, 2)
    obs.fail_vertical = True
    pair.tick(obs.link, False, 4)
    assert not obs.yt


def test_clock_rechecks_and_resume() -> None:
    c = CollectionClock(30, 0)
    c.complete(1, True, False)
    assert c.due == 31
    c.signal(BroadcastCue("live", 50), True)
    assert c.due == 50
    c.complete(51, True, False)
    assert c.due == 171
    c.signal(BroadcastCue("begin", 61), True)
    assert c.due == 171
    c.signal(BroadcastCue("rematch", 100), True)
    assert c.due == 100
    c.complete(100, True, False)
    assert c.due == 105
    c.complete(106, True, False)
    assert c.due == 115
    c.complete(116, True, False)
    assert c.due == 130
    c.complete(131, True, False)
    assert c.due == 251
    c.signal(BroadcastCue("finish", 180), True)
    c.complete(186, True, True)
    assert c.due == 306 and not c.rechecks
    c.signal(BroadcastCue("offline", 198), True)
    assert c.due == 216 and not c.live


def test_no_burst_on_errors_or_opt_out() -> None:
    c = CollectionClock(30, 0)
    c.signal(BroadcastCue("live", 0), True)
    c.signal(BroadcastCue("finish", 100), True)
    c.complete(106, False, False)
    assert c.due == 136 and not c.rechecks
    c.signal(BroadcastCue("rematch", 107), False)
    assert c.due == 136 and not c.rechecks
    c.signal(BroadcastCue("begin", 155), True)
    assert c.due <= 155
    c.signal(BroadcastCue("offline", 200), True)
    c.complete(201, True, False)
    assert c.due == 231


def test_hud_and_score_markers() -> None:
    p = np.zeros((52, 640, 3), dtype=np.int16)
    for x in (82, 382):
        p[18:33, x : x + 176] = 240
    p[15:43, 305:335] = (190, 80, 220)
    assert match_hud.classify(p) == "match" and not match_hud.has_round(p)
    for x in (272, 368):
        won = p.copy()
        won[12:15, x - 2 : x + 2] = (190, 80, 220)
        assert match_hud.has_round(won)
    for x in (306, 325):
        p[19, x : x + 9, 1] = 225
        p[36, x : x + 9, 1] = 215
    assert match_hud.classify(p) == "training"
    assert match_hud.classify(None) == "absent"


def test_counter_digits_and_occlusion() -> None:
    p = np.zeros((52, 640, 3), dtype=np.int16)
    assert match_hud.series(p) is None
    for x in (216, 422):
        p[6:14, x - 8 : x + 9] = 245
        p[6:14, x - 1 : x + 2] = 33
    assert match_hud.series(p) == 0
    for i, x in enumerate((422, 216), start=1):
        p[6:14, x - 1 : x + 2] = 245
        p[6:14, x] = 60
        assert match_hud.series(p) == i
    # A one on the 860px OBS capture covers two pixels after resizing.
    p[6:14, 422:424] = 105
    assert match_hud.series(p) == 2
    p[6:14, 216 - 8 : 216 + 9] = 245
    assert match_hud.series(p) is None
    p[12:15, 270:274] = (50, 190, 120)
    assert match_hud.has_round(p)


def test_only_stable_score_increase_is_a_rematch() -> None:
    b = match_hud.Bout()
    scores = [0] * 45 + [1] * 2 + [None] * 6 + [0] * 4 + [1] * 60 + [2] * 5
    cues = [
        b.update(match_hud.FULL, "match", 10 < i < 42, i * 0.4, score)
        for i, score in enumerate(scores)
    ]
    assert [(i, c) for i, c in enumerate(cues) if c] == [
        (0, "begin"),
        (59, "rematch"),
        (119, "rematch"),
    ]
    assert b.update(match_hud.RANK, "training", False, 55) == "finish"
    assert b.update(match_hud.RANK, "training", False, 56) is None


def test_scene_worker_and_rematch_without_leaving_fullscreen(
    pair: simulcast.Pairing, monkeypatch: pytest.MonkeyPatch
) -> None:
    obs = Fake()
    cues: list[BroadcastCue] = []
    monkeypatch.setattr(automation, "_helper", lambda: pair.root)
    worker = automation.Automation(cues.append)
    worker.scope = pair.scope
    worker.inspect_scene(obs.link, False, 0)
    obs.studio = True
    worker.inspect_scene(obs.link, True, 1)
    obs.studio = False
    obs.scene = "manual"
    worker.inspect_scene(obs.link, True, 2)
    assert not cues
    obs.scene = match_hud.RANK
    frames = [("training", False)] * 3 + [("match", False)] * 20 + [("absent", False)] * 3
    frames += [("match", True)] * 20 + [("match", False)] * 2 + [("match", True)] * 3
    frames += [("absent", False)] * 4 + [("match", False)] * 8 + [("training", False)] * 3
    for i, frame in enumerate(frames):
        monkeypatch.setattr(automation, "sample", lambda _, frame=frame: (*frame, None))
        worker.inspect_scene(obs.link, True, 3 + i * 0.5)
    monkeypatch.undo()
    worker.inspect_scene(obs.link, False, 60)
    assert obs.calls == [match_hud.FULL, match_hud.RANK]
    assert [e.kind for e in cues] == ["live", "begin", "rematch", "finish", "offline"]


def test_manual_override_and_grace() -> None:
    switch = match_hud.Switch()
    assert not switch.choose("match", 1, match_hud.RANK)
    assert switch.choose("match", 1.5, match_hud.RANK) == match_hud.FULL
    assert not switch.choose("match", 2, match_hud.RANK)
    assert not switch.choose("match", 3, match_hud.RANK)
    switch.reset()
    for i in range(3):
        assert not switch.choose("match", i, match_hud.FULL)
    for i in range(3, 12):
        assert not switch.choose("absent", i, match_hud.FULL)
    assert switch.choose("absent", 12, match_hud.FULL) == match_hud.RANK


def test_event_during_reply_is_queued_once() -> None:
    class Socket:
        def __init__(self) -> None:
            self.queue = deque(
                [
                    {"op": 5, "d": event()},
                    {
                        "op": 7,
                        "d": {
                            "requestId": "1",
                            "requestStatus": {"result": True},
                            "responseData": {"outputActive": True},
                        },
                    },
                ]
            )

        def send(self, data: str) -> None:
            assert json.loads(data)["d"]["requestType"] == "GetStreamStatus"

        def recv(self) -> str:
            return json.dumps(self.queue.popleft())

    from websocket import WebSocket

    link = object.__new__(broadcast._Link)
    link.ws = cast(WebSocket, Socket())
    link.events = deque()
    link.serial = 0
    assert link.request("GetStreamStatus") == {"outputActive": True}
    assert list(link.events) == [event()]


def test_worker_with_busy_legacy_lock_leaves_stream_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    from contextlib import ExitStack

    if os.name != "nt":
        pytest.skip("Windows byte-range lock")
    monkeypatch.setattr(automation, "_helper", lambda: tmp_path)
    assert not automation.enabled()
    (tmp_path / "viewer.enabled").touch()
    assert automation.enabled()
    cues: list[BroadcastCue] = []
    with ExitStack() as old:
        automation.lock_legacy(tmp_path, old)
        worker = automation.Automation(cues.append)
        worker.run()
        assert worker.state == "blocked" and not cues
    with ExitStack() as replacement:
        automation.lock_legacy(tmp_path, replacement)


def test_reconnect_and_new_broadcast_do_not_start_twice(pair: simulcast.Pairing) -> None:
    obs = Fake()
    for i in (10, 60):
        obs.main = True
        pair.event(obs.link, event(), i)
        pair.tick(obs.link, True, i + 1)
        pair.tick(obs.link, True, i + 2)
        pair.attach(obs.link)
        pair.event(obs.link, event(), i + 3)
        obs.main = False
        pair.attach(obs.link)
        pair.tick(obs.link, False, i + 4)
        pair.tick(obs.link, False, i + 5)
    assert obs.calls == ["start_output", "start_streaming", "stop_streaming", "stop_output"] * 2


def test_collection_cues_respect_user_opt_out_and_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading
    from time import monotonic

    from sf6viewer.interfaces.runtime import desktop

    class Bridge:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str]] = []
            self.done = threading.Event()

        def set_collection_dispatcher(self, dispatcher: object) -> None:
            pass

        def run_scheduled_collection(self, key: str, *, collection_reason: str = "MANUAL") -> Row:
            self.calls.append((key, threading.current_thread().name))
            if key == "MATCHES":
                self.done.set()
            return {"ok": True, "normalized": 1}

        def close(self) -> None:
            pass

    bridge = Bridge()
    run = desktop.AutoCollectionScheduler(cast(desktop.NativeLoginBridge, bridge), 30)
    run.start()
    try:
        run.cue(BroadcastCue("live", monotonic()))
        run.cue(BroadcastCue("finish", monotonic() - 6))
        assert not bridge.done.wait(0.1) and not bridge.calls
        run.set_auto_collection_enabled(True)
        assert bridge.done.wait(1)
        bridge.done.clear()
        run.cue(BroadcastCue("rematch", monotonic() - 6))
        assert bridge.done.wait(1)
        assert bridge.calls == [
            (k, "sf6viewer-auto-collection") for k in ["PROFILE", "MATCHES", "MATCHES"]
        ]
    finally:
        run.stop()


def test_connected_loop_follows_real_event_order_without_socket(
    pair: simulcast.Pairing,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading

    cues: list[BroadcastCue] = []
    monkeypatch.setattr(automation, "_helper", lambda: pair.root)
    worker = automation.Automation(cues.append)
    worker.scope = pair.scope

    class FakeSocket:
        sock = 1

    class Connected(Fake):
        ws = FakeSocket()

    session = Connected()
    session.main = False

    def wake(*args: object) -> None:
        if not session.calls:
            session.main = True
            session.events.append(event())
        else:
            worker.stop_event.set()

    import select

    monkeypatch.setattr(select, "select", wake)
    count = 0

    def frame(link: broadcast._Link) -> tuple[str, bool, int | None]:
        nonlocal count
        assert session.main
        count += 1
        if count == 3:
            session.events.append(event("STOPPED"))
            session.main = False
        return "match", False, None

    monkeypatch.setattr(automation, "sample", frame)
    timeout = threading.Timer(5, worker.stop_event.set)
    timeout.start()
    try:
        worker.connected(session.link, pair)
    finally:
        timeout.cancel()
    assert count == 3
    assert session.calls == [
        "start_output",
        "start_streaming",
        match_hud.FULL,
        "stop_streaming",
        "stop_output",
    ]
    assert [e.kind for e in cues] == ["live", "begin", "offline"]
    assert worker.state == "idle"


def test_live_handoff_waits_for_both_helpers(tmp_path: Path) -> None:
    import os
    from contextlib import ExitStack

    if os.name != "nt":
        pytest.skip("Windows byte-range lock")
    for name in ("vertical.disabled", "disabled"):
        (tmp_path / name).write_bytes(automation.HANDOFF)
    with ExitStack() as new:
        automation.lock_legacy(tmp_path, new, ("scenes.lock",))
        with ExitStack() as old:
            automation.lock_legacy(tmp_path, old, ("vertical.lock",))
            assert not automation.claim_outputs(tmp_path, new)
            assert (tmp_path / "disabled").exists()
            with ExitStack() as probe:
                automation.lock_legacy(tmp_path, probe, ("sync.lock",))
        assert automation.claim_outputs(tmp_path, new)
        assert not (tmp_path / "disabled").exists()
        assert not (tmp_path / "vertical.disabled").exists()
        with ExitStack() as probe:
            assert not automation.claim_outputs(tmp_path, probe)
    (tmp_path / "disabled").write_bytes(b"user")
    with ExitStack() as new:
        assert automation.claim_outputs(tmp_path, new)
        assert (tmp_path / "disabled").read_bytes() == b"user"


def test_legacy_stream_events_are_ignored(
    pair: simulcast.Pairing, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextlib import ExitStack

    obs = Fake()
    obs.events.append(event())
    monkeypatch.setattr(automation, "_helper", lambda: pair.root)
    worker = automation.Automation(lambda _: None)
    worker.scope = pair.scope
    monkeypatch.setattr(automation, "claim_outputs", lambda *_: False)
    monkeypatch.setattr(automation, "sample", lambda _: ("match", False, 0))
    monkeypatch.setattr(worker.stop_event, "wait", lambda _: worker.stop_event.set())
    with ExitStack() as stack:
        worker.locks = stack
        worker.connected(obs.link, pair)
    assert not pair.owned and not obs.events
    assert worker.status()["running"] and worker.status()["legacy"]
    assert (pair.root / "viewer-status.json").is_file()


class SetupOBS(Fake):
    def __init__(self) -> None:
        super().__init__()
        self.collection = "My scenes"
        self.main = False
        self.scene = "Lobby"
        self.requests: list[str] = []

    def request(self, kind: str, **p: Any) -> Row:
        self.requests.append(kind)
        if kind == "GetSceneList":
            return {"scenes": [{"sceneName": name} for name in ("Lobby", "Arena", "Break")]}
        if kind == "GetVideoSettings":
            return {"baseWidth": 1920, "baseHeight": 1080}
        if kind == "GetSceneItemList":
            return {"sceneItems": [{
                "sourceName": "Fighter", "sceneItemEnabled": True,
                "sceneItemTransform": {"sourceWidth": 1920, "sourceHeight": 1080,
                                       "alignment": 5, "positionX": 0, "positionY": 0},
            }]}
        if kind == "GetInputList":
            return {"inputs": [
                {"inputName": "Fighter", "inputKind": "game_capture"},
                {"inputName": "Mic", "inputKind": "wasapi_input_capture"},
            ]}
        if kind == "GetStats":
            return {"activeFps": 60}
        return super().request(kind, **p)

    def close(self) -> None:
        pass

    def options(self, **changes: Any) -> Row:
        return {
            "profile": self.profile, "collection": self.collection,
            "switch": True, "youtube": False, "vertical": False,
            "rank": "Lobby", "game": "Arena", "source": "Fighter", **changes,
        }


@pytest.fixture
def setup_obs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SetupOBS:
    obs = SetupOBS()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(broadcast, "_Link", lambda: obs)
    return obs


def test_preflight_observes_current_setup_without_start_or_switch(
    tmp_path: Path, setup_obs: SetupOBS, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sf6viewer.interfaces.runtime import viewer_tools

    setup = obs_setup.ObsSetup(tmp_path)
    worker = {"viewer": "idle"}
    assert viewer_tools.preflight(setup, worker, True)["state"] == "setup"
    setup.inspect()
    assert setup.save(setup_obs.options())["ok"]
    assert viewer_tools.preflight(setup, worker, True)["state"] == "restart"
    setup = obs_setup.ObsSetup(tmp_path)
    result = viewer_tools.preflight(setup, worker, True)
    assert result["checks"]["source"] and not result["checks"]["signal"]
    assert "GetSourceScreenshot" in setup_obs.requests
    monkeypatch.setattr(viewer_tools, "_signal", lambda link, source: source == "Fighter")
    assert all(viewer_tools.preflight(setup, worker, False)["checks"].values())
    original = setup_obs.request
    monkeypatch.setattr(
        setup_obs, "request",
        lambda kind, **p: {"sceneItems": []} if kind == "GetSceneItemList"
        else original(kind, **p),
    )
    missing = viewer_tools.preflight(setup, worker, True)
    assert missing["layout"] == {"rank": "missing", "game": "missing"}
    assert not missing["checks"]["rank"] and not missing["checks"]["game"]
    setup_obs.main = True
    assert viewer_tools.preflight(setup, worker, True)["state"] == "live"
    setup_obs.profile = "other"
    assert viewer_tools.preflight(setup, worker, True)["state"] == "scope"
    assert not setup_obs.calls
    assert not any(req.startswith("Set") for req in setup_obs.requests)


def test_first_install_and_new_scene_names(
    tmp_path: Path, setup_obs: SetupOBS, monkeypatch: pytest.MonkeyPatch,
) -> None:
    obs = setup_obs
    editor = obs_setup.ObsSetup(tmp_path)
    assert not editor.status()["configured"] and not obs.requests and not editor.path.exists()
    assert editor.save(obs.options())["code"] == "scan"
    assert editor.inspect()["sources"] == ["Fighter"]
    assert not editor.path.exists()
    assert editor.save(obs.options(extra="never-save")) == {"ok": True, "pending": True}
    assert "never-save" not in editor.path.read_text()
    assert not obs.calls and "GetStreamServiceSettings" not in obs.requests
    assert editor.active is None
    restart = obs_setup.ObsSetup(tmp_path)
    config = restart.active
    assert config and not restart.status()["pending"]
    panel = broadcast.Broadcast(config)
    assert set(panel.poll()["outputs"]) == {"cz"}
    assert panel.poll("game", "rank")["scene"] == "game"
    assert panel.poll("rank", "game")["scene"] == "rank"
    obs.calls.clear()
    worker = automation.Automation(lambda _: None, config=config, runtime=tmp_path)
    seen = iter(["match", "match", "training", "training"])

    def classify(link: broadcast._Link, source: str) -> tuple[str, bool, None]:
        assert source == "Fighter"
        return next(seen), False, None

    monkeypatch.setattr(automation, "sample", classify)
    worker.inspect_scene(obs.link, False, 0)
    obs.main = True
    for t in range(1, 5):
        worker.inspect_scene(obs.link, True, t)
    assert obs.calls == ["Arena", "Lobby"]
    obs.collection = "Other"
    worker.inspect_scene(obs.link, True, 5)
    assert not worker.tracking
    assert panel.poll("game", "rank")["state"] == "collection"
    assert not simulcast.approved(obs.link, tmp_path, tmp_path, config, False)
    obs.main = False
    assert restart.save({"disable": True})["pending"]
    assert not obs_setup.ObsSetup(tmp_path).active


def test_setup_rechecks_context_and_never_sends_commands(
    tmp_path: Path, setup_obs: SetupOBS
) -> None:
    obs = setup_obs
    editor = obs_setup.ObsSetup(tmp_path)
    assert editor.inspect()["ok"]
    for options in (
        obs.options(rank="Arena"), obs.options(source="Mic"), obs.options(game="missing"),
        obs.options(vertical=True), obs.options(switch=1), obs.options(switch=False),
        obs.options(youtube=True),
    ):
        assert not editor.save(options)["ok"]
    obs.main = True
    assert editor.save(obs.options())["code"] == "live"
    obs.main = False
    obs.studio = True
    assert editor.save(obs.options())["code"] == "studio"
    obs.studio = False
    obs.profile = "Other"
    assert editor.save(obs.options())["code"] == "changed"
    assert not obs.calls and not editor.path.exists()


@pytest.mark.parametrize("vertical", [True, False])
def test_setup_opt_in_and_fresh_start_only(
    pair: simulcast.Pairing, tmp_path: Path, setup_obs: SetupOBS, vertical: bool,
) -> None:
    obs = setup_obs
    plugins = tmp_path / "obs-studio/plugin_config"
    plugins.mkdir(parents=True)
    for name in ("aitum-multistream", "vertical-canvas"):
        (tmp_path / name).rename(plugins / name)
    editor = obs_setup.ObsSetup(tmp_path)
    result = editor.inspect(True)
    assert result["vertical"] and result["youtube"] and "host_sha256" not in result
    options = obs.options(switch=False, youtube=True, vertical=vertical)
    original = obs.server
    obs.server = "rtmp://different.invalid"
    assert editor.save(options)["code"] == "outputs"
    obs.server = original
    assert editor.save(options)["ok"] and not obs.calls
    assert not any(s in editor.path.read_text() for s in ("dummy-", original, "stream_key"))
    cfg = obs_setup.ObsSetup(tmp_path).active
    assert cfg and not cfg["switch"] and not cfg["scenes"]
    follow = simulcast.Pairing(tmp_path, plugins, cfg)
    follow.attach(obs.link)
    obs.main = True
    follow.tick(obs.link, True, 1)
    assert not obs.calls
    follow.event(obs.link, event(), 2)
    follow.tick(obs.link, True, 3)
    assert obs.calls == ["start_output"] + (["start_streaming"] if vertical else [])


def test_legacy_is_protected_even_if_detected_after_open(
    tmp_path: Path, setup_obs: SetupOBS
) -> None:
    first = obs_setup.ObsSetup(tmp_path)
    old = broadcast._helper()
    old.mkdir(parents=True)
    (old / "viewer.enabled").touch()
    scope = old / "scope.json"
    raw = b'{"profile":"x","collection":"SF6","host_sha256":"private"}'
    scope.write_bytes(raw)
    for editor in (first, obs_setup.ObsSetup(tmp_path)):
        assert editor.inspect()["ok"]
        assert editor.save(setup_obs.options())["code"] == "protected"
        assert editor.save({"disable":True})["code"] == "protected"
    assert editor.status()["legacy"] and "private" not in json.dumps(editor.status())
    assert scope.read_bytes() == raw and not first.path.exists() and not setup_obs.calls


def test_damaged_preferences_fail_closed(tmp_path: Path, setup_obs: SetupOBS) -> None:
    path = tmp_path / "obs.json"
    path.write_text("{")
    editor = obs_setup.ObsSetup(tmp_path)
    assert editor.active is None and editor.status()["invalid"]
    assert editor.save(setup_obs.options())["code"] == "protected"
    assert path.read_text() == "{"
