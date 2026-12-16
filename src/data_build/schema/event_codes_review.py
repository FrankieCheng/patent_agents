# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Event-code hand review, 2 Dec 2026: applies reviewed changes to event_codes_seed.csv.

Scope reviewed: all legal / response / bookkeeping codes in the seed, plus the "other" codes among the 358 codes that
cover 99% of US events. Rules: legal = one code per legal fact (mail / notice / petition twins and internal steps go
to other); response = something the applicant (or a reexam party) files; USPTO actions, notices and decisions are
not responses. Twin checks on us_events (2 Dec, 3.9 GB): EPG/ with PGM/ 690,126 of 693,624; petition-granted express
abandonment with an ABN code 11,609 of 11,669; WFIS with a withdrawal petition 42,298 of 46,570; maintenance-fee
surcharges with a fee payment 96,745 of 96,745 -> kept as other. N574 with P574/DISQ only 10,291 of 47,493 -> kept
legal.

Usage: python3 src/data_build/schema/event_codes_review.py   (rewrites the seed and event_codes_changes.csv)
"""

import csv
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
SEED = HERE / "event_codes_seed.csv"
CHANGES = HERE / "event_codes_changes.csv"

ABN_TWIN = "abandonment mail twin, internal step or petition (ABN code holds the fact)"
TO_OTHER = {
    "preexamination step matched 'reexam' by mistake": ["DKTD", "INCC"],
    "reexam notice or internal step": [
        "MRXN",
        "REEX",
        "RXNREQFD",
        "RXNREQAU",
        "RXNRQREC",
        "MRICR",
        "MRIFD",
        "MRNCR",
        "XI.NREQI",
        "XI.PRETE",
        "MRRI",
        "MRDCP",
        "RXITERPR",
        "MP022",
        "P020",
        "MP017",
        "MRWNC",
        "MIPNF",
        "XI.OSUBC",
    ],
    "reissue internal step or merge notice": ["PRIR", "RRPC", "MRDRX", "MRMRD", "MRDRI", "MRMTM"],
    "terminal disclaimer fee or mail twin": ["TDP", "MR574", "MR575"],
    "grant remailed or duplicate": ["PGM/R", "PGM/D", "PGM/COC"],
    "not a patent expiry (suspension record)": ["EOSP"],
    "fee refund or routing": [
        "R1551",
        "R1552",
        "R1553",
        "R1559",
        "R2551",
        "R2552",
        "R2553",
        "R2560",
        "R3551",
        "R3552",
        "R3553",
        "PMFX",
        "R2554",
        "R2555",
        "R2556",
        "R3554",
        "R3555",
        "R3556",
    ],
    "certificate of correction internal step": ["COCM", "M327-G", "PDCI", "N426"],
    ABN_TWIN: [
        "MABN",
        "N075",
        "M909",
        "M2511",
        "CLAB",
        "CHAB",
        "ODPD:7",
        "ODPD:2",
        "ODPD:3",
        "PTDI-ABD",
        "PTDI-ABC",
        "PTGR-ABD",
        "PTGR-ABC",
        "ODPD:5",
        "ODPD:6",
        "EXABN",
        "EABA",
        "ODPD29",
        "P031",
        "P007",
    ],
    "maintenance-fee surcharge (always with the fee payment)": ["M2554", "M2555", "M2556", "M3554", "M3555", "M3556"],
    "mail twin of a petition decision": ["MP014", "MP013", "MP025", "MP026"],
    "term extension letter": ["PTELT1", "AGYL", "PTEL", "PTEPOA", "PTEWVE"],
    "USPTO action, notice or decision, not an applicant filing": [
        "N271",
        "APBR",
        "RXAPBR",
        "XI.AP.BR",
        "RPBR",
        "APBD",
        "AFNE",
        "APNR",
        "MRAPR",
        "TCPTG",
        "TCPTD",
        "MP225",
        "NR206",
        "NR225",
        "MRXG.",
        "MRXD.",
        "RRESP",
        "AP_RRSP",
        "RMCTEQ",
        "RXA.NE",
        "RXAMNE",
        "MRXAI",
        "A.IX",
        "NCRF",
        "DCRF",
        "N572",
        "N561",
        "N560",
        "IRCE",
        "NPRL",
        "L139",
        "MSEDE",
        "MSEGR",
        "MSEDI",
        "MSEGP",
        "SEMIGR",
        "SEMIDD",
        "JS12",
        "FTFP",
        "EMP.AICR",
        "DT/G",
        "XRSP",
        "N312",
        "RXRANC",
        "PL47",
        "ODPET4",
        "ODPET8",
    ],
    "surcharge fee for a late-payment petition (petition decision holds the fact)": [
        "M2558",
        "M3558",
        "R1558",
        "R2558",
        "R3558",
    ],
}
TO_LEGAL = {
    ("abandonment", "revival granted (application no longer abandoned)"): [
        "PREV",
        "P032",
        "ODPET3",
        "ODPET7",
        "ODPET5",
        "ODPET1",
    ],
    ("term_extension", "patent term extension (35 USC 156, drugs / regulated products)"): [
        "PTER",
        "PTEC",
        "PTEI",
        "PTEIR",
        "PTEIRE2",
        "PTED",
        "PTEW",
    ],
}
TO_RESPONSE = {
    "applicant filing in examination or appeal": ["A.NA", "N/AP", "AF/D", "AP.C", "AP/A", "APOH", "RAFC", "ACPA"],
    "applicant filing in a reexam": ["RXA.PE", "RXA/RC", "RTRD"],
}


def main() -> None:
    with SEED.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    by_code = {r["code"]: r for r in rows}
    plan: dict[str, tuple[str, str, str]] = {}  # code -> (category, legal_type, reason)
    for reason, codes in TO_OTHER.items():
        for c in codes:
            plan[c] = ("other", "", reason)
    for (legal_type, reason), codes in TO_LEGAL.items():
        for c in codes:
            plan[c] = ("legal", legal_type, reason)
    for reason, codes in TO_RESPONSE.items():
        for c in codes:
            plan[c] = ("response", "", reason)
    # every "Preexamination Location Change" code was matched as reexam by mistake
    for r in rows:
        if r["description"].strip() == "Preexamination Location Change":
            plan[r["code"]] = ("other", "", "preexamination step matched 'reexam' by mistake")
        if r["description"].strip() == "X-Post-Legal Complete Abandonment":
            plan[r["code"]] = ("other", "", ABN_TWIN)
    missing = sorted(c for c in plan if c not in by_code)
    if missing:
        raise SystemExit(f"codes not in seed: {missing}")
    changes: list[list[str]] = []
    for code, (cat, lt, reason) in plan.items():
        r = by_code[code]
        if (r["category"], r["legal_type"]) != (cat, lt):
            changes.append([code, r["description"], r["category"], r["legal_type"], cat, lt, reason, r["n"]])
            r["category"], r["legal_type"] = cat, lt
    changes.sort(key=lambda x: -int(x[7]))
    with SEED.open("w", encoding="utf-8", newline="") as fh:
        dw = csv.DictWriter(fh, fieldnames=fields)
        dw.writeheader()
        dw.writerows(rows)
    with CHANGES.open("w", encoding="utf-8", newline="") as fh:
        cw = csv.writer(fh)
        cw.writerow(
            [
                "code",
                "description",
                "old_category",
                "old_legal_type",
                "new_category",
                "new_legal_type",
                "reason",
                "events",
            ]
        )
        cw.writerows(changes)
    print(f"changed {len(changes)} codes")


if __name__ == "__main__":
    main()
