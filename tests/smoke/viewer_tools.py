"""Offline viewer tools smoke test in a disposable, headless browser."""

from pathlib import Path

from playwright.sync_api import Route, sync_playwright

web = Path("src/sf6viewer/interfaces/web").resolve()


def serve(route: Route) -> None:
    url = route.request.url
    path = web / url.split("/ui/")[-1]
    if url.startswith("http://localhost/ui/") and path.resolve().parent == web and path.is_file():
        route.fulfill(path=path)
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
        window.pywebview={api:{
          preflight:async()=>({state:'ok',collecting:true,checks:{
            obs:true,worker:true,scenes:true,source:true,signal:false,youtube:true,vertical:true,
            rank:true,game:false},layout:{rank:'visible',game:'hidden'}}),
          last_broadcast:async()=>({state:'ok',start:1800000000000,end:1800003691000,
            saved:true,count:4,wins:2,losses:1,
            fighters:[{name:'야스민',count:4,wins:2,losses:1,mr:{start:1650,end:1656,delta:6}}],
            versus:[{name:'켄',count:4,wins:2,losses:1}]}),
          check_release:async()=>({state:'available',current:'2.7.0',latest:'2.10.0'}),
          export_diagnostics:async()=>({ok:true,name:'sample.json'}),
          obs_preferences:async()=>({legacy:true,settings:{}}),
          broadcast_status:async()=>({state:'disabled'})
        }};
    """)
    page.goto("http://localhost/ui/dashboard.html")
    for width in (1280, 900, 390):
        page.set_viewport_size({"width": width, "height": 740})
        page.click("#tools-open")
        page.click("#tools-check")
        assert "2개" in page.inner_text("#tools-result")
        assert "눈 아이콘" in page.inner_text("#tools-checks")
        assert "검은 화면" in page.inner_text("#tools-checks")
        page.click("[data-page=report]")
        assert "66.7%" in page.inner_text("#tools-stats")
        assert "+6" in page.inner_text("#tools-lists")
        page.click("[data-page=support]")
        page.click("#tools-update")
        assert "2.10.0" in page.inner_text("#tools-version")
        page.click("#tools-export")
        assert "sample.json" in page.inner_text("#tools-file")
        assert page.locator(".tools-scroll").evaluate("e=>e.scrollWidth<=e.clientWidth")
        assert page.locator("#tools-open").evaluate(
            "e=>e.getBoundingClientRect().right<=innerWidth"
        )
        page.keyboard.press("Escape")
        assert not page.is_visible("#tools-dialog")
    page.evaluate("window.dispatchEvent(new CustomEvent('sf6-report-ready'))")
    assert page.is_visible("#tools-new") and not page.is_visible("#tools-dialog")
    page.click("#tools-open")
    assert page.is_visible("#tools-report")
    assert not errors, errors
    browser.close()
    print("Viewer tools OK · 1280, 900, 390")
