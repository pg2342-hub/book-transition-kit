// The code side of the pipeline, ported line for line from btk/core.py and btk/config.py.
// tests/parity.test.ts runs both on the same files and recorded answers and requires the same result.

export type Row = Record<string, string>;
export type Sec = { symbol: string; cusip: string; name: string; securityType: string; marketSector: string };

export const AS_OF = "2026-12-10";
export const REGISTRATIONS = [
  "individual", "joint_wros", "joint_tic", "traditional_ira", "roth_ira", "rollover_ira",
  "sep_ira", "inherited_ira", "trust", "utma", "entity",
];
export const IRA_TYPES = new Set(["traditional_ira", "roth_ira", "rollover_ira", "sep_ira", "inherited_ira"]);
export const JOINT_TYPES = new Set(["joint_wros", "joint_tic"]);
const UTMA_AGE: Record<string, number> = { NY: 21, NJ: 21, CT: 21, PA: 21, FL: 21 };
const ABBREV: Record<string, string> = {
  ROBT: "ROBERT", WM: "WILLIAM", CHAS: "CHARLES", THOS: "THOMAS", JAS: "JAMES", ELIZ: "ELIZABETH",
  MARGT: "MARGARET", JOS: "JOSEPH", BENJ: "BENJAMIN", CATH: "CATHERINE",
};
const SUFFIXES = new Set(["JR", "SR", "II", "III", "IV"]);
const ADVISOR_APPROVAL_FUNDS = new Set(["DFSVX", "DFLVX", "DFIEX"]);
const MONEY_MARKET_WORDS = ["MONEY", "MNY", "MMKT"];
const CUST_LINE = "CHARLES SCHWAB & CO INC CUST";
const JOINT_MARKS: [string, string][] = [
  ["JT TEN WROS", "joint_wros"], ["JTWROS", "joint_wros"], ["JT TEN", "joint_wros"], ["TEN IN COM", "joint_tic"],
];

export const EXCEPTIONS: Record<string, [string, string, string]> = {
  unmapped: ["review", "Account not matched to a CRM household", "Match the account to a household by hand"],
  name_mismatch: ["review", "Owner name on the custodian title differs from the CRM", "Confirm the legal name; update the CRM or collect name-change proof (for example a marriage certificate)"],
  jt_missing_owner: ["document", "Joint account owner is not in the CRM", "Collect the second owner's details and ID for the new account application"],
  ira_no_beneficiary: ["document", "IRA owner has no beneficiary on file", "Get a signed beneficiary designation for the new IRA"],
  trust_no_trustee_cert: ["document", "Trust has no trustee or certification of trust on file", "Request the certification of trust (trustee names and powers)"],
  address_mismatch: ["review", "Address on the custodian account differs from the CRM", "Confirm the current address with the client before the transfer form is sent"],
  duplicate_contact: ["review", "Two CRM contacts share a birth date and SSN last 4", "Merge the duplicate contacts"],
  entity_missing_signer: ["document", "Entity account has no authorized signer on file", "Request the resolution or operating agreement naming the authorized signers"],
  inherited_ira_titled_wrong: ["document", "Inherited IRA is not titled as inherited (no decedent named)", "Re-title as an inherited IRA naming the decedent; request the death certificate"],
  utma_past_majority: ["document", "UTMA beneficiary is past the age of majority", "Re-register the account to the now-adult owner (new account application in their name)"],
  household_split: ["review", "Joint owners sit in different CRM households", "Merge the two CRM households before the household is moved"],
  household_merged: ["review", "CRM household has two heads with no shared account", "Split the CRM household so each family moves on its own paperwork"],
};
export const BLOCKERS: Record<string, [string, string, string]> = {
  money_market: ["liquidate", "Money market fund", "Sell to cash before the transfer; cash moves with the account"],
  fractional: ["in_kind", "Fractional share", "Whole shares move in kind; the fraction is paid as cash in lieu"],
  advisor_approval_fund: ["blocked", "Fund sold only through approved advisors", "Confirm the fund family's approval for the firm at the receiving custodian, or exchange before moving"],
  foreign_ordinary: ["blocked", "Foreign ordinary share (not an ADR)", "Confirm the receiving custodian settles this ordinary share; otherwise convert to the ADR or sell"],
  non_dtc_alternative: ["blocked", "Alternative investment not held at DTC", "Re-register with the sponsor on a change-of-custodian form; it does not move on the standard transfer"],
  annuity_held_away: ["blocked", "Annuity held at the insurance carrier", "Change of broker-dealer form with the carrier; it does not move with the custodian transfer"],
  cd_missing_cusip: ["blocked", "Brokered CD with no CUSIP in the export", "Get the CUSIP from the delivering custodian so the CD can move in kind"],
  restricted_or_control: ["blocked", "Restricted or control stock", "Needs issuer counsel's Rule 144 opinion and transfer agent sign-off before it can move"],
  note_review: ["blocked", "Position note not read", "Read the custodian note before transfer"],
};

// ---------- parsing
export function readCsv(text: string): Row[] {
  const rows: string[][] = [];
  let row: string[] = [], f = "", q = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (q) {
      if (ch === '"') {
        if (text[i + 1] === '"') { f += '"'; i++; } else q = false;
      } else f += ch;
    } else if (ch === '"') q = true;
    else if (ch === ",") { row.push(f); f = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(f); f = "";
      rows.push(row); row = [];
    } else f += ch;
  }
  if (f !== "" || row.length) { row.push(f); rows.push(row); }
  const head = rows.shift() || [];
  return rows
    .filter((r) => r.length > 1 || r[0] !== "")
    .map((r) => Object.fromEntries(head.map((h, i) => [h, r[i] ?? ""])));
}

export function indexSecurities(list: Sec[]): Map<string, Sec> {
  const by = new Map<string, Sec>();
  for (const s of list) {
    if (s.symbol) by.set("S:" + s.symbol, s);
    if (s.cusip) by.set("C:" + s.cusip, s);
  }
  return by;
}

export type Line = { n: number; symbol: string; cusip: string; desc: string; sectype: string; qty: string; price: string; mv: number; note: string };
export type Account = { num: string; title: string[]; type: string; addr: string[]; lines: Line[] };

const g = (r: Row, k: string) => (r[k] ?? "").trim();

export function loadAccounts(rows: Row[]): Account[] {
  const accts = new Map<string, Account>();
  for (const r of rows) {
    const n = g(r, "Account Number");
    if (!accts.has(n)) {
      accts.set(n, {
        num: n,
        title: [g(r, "Account Title Line 1"), g(r, "Account Title Line 2"), g(r, "Account Title Line 3")],
        type: g(r, "Account Type"),
        addr: [g(r, "Address Line 1"), g(r, "City"), g(r, "State"), g(r, "Zip")],
        lines: [],
      });
    }
    const a = accts.get(n)!;
    a.lines.push({
      n: a.lines.length + 1, symbol: g(r, "Symbol"), cusip: g(r, "CUSIP"), desc: g(r, "Description"),
      sectype: g(r, "Security Type"), qty: g(r, "Quantity"), price: g(r, "Price"),
      mv: parseFloat(r["Market Value"] || "0") || 0, note: g(r, "Note"),
    });
  }
  return [...accts.values()];
}

export const titleText = (a: Account) => a.title.filter((x) => x).join("\n");
export function acctKey(a: Account): string {
  const notes = a.lines.filter((l) => l.note).map((l) => `${l.n}:${l.note}`).join("|");
  return a.num + "|" + titleText(a) + "|" + notes;
}
export const rowText = (c: Row) =>
  Object.entries(c).filter(([k, v]) => v && !k.startsWith("_")).map(([k, v]) => `${k}: ${v}`).join(" | ");

// ---------- names
export const toks = (s: string) => s.toUpperCase().replace(/[^A-Z0-9& ]/g, " ").split(/\s+/).filter((t) => t);
export function printedKey(first: string, last: string) {
  let f = first.toUpperCase().trim();
  f = ABBREV[f] ?? f;
  return f + " " + last.toUpperCase().trim();
}
export const contactKey = (c: Row) => (c["First Name"] ?? "").toUpperCase().trim() + " " + (c["Last Name"] ?? "").toUpperCase().trim();
function splitPrinted(name: string): [string, string] | null {
  let t = toks(name).filter((x) => x !== "&");
  if (t.length && SUFFIXES.has(t[t.length - 1])) t = t.slice(0, -1);
  if (t.length < 2) return null;
  return [t[0], t[t.length - 1]];
}

type Parsed = { registration: string | null; names: string[]; trust_name: string; entity_name: string; decedent: string; utma_state: string };
export function parseTitle(a: Account): Parsed {
  const [l1, l2, l3] = a.title;
  const out: Parsed = { registration: null, names: [], trust_name: "", entity_name: "", decedent: "", utma_state: "" };
  if (l1 === CUST_LINE) {
    const lab = l2;
    if (lab.startsWith("INH IRA")) {
      out.registration = "inherited_ira";
      const m = /^INH IRA BENE OF (.+) DECD$/.exec(lab);
      out.decedent = m ? m[1] : "";
    } else if (lab.includes("ROTH")) out.registration = "roth_ira";
    else if (lab.includes("ROLLOVER")) out.registration = "rollover_ira";
    else if (lab.includes("SEP")) out.registration = "sep_ira";
    else if (lab === "IRA CONTRIBUTORY") out.registration = "traditional_ira";
    if (l3.startsWith("FBO ")) out.names = [l3.slice(4)];
    return out;
  }
  if (l1.endsWith(" TTEE")) {
    out.registration = "trust";
    out.names = l1.slice(0, -" TTEE".length).split(" & ").map((x) => x.trim());
    out.trust_name = l2;
    return out;
  }
  if (l1.endsWith(" CUST") && l3.startsWith("UTMA ")) {
    out.registration = "utma";
    out.names = [l1.slice(0, -" CUST".length), l2];
    out.utma_state = l3.slice(5).trim();
    return out;
  }
  if (a.type === "BUSINESS") {
    out.registration = "entity";
    out.entity_name = l1;
    return out;
  }
  const full = [l1, l2, l3].filter((x) => x).join(" ");
  for (const [mark, reg] of JOINT_MARKS) {
    if (full.endsWith(" " + mark) || full === mark || (" " + full + " ").includes(" " + mark + " ")) {
      const rest = full.split(mark).join("").trim();
      out.registration = reg;
      out.names = rest.split("&").map((x) => x.trim()).filter((x) => x);
      return out;
    }
  }
  if (a.type === "PERSONAL" && !l2 && !l1.includes("&")) {
    out.registration = "individual";
    out.names = [l1];
  }
  return out;
}

type Index = [Map<string, string[]>, Map<string, string[]>];
export function indexContacts(crm: Row[]): Index {
  const persons = new Map<string, string[]>(), named = new Map<string, string[]>();
  const push = (m: Map<string, string[]>, k: string, v: string) => { if (!m.has(k)) m.set(k, []); m.get(k)!.push(v); };
  for (const c of crm) {
    if (c["Type"] === "Person") push(persons, contactKey(c), c["ID"]);
    else push(named, (c["Name"] ?? "").toUpperCase().trim(), c["ID"]);
  }
  return [persons, named];
}

export type Person = { contact: string; first: string; last: string; role?: string };
export type Mapping = {
  registration: string; owners: string[]; people: Person[]; missing: { first: string; last: string; role: string }[];
  decedent: string; utma_state: string; flags: string[]; notes: Record<number, { blocker: string; action: string }>; source: "code" | "claude";
};

export function codeMap(a: Account, idx: Index): Mapping | null {
  const [persons, named] = idx;
  const p = parseTitle(a);
  const reg = p.registration;
  if (!reg) return null;
  const people: Person[] = [];
  for (const nm of p.names) {
    const sp = splitPrinted(nm);
    if (!sp) return null;
    const hits = persons.get(printedKey(sp[0], sp[1])) ?? [];
    if (hits.length !== 1) return null;
    people.push({ contact: hits[0], first: sp[0], last: sp[1] });
  }
  let owners: string[];
  if (reg === "trust") {
    const hits = named.get(p.trust_name) ?? [];
    if (hits.length !== 1) return null;
    owners = [hits[0]];
  } else if (reg === "entity") {
    const hits = named.get(p.entity_name) ?? [];
    if (hits.length !== 1) return null;
    owners = [hits[0]];
  } else if (reg === "utma") owners = [people[1].contact];
  else if (JOINT_TYPES.has(reg)) {
    if (people.length !== 2) return null;
    owners = people.map((x) => x.contact);
  } else {
    if (people.length !== 1) return null;
    owners = [people[0].contact];
  }
  return { registration: reg, owners, people, missing: [], decedent: p.decedent, utma_state: p.utma_state, flags: [], notes: {}, source: "code" };
}

export function needsClaude(a: Account, m: Mapping | null, crmBy: Map<string, Row>): boolean {
  if (m === null) return true;
  if (a.lines.some((l) => l.note)) return true;
  return IRA_TYPES.has(m.registration) && m.owners.some((o) => !!crmBy.get(o)!["Notes"]);
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function claudeMap(a: Account, ans: any, crmBy: Map<string, Row>): [Mapping | null, string] {
  if (!ans || "error" in ans) return [null, "no answer"];
  if (ans.confidence === "low") return [null, "Claude was not confident"];
  const ttFlat = titleText(a).split("\n").join(" ");
  const reg = ans.registration;
  if (!REGISTRATIONS.includes(reg)) return [null, "registration not recognised"];
  const people: Person[] = [], missing: { first: string; last: string; role: string }[] = [];
  for (const p of ans.people ?? []) {
    const f = (p.first_as_printed || "").toUpperCase(), la = (p.last_as_printed || "").toUpperCase();
    if (!ttFlat.includes(f) || !ttFlat.includes(la) || !f || !la) return [null, "a printed name is not in the title"];
    const cid = p.contact_id;
    if (cid) {
      const c = crmBy.get(cid);
      if (!c) return [null, "contact id not in the CRM"];
      const q = p.crm_quote || "";
      if (!q || !rowText(c).includes(q)) return [null, "CRM quote not found in that contact"];
      people.push({ contact: cid, first: f, last: la, role: p.role ?? "" });
    } else missing.push({ first: f, last: la, role: p.role ?? "" });
  }
  const owners: string[] = [];
  for (const o of ans.owner_contact_ids ?? []) {
    if (!crmBy.has(o)) return [null, "owner id not in the CRM"];
    owners.push(o);
  }
  if (!owners.length) return [null, "no owner matched"];
  const flags: string[] = [];
  for (const fl of ans.flags ?? []) {
    if (fl.type !== "inherited_ira_titled_wrong") continue;
    const q = fl.quote || "";
    const ending = /ending (\d{4})/.exec(q);
    if (ending && ending[1] !== a.num.slice(-4)) continue; // the note names a different account of the same owner
    if (q && owners.some((o) => (crmBy.get(o)!["Notes"] || "").includes(q))) flags.push("inherited_ira_titled_wrong");
  }
  const notes: Record<number, { blocker: string; action: string }> = {};
  const byN = new Map(a.lines.map((l) => [l.n, l]));
  for (const pn of ans.position_notes ?? []) {
    const ln = byN.get(pn.line);
    const q = pn.quote || "";
    if (!ln || !q || !ln.note.includes(q)) continue;
    notes[ln.n] = { blocker: pn.blocker, action: pn.action ?? "" };
  }
  const p = parseTitle(a);
  return [{
    registration: reg, owners, people, missing, decedent: p.decedent,
    utma_state: p.utma_state || (a.title[2].startsWith("UTMA ") ? a.title[2].slice(5).trim() : ""),
    flags, notes, source: "claude",
  }, ""];
}

export function whyText(code: string) {
  if (code === "no answer") return "Needs mapping: the Claude step runs offline, and this account has no recorded answer";
  return "Claude's answer failed a code check (" + code + "); match the account by hand";
}

// ---------- positions
export function lineBlockers(ln: Line, secs: Map<string, Sec>, useNotes: boolean, noteAnswer: Mapping["notes"]): string[] {
  const out: string[] = [];
  const t = ln.sectype, d = ln.desc.toUpperCase();
  const s = ln.symbol ? secs.get("S:" + ln.symbol) : ln.cusip ? secs.get("C:" + ln.cusip) : undefined;
  if (s) {
    if (s.securityType === "Open-End Fund" && MONEY_MARKET_WORDS.some((w) => s.name.includes(w))) out.push("money_market");
    if (ADVISOR_APPROVAL_FUNDS.has(s.symbol)) out.push("advisor_approval_fund");
    const sym = s.symbol;
    if (s.securityType === "Common Stock" && sym.length === 5 && sym.endsWith("F")) out.push("foreign_ordinary");
    if (["ETP", "Common Stock", "ADR"].includes(s.securityType) && ln.qty.includes(".") && parseFloat(ln.qty) !== Math.floor(parseFloat(ln.qty)))
      out.push("fractional");
  } else if (t !== "Cash") {
    if (d.includes("ANNUITY")) out.push("annuity_held_away");
    else if (d.startsWith("BROKERED CD") && !ln.cusip) out.push("cd_missing_cusip");
    else if (t === "Alternative" || ` ${d} `.includes(" LP ") || d.includes("NON-DTC")) out.push("non_dtc_alternative");
  }
  if (ln.note) {
    if (!useNotes) out.push("note_review");
    else {
      const ans = noteAnswer[ln.n];
      if (ans === undefined) out.push("note_review");
      else if (ans.blocker === "restricted_or_control") out.push("restricted_or_control");
    }
  }
  return out;
}

export function treatment(blockers: string[], sectype: string): string {
  if (sectype === "Cash") return "cash";
  if (blockers.some((b) => BLOCKERS[b][0] === "blocked")) return "blocked";
  if (blockers.includes("money_market")) return "liquidate";
  return "in_kind";
}

export function ageOn(dob: string, asof: string): number {
  const [y, m, d] = dob.split("-").map(Number);
  const [ay, am, ad] = asof.split("-").map(Number);
  return ay - y - (am < m || (am === m && ad < d) ? 1 : 0);
}

export type Exc = {
  id: string; type: string; kind: string; household: string; account: string; contact: string; line: number;
  reason: string; evidence: string; needed: string; source: string;
};

export type Result = {
  summary: any; // eslint-disable-line @typescript-eslint/no-explicit-any
  households: { household: string; accounts: string[]; value: number; exceptions: number; status: string }[];
  exceptions: Exc[];
  load: Record<string, string | number>[];
  loadAll: Record<string, string | number>[];
  maps: Record<string, Mapping | null>;
  accounts: Account[];
};

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function run(crm: Row[], posRows: Row[], answers: Record<string, any>, secs: Map<string, Sec>, useClaude = true): Result {
  const crmBy = new Map(crm.map((c) => [c["ID"], c]));
  const idx = indexContacts(crm);
  const accts = loadAccounts(posRows);
  const exc: Exc[] = [];
  const maps: Record<string, Mapping | null> = {};
  const stats: Record<string, number> = { accounts: accts.length, mapped_code: 0, mapped_claude: 0, unmapped: 0, sent_to_claude: 0, claude_rejected: 0 };
  const add = (typ: string, key: string, household: string, o: { account?: string; contact?: string; evidence?: string; source?: string; line?: number; extra?: string } = {}) => {
    const [kind, reason, need] = EXCEPTIONS[typ]
      ? EXCEPTIONS[typ]
      : [BLOCKERS[typ][0] === "blocked" ? "document" : "review", BLOCKERS[typ][1], BLOCKERS[typ][2]];
    exc.push({
      id: key, type: typ, kind, household, account: o.account ?? "", contact: o.contact ?? "", line: o.line ?? 0,
      reason, evidence: o.evidence ?? "", needed: o.extra || need, source: o.source ?? "code",
    });
  };
  for (const a of accts) {
    let m = codeMap(a, idx);
    let why = "";
    if (useClaude && needsClaude(a, m, crmBy)) {
      stats.sent_to_claude += 1;
      const [cm, cmWhy] = claudeMap(a, answers[acctKey(a)], crmBy);
      if (cm === null) {
        stats.claude_rejected += 1;
        why = whyText(cmWhy);
      } else m = cm;
    }
    if (m === null) {
      stats.unmapped += 1;
      maps[a.num] = null;
      add("unmapped", "unmapped:" + a.num, "", { account: a.num, evidence: titleText(a).split("\n").join(" / "), extra: why });
      continue;
    }
    stats["mapped_" + m.source] += 1;
    maps[a.num] = m;
  }
  const hhOf = new Map(crm.map((c) => [c["ID"], c["Household"]]));
  const seenContact = new Set<string>();
  for (const a of accts) {
    const m = maps[a.num];
    if (!m) continue;
    const hh = hhOf.get(m.owners[0])!;
    const src = m.source, reg = m.registration;
    for (const p of m.people) {
      const c = crmBy.get(p.contact)!;
      if (c["Type"] === "Person" && printedKey(p.first, p.last) !== contactKey(c))
        add("name_mismatch", `name_mismatch:${a.num}:${c["ID"]}`, hh, {
          account: a.num, contact: c["ID"], evidence: `Custodian: ${p.first} ${p.last}; CRM: ${c["First Name"]} ${c["Last Name"]}`, source: src,
        });
    }
    if (JOINT_TYPES.has(reg) && m.missing.length) {
      const mi = m.missing[0];
      add("jt_missing_owner", "jt_missing_owner:" + a.num, hh, { account: a.num, evidence: `${mi.first} ${mi.last} is on the title`, source: src });
    }
    if (JOINT_TYPES.has(reg) && m.owners.length === 2 && hhOf.get(m.owners[0]) !== hhOf.get(m.owners[1]))
      add("household_split", "household_split:" + a.num, hh, { account: a.num, evidence: `${hhOf.get(m.owners[0])} / ${hhOf.get(m.owners[1])}`, source: src });
    const o = crmBy.get(m.owners[0])!;
    if (IRA_TYPES.has(reg) && !o["IRA Beneficiaries"] && !seenContact.has(o["ID"])) {
      seenContact.add(o["ID"]);
      add("ira_no_beneficiary", "ira_no_beneficiary:" + o["ID"], hh, { account: a.num, contact: o["ID"], evidence: "IRA Beneficiaries is blank", source: src });
    }
    if (reg === "trust" && (!o["Trustees"] || o["Trust Certification On File"] !== "Y"))
      add("trust_no_trustee_cert", "trust_no_trustee_cert:" + o["ID"], hh, {
        account: a.num, contact: o["ID"], source: src,
        evidence: `Trustees: ${o["Trustees"] || "blank"}; certification on file: ${o["Trust Certification On File"] || "blank"}`,
      });
    if (reg === "entity" && !o["Authorized Signers"])
      add("entity_missing_signer", "entity_missing_signer:" + o["ID"], hh, { account: a.num, contact: o["ID"], evidence: "Authorized Signers is blank", source: src });
    if (toks(a.addr[0]).join(" ") !== toks(o["Street Line 1"] ?? "").join(" ") || a.addr[3] !== (o["ZIP"] ?? ""))
      add("address_mismatch", "address_mismatch:" + a.num, hh, {
        account: a.num, source: src,
        evidence: `Custodian: ${a.addr[0]}, ${a.addr[3]}; CRM: ${o["Street Line 1"] ?? ""}, ${o["ZIP"] ?? ""}`,
      });
    if (reg === "inherited_ira" && !m.decedent)
      add("inherited_ira_titled_wrong", "inherited_ira_titled_wrong:" + a.num, hh, { account: a.num, evidence: "No decedent on the title", source: src });
    else if (m.flags.includes("inherited_ira_titled_wrong"))
      add("inherited_ira_titled_wrong", "inherited_ira_titled_wrong:" + a.num, hh, {
        account: a.num, evidence: "Titled as an ordinary IRA; CRM note: " + (o["Notes"] || ""), source: "claude",
      });
    if (reg === "utma" && o["Birth Date"]) {
      const age = ageOn(o["Birth Date"], AS_OF);
      const lim = UTMA_AGE[m.utma_state] ?? 21;
      if (age >= lim)
        add("utma_past_majority", "utma_past_majority:" + a.num, hh, { account: a.num, evidence: `Beneficiary is ${age}; UTMA ${m.utma_state} ends at ${lim}`, source: src });
    }
    for (const ln of a.lines) {
      for (const b of lineBlockers(ln, secs, src === "claude", m.notes)) {
        if (b === "money_market" || b === "fractional") continue;
        let extra = "", bsrc = "code";
        if (b === "restricted_or_control") {
          bsrc = "claude";
          extra = m.notes[ln.n].action || "";
        }
        add(b, `blocker:${a.num}:${ln.n}:${b}`, hh, {
          account: a.num, line: ln.n, source: bsrc, extra,
          evidence: `${ln.symbol || ln.cusip || ""} ${ln.desc}`.trim() + (ln.note ? ` (note: ${ln.note})` : ""),
        });
      }
    }
  }
  const heads = new Map<string, Row[]>();
  for (const c of crm) {
    if (c["Type"] === "Person" && c["Household Title"] === "Head") {
      if (!heads.has(c["Household"])) heads.set(c["Household"], []);
      heads.get(c["Household"])!.push(c);
    }
  }
  for (const [hh, hs] of heads) {
    const people = new Set(hs.map((h) => (h["Birth Date"] ?? "") + "\u0000" + (h["SSN Last 4"] ?? "")));
    if (people.size >= 2)
      add("household_merged", "household_merged:" + hh, hh, { evidence: hs.map((h) => `${h["First Name"]} ${h["Last Name"]}`).join(" and ") + " are both Head" });
  }
  const seen = new Map<string, Row>();
  for (const c of crm) {
    if (c["Type"] !== "Person" || !c["Birth Date"] || !c["SSN Last 4"]) continue;
    const k = c["Birth Date"] + "|" + c["SSN Last 4"];
    const s = seen.get(k);
    if (s) {
      const ids = [s["ID"], c["ID"]].sort();
      add("duplicate_contact", "duplicate_contact:" + ids.join(" "), c["Household"], {
        contact: ids.join(" "),
        evidence: `${s["First Name"]} ${s["Last Name"]} (${s["ID"]}) and ${c["First Name"]} ${c["Last Name"]} (${c["ID"]})`,
      });
    } else seen.set(k, c);
  }
  return assemble(accts, maps, exc, crmBy, secs, stats);
}

const round2 = (v: number) => Number(v.toFixed(2));
const cmp = (x: string | number, y: string | number) => (x < y ? -1 : x > y ? 1 : 0);

function assemble(accts: Account[], maps: Record<string, Mapping | null>, exc: Exc[], crmBy: Map<string, Row>, secs: Map<string, Sec>, stats: Record<string, number>): Result {
  const hhExc = new Map<string, Exc[]>();
  for (const e of exc) if (e.household) { if (!hhExc.has(e.household)) hhExc.set(e.household, []); hhExc.get(e.household)!.push(e); }
  const households = new Map<string, { household: string; accounts: string[]; value: number; exceptions: number; status: string }>();
  const money: Record<string, number> = { in_kind: 0, liquidate: 0, cash: 0, blocked: 0, unmapped: 0 };
  const load: Record<string, string | number>[] = [];
  for (const a of accts) {
    const m = maps[a.num];
    if (!m) { for (const ln of a.lines) money.unmapped += ln.mv; continue; }
    const hh = crmBy.get(m.owners[0])!["Household"];
    if (!households.has(hh)) households.set(hh, { household: hh, accounts: [], value: 0, exceptions: 0, status: "" });
    const h = households.get(hh)!;
    h.accounts.push(a.num);
    for (const ln of a.lines) h.value += ln.mv;
    const ownerNames = m.owners.map((o) => { const c = crmBy.get(o)!; return c["Name"] || `${c["First Name"]} ${c["Last Name"]}`; }).join("; ");
    const bene = IRA_TYPES.has(m.registration) ? crmBy.get(m.owners[0])!["IRA Beneficiaries"] ?? "" : "";
    for (const ln of a.lines) {
      const bl = lineBlockers(ln, secs, m.source === "claude", m.notes);
      const tr = treatment(bl, ln.sectype);
      money[tr] += ln.mv;
      let action = "";
      if (bl.includes("fractional")) action = "cash in lieu of fraction";
      if (bl.includes("money_market")) action = "sell to cash before transfer";
      load.push({
        household: hh, account: a.num, registration: m.registration, owners: ownerNames, beneficiaries: bene, line: ln.n,
        symbol: ln.symbol, cusip: ln.cusip, description: ln.desc, quantity: ln.qty, market_value: ln.mv.toFixed(2), transfer: tr, action,
      });
    }
  }
  for (const [hh, h] of households) {
    const es = hhExc.get(hh) ?? [];
    h.exceptions = es.length;
    h.status = !es.length ? "ready" : es.some((e) => e.kind === "document") ? "documents" : "review";
    h.value = round2(h.value);
  }
  const hv = [...households.values()];
  const byType: Record<string, number> = {};
  for (const e of exc) byType[e.type] = (byType[e.type] ?? 0) + 1;
  const sortedByType = Object.fromEntries(Object.keys(byType).sort().map((k) => [k, byType[k]]));
  const summary = {
    households: hv.length,
    ready: hv.filter((h) => h.status === "ready").length,
    documents: hv.filter((h) => h.status === "documents").length,
    review: hv.filter((h) => h.status === "review").length,
    unmapped_accounts: stats.unmapped,
    money: Object.fromEntries(Object.entries(money).map(([k, v]) => [k, round2(v)])),
    exceptions: exc.length,
    by_type: sortedByType,
    docs_to_request: exc.filter((e) => e.kind === "document").length,
    stats,
  };
  exc.sort((x, y) => cmp(x.household, y.household) || cmp(x.account, y.account) || cmp(x.line, y.line) || cmp(x.id, y.id));
  const ready = new Set(hv.filter((h) => h.status === "ready").map((h) => h.household));
  return {
    summary,
    households: hv.sort((x, y) => cmp(x.household, y.household)),
    exceptions: exc,
    load: load.filter((r) => ready.has(r.household as string)),
    loadAll: load,
    maps,
    accounts: accts,
  };
}
