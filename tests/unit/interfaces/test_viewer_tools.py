import io
import json

import pytest

from sf6viewer.interfaces.runtime import viewer_tools


@pytest.mark.parametrize(("tag", "draft", "state"), [
    ("v2.10.0", False, "available"),
    ("v2.7.0", False, "current"),
    ("v2.6.1", False, "current"),
    ("v3.0.0", True, "offline"),
    ("not-a-version", False, "offline"),
])
def test_only_stable_numeric_tags_are_compared(
    monkeypatch: pytest.MonkeyPatch, tag: str, draft: bool, state: str,
) -> None:
    data = {"tag_name": tag, "draft": draft, "html_url": "private"}
    monkeypatch.setattr(viewer_tools, "__version__", "2.7.0")
    monkeypatch.setattr(
        viewer_tools, "urlopen", lambda *a, **kw: io.BytesIO(json.dumps(data).encode()),
    )
    result = viewer_tools.check_release()
    assert result["state"] == state and "private" not in str(result)
