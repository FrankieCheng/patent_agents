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

"""The nine cases of the data API (data_api_design.md; tables and reads per schema_v1.md section 3).

Every case: resolve the input number, read publications_meta (round 1), then the side tables it needs in parallel
(round 2). Lists are paged inside the query where they can be long. Values carry their source labels from the
tables; sources that exist only for US patents are returned for other countries as {"status": "extension"} with a
note naming the extension source (schema rule 4; wording rule in docs/context.md).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from src.patents_api.v1 import numbers, paging
from src.patents_api.v1.data import BuildInfo, Data, Usage, iso_date

CITATION_TYPE = {  # search-report relevance codes (WIPO ST.14)
    "X": "particularly relevant on its own",
    "Y": "relevant in combination with other documents",
    "A": "general background",
    "D": "cited in the application",
    "E": "earlier patent published on or after the filing date",
    "P": "published between priority and filing date",
    "T": "theory or principle behind the invention",
    "O": "non-written disclosure",
    "L": "cited for other reasons",
    "&": "member of the same patent family",
}
CITATION_CATEGORY = {
    "SEA": "search report",
    "ISR": "international search report",
    "APP": "cited by the applicant",
    "EXA": "cited by the examiner",
    "OPP": "cited in opposition",
    "115": "third-party observation",
    "PRS": "pre-grant search",
    "CH2": "international preliminary examination",
    "FOP": "cited by another office",
}
NOT_US = {  # US-only source asked for a non-US patent: say what is provided and how to extend (docs/context.md)
    "status": "extension",
    "note": "Provided for US patents from USPTO data; other patent offices can be added as an extension "
    "(e.g. EPO bulk data).",
}


class NotInDataset(LookupError):
    def __init__(self, candidates: list[str]) -> None:
        super().__init__("not in dataset")
        self.candidates = candidates


class OptionError(ValueError):
    """An option value the endpoint does not accept."""


@dataclass
class Ctx:
    data: Data
    usage: Usage
    build: BuildInfo
    case: str
    publication: str
    page: paging.Page
    sources: set[str] = field(default_factory=lambda: {"google"})
    warnings: list[str] = field(default_factory=list)

    @property
    def build_id(self) -> str:
        return self.page.build_id or self.build.build_id

    def q(self, name: str, sql: str, **params: Any) -> list[dict[str, Any]]:
        return self.data.query(name, sql, params, self.case, self.usage, build_id=self.page.build_id)

    def offset_for(self, list_name: str) -> int:
        return self.page.offset if self.page.list_name == list_name else 0

    def wants(self, list_name: str) -> bool:
        """With a page token only the list it names is returned; without one, every list's first page."""
        return self.page.list_name in (None, list_name)

    def block(self, items: list, total: int, list_name: str) -> dict:
        return paging.list_block(
            items, total, self.offset_for(list_name), self.page.size, self.build_id, self.publication, list_name
        )


# ---------------------------------------------------------------- resolve


def resolve(data: Data, raw: str, match: str, usage: Usage) -> dict[str, Any]:
    """Input number -> publication number (data_api_design.md section 4, D21). Latest publication by default."""
    if match not in ("latest", "all", "strict"):
        raise OptionError("match must be latest, all or strict")
    p = numbers.parse(raw)
    if p.key_type == "publication":
        return {"publication_number": p.key, "match": "exact", "other_matches": [], "candidates": [p.key]}
    rows = _candidates(data, p, usage)
    if not rows:
        raise NotInDataset([])
    pubs = [r["publication_number"] for r in rows]
    kind = {"bare_publication": "number_without_kind", "application": "application_number", "serial": "uspto_serial"}
    if match == "strict":
        return {"publication_number": None, "match": "strict", "other_matches": [], "candidates": pubs}
    return {"publication_number": pubs[0], "match": kind[p.key_type], "other_matches": pubs[1:], "candidates": pubs}


def _candidates(data: Data, p: numbers.Parsed, usage: Usage) -> list[dict[str, Any]]:
    if p.key_type == "bare_publication":
        sql = (
            "SELECT publication_number, publication_date FROM {b}.by_number` WHERE bare_number = @k "
            "ORDER BY publication_date DESC, publication_number DESC"
        )
    elif p.key_type == "application":
        sql = (
            "SELECT publication_number, publication_date FROM {b}.by_application` WHERE bare_application = @k "
            "ORDER BY publication_date DESC, publication_number DESC"
        )
    else:
        sql = "SELECT publication_number FROM {b}.by_serial` WHERE uspto_serial = @k"
    rows = data.query("resolve", sql, {"k": p.key}, "resolve", usage)
    if p.key_type == "serial":  # grants (kind B*) first, then the rest
        rows.sort(
            key=lambda r: (not r["publication_number"].rsplit("-", 1)[-1].startswith("B"), r["publication_number"])
        )
    return rows


def _meta(ctx: Ctx, columns: str) -> dict[str, Any]:
    rows = ctx.q(
        "meta",
        f"SELECT {columns} FROM {{b}}.publications_meta` WHERE publication_number = @p",  # noqa: S608 - fixed columns
        p=ctx.publication,
    )
    if not rows:
        cands = ctx.q(
            "candidates",
            "SELECT publication_number FROM {b}.by_number` WHERE bare_number = @k ORDER BY publication_date DESC",
            k=numbers.bare(ctx.publication),
        )
        raise NotInDataset([r["publication_number"] for r in cands])
    return rows[0]


def _dates(row: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: iso_date(row[k]) if k in row else None for k in keys}


# ---------------------------------------------------------------- case 1: timeline and legal


def timeline(ctx: Ctx, include_bookkeeping: bool = False) -> dict[str, Any]:
    m = _meta(
        ctx,
        "publication_number, application_number, uspto_serial, country_code, kind_code, publication_date, filing_date, "
        "grant_date, priority_date, priority_claims, us_parent",
    )
    bare_app = numbers.bare(m["application_number"]) if m["application_number"] else None
    prio_bares = sorted({numbers.bare(c["application_number"]) for c in m["priority_claims"] + m["us_parent"]})
    off_c, size = ctx.offset_for("claiming"), ctx.page.size
    calls: dict[str, Callable[[], Any]] = {}
    if bare_app and ctx.wants("filing"):
        calls["filing"] = lambda: ctx.q(
            "filing",
            "SELECT publication_number, kind_code, publication_date, country_code FROM {b}.by_application` "
            "WHERE bare_application = @a ORDER BY publication_date",
            a=bare_app,
        )
    if prio_bares and ctx.page.list_name is None:
        calls["prio"] = lambda: ctx.q(
            "priority_publications",
            "SELECT bare_application, publication_number, kind_code, publication_date FROM {b}.by_application` "
            "WHERE bare_application IN UNNEST(@a) ORDER BY publication_date",
            a=prio_bares,
        )
    if bare_app and ctx.wants("claiming"):
        calls["claiming"] = lambda: ctx.q(
            "claimed_by",
            "SELECT claiming_publication, claiming_application, claiming_filing_date, source, same_family, "
            "COUNT(*) OVER () AS total FROM {b}.claimed_by` WHERE bare_claimed_application = @a "
            "ORDER BY claiming_filing_date DESC, claiming_publication LIMIT @n OFFSET @o",
            a=bare_app,
            n=size,
            o=off_c,
        )
    if m["uspto_serial"] and (ctx.wants("us_events") or ctx.page.list_name is None):
        calls["events"] = lambda: _us_events(ctx, m["uspto_serial"])
    r = ctx.data.parallel(calls)
    out: dict[str, Any] = {}
    if ctx.page.list_name is None:
        out["application"] = {"application_number": m["application_number"], "filing_date": iso_date(m["filing_date"])}
        out["priority_applications"] = _priority(m, r.get("prio", []))
    if "filing" in r:
        out["application_events"] = {"derived": _derived_events(m, r["filing"])}
    if "events" in r:
        ctx.sources.add("uspto_peds")
        events, status = r["events"]
        shown = [e for e in events if e["category"] != "bookkeeping" or include_bookkeeping]
        if ctx.wants("us_events"):
            off = ctx.offset_for("us_events")
            page = shown[::-1][off : off + size]  # newest first
            out.setdefault("application_events", {})["us_events"] = {
                **ctx.block(page, len(shown), "us_events"),
                "source": "uspto_peds",
            }
        if ctx.page.list_name is None:
            legal = [
                e
                for e in events
                if e["category"] == "legal" or (include_bookkeeping and e["category"] == "bookkeeping")
            ]
            out["legal_events"] = {
                "status_at_snapshot": status,
                "items": legal,
                "bookkeeping_hidden": 0 if include_bookkeeping else sum(e["category"] == "bookkeeping" for e in events),
                "source": "uspto_peds",
            }
    elif ctx.page.list_name is None:
        out["legal_events"] = NOT_US if m["country_code"] != "US" else {"status": "not_found"}
        if m["country_code"] != "US":
            out.setdefault("application_events", {})["us_events"] = NOT_US
    if "claiming" in r:
        rows = r["claiming"]
        items = [
            {
                "publication_number": x["claiming_publication"],
                "application_number": x["claiming_application"],
                "filing_date": iso_date(x["claiming_filing_date"]),
                "link": x["source"],
                "same_family": x["same_family"],
            }
            for x in rows
        ]
        out["applications_claiming_priority"] = ctx.block(items, rows[0]["total"] if rows else 0, "claiming")
    elif ctx.page.list_name is None:
        out["applications_claiming_priority"] = ctx.block([], 0, "claiming")
    return out


def _us_events(ctx: Ctx, serial: str) -> tuple[list[dict], dict | None]:
    rows = ctx.q(
        "us_events",
        "SELECT e.status, ev.date, ev.code, ev.description, c.category, c.legal_type, o "
        "FROM {s}.us_events` e, UNNEST(e.events) ev WITH OFFSET o "
        "LEFT JOIN {s}.event_codes` c ON c.code = ev.code WHERE e.uspto_serial = @s ORDER BY ev.date, o",
        s=serial,
    )
    if not rows:
        return [], None
    st = rows[0]["status"] or {}
    status = {"category": st.get("category"), "date": iso_date(st.get("date"))}
    events = [
        {
            "date": iso_date(x["date"]),
            "code": x["code"],
            "description": x["description"],
            "category": x["category"] or "other",
            "legal_type": x["legal_type"],
        }
        for x in rows
        if x["code"] is not None
    ]
    return events, status


def _derived_events(m: dict[str, Any], filing: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    if m["filing_date"]:
        out.append(
            {"date": iso_date(m["filing_date"]), "event": "filed", "application_number": m["application_number"]}
        )
    for p in filing:
        grant = (p["kind_code"] or "").startswith(("B", "C")) or (
            p["country_code"] == "US" and p["kind_code"] in ("E", "S", "P2", "P3")
        )
        out.append(
            {
                "date": iso_date(p["publication_date"]),
                "event": "granted" if grant else "published",
                "publication_number": p["publication_number"],
                "kind": p["kind_code"],
            }
        )
    out.sort(key=lambda e: e["date"] or "")
    return [{**e, "source": "derived_from_publication_dates"} for e in out]


def _priority(m: dict[str, Any], prio_rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_app: dict[str, list] = {}
    for r in prio_rows:
        by_app.setdefault(r["bare_application"], []).append(
            {
                "publication_number": r["publication_number"],
                "kind": r["kind_code"],
                "date": iso_date(r["publication_date"]),
            }
        )
    claims = [
        {
            "application_number": c["application_number"],
            "filing_date": iso_date(c["filing_date"]),
            "link": "priority",
            "publications": by_app.get(numbers.bare(c["application_number"]), []),
        }
        for c in m["priority_claims"]
    ]
    parents = [
        {
            "application_number": c["application_number"],
            "filing_date": iso_date(c["filing_date"]),
            "link": c["type"] or "us_continuity",
            "publications": by_app.get(numbers.bare(c["application_number"]), []),
        }
        for c in m["us_parent"]
    ]
    return {"items": claims + parents, "total": len(claims) + len(parents)}


# ---------------------------------------------------------------- case 2: holder


def holder(ctx: Ctx, context: bool = False) -> dict[str, Any]:
    m = _meta(
        ctx,
        "publication_number, application_number, uspto_serial, family_id, country_code, inventors, "
        "assignee_original, assignee_english",
    )
    out: dict[str, Any] = {
        "inventors": {**m["inventors"], "names": m["inventors"]["names"]},
        "assignee_as_last_published": {"original": m["assignee_original"], "english": m["assignee_english"]},
    }
    if not context:
        return out
    calls: dict[str, Callable[[], Any]] = {}
    if m["family_id"]:
        calls["family"] = lambda: ctx.q(
            "family_owners",
            "SELECT publication_number, application_number, country_code, publication_date, assignee_original, "
            "assignee_english FROM {b}.by_family` WHERE family_id = @f ORDER BY publication_date DESC",
            f=m["family_id"],
        )
    if m["uspto_serial"]:
        calls["transfers"] = lambda: ctx.q(
            "us_transfers",
            "SELECT recorded_date, execution_date, assignors, assignees, conveyance FROM {s}.us_transfers` "
            "WHERE uspto_serial = @s ORDER BY recorded_date DESC",
            s=m["uspto_serial"],
        )
    r = ctx.data.parallel(calls)
    owners: dict[str, list] = {}
    seen: set[tuple] = set()
    for x in r.get("family", []):
        if x["application_number"] == m["application_number"]:
            continue
        key = (x["country_code"], tuple(x["assignee_original"]))
        if key in seen:
            continue
        seen.add(key)
        owners.setdefault(x["country_code"], []).append(
            {
                "assignee_original": x["assignee_original"],
                "assignee_english": [a["name"] for a in x["assignee_english"]],
                "from_publication": x["publication_number"],
                "date": iso_date(x["publication_date"]),
            }
        )
    ctx_out: dict[str, Any] = {"family_owners": {"by_country": owners, "source": "family_member"}}
    if m["country_code"] == "US":
        ctx.sources.add("uspto_assignment")
        ctx_out["us_ownership_changes"] = {
            "items": [
                {
                    "recorded_date": iso_date(t["recorded_date"]),
                    "signed_date": iso_date(t["execution_date"]),
                    "from": t["assignors"],
                    "to": t["assignees"],
                    "as_recorded": t["conveyance"],
                    "type": _transfer_type(t["conveyance"]),
                }
                for t in r.get("transfers", [])
            ],
            "source": "uspto_oce_assignment",
            "note": "USPTO recorded transfers, data to about 2016.",
        }
    else:
        ctx_out["ownership_changes"] = NOT_US
    out["assignee_context"] = ctx_out
    return out


def _transfer_type(text: str | None) -> str:
    t = (text or "").upper()
    if "RELEASE" in t:
        return "release_of_security_interest"
    if "SECURITY" in t or "LIEN" in t:
        return "security_interest"
    if any(w in t for w in ("ASSIGNMENT", "MERGER", "CHANGE OF NAME", "NUNC PRO TUNC")):
        return "ownership_change"
    return "other"


# ---------------------------------------------------------------- case 3: family


def family(ctx: Ctx, family_type: str = "simple") -> dict[str, Any]:
    if family_type not in ("simple", "extended"):
        raise OptionError("type must be simple or extended")
    m = _meta(ctx, "publication_number, application_number, family_id, family_source")
    if family_type == "extended":
        return {
            "family_type": "extended",
            "members": {"status": "disabled", "note": "extended family not in this build"},
        }
    if not m["family_id"]:
        rows = ctx.q(
            "same_filing",
            "SELECT publication_number, application_number, country_code, kind_code, publication_date "
            "FROM {b}.by_application` WHERE bare_application = @a ORDER BY publication_date DESC",
            a=numbers.bare(m["application_number"] or ctx.publication),
        )
        items = [_member(x) for x in rows if x["publication_number"] != ctx.publication]
        return {
            "family_id": None,
            "note": "no family members found; same-filing publications listed",
            "members": {**ctx.block(items, len(items), "members"), "source": "same_application"},
        }
    rows = ctx.q(
        "family",
        "WITH f AS (SELECT * FROM {b}.by_family` WHERE family_id = @f) "
        "SELECT (SELECT COUNT(*) FROM f) AS total, "
        "(SELECT ARRAY_AGG(STRUCT(country_code, n) ORDER BY n DESC) FROM "
        "  (SELECT country_code, COUNT(*) AS n FROM f GROUP BY country_code)) AS countries, "
        "ARRAY(SELECT AS STRUCT publication_number, application_number, country_code, kind_code, publication_date "
        "      FROM f ORDER BY publication_date DESC, publication_number LIMIT @n OFFSET @o) AS items",
        f=m["family_id"],
        n=ctx.page.size,
        o=ctx.offset_for("members"),
    )
    r = rows[0]
    return {
        "family_id": m["family_id"],
        "family_type": "simple",
        "family_source": m["family_source"],
        "countries": [{"country": c["country_code"], "publications": c["n"]} for c in (r["countries"] or [])],
        "members": ctx.block([_member(x) for x in r["items"]], r["total"], "members"),
    }


def _member(x: dict[str, Any]) -> dict[str, Any]:
    return {
        "publication_number": x["publication_number"],
        "application_number": x["application_number"],
        "country": x["country_code"],
        "kind": x["kind_code"],
        "date": iso_date(x["publication_date"]),
    }


# ---------------------------------------------------------------- case 4: citations


def citations(ctx: Ctx) -> dict[str, Any]:
    rows = ctx.q(
        "citations",
        "SELECT patent_citations.source AS ps, patent_citations.from_publication AS pf, "
        "ARRAY_LENGTH(patent_citations.items) AS pt, "
        "ARRAY(SELECT AS STRUCT c.* FROM UNNEST(patent_citations.items) c WITH OFFSET i ORDER BY i "
        "      LIMIT @n OFFSET @op) AS pi, "
        "npl_citations.source AS ns, npl_citations.from_publication AS nf, ARRAY_LENGTH(npl_citations.items) AS nt, "
        "ARRAY(SELECT AS STRUCT c.* FROM UNNEST(npl_citations.items) c WITH OFFSET i ORDER BY i "
        "      LIMIT @n OFFSET @on) AS ni "
        "FROM {b}.publication_lists` WHERE publication_number = @p",
        p=ctx.publication,
        n=ctx.page.size,
        op=ctx.offset_for("patent"),
        on=ctx.offset_for("non_patent"),
    )
    if not rows:
        _meta(ctx, "publication_number")  # raises NotInDataset with candidates
    r = rows[0]
    openalex = ctx.build.switches.get("openalex", False)
    if openalex:
        ctx.sources.add("openalex")
    out: dict[str, Any] = {}
    if ctx.wants("patent"):
        items = [
            {
                "publication_number": c["publication_number"],
                "application_number": c["application_number"],
                "type": c["type"],
                "type_label": CITATION_TYPE.get(c["type"] or ""),
                "category": c["category"],
                "category_label": CITATION_CATEGORY.get(c["category"] or ""),
            }
            for c in r["pi"]
        ]
        out["patent_citations"] = {
            **ctx.block(items, r["pt"] or 0, "patent"),
            "source": r["ps"],
            "from_publication": r["pf"],
        }
    if ctx.wants("non_patent"):
        items = [
            {
                "text": c["text"],
                "doi": c["doi"],
                "doi_source": c["doi_source"] or ("no_match" if openalex else None),
                "match_score": c["match_score"],
            }
            for c in r["ni"]
        ]
        out["non_patent_citations"] = {
            **ctx.block(items, r["nt"] or 0, "non_patent"),
            "source": r["ns"],
            "from_publication": r["nf"],
            "doi_matching": {
                "status": "on" if openalex else "disabled",
                "note": None if openalex else "DOIs as written in the citation text",
            },
        }
    return out


# ---------------------------------------------------------------- case 5: cited by


def cited_by(ctx: Ctx, group: str = "all") -> dict[str, Any]:
    if group not in ("all", "direct", "filing", "family"):
        raise OptionError("group must be all, direct, filing or family")
    groups = ["direct", "filing", "family"] if group == "all" else [group]
    if ctx.page.list_name:
        groups = [g for g in groups if g == ctx.page.list_name]
    n = ctx.page.size
    calls: dict[str, Callable[[], Any]] = {
        "meta": lambda: _meta(ctx, "publication_number, application_number, family_id"),
    }
    if "direct" in groups:
        calls["direct"] = lambda: ctx.q(
            "cited_by_direct",
            "SELECT ARRAY_LENGTH(cited_by) AS total, ARRAY(SELECT AS STRUCT c.* FROM UNNEST(cited_by) c WITH OFFSET i "
            "ORDER BY i LIMIT @n OFFSET @o) AS items FROM {b}.publication_lists` WHERE publication_number = @p",
            p=ctx.publication,
            n=n,
            o=ctx.offset_for("direct"),
        )
    r1 = ctx.data.parallel(calls)
    m = r1["meta"]
    calls2: dict[str, Callable[[], Any]] = {}
    if "filing" in groups and m["application_number"]:
        calls2["filing"] = lambda: ctx.q(
            "cited_by_filing",
            "SELECT cited_publication, citing_publication, citing_publication_date, type, category, "
            "COUNT(*) OVER () AS total, COUNT(DISTINCT citing_publication) OVER () AS citing_publications "
            "FROM {b}.cited_by_filing` WHERE application_number = @a "
            "AND cited_publication != @p ORDER BY citing_publication_date DESC, citing_publication LIMIT @n OFFSET @o",
            a=m["application_number"],
            p=ctx.publication,
            n=n,
            o=ctx.offset_for("filing"),
        )
    if "family" in groups and m["family_id"]:
        calls2["family"] = lambda: ctx.q(
            "cited_by_family",
            "SELECT cited_publication, citing_publication, citing_publication_date, type, category, "
            "COUNT(*) OVER () AS total, COUNT(DISTINCT citing_publication) OVER () AS citing_publications "
            "FROM {b}.cited_by_family` WHERE family_id = @f AND cited_publication NOT IN "
            "(SELECT publication_number FROM {b}.by_application` WHERE bare_application = @a) "
            "ORDER BY citing_publication_date DESC, citing_publication LIMIT @n OFFSET @o",
            f=m["family_id"],
            a=numbers.bare(m["application_number"] or ""),
            n=n,
            o=ctx.offset_for("family"),
        )
    r2 = ctx.data.parallel(calls2)
    out: dict[str, Any] = {}
    if "direct" in r1:
        d: dict[str, Any] = r1["direct"][0] if r1["direct"] else {"total": 0, "items": []}
        items = [
            {
                "publication_number": c["publication_number"],
                "date": iso_date(c["publication_date"]),
                "type": c["type"],
                "category": c["category"],
                "same_family": c["same_family"],
            }
            for c in d["items"]
        ]
        total = d["total"] or 0  # one entry per citing publication, so links = publications
        out["direct"] = {
            **ctx.block(items, total, "direct"),
            "citing_publications": total,
            "label": "cites this publication",
        }
    for g, label in (
        ("filing", "cites another publication of the same filing"),
        ("family", "cites a family member (citations from inside the family removed)"),
    ):
        if g in groups:
            rows = r2.get(g, [])
            items = [
                {
                    "publication_number": x["citing_publication"],
                    "date": iso_date(x["citing_publication_date"]),
                    "cited_member": x["cited_publication"],
                    "type": x["type"],
                    "category": x["category"],
                }
                for x in rows
            ]
            out[g] = {
                **ctx.block(items, rows[0]["total"] if rows else 0, g),
                "citing_publications": rows[0].get("citing_publications", rows[0]["total"]) if rows else 0,
                "label": label,
            }
    out["summary"] = {g: out[g]["total"] for g in groups if g in out}  # citation links per group
    out["summary_citing_publications"] = {g: out[g]["citing_publications"] for g in groups if g in out}
    return out


# ---------------------------------------------------------------- case 6: similar

# The vector search asks only for the hit number and distance: every extra base column read costs about 1.7 GB per
# call (re-check 3 Dec: 9.56 GB with family / country / date, 5.89 GB with number + distance only). Family members are
# marked by one small lookup on by_family afterwards. "Leave out own family" filters inside the search on the family
# column stored in the vector index: fetching more and dropping afterwards can leave nothing (a KR patent with an
# 81-member family had all 60 nearest hits in its own family, 3 Dec).
_VECTOR = (
    "SELECT base.publication_number, -distance AS score FROM VECTOR_SEARCH({base}, 'embedding', "
    "(SELECT embedding FROM {{b}}.embeddings` WHERE publication_number = @p), 'embedding', top_k => @k, "
    "distance_type => 'DOT_PRODUCT', options => '{{\"fraction_lists_to_search\": 0.01}}') "
    "WHERE base.publication_number != @p ORDER BY score DESC"
)
VECTOR_SQL = _VECTOR.format(base="TABLE {b}.embeddings`")
VECTOR_SQL_EXCL_FAMILY = _VECTOR.format(
    base="(SELECT publication_number, embedding FROM {b}.embeddings` WHERE family_id IS NULL OR family_id != @f)"
)


def similar(ctx: Ctx, method: str = "google", exclude_family: bool = False, top_k: int = 25) -> dict[str, Any]:
    if method not in ("google", "vector"):
        raise OptionError("method must be google or vector")
    if not 1 <= top_k <= 25:
        raise OptionError("top_k must be 1-25 (recall measured at 25)")
    if method == "google":
        rows = ctx.q(
            "similar_google",
            "SELECT similar_google FROM {b}.publication_lists` WHERE publication_number = @p",
            p=ctx.publication,
        )
        if not rows:
            _meta(ctx, "publication_number")
        items = rows[0]["similar_google"]
        return {"method": "google", "items": items, "total": len(items), "source": "google_patents_research"}
    if not ctx.build.switches.get("embeddings"):
        return {"method": "vector", "status": "disabled", "note": "vector search is switched off in this build"}
    m = _meta(ctx, "publication_number, family_id, has_text")
    if not m["has_text"]:
        return {"method": "vector", "status": "not_found", "note": "patent has no text, so no usable embedding"}
    fam = m["family_id"]
    excl = bool(exclude_family and fam)
    if excl:
        rows = ctx.q("vector_search", VECTOR_SQL_EXCL_FAMILY, p=ctx.publication, k=top_k + 1, f=fam)
    else:
        rows = ctx.q("vector_search", VECTOR_SQL, p=ctx.publication, k=top_k + 1)
    hits = [x["publication_number"] for x in rows]
    same: set[str] = set()
    if fam and hits and not excl:
        same = {
            x["publication_number"]
            for x in ctx.q(
                "vector_family_marks",
                "SELECT publication_number FROM {b}.by_family` WHERE family_id = @f "
                "AND publication_number IN UNNEST(@h)",
                f=fam,
                h=hits,
            )
        }
    items = [
        {"publication_number": x["publication_number"], "score": round(x["score"], 4),
         "same_family": x["publication_number"] in same, "country": x["publication_number"].split("-")[0]}
        for x in rows
    ][:top_k]  # fmt: skip
    return {
        "method": "vector",
        "exclude_family": exclude_family,
        "items": items,
        "total": len(items),
        "source": "google_patents_research embedding_v1",
    }


# ---------------------------------------------------------------- case 7: text


def text(ctx: Ctx, part: str = "claims") -> dict[str, Any]:
    if part not in ("both", "description", "claims"):
        raise OptionError("part must be both, description or claims")
    m = _meta(ctx, "publication_number, text_source, text_publication")
    src, pub = m["text_source"], m["text_publication"]
    wanted = ["description", "claims"] if part == "both" else [part]
    files = {pub[w] for w in wanted if pub[w]}
    docs = ctx.data.parallel({f: partial(ctx.data.read_text, f, ctx.usage) for f in files})
    out: dict[str, Any] = {}
    for w in wanted:
        doc = docs.get(pub[w]) if pub[w] else None
        body = (doc or {}).get(w)
        if not body:
            out[w] = {"status": "not_found", "note": "no text from this patent or a US family member"}
            continue
        out[w] = {"text": body, "chars": len(body), "language": "en", "source": src[w], "from_publication": pub[w]}
    if any(len(v.get("text", "")) > 2_000_000 for v in out.values()):
        ctx.warnings.append("answer above 2 MB; download links (delivery=link) are not set up in this build")
    return out


# ---------------------------------------------------------------- case 9: examination


def examination(ctx: Ctx, include_text: bool = False) -> dict[str, Any]:
    m = _meta(ctx, "publication_number, country_code, uspto_serial")
    if m["country_code"] != "US":
        return {"events": NOT_US, "office_actions": NOT_US, "examiner_citations": NOT_US, "responses": NOT_US}
    if not m["uspto_serial"]:
        nf = {"status": "not_found", "note": "no USPTO serial number for this publication"}
        return {"events": nf, "office_actions": nf, "examiner_citations": nf}
    n, s = ctx.page.size, m["uspto_serial"]
    body = "body_text" if include_text else "CAST(NULL AS STRING) AS body_text"
    calls: dict[str, Callable[[], Any]] = {}
    if ctx.wants("events"):
        calls["events"] = lambda: _us_events(ctx, s)
    if ctx.wants("office_actions"):
        calls["oa"] = lambda: ctx.q(
            "office_actions",
            f"SELECT office_action_id, submission_date, doc_code, rejections, {body}, COUNT(*) OVER () AS total "  # noqa: S608
            "FROM {b}.us_office_actions` WHERE uspto_serial = @s ORDER BY submission_date DESC LIMIT @n OFFSET @o",
            s=s,
            n=n,
            o=ctx.offset_for("office_actions"),
        )
    if ctx.wants("examiner_citations"):
        calls["cit"] = lambda: ctx.q(
            "examiner_citations",
            "SELECT office_action_date, cited_document, cited_publication, passage, category, examiner_cited, "
            "COUNT(*) OVER () AS total FROM {b}.us_examiner_citations` WHERE uspto_serial = @s "
            "ORDER BY office_action_date DESC, cited_document LIMIT @n OFFSET @o",
            s=s,
            n=n,
            o=ctx.offset_for("examiner_citations"),
        )
    r = ctx.data.parallel(calls)
    out: dict[str, Any] = {"uspto_serial": s}
    if "events" in r:
        ctx.sources.add("uspto_peds")
        events, status = r["events"]
        off = ctx.offset_for("events")
        newest = events[::-1]
        out["status_at_snapshot"] = status
        out["events"] = {**ctx.block(newest[off : off + n], len(newest), "events"), "source": "uspto_peds"}
        out["responses"] = {
            "items": [e for e in events if e["category"] == "response"],
            "source": "uspto_peds",
            "note": "dates of applicant replies, from USPTO events",
        }
    if "oa" in r:
        ctx.sources.add("office_actions")
        rows = r["oa"]
        items = [
            {
                "office_action_id": x["office_action_id"],
                "date": iso_date(x["submission_date"]),
                "doc_code": x["doc_code"],
                "rejections": x["rejections"],
                "text": x["body_text"],
            }
            for x in rows
        ]
        out["office_actions"] = {
            **ctx.block(items, rows[0]["total"] if rows else 0, "office_actions"),
            "source": "uspto_office_actions",
            "text_included": include_text,
        }
    if "cit" in r:
        ctx.sources.add("examiner_citations")
        rows = r["cit"]
        items = [
            {
                "office_action_date": iso_date(x["office_action_date"]),
                "cited_document": x["cited_document"],
                "cited_publication": x["cited_publication"],
                "passage": x["passage"],
                "category": x["category"],
                "examiner_cited": x["examiner_cited"],
            }
            for x in rows
        ]
        out["examiner_citations"] = {
            **ctx.block(items, rows[0]["total"] if rows else 0, "examiner_citations"),
            "source": "uspto_office_actions_citations",
        }
    return out
