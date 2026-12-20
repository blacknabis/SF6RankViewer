"use strict";
(() => {
  const el = id => document.getElementById("tools-" + id);
  const api = () => window.pywebview?.api;
  const dialog = el("dialog");
  const tabs = [...dialog.querySelectorAll("[data-page]")];
  const checks = {
    obs: ["OBS 연결", "프로필과 장면 모음 확인"],
    worker: ["자동 연동", "뷰어 연결을 기다리거나 기존 도우미 실행 여부 확인"],
    scenes: ["장면 전환", "두 장면 중 하나를 선택하고 스튜디오 모드와 전환 일시 정지 해제"],
    source: ["캡처 소스", "OBS 연동 설정에서 게임 캡처 또는 창 캡처 다시 선택"],
    signal: ["캡처 신호", "게임을 켜고 OBS 미리보기에서 검은 화면인지 확인"],
    rank: ["전적 장면의 게임 화면", "OBS에서 전적 장면 확인"],
    game: ["대전 장면의 게임 화면", "OBS에서 대전 장면 확인"],
    youtube: ["YouTube 가로", "기본 방송 서버와 Aitum의 YouTube 출력 설정 확인"],
    vertical: ["YouTube 세로", "세로 캔버스와 YouTube Vertical 출력 설정 확인"]
  };
  const layoutTips = {
    hidden: "캡처 또는 상위 장면·그룹의 눈 아이콘을 켜세요",
    outside: "화면에 보이는 영역이 없습니다. 위치·크기·자르기 설정을 확인하세요",
    missing: "이 장면에 지정한 게임 캡처가 없습니다",
    unknown: "배치 확인 불가 · OBS 미리보기에서 확인하세요"
  };
  const problems = {
    restart: "저장한 설정을 적용하려면 방송 종료 후 뷰어를 다시 실행하세요.",
    setup: "OBS 연동 설정을 먼저 확인하세요. 전적만 수집할 때는 설정할 필요가 없습니다.",
    scope: "뷰어에 등록된 OBS 프로필과 장면 모음을 선택하세요.",
    live: "이미 송출 중입니다. 방송 상태 패널에서 전송 상태를 확인하세요.",
    changed: "점검 중 OBS 설정이나 송출 상태가 바뀌었습니다. 다시 점검하세요.",
    offline: "OBS 실행 여부와 WebSocket 서버 및 인증 설정을 확인하세요."
  };
  function node(tag, text) {
    const item = document.createElement(tag);
    item.textContent = text;
    return item;
  }
  function message(id, text, warn = false) {
    el(id).textContent = text;
    el(id).dataset.warn = String(warn);
  }
  function row(container, title, detail, warn = false) {
    const div = node("div", "");
    div.className = "tools-row";
    const value = node("span", detail);
    value.dataset.warn = String(warn);
    div.append(node("b", title), value);
    container.append(div);
  }
  function action(button, status, run) {
    el(button).addEventListener("click", async () => {
      el(button).disabled = true;
      try { await run(); }
      catch { message(status, "요청을 완료하지 못했습니다. 잠시 후 다시 시도하세요.", true); }
      finally { el(button).disabled = false; }
    });
  }
  action("check", "result", async () => {
    el("checks").replaceChildren();
    message("result", "OBS와 캡처 신호를 확인하고 있습니다.");
    const data = await api().preflight();
    if (data.state !== "ok") return message("result", problems[data.state] || problems.offline, true);
    let failed = 0;
    for (const [key, ok] of Object.entries(data.checks)) {
      const [title, tip] = checks[key];
      const fix = layoutTips[data.layout?.[key]] || tip;
      row(el("checks"), title, ok ? "확인 완료" : fix, !ok);
      if (!ok) failed++;
    }
    row(el("checks"), "전적 자동 수집", data.collecting ? "켜짐" : "꺼짐 · 수집/연결 관리에서 시작", !data.collecting);
    const stamp = new Date().toLocaleTimeString("ko-KR");
    message("result", stamp + " · " + (failed ? failed + "개 항목 확인 필요" : "방송 연동 점검 통과"), failed > 0);
  });
  function record(data) {
    const draws = data.count - data.wins - data.losses;
    return data.wins + "승 " + data.losses + "패" + (draws ? " " + draws + "무" : "");
  }
  function renderReport(data) {
    const stats = el("stats"), lists = el("lists");
    stats.replaceChildren();
    lists.replaceChildren();
    if (data.state !== "ok") {
      message("period", data.state === "empty" ? (data.live ? "방송이 끝나면 리포트가 생성됩니다."
        : "아직 종료한 방송이 없습니다. OBS 연동 후 첫 방송부터 기록합니다.") : "리포트를 읽을 수 없습니다.", data.state !== "empty");
      return;
    }
    const duration = Math.floor((data.end - data.start) / 1000);
    const clock = [Math.floor(duration / 3600), Math.floor(duration / 60) % 60, duration % 60]
      .map(n => String(n).padStart(2,"0")).join(":");
    const stamp = n => new Date(n).toLocaleString("ko-KR", {dateStyle:"short", timeStyle:"short"});
    message("period", stamp(data.start) + " – " + stamp(data.end) + (data.live ? " · 이전 방송" : ""));
    const rate = data.wins + data.losses ? window.SF6ViewerMetrics.winRate(data).toFixed(1) + "%" : "—";
    for (const [label,value] of [["방송 시간",clock], [data.count+"전",record(data)], ["승률",rate]]) {
      const item = node("div","");
      item.append(node("small",label),node("b",value));
      stats.append(item);
    }
    if (!data.saved) lists.append(node("p","파일 저장 실패 · 이번 실행에서만 확인할 수 있습니다."));
    if (data.reset) lists.append(node("p","전적 초기화 이후의 경기만 표시됩니다."));
    if (!data.count) lists.append(node("p","이 시간대에 수집된 랭크 대전이 없습니다."));
    for (const [title, group] of [["사용 캐릭터 · MR 변화",data.fighters],["상대 캐릭터별 전적",data.versus]]) {
      if (group.length) lists.append(node("h4",title));
      for (const entry of group) {
        const m = entry.mr;
        const extra = !("mr" in entry) ? "" : !m ? " · MR 미확정" :
          " · " + m.start + " → " + m.end + " MR (" + (m.delta>0?"+":"") + m.delta + ")";
        row(lists,entry.name,record(entry) + extra);
      }
    }
    el("new").hidden = true;
  }
  action("refresh","period",async () => {
    message("period","방송 기록 집계 중");
    renderReport(await api().last_broadcast());
  });
  action("update","version",async () => {
    message("version","GitHub에서 조회 중");
    el("release").hidden = false;
    const info = await api().check_release();
    const text = info.state === "available" ? "새 버전 v" + info.latest + " 사용 가능" :
      info.state === "current" ? "최신 정식 버전 v" + info.latest + " · 업데이트 불필요" : "조회 실패 · 릴리스 페이지에서 확인하세요.";
    message("version","설치 버전 v" + info.current + " · " + text,info.state === "offline");
  });
  action("release","version",async () => {
    if (!await api().open_release_page()) message("version","기본 브라우저를 열 수 없습니다.",true);
  });
  action("export","file",async () => {
    const data = await api().export_diagnostics();
    el("folder").hidden = !data.ok;
    message("file", data.ok ? "저장 완료 · %LOCALAPPDATA%\\SF6Viewer\\diagnostics\\" + data.name : "진단 파일을 저장하지 못했습니다.", !data.ok);
  });
  action("folder","file",async () => {
    if (!await api().open_diagnostics_folder()) message("file","저장 폴더를 열 수 없습니다.",true);
  });
  function select(page) {
    for (const tab of tabs) {
      const selected = tab.dataset.page === page;
      tab.setAttribute("aria-pressed",String(selected));
      el(tab.dataset.page).hidden = !selected;
    }
    dialog.querySelector(".tools-scroll").scrollTop = 0;
    if (page === "report") el("refresh").click();
  }
  for (const tab of tabs) tab.addEventListener("click", () => select(tab.dataset.page));
  el("open").addEventListener("click", () => {
    select(el("new").hidden ? "preflight" : "report");
    dialog.showModal();
  });
  el("close").addEventListener("click", () => dialog.close());
  window.addEventListener("sf6-report-ready", () => {
    el("new").hidden = false;
    if (dialog.open && !el("report").hidden) el("refresh").click();
  });
  const init = () => { el("open").hidden = typeof api()?.preflight !== "function"; };
  window.addEventListener("pywebviewready",init);
  init();
})();
