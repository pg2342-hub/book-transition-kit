"""Score a pipeline result against the injected ground truth (data/truth.jsonl)."""

from . import config as C

ISSUE_TYPES = [t for t in C.EXCEPTIONS if t != "unmapped"]
BLOCK_TYPES = [b for b, v in C.BLOCKERS.items() if v[0] == "blocked" and b != "note_review"]


def truth_keys(truth):
    keys, alias = {}, {}
    for t in truth:
        if t["kind"] == "issue" and t["type"] == "duplicate_contact":
            a, b = t["contact"].split(" ")
            alias[b] = a
    for t in truth:
        if t["kind"] == "issue":
            typ = t["type"]
            if typ == "name_mismatch":
                k = f"{typ}:{t['account']}:{t['contact']}"
            elif typ in (
                "ira_no_beneficiary",
                "trust_no_trustee_cert",
                "entity_missing_signer",
                "duplicate_contact",
            ):
                k = f"{typ}:{t['contact']}"
            elif typ == "household_merged":
                k = f"{typ}:{t['household']}"
            else:
                k = f"{typ}:{t['account']}"
            keys[k] = typ
        elif t["kind"] == "blocker" and t["type"] in BLOCK_TYPES:
            keys[f"blocker:{t['account']}:{t['line']}:{t['type']}"] = t["type"]
    return keys, alias


def canon(eid, alias):
    parts = eid.split(":")
    if parts[0] in ("name_mismatch",):
        parts[2] = alias.get(parts[2], parts[2])
    elif parts[0] in ("ira_no_beneficiary",):
        parts[1] = alias.get(parts[1], parts[1])
    return ":".join(parts)


def score(result, truth):
    keys, alias = truth_keys(truth)
    maps = result["maps"]
    tmap = {t["account"]: t for t in truth if t["kind"] == "map"}
    m = {
        "correct": 0,
        "wrong": 0,
        "unmapped": 0,
        "correct_by_code": 0,
        "correct_by_claude": 0,
        "wrong_by_code": 0,
        "wrong_by_claude": 0,
    }
    wrong = []
    for acct, t in tmap.items():
        p = maps.get(acct)
        if not p:
            m["unmapped"] += 1
            continue
        want = {alias.get(x, x) for x in t["owners"]}
        got = {alias.get(x, x) for x in p["owners"]}
        if want == got:
            m["correct"] += 1
            m["correct_by_" + p["source"]] += 1
        else:
            m["wrong"] += 1
            m["wrong_by_" + p["source"]] += 1
            wrong.append(acct)
    src = {a: (p["source"] if p else "none") for a, p in maps.items()}
    found = {}
    for e in result["exceptions"]:
        if e["type"] in ("unmapped", "note_review"):
            continue
        k = canon(e["id"], alias)
        via = "claude" if e["source"] == "claude" or src.get(e["account"]) == "claude" else "code"
        found[k] = (e["type"], via)
    rows = {}
    for typ in ISSUE_TYPES + BLOCK_TYPES:
        rows[typ] = {"truth": 0, "code": 0, "claude": 0, "missed": 0, "false": 0}
    for k, typ in keys.items():
        r = rows[typ]
        r["truth"] += 1
        if k in found:
            r[found[k][1]] += 1
        else:
            r["missed"] += 1
    false = []
    for k, (typ, _) in found.items():
        if k not in keys:
            rows[typ]["false"] += 1
            false.append(k)
    tp = sum(r["code"] + r["claude"] for r in rows.values())
    fp = sum(r["false"] for r in rows.values())
    fn = sum(r["missed"] for r in rows.values())
    return {
        "mapping": m,
        "by_type": rows,
        "caught": tp,
        "missed": fn,
        "false_flags": fp,
        "precision": round(tp / (tp + fp), 4) if tp + fp else 0,
        "recall": round(tp / (tp + fn), 4) if tp + fn else 0,
        "wrong_accounts": sorted(wrong),
        "false_keys": sorted(false),
        "missed_keys": sorted(k for k in keys if k not in found),
    }
