(() => {
  "use strict";
  const el = key => document.getElementById("guide-" + key);
  const node = (tag, text, cls) => {
    const item = document.createElement(tag);
    item.textContent = text;
    if (cls) item.className = cls;
    return item;
  };
  const key = value => String(value ?? "").toLowerCase().replace(/[\s.\-]/g, "");
  const signed = n => n > 0 ? "+" + n : String(n ?? "—");
  const buttons = {약:"l", 중:"m", 강:"h"};
  const directions = {"↙":1,"↓":2,"↘":3,"←":4,"→":6,"↖":7,"↑":8,"↗":9};
  const plain = value => String(value).normalize("NFKC").toLowerCase()
    .replace(/\s+/g, "").replace(/[−–]/g, "-");
  function normalize(value) {
    return plain(value)
      .replace(/([pk])(?:→|>)(?=\d)/g, "$1")
      .replace(/([약중강])(펀치?|발|킥|p|k)/g, (_, strength, button) =>
        buttons[strength] + (/^(펀|p)/.test(button) ? "p" : "k"))
      .replace(/(서서?|앉아?|앞|뒤|점프)(?=[lmh][pk])/g, dir =>
        ({서:5,서서:5,앉:2,앉아:2,앞:6,뒤:4,점프:"j"})[dir])
      .replace(/[↙↓↘←→↖↑↗]/g, arrow => directions[arrow])
      .replace(/(\d)\+(?=[lmh]?[pk])/g, "$1");
  }
  // Named queries use only the requested column. Parentheses are alternate FAT values.
  // Exclude knockdown durations, variable ranges and other non-numeric annotations.
  function frameQuery(text) {
    const parts = /^(발동|히트|가드|확반)([+-]?\d+)f?$/.exec(text);
    if (!parts) return null;
    const [,field,raw] = parts;
    const n = Number(raw);
    const exact = value => {
      const pair = /^([+-]?\d+)(?:\(([+-]?\d+)\))?$/.exec(String(value));
      if (!pair) return false;
      return [pair[1],pair[2]].some(v =>
        field === "확반" ? n > 0 && Number(v) <= -n : Number(v) === n);
    };
    if (field === "발동") return start => n > 0 && Number(/^(\d+)(?:$|[(\*])/.exec(String(start))?.[1]) === n;
    if (field === "히트") return (_start, hit) => exact(hit);
    return (_start, _hit, block) => exact(block);
  }
  function matches(row, text, frameRow) {
    const query = normalize(text);
    if (!query) return true;
    const fields = frameRow ? [row[0], row[1], row[2]+"F", row[3]+"F",
      signed(row[4])+"F", signed(row[5])+"F", row[6] || ""] : row;
    return fields.some(field => {
      const value = normalize(field);
      if (/^[+-]\d+f?$/.test(query)) {
        const number = query.replace(/f$/, "");
        return [...value.matchAll(/[+-]\d+/g)].some(hit => hit[0] === number);
      }
      return value.includes(query) || plain(field).includes(text);
    });
  }
  const last = data => data?.latest_match?.opponent_character || data?.statistics?.opponent_character?.label || "";
  let book, pending;
  async function read(path) {
    const response = await fetch(path, {cache: "no-store", signal: AbortSignal.timeout(5000)});
    if (!response.ok) throw Error("guide unavailable");
    return response.json();
  }
  async function load() {
    if (!book) {
      pending ??= read("/ui/opponent-data.json").then(data => {
        if (!data?.common?.notes || !Object.keys(data.characters || {}).length ||
            Object.values(data.characters).some(c => !c.frames?.length || !c.setups?.length ||
              !Array.isArray(c.notes) || !c.broadcast?.length)) throw Error("invalid guide");
        book = data;
      }).finally(() => { pending = null; });
      await pending;
    }
    return book.characters;
  }
  function resolve(name) {
    const alias = {"혼다":"에드먼드 혼다","에드몬드혼다":"에드먼드 혼다","gouki":"고우키",
      "vega":"베가","아키":"A.K.I.","바이퍼":"C. 바이퍼","잔기에프":"장기에프"};
    const id = key(alias[key(name)] || name);
    return Object.keys(book.characters).find(n => key(n) === id || key(book.characters[n].english) === id);
  }
  function highlights(char) {
    return char.frames.filter(row => ["2LP","2MK","5HP"].includes(row[0]));
  }

  // Only the current saved matchup may go on air. Local browsing stays private.
  if (el("card")) {
    const card = el("card");
    const grid = document.querySelector(".stats-row");
    const interval = 9000;
    let revision = 0, timer, active, includeUnverified, sourceActive = true;
    function reset() {
      clearInterval(timer);
      grid.classList.remove("show-guide");
      card.hidden = true;
      active = null;
    }
    function buildSlides(char, allow) {
      const slides = [];
      const quick = char.quickGuide;
      if (Array.isArray(quick) && quick.length === 5 &&
          Number.isInteger(quick[1]) && Number.isInteger(quick[3])) {
        const [pressure, plus, punish, minus, warning] = quick;
        slides.push({heading:"핵심 3줄", quick:true, lines:[
          ["압박", pressure, signed(plus) + "F"],
          ["반격", punish, signed(minus) + "F"],
          ["주의", warning, ""]
        ]});
      }
      slides.push({heading:"기본기 · 발동 / 가드", lines:highlights(char).map(
        ([cmd, label, start,,, block]) => cmd + "  " + label + "    " + start + "F   /   " + signed(block) + "F"
      )});
      const setup = char.setups.find(row => row[2] === "사용자 실측") ||
        (allow ? char.setups[0] : null);
      if (setup) {
        const [title, route, evidence,, result] = setup;
        const heading = evidence === "사용자 실측" ? "실측 루트" :
          evidence === "외부 기록 + 계산" ? "외부 기록 · 미검증" : "계산 · 미검증";
        slides.push({heading, lines:[title, route, result.replace("계산상 ", "예상 ")]});
      }
      slides.push({heading:"12.17 패치", lines:char.broadcast});
      return slides;
    }
    function showSlide(name, slide) {
      const title = node("strong", name + "   /   " + slide.heading);
      card.classList.toggle("guide-caution", slide.heading.includes("미검증"));
      card.classList.toggle("guide-quick", Boolean(slide.quick));
      if (slide.quick) title.append(node("small","가드 시 상대 기준"));
      const lines = slide.lines.map(line => {
        if (!slide.quick) return node("div",line);
        const [tag, tip, value] = line;
        const row = node("div","");
        row.append(node("b",tag),node("span",tip));
        if (value) row.append(node("em",value));
        return row;
      });
      card.replaceChildren(title,...lines);
    }
    window.addEventListener("obsSourceActiveChanged", event => {
      sourceActive = event.detail?.active !== false;
      if (!sourceActive) {
        revision++;
        reset();
      }
    });
    async function update(payload) {
      const request = ++revision;
      const raw = last(payload);
      if (!sourceActive || !raw) return reset();
      const key = JSON.stringify([raw, payload.latest_match?.id]);
      if (key !== active) reset();
      try {
        const flags = await read("/api/v1/guide-overlay");
        if (request !== revision) return;
        if (flags.enabled !== true || (flags.matchId && flags.matchId !== payload.latest_match?.id)) return reset();
        const allow = flags.unverified === true;
        if (key === active && allow === includeUnverified) return;
        reset();
        const chars = await load();
        if (request !== revision) return;
        const name = resolve(raw);
        if (!name) return reset();
        const slides = buildSlides(chars[name], allow);
        active = key;
        includeUnverified = allow;
        let phase = 0;
        // Keep the result visible first. Polling the same match must not rewind the cycle.
        timer = setInterval(() => {
          const visible = phase % 2 === 0;
          if (visible) showSlide(name, slides[phase / 2]);
          card.hidden = !visible;
          grid.classList.toggle("show-guide", visible);
          phase = (phase + 1) % (slides.length * 2);
        }, interval);
      } catch {
        if (request === revision) reset();
      }
    }
    window.SF6Guide = {update};
    return;
  }

  const panel = el("panel"), content = el("content"), select = el("character"), search = el("search");
  const viewer = el("viewer"), overlay = el("overlay");
  const unverified = el("unverified");
  const tabs = [...el("nav").querySelectorAll("button")];
  let previous = "", mine = "", matchId, tab = "summary", prefs = {viewer:false, overlay:false, unverified:false};
  const matchups = window.SF6Matchups({node, read, signed, matches, frameQuery, render});
  function frameTable(rows) {
    const table = document.createElement("table");
    const head = table.createTHead().insertRow();
    for (const title of ["기술","발동","지속","히트","가드"]) head.append(node("th", title));
    const body = table.createTBody();
    for (const [cmd, label, start, active, hit, block, note] of rows) {
      const tr = body.insertRow();
      const skill = tr.insertCell();
      skill.append(node("b", cmd), document.createTextNode(" " + label));
      if (note) skill.append(node("small",note));
      for (const val of [start, active, signed(hit), signed(block)]) tr.insertCell().textContent = val;
      if (typeof block === "number") tr.lastChild.className = block > 0 ? "plus" : block < 0 ? "minus" : "";
    }
    const wrap = node("div", "", "guide-table");
    wrap.append(table);
    content.append(wrap);
  }
  function render() {
    panel.hidden = !prefs.viewer;
    if (panel.hidden || !book) return;
    const name = select.value || resolve(previous);
    const char = book.characters[name];
    el("mode").textContent = select.value ? "직접 선택 · 새 전적 수집 시 자동 복귀" : "직전 상대 · 마지막 수집 기준";
    el("title").textContent = name || "캐릭터를 선택해 주세요";
    for (const btn of tabs) btn.setAttribute("aria-pressed", String(btn.dataset.guide === tab));
    search.hidden = !["frames","patch","moves"].includes(tab);
    el("search-help").hidden = !["frames","moves"].includes(tab);
    matchups.controls(tab, Object.keys(book.characters), resolve(mine), Boolean(char));
    const query = plain(search.value);
    const match = row => matches(row, query, tab === "frames");
    content.replaceChildren();
    content.scrollTop = 0;
    if (!char && tab !== "patch") {
      content.append(node("p", "직전 상대 자료가 없습니다. 직접 캐릭터를 선택하거나 공통 패치를 볼 수 있습니다."));
      return;
    }
    if (tab === "tactics" || tab === "moves") {
      matchups.show(content, name, tab, query);
    } else if (tab === "summary") {
      matchups.show(content, name, tab, query);
      content.append(node("p","12.17  ·  " + char.summary));
      frameTable(highlights(char));
    } else if (tab === "frames") {
      const predicate = frameQuery(query);
      const rows = char.frames.filter(row => predicate ? predicate(row[2],row[4],row[5]) : match(row));
      if (rows.length) {
        frameTable(rows);
        content.append(node("p","단위 F · 공격자 기준. 지속은 판정이 있는 길이이며 괄호는 다단 기술의 간격 등을 나타냅니다. KD는 다운, HKD는 강제 다운입니다."));
      }
    } else if (tab === "setups") {
      for (const [title, route, evidence, memo, result] of char.setups) {
        const box = node("article","");
        const measured = evidence === "사용자 실측";
        box.className = measured ? "guide-tested" : "guide-check";
        const label = measured ? "실측한 루트" : evidence.includes("미검증") ? evidence : evidence + " · 일부 미검증";
        box.append(node("small",label),node("h3",title),node("b",route),node("p",memo),
          node("strong",result,"guide-estimate"));
        content.append(box);
      }
      content.append(node("p","공격자 기준 · 다운 이득 − 소모 프레임 + 1이 기상 시점입니다. 기본기 지속이 1F 늦게 닿을 때마다 통상 이득이 1F 늘어납니다. 거리와 낙법은 트레이닝에서 확인하세요."));
      const wake = node("button","잡힌 뒤 기상 대응 보기","mu-more");
      wake.type = "button";
      wake.onclick = () => {
        el("nav").querySelector('[data-guide="tactics"]').click();
        content.querySelector(".mu-wake")?.scrollIntoView({block:"nearest"});
      };
      content.append(wake);
    } else {
      for (const [label, info] of [[name,char],["공통",book.common]]) {
        if (!info) continue;
        const notes = info.notes.filter(match);
        if (!notes.length && search.value) continue;
        content.append(node("h3", label + "  ·  " + notes.length + "건"));
        if (!search.value) content.append(node("p", info.summary));
        for (const [title, command, text] of notes) {
          const box = node("article","");
          box.append(node("b",title));
          if (command) box.append(node("small",command));
          box.append(node("p",text));
          content.append(box);
        }
      }
    }
    if (!content.childElementCount) content.append(node("p","검색 결과가 없습니다."));
  }
  window.SF6Guide = {update(payload) {
    if (!payload) return;
    const id = payload.latest_match?.id;
    const raw = last(payload);
    const player = payload.latest_match?.my_character || payload.viewer_profile?.character || "";
    if (matchId === id && previous === raw && mine === player) return;
    if (id !== matchId) {
      document.getElementById("match-mine").value = "";
      select.value = "";
      search.value = "";
    }
    mine = player;
    matchId = id;
    previous = raw;
    render();
  }};
  select.onchange = () => { search.value = ""; render(); };
  search.oninput = render;
  for (const btn of tabs) btn.onclick = () => {
    tab = btn.dataset.guide;
    search.value = "";
    render();
  };

  const api = () => window.pywebview?.api;
  let retry, attempts = 0, generation = 0;
  async function present() {
    const current = ++generation;
    clearTimeout(retry);
    panel.hidden = !prefs.viewer;
    if (!prefs.viewer) {
      attempts = 0;
      return;
    }
    el("load").hidden = Boolean(book);
    el("message").textContent = "공략 자료를 불러오는 중입니다.";
    el("retry").hidden = true;
    try {
      const chars = await load();
      if (current !== generation) return;
      if (select.options.length === 1) {
        for (const name of Object.keys(chars).sort((a,b) => a.localeCompare(b,"ko"))) {
          select.add(new Option(name,name));
        }
      }
      el("load").hidden = true;
      attempts = 0;
      render();
    } catch {
      if (current !== generation) return;
      const delay = [2, 5, 15, 30][Math.min(attempts++, 3)];
      el("message").textContent = "공략을 불러오지 못했습니다. " + delay + "초 후 자동으로 다시 시도합니다.";
      el("retry").hidden = false;
      retry = setTimeout(present, delay * 1000);
    }
  }
  el("retry").onclick = present;
  async function sync(save) {
    if (!api()?.guide_preferences || viewer.disabled) return;
    viewer.disabled = overlay.disabled = unverified.disabled = true;
    try {
      const next = save ? {viewer:viewer.checked,overlay:overlay.checked,unverified:unverified.checked}
        : await api().guide_preferences();
      if (save && !await api().set_guide_preferences(next.viewer,next.overlay,next.unverified)) throw Error();
      prefs = next;
      el("settings").hidden = false;
      el("status").textContent = save ? "설정을 저장했습니다." : "";
      void present();
    } catch {
      el("status").textContent = "설정을 적용하지 못했습니다. 다시 시도해 주세요.";
    } finally {
      viewer.checked = prefs.viewer;
      overlay.checked = prefs.overlay;
      unverified.checked = prefs.unverified === true;
      unverified.disabled = !prefs.overlay;
      viewer.disabled = overlay.disabled = false;
    }
  }
  viewer.onchange = overlay.onchange = unverified.onchange = () => sync(true);
  window.addEventListener("pywebviewready", () => sync(false));
  void sync(false);
})();
