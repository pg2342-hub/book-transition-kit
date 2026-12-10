"""SYNTHETIC book generator. Every person, address and account here is invented; holdings are real securities
(data/securities.json). Known data issues are injected at set rates and written to data/truth.jsonl."""

import csv
import json
import random
from datetime import date
from pathlib import Path

from . import config as C

FIRST_M = "James Robert John Michael William David Richard Joseph Thomas Charles Christopher Daniel Matthew Anthony Andrew Edward Benjamin Samuel Jonathan Alexander Nicholas Theodore Peter Henry Steven Paul Kevin Brian Eric Gregory Arjun Ravi Hiroshi Kenji Luis Carlos Mateo Omar Tariq Wei Jun Marcus Felix Simon Oliver Lucas Adrian Vincent Raymond Martin Dennis Harold Walter Frank Gerald Howard Leonard Stuart Neil".split()
FIRST_F = "Mary Patricia Jennifer Linda Elizabeth Barbara Susan Margaret Catherine Sarah Karen Nancy Lisa Deborah Rebecca Laura Amy Anna Emily Rachel Julia Ellen Diane Joan Alice Helen Ruth Claire Naomi Grace Priya Anjali Yuki Mei Sofia Isabel Lucia Fatima Leila Hannah Miriam Esther Ingrid Astrid Monica Teresa Carmen Rosa Judith Marilyn Evelyn Dorothy Frances Irene Vivian Lillian Gloria Joyce Sylvia".split()
LAST = "Abernathy Abrams Albright Alvarez Amsel Anand Archer Arnaud Ashworth Bachman Baird Balakrishnan Bancroft Barlow Becker Bennett Berglund Bhatt Birnbaum Blackwell Blum Bose Brandt Brennan Bristow Brody Calderon Calloway Caruso Carver Castellano Chandra Chen Cheng Cohen Coleman Conti Corbett Costa Crane Cullen Dalton Danforth DeLuca Delgado Dempsey Desai Dietrich Doherty Donnelly Drummond Duarte Dunleavy Eckhart Edelman Ellery Ellison Engel Eriksen Esposito Everett Falkner Farrell Feldman Fenwick Ferraro Fischer Fitzgerald Fleming Forsythe Fujita Gallagher Galloway Garber Gaspard Gentile Gilmore Goldberg Gordon Gould Grady Greenbaum Gupta Haddad Hadley Hale Halvorsen Hammond Harrington Hartley Hayashi Heller Hendricks Herrera Hoffman Holloway Horvath Huang Hurwitz Ibarra Ingram Ishikawa Ivanova Iyer Jacobs Jaffe Jankowski Jansen Jarvis Jensen Joshi Kagan Kalra Kaplan Katz Keller Kennedy Kerrigan Kessler Khoury Kimura Kirby Klopp Koenig Kowalski Kramer Krishnan Kumar Lachance Landry Langley Larsen Lau Lefebvre Lerner Lieberman Lindgren Lindqvist Lockhart Lombardi Lowell Lund Macias Madden Malhotra Mancini Markowitz Marsh Matsuda McAllister McCarthy Medina Mehta Mendel Merritt Meyer Milstein Mitra Molina Montague Moreno Morrow Mortimer Mueller Murata Nadler Nair Nakamura Navarro Nguyen Nolan Norberg Novak Nyberg Oakley Obi Ochoa Oduya Okafor Olsen Ortega Osborne Ostrowski Pacheco Palmer Park Parrish Patel Pearce Pellegrino Perlman Petrov Pham Pierce Porter Prescott Pruitt Quinn Quintero Radcliffe Rafferty Ramirez Rao Reddy Reyes Richter Rinaldi Rivera Roche Rosenthal Rothman Russell Sachs Saito Salazar Sandoval Santoro Schaefer Schneider Schultz Seidel Sen Shah Sheridan Silva Singh Sloane Sorensen Spector Stanhope Stavros Steiner Strand Sullivan Suzuki Takahashi Talbot Tanaka Tate Thakur Thorne Tierney Torres Travers Trevino Ueda Underwood Valente Vance Varga Vasquez Verma Vogel Volkov Wagner Walsh Weinberg Wexler Whitaker Whitman Winslow Wolfe Woodward Xu Yamamoto Yeung Zeller Zhou Zimmerman".split()
MAIDEN = "Hughes Reilly Stein Morgan Russo Baker Klein Price Foster Levy Burke Shapiro".split()
NICK = {
    "Robert": "Bob",
    "William": "Bill",
    "Richard": "Rich",
    "James": "Jim",
    "Michael": "Mike",
    "Thomas": "Tom",
    "Charles": "Chuck",
    "Anthony": "Tony",
    "Joseph": "Joe",
    "Elizabeth": "Liz",
    "Margaret": "Peggy",
    "Catherine": "Cathy",
    "Rebecca": "Becky",
    "Deborah": "Debbie",
    "Jennifer": "Jen",
    "Susan": "Sue",
    "Benjamin": "Ben",
    "Nicholas": "Nick",
    "Theodore": "Ted",
    "Patricia": "Trish",
}
ABBR = {v: k for k, v in C.ABBREV.items()}
STREETS = [
    ("W 72ND ST", "NEW YORK", "NY", "10023"),
    ("E 86TH ST", "NEW YORK", "NY", "10028"),
    ("RIVERSIDE DR", "NEW YORK", "NY", "10024"),
    ("PARK AVE", "NEW YORK", "NY", "10128"),
    ("HUDSON ST", "NEW YORK", "NY", "10014"),
    ("CLINTON ST", "BROOKLYN", "NY", "11201"),
    ("PROSPECT PARK W", "BROOKLYN", "NY", "11215"),
    ("AUSTIN ST", "FOREST HILLS", "NY", "11375"),
    ("PALISADE AVE", "ENGLEWOOD CLIFFS", "NJ", "07632"),
    ("WASHINGTON ST", "HOBOKEN", "NJ", "07030"),
    ("ROUND HILL RD", "GREENWICH", "CT", "06831"),
    ("MAMARONECK AVE", "WHITE PLAINS", "NY", "10605"),
    ("MAIN ST", "SCARSDALE", "NY", "10583"),
    ("OCEAN BLVD", "PALM BEACH", "FL", "33480"),
]
CUST = "CHARLES SCHWAB & CO INC CUST"
NOTES_BENIGN = [
    "Prefers email for statements.",
    "Annual review in March.",
    "Daughter starting college next fall.",
    "Interested in a tax-loss harvesting review.",
    "Retired in 2024; wants monthly income from the portfolio.",
    "Call before any trades over 50,000.",
    "Spouse handles the paperwork.",
]
POS_NOTES = [
    # (note text, true blocker or None)
    ("RESTRICTED SECURITY - RULE 144 LEGEND ON CERTIFICATE", "restricted_or_control"),
    (
        "CLIENT IS AN AFFILIATE OF ISSUER; FORM 144 REQUIRED BEFORE ANY SALE",
        "restricted_or_control",
    ),
    ("SHARES RECEIVED IN ACQUISITION, LOCKUP ENDS 03/31/2027", "restricted_or_control"),
    ("LEGEND REMOVED 03/2024 PER TRANSFER AGENT; FREELY TRADABLE", None),
    ("CLIENT ASKED TO HOLD UNTIL JANUARY FOR TAX REASONS", None),
    ("COST BASIS ADJUSTED FOR 2024 SPIN-OFF", None),
    ("GIFTED SHARES; DONOR BASIS ON FILE", None),
]


def _rate(rng, p):
    return rng.random() < p


class Book:
    def __init__(self, seed=C.SEED):
        self.rng = random.Random(seed)
        self.secs = json.loads((Path(__file__).resolve().parents[1] / "data" / "securities.json").read_text())
        self.contacts = []  # CRM rows (dicts)
        self.accounts = []  # custodian accounts (dicts with positions)
        self.truth = []
        self.used_names = set()
        self.cid = 0
        self.acct_no = 41000000

    # ---------- helpers
    def new_cid(self):
        self.cid += 1
        return f"C{self.cid:04d}"

    def new_acct(self):
        self.acct_no += self.rng.randint(11, 997)
        return f"{self.acct_no:08d}"

    def dob(self, lo, hi):
        y = self.rng.randint(lo, hi)
        return date(y, self.rng.randint(1, 12), self.rng.randint(1, 28)).isoformat()

    def person(self, sex, last, hh, role, dob, addr, **kw):
        r = self.rng
        first = r.choice(FIRST_M if sex == "M" else FIRST_F)
        middle = r.choice("ABCDEFGHJKLMNPRSTW")
        row = {
            "ID": self.new_cid(),
            "Type": "Person",
            "First Name": first,
            "Middle Name": middle,
            "Last Name": last,
            "Suffix": kw.get("suffix", ""),
            "Nickname": "",
            "Maiden Name": "",
            "Name": "",
            "Household": hh,
            "Household Title": role,
            "Birth Date": dob,
            "SSN Last 4": f"{r.randint(0, 9999):04d}",
            "Street Line 1": addr[0],
            "City": addr[1],
            "State": addr[2],
            "ZIP": addr[3],
            "Trustees": "",
            "Trust Certification On File": "",
            "Authorized Signers": "",
            "IRA Beneficiaries": "",
            "Notes": r.choice(NOTES_BENIGN) if _rate(r, 0.25) else "",
        }
        # what the custodian has on file (legal name): kept separately from the CRM row
        row["_legal"] = (first.upper(), middle, last.upper(), row["Suffix"].upper())
        return row

    def printed(self, p, style="std"):
        first, mi, last, sfx = p["_legal"]
        if style == "abbr" and first in ABBR:
            first = ABBR[first]
        name = f"{first} {mi} {last}" + (f" {sfx}" if sfx else "")
        if style == "lastfirst":
            name = f"{last} {first} {mi}" + (f" {sfx}" if sfx else "")
        if style == "midfirst":
            name = f"{first[0]} {p.get('_middle_full', 'LEE')} {last}"
        return name

    def issue(self, typ, **key):
        self.truth.append({"kind": "issue", "type": typ, **key})

    # ---------- positions
    def positions(self, value, kind, hnw):
        r = self.rng
        by = {}
        for s in self.secs:
            t = s["securityType"]
            sym = s["symbol"]
            if s["marketSector"] == "Govt":
                k = "tsy"
            elif t == "ETP":
                k = "etf"
            elif t == "ADR":
                k = "adr"
            elif t == "Common Stock" and len(sym) == 5 and sym.endswith("F"):
                k = "ford"
            elif t == "Common Stock":
                k = "stock"
            elif any(w in s["name"] for w in C.MONEY_MARKET_WORDS):
                k = "mmf"
            elif sym in C.ADVISOR_APPROVAL_FUNDS:
                k = "dfa"
            else:
                k = "fund"
            by.setdefault(k, []).append(s)
        lines, blockers = [], []
        n_etf = r.randint(3, 6)
        picks = r.sample(by["etf"], n_etf)
        if kind != "utma":
            picks += r.sample(by["stock"], r.randint(0, 5 if hnw else 2))
            if _rate(r, 0.35):
                picks += r.sample(by["fund"], r.randint(1, 2))
            if _rate(r, 0.12):
                picks += r.sample(by["dfa"], 1)
                blockers.append("advisor_approval_fund")
            if _rate(r, 0.25 if hnw else 0.08):
                picks += r.sample(by["tsy"], r.randint(1, 2))
            if _rate(r, 0.04):
                picks += [r.choice(by["ford"])]
            if _rate(r, 0.05):
                picks += [r.choice(by["adr"])]
        weights = [r.uniform(0.5, 2.0) for _ in picks]
        cash_w = r.uniform(0.01, 0.04)
        mm = _rate(r, 0.25)
        tot = sum(weights)
        for s, w in zip(picks, weights):
            mv = value * (1 - cash_w - (0.05 if mm else 0)) * w / tot
            px = s["price"]
            if s["marketSector"] == "Govt":
                qty = max(1000, round(mv / 1000) * 1000)
            elif s["securityType"] == "Open-End Fund":
                qty = round(mv / px, 3)
            else:
                qty = max(1, round(mv / px))
                if s["securityType"] in ("ETP", "Common Stock", "ADR") and _rate(r, 0.08):
                    qty = qty + round(r.uniform(0.05, 0.95), 4)
            line = {
                "sec": s,
                "qty": qty,
                "note": "",
                "desc": s["name"],
                "type": s["securityType"],
            }
            lines.append(line)
        if mm:
            s = r.choice(by["mmf"])
            lines.append(
                {
                    "sec": s,
                    "qty": round(value * 0.05, 2),
                    "note": "",
                    "desc": s["name"],
                    "type": s["securityType"],
                }
            )
        if hnw and kind in ("individual", "joint_wros", "trust", "entity") and _rate(r, 0.10):
            mv = round(r.uniform(100, 600)) * 1000
            lines.append(
                {
                    "sec": None,
                    "qty": 1,
                    "price": mv,
                    "note": "",
                    "desc": r.choice(
                        [
                            "PRIVATE REAL ESTATE INCOME LP INTEREST",
                            "PRIVATE CREDIT FUND II LP UNITS",
                            "NON-TRADED REIT CLASS I SHS (NON-DTC)",
                        ]
                    ),
                    "type": "Alternative",
                }
            )
        if kind in ("individual", "traditional_ira", "rollover_ira") and _rate(r, 0.05):
            mv = round(r.uniform(80, 400)) * 1000
            lines.append(
                {
                    "sec": None,
                    "qty": 1,
                    "price": mv,
                    "note": "",
                    "desc": "VARIABLE ANNUITY HELD AWAY AT CARRIER",
                    "type": "Annuity",
                }
            )
        if _rate(r, 0.06):
            mv = round(r.uniform(25, 250)) * 1000
            lines.append(
                {
                    "sec": None,
                    "qty": mv,
                    "price": 100.0,
                    "note": "",
                    "desc": f"BROKERED CD {r.choice(['4.10', '4.35', '3.95', '4.60'])}% DUE {r.choice(['06/15/2027', '11/30/2027', '03/14/2028'])}",
                    "type": "CD",
                }
            )
        if lines and kind not in ("utma",) and _rate(r, 0.05):
            stock_lines = [x for x in lines if x["type"] == "Common Stock" and x["sec"]]
            if stock_lines:
                x = r.choice(stock_lines)
                x["note"], _ = r.choice(POS_NOTES)
        lines.append(
            {
                "sec": None,
                "qty": round(value * cash_w, 2),
                "price": 1.0,
                "note": "",
                "desc": "CASH & SWEEP",
                "type": "Cash",
            }
        )
        return lines

    # ---------- accounts
    def account(self, hh, kind, owners, title_lines, addr, value, hnw, atype):
        a = {
            "Account Number": self.new_acct(),
            "title": title_lines,
            "Account Type": atype,
            "addr": addr,
            "lines": self.positions(value, kind, hnw),
            "_kind": kind,
            "_hh": hh,
            "_owners": owners,
        }
        self.accounts.append(a)
        self.truth.append(
            {
                "kind": "map",
                "account": a["Account Number"],
                "household": hh,
                "owners": [o["ID"] for o in owners],
                "registration": kind,
            }
        )
        return a

    def build(self):
        r = self.rng
        n = C.HOUSEHOLDS
        n_hnw = round(n * C.ADV["clients_hnw"] / (C.ADV["clients_hnw"] + C.ADV["clients_individual"]))
        hnw_avg = C.ADV["aum_hnw"] / n_hnw
        ind_avg = C.ADV["aum_individual"] / (n - n_hnw)
        lasts = LAST[:]
        for h in range(n):
            hnw = h < n_hnw
            last = lasts.pop(r.randrange(len(lasts)))
            hh = (
                f"{last} Household"
                if not any(c["Household"] == f"{last} Household" for c in self.contacts)
                else f"{last} Household {h}"
            )
            st = r.choice(STREETS)
            addr = (
                f"{r.randint(10, 480)} {st[0]}"
                + (
                    f" APT {r.randint(2, 30)}{r.choice('ABCDEFG')}"
                    if st[1] in ("NEW YORK", "BROOKLYN", "HOBOKEN")
                    else ""
                ),
                st[1],
                st[2],
                st[3],
            )
            value = r.lognormvariate(0, 0.6) * (hnw_avg if hnw else ind_avg) / 1.197
            couple = _rate(r, 0.7)
            older = _rate(r, 0.5)
            yr = (1945, 1962) if older else (1963, 1988)
            sex = r.choice("MF")
            head = self.person(sex, last, hh, "Head", self.dob(*yr), addr)
            self.contacts.append(head)
            members = [head]
            spouse = None
            if couple:
                spouse = self.person("F" if sex == "M" else "M", last, hh, "Spouse", self.dob(*yr), addr)
                self.contacts.append(spouse)
                members.append(spouse)
            kids = []
            if _rate(r, 0.3 if not older else 0.08):
                for _ in range(r.randint(1, 2)):
                    k = self.person(r.choice("MF"), last, hh, "Child", self.dob(2003, 2020), addr)
                    self.contacts.append(k)
                    kids.append(k)
            # name issues on the CRM side (custodian keeps the legal name)
            for p in members:
                roll = r.random()
                if roll < 0.06 and p["First Name"] in NICK:
                    p["First Name"] = NICK[p["First Name"]]
                    p["_mismatch"] = "nickname"
                elif roll < 0.10 and p is spouse:
                    # custodian accounts opened before marriage carry the maiden name
                    maiden = r.choice(MAIDEN)
                    p["_legal"] = (p["_legal"][0], p["_legal"][1], maiden.upper(), "")
                    if _rate(r, 0.5):
                        p["Maiden Name"] = maiden
                    p["_mismatch"] = "maiden"
                elif roll < 0.12 and len(p["Last Name"]) >= 5:
                    # CRM typo in the last name (two letters swapped)
                    ln = p["Last Name"]
                    i = r.randint(1, len(ln) - 3)
                    if ln[i] != ln[i + 1]:
                        p["Last Name"] = ln[:i] + ln[i + 1] + ln[i] + ln[i + 2 :]
                        p["_mismatch"] = "typo"
            weight = []
            # who holds what
            specs = []
            if couple and _rate(r, 0.75):
                specs.append(("joint_wros" if _rate(r, 0.85) else "joint_tic", [head, spouse]))
            for p in members:
                if _rate(r, 0.55):
                    specs.append(("traditional_ira", [p]))
                if _rate(r, 0.25):
                    specs.append(("roth_ira", [p]))
                if _rate(r, 0.15):
                    specs.append(("rollover_ira", [p]))
                if _rate(r, 0.04):
                    specs.append(("sep_ira", [p]))
                if _rate(r, 0.05):
                    specs.append(("inherited_ira", [p]))
                if not couple and _rate(r, 0.6):
                    specs.append(("individual", [p]))
            if couple and _rate(r, 0.2):
                specs.append(("individual", [r.choice(members)]))
            for k in kids:
                if _rate(r, 0.6):
                    specs.append(
                        (
                            "utma",
                            [members[0] if not spouse or _rate(r, 0.5) else spouse, k],
                        )
                    )
            trust = entity = None
            if hnw and _rate(r, 0.22):
                td = date(r.randint(1998, 2022), r.randint(1, 12), r.randint(1, 28))
                trust = {
                    "ID": self.new_cid(),
                    "Type": "Trust",
                    "Name": f"{last} Family Trust",
                    "Household": hh,
                    "Household Title": "Other",
                    "Trustees": "; ".join(f"{m['First Name']} {m['Last Name']}" for m in members),
                    "Trust Certification On File": "Y",
                    "Street Line 1": addr[0],
                    "City": addr[1],
                    "State": addr[2],
                    "ZIP": addr[3],
                    "_date": td.strftime("%m/%d/%Y"),
                    "_trustees": members,
                }
                self.contacts.append(trust)
                specs.append(("trust", [trust]))
            if hnw and _rate(r, 0.08):
                entity = {
                    "ID": self.new_cid(),
                    "Type": "Company",
                    "Name": f"{last} {r.choice(['Holdings', 'Capital', 'Partners', 'Ventures'])} LLC",
                    "Household": hh,
                    "Household Title": "Other",
                    "Authorized Signers": f"{head['First Name']} {head['Last Name']}",
                    "Street Line 1": addr[0],
                    "City": addr[1],
                    "State": addr[2],
                    "ZIP": addr[3],
                }
                self.contacts.append(entity)
                specs.append(("entity", [entity]))
            if not specs:
                specs.append(("individual", [head]))
            weight = [
                r.uniform(0.5, 2.0) * (2.0 if k in ("trust", "joint_wros", "entity") else 0.3 if k == "utma" else 1)
                for k, _ in specs
            ]
            tw = sum(weight)
            # beneficiaries on file for IRA owners (some missing: injected issue)
            ira_owners = {o[0]["ID"] for k, o in specs if k in C.IRA_TYPES}
            for p in members:
                if p["ID"] in ira_owners:
                    if _rate(r, 0.12):
                        self.issue("ira_no_beneficiary", contact=p["ID"], household=hh)
                    else:
                        other = spouse if p is head and spouse else head if p is spouse else None
                        p["IRA Beneficiaries"] = (
                            f"{other['First Name']} {other['Last Name']} (spouse) 100%"
                            if other
                            else f"{last} children, equal shares"
                        )
            for (kind, owners), w in zip(specs, weight):
                self.make_account(hh, kind, owners, addr, value * w / tw, hnw, trust, entity, members)
            if trust and _rate(r, 0.25):
                if _rate(r, 0.5):
                    trust["Trustees"] = ""
                else:
                    trust["Trust Certification On File"] = "N"
                self.issue("trust_no_trustee_cert", contact=trust["ID"], household=hh)
            if entity and _rate(r, 0.3):
                entity["Authorized Signers"] = ""
                self.issue("entity_missing_signer", contact=entity["ID"], household=hh)
        self.inject_household_issues()
        return self

    def make_account(self, hh, kind, owners, addr, value, hnw, trust, entity, members):
        r = self.rng
        style = "std"
        inh_note = None
        roll = r.random()
        if roll < 0.06:
            style = "lastfirst"
        elif roll < 0.10:
            style = "abbr"
        o = owners
        if kind == "individual":
            t = [self.printed(o[0], style)]
            atype = "PERSONAL"
        elif kind in C.JOINT_TYPES:
            mark = r.choice(["JT TEN WROS", "JTWROS", "JT TEN"]) if kind == "joint_wros" else "TEN IN COM"
            if r.random() < 0.5:
                t = [
                    f"{self.printed(o[0], style)} &",
                    f"{self.printed(o[1], style)} {mark}",
                ]
            else:
                t = [f"{self.printed(o[0], style)} & {self.printed(o[1], style)}", mark]
            atype = "PERSONAL"
        elif kind in C.IRA_TYPES:
            label = {
                "traditional_ira": "IRA CONTRIBUTORY",
                "roth_ira": "ROTH CONTRIBUTORY IRA",
                "rollover_ira": "IRA ROLLOVER",
                "sep_ira": "SEP-IRA",
                "inherited_ira": "INH IRA",
            }[kind]
            if kind == "inherited_ira":
                dec = f"{r.choice(FIRST_M + FIRST_F).upper()} {o[0]['_legal'][2]}"
                wrong = r.random() < 0.4
                if wrong:
                    # titled as an ordinary IRA; the CRM note is the only place the inheritance shows
                    t = [CUST, "IRA CONTRIBUTORY", f"FBO {self.printed(o[0], style)}"]
                    inh_note = (o[0], dec)
                    self.issue("inherited_ira_titled_wrong", account="PENDING", household=hh)
                else:
                    t = [
                        CUST,
                        f"INH IRA BENE OF {dec} DECD",
                        f"FBO {self.printed(o[0], style)}",
                    ]
            else:
                t = [CUST, label, f"FBO {self.printed(o[0], style)}"]
            atype = "IRA"
        elif kind == "trust":
            tr = trust["_trustees"]
            names = " & ".join(self.printed(p, style) for p in tr)
            t = [
                f"{names} TTEE",
                f"{trust['Name'].upper()}",
                f"U/A DTD {trust['_date']}",
            ]
            atype = "TRUST"
        elif kind == "utma":
            st = addr[2]
            cust, minor = o
            t = [
                f"{self.printed(cust, 'std')} CUST",
                f"{self.printed(minor, 'std')}",
                f"UTMA {st}",
            ]
            atype = "CUSTODIAL"
            # make some minors past majority (older child)
            if r.random() < 0.35:
                y = int(C.AS_OF[:4]) - r.randint(21, 24)
                minor["Birth Date"] = date(y, r.randint(1, 12), r.randint(1, 28)).isoformat()
                self.issue("utma_past_majority", account="PENDING", household=hh)
            else:
                y = int(C.AS_OF[:4]) - r.randint(6, 19)
                minor["Birth Date"] = date(y, r.randint(1, 12), r.randint(1, 28)).isoformat()
            o = [minor]
        else:
            t = [entity["Name"].upper()]
            atype = "BUSINESS"
        a_addr = addr
        if r.random() < 0.05:
            st = r.choice(STREETS)
            a_addr = (f"{r.randint(10, 480)} {st[0]}", st[1], st[2], st[3])
            self.issue("address_mismatch", account="PENDING", household=hh)
        a = self.account(hh, kind, owners if kind != "utma" else o, t, a_addr, value, hnw, atype)
        if inh_note:
            p, dec = inh_note
            p["Notes"] = (p["Notes"] + " " if p["Notes"] else "") + (
                f"IRA ending {a['Account Number'][-4:]} was inherited from {dec.title()} (died 2023)."
            )
        # resolve PENDING keys to this account
        for x in self.truth:
            if x.get("account") == "PENDING":
                x["account"] = a["Account Number"]
        # name mismatch truth: printed owner name differs from the CRM row
        named = trust["_trustees"] if kind == "trust" else [] if kind == "entity" else owners
        for p in named:
            if p.get("_mismatch"):
                self.issue(
                    "name_mismatch",
                    account=a["Account Number"],
                    contact=p["ID"],
                    household=hh,
                )
        if kind in C.JOINT_TYPES and r.random() < 0.25:
            a["_drop_second"] = True
        return a

    def inject_household_issues(self):
        r = self.rng
        # joint accounts whose second owner never made it into the CRM
        for a in self.accounts:
            if a.get("_drop_second"):
                p = a["_owners"][1]
                if p in self.contacts and not any(
                    x.get("contact") == p["ID"] for x in self.truth if x["kind"] == "issue"
                ):
                    still_needed = [
                        b for b in self.accounts if p in b["_owners"] and b is not a and b["_kind"] not in C.JOINT_TYPES
                    ]
                    if still_needed:
                        continue
                    self.contacts.remove(p)
                    # the account still lists two owners; truth map keeps only the CRM-known one
                    for t in self.truth:
                        if t["kind"] == "map" and t["account"] == a["Account Number"]:
                            t["owners"] = [a["_owners"][0]["ID"]]
                        if t["kind"] == "issue" and t.get("contact") == p["ID"]:
                            t["drop"] = True
                    self.issue(
                        "jt_missing_owner",
                        account=a["Account Number"],
                        household=a["_hh"],
                    )
        self.truth = [t for t in self.truth if not t.get("drop")]
        persons = [c for c in self.contacts if c["Type"] == "Person"]
        # household split: spouse moved into their own CRM household
        couples = [
            c
            for c in persons
            if c["Household Title"] == "Spouse"
            and any(c in a["_owners"] for a in self.accounts if a["_kind"] in C.JOINT_TYPES)
        ]
        for sp in r.sample(couples, max(1, round(len(couples) * 0.05))):
            old = sp["Household"]
            sp["Household"] = f"{sp['First Name']} {sp['Last Name']} Household"
            sp["Household Title"] = "Head"
            for a in self.accounts:
                if a["_kind"] in C.JOINT_TYPES and sp in a["_owners"]:
                    self.issue("household_split", account=a["Account Number"], household=old)
        # household merged: two unrelated single-person households filed under one CRM household
        singles = {}
        for c in persons:
            singles.setdefault(c["Household"], []).append(c)
        solo = [v[0] for k, v in singles.items() if len(v) == 1 and v[0]["Household Title"] == "Head"]
        r.shuffle(solo)
        for i in range(0, min(len(solo) - 1, 2 * max(1, round(len(singles) * 0.03))), 2):
            a, b = solo[i], solo[i + 1]
            b_old = b["Household"]
            b["Household"] = a["Household"]
            for c in self.contacts:
                if c["Household"] == b_old:
                    c["Household"] = a["Household"]
            for t in self.truth:
                if t.get("household") == b_old:
                    t["household"] = a["Household"]
            self.issue("household_merged", household=a["Household"])
        # duplicates: a second CRM contact created for an existing person
        for p in r.sample(persons, max(1, round(len(persons) * 0.03))):
            if p not in self.contacts:
                continue
            d = dict(p)
            d["ID"] = self.new_cid()
            d["First Name"] = NICK.get(p["First Name"], p["First Name"])
            d["Middle Name"] = ""
            d["Notes"] = "Added from web form."
            d["IRA Beneficiaries"] = ""
            self.contacts.append(d)
            self.issue(
                "duplicate_contact",
                contact=" ".join(sorted([p["ID"], d["ID"]])),
                household=p["Household"],
            )
        # refresh household names on map truth after split/merge
        hh_of = {c["ID"]: c["Household"] for c in self.contacts}
        for t in self.truth:
            if t["kind"] == "map" and t["owners"]:
                t["household"] = hh_of[t["owners"][0]]
            if t["kind"] == "issue" and t["type"] not in (
                "household_merged",
                "household_split",
            ):
                key = t.get("contact", "").split(" ")[0]
                if key in hh_of:
                    t["household"] = hh_of[key]
        # blockers truth, per position line
        for a in self.accounts:
            for i, ln in enumerate(a["lines"], 1):
                for b in blockers_of(ln):
                    self.truth.append(
                        {
                            "kind": "blocker",
                            "account": a["Account Number"],
                            "line": i,
                            "type": b,
                        }
                    )

    # ---------- write
    def write(self, root):
        root = Path(root)
        crm_cols = [
            "ID",
            "Type",
            "First Name",
            "Middle Name",
            "Last Name",
            "Suffix",
            "Nickname",
            "Maiden Name",
            "Name",
            "Household",
            "Household Title",
            "Birth Date",
            "SSN Last 4",
            "Street Line 1",
            "City",
            "State",
            "ZIP",
            "Trustees",
            "Trust Certification On File",
            "Authorized Signers",
            "IRA Beneficiaries",
            "Notes",
        ]
        rows = sorted(self.contacts, key=lambda c: c["ID"])
        with open(root / "sample_crm_contacts_SYNTHETIC.csv", "w", newline="") as f:
            w = csv.DictWriter(f, crm_cols, extrasaction="ignore", lineterminator="\n")
            w.writeheader()
            for c in rows:
                w.writerow({k: c.get(k, "") for k in crm_cols})
        pos_cols = [
            "Account Number",
            "Account Title Line 1",
            "Account Title Line 2",
            "Account Title Line 3",
            "Account Type",
            "Address Line 1",
            "City",
            "State",
            "Zip",
            "Symbol",
            "CUSIP",
            "Description",
            "Security Type",
            "Quantity",
            "Price",
            "Market Value",
            "Note",
        ]
        with open(root / "sample_custodian_positions_SYNTHETIC.csv", "w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(pos_cols)
            for a in self.accounts:
                t = (a["title"] + ["", "", ""])[:3]
                for ln in a["lines"]:
                    s = ln["sec"]
                    px = s["price"] if s else ln.get("price", 1.0)
                    mv = round(
                        ln["qty"] * px / (100 if ln["type"] in ("US GOVERNMENT", "CD") else 1),
                        2,
                    )
                    w.writerow(
                        [
                            a["Account Number"],
                            *t,
                            a["Account Type"],
                            *a["addr"],
                            s["symbol"] if s else "",
                            s["cusip"] if s else "",
                            ln["desc"],
                            ln["type"],
                            ln["qty"],
                            px,
                            f"{mv:.2f}",
                            ln["note"],
                        ]
                    )
        with open(root / "truth.jsonl", "w") as f:
            for t in self.truth:
                f.write(json.dumps(t, sort_keys=True) + "\n")


def blockers_of(ln):
    """Ground-truth blockers for one generated position line."""
    out = []
    s, t = ln["sec"], ln["type"]
    if s:
        if any(w in s["name"] for w in C.MONEY_MARKET_WORDS) and t == "Open-End Fund":
            out.append("money_market")
        if s["symbol"] in C.ADVISOR_APPROVAL_FUNDS:
            out.append("advisor_approval_fund")
        sym = s["symbol"]
        if t == "Common Stock" and len(sym) == 5 and sym.endswith("F"):
            out.append("foreign_ordinary")
        if t in ("ETP", "Common Stock", "ADR") and ln["qty"] != int(ln["qty"]):
            out.append("fractional")
    if t == "Alternative":
        out.append("non_dtc_alternative")
    if t == "Annuity":
        out.append("annuity_held_away")
    if t == "CD":
        out.append("cd_missing_cusip")
    for note, b in POS_NOTES:
        if ln["note"] == note and b:
            out.append(b)
    return out
