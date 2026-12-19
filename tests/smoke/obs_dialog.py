"""Run from the repo root with Chrome installed. All OBS and network calls are fake."""

import mimetypes
from pathlib import Path

from playwright.sync_api import sync_playwright

web = Path("src/sf6viewer/interfaces/web")


def respond(route):
    path = route.request.url.split("/ui/")[-1].split("?")[0]
    if (
        route.request.url.startswith("http://localhost/ui/")
        and (web / path).resolve().parent == web.resolve()
        and (web / path).is_file()
    ):
        route.fulfill(
            path=web / path,
            content_type=(mimetypes.guess_type(path)[0] or "text/plain") + "; charset=utf-8",
        )
    else:
        route.fulfill(status=404, body="{}")


with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        headless=True,
        args=["--disable-background-networking"],
    )
    p = browser.new_page(viewport={"width": 1280, "height": 800})
    p.set_default_timeout(3500)
    p.route("**/*", respond)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.add_init_script("""
    Object.assign(window,{settings:{},legacy:false,offline:false,live:false,called:0});
    window.pywebview={api:{
      obs_preferences: async()=>({configured:!!settings.profile,legacy,settings,pending:!!called}),
      obs_inspect: async outputs =>({ok:!offline,studio:false,busy:live,
        profile:'SF6 Live',collection:'스트리트 파이터 6',
        scenes:['랭킹 · 전적','게임 전체 화면','<img src=x>'],
        sources:['게임 캡처 · SF6'],youtube:outputs,vertical:outputs}),
      obs_save: async cfg=>{
        called++;settings=cfg.disable?{}:{...cfg,scenes:{rank:cfg.rank,game:cfg.game}};
        return {ok:true}},
      broadcast_status: async()=>({state:'disabled'})
    }};
    """)
    p.goto("http://localhost/ui/dashboard.html")

    def el(s):
        return p.locator("#setup-" + s)

    el("open").click()
    assert el("save").is_disabled()
    p.evaluate("offline=true")
    el("scan").click()
    assert "연결 실패" in el("status").inner_text()
    p.evaluate("offline=false")
    el("scan").click()
    el("switch").check()
    el("rank").select_option(index=1)
    el("game").select_option(index=1)
    assert el("save").is_disabled() and p.locator("#setup-dialog img").count() == 0
    el("game").select_option(index=2)
    assert el("save").is_enabled()
    el("youtube").check()
    el("vertical").check()
    assert el("save").is_enabled()
    p.mouse.move(5, 5)
    Path("build/verify").mkdir(exist_ok=True, parents=True)
    el("dialog").screenshot(path="build/verify/obs-setup.png")
    for w, h in [(900, 600), (390, 800)]:
        p.set_viewport_size({"width": w, "height": h})
        assert el("dialog").evaluate("(d)=>d.scrollWidth <= d.clientWidth")
        assert el("save").bounding_box()["y"] < h - 36
    p.evaluate("live=true")
    el("scan").click()
    assert el("save").is_disabled()
    p.evaluate("live=false")
    el("scan").click()
    el("save").click()
    assert "다음" in el("message").inner_text()
    assert p.evaluate("called===1 && settings.vertical")
    el("close").click()
    p.evaluate("legacy=true")
    el("open").click()
    assert el("save").is_hidden() and el("disable").is_hidden() and el("switch").is_disabled()
    el("scan").click()
    assert p.evaluate("called===1")
    p.keyboard.press("Escape")
    assert el("dialog").is_hidden()
    print("dialog pass", errors[:3])
    assert not errors
    browser.close()
