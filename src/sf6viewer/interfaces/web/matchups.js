// Local dashboard only. No calls to OBS or remote sites.
"use strict";
window.SF6Matchups = ({node, read, signed, matches, render}) => {
  const el = id => document.getElementById("match-" + id);
  const mine = el("mine"), group = el("group"), filter = el("filter");
  const limit = 12;
  let roster, loading, attempts = 0, retry, currentName, automatic;
  for (const control of [mine, group, filter]) control.onchange = render;

  function controls(tab, names, player, hasOpponent) {
    automatic = player;
    const visible = hasOpponent && ["moves", "tactics"].includes(tab);
    el("tools").hidden = !visible;
    if (!visible) {
      clearTimeout(retry);
      return;
    }
    if (!mine.options.length) {
      mine.add(new Option("", ""));
      for (const name of names.sort((a,b) => a.localeCompare(b,"ko"))) mine.add(new Option(name,name));
    }
    mine.options[0].textContent = player ? "자동 · " + player : "선택 안 함 · 4F 기준";
    el("group-label").hidden = el("filter-label").hidden = tab !== "moves";
  }

  function load() {
    if (loading || el("tools").hidden || document.getElementById("guide-panel").hidden) return;
    clearTimeout(retry);
    loading = read("/ui/matchup-data.json").then(data => {
      if (![...mine.options].slice(1).every(o => data[o.value]?.moves?.length &&
          data[o.value].focus?.length === 3 && data[o.value].normals?.length === 12)) {
        throw Error("incomplete matchup data");
      }
      roster = data;
      attempts = 0;
    }).catch(() => { attempts += 1; }).finally(() => {
      loading = null;
      if (!el("tools").hidden) render();
    });
  }

  const frames = value => Number.isInteger(value) ? signed(value) + "F" : value || "—";
  function label(row) {
    const [kind, title, command, startup,, , block, attr, cancel, defense, condition] = row;
    const part = node("div", "", "mu-move");
    const head = node("div", "", "mu-head");
    head.append(node("b", title), node("code", command));
    if (Number.isInteger(block)) {
      head.append(node("span", "가드 " + frames(block), block > 0 ? "mu-plus" : block <= -4 ? "mu-gap" : "mu-neutral"));
    } else head.append(node("span", "가드 " + frames(block), "mu-neutral"));
    const timing = row[11].includes("Alon(2)") ? "2타 시점 " : "발동 ";
    part.append(head, node("small", [kind, condition, startup !== "" && timing + startup + "F", attr,
      cancel && "캔슬 " + cancel, defense].filter(Boolean).join(" · ")));
    return part;
  }

  // Only uncharged, non-chain ground normals; first active frame at point blank.
  function normals(player) {
    if (!player) return [];
    const c = roster[player];
    return c.normals.map(i => c.moves[i]).filter(r => Number.isInteger(r[3]))
      .sort((a,b) => a[3] - b[3] || Number(a[2].endsWith("K")) - Number(b[2].endsWith("K")));
  }
  function answer(row, buttons) {
    const gap = -row[6];
    const speed = buttons[0]?.[3] ?? 4;
    if (!Number.isInteger(row[6])) return "가드 수치가 고정되지 않아 반격 후보를 계산하지 않습니다.";
    if (gap < 0) return "상대가 먼저 움직입니다. 다음 타격을 우선 막고 거리를 확인하세요.";
    if (gap === 0) return "동률입니다. 같은 발동이라면 거리와 판정에 따라 결과가 달라집니다.";
    if (gap < speed) return "내가 " + gap + "F 먼저 움직여도 " + speed + "F 기본기는 확정되지 않습니다.";
    const legal = buttons.filter(r => r[3] <= gap);
    const quick = legal[0];
    const heavier = legal.filter(r => /^[25][MH]P$/.test(r[2]) && r[3] > speed)
      .sort((a,b) => Number(b[2].startsWith("5")) - Number(a[2].startsWith("5")) || b[3] - a[3])[0];
    const picks = [quick,heavier].filter(Boolean).map(r => r[2] + " " + r[1] + " " + r[3] + "F");
    return "반격 창 " + gap + "F" + (gap === speed ? " · 최속 입력" : "") +
      (picks.length ? "  /  " + picks.join(" 또는 ") : " · 내 캐릭터를 선택하면 후보를 표시합니다.");
  }
  function pressure(row, opponent, buttons) {
    const speed = buttons[0]?.[3] ?? 4;
    const quick = normals(opponent)[0];
    const gap = quick[3] - row[6] - 1;
    if (gap <= 0) return "최속 " + quick[2] + "가 닿으면 계산상 빈틈이 없습니다. 가드를 유지하세요.";
    return "상대가 최속 " + quick[2] + "(" + quick[3] + "F)를 누르면 빈틈 " + gap +
      "F. 내 " + speed + "F 타격은 " + (gap + 1 < speed ? "늦습니다." :
        gap + 1 === speed ? "같은 프레임에 나옵니다." : "먼저 나옵니다.");
  }
  function card(title, row, tip, result, cls) {
    const section = node("article", "", "mu-card mu-" + cls);
    section.append(node("h3", title), label(row), node("p",tip));
    if (result) section.append(node("strong", result, "mu-result"));
    return section;
  }
  function tactics(content, opponent, c, buttons) {
    const [plus, punish, reversal] = c.focus.map(i => c.moves[i]);
    const stack = node("div", "", "mu-grid");
    stack.append(card("막고 반격", punish, c.punish, answer(punish,buttons), "punish"),
      card("압박을 막았다면", plus, c.pressure, pressure(plus,opponent,buttons), "pressure"));
    const [kd,place,route,tip,source] = c.wakeup;
    const wake = node("article", "", "mu-card mu-wake");
    wake.append(node("h3","내가 잡혀서 다운됐다면"),
      node("b", place + " · " + (c.id === "zangief" ? "중립 잡기" : "앞잡기") + " 뒤 상대 +" + kd + "F"),
      node("p", "상대 선택  " + route), node("strong",tip,"mu-result"),
      node("small",(source ? "격투게임 블로그 かくぶろ" : "dood 잡기 후 상황표") + " · 외부 기록, 게임 내 재검증 필요"));
    stack.append(wake);
    const warning = c.id === "jp" ? "반격 자세를 예상하면 공격을 늦추고 동작이 끝나는 순간을 노립니다." :
      "기상에 쓸 자원이 있는지 봅니다. 가드로 유도했다면 모든 타격과 착지가 끝나는 지점을 확인하세요.";
    stack.append(card("상대 기상 시 경계할 기술", reversal, warning,
      reversal[6] < 0 ? answer(reversal,buttons) : "가드 수치만으로 반격을 정할 수 없습니다.", "reversal"));
    content.append(stack);
    const refs = node("details","","mu-sources");
    refs.append(node("summary","수치 기준과 출처 보기"),
      node("p","가드 수치는 공격자 기준이며, 기본기 후속은 양쪽 모두 최속·사거리 안·무캔슬을 가정했습니다. 기상 루트와 예상 반격은 플레이어가 실제로 사용한 기술의 분석 결과가 아닙니다."),
      node("small","https://www.streetfighter.com/6/ko-kr/character/" + c.id + "/frame"));
    if (c.id !== "arjun") refs.append(node("small","https://dood.gg/ja/ストリートファイター6/投げ後状況/"));
    if (source) refs.append(node("small","https://takukakugamer.com/" + source + "/"));
    content.append(refs);
  }
  function list(content, name, c, buttons, query) {
    const speed = buttons[0]?.[3] || 4;
    const rows = c.moves.filter(r => {
      if (group.value && group.value !== r[0]) return false;
      const block = r[6];
      if (filter.value === "punish" && !(Number.isInteger(block) && block <= -speed)) return false;
      if (filter.value === "plus" && !(Number.isInteger(block) && block > 0)) return false;
      if (filter.value === "inv" && !r[9]) return false;
      if (filter.value === "mid" && !r[7].includes("중단")) return false;
      if (filter.value === "low" && !r[7].includes("하단")) return false;
      return matches([r[0],r[1],r[2],r[3]+"F",frames(r[5]),frames(block),...r.slice(7)],query,false);
    });
    content.append(node("p", rows.length ? rows.length + "건 · 기술을 펼치면 판정과 반격 후보를 확인할 수 있습니다." :
      "조건에 맞는 기술이 없습니다. 분류 또는 상황을 전체로 바꿔 보세요.", "mu-count"));
    let shown = 0;
    const more = node("button","더 보기","mu-more");
    more.type = "button";
    function append() {
      more.remove();
      for (const row of rows.slice(shown, shown + limit)) {
        const detail = node("details","","mu-detail");
        const heading = node("summary","");
        heading.append(label(row));
        const result = Number.isInteger(row[6]) && row[6] > 0
          ? pressure(row,name,buttons) : answer(row,buttons);
        detail.append(heading, node("small",[row[11], row[4] && "공격 판정 " + row[4] + "F",
          "히트 " + frames(row[5])].filter(Boolean).join(" · ")), node("p",result,"mu-result"));
        content.append(detail);
      }
      shown += limit;
      if (shown < rows.length) {
        more.textContent = "더 보기 · " + (rows.length - shown) + "건 남음";
        content.append(more);
      }
    }
    more.onclick = append;
    append();
  }
  function show(content,name,tab,query) {
    if (name !== currentName) {
      group.value = filter.value = "";
      currentName = name;
    }
    if (!roster) {
      if (!attempts) {
        content.append(node("p","실전 대응 자료를 불러오는 중입니다."));
        load();
      } else {
        clearTimeout(retry);
        const btn = node("button","다시 시도","mu-more");
        btn.type = "button";
        btn.onclick = load;
        content.append(node("p","자료를 읽지 못해 잠시 후 다시 시도합니다."),btn);
        retry = setTimeout(load,Math.min(30000,attempts * 2000));
      }
      return;
    }
    const buttons = normals(mine.value || automatic);
    content.append(node("p","공격자 기준 · 첫 지속, 일반 가드, 추가타·캔슬 없이 종료한 경우입니다. 닿는 거리에서만 반격이 성립합니다.","mu-rule"));
    if (tab === "moves") {
      content.append(node("small","공식 표의 파생·단계별 수치입니다. 한국어는 검색용 약칭이며 무적 표기는 주요 구간만 표시합니다. 모으기는 [ ]로 표시합니다."));
    }
    if (tab === "tactics") tactics(content,name,roster[name],buttons);
    else list(content,name,roster[name],buttons,query);
  }
  return {controls, show};
};
