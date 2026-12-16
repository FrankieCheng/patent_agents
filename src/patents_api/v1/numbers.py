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

"""Input patent numbers -> keys for the lookup tables (data_api_design.md section 4, api_design.md section 3).

Users type numbers in many forms (`CN110997668B`, `US 2017/0307297 A1`, `ZL201880047910.X`, `15/984,855`). Every
input becomes one of:
- a publication number with its kind code (`CN-110997668-B`) -> publications_meta;
- a publication number without kind code (`CN-110997668`) -> by_number (D21);
- a bare application number (`CN-201880047910`) -> by_application (D1; ZL numbers);
- an 8-digit USPTO serial (`15984855`) -> by_serial (D18).
Country rules follow how Google writes numbers (measured 2 Dec, 23 official-format examples, all found).
"""

import re
from dataclasses import dataclass

ERA = {"S": "S", "H": "H", "昭和": "S", "平成": "H", "昭": "S", "平": "H"}
# Letters that start a number rather than end it (US design, reissue, plant; JP era) - never a kind code.
NUMBER_PREFIXES = ("RE", "PP", "D", "H", "T", "X", "WO")
MAX_INPUT = 64


class InvalidNumber(ValueError):
    """The input cannot be read as a patent number."""


@dataclass(frozen=True)
class Parsed:
    key_type: str  # publication / bare_publication / application / serial
    key: str  # value to look up in the matching table
    country: str | None = None

    @property
    def table(self) -> str:
        return {
            "publication": "publications_meta",
            "bare_publication": "by_number",
            "application": "by_application",
            "serial": "by_serial",
        }[self.key_type]


def parse(raw: str) -> Parsed:
    """Turn one user input into a lookup key. Raises InvalidNumber with a hint."""
    if not raw or len(raw) > MAX_INPUT:
        raise InvalidNumber("give one patent number, e.g. CN110997668B or US 10,519,146 B2")
    s = raw.strip().upper().replace("，", ",").replace("．", ".")
    for prefix in ("中国专利", "中国发明专利", "中国实用新型", "专利号", "专利"):  # e.g. 中国专利CN110997668B
        if s.startswith(prefix):
            s = s[len(prefix) :].lstrip(":： ")
    if re.match(r"^PCT\s*/", s):
        raise InvalidNumber(
            f"{raw!r} is an international (PCT) application number; give its WO publication number, e.g. WO2018217651"
        )
    cn_app = _cn_application(s)
    if cn_app:
        return Parsed("application", cn_app, "CN")
    google = re.match(r"^([A-Z]{2})-([A-Z]{0,2}\d[A-Z0-9]*)-([A-Z]\d?)$", s)  # already Google's form
    if google:
        return Parsed("publication", s, google.group(1))
    google_bare = re.match(r"^([A-Z]{2})-([A-Z]{0,2}\d[A-Z0-9]*)-?$", s)
    if google_bare:
        return Parsed("bare_publication", f"{google_bare.group(1)}-{google_bare.group(2)}", google_bare.group(1))
    serial = re.match(r"^(?:US\s*)?(\d{2})/(\d{3}),?(\d{3})$", s)  # USPTO serial: 15/984,855
    if serial:
        return Parsed("serial", "".join(serial.groups()), "US")
    if re.match(r"^\d{8}$", s):  # 8 bare digits, no country: USPTO serial 15984855 (US grants need the US prefix)
        return Parsed("serial", s, "US")
    s = s.replace("特開", "JP").replace("特许", "").replace("特許", "JP")
    jp_era = re.match(r"^JP\s*(平|昭|H|S)\s*(\d{1,2})[-\s]?(\d+)\s*([A-Z]\d?)?$", s)
    if jp_era:
        era = ERA.get(jp_era.group(1), jp_era.group(1))
        return _pub("JP", f"{era}{int(jp_era.group(2)):02d}{jp_era.group(3)}", jp_era.group(4))
    m = re.match(r"^([A-Z]{2})\s*(.+)$", s)
    if not m:
        raise InvalidNumber(f"cannot read {raw!r}: start with the country code, e.g. CN, US, EP, JP, KR, WO")
    cc, rest = m.group(1), m.group(2)
    kind = None
    km = re.search(r"\s*([A-Z]\d?)$", rest)
    if km and not km.group(1).startswith(NUMBER_PREFIXES) and re.search(r"\d", rest[: km.start()]):
        kind, rest = km.group(1), rest[: km.start()]
    rest = rest.replace(",", "").replace(" ", "").strip("-")
    number = _country_number(cc, rest)
    if cc == "KR" and kind is None and re.match(r"^20-\d{4}-\d{7}$", rest):
        kind = "U"  # KR utility model publication (20-YYYY-NNNNNNN)
    if not re.match(r"^[A-Z0-9]+$", number) or not re.search(r"\d", number):
        raise InvalidNumber(f"cannot read {raw!r}")
    return _pub(cc, number, kind)


def _country_number(cc: str, rest: str) -> str:
    """The number part in Google's form for one country."""
    if cc == "US":
        rest = rest.replace("-", "/")  # US-2017-0307297-A1 written with dashes
        m = re.match(r"^(\d{4})/?0?(\d{6})$", rest)  # pre-grant 2017/0307297 -> 2017307297 (Google drops a 0)
        if m:
            return m.group(1) + m.group(2)
        return rest.replace("/", "")  # grants, D, RE, PP, H, T
    if cc == "KR":
        m = re.match(r"^(10|20)-(\d{4})-(\d{7})$", rest)  # application publication 10-2021-0056449 -> 20210056449
        if m:
            return m.group(2) + m.group(3)
        m = re.match(r"^(10|20)-(\d{7})$", rest)  # registration 10-2400890 -> 102400890
        if m:
            return m.group(1) + m.group(2)
        return rest.replace("-", "")
    if cc == "JP":
        m = re.match(r"^(\d{4})-?(\d{6})$", rest)  # 2023-073241 -> 2023073241
        return m.group(1) + m.group(2) if m else rest.replace("-", "")
    if cc == "WO":
        rest = rest.replace("-", "/")
        m = re.match(r"^(\d{4})/(\d{6})$", rest) or re.match(r"^(\d{2})/(\d{5,6})$", rest)  # 2019/226123, 03/032517
        return m.group(1) + m.group(2) if m else rest.replace("/", "")
    return rest.replace("/", "").replace("-", "")


def _cn_application(s: str) -> str | None:
    """CN application numbers as written on CNIPA pages and in papers, with or without ZL / CN and spaces:
    ZL201880047910.X, CN201880047910.X, 201880047910.X, ZL 2018 1 0047910.X, ZL98106400.6.
    12 digits (from 2004) are always an application; 8 digits only with the check character, since 8-digit
    numbers without one are old publication numbers (e.g. CN85100912B)."""
    compact = re.sub(r"\s+", "", s)
    m = re.match(r"^(?:ZL|CN)?(\d{12})(?:\.?[\dX])?$", compact)
    if m:
        return f"CN-{m.group(1)}"
    m = re.match(r"^(?:ZL|CN)?(\d{8})\.[\dX]$", compact) or re.match(r"^ZL(\d{8})\.?[\dX]?$", compact)
    return f"CN-{m.group(1)}" if m else None


def _pub(cc: str, number: str, kind: str | None) -> Parsed:
    if kind:
        return Parsed("publication", f"{cc}-{number}-{kind}", cc)
    return Parsed("bare_publication", f"{cc}-{number}", cc)


def bare(number: str) -> str:
    """Google number without its kind suffix: CN-201880047910-A -> CN-201880047910."""
    return re.sub(r"-[^-]*$", "", number)
