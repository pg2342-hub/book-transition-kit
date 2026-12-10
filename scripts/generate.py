"""Write the SYNTHETIC sample exports and ground truth to data/."""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from btk.gen import Book  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    b = Book().build()
    b.write(ROOT / "data")
    print(
        len({c["Household"] for c in b.contacts}),
        "CRM households,",
        len(b.contacts),
        "contacts,",
        len(b.accounts),
        "accounts",
    )
    print(sum(len(a["lines"]) for a in b.accounts), "position lines")
    print(Counter(t["type"] for t in b.truth if t["kind"] != "map"))
    print(Counter(a["_kind"] for a in b.accounts))
