// The browser's rules (web/src/rules.ts) must give the same result as the Python pipeline (btk/core.py)
// on the sample book: same exceptions, same household statuses, same load file, same baseline.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { indexSecurities, readCsv, run } from "../web/src/rules.ts";

const R = new URL("..", import.meta.url).pathname;
const read = (p: string) => readFileSync(R + p, "utf8");
const crm = readCsv(read("data/sample_crm_contacts_SYNTHETIC.csv"));
const pos = readCsv(read("data/sample_custodian_positions_SYNTHETIC.csv"));
const secs = indexSecurities(JSON.parse(read("data/securities.json")));
const answers = JSON.parse(read("docs/data/answers.json"));
const py = JSON.parse(read("out/result.json"));
const score = JSON.parse(read("out/score.json"));

function close(a: unknown, b: unknown, path = ""): void {
  if (typeof a === "number" && typeof b === "number") {
    assert.ok(Math.abs(a - b) < 0.011, `${path}: ${a} vs ${b}`);
    return;
  }
  if (a && b && typeof a === "object" && typeof b === "object") {
    const ka = Object.keys(a).sort(), kb = Object.keys(b).sort();
    assert.deepEqual(ka, kb, `${path}: keys differ`);
    for (const k of ka) close((a as any)[k], (b as any)[k], `${path}.${k}`);
    return;
  }
  assert.equal(a, b, path);
}

test("pipeline with the recorded Claude run matches Python", () => {
  const ts = run(crm, pos, answers, secs, true);
  close(ts.summary, py.summary, "summary");
  close(ts.households, py.households, "households");
  close(ts.exceptions, py.exceptions, "exceptions");
});

test("load file matches Python byte for byte", () => {
  const ts = run(crm, pos, answers, secs, true);
  const rows = readCsv(read("out/load_file.csv"));
  assert.equal(ts.load.length, rows.length);
  ts.load.forEach((r, i) => {
    for (const k of Object.keys(rows[i])) assert.equal(String(r[k]), rows[i][k], `row ${i} ${k}`);
  });
});

test("baseline (no Claude) matches Python", () => {
  const ts = run(crm, pos, {}, secs, false);
  close(ts.summary, score.baseline.summary, "baseline");
});
