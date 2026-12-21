"""``Hours.plan_copy`` / ``Hours.copy`` and ``galaxy hours copy``.

Every write in this file is mocked with respx. Nothing here may ever reach
the production API.
"""

import json

import httpx
import pytest
from typer.testing import CliRunner

from get_connected_client.cli import app
from get_connected_client.exceptions import ReadOnlyError, ValidationFailedError
from get_connected_client.resources.hours import CopyKind

runner = CliRunner()

SOURCE = 5
TARGET = 6

INDIVIDUAL = {
    "id": "1",
    "user": {"id": "5"},
    "hour_hours": "2",
    "hour_date_start": "2024-01-01 09:00:00",
    "hour_status": "approved",
    "hour_location": "Shelter",
}
LINKED = {
    "id": "2",
    "user": {"id": "5"},
    "need": {"id": "30", "need_title": "Food Drive"},
    "hour_hours": "3",
    "hour_date_start": "2024-02-01 09:00:00",
    "hour_status": "approved",
}
STANDALONE = {
    "id": "3",
    "user": {"id": "5"},
    "need": {"id": "31", "need_title": "Coat Drive"},
    "hour_hours": "4",
    "hour_date_start": "2024-03-01 09:00:00",
    "hour_status": "pending",
    "hour_description": "sorting",
}
#: Need 30: the target (6) signed up as response 900. Need 31: only the source.
RESPONSES_30 = [
    {"id": "900", "user": {"id": "6"}},
    {"id": "901", "user": {"id": "5"}},
]
RESPONSES_31 = [{"id": "902", "user": {"id": "5"}}]


@pytest.fixture
def cli_env(monkeypatch):
    """Point the CLI's lazily-built client at the respx mock."""
    monkeypatch.setenv("GALAXY_API_URL", "https://api.test/api")


def mock_reads(api, source=None, target=None):
    """Mock both users' hours and the responses of the needs the source uses.

    The ``api`` fixture fails on a route nobody called, so only the needs
    that appear in the source hours are mocked. Returns the two needs' routes
    (``None`` for one that is not mocked).
    """
    hours = source if source is not None else [INDIVIDUAL, LINKED, STANDALONE]
    api.get(f"/users/{SOURCE}/hours").respond(json={"data": hours})
    api.get(f"/users/{TARGET}/hours").respond(json={"data": target or []})
    needs = {h["need"].get("id") for h in hours if h.get("need")}
    r30 = r31 = None
    if "30" in needs:
        r30 = api.get("/needs/30/responses").respond(json={"data": RESPONSES_30})
    if "31" in needs:
        r31 = api.get("/needs/31/responses").respond(json={"data": RESPONSES_31})
    return r30, r31


# --------------------------------------------------------------------------
# plan_copy
# --------------------------------------------------------------------------


def test_plan_copy_classifies_each_hour(client, api):
    mock_reads(api)
    plan = client.hours.plan_copy(SOURCE, TARGET)

    assert plan.source_user == SOURCE
    assert plan.target_user == TARGET
    assert plan.already_present == []
    assert [s.kind for s in plan.steps] == [
        CopyKind.INDIVIDUAL,
        CopyKind.LINKED,
        CopyKind.STANDALONE,
    ]
    individual, linked, standalone = (s.body for s in plan.steps)
    assert individual == {
        "hour_hours": "2",
        "hour_location": "Shelter",
        "hour_start": "2024-01-01 09:00:00",
        "hour_status": "approved",
        "user_id": "6",
    }
    assert linked == {
        "hour_hours": "3",
        "hour_start": "2024-02-01 09:00:00",
        "hour_status": "approved",
        "user_id": "6",
        "response_id": "900",
    }
    assert standalone == {
        "hour_hours": "4",
        "hour_start": "2024-03-01 09:00:00",
        "hour_status": "pending",
        "user_id": "6",
        "hour_description": "Need: Coat Drive — sorting",
    }


def test_plan_copy_standalone_without_original_description(client, api):
    bare = {k: v for k, v in STANDALONE.items() if k != "hour_description"}
    mock_reads(api, source=[bare])
    (step,) = client.hours.plan_copy(SOURCE, TARGET).steps
    assert step.body["hour_description"] == "Need: Coat Drive"


def test_plan_copy_need_without_title_uses_id(client, api):
    untitled = {**STANDALONE, "need": {"id": "31"}, "hour_description": None}
    mock_reads(api, source=[untitled])
    (step,) = client.hours.plan_copy(SOURCE, TARGET).steps
    assert step.body["hour_description"] == "Need: #31"


def test_plan_copy_skips_hours_target_already_has(client, api):
    twin = {**INDIVIDUAL, "id": "50", "user": {"id": "6"}}
    # Two identical source hours, one copy on the target: exactly one is copied.
    second = {**INDIVIDUAL, "id": "4"}
    mock_reads(api, source=[INDIVIDUAL, second], target=[twin])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    assert [h.id for h in plan.already_present] == [1]
    assert [s.source.id for s in plan.steps] == [4]


def test_plan_copy_carries_description_on_individual_and_linked(client, api):
    individual = {**INDIVIDUAL, "hour_description": "sorted cans"}
    linked = {**LINKED, "hour_description": "sorted cans"}
    mock_reads(api, source=[individual, linked])
    a, b = client.hours.plan_copy(SOURCE, TARGET).steps
    assert (a.kind, b.kind) == (CopyKind.INDIVIDUAL, CopyKind.LINKED)
    assert a.body["hour_description"] == "sorted cans"
    assert b.body["hour_description"] == "sorted cans"


def test_plan_copy_ignores_number_formatting_of_hours(client, api):
    twin = {**INDIVIDUAL, "id": "50", "user": {"id": "6"}, "hour_hours": "2.00"}
    mock_reads(api, source=[INDIVIDUAL], target=[twin])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    assert [h.id for h in plan.already_present] == [1]
    assert plan.steps == []


def test_plan_copy_need_without_id_is_standalone(client, api):
    odd = {**INDIVIDUAL, "need": {"need_title": "Mystery Drive"}}
    mock_reads(api, source=[odd])
    (step,) = client.hours.plan_copy(SOURCE, TARGET).steps
    assert step.kind == CopyKind.STANDALONE
    assert step.body["hour_description"] == "Need: Mystery Drive"


def test_plan_copy_fetches_responses_once_per_need(client, api):
    another = {**LINKED, "id": "8", "hour_date_start": "2024-02-02 09:00:00"}
    r30, _ = mock_reads(api, source=[LINKED, another])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    assert [s.kind for s in plan.steps] == [CopyKind.LINKED, CopyKind.LINKED]
    assert r30.call_count == 1


def test_plan_copy_never_carries_source_response_id(client, api):
    mock_reads(api, source=[STANDALONE])
    (step,) = client.hours.plan_copy(SOURCE, TARGET).steps
    assert "response_id" not in step.body


def test_plan_copy_same_user_is_refused(client, api):
    with pytest.raises(ValueError):
        client.hours.plan_copy(SOURCE, SOURCE)
    assert not api.calls


def test_plan_copy_works_read_only(client, api, monkeypatch):
    monkeypatch.setenv("GALAXY_READ_ONLY", "true")
    mock_reads(api)
    assert len(client.hours.plan_copy(SOURCE, TARGET).steps) == 3


def test_plan_copy_empty_source(client, api):
    api.get(f"/users/{SOURCE}/hours").respond(status_code=404)
    api.get(f"/users/{TARGET}/hours").respond(status_code=404)
    plan = client.hours.plan_copy(SOURCE, TARGET)
    assert plan.steps == [] and plan.already_present == []
