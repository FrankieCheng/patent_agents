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

"""Number normaliser: the 23 official-format examples from the 2 Dec check (all found in the data then), plus serial,
Google-form and bad inputs. Expected keys are the Google forms the check found (evidence followups_v2.out)."""

import pytest

from src.patents_api.v1.numbers import InvalidNumber, bare, parse

OFFICIAL = [
    ("US 2017/0307297 A1", "publication", "US-2017307297-A1"),
    ("US 10,519,146 B2", "publication", "US-10519146-B2"),
    ("USD671277S", "publication", "US-D671277-S"),
    ("US RE44,558 E", "publication", "US-RE44558-E"),
    ("US PP31981 P2", "publication", "US-PP31981-P2"),
    ("KR 10-2021-0056449", "bare_publication", "KR-20210056449"),
    ("KR 10-2400890 B1", "publication", "KR-102400890-B1"),
    ("KR 20-0391315", "bare_publication", "KR-200391315"),
    ("JP2023-073241A", "publication", "JP-2023073241-A"),
    ("特開2023-073241", "bare_publication", "JP-2023073241"),
    ("JP 7507936 B1", "publication", "JP-7507936-B1"),
    ("JPH10-205411A", "publication", "JP-H10205411-A"),
    ("特開平10-205411", "bare_publication", "JP-H10205411"),
    ("WO2019/226123", "bare_publication", "WO-2019226123"),
    ("WO 03/032517", "bare_publication", "WO-03032517"),
    ("WO 99/24296", "bare_publication", "WO-9924296"),
    ("EP3630761B1", "publication", "EP-3630761-B1"),
    ("EP 3630761", "bare_publication", "EP-3630761"),
    ("CN110997668B", "publication", "CN-110997668-B"),
    ("CN 1038946A", "publication", "CN-1038946-A"),
    ("CN85100912B", "publication", "CN-85100912-B"),
    ("ZL201880047910.X", "application", "CN-201880047910"),
    ("ZL98106400.6", "application", "CN-98106400"),
]


@pytest.mark.parametrize(("raw", "key_type", "key"), OFFICIAL)
def test_official_formats(raw: str, key_type: str, key: str) -> None:
    p = parse(raw)
    assert (p.key_type, p.key) == (key_type, key)


@pytest.mark.parametrize(
    ("raw", "key_type", "key"),
    [
        ("CN-110997668-B", "publication", "CN-110997668-B"),  # Google form passes through
        ("cn-110997668-b", "publication", "CN-110997668-B"),
        ("CN-110997668", "bare_publication", "CN-110997668"),
        ("15/984,855", "serial", "15984855"),  # USPTO serial
        ("US 15/984855", "serial", "15984855"),
        ("15984855", "serial", "15984855"),  # bare 8 digits (validation v2, finding 7)
        ("  EP 3630761 B1 ", "publication", "EP-3630761-B1"),
        # CN application numbers in the forms found on CNIPA pages and in papers (validation 3 Dec)
        ("CN201880047910.X", "application", "CN-201880047910"),
        ("CN 201880047910.X", "application", "CN-201880047910"),
        ("201880047910.X", "application", "CN-201880047910"),
        ("ZL 2018 1 0047910.X", "application", "CN-201810047910"),
        ("CN201880047910", "application", "CN-201880047910"),
        ("ZL98106400.6", "application", "CN-98106400"),
        ("CN98106400.6", "application", "CN-98106400"),
        ("中国专利CN110997668B", "publication", "CN-110997668-B"),
        ("中国专利 ZL201880047910.X", "application", "CN-201880047910"),
        ("CN85100912", "bare_publication", "CN-85100912"),  # 8 digits without check character: old publication
        ("US-2017-0307297-A1", "publication", "US-2017307297-A1"),  # dashed pre-grant form
        ("KR 10-2021-0056449", "bare_publication", "KR-20210056449"),
    ],
)
def test_other_forms(raw: str, key_type: str, key: str) -> None:
    p = parse(raw)
    assert (p.key_type, p.key) == (key_type, key)


def test_tables() -> None:
    assert parse("CN110997668B").table == "publications_meta"
    assert parse("EP 3630761").table == "by_number"
    assert parse("ZL98106400.6").table == "by_application"
    assert parse("15/984,855").table == "by_serial"


def test_pct_application_number_refused_with_hint() -> None:
    with pytest.raises(InvalidNumber, match="WO publication number"):
        parse("PCT/US2018/033714")


@pytest.mark.parametrize("raw", ["", "12345", "hello world", "X" * 100, "CN-A-B"])
def test_bad_inputs(raw: str) -> None:
    with pytest.raises(InvalidNumber):
        parse(raw)


def test_bare() -> None:
    assert bare("CN-201880047910-A") == "CN-201880047910"
    assert bare("US-201815984855-A") == "US-201815984855"
