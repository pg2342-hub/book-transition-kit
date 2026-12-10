"""The Claude step: only for accounts the code could not settle (a name that does not join, a title the rules
cannot read, a custodian note, or an IRA whose owner has a CRM note). Claude returns structured JSON with the
exact text it relied on; btk.core.claude_map checks every quote and id in code before anything is used."""

from . import config as C
from .core import acct_key, row_text, title_text, toks

MODEL = "claude-opus-5-5"
EFFORT = "low"

SYSTEM = """You map accounts from a custodian export to people in a wealth management firm's CRM, for a firm moving its book to a new custodian. You read one account at a time.

How custodian account titles are written (the delivering custodian's conventions):
- Individual: the owner's legal name, e.g. "PETER F KOWALSKI". Some old titles put the last name first ("KOWALSKI PETER F") or abbreviate the first name (ROBT = ROBERT, WM = WILLIAM, CHAS = CHARLES, THOS = THOMAS, JAS = JAMES, ELIZ = ELIZABETH, MARGT = MARGARET, JOS = JOSEPH, BENJ = BENJAMIN, CATH = CATHERINE).
- Joint: two owners joined by "&", with a marker: "JT TEN WROS", "JTWROS" or "JT TEN" (joint tenants with right of survivorship, registration joint_wros) or "TEN IN COM" (tenants in common, joint_tic). The two names may be split across lines.
- IRA: line 1 "CHARLES SCHWAB & CO INC CUST", line 2 the plan ("IRA CONTRIBUTORY" traditional_ira, "ROTH CONTRIBUTORY IRA" roth_ira, "IRA ROLLOVER" rollover_ira, "SEP-IRA" sep_ira, "INH IRA BENE OF <decedent> DECD" inherited_ira), line 3 "FBO <owner>".
- Trust: "<trustee names> TTEE" / "<TRUST NAME>" / "U/A DTD <date>". The owner is the trust (a CRM contact of Type Trust); trustees are people.
- UTMA: "<custodian> CUST" / "<minor>" / "UTMA <state>". The owner is the minor.
- Entity: the entity's name (Account Type BUSINESS). The owner is the CRM contact of Type Company.

The CRM may differ from the custodian's legal names: a nickname entered as the first name (Bob for Robert), a married name where the custodian still has the maiden name (the CRM may or may not list the maiden name), a typo, or a spouse filed under a separate household. A joint owner may be missing from the CRM entirely. Birth dates are not on the title, so lean on names, address, household, spouse and maiden-name fields to decide. Never pick a contact just because the last name matches; if two contacts fit equally, say so with low confidence.

Return:
- registration: one of individual, joint_wros, joint_tic, traditional_ira, roth_ira, rollover_ira, sep_ira, inherited_ira, trust, utma, entity. Read it from the title as printed.
- people: every person named on the title (owners, joint owners, trustees, UTMA custodian and minor). For each: first_as_printed and last_as_printed copied exactly from the title (uppercase as printed), role, contact_id of the CRM person it is (or null if no CRM contact is that person), and crm_quote: a short exact substring of that contact's CRM row that shows it is the same person (for example "Maiden Name: Hughes" or "Street Line 1: 257 HUDSON ST APT 17B"). For an abbreviated first name, copy the abbreviation as printed.
- owner_contact_ids: the account owner(s): both joint owners when both are in the CRM, the trust contact for a trust, the company contact for an entity, the minor for a UTMA, the owner for an IRA or individual account.
- flags: add {"type": "inherited_ira_titled_wrong", "quote": <exact text from the owner's CRM Notes>} only when the owner's CRM notes say this IRA was inherited but the title is not an inherited IRA title.
- position_notes: for every position line that has a custodian note, decide whether the note makes the position restricted or control stock that cannot move on a standard transfer (restricted legend, affiliate or control person, Form 144 needed, lockup not yet ended) or not (legend already removed, a client preference, tax or cost basis remarks). Give the line number, blocker ("restricted_or_control" or "none"), the action needed in plain words for a restricted position, and quote: an exact substring of the note.
- confidence: high, medium or low for the mapping as a whole."""

SCHEMA = {
    "type": "object",
    "properties": {
        "registration": {"type": "string", "enum": C.REGISTRATIONS},
        "people": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "first_as_printed": {"type": "string"},
                    "last_as_printed": {"type": "string"},
                    "role": {
                        "type": "string",
                        "enum": [
                            "owner",
                            "joint_owner",
                            "trustee",
                            "utma_custodian",
                            "minor",
                        ],
                    },
                    "contact_id": {"type": ["string", "null"]},
                    "crm_quote": {"type": "string"},
                },
                "required": [
                    "first_as_printed",
                    "last_as_printed",
                    "role",
                    "contact_id",
                    "crm_quote",
                ],
                "additionalProperties": False,
            },
        },
        "owner_contact_ids": {"type": "array", "items": {"type": "string"}},
        "flags": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": ["inherited_ira_titled_wrong"]},
                    "quote": {"type": "string"},
                },
                "required": ["type", "quote"],
                "additionalProperties": False,
            },
        },
        "position_notes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "line": {"type": "integer"},
                    "blocker": {
                        "type": "string",
                        "enum": ["restricted_or_control", "none"],
                    },
                    "action": {"type": "string"},
                    "quote": {"type": "string"},
                },
                "required": ["line", "blocker", "action", "quote"],
                "additionalProperties": False,
            },
        },
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": [
        "registration",
        "people",
        "owner_contact_ids",
        "flags",
        "position_notes",
        "confidence",
    ],
    "additionalProperties": False,
}

BOILER = {
    "CHARLES",
    "SCHWAB",
    "CO",
    "INC",
    "CUST",
    "IRA",
    "CONTRIBUTORY",
    "ROTH",
    "ROLLOVER",
    "SEP",
    "INH",
    "BENE",
    "OF",
    "DECD",
    "FBO",
    "JT",
    "TEN",
    "WROS",
    "JTWROS",
    "IN",
    "COM",
    "TTEE",
    "U",
    "A",
    "DTD",
    "UTMA",
    "FAMILY",
    "TRUST",
    "LLC",
    "&",
}


def candidates(a, crm, cap=12):
    """Code picks the CRM contacts Claude may choose from: households ranked by their best name or address
    overlap with the account, whole households in that order, up to the cap."""
    words = {w for w in toks(" ".join(a["title"])) if w not in BOILER and len(w) > 1 and not w.isdigit()}
    words |= {C.ABBREV[w] for w in words if w in C.ABBREV}
    street = toks(a["addr"][0])
    best = {}
    for c in crm:
        s = 0
        for f in ("Last Name", "Maiden Name", "Name"):
            if set(toks(c.get(f, ""))) & words:
                s += 3
        if c.get("First Name", "").upper() in words:
            s += 1
        if toks(c.get("Street Line 1", "")) == street:
            s += 2
        if s:
            hh = c["Household"]
            best[hh] = max(best.get(hh, 0), s)
    order = sorted(best, key=lambda h: (-best[h], h))
    pick = []
    for hh in order:
        members = [c for c in crm if c["Household"] == hh]
        if pick and len(pick) + len(members) > cap:
            continue
        pick += members
    return pick


def prompt(a, crm):
    lines = [f"Account {a['num']} (Account Type {a['type']})", "Title as printed:"]
    lines += [f"  line {i}: {t}" for i, t in enumerate(a["title"], 1) if t]
    lines.append(f"Address on the account: {', '.join(x for x in a['addr'] if x)}")
    notes = [ln for ln in a["lines"] if ln["note"]]
    if notes:
        lines.append("Position lines with custodian notes:")
        lines += [
            f"  line {ln['n']}: {ln['symbol'] or ln['cusip']} {ln['desc']}, qty {ln['qty']}. Note: {ln['note']}"
            for ln in notes
        ]
    lines.append("")
    lines.append("CRM contacts you may choose from:")
    for c in candidates(a, crm):
        lines.append("- " + row_text(c))
    return "\n".join(lines)


def request_id(a):
    return "a" + a["num"]


__all__ = [
    "MODEL",
    "EFFORT",
    "SYSTEM",
    "SCHEMA",
    "prompt",
    "acct_key",
    "title_text",
    "request_id",
]
