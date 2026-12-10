"""Write docs/index.html from the committed results (out/score.json, out/spend.json). The tool itself is the
React bundle docs/app.js; everything around it is generated here so a rebuild keeps the numbers honest."""

import html
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from btk import config as C  # noqa: E402
from btk.score import BLOCK_TYPES, ISSUE_TYPES  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REPO = "book-transition-kit"


def label(t):
    return (C.EXCEPTIONS.get(t) or C.BLOCKERS[t])[1]


def pct(x):
    return f"{100 * x:.1f}%"


def main():
    sc = json.loads((ROOT / "out" / "score.json").read_text())
    spend = json.loads((ROOT / "out" / "spend.json").read_text())
    runs = sc["runs"]
    final = [k for k in sorted(runs, key=int)]
    shown = runs["1"]
    b = sc["baseline"]["score"]
    s1 = shown["score"]
    n_acc = shown["summary"]["stats"]["accounts"]
    sent = shown["summary"]["stats"]["sent_to_claude"]
    truth_total = s1["caught"] + s1["missed"]
    hh = shown["summary"]
    money = hh["money"]
    total = sum(money.values())

    def row(name, sub, s):
        m = s["mapping"]
        return f"""
  <div class="rrow">
    <div class="who"><b>{name}</b><span>{sub}</span></div>
    <div class="stat"><b>{m["correct"]}</b><span>of {n_acc} accounts matched to the right owners</span></div>
    <div class="stat"><b>{m["wrong"]}</b><span>matched to the wrong owner</span></div>
    <div class="stat"><b>{s["caught"]}</b><span>of {truth_total} known issues caught</span></div>
    <div class="stat"><b>{s["false_flags"]}</b><span>false flags</span></div>
  </div>"""

    # signature visual: one bar per issue type, drawn to scale against the known count
    types = [t for t in ISSUE_TYPES + BLOCK_TYPES if s1["by_type"][t]["truth"]]
    types.sort(key=lambda t: -s1["by_type"][t]["truth"])
    mx = max(s1["by_type"][t]["truth"] for t in types)
    bars = []
    for t in types:
        r = s1["by_type"][t]
        br = b["by_type"][t]
        w = lambda v: f"{100 * v / mx:.3f}%"  # noqa: E731
        bars.append(
            f"""<li><span class="bl">{html.escape(label(t))}</span>
<span class="track" role="img" aria-label="{r["truth"]} known; {r["code"]} caught by code; {r["claude"]} caught with Claude; {r["missed"]} missed; {r["false"]} false flags">
<i class="b-code" style="width:{w(r["code"])}"></i><i class="b-claude" style="width:{w(r["claude"])}"></i><i class="b-miss" style="width:{w(r["missed"])}"></i></span>
<span class="bn"><b>{r["code"] + r["claude"]}</b>/{r["truth"]}<small>{" · " + str(r["false"]) + " false" if r["false"] else ""}</small></span>
<span class="bb">{br["code"] + br["claude"]}/{br["truth"]}</span></li>"""
        )
    per_run = "".join(
        f"<tr><td>Run {k}</td><td class='num'>{runs[k]['score']['mapping']['correct']}</td><td class='num'>{runs[k]['score']['mapping']['wrong']}</td>"
        f"<td class='num'>{runs[k]['score']['mapping']['unmapped']}</td><td class='num'>{runs[k]['score']['caught']}</td>"
        f"<td class='num'>{runs[k]['score']['missed']}</td><td class='num'>{runs[k]['score']['false_flags']}</td>"
        f"<td class='num'>{pct(runs[k]['score']['precision'])}</td><td class='num'>{pct(runs[k]['score']['recall'])}</td></tr>"
        for k in final
    )
    base_row = (
        f"<tr><td>Baseline (no Claude)</td><td class='num'>{b['mapping']['correct']}</td><td class='num'>{b['mapping']['wrong']}</td>"
        f"<td class='num'>{b['mapping']['unmapped']}</td><td class='num'>{b['caught']}</td><td class='num'>{b['missed']}</td>"
        f"<td class='num'>{b['false_flags']}</td><td class='num'>{pct(b['precision'])}</td><td class='num'>{pct(b['recall'])}</td></tr>"
    )
    ag = sc.get("agreement", {})
    agree = (
        f"<p class='note'>Across runs {', '.join(str(x) for x in ag['runs'])}, {ag['accounts_same_mapping']} of {ag['accounts']} accounts got the same owners every time, "
        f"and {ag['exceptions_in_all_runs']} of {ag['exceptions_in_any_run']} exceptions appeared in every run.</p>"
        if ag
        else ""
    )
    cost = spend["total"]
    final_cost = sum(x["cost"] for x in spend["batches"] if x.get("label", "").startswith("final"))
    n_final = len([x for x in spend["batches"] if x.get("label", "").startswith("final")])
    per_acct = final_cost / (n_final * sent) if n_final else 0

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Book Transition Kit</title>
<meta name="description" content="Moves an independent advisory firm's book to a new custodian. On a synthetic book of {n_acc} accounts, code plus Claude matched {s1["mapping"]["correct"]} accounts to the right owners (exact name join: {b["mapping"]["correct"]}) and caught {s1["caught"]} of {truth_total} known issues.">
<style>
.head h1{{margin:24px 0 12px}}
.head .lead{{max-width:52em;margin:0}}
.res{{margin:26px 0 0;border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;overflow:hidden}}
.rhead{{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:6px 20px;padding:16px 22px;border-bottom:1px solid var(--rule)}}
.rhead h2{{all:unset;font:300 21px/1.25 var(--serif)}}
.rhead p{{margin:0;font-size:14px;color:var(--ink-2)}}
.rrow{{display:grid;grid-template-columns:minmax(0,15em) repeat(4,minmax(0,1fr));gap:18px;align-items:start;padding:16px 22px}}
.rrow+.rrow{{border-top:1px solid var(--rule-soft)}}
.rrow .who b{{display:block;font:300 19px/1.2 var(--serif)}}
.rrow .who span,.stat span{{display:block;font-size:13px;color:var(--ink-2);line-height:1.35;margin-top:3px}}
.stat b{{font:300 34px/1 var(--serif);font-variant-numeric:tabular-nums}}
.rrow.us .stat b{{color:var(--green)}}
/* the workspace */
#app{{margin-top:22px;min-height:560px}}
.desk{{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:20px;align-items:start}}
.left{{display:grid;gap:20px;min-width:0}}
.card{{border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;padding:18px 20px;min-width:0}}
.card h2{{all:unset;display:block;font:500 15px/1.3 var(--sans)}}
.sub{{margin:4px 0 0;font-size:13.5px;color:var(--ink-2)}}
.frow{{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:8px;align-items:center;padding:12px 0;border-bottom:1px solid var(--rule)}}
.frow b{{display:block;font-weight:500;font-size:14.5px}}
.frow span{{display:block;font:12px/1.4 var(--mono);color:var(--ink-2);overflow-wrap:anywhere}}
.btn{{display:inline-flex;align-items:center;justify-content:center;min-height:36px;padding:0 14px;border-radius:999px;border:1px solid var(--ink);background:var(--ink);color:var(--paper);font:500 13.5px/1 var(--sans);cursor:pointer;text-decoration:none;white-space:nowrap}}
.btn.ghost{{background:#fff;color:var(--ink);border-color:var(--rule)}}
.btn.ghost:hover{{border-color:var(--ink)}}
.btn.go{{background:var(--green);border-color:var(--green);color:#fff;min-height:42px;padding:0 20px}}
.btn.go:hover{{background:var(--green-deep);border-color:var(--green-deep)}}
.btn.sm{{min-height:30px;padding:0 12px;font-size:12.5px}}
.files .btn.ghost[type=button]{{margin-top:12px}}
.vh{{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}}
.frow input:focus-visible+label,.frow label:focus-within{{outline:2px solid var(--green)}}
.err{{margin:10px 0 0;font-size:13.5px;border:1.5px solid var(--ink);border-radius:10px;padding:8px 12px}}
.prov{{display:flex;gap:8px;align-items:baseline;margin:12px 0 0;font-size:12.5px;color:var(--ink-2)}}
.prov i{{flex:none;width:7px;height:7px;border-radius:50%;background:var(--green);transform:translateY(-1px)}}
.tiles{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:12px}}
.tile{{background:#fff;border:1px solid var(--rule);border-radius:12px;padding:12px 14px}}
.tile b{{font:300 32px/1 var(--serif);font-variant-numeric:tabular-nums}}
.tile small{{font-size:13px;color:var(--ink-2)}}
.tile span{{display:block;font-size:13px;color:var(--ink-2);margin-top:4px}}
.money{{margin-top:16px}}
.money svg{{display:block;width:100%;height:28px;border-radius:6px;overflow:hidden}}
.money ul{{list-style:none;margin:10px 0 0;padding:0;display:grid;gap:4px;font-size:13.5px}}
.money li{{display:flex;align-items:center;gap:8px;margin:0}}
.money li b{{margin-left:auto;font-weight:500;font-variant-numeric:tabular-nums}}
.money li i{{width:12px;height:12px;border-radius:3px;flex:none}}
.m-in_kind{{fill:var(--green);background:var(--green)}}
.m-cash{{fill:var(--green-wash);background:var(--green-wash);border:1px solid var(--green)}}
.m-liquidate{{fill:#cfcdc6;background:#cfcdc6}}
.m-blocked{{fill:var(--ink);background:var(--ink)}}
.m-unmapped{{fill:#fff;background:#fff;border:1px dashed var(--ink)}}
.act{{display:flex;flex-wrap:wrap;align-items:center;gap:10px 14px;margin-top:16px}}
.queue{{background:#fff;padding:0;overflow:hidden}}
.qhead{{padding:18px 20px 0}}
.qbar{{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:center;justify-content:space-between;padding:14px 20px;border-bottom:1px solid var(--rule)}}
.qbar .seg{{margin:0}}
.seg{{display:flex;width:fit-content;max-width:100%;flex-wrap:wrap;gap:2px;padding:3px;border:1px solid var(--rule);border-radius:999px;background:#f7f7f5}}
.seg button{{min-height:32px;padding:0 12px;border:0;border-radius:999px;background:transparent;color:var(--ink-2);font:500 13.5px/1 var(--sans);cursor:pointer}}
.seg button span{{font-weight:400;opacity:.8}}
.seg button[aria-checked=true]{{background:var(--ink);color:var(--paper)}}
.tsel{{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--ink-2)}}
.tsel select{{max-width:15em;min-height:34px;font-size:13.5px}}
.items{{list-style:none;margin:0;padding:0;max-height:760px;overflow:auto}}
.item{{padding:14px 20px;border-bottom:1px solid var(--rule);margin:0}}
.item.done{{opacity:.6}}
.ihead{{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px}}
.ihead b{{font-weight:500;font-size:14.5px}}
.sev{{font:500 11px/1.6 var(--mono);padding:0 8px;border-radius:999px;border:1px solid var(--ink);white-space:nowrap}}
.sev-document{{background:var(--ink);color:var(--paper)}}
.sev-review{{border-style:dashed}}
.src{{margin-left:auto;font:11.5px/1.4 var(--mono);color:var(--ink-2)}}
.src-claude{{color:var(--green)}}
.ev{{margin:6px 0 0;font:12.5px/1.5 var(--mono);color:var(--ink);overflow-wrap:anywhere}}
.need{{margin:4px 0 0;font-size:13.5px;color:var(--ink-2)}}
.iact{{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:10px}}
.grow{{flex:1}}
.lnk{{all:unset;cursor:pointer;font-size:13px;color:var(--ink);text-decoration:underline;text-underline-offset:3px;overflow-wrap:anywhere}}
.lnk:focus-visible{{outline:2px solid var(--green);outline-offset:2px}}
.tag{{font:400 12px/1 var(--mono);border:1px solid var(--rule);border-radius:999px;padding:5px 8px;white-space:nowrap}}
.more{{padding:16px 20px;color:var(--ink-2);font-size:13.5px;margin:0}}
.detail{{padding:16px 20px 0}}
.dtop{{display:flex;justify-content:space-between;align-items:center;gap:10px}}
.detail h3{{margin:14px 0 0;font:400 24px/1.2 var(--serif)}}
.detail h4{{margin:18px 0 8px;font:500 13.5px/1.3 var(--sans)}}
.status{{display:inline-flex;align-items:center;min-height:28px;padding:0 12px;border-radius:999px;font:500 12px/1 var(--mono);letter-spacing:.04em;border:1px solid var(--ink);white-space:nowrap}}
.s-ready,.s-approved{{background:var(--green-wash);border-color:var(--green-wash);color:var(--green)}}
.s-documents{{background:var(--ink);color:var(--paper)}}
.s-review{{border-style:dashed}}
.sides{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
.kv{{list-style:none;margin:0;padding:0;display:grid;gap:8px}}
.kv li{{margin:0;border:1px solid var(--rule);border-radius:10px;padding:10px 12px;background:#f7f7f5;font-size:13px;display:grid;gap:2px;min-width:0}}
.kv li b{{font-weight:500;font-size:13.5px;overflow-wrap:anywhere}}
.kv li span{{color:var(--ink-2);overflow-wrap:anywhere}}
.kv .banner{{margin-top:16px;font-size:14px;color:var(--ink-2);border:1px solid var(--line, #ddd);border-radius:8px;padding:8px 12px;max-width:44em}}
.banner b{{letter-spacing:.06em;font-size:12px;margin-right:8px;color:var(--ink)}}
.note{{color:var(--ink)}}
.detail .items{{max-height:none;margin:0 -20px}}
.empty{{padding:48px 20px;text-align:center;color:var(--ink-2)}}
/* below the tool */
.layout{{display:grid;grid-template-columns:minmax(0,1fr) 270px;gap:56px;align-items:start;margin-top:16px}}
.side{{position:sticky;top:24px;margin-top:64px;display:grid;gap:22px;font-size:14px;color:var(--ink-2)}}
.side h3{{margin:0 0 6px;font:500 13px/1.3 var(--sans);color:var(--ink)}}
.side p{{margin:0}}
.side nav a{{display:block;padding:5px 0;color:var(--ink-2);text-decoration:none;border-bottom:1px solid var(--rule-soft)}}
.side nav a:hover{{color:var(--ink)}}
.side pre{{font-size:12px;margin:6px 0 0;white-space:pre-wrap}}
.content section{{scroll-margin-top:16px}}
.point{{font-size:17px;max-width:42em;margin:0 0 18px}}
.bars{{list-style:none;margin:8px 0 0;padding:0;display:grid;gap:8px}}
.bars li{{display:grid;grid-template-columns:minmax(0,15em) minmax(0,1fr) 6.5em 3.5em;gap:12px;align-items:center;margin:0;font-size:13.5px}}
.bars .bh{{color:var(--ink-2);font-size:12.5px}}
.track{{display:flex;height:14px}}
.track i{{display:block;height:100%}}
.b-code{{background:var(--green)}}
.b-claude{{background:var(--green-deep)}}
.b-miss{{box-shadow:inset 0 0 0 1.5px var(--ink)}}
.bn{{font-variant-numeric:tabular-nums}}
.bn b{{font-weight:500}}
.bn small{{display:block;font-size:11.5px;color:var(--ink-2)}}
.bb{{color:var(--ink-2);font-variant-numeric:tabular-nums}}
.blegend{{display:flex;flex-wrap:wrap;gap:6px 18px;margin:14px 0 0;font-size:13px;color:var(--ink-2)}}
.blegend span{{display:inline-flex;align-items:center;gap:7px}}
.blegend i{{width:12px;height:12px;border-radius:2px}}
.steps{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}}
.step{{border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;padding:16px 18px}}
.step h3{{margin:0 0 6px;font:400 20px/1.25 var(--serif)}}
.step p{{margin:0;font-size:14.5px;color:var(--ink-2)}}
.note{{color:var(--ink-2);font-size:15px;max-width:44em;margin-top:14px}}
ul.lim{{margin:0;padding-left:20px;max-width:46em}}
ul.lim li{{margin-bottom:10px}}
@media (max-width:1000px){{
 .layout{{grid-template-columns:minmax(0,1fr);gap:0}}
 .side{{position:static;margin-top:48px}}
 .rrow{{grid-template-columns:repeat(2,minmax(0,1fr))}}
 .rrow .who{{grid-column:1/-1}}
}}
@media (max-width:900px){{.desk{{grid-template-columns:minmax(0,1fr)}}}}
@media (max-width:640px){{
 .frow{{grid-template-columns:1fr 1fr}}
 .frow>div{{grid-column:1/-1}}
 .sides{{grid-template-columns:minmax(0,1fr)}}
 .steps{{grid-template-columns:minmax(0,1fr)}}
 .bars li{{grid-template-columns:minmax(0,1fr) auto;gap:4px 12px}}
 .bars .track{{grid-column:1/-1;grid-row:2}}
 .bars .bb{{display:none}}
 .bars .bh{{display:none}}
 .qbar{{padding:12px 16px}}
 .item{{padding:14px 16px}}
}}
</style>
</head>
<body>
<main>
<div class="head">
  <h1>Book Transition Kit</h1>
  <p class="lead">A firm moving to a new custodian hands over two exports: its CRM and its current custodian's positions. This kit matches every account to a household and its owners, resolves every holding, checks what blocks the transfer, and queues each problem for a person with the document or action that clears it. Nothing reaches the load file until a person approves it.</p>
  <p class="banner"><b>SYNTHETIC DATA</b> Every household, person and account on this page is made up. The securities and the firm sizing are real.</p>
</div>

<section class="res" aria-labelledby="res-h">
  <div class="rhead"><h2 id="res-h">Same {n_acc} accounts, same known issues</h2><p>Synthetic book with {truth_total} issues planted at known places</p></div>
  {row("Exact name join", "Code rules only, no model", b)}
  <div class="rrow us">
    <div class="who"><b>Code plus Claude</b><span>Claude reads only the {sent} accounts code could not settle; code checks every quote</span></div>
    <div class="stat"><b>{s1["mapping"]["correct"]}</b><span>of {n_acc} accounts matched to the right owners</span></div>
    <div class="stat"><b>{s1["mapping"]["wrong"]}</b><span>matched to the wrong owner</span></div>
    <div class="stat"><b>{s1["caught"]}</b><span>of {truth_total} known issues caught</span></div>
    <div class="stat"><b>{s1["false_flags"]}</b><span>false flags</span></div>
  </div>
</section>

<div id="app" aria-live="polite"><div class="empty">Loading the sample book...</div></div>

<div class="layout">
<div class="content">
  <section id="why">
  <h2>Why start with the two exports</h2>
  <p class="point">Every firm that moves custodians re-papers every account. The work that stalls a move is not the transfer form; it is finding, household by household, the name that does not match, the IRA with no beneficiary, the trust with no certification, and the fund the new custodian will not hold. Those are cheap to fix in week one and expensive to find on the rejected transfer.</p>
  </section>

  <section id="checks">
  <h2>What it caught, by issue</h2>
  <p class="note">Run 1, the run the tool above replays. Each bar is the known count for that issue; filled is caught, outlined is missed. The right column is the exact name join on its own.</p>
  <ul class="bars">
  <li><span class="bh">Issue</span><span class="bh"></span><span class="bh">Caught</span><span class="bh">Join only</span></li>
  {"".join(bars)}
  </ul>
  <div class="blegend"><span><i class="b-code"></i>Caught by code</span><span><i class="b-claude"></i>Caught on an account Claude matched, or by Claude reading text</span><span><i class="b-miss"></i>Missed</span></div>
  </section>

  <section id="runs">
  <h2>Every run</h2>
  <div class="scroll"><table>
  <thead><tr><th></th><th class="num">Right owners</th><th class="num">Wrong owner</th><th class="num">Not matched</th><th class="num">Caught</th><th class="num">Missed</th><th class="num">False flags</th><th class="num">Precision</th><th class="num">Recall</th></tr></thead>
  <tbody>{base_row}{per_run}</tbody></table></div>
  {agree}
  </section>

  <section id="how">
  <h2>How it works</h2>
  <div class="steps">
    <div class="step"><h3>1. Read both exports</h3><p>The CRM contact export (people, trusts, companies, households, beneficiaries, notes) and the custodian position export (account titles, registration, address, every position).</p></div>
    <div class="step"><h3>2. Code first</h3><p>Fixed rules read the account title, join names exactly, and resolve every holding against OpenFIGI records: money market funds sold to cash, fractional shares paid as cash in lieu, and annuities, alternatives, foreign ordinaries, advisor-only funds and CUSIP-less CDs blocked.</p></div>
    <div class="step"><h3>3. Claude on what code cannot settle</h3><p>{sent} of {n_acc} accounts: names that do not join, titles printed last name first, custodian notes on a position, and IRAs whose owner has a CRM note. Claude returns the exact title text and CRM text it relied on; code rejects any answer whose quote is not there.</p></div>
    <div class="step"><h3>4. A person approves</h3><p>Every exception carries its evidence and the document or action that clears it. A household goes into the load file only when every exception on it is approved.</p></div>
  </div>
  </section>

  <section id="firm">
  <h2>The firm it is sized on</h2>
  <p class="point">The synthetic book is sized from the Form ADV of a real New York independent adviser with client assets at Schwab: about $472M in regulatory assets, 948 accounts, 192 individual and 98 high net worth clients. The book keeps that mix: {hh["households"]} matched households holding {"$" + format(round(total / 1e6, 1), ".1f") + "M"}. The firm is not named and none of its clients are modeled.</p>
  </section>

  <section id="limits">
  <h2>Limits</h2>
  <ul class="lim">
    <li>The book is synthetic. Issues were planted at set rates, so these scores measure the pipeline against known answers, not a real firm's error rate.</li>
    <li>Rules for what the receiving custodian will hold (advisor-only funds, foreign ordinaries) are stated assumptions in the code, not any custodian's actual policy.</li>
    <li>Prices are public closing quotes from December 2026; Treasuries and CDs are valued at par.</li>
    <li>The Claude step runs offline. In this page its answers are replayed from the recorded run and checked again in your browser. A changed account with no recorded answer waits for a person.</li>
    <li>Precision and recall here count the {len(ISSUE_TYPES)} account issues and {len(BLOCK_TYPES)} blocking position types. Money market sales and fractional shares are fixed treatments, not exceptions.</li>
  </ul>
  </section>
</div>

<aside class="side" aria-label="About this build">
  <nav aria-label="On this page"><a href="#app">The workspace</a><a href="#checks">What it caught</a><a href="#runs">Every run</a><a href="#how">How it works</a><a href="#firm">The firm it is sized on</a><a href="#limits">Limits</a></nav>
  <div><h3>Data</h3><p>Every person, address and account is synthetic and labeled so in the file names. Holdings are real securities resolved on the OpenFIGI API; Treasury CUSIPs come from Treasury auction data. Firm sizing comes from SEC Form ADV data. Ground truth for every planted issue is in data/truth.jsonl.</p><p>The CRM file follows the household name and household title columns in <a href="https://help.wealthbox.com/hc/en-us/articles/29980448521627-How-do-I-import-Contacts">Wealthbox contact import guidance</a>. The custodian file is modeled on a Schwab Advisor Center export, as described in <a href="https://help.wealthbox.com/hc/en-us/articles/29980346363163-How-can-I-migrate-data-from-Schwab-Advisor">this migration guide</a>; the exact column set is an assumption.</p></div>
  <div><h3>Cost</h3><p>Claude calls for everything recorded cost ${cost:.2f} through the Message Batches API{f", about ${per_acct:.3f} per account per run" if per_acct else ""}.</p></div>
  <div><h3>Run it yourself</h3><p>Python 3.12 and Node 22 or later.</p><pre>pip install -r requirements.txt
python scripts/assemble.py
npm ci &amp;&amp; npm test</pre></div>
  <div><a class="pill" href="https://github.com/pg2342-hub/{REPO}">Code on GitHub</a></div>
</aside>
</div>
</main>
<script type="module" src="app.js"></script>
</body>
</html>
"""
    for bad in ("\u2014", "\u2013"):
        page = page.replace(bad, ", ")
    out = ROOT / "docs" / "index.html"
    out.write_text(page)
    (ROOT / "docs" / ".nojekyll").write_text("")
    subprocess.run([sys.executable, str(ROOT / "scripts/demo_chrome.py"), str(out), "--repo", REPO], check=True)


if __name__ == "__main__":
    main()
