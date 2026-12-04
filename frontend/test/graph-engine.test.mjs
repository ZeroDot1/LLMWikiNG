import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("../../static/js/graph-engine.js", import.meta.url), "utf8");
const { GraphEngine } = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);

function makeEngine() {
  const engine = Object.create(GraphEngine.prototype);
  Object.assign(engine, {
    nodes: [],
    edges: [],
    _nodeMap: new Map(),
    adjacency: new Map(),
    _edgeKeys: new Set(),
    _edgesByDirection: new Map(),
    view: { x: 0, y: 0, scale: 1 },
    canvas: { clientWidth: 800, clientHeight: 600, width: 800, height: 600 },
    _dpr: 1,
    sim: { alpha: 1 },
    fit() {},
  });
  return engine;
}

test("paginated nodes keep the same sizing and deterministic layout as initial nodes", () => {
  const engine = makeEngine();
  engine.setData({ nodes: [{ id: "a", label: "Alpha" }], edges: [] });
  const expected = engine._createNode({ id: "b", label: "Longer appended label" }, 1, 0);

  engine.appendData({ nodes: [{ id: "b", label: "Longer appended label" }], edges: [] });

  assert.equal(engine.nodes[1].x, expected.x);
  assert.equal(engine.nodes[1].y, expected.y);
  assert.equal(engine.nodes[1]._w, expected._w);
  assert.equal(engine.nodes[1]._h, expected._h);
  assert.equal(engine.nodes[1].opacity, 0);
});

test("pagination preserves adjacency and curves both directions when reverse edges arrive later", () => {
  const engine = makeEngine();
  engine.setData({
    nodes: [{ id: "a", label: "Alpha" }],
    edges: [{ from: "a", to: "b", relation: "entity" }],
  });
  assert.deepEqual([...engine.adjacency.get("b")], ["a"]);

  engine.appendData({
    nodes: [{ id: "b", label: "Beta" }],
    edges: [
      { from: "b", to: "a", relation: "entity" },
      { from: "a", to: "b", relation: "causal", color: "#f56c6c" },
    ],
  });

  assert.deepEqual([...engine.adjacency.get("b")], ["a"]);
  assert.equal(engine.edges.length, 3);
  assert.ok(engine.edges.slice(0, 2).every(edge => edge._bidir));
  assert.equal(engine.edges[2]._bidir, false);

  engine.appendData({ nodes: [], edges: [{ from: "b", to: "a", relation: "entity" }] });
  assert.equal(engine.edges.length, 3);
});

test("wheel zoom records user interaction so automatic fit cannot override it", () => {
  const engine = makeEngine();
  const listeners = new Map();
  engine.canvas = {
    addEventListener: (name, callback) => listeners.set(name, callback),
    getBoundingClientRect: () => ({ left: 0, top: 0 }),
  };
  engine._bindEvents();
  engine._userMoved = false;
  listeners.get("wheel")({
    preventDefault() {},
    deltaY: -1,
    clientX: 400,
    clientY: 300,
  });

  assert.equal(engine._userMoved, true);
});
