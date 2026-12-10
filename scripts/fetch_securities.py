"""Resolve the securities the synthetic book holds: OpenFIGI for identity, fiscaldata for Treasury CUSIPs,
a public quote feed for closing prices. Writes data/securities.json (committed, so runs never refetch)."""

import json
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
UA = {"User-Agent": "Mozilla/5.0"}

# symbol, CUSIP when known (verified below against OpenFIGI; dropped if it does not map back to the symbol)
SEED = [
    # ETFs
    ("VTI", "922908769"),
    ("VOO", "922908363"),
    ("IVV", "464287200"),
    ("SPY", "78462F103"),
    ("AGG", "464287226"),
    ("BND", "921937835"),
    ("VEA", "921943858"),
    ("VWO", "922042858"),
    ("IEFA", ""),
    ("SCHD", ""),
    ("QQQ", ""),
    ("VTEB", ""),
    ("MUB", "464288414"),
    ("TIP", "464287176"),
    ("IJH", "464287507"),
    ("IJR", "464287804"),
    ("VNQ", "922908553"),
    ("LQD", "464287242"),
    ("VIG", ""),
    ("SCHB", ""),
    # common stock
    ("AAPL", "037833100"),
    ("MSFT", "594918104"),
    ("AMZN", "023135106"),
    ("GOOGL", "02079K305"),
    ("JPM", "46625H100"),
    ("JNJ", "478160104"),
    ("PG", "742718109"),
    ("XOM", "30231G102"),
    ("KO", "191216100"),
    ("V", "92826C839"),
    ("NVDA", "67066G104"),
    ("UNH", "91324P102"),
    ("HD", "437076102"),
    ("PFE", "717081103"),
    ("IBM", "459200101"),
    ("VZ", "92343V104"),
    ("DIS", "254687106"),
    ("CVX", "166764100"),
    ("BRK/B", "084670702"),
    ("COST", ""),
    # ADRs and foreign ordinaries (OTC, 5-letter symbols ending in F are ordinaries)
    ("NSRGY", ""),
    ("NSRGF", ""),
    ("RHHBF", ""),
    ("TOYOF", ""),
    ("SNY", ""),
    ("TM", ""),
    # open-end mutual funds
    ("VFIAX", ""),
    ("VBTLX", ""),
    ("DODGX", ""),
    ("DODIX", ""),
    ("PTTRX", ""),
    ("AGTHX", ""),
    ("AIVSX", ""),
    ("TRBCX", ""),
    ("SWPPX", ""),
    ("SWTSX", ""),
    ("MWTRX", ""),
    ("OAKMX", ""),
    ("PRGFX", ""),
    ("DFSVX", ""),
    ("DFLVX", ""),
    ("DFIEX", ""),
    ("VWIUX", ""),
    # money market
    ("SWVXX", ""),
    ("SNVXX", ""),
    ("VMFXX", ""),
]


def figi_map(jobs):
    out = []
    for i in range(0, len(jobs), 10):
        r = requests.post("https://api.openfigi.com/v3/mapping", json=jobs[i : i + 10], timeout=30)
        r.raise_for_status()
        out += r.json()
        time.sleep(2.6)  # keyless limit: 25 requests a minute
    return out


def price(symbol):
    r = requests.get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol.replace('/', '-')}",
        params={"range": "5d", "interval": "1d"},
        headers=UA,
        timeout=30,
    )
    m = r.json()["chart"]["result"][0]["meta"]
    return m["regularMarketPrice"], time.strftime("%Y-%m-%d", time.gmtime(m["regularMarketTime"]))


def main():
    secs = []
    by_ticker = figi_map([{"idType": "TICKER", "idValue": s, "exchCode": "US"} for s, _ in SEED])
    by_cusip = figi_map([{"idType": "ID_CUSIP", "idValue": c} for s, c in SEED if c])
    cusip_ok = {}
    for (s, c), res in zip([x for x in SEED if x[1]], by_cusip):
        tick = {d["ticker"] for d in res.get("data", [])}
        cusip_ok[s] = c if s in tick else ""
    for (s, c), res in zip(SEED, by_ticker):
        if "data" not in res:
            print("no FIGI for", s)
            continue
        d = res["data"][0]
        p, asof = price(s)
        secs.append(
            {
                "symbol": s,
                "cusip": cusip_ok.get(s, ""),
                "figi": d["figi"],
                "name": d["name"],
                "securityType": d["securityType"],
                "securityType2": d.get("securityType2"),
                "marketSector": d["marketSector"],
                "price": p,
                "price_date": asof,
            }
        )
        print(s, secs[-1]["cusip"] or "-", d["securityType"], d.get("securityType2"), p)
    # Treasuries: real CUSIPs from Treasury auction data, confirmed on OpenFIGI
    url = (
        "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/auctions_query"
        "?fields=cusip,security_type,security_term,issue_date,maturity_date,int_rate"
        "&filter=issue_date:gte:2025-01-01,security_type:in:(Note,Bond)&sort=-issue_date&page[size]=40"
    )
    import urllib.request

    r = json.load(urllib.request.urlopen(url, timeout=30))["data"]
    seen, tsy = set(), []
    for t in r:
        if t["cusip"] in seen or t["int_rate"] in ("null", None):
            continue
        seen.add(t["cusip"])
        tsy.append(t)
    tsy = tsy[:8]
    res = figi_map([{"idType": "ID_CUSIP", "idValue": t["cusip"]} for t in tsy])
    for t, f in zip(tsy, res):
        if "data" not in f:
            continue
        d = f["data"][0]
        secs.append(
            {
                "symbol": "",
                "cusip": t["cusip"],
                "figi": d["figi"],
                "name": f"US TREASURY {t['security_type'].upper()} {float(t['int_rate']):.3f}% {t['maturity_date']}",
                "securityType": d["securityType"],
                "securityType2": d.get("securityType2"),
                "marketSector": d["marketSector"],
                "price": 100.0,  # par; Treasury quantities are face value and valued at par in the synthetic book
                "price_date": "par",
            }
        )
        print(t["cusip"], d["securityType"], d["marketSector"])
    (ROOT / "data" / "securities.json").write_text(json.dumps(secs, indent=1) + "\n")
    print(len(secs), "securities")


if __name__ == "__main__":
    main()
