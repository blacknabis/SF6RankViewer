"""Headless guide and overlay smoke test with local responses and no live OBS."""

import json
from pathlib import Path

from playwright.sync_api import Route, sync_playwright

web = Path("src/sf6viewer/interfaces/web").resolve()
enabled = False
unverified = False
required_match = None
payload = {
    "status": "ok",
    "schema_version": "2",
    "latest_match": {"id": "one", "opponent_character": "야스민", "my_character": "장기에프"},
    "statistics": {
        "recent_limit": 100,
        "total": {"wins": 4, "losses": 2},
        "recent": {"wins": 4, "losses": 2},
        "opponent_character": {"label": "야스민", "wins": 2, "losses": 0},
        "opponent_player": {"label": "TEST", "wins": 2, "losses": 0},
    },
    "mr_history": [],
}


def serve(route: Route) -> None:
    url = route.request.url
    path = web / url.split("/ui/")[-1]
    if url.startswith("http://localhost/ui/") and path.resolve().parent == web and path.is_file():
        route.fulfill(path=path)
    elif url.endswith("/api/v1/obs"):
        route.fulfill(json=payload)
    elif url.endswith("/api/v1/guide-overlay"):
        route.fulfill(json={
            "enabled": enabled, "unverified": unverified, "matchId": required_match,
        })
    else:
        route.fulfill(status=404, body="{}")


with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", serve)
    page.set_default_timeout(4500)
    page.add_init_script("""
        window.prefs={viewer:false,overlay:false,unverified:false};
        window.pywebview={api:{
          guide_preferences:async()=>prefs,
          set_guide_preferences:async(viewer,overlay,unverified)=>{
            window.prefs={viewer,overlay,unverified};return true
          }
        }};
    """)
    page.goto("http://localhost/ui/dashboard.html")
    assert not page.is_visible("#guide-panel")
    page.click("#tab-manage")
    assert page.is_disabled("#guide-unverified")
    page.route("**/opponent-data.json", lambda r: r.fulfill(status=503, body="{}"), times=1)
    page.route("**/matchup-data.json", lambda r: r.fulfill(status=503, body="{}"), times=1)
    page.check("#guide-viewer")
    assert page.evaluate("prefs") == {"viewer": True, "overlay": False, "unverified": False}
    page.click("#tab-viewer")
    page.wait_for_selector("#guide-retry")
    page.wait_for_function("document.querySelector('#guide-title').textContent==='야스민'")
    assert page.is_hidden("#guide-load")
    assert page.locator("#guide-character option").count() == 33
    page.click("[data-guide=tactics]")
    page.wait_for_selector(".mu-grid", timeout=6500)
    assert "장기에프" in page.inner_text("#match-mine option:checked")
    assert "2LK" in page.inner_text(".mu-punish")
    assert "빈틈 2F" in page.inner_text(".mu-pressure")
    page.set_viewport_size({"width": 1280, "height": 980})
    page.locator("#guide-panel").screenshot(path="build/matchups.png")
    page.click("[data-guide=summary]")
    page.wait_for_selector(".mu-brief")
    assert page.locator(".mu-brief p").count() == 3
    page.locator("#guide-panel").screenshot(path="build/brief290.png")
    page.click("[data-guide=moves]")
    page.select_option("#match-group", "필살기")
    page.click(".mu-more")
    page.locator(".mu-detail summary").nth(13).click()
    focus = page.locator(".mu-detail[open] summary")
    title = focus.inner_text()
    offset = focus.bounding_box()["y"]
    page.select_option("#match-mine", "류")
    assert page.locator(".mu-detail").count() == 24
    assert focus.inner_text() == title
    assert abs(focus.bounding_box()["y"] - offset) < 3
    page.select_option("#match-filter", "plus")
    page.fill("#guide-search", "리냐")
    assert page.locator(".mu-detail").count() == 2
    page.locator(".mu-detail summary").first.click()
    detail = page.locator(".mu-detail[open]")
    assert "SA2 중" in detail.inner_text()
    assert "첫 타만 가드 -3F" in detail.inner_text()
    assert "2타 가드 +2F" in detail.inner_text()
    assert "상대 차례" in detail.inner_text()
    page.set_viewport_size({"width": 390, "height": 850})
    page.locator("#guide-panel").screenshot(path="build/variants290.png")
    for opponent, term, expected in (
        ("사가트", "236KK", "막타 앉아 가드 +2F"),
        ("에드", "psycho knuckle", "구석 근처 +2F"),
        ("마리사", "강펀 타깃", "홀드 강펀 뒤 +4F"),
        ("고우키", "5HK", "2타 헛침 (FAT) -13F"),
        ("달심", "2MK", "마지막 지속 (FAT) +2F"),
    ):
        page.select_option("#guide-character", opponent)
        page.select_option("#match-filter", "variant")
        page.fill("#guide-search", term)
        assert expected in page.inner_text("#guide-content")
        assert page.locator(".mu-detail").count() == 1
    page.select_option("#guide-character", "고우키")
    page.select_option("#match-filter", "punish")
    page.fill("#guide-search", "5HK")
    page.click(".mu-detail summary")
    assert "반격 창 13F" in page.inner_text(".mu-detail")
    assert "상대 차례" in page.inner_text(".mu-detail")
    page.select_option("#guide-character", "야스민")
    page.select_option("#match-mine", "장기에프")
    page.click("[data-guide=tactics]")
    result = page.inner_text(".mu-punish")
    assert "여유 8F" in result and "최대 기본 대미지" in result
    assert "2HP" in result and "긴 리치" in result and "2HK" in result
    page.select_option("#match-mine", "사가트")
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    assert page.input_value("#match-mine") == "사가트"
    page.click("[data-guide=moves]")
    page.select_option("#match-group", "기본기")
    page.fill("#guide-search", "2HK")
    page.click(".mu-detail summary")
    assert "900 (전타 기준)" in page.inner_text(".mu-detail")
    assert "앉아 가드하면 2타 헛침" in page.inner_text(".mu-detail")
    page.evaluate("""window.SF6Guide.update({latest_match:{
      id:"next",opponent_character:"야스민",my_character:"야스민"
    }})""")
    assert not page.input_value("#guide-character") and not page.input_value("#match-mine")
    page.click("[data-guide=tactics]")
    assert "자동 · 야스민" in page.inner_text("#match-mine option:checked")
    assert "2LP" in page.inner_text(".mu-punish")
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    page.select_option("#guide-character", "류")
    for tab, selector in (("moves", ".mu-head code"), ("frames", "tbody b")):
        page.click(f"[data-guide={tab}]")
        if tab == "moves":
            page.select_option("#match-group", "기본기")
        for query, expected in (
            ("발동 4F", {"5LP", "2LP", "LP"} if tab == "moves" else {"5LP", "2LP"}),
            ("히트 +5", {"2MP"}), ("가드 −4", {"5LK", "5MK"}),
            ("확반 6f", {"2MK", "2HP", "2HK"}), ("히트 +40", set()),
        ):
            page.fill("#guide-search", query)
            found = set(page.locator("#guide-content " + selector).all_text_contents())
            assert found == expected, (tab, query, found)
    page.click("[data-guide=moves]")
    page.select_option("#guide-character", "고우키")
    page.select_option("#match-group", "기본기")
    page.select_option("#match-filter", "punish")
    page.fill("#guide-search", "가드 +3")
    assert page.locator(".mu-detail").count() == 0
    page.fill("#guide-search", "가드 -13")
    assert "5HK" in page.inner_text("#guide-content")
    page.select_option("#guide-character", "에드먼드 혼다")
    page.select_option("#match-group", "기본기")
    page.fill("#guide-search", "2HK")
    page.click(".mu-detail summary")
    assert "다단기" not in page.inner_text(".mu-detail")
    page.click("[data-guide=tactics]")
    page.select_option("#guide-character", "야스민")
    page.select_option("#match-mine", "야스민")
    assert "2LP" in page.inner_text(".mu-punish")
    page.select_option("#guide-character", "류")
    assert "최속 입력" in page.inner_text(".mu-punish")
    page.click("[data-guide=moves]")
    page.select_option("#match-group", "필살기")
    page.select_option("#match-filter", "inv")
    page.fill("#guide-search", "승룡권")
    assert "대공 무적" in page.inner_text("#guide-content")
    assert "완전 무적" in page.inner_text("#guide-content")
    page.fill("#guide-search", "623PP")
    assert page.locator(".mu-detail").count() == 1
    page.click(".mu-detail summary")
    assert "반격 창 40F" in page.inner_text(".mu-detail")
    page.locator("#guide-panel").screenshot(path="build/punish.png")
    page.select_option("#guide-character", "캐미")
    page.fill("#guide-search", "캐논 스트라이크")
    page.select_option("#match-filter", "punish")
    assert page.locator(".mu-detail").count() == 0
    page.click("[data-guide=tactics]")
    for width in (1280, 390, 320):
        page.set_viewport_size({"width": width, "height": 840})
        assert page.evaluate("""()=>{
          const opponent=document.getElementById('guide-character');
          const mine=document.getElementById('match-mine');
          const panel=document.getElementById('guide-panel');
          for(const opt of [...opponent.options].slice(1)){
            opponent.value=opt.value;
            opponent.onchange();
            if(panel.scrollWidth>panel.clientWidth ||
                panel.getBoundingClientRect().right>innerWidth)
              return false;
            for(const p of [...mine.options].slice(1)){
              mine.value=p.value;
              mine.onchange();
              if(!document.querySelector('.mu-punish strong').textContent.includes('4F'))
                return false;
            }
          }
          return true;
        }"""
        )
    page.select_option("#guide-character", "")
    page.select_option("#match-mine", "")
    assert page.inner_text("#guide-title") == "야스민"
    page.set_viewport_size({"width": 1280, "height": 800})
    page.click("[data-guide=setups]")
    assert "+38F" in page.inner_text("#guide-content")
    assert page.locator(".guide-tested").count() == 1
    assert page.locator(".guide-check").count() == 2
    page.locator("#guide-panel").screenshot(path="build/qa280b-guide.png")
    for width in (1280, 900, 390, 320):
        page.set_viewport_size({"width": width, "height": 800})
        page.click("[data-guide=patch]")
        assert "OD 탈림" in page.inner_text("#guide-content")
        assert "드라이브 임팩트" in page.inner_text("#guide-content")
        page.fill("#guide-search", "OD 탈림")
        assert page.locator("#guide-content article").count() == 1
        for term in ("서서 강펀", "서강펀", "5HP", "서서 강P"):
            page.fill("#guide-search", term)
            assert "서서 강P" in page.inner_text("#guide-content")
        page.fill("#guide-search", "214PP")
        assert "OD 탈림" in page.inner_text("#guide-content")
        page.fill("#guide-search", "-1F")
        assert "강화 OD 아론" in page.inner_text("#guide-content")
        assert "서서 강K" not in page.inner_text("#guide-content")
        page.click("[data-guide=frames]")
        for term in ("서서 강P", "5HP", "앉중발", "6mp", "↓↙← + PP"):
            page.fill("#guide-search", term)
            assert page.locator("#guide-content tbody tr").count() == 1, term
        assert page.locator("#guide-panel").evaluate("e=>e.scrollWidth<=e.clientWidth")
    page.select_option("#guide-character", "류")
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    assert page.inner_text("#guide-title") == "류"
    page.evaluate("""window.SF6Guide.update({latest_match:{id:"two",opponent_character:"Zangief"}})""")
    assert page.inner_text("#guide-title") == "장기에프"
    page.click("#tab-manage")
    page.check("#guide-overlay")
    page.uncheck("#guide-viewer")
    assert page.evaluate("prefs") == {"viewer": False, "overlay": True, "unverified": False}
    page.check("#guide-unverified")
    assert page.evaluate("prefs.unverified")
    page.set_viewport_size({"width": 1400, "height": 180})
    page.add_init_script("""
        const original = window.setInterval, clear = window.clearInterval;
        let rotate;
        window.setInterval = (fn,ms)=>{
          if(ms!==9000) return original(fn,ms);
          if(rotate) throw Error("duplicate card timer");
          rotate=fn;
          return -42;
        };
        window.clearInterval = id=>{ if(id===-42) rotate=null; else clear(id); };
        window.tick = ()=>rotate?.();
        window.hasTimer = ()=>!!rotate;
        window.active = value=>window.dispatchEvent(new CustomEvent(
            'obsSourceActiveChanged',{detail:{active:value}}
        ));
    """)
    with page.expect_response("**/guide-overlay"):
        page.goto("http://localhost/ui/obs.html")
    assert page.evaluate("!window.SF6Matchups")
    card = page.locator("#guide-card")
    assert card.is_hidden()
    enabled = True
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    page.evaluate("tick()")
    assert "야스민" in card.inner_text() and "핵심 3줄" in card.inner_text()
    assert "OD 탈림" in card.inner_text() and "-12F" in card.inner_text()
    assert not page.is_visible(".stat-card-player")
    assert page.is_visible(".stat-card-total") and page.is_visible(".stat-card-recent")
    assert page.is_visible(".mr-chart")
    page.screenshot(path="build/qa290-obs.png", omit_background=True)
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    assert card.is_visible()
    page.evaluate("tick()")
    assert page.is_visible(".stat-card-player")
    page.evaluate("tick()")
    assert "기본기" in card.inner_text()
    page.evaluate("tick();tick()")
    assert "실측" in card.inner_text() and "38F" in card.inner_text()
    page.evaluate("tick();tick()")
    assert "12.17" in card.inner_text()
    required_match = "rematch"
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    page.evaluate("tick();tick();tick()")
    assert card.is_hidden() and not page.evaluate("hasTimer()")
    payload["latest_match"]["id"] = "rematch"
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    assert card.is_hidden()
    page.evaluate("tick()")
    assert "핵심 3줄" in card.inner_text()
    page.evaluate("active(false);tick()")
    assert card.is_hidden()
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    page.evaluate("tick()")
    assert card.is_hidden()
    with page.expect_response("**/guide-overlay"):
        page.evaluate("active(true)")
    page.wait_for_function("hasTimer()")
    assert card.is_hidden()
    page.evaluate("tick()")
    assert card.is_visible()
    chars = json.loads((web / "opponent-data.json").read_bytes())["characters"]
    for name in chars:
        payload["latest_match"]["opponent_character"] = name
        for unverified in (False, True):
            page.evaluate("p=>window.SF6Guide.update(p)", payload)
            phases = ["핵심 3줄", "기본기"]
            if unverified or name == "야스민":
                phases.append("실측" if name == "야스민" else "미검증")
            phases.append("12.17")
            for phase in [*phases, "핵심 3줄"]:
                assert page.is_visible(".stat-card-player") and card.is_hidden()
                page.evaluate("tick()")
                assert phase in card.inner_text() and name in card.inner_text(), (name, phase)
                if not unverified:
                    assert "미검증" not in card.inner_text()
                if phase == "핵심 3줄":
                    assert card.locator("div").count() == 3
                    assert chars[name]["quickGuide"][4] in card.inner_text()
                assert card.evaluate("""e=>e.scrollWidth<=e.clientWidth &&
                    e.scrollHeight<=e.clientHeight &&
                    [...e.children].every(x=>x.scrollWidth<=x.clientWidth)"""), (name, phase)
                page.evaluate("tick()")
    page.evaluate("tick();tick();tick()")
    unverified = False
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    assert card.is_hidden()
    page.evaluate("tick()")
    assert card.is_visible()
    enabled = False
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    page.evaluate("tick()")
    assert page.is_visible(".stat-card-player") and card.is_hidden()
    assert not errors, errors
    browser.close()
    print("Guide OK · viewer 1280, 900, 390, 320 · retry · 32 OBS rotations · hide and resume")
