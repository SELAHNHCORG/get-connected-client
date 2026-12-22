"""The pure date arithmetic behind ``galaxy hours update``."""

import pytest

from get_connected_client.cli import _times


@pytest.mark.parametrize(
    ("text", "normal"),
    [
        ("2024-03-02 08:00:00", "2024-03-02 08:00:00"),
        ("2024-03-02 08:00", "2024-03-02 08:00:00"),
        ("2024-03-02T08:00:05", "2024-03-02 08:00:05"),
        ("2024-03-02T08:00", "2024-03-02 08:00:00"),
        ("2024-03-02", "2024-03-02 00:00:00"),
        (" 2024-03-02 08:00 ", "2024-03-02 08:00:00"),
    ],
)
def test_parse_time_accepts(text, normal):
    assert _times.format_time(_times.parse_time(text)) == normal


@pytest.mark.parametrize(
    "value",
    [
        "",
        "   ",
        "tomorrow",
        "2024-03-02 08:00:00Z",
        "2024-03-02 08:00:00+00:00",
        "2024-03-02T08:00-0500",
        "2024-03-02 08",
        "2024-03-02 08:00:00.5",
        "2024-03-02 24:00",
        "2024-13-02 08:00",
        "20240302",
        "2024-W10-1",
        None,
        20240302,
    ],
)
def test_parse_time_rejects(value):
    assert _times.parse_time(value) is None


#: A record from 08:00 to 11:30 that counts 3 hours (a half-hour break).
STORED = ("2024-03-01 08:00:00", "2024-03-01 11:30:00", "3.00")


@pytest.mark.parametrize(
    ("fields", "stored", "expected"),
    [
        pytest.param(
            {"hour_date_start": "2024-03-01 08:00", "hour_hours": "3"},
            STORED,
            (False, None),
            id="neither-changes",
        ),
        pytest.param(
            {"hour_date_start": "2024-03-02 08:00:00"},
            STORED,
            (True, "2024-03-02 11:30:00"),
            id="start-only-keeps-the-span",
        ),
        pytest.param(
            {"hour_date_start": "2024-03-02 08:00:00", "hour_hours": 3},
            STORED,
            (True, "2024-03-02 11:30:00"),
            id="start-with-same-hours",
        ),
        pytest.param(
            {"hour_date_start": "2024-03-02 08:00:00"},
            (STORED[0], None, "3.00"),
            (True, "2024-03-02 11:00:00"),
            id="no-stored-end",
        ),
        pytest.param(
            {"hour_date_start": "2024-03-02 08:00:00"},
            (STORED[0], "0000-00-00 00:00:00", "3.00"),
            (True, "2024-03-02 11:00:00"),
            id="unusable-stored-end",
        ),
        pytest.param(
            {"hour_hours": "2"},
            STORED,
            (True, "2024-03-01 10:00:00"),
            id="hours",
        ),
        pytest.param(
            {"hour_date_start": "2024-03-02 08:00:00", "hour_hours": "2"},
            STORED,
            (True, "2024-03-02 10:00:00"),
            id="start-and-hours",
        ),
        pytest.param(
            {"hour_date_start": "2024-03-02 08:00:00+00:00"},
            STORED,
            (True, None),
            id="offset",
        ),
        pytest.param(
            {"hour_hours": "1.3333"},
            STORED,
            (True, "2024-03-01 09:20:00"),
            id="rounded-to-the-second",
        ),
        pytest.param({"hour_hours": "lots"}, STORED, (True, None), id="bad-hours"),
        pytest.param({"hour_hours": "sNaN"}, STORED, (True, None), id="snan"),
        pytest.param({"hour_hours": "1e99"}, STORED, (True, None), id="overflow"),
        pytest.param({"hour_hours": "1e999999"}, STORED, (True, None), id="infinite"),
        pytest.param(
            {"hour_hours": "2"}, (None, None, "3"), (True, None), id="no-start"
        ),
        pytest.param(
            {"hour_date_start": "9999-12-31 23:00:00"},
            STORED,
            (True, None),
            id="end-past-the-last-date",
        ),
    ],
)
def test_merged_end(fields, stored, expected):
    assert _times.merged_end(fields, *stored) == expected


@pytest.mark.parametrize(
    ("fields", "end"),
    [
        (
            {"hour_date_start": "2024-03-02 08:00", "hour_hours": "2"},
            "2024-03-02 10:00:00",
        ),
        ({"hour_date_start": "2024-03-02 08:00"}, None),
        ({"hour_hours": "2"}, None),
    ],
)
def test_replaced_end(fields, end):
    assert _times.replaced_end(fields) == end
