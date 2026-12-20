// Local dashboard only. No calls to OBS or remote sites.
"use strict";
window.SF6Matchups = ({node, read, signed, matches, frameQuery, render}) => {
  const el = id => document.getElementById("match-" + id);
  const mine = el("mine"), group = el("group"), filter = el("filter");
  const limit = 12;
  let roster, loading, attempts = 0, retry, currentName, automatic;
  let active, restore, expected;
  group.onchange = filter.onchange = render;
  mine.onchange = () => {
    const content = document.getElementById("guide-content");
    const items = [...content.querySelectorAll(".mu-detail")];
    if (!items.length && !content.querySelector(".mu-grid")) {
      render();
      return;
    }
    const first = items.findIndex(item => item.offsetTop + item.offsetHeight > content.scrollTop);
    restore = {
      count: items.length, open: items.map(item => item.open), top: content.scrollTop,
      first, offset: items[first]?.offsetTop - content.scrollTop,
      refs: content.querySelector(".mu-sources")?.open
    };
    render();
    const anchor = content.querySelectorAll(".mu-detail")[first];
    if (anchor || restore.top) content.scrollTop = anchor ? anchor.offsetTop - restore.offset : restore.top;
    restore = null;
  };

  function controls(tab, names, player, hasOpponent) {
    automatic = player;
    expected = names;
    const visible = hasOpponent && ["moves", "tactics"].includes(tab);
    el("tools").hidden = !visible;
    active = visible || (hasOpponent && tab === "summary");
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
    if (loading || !active || document.getElementById("guide-panel").hidden) return;
    clearTimeout(retry);
    loading = read("/ui/matchup-data.json").then(data => {
      if (!expected.every(name => data[name]) || !Object.values(data).every(c =>
          c.focus.length === 3 && c.focus.every(i => c.moves[i]?.length === 12) &&
          c.brief.length === 3 && c.variants && c.normals.length === 12 &&
          Array.isArray(c.multiHit) && c.normalHints &&
          c.normals.every(i => Number.isInteger(c.stats[c.moves[i][2]]?.[0])))) {
        throw Error("incomplete matchup data");
      }
      roster = data;
      attempts = 0;
    }).catch(() => { attempts += 1; }).finally(() => {
      loading = null;
      if (active) render();
    });
  }

  const frames = value => Number.isInteger(value) ? signed(value) + "F" : value || "—";
  function brief(content, c) {
    const [pressure, punish] = c.focus.map(i => c.moves[i]);
    const box = node("section", "", "mu-brief");
    box.append(node("h3", "이것만 기억하기"));
    const lines = [
      ["압박", c.brief[0] + " · 상대 " + frames(pressure[6])],
      ["반격", punish[1] + " " + frames(punish[6]) + " · " + c.brief[1]],
      ["주의", c.brief[2]]
    ];
    for (const [tag, text] of lines) {
      const line = node("p","");
      line.append(node("b",tag),node("span",text));
      box.append(line);
    }
    content.append(box);
  }

  // Variant numbers are attacker advantage. Keep the label, filters and advice in sync.
  function label(row, cases) {
    const [kind, title, command, startup,, , block, attr, cancel, defense, condition] = row;
    const part = node("div", "", "mu-move");
    const head = node("div", "", "mu-head");
    head.append(node("b", title), node("code", command));
    for (const [when, value] of cases || [["가드",block]]) {
      const tone = !Number.isInteger(value) ? "neutral" : value > 0 ? "plus" : value <= -4 ? "gap" : "neutral";
      head.append(node("span", when + " " + frames(value), "mu-" + tone));
    }
    const timing = row[11].includes("Alon(2)") ? "2타 시점 " : "발동 ";
    part.append(head, node("small", [kind, condition, startup !== "" && timing + startup + "F", attr,
      cancel && "캔슬 " + cancel, defense].filter(Boolean).join(" · ")));
    return part;
  }

  function normals(player) {
    if (!player) return [];
    const c = roster[player];
    return c.normals.map(i => {
      const [,title,cmd,speed,,,,,cancel] = c.moves[i];
      const [damage,range] = c.stats[cmd];
      // Honda's first active frame of standing HP hits airborne targets only (FAT).
      const grounded = c.id === "ehonda" && cmd === "5HP" ? 9 : speed;
      return {title,cmd,speed:grounded,damage,range,cancel,multi:c.multiHit.includes(cmd),hint:c.normalHints[cmd]};
    }).sort((a,b) => a.speed - b.speed || Number(a.cmd.endsWith("K")) - Number(b.cmd.endsWith("K")));
  }

  function punish(gap, buttons) {
    const legal = buttons.filter(b => b.speed <= gap);
    if (!legal.length) return "반격 창 " + gap + "F · 내 캐릭터를 선택하면 후보를 표시합니다.";
    const byRange = (a,b) => (b.range || 0) - (a.range || 0);
    const safe = legal.filter(b => b.speed === legal[0].speed).sort((a,b) =>
      Number(b.cancel.includes("C")) - Number(a.cancel.includes("C")) || byRange(a,b))[0];
    const power = [...legal].sort((a,b) => b.damage-a.damage || a.speed-b.speed || byRange(a,b))[0];
    const far = legal.filter(b => b.range).sort(byRange)[0];
    const lines = ["반격 창 " + gap + "F · 계산 후보"];
    for (const b of new Set([safe,power,far])) {
      if (!b) continue;
      const roles = [b === safe && "안정", b === power && "최대 기본 대미지", b === far && "긴 리치"];
      const facts = [b.speed + "F", gap === b.speed ? "최속 입력" : "여유 " + (gap - b.speed) + "F",
        b === power && b.damage + (b.multi ? " (전타 기준)" : ""), b.cancel && "캔슬 " + b.cancel];
      lines.push(roles.filter(Boolean).join("·") + "  " + b.cmd + " " + b.title + " / " + facts.filter(Boolean).join(" · "));
      if (b.hint) lines.push("↳ " + b.hint + " (FAT)");
    }
    return lines.join("\n");
  }

  function answer(value, opponent, buttons) {
    const speed = buttons[0]?.speed ?? 4;
    if (!Number.isInteger(value)) return "고정된 가드 수치가 없어 자동 계산에서 제외합니다.";
    if (value > 0) {
      const quick = normals(opponent)[0];
      const gap = quick.speed - value - 1;
      if (gap <= 0) return "상대 차례 · 최속 " + quick.cmd + "가 닿으면 계산상 빈틈이 없습니다. 가드를 유지하세요.";
      return "상대 차례 · 최속 " + quick.cmd + "(" + quick.speed + "F)까지 빈틈 " + gap +
        "F. 내 " + speed + "F 타격은 " + (gap + 1 < speed ? "늦습니다." :
          gap + 1 === speed ? "같은 프레임에 나옵니다." : "먼저 나옵니다.");
    }
    if (value === 0) return "동률입니다. 같은 발동이라면 거리와 판정에 따라 결과가 달라집니다.";
    if (-value < speed) return "내가 " + (-value) + "F 먼저 움직여도 " + speed + "F 기본기는 확정되지 않습니다.";
    return punish(-value,buttons);
  }

  function advice(box, index, name, buttons) {
    const c = roster[name], row = c.moves[index], cases = c.variants[index];
    for (const [when,value] of cases || [["",row[6]]]) {
      const result = node("strong", "", "mu-result");
      if (when) result.append(node("b", when + " " + frames(value) + "  "));
      result.append(document.createTextNode(answer(value,name,buttons)));
      box.append(result);
    }
    const notes = [];
    if (row[8]) notes.push("캔슬 주의 · 후속 입력 확인");
    if (c.normals.includes(index)) {
      if (c.multiHit.includes(row[2])) notes.push("다단기 · 대미지는 전타 적중 기준");
      if (c.normalHints[row[2]]) notes.push(c.normalHints[row[2]] + " (FAT)");
    } else if (row[4].includes(",") || row[11].includes("Alon(1)")) {
      notes.push("마지막 판정 확인");
    }
    if (row[0] === "필살기" || row[6] <= -4 || cases?.some(([,v]) => v <= -4)) notes.push("끝거리·늦은 가드 주의");
    if (notes.length) box.append(node("small",notes.join(" / "),"mu-caution"));
  }
  function tactics(content, opponent, c, buttons) {
    function card(title, index, tip, cls) {
      const row = c.moves[index], cases = c.variants[index];
      const section = node("article", "", "mu-card mu-" + cls);
      section.append(node("h3", title), label(row,cases), node("p",tip));
      advice(section,index,opponent,buttons);
      return section;
    }
    const [plus, punish, reversal] = c.focus;
    const stack = node("div", "", "mu-grid");
    stack.append(card("막고 반격", punish, c.punish, "punish"),
      card("압박을 막았다면", plus, c.pressure, "pressure"));
    const [kd,place,route,tip,source] = c.wakeup;
    const wake = node("article", "", "mu-card mu-wake");
    wake.append(node("h3","내가 잡혀서 다운됐다면"),
      node("b", place + " · " + (c.id === "zangief" ? "중립 잡기" : "앞잡기") + " 뒤 상대 +" + kd + "F"),
      node("p", "상대 선택  " + route), node("strong",tip,"mu-result"),
      node("small",(source ? "격투게임 블로그 かくぶろ" : "dood 잡기 후 상황표") + " · 외부 기록, 게임 내 재검증 필요"));
    stack.append(wake);
    const warning = c.id === "jp" ? "반격 자세를 예상하면 공격을 늦추고 동작이 끝나는 순간을 노립니다." :
      "기상에 쓸 자원이 있는지 봅니다. 가드로 유도했다면 모든 타격과 착지가 끝나는 지점을 확인하세요.";
    stack.append(card("상대 기상 시 경계할 기술", reversal, warning, "reversal"));
    content.append(stack);
  }

  function sources(content, c) {
    const source = c.wakeup[4];
    const refs = node("details","","mu-sources");
    refs.open = Boolean(restore?.refs);
    refs.append(node("summary","반격 기준과 출처 보기"),
      node("p","캡콤 표의 발동·가드·기본 대미지로 내 지상 기본기 12개를 비교합니다. 안정은 가장 빠른 기술, 최대는 기본기 한 번의 표기 대미지 기준입니다. 다단기는 전타를 가정하며 콤보, 보정, 강화 상태, 퍼니시 카운터는 계산에서 제외합니다."),
      node("p","긴 리치는 FAT에서 발동이 일치하는 후보의 사거리 첫 수치를 비교합니다. 혼다 서서 강펀의 지상 반격은 9F부터 계산합니다. 밀림과 상대 자세에 따라 헛칠 수 있습니다. 캔슬 C는 필살기, SA는 슈퍼 아츠, *는 조건부 표기입니다. 실측은 셋업 탭의 표시된 루트에 한합니다."),
      node("small","https://fullmeter.com/fatonline/"),
      node("small","https://www.streetfighter.com/6/ko-kr/character/" + c.id + "/frame"));
    if (c.id !== "arjun") refs.append(node("small","https://dood.gg/ja/ストリートファイター6/投げ後状況/"));
    if (source) refs.append(node("small","https://takukakugamer.com/" + source + "/"));
    content.append(refs);
  }
  function list(content, name, c, buttons, query) {
    const speed = buttons[0]?.speed || 4;
    const predicate = frameQuery(query);
    const rows = c.moves.flatMap((r,i) => {
      if (group.value && group.value !== r[0]) return [];
      const cases = c.variants[i];
      // Both filters must match the same guard situation, never opposite hits of one move.
      const selected = (cases || [["",r[6]]]).filter(([,n]) => {
        if (filter.value === "punish" && !(Number.isInteger(n) && n <= -speed)) return false;
        if (filter.value === "plus" && !(Number.isInteger(n) && n > 0)) return false;
        return !predicate || predicate(r[3],r[5],n);
      });
      if (!selected.length) return [];
      if (filter.value === "variant" && !cases) return [];
      if (filter.value === "inv" && !r[9]) return [];
      if (filter.value === "mid" && !r[7].includes("중단")) return [];
      if (filter.value === "low" && !r[7].includes("하단")) return [];
      const fields = [r[0],r[1],r[2],r[3]+"F",frames(r[5]),...selected.map(([,v]) => frames(v)),...r.slice(7)];
      if (r[10].includes("점프")) fields.push("j" + r[2]);
      if (cases) fields.push(...cases.map(pair => pair[0]));
      if (r[2].includes("홀드")) fields.push("모으기", "차지", "hold");
      return predicate || matches(fields,query,false) ? [{row:r,cases,i}] : [];
    });
    content.append(node("p", rows.length ? rows.length + "건 · 기술을 펼쳐 반격 후보를 확인하세요." :
      "조건에 맞는 기술이 없습니다. 분류 또는 상황을 전체로 바꿔 보세요.", "mu-count"));
    let shown = 0;
    const more = node("button","더 보기","mu-more");
    more.type = "button";
    content.append(more);
    function append(count) {
      for (const {row,cases,i} of rows.slice(shown, shown + count)) {
        const detail = node("details","","mu-detail");
        detail.open = Boolean(restore?.open[shown]);
        shown += 1;
        const heading = node("summary","");
        heading.append(label(row,cases));
        detail.append(heading, node("small",[row[11], row[4] && "공격 판정 " + row[4] + "F",
          "히트 " + frames(row[5])].filter(Boolean).join(" · ")));
        advice(detail,i,name,buttons);
        more.before(detail);
      }
      if (shown < rows.length) {
        more.textContent = "더 보기 · " + (rows.length - shown) + "건 남음";
      } else more.remove();
    }
    more.onclick = () => {
      const next = shown;
      append(limit);
      content.querySelectorAll(".mu-detail summary")[next]?.focus({preventScroll:true});
    };
    append(restore?.count || limit);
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
    const c = roster[name];
    if (tab === "summary") {
      brief(content,c);
      return;
    }
    const buttons = normals(mine.value || automatic);
    content.append(node("p","공격자 기준 · 별도 조건이 없으면 첫 지속, 일반 가드, 무캔슬 종료 · FAT 표기는 트레이닝 확인 필요","mu-rule"));
    if (tab === "moves") {
      content.append(node("small","한글 약칭과 원문 검색 가능 · [ ] 방향 모으기 · 홀드는 버튼 유지 · 주요 무적 구간만 표시"));
      list(content,name,c,buttons,query);
    } else tactics(content,name,c,buttons);
    sources(content,c);
    if (tab === "moves" && content.querySelector(".mu-detail")) {
      const top = node("button","↑ 목록 처음으로","mu-top");
      top.type = "button";
      top.onclick = () => {
        content.scrollTop = 0;
        content.querySelector(".mu-detail summary").focus({preventScroll:true});
      };
      content.append(top);
    }
  }
  return {controls, show};
};
