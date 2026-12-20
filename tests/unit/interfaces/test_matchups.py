"""Regression checks for the offline matchup snapshot and player options."""

import json
from collections import Counter
from pathlib import Path

WEB = Path("src/sf6viewer/interfaces/web")
DATA = json.loads((WEB / "matchup-data.json").read_bytes())


def test_all_matchups_have_official_rows_and_situations() -> None:
    book = json.loads((WEB / "opponent-data.json").read_bytes())
    assert DATA.keys() == book["characters"].keys()
    assert len({char["id"] for char in DATA.values()}) == 32
    counts: Counter[str] = Counter()
    for char in DATA.values():
        moves = char["moves"]
        counts.update(row[0] for row in moves)
        assert all(len(row) == 12 and row[1] and row[2] for row in moves)
        pressure, punish, reversal = (moves[i] for i in char["focus"])
        assert pressure[6] >= 0 and punish[6] <= -4
        assert reversal[9]
        assert char["pressure"] and char["punish"]
        assert char["wakeup"][0] > 0 and char["wakeup"][1] in ("중앙", "구석")
        normals = [moves[i] for i in char["normals"]]
        assert {row[2] for row in normals} == {
            pos + strength + button for pos in "52" for strength in "LMH" for button in "PK"
        }
        assert min(row[3] for row in normals) == 4
    assert counts == {"필살기": 993, "특수기": 316, "기본기": 614, "SA": 200, "잡기": 79}


def test_important_exceptions_and_distinct_reversal_types() -> None:
    assert DATA["에드"]["wakeup"][0] == 24
    assert DATA["야스민"]["wakeup"][0] == 29
    yas = DATA["야스민"]
    pressure, punish, escape = (yas["moves"][i] for i in yas["focus"])
    assert pressure[6] == 1
    assert punish[2:4] == ["214PP", 17] and punish[6] == -12
    assert escape[9] == "완전 무적 1~9F"
    assert any("2타 가드 시 +2F" in row[10] for row in yas["moves"])
    assert any(row[2] == "623LP" and "대공" in row[9] for row in DATA["류"]["moves"])
    assert any("상체 2타 아머" in row[9] for row in DATA["마리사"]["moves"])
    jp = DATA["JP"]
    assert "반격기" in jp["moves"][jp["focus"][2]][9]
    assert "matchups.js" not in (WEB / "obs.html").read_text(encoding="utf8")
