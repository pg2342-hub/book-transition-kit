"""Shared constants. web/src/rules.ts carries the same tables; tests/test_parity.py proves the two agree."""

AS_OF = "2026-12-10"  # date the book is checked as of (ages, UTMA majority)
SEED = 20261210

# Firm sizing, from the firm's real Form ADV Part 1A (Item 5.D and 5.F, filed 2026-04-08). The firm is not named here.
ADV = {
    "regulatory_aum": 472_094_713,
    "accounts": 948,
    "clients_individual": 192,
    "aum_individual": 58_229_104,
    "clients_hnw": 98,
    "aum_hnw": 346_379_296,
    "clients_pension_plans": 82,
    "custodian": "Schwab",
}
HOUSEHOLDS = 250  # synthetic book: the individual and high net worth side of the firm (plans left out)

# Registration types the pipeline can assign
REGISTRATIONS = [
    "individual",
    "joint_wros",
    "joint_tic",
    "traditional_ira",
    "roth_ira",
    "rollover_ira",
    "sep_ira",
    "inherited_ira",
    "trust",
    "utma",
    "entity",
]
IRA_TYPES = {"traditional_ira", "roth_ira", "rollover_ira", "sep_ira", "inherited_ira"}
JOINT_TYPES = {"joint_wros", "joint_tic"}

# Age of majority for UTMA accounts by state (custodianship ends; the account must be re-registered to the owner)
UTMA_AGE = {"NY": 21, "NJ": 21, "CT": 21, "PA": 21, "FL": 21}

# Abbreviations custodians print in old account titles; expanded before names are compared
ABBREV = {
    "ROBT": "ROBERT",
    "WM": "WILLIAM",
    "CHAS": "CHARLES",
    "THOS": "THOMAS",
    "JAS": "JAMES",
    "ELIZ": "ELIZABETH",
    "MARGT": "MARGARET",
    "JOS": "JOSEPH",
    "BENJ": "BENJAMIN",
    "CATH": "CATHERINE",
}
SUFFIXES = {"JR", "SR", "II", "III", "IV"}

# Funds available only through approved advisors: the receiving side must confirm the firm's approval carries over
ADVISOR_APPROVAL_FUNDS = {"DFSVX", "DFLVX", "DFIEX"}
MONEY_MARKET_WORDS = ("MONEY", "MNY", "MMKT")

# Exception types: what each means and what the person working the queue needs to get
EXCEPTIONS = {
    "unmapped": (
        "review",
        "Account not matched to a CRM household",
        "Match the account to a household by hand",
    ),
    "name_mismatch": (
        "review",
        "Owner name on the custodian title differs from the CRM",
        "Confirm the legal name; update the CRM or collect name-change proof (for example a marriage certificate)",
    ),
    "jt_missing_owner": (
        "document",
        "Joint account owner is not in the CRM",
        "Collect the second owner's details and ID for the new account application",
    ),
    "ira_no_beneficiary": (
        "document",
        "IRA owner has no beneficiary on file",
        "Get a signed beneficiary designation for the new IRA",
    ),
    "trust_no_trustee_cert": (
        "document",
        "Trust has no trustee or certification of trust on file",
        "Request the certification of trust (trustee names and powers)",
    ),
    "address_mismatch": (
        "review",
        "Address on the custodian account differs from the CRM",
        "Confirm the current address with the client before the transfer form is sent",
    ),
    "duplicate_contact": (
        "review",
        "Two CRM contacts share a birth date and SSN last 4",
        "Merge the duplicate contacts",
    ),
    "entity_missing_signer": (
        "document",
        "Entity account has no authorized signer on file",
        "Request the resolution or operating agreement naming the authorized signers",
    ),
    "inherited_ira_titled_wrong": (
        "document",
        "Inherited IRA is not titled as inherited (no decedent named)",
        "Re-title as an inherited IRA naming the decedent; request the death certificate",
    ),
    "utma_past_majority": (
        "document",
        "UTMA beneficiary is past the age of majority",
        "Re-register the account to the now-adult owner (new account application in their name)",
    ),
    "household_split": (
        "review",
        "Joint owners sit in different CRM households",
        "Merge the two CRM households before the household is moved",
    ),
    "household_merged": (
        "review",
        "CRM household has two heads with no shared account",
        "Split the CRM household so each family moves on its own paperwork",
    ),
}

# Position-level blockers: transfer treatment and what to do
BLOCKERS = {
    "money_market": (
        "liquidate",
        "Money market fund",
        "Sell to cash before the transfer; cash moves with the account",
    ),
    "fractional": (
        "in_kind",
        "Fractional share",
        "Whole shares move in kind; the fraction is paid as cash in lieu",
    ),
    "advisor_approval_fund": (
        "blocked",
        "Fund sold only through approved advisors",
        "Confirm the fund family's approval for the firm at the receiving custodian, or exchange before moving",
    ),
    "foreign_ordinary": (
        "blocked",
        "Foreign ordinary share (not an ADR)",
        "Confirm the receiving custodian settles this ordinary share; otherwise convert to the ADR or sell",
    ),
    "non_dtc_alternative": (
        "blocked",
        "Alternative investment not held at DTC",
        "Re-register with the sponsor on a change-of-custodian form; it does not move on the standard transfer",
    ),
    "annuity_held_away": (
        "blocked",
        "Annuity held at the insurance carrier",
        "Change of broker-dealer form with the carrier; it does not move with the custodian transfer",
    ),
    "cd_missing_cusip": (
        "blocked",
        "Brokered CD with no CUSIP in the export",
        "Get the CUSIP from the delivering custodian so the CD can move in kind",
    ),
    "restricted_or_control": (
        "blocked",
        "Restricted or control stock",
        "Needs issuer counsel's Rule 144 opinion and transfer agent sign-off before it can move",
    ),
    "note_review": (
        "blocked",
        "Position note not read",
        "Read the custodian note before transfer",
    ),
}
