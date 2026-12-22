"""``Hours.plan_copy`` / ``Hours.copy`` and ``galaxy hours copy``.

Every write in this file is mocked with respx. Nothing here may ever reach
the production API.
"""

import json

import httpx
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from get_connected_client.cli import app
from get_connected_client.exceptions import ReadOnlyError, ValidationFailedError
from get_connected_client.resources.hours import CopyKind, DescriptionCheck, _new_id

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
        "hour_hours": 2,
        "hour_location": "Shelter",
        "hour_start": "2024-01-01 09:00:00",
        "hour_status": "approved",
        "user_id": 6,
    }
    assert linked == {
        "hour_hours": 3,
        "hour_start": "2024-02-01 09:00:00",
        "hour_status": "approved",
        "user_id": 6,
        "response_id": 900,
    }
    assert standalone == {
        "hour_hours": 4,
        "hour_start": "2024-03-01 09:00:00",
        "hour_status": "pending",
        "user_id": 6,
        "hour_description": "Need: Coat Drive - sorting",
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


def test_plan_copy_match_ignores_status(client, api):
    twin = {**INDIVIDUAL, "id": "50", "user": {"id": "6"}, "hour_status": "pending"}
    mock_reads(api, source=[INDIVIDUAL], target=[twin])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    assert [h.id for h in plan.already_present] == [1]
    assert plan.steps == []


def test_plan_copy_skips_denied(client, api):
    denied = {**INDIVIDUAL, "id": "9", "hour_status": "Denied"}
    mock_reads(api, source=[denied, LINKED])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    assert [h.id for h in plan.denied] == [9]
    assert [s.source.id for s in plan.steps] == [2]


def test_plan_copy_denied_does_not_consume_twin(client, api):
    twin = {**INDIVIDUAL, "id": "50", "user": {"id": "6"}}
    denied = {**INDIVIDUAL, "id": "9", "hour_status": "denied"}
    mock_reads(api, source=[denied, INDIVIDUAL], target=[twin])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    assert [h.id for h in plan.denied] == [9]
    assert [h.id for h in plan.already_present] == [1]
    assert plan.steps == []


def test_plan_copy_carries_description_on_individual_and_linked(client, api):
    individual = {**INDIVIDUAL, "hour_description": "sorted cans"}
    linked = {**LINKED, "hour_description": "sorted cans"}
    mock_reads(api, source=[individual, linked])
    a, b = client.hours.plan_copy(SOURCE, TARGET).steps
    assert (a.kind, b.kind) == (CopyKind.INDIVIDUAL, CopyKind.LINKED)
    assert a.body["hour_description"] == "sorted cans"
    assert b.body["hour_description"] == "sorted cans"


def test_plan_copy_trims_description_to_the_api_limit(client, api):
    long = {**STANDALONE, "hour_description": "x" * 300}
    plain = {**INDIVIDUAL, "hour_description": "y" * 300}
    mock_reads(api, source=[long, plain])
    standalone, individual = client.hours.plan_copy(SOURCE, TARGET).steps
    assert len(standalone.body["hour_description"]) == 255
    assert standalone.body["hour_description"].startswith("Need: Coat Drive - xxx")
    assert individual.body["hour_description"] == "y" * 255


def test_copy_checks_the_trimmed_description(client, api):
    """The re-read is compared with what was sent, not the longer original."""
    mock_reads(api, source=[{**STANDALONE, "hour_description": "x" * 300}])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    sent = plan.steps[0].body["hour_description"]
    api.post("/hours").respond(json={"data": {"id": "100"}})
    api.get("/hours/100").respond(
        json={"data": {"id": "100", "hour_description": sent}}
    )
    (result,) = client.hours.copy(plan)
    assert result.description_check is DescriptionCheck.KEPT


def test_plan_copy_carries_groups(client, api):
    grouped = {**INDIVIDUAL, "groups": [{"id": "9", "group_title": "Rotary"}]}
    mock_reads(api, source=[grouped])
    (step,) = client.hours.plan_copy(SOURCE, TARGET).steps
    assert step.body["group_ids"] == [9]


def test_plan_copy_hour_without_a_start(client, api):
    undated = {k: v for k, v in INDIVIDUAL.items() if k != "hour_date_start"}
    mock_reads(api, source=[undated])
    (step,) = client.hours.plan_copy(SOURCE, TARGET).steps
    assert "hour_start" not in step.body


def test_plan_copy_drops_a_blank_number(client, api):
    mock_reads(api, source=[{**INDIVIDUAL, "hour_miles": ""}])
    (step,) = client.hours.plan_copy(SOURCE, TARGET).steps
    assert "hour_miles" not in step.body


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


# --------------------------------------------------------------------------
# copy
# --------------------------------------------------------------------------


def created(id_, **extra):
    return httpx.Response(201, json={"data": {"id": str(id_), **extra}})


def test_copy_posts_every_step_in_order(client, api):
    mock_reads(api)
    plan = client.hours.plan_copy(SOURCE, TARGET)
    post = api.post("/hours").mock(
        side_effect=[created(100), created(101), created(102)]
    )
    api.get("/hours/102").respond(
        json={"data": {"id": "102", "hour_description": "Need: Coat Drive - sorting"}}
    )

    results = client.hours.copy(plan)

    sent = [json.loads(call.request.content) for call in post.calls]
    assert sent == [step.body for step in plan.steps]
    assert [r.created_id for r in results] == [100, 101, 102]
    assert all(r.error is None for r in results)
    assert [r.description_check for r in results] == [
        None,
        None,
        DescriptionCheck.KEPT,
    ]


def test_copy_only_refetches_standalone(client, api):
    mock_reads(api, source=[INDIVIDUAL, LINKED])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    api.post("/hours").mock(side_effect=[created(100), created(101)])
    results = client.hours.copy(plan)
    assert all(r.description_check is None for r in results)
    assert not any(
        c.request.url.path.endswith(("/hours/100", "/hours/101")) for c in api.calls
    )


def test_copy_flags_dropped_description(client, api):
    mock_reads(api, source=[STANDALONE])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    api.post("/hours").mock(side_effect=[created(102)])
    api.get("/hours/102").respond(json={"data": {"id": "102", "hour_description": ""}})
    (result,) = client.hours.copy(plan)
    assert result.error is None
    assert result.description_check is DescriptionCheck.DROPPED


def test_copy_flags_unverified_description_when_no_id(client, api):
    mock_reads(api, source=[STANDALONE])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    api.post("/hours").respond(status_code=201)
    (result,) = client.hours.copy(plan)
    assert result.created_id is None
    assert result.description_check is DescriptionCheck.UNVERIFIED


def test_copy_flags_unverified_description_when_refetch_fails(client, api):
    mock_reads(api, source=[STANDALONE])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    api.post("/hours").mock(side_effect=[created(102)])
    api.get("/hours/102").respond(status_code=404)
    (result,) = client.hours.copy(plan)
    assert result.error is None
    assert result.description_check is DescriptionCheck.UNVERIFIED


def test_copy_failed_step_has_no_description_check(client, api):
    mock_reads(api, source=[STANDALONE])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    api.post("/hours").respond(422, json={"message": "bad"})
    (result,) = client.hours.copy(plan)
    assert result.error is not None
    assert result.description_check is None


def test_copy_continues_past_a_failure(client, api):
    mock_reads(api, source=[INDIVIDUAL, LINKED])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    post = api.post("/hours").mock(
        side_effect=[
            httpx.Response(422, json={"message": "The given data was invalid."}),
            created(101),
        ]
    )
    first, second = client.hours.copy(plan)
    assert post.call_count == 2
    assert isinstance(first.error, ValidationFailedError)
    assert first.created is None
    assert second.error is None and second.created_id == 101


def test_copy_read_only_blocks_before_any_post(client, api, monkeypatch):
    mock_reads(api)
    plan = client.hours.plan_copy(SOURCE, TARGET)
    # No POST route is mocked: the fixture fails any mocked route left
    # uncalled, and an unmocked POST would raise.
    monkeypatch.setenv("GALAXY_READ_ONLY", "true")
    with pytest.raises(ReadOnlyError):
        client.hours.copy(plan)
    assert not any(c.request.method == "POST" for c in api.calls)


@pytest.mark.parametrize(
    ("created_value", "expected"),
    [({"id": "5"}, 5), ({"id": "abc"}, None), ({}, None), (None, None)],
)
def test_new_id(created_value, expected):
    assert _new_id(created_value) == expected


def test_copy_survives_unparseable_create_response(client, api):
    mock_reads(api, source=[INDIVIDUAL, LINKED])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    api.post("/hours").mock(
        side_effect=[
            httpx.Response(201, json={"data": {"id": "100", "user": "not-an-object"}}),
            created(101),
        ]
    )
    first, second = client.hours.copy(plan)
    assert isinstance(first.error, ValidationError)
    assert second.error is None and second.created_id == 101


def test_copy_ignores_whitespace_when_checking_description(client, api):
    mock_reads(api, source=[STANDALONE])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    api.post("/hours").mock(side_effect=[created(102)])
    api.get("/hours/102").respond(
        json={
            "data": {"id": "102", "hour_description": " Need: Coat Drive  - sorting\n"}
        }
    )
    (result,) = client.hours.copy(plan)
    assert result.description_check is DescriptionCheck.KEPT


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def posts(api):
    return [c for c in api.calls if c.request.method == "POST"]


def test_cli_copy_dry_run_makes_no_writes(api, cli_env):
    mock_reads(api)
    result = runner.invoke(app, ["--json", "hours", "copy", "5", "6", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert not posts(api)
    plan = json.loads(result.stdout)
    assert plan["source_user"] == 5 and plan["target_user"] == 6
    assert [s["kind"] for s in plan["steps"]] == ["individual", "linked", "standalone"]
    assert plan["steps"][1]["body"]["response_id"] == 900
    assert plan["already_present"] == []
    assert plan["results"] is None


def test_cli_copy_table_dry_run(api, cli_env):
    mock_reads(api)
    result = runner.invoke(app, ["hours", "copy", "5", "6", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Food Drive" in result.output
    assert "standalone" in result.output
    assert not posts(api)


def test_cli_copy_declined_makes_no_writes(api, cli_env):
    mock_reads(api)
    result = runner.invoke(app, ["hours", "copy", "5", "6"], input="n\n")
    assert result.exit_code != 0
    assert not posts(api)
    assert "POST /hours" in result.output


def test_cli_copy_json_without_yes_shows_plan_on_stderr(api, cli_env):
    mock_reads(api)
    result = runner.invoke(app, ["--json", "hours", "copy", "5", "6"], input="n\n")
    assert result.exit_code != 0
    assert "Food Drive" in result.stderr
    assert not posts(api)


def test_cli_copy_runs_and_reports(api, cli_env):
    mock_reads(api)
    api.post("/hours").mock(side_effect=[created(100), created(101), created(102)])
    api.get("/hours/102").respond(
        json={"data": {"id": "102", "hour_description": "Need: Coat Drive - sorting"}}
    )
    result = runner.invoke(app, ["--json", "--yes", "hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    out = json.loads(result.stdout)
    rows = out["results"]
    assert [r["new_id"] for r in rows] == [100, 101, 102]
    assert all(r["error"] is None for r in rows)
    assert [r["description_check"] for r in rows] == [None, None, "kept"]
    assert len(out["steps"]) == 3


def test_cli_copy_table_shows_created(api, cli_env):
    mock_reads(api, source=[INDIVIDUAL])
    api.post("/hours").mock(side_effect=[created(100)])
    result = runner.invoke(app, ["--yes", "hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    assert "created" in result.stdout


def test_cli_copy_denied_not_posted_and_listed(api, cli_env):
    denied = {**INDIVIDUAL, "id": "9", "hour_status": "denied"}
    mock_reads(api, source=[denied, LINKED])
    post = api.post("/hours").mock(side_effect=[created(101)])
    result = runner.invoke(app, ["--json", "--yes", "hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["denied"] == [9]
    assert post.call_count == 1


def test_cli_copy_table_lists_denied(api, cli_env):
    denied = {**INDIVIDUAL, "id": "9", "hour_status": "denied"}
    mock_reads(api, source=[denied])
    result = runner.invoke(app, ["hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    assert "Denied, not copied: 9" in result.stderr


def test_cli_copy_run_lists_already_present(api, cli_env):
    twin = {**INDIVIDUAL, "id": "50", "user": {"id": "6"}}
    mock_reads(api, source=[INDIVIDUAL, LINKED], target=[twin])
    api.post("/hours").mock(side_effect=[created(101)])
    result = runner.invoke(app, ["--json", "--yes", "hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    out = json.loads(result.stdout)
    assert out["already_present"] == [1]
    assert [r["new_id"] for r in out["results"]] == [101]


def test_cli_copy_failure_exits_1(api, cli_env):
    mock_reads(api, source=[INDIVIDUAL, LINKED])
    api.post("/hours").mock(
        side_effect=[httpx.Response(422, json={"message": "bad"}), created(101)]
    )
    result = runner.invoke(app, ["--json", "--yes", "hours", "copy", "5", "6"])
    assert result.exit_code == 1
    rows = json.loads(result.stdout)["results"]
    assert rows[0]["error"] and rows[1]["new_id"] == 101


def test_cli_copy_unreadable_response_message(api, cli_env):
    mock_reads(api, source=[INDIVIDUAL])
    api.post("/hours").mock(
        side_effect=[
            httpx.Response(201, json={"data": {"id": "100", "user": "not-an-object"}})
        ]
    )
    result = runner.invoke(app, ["--yes", "hours", "copy", "5", "6"])
    assert result.exit_code == 1
    assert "response unreadable" in result.stdout
    assert "validation error" not in result.stdout


def test_cli_copy_dropped_description_warns(api, cli_env):
    mock_reads(api, source=[STANDALONE])
    api.post("/hours").mock(side_effect=[created(102)])
    api.get("/hours/102").respond(json={"data": {"id": "102"}})
    result = runner.invoke(app, ["--yes", "hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    assert "did not keep its hour_description" in result.stderr


def test_cli_copy_unverified_description_warns(api, cli_env):
    mock_reads(api, source=[STANDALONE])
    api.post("/hours").mock(side_effect=[created(102)])
    api.get("/hours/102").respond(status_code=404)
    result = runner.invoke(app, ["--yes", "hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    assert "could not confirm hour 102" in result.stderr
    assert "did not keep" not in result.stderr


def test_cli_copy_nothing_to_copy(api, cli_env):
    twin = {**INDIVIDUAL, "id": "50", "user": {"id": "6"}}
    mock_reads(api, source=[INDIVIDUAL], target=[twin])
    result = runner.invoke(app, ["hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    assert "nothing to copy" in result.stderr
    assert "Already on the target" in result.stderr
    assert "source_id" not in result.stdout
    assert not posts(api)


def test_cli_copy_nothing_to_copy_json(api, cli_env):
    mock_reads(api, source=[])
    result = runner.invoke(app, ["--json", "hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    out = json.loads(result.stdout)
    assert out["steps"] == [] and out["results"] is None


def test_cli_copy_same_user_is_usage_error(api, cli_env):
    result = runner.invoke(app, ["hours", "copy", "5", "5"])
    assert result.exit_code == 2
    assert not api.calls
