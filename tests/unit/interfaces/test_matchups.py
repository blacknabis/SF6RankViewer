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
    for i, row in enumerate(yas["moves"]):
        if "리냐 응 리와나그" in row[1]:
            assert "SA2" in row[10]
            assert yas["variants"][str(i)] == [["첫 타만 가드", -3], ["2타 가드", 2]]
    assert any(row[2] == "623LP" and "대공" in row[9] for row in DATA["류"]["moves"])
    assert any("상체 2타 아머" in row[9] for row in DATA["마리사"]["moves"])
    jp = DATA["JP"]
    assert "반격기" in jp["moves"][jp["focus"][2]][9]
    assert "matchups.js" not in (WEB / "obs.html").read_text(encoding="utf8")


def test_advice_and_command_coverage() -> None:
    assert len({tuple(c["brief"]) for c in DATA.values()}) == len(DATA)
    for char in DATA.values():
        assert len(char["brief"]) == 3 and all(char["brief"])
        for i in char["normals"]:
            cmd = char["moves"][i][2]
            damage, reach = char["stats"][cmd]
            assert damage > 0 and (reach is None or reach > 0)
        for key, cases in char["variants"].items():
            assert char["moves"][int(key)][6] == cases[0][1]
            assert len(cases) >= 2
            assert all(label and isinstance(value, int) for label, value in cases)
        for row in char["moves"]:
            assert not row[2].startswith("/")
            assert "During " not in row[10]
            if "사이코 너클" in row[1]:
                assert row[2] == "5HP 홀드"
    assert sum(len(c["variants"]) for c in DATA.values()) == 20
    assert DATA["야스민"]["stats"]["5HP"][0] == 900


def test_normal_hit_count_and_posture_are_separate_from_active_windows() -> None:
    for c in DATA.values():
        assert set(c["multiHit"]) <= c["stats"].keys()
        assert c["normalHints"].keys() <= c["stats"].keys()
    assert "5HK" in DATA["사가트"]["multiHit"]
    assert "5HP" in DATA["테리"]["multiHit"]
    assert "2HK" not in DATA["에드먼드 혼다"]["multiHit"]
    assert "앉은" in DATA["춘리"]["normalHints"]["5MK"]
