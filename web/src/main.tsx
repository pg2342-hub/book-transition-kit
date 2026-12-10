import { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { BLOCKERS, EXCEPTIONS, indexSecurities, readCsv, run, titleText, type Exc, type Result, type Row, type Sec } from "./rules.ts";

const CRM_FILE = "data/sample_crm_contacts_SYNTHETIC.csv";
const POS_FILE = "data/sample_custodian_positions_SYNTHETIC.csv";

type Book = { crm: Row[]; pos: Row[]; crmName: string; posName: string; sample: boolean };
type Decision = "approved" | "requested";

const usd = (v: number) => "$" + Math.round(v).toLocaleString("en-US");
const usdM = (v: number) => "$" + (v / 1e6).toFixed(1) + "M";
const label = (t: string) => (EXCEPTIONS[t] ?? BLOCKERS[t])[1];
const STATUS: Record<string, string> = { ready: "Ready day one", documents: "Waiting on documents", review: "Needs review" };

function useStored(key: string) {
  const [state, setState] = useState<Record<string, Decision>>(() => {
    try {
      return JSON.parse(localStorage.getItem(key) || "{}");
    } catch {
      return {};
    }
  });
  useEffect(() => {
    try {
      setState(JSON.parse(localStorage.getItem(key) || "{}"));
    } catch {
      setState({});
    }
  }, [key]);
  const set = (next: Record<string, Decision>) => {
    setState(next);
    try {
      localStorage.setItem(key, JSON.stringify(next));
    } catch {
      /* private mode: keep it in memory */
    }
  };
  return [state, set] as const;
}

function withDecision(dec: Record<string, Decision>, id: string, v: Decision | undefined) {
  const next = { ...dec };
  if (v) next[id] = v;
  else delete next[id];
  return next;
}

function download(name: string, text: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function csvOf(rows: Record<string, string | number>[]) {
  if (!rows.length) return "";
  const cols = Object.keys(rows[0]);
  const q = (v: string | number) => {
    const s = String(v);
    return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  };
  return [cols.join(","), ...rows.map((r) => cols.map((c) => q(r[c])).join(","))].join("\n") + "\n";
}

function App() {
  const [book, setBook] = useState<Book | null>(null);
  const [answers, setAnswers] = useState<Record<string, unknown>>({});
  const [secs, setSecs] = useState<Map<string, Sec> | null>(null);
  const [err, setErr] = useState("");
  const [filter, setFilter] = useState<"open" | "document" | "review" | "done">("open");
  const [type, setType] = useState("all");
  const [hh, setHh] = useState<string>("");

  async function loadSample() {
    const [c, p] = await Promise.all([fetch(CRM_FILE).then((r) => r.text()), fetch(POS_FILE).then((r) => r.text())]);
    setBook({ crm: readCsv(c), pos: readCsv(p), crmName: "sample CRM contacts", posName: "sample custodian positions", sample: true });
  }
  useEffect(() => {
    Promise.all([
      fetch("data/answers.json").then((r) => r.json()),
      fetch("data/securities.json").then((r) => r.json()),
      loadSample(),
    ])
      .then(([a, s]) => {
        setAnswers(a);
        setSecs(indexSecurities(s));
      })
      .catch(() => setErr("Could not load the sample files."));
  }, []);

  const result: Result | null = useMemo(() => {
    if (!book || !secs) return null;
    try {
      return run(book.crm, book.pos, answers, secs, true);
    } catch (e) {
      setErr("That file did not parse as the expected export: " + String(e));
      return null;
    }
  }, [book, secs, answers]);

  const fp = book ? (book.sample ? "sample" : `${book.crmName}|${book.posName}|${book.crm.length}|${book.pos.length}`) : "none";
  const [dec, setDec] = useStored("btk-queue:" + fp);

  async function upload(which: "crm" | "pos", f: File | undefined) {
    if (!f || !book) return;
    const text = await f.text();
    const rows = readCsv(text);
    const need = which === "crm" ? ["ID", "Type", "Household"] : ["Account Number", "Account Title Line 1", "Market Value"];
    const miss = need.filter((k) => !(k in (rows[0] ?? {})));
    if (miss.length) {
      setErr(`${f.name} is missing the column${miss.length > 1 ? "s" : ""} ${miss.join(", ")}.`);
      return;
    }
    setErr("");
    setHh("");
    setBook(which === "crm" ? { ...book, crm: rows, crmName: f.name, sample: false } : { ...book, pos: rows, posName: f.name, sample: false });
  }

  if (!result || !book) return <div className="empty">{err || "Loading the sample book..."}</div>;

  const s = result.summary;
  const exc = result.exceptions;
  // a household lands in the load file when every exception on it is approved
  const hhState = new Map<string, string>();
  for (const h of result.households) {
    const es = exc.filter((e) => e.household === h.household);
    const open = es.filter((e) => dec[e.id] !== "approved");
    hhState.set(h.household, !es.length ? "ready" : !open.length ? "approved" : open.some((e) => e.kind === "document") ? "documents" : "review");
  }
  const loadable = new Set([...hhState].filter(([, v]) => v === "ready" || v === "approved").map(([k]) => k));
  const approvedHh = [...hhState.values()].filter((v) => v === "approved").length;
  const types = [...new Set(exc.map((e) => e.type))].sort();
  const shown = exc.filter((e) => {
    const d = dec[e.id];
    if (type !== "all" && e.type !== type) return false;
    if (filter === "done") return d === "approved";
    if (d === "approved") return false;
    if (filter === "open") return true;
    return e.kind === filter;
  });
  const counts = {
    open: exc.filter((e) => dec[e.id] !== "approved").length,
    document: exc.filter((e) => dec[e.id] !== "approved" && e.kind === "document").length,
    review: exc.filter((e) => dec[e.id] !== "approved" && e.kind === "review").length,
    done: exc.filter((e) => dec[e.id] === "approved").length,
  };
  const noAnswer = exc.filter((e) => e.type === "unmapped" && e.needed.startsWith("Needs mapping")).length;

  function exportLoad() {
    download("load_file.csv", csvOf(result!.loadAll.filter((r) => loadable.has(r.household as string))));
  }

  const money = s.money as Record<string, number>;
  const total = Object.values(money).reduce((x, y) => x + y, 0);
  const segs: [string, string, number][] = [
    ["in_kind", "Moves in kind", money.in_kind],
    ["cash", "Cash", money.cash],
    ["liquidate", "Sold to cash first", money.liquidate],
    ["blocked", "Blocked until resolved", money.blocked],
    ["unmapped", "Not matched to a household", money.unmapped],
  ];

  const sel = hh ? result.households.find((h) => h.household === hh) : null;

  return (
    <>
      <section className="desk" aria-label="Book transition workspace">
        <div className="left">
          <div className="card files">
            <h2>The two exports</h2>
            <p className="sub">
              {book.sample
                ? "The synthetic sample book is loaded. Download either file, change it, and load it back."
                : "Your files are loaded. Code checks ran in this browser."}
            </p>
            <FileRow title="CRM contacts" name={book.crmName} href={CRM_FILE} onFile={(f) => upload("crm", f)} />
            <FileRow title="Custodian positions" name={book.posName} href={POS_FILE} onFile={(f) => upload("pos", f)} />
            {!book.sample && (
              <button className="btn ghost" type="button" onClick={() => { setErr(""); setHh(""); loadSample(); }}>
                Back to the sample
              </button>
            )}
            {err && <p className="err" role="alert">{err}</p>}
            <p className="prov">
              <i aria-hidden="true" />
              {s.stats.sent_to_claude} of {s.stats.accounts} accounts needed Claude. Its answers are replayed from the recorded run and re-checked in code here
              {noAnswer ? `; ${noAnswer} changed account${noAnswer > 1 ? "s have" : " has"} no recorded answer and wait${noAnswer > 1 ? "" : "s"} for a person.` : "."}
            </p>
          </div>

          <div className="card ready">
            <h2>Firm readiness</h2>
            <div className="tiles">
              <Tile n={[...hhState.values()].filter((v) => v === "ready").length} of={s.households} label="households ready day one" />
              <Tile n={[...hhState.values()].filter((v) => v === "documents").length} label="waiting on documents" />
              <Tile n={[...hhState.values()].filter((v) => v === "review").length} label="need a person's review" />
              <Tile n={s.unmapped_accounts} label="accounts not matched" />
            </div>
            {approvedHh > 0 && <p className="sub">{approvedHh} more household{approvedHh > 1 ? "s" : ""} cleared by your approvals.</p>}
            <div className="money" role="img" aria-label={"Where the " + usdM(total) + " goes: " + segs.map(([, l, v]) => `${l} ${usdM(v)}`).join(", ")}>
              <svg viewBox="0 0 1000 28" preserveAspectRatio="none" aria-hidden="true">
                {(() => {
                  let x = 0;
                  return segs.map(([k, , v]) => {
                    const w = (v / total) * 1000;
                    const r = <rect key={k} className={"m-" + k} x={x} y={0} width={Math.max(w, 0)} height={28} />;
                    x += w;
                    return r;
                  });
                })()}
              </svg>
              <ul>
                {segs.map(([k, l, v]) => (
                  <li key={k}>
                    <i className={"m-" + k} aria-hidden="true" />
                    {l} <b>{usdM(v)}</b>
                  </li>
                ))}
              </ul>
            </div>
            <div className="act">
              <button className="btn go" type="button" onClick={exportLoad}>Export load file</button>
              <span className="sub">{loadable.size} households, ready or cleared by you</span>
            </div>
          </div>
        </div>

        <div className="card queue" aria-label="Exception queue">
          <div className="qhead">
            <h2>Exception queue</h2>
            <p className="sub">Nothing reaches the load file until a person approves every exception on the household.</p>
          </div>
          <div className="qbar">
            <div className="seg" role="radiogroup" aria-label="Which exceptions">
              {(["open", "document", "review", "done"] as const).map((k) => (
                <button key={k} type="button" role="radio" aria-checked={filter === k} onClick={() => setFilter(k)}>
                  {{ open: "Open", document: "Documents", review: "Review", done: "Approved" }[k]}&nbsp; <span>{counts[k]}</span>
                </button>
              ))}
            </div>
            <label className="tsel">
              <span>Type</span>
              <select value={type} onChange={(e) => setType(e.target.value)}>
                <option value="all">All types</option>
                {types.map((t) => (
                  <option key={t} value={t}>{label(t)} ({exc.filter((e) => e.type === t).length})</option>
                ))}
              </select>
            </label>
          </div>
          {sel ? (
            <HouseholdDetail result={result} hh={sel.household} crm={book.crm} dec={dec} setDec={setDec} onClose={() => setHh("")} state={hhState.get(sel.household)!} />
          ) : (
            <ul className="items">
              {shown.slice(0, 60).map((e) => (
                <Item key={e.id} e={e} d={dec[e.id]} set={(v) => setDec(withDecision(dec, e.id, v))} open={() => e.household && setHh(e.household)} />
              ))}
              {shown.length > 60 && <li className="more">{shown.length - 60} more. Pick a type to narrow the list.</li>}
              {!shown.length && <li className="more">Nothing here.</li>}
            </ul>
          )}
        </div>
      </section>
    </>
  );
}

function FileRow({ title, name, href, onFile }: { title: string; name: string; href: string; onFile: (f: File | undefined) => void }) {
  const id = "f-" + title.replace(/\W/g, "");
  return (
    <div className="frow">
      <div>
        <b>{title}</b>
        <span>{name}</span>
      </div>
      <a className="btn ghost" href={href} download>Download sample</a>
      <label className="btn ghost" htmlFor={id}>Load a file</label>
      <input id={id} type="file" accept=".csv,text/csv" className="vh" onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />
    </div>
  );
}

function Tile({ n, of, label }: { n: number; of?: number; label: string }) {
  return (
    <div className="tile">
      <b>{n}</b>
      {of !== undefined && <small> of {of}</small>}
      <span>{label}</span>
    </div>
  );
}

function Item({ e, d, set, open }: { e: Exc; d?: Decision; set: (v: Decision | undefined) => void; open: () => void }) {
  return (
    <li className={"item" + (d === "approved" ? " done" : "")}>
      <div className="ihead">
        <span className={"sev sev-" + e.kind}>{e.kind === "document" ? "DOCUMENT" : "REVIEW"}</span>
        <b>{label(e.type)}</b>
        <span className={"src src-" + e.source}>{e.source === "claude" ? "Claude, checked in code" : "Code"}</span>
      </div>
      <p className="ev">{e.evidence}</p>
      <p className="need">{e.needed}</p>
      <div className="iact">
        {e.household ? (
          <button className="lnk" type="button" onClick={open}>{e.household}{e.account ? ` · ${e.account}` : ""}</button>
        ) : (
          <span className="mono">{e.account}</span>
        )}
        <span className="grow" />
        {d === "requested" && <span className="tag">Document requested</span>}
        {e.kind === "document" && d !== "approved" && d !== "requested" && (
          <button className="btn ghost sm" type="button" onClick={() => set("requested")}>Mark requested</button>
        )}
        {d === "approved" ? (
          <button className="btn ghost sm" type="button" onClick={() => set(undefined)}>Undo</button>
        ) : (
          <button className="btn sm" type="button" onClick={() => set("approved")}>Approve</button>
        )}
      </div>
    </li>
  );
}

function HouseholdDetail({ result, hh, crm, dec, setDec, onClose, state }: {
  result: Result; hh: string; crm: Row[]; dec: Record<string, Decision>; setDec: (d: Record<string, Decision>) => void; onClose: () => void; state: string;
}) {
  const h = result.households.find((x) => x.household === hh)!;
  const people = crm.filter((c) => c["Household"] === hh);
  const accts = result.accounts.filter((a) => h.accounts.includes(a.num));
  const es = result.exceptions.filter((e) => e.household === hh);
  return (
    <div className="detail">
      <div className="dtop">
        <button className="lnk" type="button" onClick={onClose}>Back to the queue</button>
        <span className={"status s-" + state}>{state === "approved" ? "CLEARED" : STATUS[state]?.toUpperCase()}</span>
      </div>
      <h3>{hh}</h3>
      <p className="sub">{accts.length} accounts, {usd(h.value)}</p>
      <div className="sides">
        <div>
          <h4>CRM says</h4>
          <ul className="kv">
            {people.map((c) => (
              <li key={c["ID"]}>
                <b>{c["Name"] || `${c["First Name"]} ${c["Middle Name"]} ${c["Last Name"]}`.replace(/\s+/g, " ")}</b>
                <span className="mono">{c["ID"]} · {c["Type"]} · {c["Household Title"]}</span>
                {c["Maiden Name"] && <span>Maiden name {c["Maiden Name"]}</span>}
                {c["Birth Date"] && <span>Born {c["Birth Date"]}</span>}
                <span>{c["Street Line 1"]}, {c["ZIP"]}</span>
                {c["IRA Beneficiaries"] && <span>IRA beneficiary: {c["IRA Beneficiaries"]}</span>}
                {c["Trustees"] && <span>Trustees: {c["Trustees"]}</span>}
                {c["Notes"] && <span className="note">Note: {c["Notes"]}</span>}
              </li>
            ))}
          </ul>
        </div>
        <div>
          <h4>Custodian says</h4>
          <ul className="kv">
            {accts.map((a) => {
              const m = result.maps[a.num]!;
              return (
                <li key={a.num}>
                  <b className="mono">{titleText(a).split("\n").join(" / ")}</b>
                  <span className="mono">{a.num} · {m.registration.replace(/_/g, " ")} · matched by {m.source === "claude" ? "Claude, checked in code" : "exact name join"}</span>
                  <span>{a.addr[0]}, {a.addr[3]}</span>
                  <span>{usd(a.lines.reduce((x, l) => x + l.mv, 0))} in {a.lines.length} lines</span>
                </li>
              );
            })}
          </ul>
        </div>
      </div>
      <h4>Exceptions on this household</h4>
      <ul className="items">
        {es.map((e) => (
          <Item key={e.id} e={e} d={dec[e.id]} set={(v) => setDec(withDecision(dec, e.id, v))} open={() => {}} />
        ))}
        {!es.length && <li className="more">None. This household is in the load file.</li>}
      </ul>
    </div>
  );
}

createRoot(document.getElementById("app")!).render(<App />);
