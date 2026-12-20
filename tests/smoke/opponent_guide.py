"""Headless guide and overlay smoke test with local responses and no live OBS."""

import json
from pathlib import Path

from playwright.sync_api import Route, sync_playwright

web = Path("src/sf6viewer/interfaces/web").resolve()
enabled = False
unverified = False
payload = {
    "status": "ok",
    "schema_version": "2",
    "latest_match": {"id": "one", "opponent_character": "야스민"},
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
        route.fulfill(json={"enabled": enabled, "unverified": unverified})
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
    page.check("#guide-viewer")
    assert page.evaluate("prefs") == {"viewer": True, "overlay": False, "unverified": False}
    page.click("#tab-viewer")
    page.wait_for_selector("#guide-retry")
    page.wait_for_function("document.querySelector('#guide-title').textContent==='야스민'")
    assert page.is_hidden("#guide-load")
    assert page.locator("#guide-character option").count() == 33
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
        const original = window.setInterval;
        window.setInterval = (fn,ms)=>ms===9000 ? (window.tick=fn,42) : original(fn,ms);
    """)
    with page.expect_response("**/guide-overlay"):
        page.goto("http://localhost/ui/obs.html")
    assert not page.is_visible("#guide-card")
    enabled = True
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    page.evaluate("tick()")
    assert "야스민" in page.inner_text("#guide-card")
    assert not page.is_visible(".stat-card-player")
    assert page.is_visible(".stat-card-total")
    page.screenshot(path="build/qa280b-obs.png")
    page.evaluate("tick()")
    assert page.is_visible(".stat-card-player")
    page.evaluate("tick()")
    assert "12.17" in page.inner_text("#guide-card")
    page.screenshot(path="build/qa280b-patch.png")
    page.evaluate("tick();tick()")
    assert "38F" in page.inner_text("#guide-card")
    chars = json.loads((web / "opponent-data.json").read_bytes())["characters"]
    for name in chars:
        unverified = False
        payload["latest_match"]["opponent_character"] = name
        page.evaluate("p=>window.SF6Guide.update(p)", payload)
        page.evaluate("tick();tick();tick();tick();tick()")
        assert "미검증" not in page.inner_text("#guide-card")
        assert ("실측" if name == "야스민" else "기본기") in page.inner_text("#guide-card")
        unverified = True
        page.evaluate("p=>window.SF6Guide.update(p)", payload)
        for phase in ("기본기", "12.17", "실측" if name == "야스민" else "미검증"):
            page.evaluate("tick()")
            card = page.locator("#guide-card")
            assert phase in card.inner_text(), (name, phase)
            assert card.evaluate("""e=>e.scrollWidth<=e.clientWidth &&
                e.scrollHeight<=e.clientHeight &&
                [...e.children].every(x=>x.scrollWidth<=x.clientWidth)"""), (name, phase)
            page.evaluate("tick()")
            assert page.is_visible(".stat-card-player")
    page.evaluate("tick();tick();tick();tick();tick()")
    unverified = False
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    assert page.is_hidden("#guide-card")
    enabled = False
    page.evaluate("p=>window.SF6Guide.update(p)", payload)
    assert page.is_visible(".stat-card-player")
    assert not page.is_visible("#guide-card")
    assert not errors, errors
    browser.close()
    print("Guide OK · viewer 1280, 900, 390, 320 · retry · search · 32 OBS cards x 3")
