"""Send the accounts the code cannot settle to Claude (Message Batches), one recorded run per file in runs/.
A run is reused, never paid for twice, when model, effort, system prompt and the account's prompt are unchanged."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from btk import claude as K  # noqa: E402
from btk import core  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def h(s):
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def todo():
    crm = core.read_csv((ROOT / "data" / "sample_crm_contacts_SYNTHETIC.csv").read_text())
    pos = core.read_csv((ROOT / "data" / "sample_custodian_positions_SYNTHETIC.csv").read_text())
    crm_by = {c["ID"]: c for c in crm}
    idx = core.index_contacts(crm)
    out = []
    for a in core.load_accounts(pos):
        if core.needs_claude(a, core.code_map(a, idx), crm_by):
            out.append((a, K.prompt(a, crm)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--runs",
        type=int,
        default=1,
        help="run numbers 1..N must exist on disk after this",
    )
    ap.add_argument("--only", default="", help="comma-separated account numbers (fix loop)")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--label", default="", help="written next to the batch in out/spend.json")
    args = ap.parse_args()
    items = todo()
    sys_h = h(K.MODEL + K.EFFORT + K.SYSTEM + json.dumps(K.SCHEMA, sort_keys=True))
    if args.dry:
        chars = sum(len(p) for _, p in items)
        print(
            len(items),
            "accounts need Claude;",
            chars // len(items),
            "chars per prompt;",
            len(K.SYSTEM),
            "system chars",
        )
        return
    import anthropic

    from btk.llm import params, run_batch

    client = anthropic.Anthropic()
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    spend_f = ROOT / "out" / "spend.json"
    spend = json.loads(spend_f.read_text()) if spend_f.exists() else {"batches": [], "total": 0.0}
    for n in range(1, args.runs + 1):
        f = ROOT / "runs" / f"run{n}.json"
        rec = json.loads(f.read_text()) if f.exists() else {"answers": {}, "prompt_hash": {}}
        send = []
        for a, p in items:
            k = core.acct_key(a)
            ph = h(sys_h + p)
            if only and a["num"] not in only:
                continue
            if rec["prompt_hash"].get(k) == ph and "error" not in rec["answers"].get(k, {"error": 1}) and not only:
                continue
            send.append(
                (
                    K.request_id(a),
                    params(K.MODEL, K.EFFORT, K.SYSTEM, K.SCHEMA, p, max_tokens=3000),
                    k,
                    ph,
                )
            )
        if not send:
            print(f"run {n}: nothing to send")
            continue
        res, usage, cost = run_batch(client, [(i, p) for i, p, _, _ in send])
        for i, _, k, ph in send:
            rec["answers"][k] = res.get(i, {"error": "missing"})
            rec["prompt_hash"][k] = ph
        rec["answers"] = dict(sorted(rec["answers"].items()))
        rec["prompt_hash"] = dict(sorted(rec["prompt_hash"].items()))
        f.write_text(json.dumps(rec, indent=1, sort_keys=True) + "\n")
        spend["batches"].append(
            {
                "run": n,
                "label": f"{args.label} run {n}".strip(),
                "requests": len(send),
                "usage": usage,
                "cost": cost,
                "only": sorted(only),
            }
        )
        spend["total"] = round(sum(b["cost"] for b in spend["batches"]), 4)
        spend_f.write_text(json.dumps(spend, indent=1) + "\n")
        errs = sum(1 for i, *_ in send if "error" in res.get(i, {"error": 1}))
        print(
            f"run {n}: {len(send)} sent, {errs} errors, ${cost:.2f}; total ${spend['total']:.2f}",
            flush=True,
        )
        if spend["total"] > float(os.environ.get("BTK_BUDGET", "22")):
            sys.exit("budget reached; stopping")


if __name__ == "__main__":
    main()
