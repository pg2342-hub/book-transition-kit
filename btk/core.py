"""The code side of the pipeline: parse both exports, read account titles with fixed rules, join names exactly,
run every check, and assemble the readiness result. web/src/rules.ts is a line-for-line port (parity test)."""

import csv
import io
import json
import math
import re
from pathlib import Path

from . import config as C

ROOT = Path(__file__).resolve().parents[1]
CUST_LINE = "CHARLES SCHWAB & CO INC CUST"
JOINT_MARKS = [
    ("JT TEN WROS", "joint_wros"),
    ("JTWROS", "joint_wros"),
    ("JT TEN", "joint_wros"),
    ("TEN IN COM", "joint_tic"),
]


# ---------- parsing
def read_csv(text):
    return list(csv.DictReader(io.StringIO(text)))


def load_securities():
    secs = json.loads((ROOT / "data" / "securities.json").read_text())
    by = {}
    for s in secs:
        if s["symbol"]:
            by["S:" + s["symbol"]] = s
        if s["cusip"]:
            by["C:" + s["cusip"]] = s
    return by


def load_accounts(rows):
    accts, order = {}, []
    for r in rows:
        n = r["Account Number"].strip()
        if n not in accts:
            accts[n] = {
                "num": n,
                "title": [
                    r["Account Title Line 1"].strip(),
                    r["Account Title Line 2"].strip(),
                    r["Account Title Line 3"].strip(),
                ],
                "type": r["Account Type"].strip(),
                "addr": [
                    r["Address Line 1"].strip(),
                    r["City"].strip(),
                    r["State"].strip(),
                    r["Zip"].strip(),
                ],
                "lines": [],
            }
            order.append(n)
        a = accts[n]
        a["lines"].append(
            {
                "n": len(a["lines"]) + 1,
                "symbol": r["Symbol"].strip(),
                "cusip": r["CUSIP"].strip(),
                "desc": r["Description"].strip(),
                "sectype": r["Security Type"].strip(),
                "qty": r["Quantity"].strip(),
                "price": r["Price"].strip(),
                "mv": float(r["Market Value"] or 0),
                "note": r["Note"].strip(),
            }
        )
    return [accts[n] for n in order]


def title_text(a):
    return "\n".join(x for x in a["title"] if x)


def acct_key(a):
    """The key a recorded Claude answer is stored under: everything Claude was shown about the account itself."""
    notes = "|".join(f"{ln['n']}:{ln['note']}" for ln in a["lines"] if ln["note"])
    return a["num"] + "|" + title_text(a) + "|" + notes


def row_text(c):
    return " | ".join(f"{k}: {v}" for k, v in c.items() if v and not k.startswith("_"))


# ---------- names
def toks(s):
    return [t for t in re.sub(r"[^A-Z0-9& ]", " ", s.upper()).split() if t]


def printed_key(first, last):
    f = first.upper().strip()
    f = C.ABBREV.get(f, f)
    return f + " " + last.upper().strip()


def contact_key(c):
    return c["First Name"].upper().strip() + " " + c["Last Name"].upper().strip()


def split_printed(name):
    """FIRST [MIDDLE...] LAST [SUFFIX] -> (first, last). Code assumes first-name-first order."""
    t = toks(name)
    t = [x for x in t if x != "&"]
    if t and t[-1] in C.SUFFIXES:
        t = t[:-1]
    if len(t) < 2:
        return None
    return t[0], t[-1]


# ---------- title rules (code only)
def parse_title(a):
    l1, l2, l3 = a["title"]
    out = {
        "registration": None,
        "names": [],
        "trust_name": "",
        "entity_name": "",
        "decedent": "",
        "utma_state": "",
    }
    if l1 == CUST_LINE:
        lab = l2
        if lab.startswith("INH IRA"):
            out["registration"] = "inherited_ira"
            m = re.match(r"INH IRA BENE OF (.+) DECD$", lab)
            out["decedent"] = m.group(1) if m else ""
        elif "ROTH" in lab:
            out["registration"] = "roth_ira"
        elif "ROLLOVER" in lab:
            out["registration"] = "rollover_ira"
        elif "SEP" in lab:
            out["registration"] = "sep_ira"
        elif lab == "IRA CONTRIBUTORY":
            out["registration"] = "traditional_ira"
        if l3.startswith("FBO "):
            out["names"] = [l3[4:]]
        return out
    if l1.endswith(" TTEE"):
        out["registration"] = "trust"
        out["names"] = [x.strip() for x in l1[: -len(" TTEE")].split(" & ")]
        out["trust_name"] = l2
        return out
    if l1.endswith(" CUST") and l3.startswith("UTMA "):
        out["registration"] = "utma"
        out["names"] = [l1[: -len(" CUST")], l2]
        out["utma_state"] = l3[5:].strip()
        return out
    if a["type"] == "BUSINESS":
        out["registration"] = "entity"
        out["entity_name"] = l1
        return out
    full = " ".join(x for x in (l1, l2, l3) if x)
    for mark, reg in JOINT_MARKS:
        if full.endswith(" " + mark) or full == mark or (" " + mark + " ") in (" " + full + " "):
            rest = full.replace(mark, "").strip()
            out["registration"] = reg
            out["names"] = [x.strip() for x in rest.split("&") if x.strip()]
            return out
    if a["type"] == "PERSONAL" and not l2 and "&" not in l1:
        out["registration"] = "individual"
        out["names"] = [l1]
    return out


def index_contacts(crm):
    persons, named = {}, {}
    for c in crm:
        if c["Type"] == "Person":
            persons.setdefault(contact_key(c), []).append(c["ID"])
        else:
            named.setdefault(c["Name"].upper().strip(), []).append(c["ID"])
    return persons, named


def code_map(a, idx):
    """Exact join on names. Returns a mapping or None when any name does not join to exactly one contact."""
    persons, named = idx
    p = parse_title(a)
    reg = p["registration"]
    if not reg:
        return None
    people = []
    for nm in p["names"]:
        sp = split_printed(nm)
        if not sp:
            return None
        hits = persons.get(printed_key(*sp), [])
        if len(hits) != 1:
            return None
        people.append({"contact": hits[0], "first": sp[0], "last": sp[1]})
    if reg == "trust":
        hits = named.get(p["trust_name"], [])
        if len(hits) != 1:
            return None
        owners = [hits[0]]
    elif reg == "entity":
        hits = named.get(p["entity_name"], [])
        if len(hits) != 1:
            return None
        owners = [hits[0]]
    elif reg == "utma":
        owners = [people[1]["contact"]]
    elif reg in C.JOINT_TYPES:
        if len(people) != 2:
            return None
        owners = [x["contact"] for x in people]
    else:
        if len(people) != 1:
            return None
        owners = [people[0]["contact"]]
    return {
        "registration": reg,
        "owners": owners,
        "people": people,
        "missing": [],
        "decedent": p["decedent"],
        "utma_state": p["utma_state"],
        "flags": [],
        "notes": {},
        "source": "code",
    }


def needs_claude(a, m, crm_by):
    if m is None:
        return True
    if any(ln["note"] for ln in a["lines"]):
        return True
    if m["registration"] in C.IRA_TYPES and any(crm_by[o].get("Notes") for o in m["owners"]):
        return True
    return False


def claude_map(a, ans, crm_by):
    """Check a recorded Claude answer in code. Returns (mapping or None, reason)."""
    if not ans or "error" in ans:
        return None, "no answer"
    if ans.get("confidence") == "low":
        return None, "Claude was not confident"
    tt = title_text(a)
    tt_flat = tt.replace("\n", " ")
    reg = ans.get("registration")
    if reg not in C.REGISTRATIONS:
        return None, "registration not recognised"
    people, missing = [], []
    for p in ans.get("people", []):
        f, la = (
            (p.get("first_as_printed") or "").upper(),
            (p.get("last_as_printed") or "").upper(),
        )
        if f not in tt_flat or la not in tt_flat or not f or not la:
            return None, "a printed name is not in the title"
        cid = p.get("contact_id")
        if cid:
            c = crm_by.get(cid)
            if not c:
                return None, "contact id not in the CRM"
            q = p.get("crm_quote") or ""
            if not q or q not in row_text(c):
                return None, "CRM quote not found in that contact"
            people.append({"contact": cid, "first": f, "last": la, "role": p.get("role", "")})
        else:
            missing.append({"first": f, "last": la, "role": p.get("role", "")})
    owners = []
    for o in ans.get("owner_contact_ids", []):
        if o not in crm_by:
            return None, "owner id not in the CRM"
        owners.append(o)
    if not owners:
        return None, "no owner matched"
    flags = []
    for fl in ans.get("flags", []):
        if fl.get("type") != "inherited_ira_titled_wrong":
            continue
        q = fl.get("quote") or ""
        ending = re.search(r"ending (\d{4})", q)
        if ending and ending.group(1) != a["num"][-4:]:
            continue  # the note names a different account of the same owner
        if q and any(q in (crm_by[o].get("Notes") or "") for o in owners):
            flags.append("inherited_ira_titled_wrong")
    notes = {}
    by_n = {ln["n"]: ln for ln in a["lines"]}
    for pn in ans.get("position_notes", []):
        ln = by_n.get(pn.get("line"))
        q = pn.get("quote") or ""
        if not ln or not q or q not in ln["note"]:
            continue
        notes[ln["n"]] = {"blocker": pn.get("blocker"), "action": pn.get("action", "")}
    p = parse_title(a)
    return {
        "registration": reg,
        "owners": owners,
        "people": people,
        "missing": missing,
        "decedent": p["decedent"],
        "utma_state": p["utma_state"] or (a["title"][2][5:].strip() if a["title"][2].startswith("UTMA ") else ""),
        "flags": flags,
        "notes": notes,
        "source": "claude",
    }, ""


def why_text(code):
    if code == "no answer":
        return "Needs mapping: the Claude step runs offline, and this account has no recorded answer"
    return "Claude's answer failed a code check (" + code + "); match the account by hand"


# ---------- positions
def line_blockers(ln, secs, use_notes, note_answer):
    out = []
    t, d = ln["sectype"], ln["desc"].upper()
    s = secs.get("S:" + ln["symbol"]) if ln["symbol"] else secs.get("C:" + ln["cusip"]) if ln["cusip"] else None
    if s:
        if s["securityType"] == "Open-End Fund" and any(w in s["name"] for w in C.MONEY_MARKET_WORDS):
            out.append("money_market")
        if s["symbol"] in C.ADVISOR_APPROVAL_FUNDS:
            out.append("advisor_approval_fund")
        sym = s["symbol"]
        if s["securityType"] == "Common Stock" and len(sym) == 5 and sym.endswith("F"):
            out.append("foreign_ordinary")
        if (
            s["securityType"] in ("ETP", "Common Stock", "ADR")
            and "." in ln["qty"]
            and float(ln["qty"]) != math.floor(float(ln["qty"]))
        ):
            out.append("fractional")
    elif t != "Cash":
        if "ANNUITY" in d:
            out.append("annuity_held_away")
        elif d.startswith("BROKERED CD") and not ln["cusip"]:
            out.append("cd_missing_cusip")
        elif t == "Alternative" or " LP " in f" {d} " or "NON-DTC" in d:
            out.append("non_dtc_alternative")
    if ln["note"]:
        if not use_notes:
            out.append("note_review")
        else:
            ans = note_answer.get(ln["n"])
            if ans is None:
                out.append("note_review")
            elif ans["blocker"] == "restricted_or_control":
                out.append("restricted_or_control")
    return out


def treatment(blockers, sectype):
    if sectype == "Cash":
        return "cash"
    if any(C.BLOCKERS[b][0] == "blocked" for b in blockers):
        return "blocked"
    if "money_market" in blockers:
        return "liquidate"
    return "in_kind"


# ---------- checks + assemble
def age_on(dob, asof):
    y, m, d = (int(x) for x in dob.split("-"))
    ay, am, ad = (int(x) for x in asof.split("-"))
    return ay - y - ((am, ad) < (m, d))


def run(crm_rows, pos_rows, answers, secs, use_claude=True):
    """answers: {acct_key: recorded Claude answer}. use_claude=False is the baseline (exact join + code rules)."""
    crm = crm_rows
    crm_by = {c["ID"]: c for c in crm}
    idx = index_contacts(crm)
    accts = load_accounts(pos_rows)
    exc = []
    maps = {}
    stats = {
        "accounts": len(accts),
        "mapped_code": 0,
        "mapped_claude": 0,
        "unmapped": 0,
        "sent_to_claude": 0,
        "claude_rejected": 0,
    }

    def add(
        typ,
        key,
        household,
        account="",
        contact="",
        evidence="",
        source="code",
        line=0,
        extra="",
    ):
        kind, reason, need = (
            C.EXCEPTIONS[typ]
            if typ in C.EXCEPTIONS
            else (
                "document" if C.BLOCKERS[typ][0] == "blocked" else "review",
                C.BLOCKERS[typ][1],
                C.BLOCKERS[typ][2],
            )
        )
        exc.append(
            {
                "id": key,
                "type": typ,
                "kind": kind,
                "household": household,
                "account": account,
                "contact": contact,
                "line": line,
                "reason": reason,
                "evidence": evidence,
                "needed": extra or need,
                "source": source,
            }
        )

    for a in accts:
        m = code_map(a, idx)
        why = ""
        if use_claude and needs_claude(a, m, crm_by):
            stats["sent_to_claude"] += 1
            cm, cm_why = claude_map(a, answers.get(acct_key(a)), crm_by)
            if cm is None:
                stats["claude_rejected"] += 1
                why = why_text(cm_why)
                # a code join that already worked stands; only the free text stays unread (sent to a person)
            else:
                m = cm
        if m is None:
            stats["unmapped"] += 1
            maps[a["num"]] = None
            add(
                "unmapped",
                "unmapped:" + a["num"],
                "",
                account=a["num"],
                evidence=title_text(a).replace("\n", " / "),
                extra=why,
            )
            continue
        stats["mapped_" + m["source"]] += 1
        maps[a["num"]] = m
    # account-level checks
    hh_of = {c["ID"]: c["Household"] for c in crm}
    seen_contact = set()
    for a in accts:
        m = maps[a["num"]]
        if not m:
            continue
        hh = hh_of[m["owners"][0]]
        src = m["source"]
        reg = m["registration"]
        for p in m["people"]:
            c = crm_by[p["contact"]]
            if c["Type"] == "Person" and printed_key(p["first"], p["last"]) != contact_key(c):
                add(
                    "name_mismatch",
                    f"name_mismatch:{a['num']}:{c['ID']}",
                    hh,
                    account=a["num"],
                    contact=c["ID"],
                    evidence=f"Custodian: {p['first']} {p['last']}; CRM: {c['First Name']} {c['Last Name']}",
                    source=src,
                )
        if reg in C.JOINT_TYPES and m["missing"]:
            mi = m["missing"][0]
            add(
                "jt_missing_owner",
                "jt_missing_owner:" + a["num"],
                hh,
                account=a["num"],
                evidence=f"{mi['first']} {mi['last']} is on the title",
                source=src,
            )
        if reg in C.JOINT_TYPES and len(m["owners"]) == 2 and hh_of[m["owners"][0]] != hh_of[m["owners"][1]]:
            add(
                "household_split",
                "household_split:" + a["num"],
                hh,
                account=a["num"],
                evidence=f"{hh_of[m['owners'][0]]} / {hh_of[m['owners'][1]]}",
                source=src,
            )
        o = crm_by[m["owners"][0]]
        if reg in C.IRA_TYPES and not o.get("IRA Beneficiaries") and o["ID"] not in seen_contact:
            seen_contact.add(o["ID"])
            add(
                "ira_no_beneficiary",
                "ira_no_beneficiary:" + o["ID"],
                hh,
                account=a["num"],
                contact=o["ID"],
                evidence="IRA Beneficiaries is blank",
                source=src,
            )
        if reg == "trust" and (not o.get("Trustees") or o.get("Trust Certification On File") != "Y"):
            add(
                "trust_no_trustee_cert",
                "trust_no_trustee_cert:" + o["ID"],
                hh,
                account=a["num"],
                contact=o["ID"],
                evidence=f"Trustees: {o.get('Trustees') or 'blank'}; certification on file: {o.get('Trust Certification On File') or 'blank'}",
                source=src,
            )
        if reg == "entity" and not o.get("Authorized Signers"):
            add(
                "entity_missing_signer",
                "entity_missing_signer:" + o["ID"],
                hh,
                account=a["num"],
                contact=o["ID"],
                evidence="Authorized Signers is blank",
                source=src,
            )
        if toks(a["addr"][0]) != toks(o.get("Street Line 1", "")) or a["addr"][3] != o.get("ZIP", ""):
            add(
                "address_mismatch",
                "address_mismatch:" + a["num"],
                hh,
                account=a["num"],
                evidence=f"Custodian: {a['addr'][0]}, {a['addr'][3]}; CRM: {o.get('Street Line 1', '')}, {o.get('ZIP', '')}",
                source=src,
            )
        if reg == "inherited_ira" and not m["decedent"]:
            add(
                "inherited_ira_titled_wrong",
                "inherited_ira_titled_wrong:" + a["num"],
                hh,
                account=a["num"],
                evidence="No decedent on the title",
                source=src,
            )
        elif "inherited_ira_titled_wrong" in m["flags"]:
            add(
                "inherited_ira_titled_wrong",
                "inherited_ira_titled_wrong:" + a["num"],
                hh,
                account=a["num"],
                evidence="Titled as an ordinary IRA; CRM note: " + (o.get("Notes") or ""),
                source="claude",
            )
        if reg == "utma" and o.get("Birth Date"):
            age = age_on(o["Birth Date"], C.AS_OF)
            lim = C.UTMA_AGE.get(m["utma_state"], 21)
            if age >= lim:
                add(
                    "utma_past_majority",
                    "utma_past_majority:" + a["num"],
                    hh,
                    account=a["num"],
                    evidence=f"Beneficiary is {age}; UTMA {m['utma_state']} ends at {lim}",
                    source=src,
                )
        # positions
        for ln in a["lines"]:
            for b in line_blockers(ln, secs, src == "claude", m["notes"]):
                if b in ("money_market", "fractional"):
                    continue
                extra = ""
                bsrc = "code"
                if b == "restricted_or_control":
                    bsrc = "claude"
                    extra = m["notes"][ln["n"]].get("action") or ""
                add(
                    b,
                    f"blocker:{a['num']}:{ln['n']}:{b}",
                    hh,
                    account=a["num"],
                    line=ln["n"],
                    evidence=f"{ln['symbol'] or ln['cusip'] or ''} {ln['desc']}".strip()
                    + (f" (note: {ln['note']})" if ln["note"] else ""),
                    source=bsrc,
                    extra=extra,
                )
    # CRM-only checks
    heads = {}
    for c in crm:
        if c["Type"] == "Person" and c["Household Title"] == "Head":
            heads.setdefault(c["Household"], []).append(c)
    for hh, hs in heads.items():
        people = {(h.get("Birth Date"), h.get("SSN Last 4")) for h in hs}  # a duplicate contact is not a second head
        if len(people) >= 2:
            add(
                "household_merged",
                "household_merged:" + hh,
                hh,
                evidence=" and ".join(f"{h['First Name']} {h['Last Name']}" for h in hs) + " are both Head",
            )
    seen = {}
    for c in crm:
        if c["Type"] != "Person" or not c.get("Birth Date") or not c.get("SSN Last 4"):
            continue
        k = c["Birth Date"] + "|" + c["SSN Last 4"]
        if k in seen:
            ids = sorted([seen[k]["ID"], c["ID"]])
            add(
                "duplicate_contact",
                "duplicate_contact:" + " ".join(ids),
                c["Household"],
                contact=" ".join(ids),
                evidence=f"{seen[k]['First Name']} {seen[k]['Last Name']} ({seen[k]['ID']}) and {c['First Name']} {c['Last Name']} ({c['ID']})",
            )
        else:
            seen[k] = c
    return assemble(accts, maps, exc, crm_by, secs, stats)


def assemble(accts, maps, exc, crm_by, secs, stats):
    hh_exc = {}
    for e in exc:
        if e["household"]:
            hh_exc.setdefault(e["household"], []).append(e)
    households = {}
    money = {
        "in_kind": 0.0,
        "liquidate": 0.0,
        "cash": 0.0,
        "blocked": 0.0,
        "unmapped": 0.0,
    }
    load = []
    for a in accts:
        m = maps[a["num"]]
        if not m:
            for ln in a["lines"]:
                money["unmapped"] += ln["mv"]
            continue
        hh = crm_by[m["owners"][0]]["Household"]
        h = households.setdefault(hh, {"household": hh, "accounts": [], "value": 0.0})
        h["accounts"].append(a["num"])
        for ln in a["lines"]:
            h["value"] += ln["mv"]
        owner_names = "; ".join(
            (crm_by[o].get("Name") or f"{crm_by[o]['First Name']} {crm_by[o]['Last Name']}") for o in m["owners"]
        )
        bene = crm_by[m["owners"][0]].get("IRA Beneficiaries", "") if m["registration"] in C.IRA_TYPES else ""
        for ln in a["lines"]:
            bl = line_blockers(ln, secs, m["source"] == "claude", m["notes"])
            tr = treatment(bl, ln["sectype"])
            money[tr] += ln["mv"]
            action = ""
            if "fractional" in bl:
                action = "cash in lieu of fraction"
            if "money_market" in bl:
                action = "sell to cash before transfer"
            load.append(
                {
                    "household": hh,
                    "account": a["num"],
                    "registration": m["registration"],
                    "owners": owner_names,
                    "beneficiaries": bene,
                    "line": ln["n"],
                    "symbol": ln["symbol"],
                    "cusip": ln["cusip"],
                    "description": ln["desc"],
                    "quantity": ln["qty"],
                    "market_value": f"{ln['mv']:.2f}",
                    "transfer": tr,
                    "action": action,
                }
            )
    for hh, h in households.items():
        es = hh_exc.get(hh, [])
        h["exceptions"] = len(es)
        h["status"] = "ready" if not es else "documents" if any(e["kind"] == "document" for e in es) else "review"
        h["value"] = round(h["value"], 2)
    summary = {
        "households": len(households),
        "ready": sum(1 for h in households.values() if h["status"] == "ready"),
        "documents": sum(1 for h in households.values() if h["status"] == "documents"),
        "review": sum(1 for h in households.values() if h["status"] == "review"),
        "unmapped_accounts": stats["unmapped"],
        "money": {k: round(v, 2) for k, v in money.items()},
        "exceptions": len(exc),
        "by_type": {},
        "docs_to_request": sum(1 for e in exc if e["kind"] == "document"),
        "stats": stats,
    }
    for e in exc:
        summary["by_type"][e["type"]] = summary["by_type"].get(e["type"], 0) + 1
    summary["by_type"] = dict(sorted(summary["by_type"].items()))
    exc.sort(key=lambda e: (e["household"], e["account"], e["line"], e["id"]))
    ready = {hh for hh, h in households.items() if h["status"] == "ready"}
    return {
        "summary": summary,
        "households": sorted(households.values(), key=lambda h: h["household"]),
        "exceptions": exc,
        "load": [r for r in load if r["household"] in ready],
        "maps": {k: v for k, v in maps.items()},
    }
