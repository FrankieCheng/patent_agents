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

"""Case 8: generated XML for any patent (D15, D16: built on request from our tables, WIPO ST.36-style tags).

Labelled generated, with a version. Holds bibliographic data, priorities, parties, family, citations, abstract and,
where case 7 provides it, description and claims (each with its source).
"""

import xml.etree.ElementTree as ET  # noqa: S405 - builds XML only; nothing is parsed
from typing import Any

from src.patents_api.v1 import cases
from src.patents_api.v1.cases import Ctx
from src.patents_api.v1.data import iso_date

XML_VERSION = "patents-generated-1"
MAX_LIST = 500  # family members / citations written into one document


def _docid(parent: ET.Element, number: str | None, date: Any = None, kind_from_number: bool = True) -> ET.Element:
    d = ET.SubElement(parent, "document-id")
    if number:
        parts = number.split("-")
        ET.SubElement(d, "country").text = parts[0]
        ET.SubElement(d, "doc-number").text = parts[1] if len(parts) > 1 else number
        if kind_from_number and len(parts) > 2:
            ET.SubElement(d, "kind").text = parts[2]
    if date:
        ET.SubElement(d, "date").text = str(date).replace("-", "")
    return d


def xml(ctx: Ctx) -> str:
    m = cases._meta(
        ctx,
        "publication_number, application_number, family_id, country_code, kind_code, publication_date, filing_date, "
        "grant_date, priority_date, title_en, title_zh, abstract_en, abstract_zh, cpc_codes, priority_claims, "
        "us_parent, inventors, assignee_original, assignee_english, text_source, text_publication",
    )
    r = ctx.data.parallel(
        {
            "lists": lambda: ctx.q(
                "lists_for_xml",
                "SELECT ARRAY(SELECT AS STRUCT c.* FROM UNNEST(patent_citations.items) c LIMIT @n) AS pat, "
                "patent_citations.source AS ps, "
                "ARRAY(SELECT AS STRUCT c.* FROM UNNEST(npl_citations.items) c LIMIT @n) AS npl, "
                "npl_citations.source AS ns FROM {b}.publication_lists` WHERE publication_number = @p",
                p=ctx.publication,
                n=MAX_LIST,
            ),
            "family": lambda: ctx.q(
                "family_for_xml",
                "SELECT publication_number, publication_date FROM {b}.by_family` WHERE family_id = @f "
                "ORDER BY publication_date LIMIT @n",
                f=m["family_id"] or "",
                n=MAX_LIST,
            ),
        }
    )
    text_parts = cases.text(ctx, "both")
    root = ET.Element(
        "patent-document",
        {
            "country": m["country_code"] or "",
            "doc-number": m["publication_number"].split("-")[1],
            "kind": m["kind_code"] or "",
            "date-publ": str(m["publication_date"] or ""),
            "generated": "true",
            "generator-version": XML_VERSION,
        },
    )
    bib = ET.SubElement(root, "bibliographic-data")
    _docid(ET.SubElement(bib, "publication-reference"), m["publication_number"], m["publication_date"])
    _docid(ET.SubElement(bib, "application-reference"), m["application_number"], m["filing_date"])
    if m["grant_date"]:
        ET.SubElement(bib, "date-of-grant").text = str(m["grant_date"])
    prio = ET.SubElement(bib, "priority-claims")
    for i, c in enumerate(m["priority_claims"], 1):
        pc = ET.SubElement(prio, "priority-claim", {"sequence": str(i)})
        _docid(pc, c["application_number"], c["filing_date"])
    for c in m["us_parent"]:
        pc = ET.SubElement(prio, "related-document", {"type": c["type"] or "continuity"})
        _docid(pc, c["application_number"], c["filing_date"])
    cls = ET.SubElement(bib, "classifications-cpc")
    for code in m["cpc_codes"]:
        ET.SubElement(cls, "classification-cpc").text = code
    for lang, t in (("en", m["title_en"]), ("zh", m["title_zh"])):
        if t:
            ET.SubElement(bib, "invention-title", {"lang": lang}).text = t
    parties = ET.SubElement(bib, "parties")
    inv = ET.SubElement(
        parties,
        "inventors",
        {"source": m["inventors"]["source"] or "", "from-publication": m["inventors"]["from_publication"] or ""},
    )
    for p in m["inventors"]["names"]:
        e = ET.SubElement(inv, "inventor")
        ET.SubElement(e, "name").text = p["name"]
        if p["country"]:
            ET.SubElement(e, "country").text = p["country"]
    asg = ET.SubElement(
        parties, "assignees", {"source": m["assignee_original"]["source"] or "", "basis": "as last published"}
    )
    for name in m["assignee_original"]["names"]:
        ET.SubElement(ET.SubElement(asg, "assignee"), "name").text = name
    for a in m["assignee_english"]["names"]:
        ET.SubElement(ET.SubElement(asg, "assignee", {"lang": "en"}), "name").text = a["name"]
    lst = (r["lists"] or [{}])[0] if r["lists"] else {}
    refs = ET.SubElement(bib, "references-cited", {"source": lst.get("ps") or "", "npl-source": lst.get("ns") or ""})
    for c in lst.get("pat", []) or []:
        pc = ET.SubElement(
            ET.SubElement(refs, "citation", {"category": c["category"] or "", "type": c["type"] or ""}), "patcit"
        )
        _docid(pc, c["publication_number"])
    for c in lst.get("npl", []) or []:
        nc = ET.SubElement(ET.SubElement(refs, "citation"), "nplcit")
        ET.SubElement(nc, "text").text = c["text"]
        if c["doi"]:
            ET.SubElement(nc, "doi", {"source": c["doi_source"] or ""}).text = c["doi"]
    fam = ET.SubElement(bib, "patent-family", {"family-id": m["family_id"] or "", "type": "simple"})
    for f in r["family"]:
        _docid(ET.SubElement(fam, "family-member"), f["publication_number"], f["publication_date"])
    for lang, t in (("en", m["abstract_en"]), ("zh", m["abstract_zh"])):
        if t:
            ET.SubElement(ET.SubElement(root, "abstract", {"lang": lang}), "p").text = t
    for part in ("description", "claims"):
        v = text_parts.get(part, {})
        if v.get("text"):
            ET.SubElement(
                root, part, {"lang": "en", "source": v["source"] or "", "from-publication": v["from_publication"] or ""}
            ).text = v["text"]
    ET.SubElement(
        root, "generated-from", {"build": ctx.build_id, "data-as-of": iso_date(ctx.build.google_data_as_of) or ""}
    )
    return ET.tostring(root, encoding="unicode", xml_declaration=True)
