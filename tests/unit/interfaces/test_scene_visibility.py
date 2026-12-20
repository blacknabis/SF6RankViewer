"""OBS layout fixtures only. No active connection or real source image needed."""

from typing import cast

import pytest

from sf6viewer.interfaces.runtime.broadcast import Data, _Link
from sf6viewer.interfaces.runtime.scene_visibility import inspect_layout


def _item(name: str, **transform: object) -> Data:
    return {
        "sourceName": name,
        "sceneItemEnabled": True,
        "sceneItemTransform": {
            "sourceWidth": 1920, "sourceHeight": 1080, "alignment": 5,
            "positionX": 0, "positionY": 0, **transform,
        },
    }


class Scenes:
    def __init__(self) -> None:
        self.items: dict[str, list[Data]] = {
            "wait": [_item("capture", positionX=-256.5, scaleX=.6, scaleY=.6)],
            "fight": [_item("nested") | {"sourceType": "OBS_SOURCE_TYPE_SCENE"}],
            "nested": [_item("group") | {"isGroup": True}],
            "group": [_item("capture", boundsType="OBS_BOUNDS_SCALE_OUTER",
                            boundsWidth=1920, boundsHeight=1080, sourceWidth=3440)],
        }

    def request(self, method: str, **options: str) -> Data:
        if method == "GetVideoSettings":
            return {"baseWidth": 1920, "baseHeight": 1080}
        name = options["sceneName"]
        assert method == ("GetGroupSceneItemList" if name == "group" else "GetSceneItemList")
        return {"sceneItems": self.items[name]}

    def inspect(self) -> dict[str, str]:
        return inspect_layout(cast(_Link, self), {"rank": "wait", "game": "fight"}, "capture")


def test_nested_paths_and_intentional_partial_crop() -> None:
    scene = Scenes()
    assert scene.inspect() == {"rank": "visible", "game": "visible"}
    scene.items["nested"][0]["sceneItemEnabled"] = False
    assert scene.inspect()["game"] == "hidden"
    scene.items["fight"].append(_item("capture", positionX=1900))
    assert scene.inspect()["game"] == "visible"
    scene.items["fight"] = []
    assert scene.inspect()["game"] == "missing"


@pytest.mark.parametrize(("transform", "expected"), [
    ({"positionX": 1920}, "outside"),
    ({"positionY": -1080}, "outside"),
    ({"positionX": -1000, "scaleX": .5}, "outside"),
    ({"cropLeft": 1920}, "outside"),
    ({"scaleX": 0}, "outside"),
    ({"alignment": 0, "rotation": 45}, "visible"),
    ({"positionX": 1921, "rotation": 90}, "visible"),
])
def test_transformed_capture(transform: Data, expected: str) -> None:
    scene = Scenes()
    scene.items["wait"] = [_item("capture", **transform)]
    assert scene.inspect()["rank"] == expected


def test_nested_crop_and_cycles() -> None:
    scene = Scenes()
    scene.items["group"] = [_item("capture", positionX=1600)]
    scene.items["nested"][0]["sceneItemTransform"]["cropRight"] = 400
    assert scene.inspect()["game"] == "outside"
    scene.items["group"] = scene.items["fight"]
    assert scene.inspect()["game"] == "unknown"
