"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const web = path.join(__dirname, "../../src/sf6viewer/interfaces/web");
const source = fs.readFileSync(path.join(web, "broadcast.js"), "utf8");
const flush = () => new Promise(setImmediate);

function harness() {
  const nodes = {};
  const node = (id) => nodes[id] ??= {
    dataset: {}, hidden: true,
    setAttribute(key, value) { this[key] = value; },
    addEventListener(key, handler) { this[key] = handler; },
    querySelector(tag) { return node(id + " " + tag); }
  };
  const row = () => ({active:true, seconds:32, rate:8.3, drop:0});
  const state = {state:"ok", scene:"rank", fps:60, auto:{running:true,at:"20:31:00",reason:"training"},
    outputs:{cz:row(),yt:row(),vertical:row()}};
  const calls = [];
  const api = {
    broadcast_status: async () => structuredClone(state),
    broadcast_scene: async (key,expected) => {
      calls.push([key,expected]);
      state.scene = key;
      return {...state, action:"changed"};
    }
  };
  let tick;
  vm.runInNewContext(source, {
    window:{pywebview:{api},addEventListener(){}},
    document:{getElementById:node},
    clearTimeout(){},setTimeout(fn){tick = fn;return 1;}
  });
  return {state,calls,node,tick:()=>tick()};
}

test("warn only while an output with uncertain continuity is active", async () => {
  const {node,calls,state,tick}=harness();
  await flush();
  state.auto.unverified = ["yt"];
  await tick();
  assert.match(node("cast-alert").textContent,/유튜브 가로 자동 종료 해제/);
  state.outputs.yt.active = false;
  await tick();
  assert.doesNotMatch(node("cast-alert").textContent,/자동 종료 해제/);
  assert.deepEqual(calls,[]);
});

test("desktop panel only, no OBS overlay controls", () => {
  assert.doesNotMatch(fs.readFileSync(path.join(web, "obs.html"), "utf8"),/broadcast|cast-game/);
  vm.runInNewContext(source, {
    window:{addEventListener(){}},document:{getElementById:()=>({})}
  });
});

test("status refreshes without switching and reports outages even when collapsed", async () => {
  const {node,calls,state,tick}=harness();
  await flush();
  assert.equal(node("cast-body").hidden,false);
  assert.match(node("cast-summary").textContent,/3\/3/);
  assert.match(node("cast-auto").textContent,/트레이닝/);
  node("cast-toggle").click();
  state.outputs.vertical.active=false;
  state.outputs.cz.drop=2;
  state.outputs.yt.reconnect=true;
  await tick();
  assert.equal(node("cast-body").hidden,true);
  assert.match(node("cast-alert").textContent,/드롭 발생.*재연결 중.*세로 연결 안 됨/);
  state.state="offline";
  await tick();
  assert.equal(node("cast-game").disabled,true);
  assert.equal(node("cast-alert").hidden,false);
  assert.deepEqual(calls,[]);
});

test("manual click passes expected scene once and studio mode blocks changes", async () => {
  const {node,calls,state,tick}=harness();
  await flush();
  assert.equal(node("cast-rank").disabled,true);
  node("cast-game").click();
  node("cast-game").click();
  await flush();
  assert.deepEqual(calls,[["game","rank"]]);
  assert.match(node("cast-scene").textContent,/전체화면/);
  state.studio=true;
  await tick();
  assert.equal(node("cast-rank").disabled,true);
  assert.equal(node("cast-game").disabled,true);
});

test("viewer waits quietly with OBS idle and warns before closing a paired session",async()=>{
  const {node,state,tick}=harness();
  await flush();
  state.auto={running:false,viewer:"idle"};
  for(const row of Object.values(state.outputs)) row.active=false;
  await tick();
  await tick();
  assert.equal(node("cast-alert").hidden,true);
  assert.match(node("cast-hint").textContent,/분석하지 않습니다/);
  state.auto={running:true,viewer:"live",paired:true};
  for(const row of Object.values(state.outputs)) row.active=true;
  await tick();
  assert.match(node("cast-hint").textContent,/방송을 중단한 뒤/);
  assert.match(node("cast-auto").textContent,/뷰어 자동 전환 중/);
});

test("custom scene-only setup omits warnings for unconfigured YouTube outputs", async () => {
  const {node, state, tick} = harness();
  await flush();
  state.custom = true;
  state.switch = true;
  delete state.outputs.yt;
  delete state.outputs.vertical;
  await tick();
  assert.match(node("cast-summary").textContent, /1\/1/);
  assert.equal(node("cast-yt").hidden, true);
  assert.equal(node("cast-vertical").hidden, true);
  assert.equal(node("cast-alert").hidden, true);
  assert.equal(node("cast-game").disabled, false);
});

test("simulcast-only mode and disabled installs never offer scene changes", async () => {
  const {node, state, tick, calls} = harness();
  await flush();
  state.switch = false;
  state.scene = "other";
  state.auto.running = false;
  await tick();
  for (const key of ["cast-game", "cast-rank"]) {
    assert.equal(node(key).hidden, true);
    assert.equal(node(key).disabled, true);
    node(key).click();
  }
  assert.equal(node("cast-alert").hidden, true);
  state.state = "disabled";
  await tick();
  assert.equal(node("broadcast").hidden, true);
  assert.deepEqual(calls, []);
});
