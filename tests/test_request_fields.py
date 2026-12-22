"""Each resource's field sets match the request schemas.

``doc/api.yml`` is the vendored source of truth. If Galaxy Digital adds a
field to a request schema, this test fails until the allowlist catches up,
which is the point: a stale allowlist would silently drop that field from
every merged update. The same goes for ``required_fields``, and for
``numeric_fields``, which decides what is sent as a JSON number.
"""

import importlib
import inspect
import pkgutil
from pathlib import Path

import pytest
import yaml

from get_connected_client import resources
from get_connected_client.resources import (
    agencies,
    benchmarks,
    events,
    groups,
    hours,
    needs,
    qualifications,
    responses,
    teams,
    users,
)
from get_connected_client.resources.base import UpdateMixin

SPEC = Path(__file__).resolve().parents[1] / "doc" / "api.yml"

#: Every resource with a ``PUT {path}/{id}``.
UPDATABLE = [
    users.Users,
    needs.Needs,
    events.Events,
    groups.Groups,
    hours.Hours,
    responses.Responses,
    agencies.Agencies,
    qualifications.Qualifications,
    benchmarks.Benchmarks,
]
IDS = [c.__name__ for c in UPDATABLE]

#: Resources whose POST takes a different schema from their PUT.
CREATE_SCHEMAS = {
    hours.Hours: "hourRequestSchema",
    responses.Responses: "responseRequestSchema",
    teams.Teams: "teamRequestSchema",
}


@pytest.fixture(scope="module")
def spec():
    with SPEC.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _resolve(spec, node):
    """Follow *node*'s ``$ref``, if it is one."""
    while "$ref" in node:
        target = spec
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        node = target
    return node


def _put_schema(spec, cls):
    """The schema ``PUT {path}/{id}`` takes, as the path declares it."""
    operation = spec["paths"][f"{cls.path}/{{id}}"]["put"]
    body = _resolve(spec, operation["requestBody"])
    return _resolve(spec, body["content"]["application/json"]["schema"])


@pytest.mark.parametrize("cls", UPDATABLE, ids=IDS)
def test_request_fields_match_spec(spec, cls):
    assert cls.request_fields == frozenset(_put_schema(spec, cls)["properties"])


@pytest.mark.parametrize("cls", UPDATABLE, ids=IDS)
def test_required_fields_match_spec(spec, cls):
    required = _put_schema(spec, cls).get("required", ())
    assert cls.required_fields == frozenset(required)


def _is_numeric(prop):
    kind = prop.get("type")
    if kind == "array":
        kind = prop.get("items", {}).get("type")
    return kind in ("integer", "number")


@pytest.mark.parametrize("cls", [*UPDATABLE, teams.Teams], ids=[*IDS, "Teams"])
def test_numeric_fields_match_spec(spec, cls):
    """``Resource`` sends these as JSON numbers; everything else as declared."""
    schemas = [_put_schema(spec, cls)] if cls in UPDATABLE else []
    if cls in CREATE_SCHEMAS:
        schemas.append(spec["components"]["schemas"][CREATE_SCHEMAS[cls]])
    expected = {
        field
        for schema in schemas
        for field, prop in schema["properties"].items()
        if _is_numeric(prop)
    }
    assert cls.numeric_fields == expected


def test_every_updatable_resource_is_covered():
    """A new UpdateMixin subclass must be added to UPDATABLE."""
    covered = set(UPDATABLE)
    found = set()
    for info in pkgutil.iter_modules(resources.__path__):
        module = importlib.import_module(f"{resources.__name__}.{info.name}")
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(obj, UpdateMixin)
                and obj is not UpdateMixin
                and obj.__module__ == module.__name__
            ):
                found.add(obj)
    assert found == covered, f"uncovered: {found - covered} stale: {covered - found}"
