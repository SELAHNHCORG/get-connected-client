"""Events + hours resources and ``galaxy events``/``galaxy hours`` CLI.

Every write in this file is mocked with respx. Nothing here may ever reach
the production API.
"""

import inspect
import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from get_connected_client.cli import app
from get_connected_client.models.events import Event
from get_connected_client.models.hours import Hour
from get_connected_client.resources.events import Events
from get_connected_client.resources.hours import Hours

from .conftest import NOT_ENDPOINTS


runner = CliRunner()

EVENT_ROW = {
    "id": "42",
    "domain_id": "1",
    "event_title": "Volunteer Fair",
    "event_date_start": "2024-03-01 08:00:00",
    "event_location": "Community Center",
}

HOUR_ROW = {
    "id": "7",
    "domain_id": "1",
    "hour_hours": "3",
    "hour_date_start": "2024-03-01 08:00:00",
    "hour_status": "approved",
}


@pytest.fixture
def cli_env(monkeypatch):
    """Point the CLI's lazily-built client at the respx mock."""
    monkeypatch.setenv("GALAXY_API_URL", "https://api.test/api")


# --------------------------------------------------------------------------
# models
# --------------------------------------------------------------------------


def test_event_model_fields():
    event = Event.model_validate(EVENT_ROW)
    assert event.id == 42
    assert event.event_title == "Volunteer Fair"
    # every documented field exists, ids coerced from the API's strings
    for field in (
        "domain_id",
        "event_area",
        "event_area_id",
        "event_description",
        "event_location",
        "event_address",
        "event_address2",
        "event_city",
        "event_state",
        "event_postal",
        "event_email",
        "event_rsvp",
        "event_date_start",
        "event_date_end",
        "event_all_day",
        "event_comments",
        "tags",
        "created_at",
        "updated_at",
    ):
        assert field in Event.model_fields
    assert len(Event.model_fields) == 26


def test_event_nested_fields_parse():
    event = Event.model_validate({"id": "1", "tags": [{"id": "1", "name": "Outdoors"}]})
    assert event.tags[0].name == "Outdoors"


def test_event_to_request_renames_tags(client):
    event = Event.model_validate(
        {
            **EVENT_ROW,
            "tags": [
                {"id": "1", "name": "Fair"},
                {"id": "2", "name": "Family"},
                {"id": "3", "name": ""},
            ],
            "updated_at": "2024-01-01 00:00:00",
        }
    )
    assert Events(client).to_request(event) == {
        "event_title": "Volunteer Fair",
        "event_date_start": "2024-03-01 08:00:00",
        "event_location": "Community Center",
        "tags": ["Fair", "Family"],
    }


def test_event_to_request_without_tags(client):
    """No tags on the read object -- no tags key, not an empty list."""
    body = Events(client).to_request(Event.model_validate(EVENT_ROW))
    assert "tags" not in body


def test_event_to_request_sends_event_area_id_as_a_number(client):
    """event_area_id is `type: integer` on the PUT."""
    body = Events(client).to_request(
        Event.model_validate({**EVENT_ROW, "event_area": "agency", "event_area_id": 9})
    )
    assert body["event_area_id"] == 9


def test_event_patch_leaves_tags_alone(client, api):
    api.get("/events/42").respond(
        json={"data": {**EVENT_ROW, "tags": [{"id": "1", "name": "Fair"}]}}
    )
    route = api.put("/events/42").respond(json={"data": EVENT_ROW})
    Events(client).patch(42, event_location="Town Hall")
    assert json.loads(route.calls.last.request.content) == {
        "event_title": "Volunteer Fair",
        "event_date_start": "2024-03-01 08:00:00",
        "event_location": "Town Hall",
    }


# Hour's fields are already covered by Task 8's model tests; only the wire
# mapping for CRUD is retested here.


def test_hour_to_request_matches_the_put_schema(client):
    hour = Hour.model_validate(
        {
            **HOUR_ROW,
            "user": {"id": "5", "user_fname": "Ada"},
            "need": {"id": "42", "need_title": "Park Cleanup"},
            "groups": [{"id": "9", "group_title": "Rotary"}, {"group_title": "No id"}],
            "hour_date_end": "2024-03-01 11:00:00",
            "hour_description": "Raking",
            "hour_type": "need",
        }
    )
    assert Hours(client).to_request(hour) == {
        "hour_hours": 3,
        "hour_status": "approved",
        "hour_start": "2024-03-01 08:00:00",
        "hour_date_start": "2024-03-01 08:00:00",
        "hour_date_end": "2024-03-01 11:00:00",
        "hour_description": "Raking",
    }


def test_hour_to_request_without_nested_objects(client):
    assert Hours(client).to_request(Hour.model_validate(HOUR_ROW)) == {
        "hour_hours": 3,
        "hour_status": "approved",
        "hour_start": "2024-03-01 08:00:00",
        "hour_date_start": "2024-03-01 08:00:00",
    }


def test_hour_to_request_without_hour_date_start(client):
    """No ``hour_date_start`` on the read object -- no ``hour_start`` key."""
    row = {k: v for k, v in HOUR_ROW.items() if k != "hour_date_start"}
    body = Hours(client).to_request(Hour.model_validate(row))
    assert "hour_start" not in body


def test_hour_patch_sends_only_the_changes(client, api):
    api.get("/hours/7").respond(
        json={"data": {**HOUR_ROW, "user": {"id": "5"}, "groups": {"id": "9"}}}
    )
    route = api.put("/hours/7").respond(json={"data": HOUR_ROW})
    Hours(client).patch(7, hour_status="denied")
    assert json.loads(route.calls.last.request.content) == {"hour_status": "denied"}


# --------------------------------------------------------------------------
# resource: URL + verb mapping -- events
# --------------------------------------------------------------------------


def test_events_crud(client, api):
    api.get("/events/42").respond(json={"data": EVENT_ROW})
    assert Events(client).get(42).event_title == "Volunteer Fair"

    created = api.post("/events").respond(json={"data": EVENT_ROW})
    assert Events(client).create(event_title="Volunteer Fair").id == 42
    assert json.loads(created.calls.last.request.content) == {
        "event_title": "Volunteer Fair"
    }

    updated = api.put("/events/42").respond(json={})
    Events(client).update(42, event_title="Fall Fair")
    assert json.loads(updated.calls.last.request.content) == {
        "event_title": "Fall Fair"
    }

    removed = api.delete("/events/42").respond(status_code=204)
    Events(client).delete(42)
    assert removed.called


def test_events_rsvps(client, api):
    api.get("/events/42/rsvp").respond(
        json={"data": [{"user_id": "4", "status": "yes"}]}
    )
    (rsvp,) = Events(client).rsvps(42)
    assert (rsvp.user_id, rsvp.status) == (4, "yes")


def test_events_rsvps_404_is_empty(client, api):
    api.get("/events/42/rsvp").respond(status_code=404)
    assert Events(client).rsvps(42) == []


def test_client_attaches_events_namespace(client):
    assert isinstance(client.events, Events)


def test_events_covers_every_spec_operation():
    """Keep the class docstring's "6 operations" claim from going stale."""
    endpoints = {
        name
        for name, member in inspect.getmembers(Events, inspect.isfunction)
        if not name.startswith("_") and name not in NOT_ENDPOINTS
    }
    assert len(endpoints) == 6


_COVERED_EVENTS_PATHS = {"/events", "/events/{id}", "/events/{id}/rsvp"}


def test_events_covers_every_spec_path():
    """Guard the class docstring's "3 of 3 paths" claim against spec drift."""
    spec_path = Path(__file__).resolve().parent.parent / "doc" / "api.yml"
    spec = yaml.safe_load(spec_path.read_text())
    spec_events_paths = {
        path
        for path in spec["paths"]
        if path == "/events" or path.startswith("/events/")
    }
    assert _COVERED_EVENTS_PATHS <= spec_events_paths, (
        "a covered path no longer exists in the spec"
    )
    assert spec_events_paths - _COVERED_EVENTS_PATHS == set()


# --------------------------------------------------------------------------
# resource: URL + verb mapping -- hours
# --------------------------------------------------------------------------


def test_hours_crud(client, api):
    api.get("/hours/7").respond(json={"data": HOUR_ROW})
    assert Hours(client).get(7).hour_hours == "3"

    created = api.post("/hours").respond(json={"data": HOUR_ROW})
    assert Hours(client).create(hour_hours="3", hour_status="approved").id == 7
    assert json.loads(created.calls.last.request.content) == {
        "hour_hours": 3,
        "hour_status": "approved",
    }

    updated = api.put("/hours/7").respond(json={})
    Hours(client).update(7, hour_status="denied")
    assert json.loads(updated.calls.last.request.content) == {"hour_status": "denied"}

    removed = api.delete("/hours/7").respond(status_code=204)
    Hours(client).delete(7)
    assert removed.called


def test_hours_list_show_inactive_is_sent(client, api):
    route = api.get("/hours").respond(json={"data": [HOUR_ROW]})
    rows = list(Hours(client).list(show_inactive=True))
    assert isinstance(rows[0], Hour)
    params = route.calls.last.request.url.params
    assert params["show_inactive"] == "Yes"
    assert params["per_page"] == "150"


def test_hours_create_body_explicit_fields(client, api):
    """Explicit create() kwargs land on the correct hourRequestSchema field
    names."""
    route = api.post("/hours").respond(json={"data": HOUR_ROW})
    Hours(client).create(
        user_id=4,
        response_id=9,
        hour_hours="3",
        hour_miles="10",
        hour_start="2024-03-01 08:00:00",
        hour_status="approved",
    )
    assert json.loads(route.calls.last.request.content) == {
        "user_id": 4,
        "response_id": 9,
        "hour_hours": 3,
        "hour_miles": 10,
        "hour_start": "2024-03-01 08:00:00",
        "hour_status": "approved",
    }


def test_client_attaches_hours_namespace(client):
    assert isinstance(client.hours, Hours)


def test_hours_covers_every_spec_operation():
    """Keep the class docstring's "5 operations" claim from going stale."""
    endpoints = {
        name
        for name, member in inspect.getmembers(Hours, inspect.isfunction)
        if not name.startswith("_") and name not in NOT_ENDPOINTS
    }
    assert len(endpoints) == 5


_COVERED_HOURS_PATHS = {"/hours", "/hours/{id}"}


def test_hours_covers_every_spec_path():
    """Guard the class docstring's "2 of 2 paths" claim against spec drift."""
    spec_path = Path(__file__).resolve().parent.parent / "doc" / "api.yml"
    spec = yaml.safe_load(spec_path.read_text())
    spec_hours_paths = {
        path for path in spec["paths"] if path == "/hours" or path.startswith("/hours/")
    }
    assert _COVERED_HOURS_PATHS <= spec_hours_paths, (
        "a covered path no longer exists in the spec"
    )
    assert spec_hours_paths - _COVERED_HOURS_PATHS == set()


# --------------------------------------------------------------------------
# CLI -- events
# --------------------------------------------------------------------------


def test_cli_events_list_json(api, cli_env):
    api.get("/events").respond(json={"data": [EVENT_ROW]})
    result = runner.invoke(app, ["--json", "events", "list"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)[0]["event_title"] == "Volunteer Fair"


@pytest.mark.parametrize(
    ("flag", "expected"),
    [(None, None), ("--show-inactive", "Yes"), ("--no-show-inactive", None)],
)
def test_cli_events_show_inactive_is_sent_only_when_on(api, cli_env, flag, expected):
    """Only --show-inactive sends it: /needs reads "No" as on."""
    route = api.get("/events").respond(json={"data": [EVENT_ROW]})
    result = runner.invoke(app, ["events", "list", *([flag] if flag else [])])
    assert result.exit_code == 0, result.output
    params = route.calls.last.request.url.params
    assert params.get("show_inactive") == expected
    assert params["per_page"] == "150"


def test_cli_events_rsvps(api, cli_env):
    api.get("/events/42/rsvp").respond(
        json={"data": [{"user_id": "4", "user_fname": "Ada", "status": "yes"}]}
    )
    result = runner.invoke(app, ["--json", "events", "rsvps", "42"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)[0]["status"] == "yes"


def test_cli_events_get(api, cli_env):
    api.get("/events/42").respond(json={"data": EVENT_ROW})
    result = runner.invoke(app, ["events", "get", "42"])
    assert result.exit_code == 0, result.output
    assert "Volunteer Fair" in result.output


def test_cli_events_create_declined_makes_no_request(api, cli_env):
    # No route is registered on purpose: a request would not merely fail the
    # `api.calls` assertion, it would have nothing to answer it.
    result = runner.invoke(
        app, ["events", "create", "--title", "Volunteer Fair"], input="n\n"
    )
    assert result.exit_code != 0
    assert not api.calls


def test_cli_events_create_confirmed(api, cli_env):
    route = api.post("/events").respond(json={"data": EVENT_ROW})
    result = runner.invoke(
        app,
        [
            "--yes",
            "events",
            "create",
            "--title",
            "Volunteer Fair",
            "--description",
            "Come meet the agencies",
        ],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(route.calls.last.request.content) == {
        "event_title": "Volunteer Fair",
        "event_description": "Come meet the agencies",
    }


def test_cli_events_update_merges_data(api, cli_env):
    api.get("/events/42").respond(json={"data": EVENT_ROW})
    route = api.put("/events/42").respond(json={"data": EVENT_ROW})
    result = runner.invoke(
        app,
        [
            "--yes",
            "events",
            "update",
            "42",
            "--title",
            "Volunteer Fair",
            "--data",
            '{"event_location":"Town Hall"}',
        ],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(route.calls.last.request.content) == {
        "event_title": "Volunteer Fair",
        "event_date_start": "2024-03-01 08:00:00",
        "event_location": "Town Hall",
    }


def test_cli_events_delete_declined_makes_no_request(api, cli_env):
    result = runner.invoke(app, ["events", "delete", "42"], input="n\n")
    assert result.exit_code != 0
    assert not api.calls


def test_cli_events_delete_confirmed(api, cli_env):
    route = api.delete("/events/42").respond(status_code=204)
    result = runner.invoke(app, ["events", "delete", "42"], input="y\n")
    assert result.exit_code == 0, result.output
    assert route.called


def test_cli_events_write_emits_json(api, cli_env):
    route = api.delete("/events/42").respond(status_code=204)
    result = runner.invoke(app, ["--json", "--yes", "events", "delete", "42"])
    assert result.exit_code == 0, result.output
    assert route.called
    assert json.loads(result.output) == {"ok": True}


def test_cli_events_help_lists_every_command():
    out = runner.invoke(app, ["events", "--help"]).output
    for command in ("list", "get", "create", "update", "delete", "rsvps"):
        assert command in out


# --------------------------------------------------------------------------
# CLI -- hours
# --------------------------------------------------------------------------


def test_cli_hours_list_json(api, cli_env):
    api.get("/hours").respond(json={"data": [HOUR_ROW]})
    result = runner.invoke(app, ["--json", "hours", "list"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)[0]["hour_status"] == "approved"


@pytest.mark.parametrize(
    "flag,expected",
    [(None, None), ("--show-inactive", "Yes"), ("--no-show-inactive", None)],
)
def test_cli_hours_show_inactive_is_sent_only_when_on(api, cli_env, flag, expected):
    """Only --show-inactive sends it: /needs reads "No" as on."""
    route = api.get("/hours").respond(json={"data": [HOUR_ROW]})
    result = runner.invoke(app, ["hours", "list", *([flag] if flag else [])])
    assert result.exit_code == 0, result.output
    params = route.calls.last.request.url.params
    if expected is None:
        assert "show_inactive" not in params
    else:
        assert params["show_inactive"] == expected


def test_cli_hours_get(api, cli_env):
    api.get("/hours/7").respond(json={"data": HOUR_ROW})
    result = runner.invoke(app, ["hours", "get", "7"])
    assert result.exit_code == 0, result.output
    assert "approved" in result.output


def test_cli_hours_create_declined_makes_no_request(api, cli_env):
    result = runner.invoke(
        app, ["hours", "create", "--hours", "3", "--status", "approved"], input="n\n"
    )
    assert result.exit_code != 0
    assert not api.calls


def test_cli_hours_create_confirmed(api, cli_env):
    route = api.post("/hours").respond(json={"data": HOUR_ROW})
    result = runner.invoke(
        app,
        [
            "--yes",
            "hours",
            "create",
            "--user-id",
            "4",
            "--response-id",
            "9",
            "--hours",
            "3",
            "--miles",
            "10",
            "--start",
            "2024-03-01 08:00:00",
            "--status",
            "approved",
        ],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(route.calls.last.request.content) == {
        "user_id": 4,
        "response_id": 9,
        "hour_hours": 3,
        "hour_miles": 10,
        "hour_start": "2024-03-01 08:00:00",
        "hour_status": "approved",
    }


def test_cli_hours_update_merges_data(api, cli_env):
    api.get("/hours/7").respond(json={"data": HOUR_ROW})
    route = api.put("/hours/7").respond(json={"data": HOUR_ROW})
    result = runner.invoke(
        app,
        [
            "--yes",
            "hours",
            "update",
            "7",
            "--status",
            "denied",
            "--data",
            '{"hour_location":"Park"}',
        ],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(route.calls.last.request.content) == {
        "hour_status": "denied",
        "hour_location": "Park",
    }
    # PUT /hours requires nothing; nothing to warn about.
    assert "required" not in result.stderr


def test_cli_hours_delete_declined_makes_no_request(api, cli_env):
    result = runner.invoke(app, ["hours", "delete", "7"], input="n\n")
    assert result.exit_code != 0
    assert not api.calls


def test_cli_hours_delete_confirmed(api, cli_env):
    route = api.delete("/hours/7").respond(status_code=204)
    result = runner.invoke(app, ["hours", "delete", "7"], input="y\n")
    assert result.exit_code == 0, result.output
    assert route.called


def test_cli_hours_write_emits_json(api, cli_env):
    route = api.delete("/hours/7").respond(status_code=204)
    result = runner.invoke(app, ["--json", "--yes", "hours", "delete", "7"])
    assert result.exit_code == 0, result.output
    assert route.called
    assert json.loads(result.output) == {"ok": True}


def test_cli_hours_help_lists_every_command():
    out = runner.invoke(app, ["hours", "--help"]).output
    for command in ("list", "get", "create", "update", "delete", "copy"):
        assert command in out


def test_cli_confirm_prompt_shows_the_wire_path(api, cli_env):
    """The prompt must name the path the request would really have taken."""
    result = runner.invoke(app, ["hours", "delete", "7"], input="n\n")
    assert result.exit_code != 0
    assert not api.calls
    assert "DELETE /hours/7" in result.output


@pytest.mark.parametrize("option", ["--user-id", "--response-id"])
def test_cli_hours_update_has_no_ignored_options(api, cli_env, option):
    result = runner.invoke(app, ["--yes", "hours", "update", "7", option, "4"])
    assert result.exit_code == 2
    assert not api.calls


def _update_hour(api, args, row=HOUR_ROW):
    """Run a merged ``hours update 7`` against *row*; return (result, PUT route)."""
    api.get("/hours/7").respond(json={"data": row})
    route = api.put("/hours/7").respond(json={"data": row})
    result = runner.invoke(app, ["--yes", "hours", "update", "7", *args])
    assert result.exit_code == 0, result.output
    return result, route


@pytest.mark.parametrize(
    ("args", "body"),
    [
        (
            ["--start", "2024-03-02 08:00:00"],
            {
                "hour_date_start": "2024-03-02 08:00:00",
                "hour_date_end": "2024-03-02 11:00:00",
            },
        ),
        (
            ["--hours", "1.5"],
            {"hour_hours": 1.5, "hour_date_end": "2024-03-01 09:30:00"},
        ),
        (
            ["--start", "2024-03-02 23:00:00", "--hours", "2"],
            {
                "hour_date_start": "2024-03-02 23:00:00",
                "hour_hours": 2,
                "hour_date_end": "2024-03-03 01:00:00",
            },
        ),
        (
            [
                "--hours",
                "2",
                "--data",
                '{"hour_date_end":"2024-03-01 12:00:00"}',
            ],
            {"hour_hours": 2, "hour_date_end": "2024-03-01 12:00:00"},
        ),
        (["--status", "pending"], {"hour_status": "pending"}),
    ],
    ids=["start", "hours", "both", "data-end-wins", "status-only"],
)
def test_cli_hours_update_keeps_the_times_consistent(api, cli_env, args, body):
    _, route = _update_hour(api, args)
    assert json.loads(route.calls.last.request.content) == body


@pytest.mark.parametrize(
    ("missing", "args", "body"),
    [
        (
            "hour_hours",
            ["--start", "2024-03-02 08:00:00"],
            {"hour_date_start": "2024-03-02 08:00:00"},
        ),
        ("hour_date_start", ["--hours", "2"], {"hour_hours": 2}),
    ],
)
def test_cli_hours_update_makes_up_no_end(api, cli_env, missing, args, body):
    row = {k: v for k, v in HOUR_ROW.items() if k != missing}
    _, route = _update_hour(api, args, row)
    assert json.loads(route.calls.last.request.content) == body


def test_cli_hours_update_same_start_and_right_end_sends_nothing(api, cli_env):
    row = {**HOUR_ROW, "hour_date_end": "2024-03-01 11:00:00"}
    api.get("/hours/7").respond(json={"data": row})
    args = ["--yes", "hours", "update", "7", "--start", "2024-03-01 08:00:00"]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert {call.request.method for call in api.calls} == {"GET"}
    assert "No changes" in result.stderr


@pytest.mark.parametrize(
    ("args", "body"),
    [
        (
            ["--start", "2024-03-02 08:00:00"],
            {"hour_date_start": "2024-03-02 08:00:00"},
        ),
        (["--hours", "2"], {"hour_hours": 2}),
        (
            ["--start", "2024-03-02 08:00:00", "--hours", "2"],
            {
                "hour_date_start": "2024-03-02 08:00:00",
                "hour_hours": 2,
                "hour_date_end": "2024-03-02 10:00:00",
            },
        ),
        (
            [
                "--start",
                "2024-03-02 08:00:00",
                "--data",
                '{"hour_date_start":"2024-03-05 08:00:00"}',
            ],
            {"hour_date_start": "2024-03-05 08:00:00"},
        ),
        (
            [
                "--start",
                "2024-03-02 08:00:00",
                "--hours",
                "2",
                "--data",
                '{"hour_date_end":"2024-03-02 12:00:00"}',
            ],
            {
                "hour_date_start": "2024-03-02 08:00:00",
                "hour_hours": 2,
                "hour_date_end": "2024-03-02 12:00:00",
            },
        ),
    ],
    ids=["start", "hours", "both", "data-start-wins", "data-end-wins"],
)
def test_cli_hours_replace_never_fetches(api, cli_env, args, body):
    route = api.put("/hours/7").respond(json={"data": HOUR_ROW})
    result = runner.invoke(app, ["--yes", "hours", "update", "7", "--replace", *args])
    assert result.exit_code == 0, result.output
    assert [call.request.method for call in api.calls] == ["PUT"]
    assert json.loads(route.calls.last.request.content) == body


@pytest.mark.parametrize("replace", [[], ["--replace"]], ids=["merged", "replace"])
@pytest.mark.parametrize(
    "start", ["", "soon", "2024-03-02 08:00:00Z", "2024-03-02 08:00+01:00"]
)
def test_cli_hours_update_rejects_a_bad_start(api, cli_env, start, replace):
    args = ["--yes", "hours", "update", "7", "--start", start, *replace]
    result = runner.invoke(app, args, env={"COLUMNS": "200"})
    assert result.exit_code == 2, result.output
    assert "--start" in result.output
    assert "2024-03-01 08:00:00" in result.output
    assert not api.calls


def test_cli_hours_update_normalises_the_start(api, cli_env):
    _, route = _update_hour(api, ["--start", "2024-03-02T08:00"])
    assert json.loads(route.calls.last.request.content) == {
        "hour_date_start": "2024-03-02 08:00:00",
        "hour_date_end": "2024-03-02 11:00:00",
    }


def test_cli_hours_replace_normalises_the_start(api, cli_env):
    route = api.put("/hours/7").respond(json={"data": HOUR_ROW})
    args = ["--yes", "hours", "update", "7", "--replace", "--start", "2024-03-02"]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert json.loads(route.calls.last.request.content) == {
        "hour_date_start": "2024-03-02 00:00:00"
    }


#: 08:00 to 11:30 counting 3 hours, as after a half-hour break.
BREAK_ROW = {**HOUR_ROW, "hour_date_end": "2024-03-01 11:30:00"}
END_WARNING = "end time was left unchanged"


@pytest.mark.parametrize(
    ("args", "body"),
    [
        (
            ["--start", "2024-03-02 08:00:00"],
            {
                "hour_date_start": "2024-03-02 08:00:00",
                "hour_date_end": "2024-03-02 11:30:00",
            },
        ),
        (
            ["--hours", "3", "--status", "pending"],
            {"hour_hours": 3, "hour_status": "pending"},
        ),
        (
            ["--hours", "2"],
            {"hour_hours": 2, "hour_date_end": "2024-03-01 10:00:00"},
        ),
    ],
    ids=["start-moves-the-end", "same-hours", "new-hours"],
)
def test_cli_hours_update_moves_the_end_only_on_change(api, cli_env, args, body):
    result, route = _update_hour(api, args, BREAK_ROW)
    assert json.loads(route.calls.last.request.content) == body
    assert END_WARNING not in result.stderr


@pytest.mark.parametrize(
    ("data", "sent"),
    [
        ('{"hour_start":"next week"}', {"hour_date_start": "next week"}),
        (
            '{"hour_date_start":"2024-03-02T08:00Z"}',
            {"hour_date_start": "2024-03-02T08:00Z"},
        ),
        ('{"hour_hours":"lots"}', {"hour_hours": "lots"}),
    ],
    ids=["unparseable", "offset", "bad-hours"],
)
@pytest.mark.parametrize("replace", [False, True], ids=["merged", "replace"])
def test_cli_hours_update_warns_that_the_end_stays(api, cli_env, data, sent, replace):
    if not replace:
        api.get("/hours/7").respond(json={"data": BREAK_ROW})
    route = api.put("/hours/7").respond(json={"data": BREAK_ROW})
    args = ["--yes", "hours", "update", "7", "--data", data]
    result = runner.invoke(app, args + ["--replace"] * replace, env={"COLUMNS": "200"})
    assert result.exit_code == 0, result.output
    assert json.loads(route.calls.last.request.content) == sent
    assert END_WARNING in result.stderr


def test_cli_hours_update_warns_when_values_are_missing(api, cli_env):
    row = {k: v for k, v in HOUR_ROW.items() if k != "hour_hours"}
    result, _ = _update_hour(api, ["--start", "2024-03-02 08:00:00"], row)
    assert END_WARNING in result.stderr


@pytest.mark.parametrize(
    "data",
    [
        '{"hour_start":null}',
        '{"hour_date_start":null}',
        '{"hour_date_start":"soon","hour_date_end":"later"}',
    ],
)
def test_cli_hours_update_no_end_warning(api, cli_env, data):
    route = api.put("/hours/7").respond(json={"data": HOUR_ROW})
    args = ["--yes", "hours", "update", "7", "--replace", "--data", data]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert "hour_date_start" in json.loads(route.calls.last.request.content)
    assert END_WARNING not in result.stderr


def test_cli_hours_update_id_in_data_fetches_nothing(api, cli_env):
    args = ["--yes", "hours", "update", "7", "--hours", "2", "--data", '{"id":8}']
    result = runner.invoke(app, args)
    assert result.exit_code == 2
    assert not api.calls


def test_cli_hours_update_prompt_shows_the_computed_end(api, cli_env):
    api.get("/hours/7").respond(json={"data": BREAK_ROW})
    route = api.put("/hours/7").respond(json={"data": BREAK_ROW})
    args = ["hours", "update", "7", "--start", "2024-03-02 08:00:00"]
    result = runner.invoke(app, args, input="y\n", env={"COLUMNS": "200"})
    assert result.exit_code == 0, result.output
    prompt = result.output.split("Proceed?")[0]
    assert "hour_date_end" in prompt
    assert "2024-03-02 11:30:00" in prompt
    assert route.called


def test_cli_hours_prompt_claims_no_required_fields(api, cli_env):
    """The unchanged start travels in the body, but the caller typed it."""
    api.get("/hours/7").respond(json={"data": BREAK_ROW})
    route = api.put("/hours/7").respond(json={"data": BREAK_ROW})
    args = ["hours", "update", "7", "--start", "2024-03-01 08:00", "--status", "x"]
    result = runner.invoke(app, args, input="y\n", env={"COLUMNS": "200"})
    assert result.exit_code == 0, result.output
    assert "required fields" not in result.output
    assert json.loads(route.calls.last.request.content) == {
        "hour_date_start": "2024-03-01 08:00:00",
        "hour_status": "x",
    }
