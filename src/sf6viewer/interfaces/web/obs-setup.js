"use strict";

(() => {
  const $ = id => document.getElementById("setup-" + id);
  const api = () => window.pywebview?.api;
  let prefs, probe, busy = false, initialized = false;
  const errors = {
    offline: "OBS 실행 여부와 WebSocket 서버 및 인증 설정을 확인하세요.",
    protected: "기존 설정이 보호되어 있습니다. 파일을 변경하지 않았습니다.",
    changed: "OBS 프로필 또는 장면 모음이 바뀌었습니다. 다시 연결을 확인하세요.",
    invalid: "서로 다른 두 장면과 캡처 소스를 선택하세요.",
    scenes: "장면 또는 캡처 소스가 바뀌었습니다. 다시 연결을 확인하세요.",
    studio: "OBS에서 스튜디오 모드를 끈 뒤 다시 확인하세요.",
    live: "방송이 끝난 뒤 연결을 다시 확인하고 저장하세요.",
    outputs: "기본 방송 서버와 Aitum 출력을 확인한 뒤 다시 연결하세요.",
    storage: "설정 파일을 저장할 수 없습니다. 폴더 쓰기 권한을 확인하세요.",
    scan: "먼저 연결 확인을 눌러 주세요."
  };

  function message(text, tone = "") {
    $("message").textContent = text;
    $("message").dataset.tone = tone;
  }

  function fill(id, names, value) {
    const select = $(id);
    select.replaceChildren(new Option(names.length ? "선택하세요" : "목록 없음", ""));
    for (const name of names) select.add(new Option(name, name));
    select.value = names.includes(value) ? value : "";
  }

  function selection() {
    return {
      switch: $("switch").checked, rank: $("rank").value, game: $("game").value,
      source: $("source").value, youtube: $("youtube").checked,
      vertical: $("youtube").checked && $("vertical").checked,
      profile: probe?.profile, collection: probe?.collection
    };
  }

  function update() {
    const locked = prefs.legacy || prefs.invalid;
    const s = selection();
    $("mapping").hidden = !s.switch;
    $("outputs").hidden = !s.youtube;
    $("options").disabled = busy || locked;
    $("scan").disabled = busy;
    $("close").disabled = busy;
    $("disable").hidden = locked || !prefs.configured;
    $("disable").disabled = busy || !!probe?.busy;
    $("save").hidden = locked;
    $("save").disabled = true;
    $("plugins").textContent = !probe ? "연결 확인을 누르면 Aitum 출력을 점검합니다."
      : !probe.youtube ? "기본 방송 서버 또는 YouTube 가로 출력 설정을 확인하세요."
      : probe.vertical ? "가로 · 세로 출력 준비 완료" : "가로 준비 완료 · 세로 출력 설정을 확인하세요.";
    $("plugins").dataset.tone = probe?.youtube && (!s.vertical || probe.vertical) ? "ok" : "warn";
    if (busy) return;
    if (locked) return message("읽기 전용 · OBS와 저장된 설정을 변경하지 않습니다.");
    if (probe?.busy) return message(errors.live, "warn");
    if (prefs.pending && !probe) return message("저장 완료 · 다음 뷰어 실행부터 적용됩니다.", "ok");
    if (!probe) return message("연결 확인은 장면을 바꾸거나 방송을 시작하지 않습니다.");
    if (!s.switch && !s.youtube) return message("사용할 기능을 선택하세요. 기본값은 모두 꺼짐입니다.");
    if (s.switch && probe.studio) return message(errors.studio, "warn");
    if (s.switch && probe.scenes.length < 2)
      return message("OBS에 장면을 두 개 이상 만든 뒤 연결 확인을 다시 누르세요.", "warn");
    if (s.switch && !probe.sources.length)
      return message("OBS에 게임 캡처나 윈도우 캡처를 추가한 뒤 다시 확인하세요.", "warn");
    if (s.switch && (!s.rank || !s.game || s.rank === s.game || !s.source))
      return message(errors.invalid, "warn");
    if (s.youtube && (!probe.youtube || (s.vertical && !probe.vertical)))
      return message(errors.outputs, "warn");
    $("save").disabled = false;
    message("저장 후 뷰어를 다시 실행하세요. 방송은 OBS에서 직접 시작합니다.");
  }

  function populate(data) {
    const scenes = data.scenes || {};
    for (const key of ["switch", "youtube", "vertical"]) $(key).checked = !!data[key];
    for (const key of ["rank", "game"]) fill(key, scenes[key] ? [scenes[key]] : [], scenes[key]);
    fill("source", data.source ? [data.source] : [], data.source);
    $("context").textContent = data.profile
      ? "프로필 " + data.profile + "  /  장면 모음 " + data.collection
      : "OBS에서 사용할 프로필과 장면 모음을 먼저 선택하세요.";
  }

  async function load() {
    prefs = await api().obs_preferences();
    probe = null;
    populate(prefs.settings);
    $("status").textContent = prefs.configured ? "저장된 연동 설정" : "OBS 연결 확인";
    $("status").dataset.ok = "false";
    $("help").hidden = false;
    $("protection").hidden = !prefs.legacy && !prefs.invalid;
    $("protection").textContent = prefs.legacy ? "기존 방송 설정을 사용 중입니다. 연결 상태만 확인할 수 있습니다."
      : "설정 파일을 읽지 못해 자동화를 중지했습니다. 원본 파일을 보존합니다.";
  }

  async function scan() {
    if (busy) return;
    const current = selection();
    busy = true;
    update();
    message("OBS에서 설정을 읽는 중…");
    probe = null;
    try {
      const info = await api().obs_inspect(current.youtube);
      if (!info.ok) throw new Error();
      probe = info;
      $("status").textContent = info.busy ? "OBS 연결됨 · 방송 중" : "OBS 연결됨";
      $("status").dataset.ok = "true";
      $("context").textContent = "프로필 " + info.profile + "  /  장면 모음 " + info.collection;
      $("help").hidden = true;
      if (!prefs.legacy && !prefs.invalid) {
        for (const key of ["rank", "game"]) fill(key, info.scenes, current[key]);
        fill("source", info.sources, current.source || (info.sources.length === 1 ? info.sources[0] : ""));
      }
    } catch {
      $("status").textContent = "OBS 연결 실패";
      $("status").dataset.ok = "false";
      $("help").hidden = false;
    } finally {
      busy = false;
      update();
      if (!probe) message(errors.offline, "warn");
      else if (prefs.legacy) {
        const s = prefs.settings;
        const match = s.collection === probe.collection && s.profile === probe.profile;
        const ready = !s.switch || (!probe.studio && probe.sources.includes(s.source) &&
          Object.values(s.scenes).every(name => probe.scenes.includes(name)));
        if (!match || !ready) message("기존 프로필, 장면 모음, 캡처 소스와 스튜디오 모드를 확인하세요.", "warn");
      }
    }
  }

  async function save(disable) {
    if (busy || (disable ? $("disable") : $("save")).disabled) return;
    if (disable && !window.confirm("다음 실행부터 뷰어의 방송 연동을 해제할까요? OBS 설정은 유지됩니다.")) return;
    busy = true;
    update();
    message("설정을 확인하는 중…");
    let error;
    try {
      const reply = await api().obs_save(disable ? {disable:true} : selection());
      if (reply.ok) await load();
      else error = errors[reply.code] || errors.offline;
    } catch {
      error = errors.offline;
    } finally {
      busy = false;
      update();
      if (error) message(error, "warn");
      else if (!prefs.pending) message("현재 실행 중인 설정과 같습니다.", "ok");
    }
  }

  function start() {
    if (initialized || !api()?.obs_preferences || !$("open")) return;
    initialized = true;
    $("open").hidden = false;
    $("open").addEventListener("click", async () => {
      if (busy) return;
      busy = true;
      try {
        await load();
        $("dialog").showModal();
      } catch {
        window.alert("설정을 읽을 수 없습니다. 뷰어를 다시 실행해 주세요.");
      } finally {
        busy = false;
        if (prefs) update();
      }
    });
    $("close").addEventListener("click", () => $("dialog").close());
    $("dialog").addEventListener("cancel", event => { if (busy) event.preventDefault(); });
    $("scan").addEventListener("click", scan);
    $("options").addEventListener("change", event => {
      if (event.target === $("youtube")) {
        if (!$("youtube").checked) $("vertical").checked = false;
        else if (probe) { void scan(); return; }
      }
      update();
    });
    $("save").addEventListener("click", () => save(false));
    $("disable").addEventListener("click", () => save(true));
  }
  window.addEventListener("pywebviewready", start);
  start();
})();
