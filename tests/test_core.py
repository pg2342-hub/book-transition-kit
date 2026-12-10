import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from btk import core  # noqa: E402
from btk.gen import Book  # noqa: E402


def acct(l1, l2="", l3="", typ="PERSONAL"):
    return {"num": "1", "title": [l1, l2, l3], "type": typ, "addr": ["", "", "", ""], "lines": []}


def test_sample_book_rebuilds_byte_for_byte(tmp_path):
    Book().build().write(tmp_path)
    for name in ("sample_crm_contacts_SYNTHETIC.csv", "sample_custodian_positions_SYNTHETIC.csv", "truth.jsonl"):
        assert (tmp_path / name).read_bytes() == (ROOT / "data" / name).read_bytes(), name


def test_title_rules():
    p = core.parse_title(acct("CHARLES SCHWAB & CO INC CUST", "INH IRA BENE OF MARY ROE DECD", "FBO JOHN Q ROE", "IRA"))
    assert p["registration"] == "inherited_ira" and p["decedent"] == "MARY ROE" and p["names"] == ["JOHN Q ROE"]
    p = core.parse_title(acct("JOHN Q ROE &", "JANE R ROE JT TEN WROS"))
    assert p["registration"] == "joint_wros" and p["names"] == ["JOHN Q ROE", "JANE R ROE"]
    p = core.parse_title(acct("JOHN Q ROE & JANE R ROE", "TEN IN COM"))
    assert p["registration"] == "joint_tic"
    p = core.parse_title(acct("JANE R ROE CUST", "AMY T ROE", "UTMA NY", "CUSTODIAL"))
    assert p["registration"] == "utma" and p["utma_state"] == "NY"
    p = core.parse_title(acct("JOHN Q ROE TTEE", "ROE FAMILY TRUST", "U/A DTD 01/02/2010", "TRUST"))
    assert p["registration"] == "trust" and p["trust_name"] == "ROE FAMILY TRUST"


def test_abbreviations_join():
    assert core.printed_key("ROBT", "ROE") == "ROBERT ROE"


def test_claude_answer_rejected_when_quote_missing():
    a = acct("ROE JOHN Q")
    crm = {"C1": {"ID": "C1", "Type": "Person", "First Name": "John", "Last Name": "Roe", "Street Line 1": "1 MAIN ST"}}
    ans = {
        "registration": "individual",
        "confidence": "high",
        "people": [
            {
                "first_as_printed": "JOHN",
                "last_as_printed": "ROE",
                "role": "owner",
                "contact_id": "C1",
                "crm_quote": "Street Line 1: 9 ELM ST",
            }
        ],
        "owner_contact_ids": ["C1"],
        "flags": [],
        "position_notes": [],
    }
    m, why = core.claude_map(a, ans, crm)
    assert m is None and "quote" in why
    ans["people"][0]["crm_quote"] = "Street Line 1: 1 MAIN ST"
    m, why = core.claude_map(a, ans, crm)
    assert m and m["owners"] == ["C1"]
    ans["people"][0]["first_as_printed"] = "JON"
    m, why = core.claude_map(a, ans, crm)
    assert m is None


def test_position_rules():
    secs = core.load_securities()
    ln = {"n": 1, "symbol": "NSRGF", "cusip": "", "desc": "NESTLE", "sectype": "Common Stock", "qty": "10", "note": ""}
    assert core.line_blockers(ln, secs, True, {}) == ["foreign_ordinary"]
    ln = {"n": 1, "symbol": "VTI", "cusip": "", "desc": "VTI", "sectype": "ETP", "qty": "10.25", "note": ""}
    assert core.line_blockers(ln, secs, True, {}) == ["fractional"]
    ln = {
        "n": 1,
        "symbol": "",
        "cusip": "",
        "desc": "BROKERED CD 4.10% DUE 06/15/2027",
        "sectype": "CD",
        "qty": "1",
        "note": "",
    }
    assert core.line_blockers(ln, secs, True, {}) == ["cd_missing_cusip"]
    ln = {"n": 2, "symbol": "IBM", "cusip": "", "desc": "IBM", "sectype": "Common Stock", "qty": "5", "note": "X"}
    assert core.line_blockers(ln, secs, False, {}) == ["note_review"]
    assert core.line_blockers(ln, secs, True, {2: {"blocker": "restricted_or_control"}}) == ["restricted_or_control"]


def test_committed_scores_are_current():
    sc = json.loads((ROOT / "out" / "score.json").read_text())
    assert sc["baseline"]["score"]["mapping"]["wrong"] == 0  # an exact join never guesses
