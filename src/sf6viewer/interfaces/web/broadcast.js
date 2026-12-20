"use strict";

(() => {
  const el = (key) => document.getElementById("cast-" + key);
  const panel = document.getElementById("broadcast");
  const labels = { cz: "치지직", yt: "유튜브 가로", vertical: "유튜브 세로" };
  const scenes = { rank: "① 전적", game: "② 전체화면", other: "다른 장면" };
  const reasons = { match: "대전", training: "트레이닝", absent: "타이머 없음", result: "결과 화면", ambiguous: "판정 대기 초과" };
  let started = false;
  let busy = false;
  let timer;
  let previous = null;
  let open = null;
  let lastLive = false;
  let lastReport = null;
  let current = null;
  let pending = "";
  let actionUntil = 0;
  const stalled = {};
  const clock = (sec) => [Math.floor(sec / 3600), Math.floor(sec / 60) % 60, sec % 60]
    .map((n) => String(n).padStart(2, "0")).join(":");

  function expand() {
    const shown = current?.state === "ok" && (open ?? lastLive);
    el("toggle").setAttribute("aria-expanded", String(shown));
    el("body").hidden = !shown;
  }

  function warn(message) {
    if (el("alert").textContent !== message) el("alert").textContent = message;
    el("alert").hidden = !message;
  }

  function controls() {
    const ready = current?.state === "ok" && current.switch !== false && !current.studio && current.scene !== "other";
    for (const key of ["rank", "game"]) {
      const selected = current?.scene === key;
      el(key).disabled = !ready || selected || busy;
      el(key).setAttribute("aria-pressed", String(selected));
    }
  }

  function render(data) {
    if (Number.isSafeInteger(data.report_at)) {
      if (lastReport !== null && data.report_at > lastReport) {
        window.dispatchEvent(new CustomEvent("sf6-report-ready"));
      }
      lastReport = data.report_at;
    }
    current = data;
    panel.hidden = data.state === "disabled";
    if (panel.hidden) return;
    const ready = data.state === "ok";
    el("toggle").disabled = !ready;
    if (!ready) {
      previous = null;
      panel.dataset.tone = lastLive ? "warn" : "idle";
      el("summary").textContent = ({
        profile: "연동한 OBS 프로필을 선택하세요",
        collection: "연동한 장면 모음을 선택하세요"
      })[data.state] || "연결 대기 · OBS와 WebSocket 설정을 확인하세요";
      el("meta").textContent = "";
      warn(lastLive ? "송출 상태를 확인할 수 없습니다. OBS를 확인하세요." : "");
      expand();
      return;
    }

    const active = Object.values(data.outputs).filter((o) => o.active);
    const live = active.length > 0;
    const seconds = Math.max(0, ...active.map((o) => o.seconds));
    const problems = [];
    if (lastLive && !live) problems.push("모든 송출이 종료됐습니다");
    if (live && data.fps < 56) problems.push("FPS 저하");
    if (data.switch !== false) {
      if (data.studio) problems.push("스튜디오 모드에서 전환 중지");
      else if (data.scene === "other") problems.push("자동 전환 대상 외 장면");
      else if (data.auto.viewer === "blocked") problems.push("기존 도우미 또는 방송 설정 확인 필요");
      else if (live && data.auto.viewer === "capture") problems.push("게임 캡처 확인 필요 · 기본 수집 주기 사용");
      else if (live && !data.auto.running) problems.push("자동 전환 대기 중");
    }

    for (const [key, label] of Object.entries(labels)) {
      const row = data.outputs[key];
      const card = el(key);
      card.hidden = !row;
      if (!row) continue;
      if (row.active && data.auto.unverified?.includes(key)) {
        problems.push(label + " 자동 종료 해제 · OBS에서 직접 종료하세요");
      }
      if (key === "cz" && data.custom) card.querySelector("strong").textContent = "기본 방송";
      const old = previous?.[key];
      stalled[key] = row.active && row.rate === 0 ? (stalled[key] || 0) + 1 : 0;
      const status = !row.active ? (live && seconds >= 25 ? "연결 안 됨" : "대기")
        : row.reconnect ? "재연결 중" : row.congestion ? "네트워크 혼잡"
        : stalled[key] >= 2 ? "전송 멈춤" : row.drop > (old?.drop ?? 0) ? "드롭 발생" : "송출 중";
      const issue = status !== "송출 중" && status !== "대기";
      if (issue) problems.push(label + " " + status);
      card.dataset.tone = issue ? "warn" : row.active ? "live" : "idle";
      card.querySelector("span").textContent = status;
      const rate = row.rate == null ? "측정 중" : row.rate.toFixed(1) + " Mbps";
      card.querySelector("small").textContent = row.active ? rate + " · 드롭 " + row.drop : "—";
    }
    previous = data.outputs;
    lastLive = live;
    panel.dataset.tone = problems.length ? "warn" : live ? "live" : "idle";
    el("summary").textContent = live ? active.length + "/" + Object.keys(data.outputs).length + " 송출" + (data.switch === false ? "" : " · " + scenes[data.scene]) : "송출 대기";
    el("meta").textContent = (live ? clock(seconds) + "  ·  " : "") + data.fps + " fps";
    el("scene").textContent = "현재 장면  " + scenes[data.scene];
    const reason = reasons[data.auto.reason];
    const bout = ({ begin: "대전 시작", result: "결과 화면 감지", rematch: "재대결 감지", finish: "대전 종료" })[data.auto.bout];
    const history = bout ? data.auto.bout_at + " · " + bout : reason ? "마지막 자동 전환 " + data.auto.at + " · " + reason : "자동 전환 기록 없음";
    el("auto").textContent = data.auto.viewer ? (data.auto.running ? "뷰어 자동 전환 중" : "뷰어 자동 전환 대기") + " · " + history : history;
    if (data.action) {
      pending = ({ changed: "장면을 전환했습니다.", pending: "OBS에 전환을 요청했습니다.",
        blocked: "장면이나 설정이 달라져 전환하지 않았습니다." })[data.action];
      actionUntil = Date.now() + 3500;
    }
    const idleViewer = data.auto.viewer === "idle" && !live;
    el("hint").textContent = Date.now() < actionUntil ? pending
      : data.auto.legacy ? "기존 도우미가 이번 동시 송출을 마치면 뷰어가 이어받습니다."
      : idleViewer ? "방송 시작을 기다리는 동안 게임 화면을 분석하지 않습니다."
      : data.auto.paired ? "뷰어가 동시 송출을 관리 중입니다. OBS에서 방송을 중단한 뒤 뷰어를 닫으세요."
      : data.studio || data.scene === "other" ? "지정한 두 장면과 일반 모드에서 전환할 수 있습니다."
      : data.auto.running ? "버튼을 누르면 즉시 방송에 반영됩니다. 다음 모드 변경 시 자동 전환됩니다."
      : "버튼을 누르면 즉시 방송에 반영됩니다. 자동 전환 프로그램을 확인하세요.";
    el("rank").hidden = el("game").hidden = el("scene").hidden = data.switch === false;
    if (data.switch === false) {
      el("auto").textContent = "장면 자동 전환 꺼짐";
      el("hint").textContent = "OBS에서 방송을 중단한 뒤 뷰어를 닫으세요.";
    }
    warn(problems.join(" · "));
    expand();
  }

  async function update(target) {
    if (busy) return;
    busy = true;
    clearTimeout(timer);
    controls();
    const api = window.pywebview.api;
    try {
      const data = target ? await api.broadcast_scene(target, current.scene) : await api.broadcast_status();
      render(data);
    } catch {
      render({ state: "offline" });
    } finally {
      busy = false;
      controls();
      timer = setTimeout(update, current?.state === "ok" ? 2000 : 6000);
    }
  }

  function start() {
    if (started || !panel || typeof window.pywebview?.api?.broadcast_status !== "function") return;
    started = true;
    panel.hidden = false;
    el("toggle").addEventListener("click", () => {
      open = el("body").hidden;
      expand();
    });
    for (const key of ["rank", "game"]) {
      el(key).addEventListener("click", () => {
        if (!el(key).disabled) void update(key);
      });
    }
    void update();
  }
  window.addEventListener("pywebviewready", start);
  start();
})();
