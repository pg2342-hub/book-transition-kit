"""Rebuild every output from committed files (no API calls): baseline, each recorded run, scores, load file,
exception queue, and the data the demo page loads."""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from btk import core, score  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
SHOWN_RUN = 1  # the recorded run the demo page replays


def load():
    crm = core.read_csv((ROOT / "data" / "sample_crm_contacts_SYNTHETIC.csv").read_text())
    pos = core.read_csv((ROOT / "data" / "sample_custodian_positions_SYNTHETIC.csv").read_text())
    truth = [json.loads(x) for x in (ROOT / "data" / "truth.jsonl").read_text().splitlines()]
    return crm, pos, truth


def runs():
    out = {}
    for f in sorted((ROOT / "runs").glob("run*.json")):
        out[int(f.stem[3:])] = json.loads(f.read_text())["answers"]
    return out


def write_csv(path, rows, cols):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    crm, pos, truth = load()
    secs = core.load_securities()
    OUT.mkdir(exist_ok=True)
    base = core.run(crm, pos, {}, secs, use_claude=False)
    scores = {
        "baseline": {"summary": base["summary"], "score": score.score(base, truth)},
        "runs": {},
    }
    rs = runs()
    results = {}
    for n, ans in rs.items():
        r = core.run(crm, pos, ans, secs)
        results[n] = r
        scores["runs"][str(n)] = {
            "summary": r["summary"],
            "score": score.score(r, truth),
        }
    if len(results) >= 2:
        ns = sorted(results)
        same_map = sum(
            1
            for a in results[ns[0]]["maps"]
            if len({json.dumps(results[n]["maps"][a] and sorted(results[n]["maps"][a]["owners"])) for n in ns}) == 1
        )
        ids = [{e["id"] for e in results[n]["exceptions"]} for n in ns]
        scores["agreement"] = {
            "runs": ns,
            "accounts_same_mapping": same_map,
            "accounts": len(results[ns[0]]["maps"]),
            "exceptions_in_all_runs": len(set.intersection(*ids)),
            "exceptions_in_any_run": len(set.union(*ids)),
        }
    (OUT / "score.json").write_text(json.dumps(scores, indent=1, sort_keys=True) + "\n")
    if SHOWN_RUN in results:
        r = results[SHOWN_RUN]
        slim = {k: r[k] for k in ("summary", "households", "exceptions")}
        (OUT / "result.json").write_text(json.dumps(slim, indent=1, sort_keys=True) + "\n")
        write_csv(OUT / "exceptions.csv", r["exceptions"], list(r["exceptions"][0].keys()))
        write_csv(OUT / "load_file.csv", r["load"], list(r["load"][0].keys()))
        # what the page replays: only the recorded answers, keyed exactly as the code builds the key
        docs = ROOT / "docs" / "data"
        docs.mkdir(parents=True, exist_ok=True)
        (docs / "answers.json").write_text(json.dumps(rs[SHOWN_RUN], sort_keys=True, separators=(",", ":")) + "\n")
        for name in (
            "sample_crm_contacts_SYNTHETIC.csv",
            "sample_custodian_positions_SYNTHETIC.csv",
        ):
            (docs / name).write_text((ROOT / "data" / name).read_text())
        sec = json.loads((ROOT / "data" / "securities.json").read_text())
        (docs / "securities.json").write_text(json.dumps(sec, sort_keys=True, separators=(",", ":")) + "\n")
        page = {
            "score": scores,
            "spend": json.loads((OUT / "spend.json").read_text()) if (OUT / "spend.json").exists() else {},
        }
        (docs / "results.json").write_text(json.dumps(page, sort_keys=True, separators=(",", ":")) + "\n")
    b = scores["baseline"]["score"]
    print(
        "baseline mapping",
        b["mapping"],
        "caught",
        b["caught"],
        "missed",
        b["missed"],
        "false",
        b["false_flags"],
    )
    for n, s in scores["runs"].items():
        s = s["score"]
        print(
            f"run {n} mapping",
            s["mapping"],
            "caught",
            s["caught"],
            "missed",
            s["missed"],
            "false",
            s["false_flags"],
        )


if __name__ == "__main__":
    main()
