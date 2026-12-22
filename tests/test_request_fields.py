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

#: (resource, name of its PUT schema)
PAIRS = [
    (users.Users, "userRequestSchema"),
    (needs.Needs, "needRequestSchema"),
    (events.Events, "eventRequestSchema"),
    (groups.Groups, "groupRequestSchema"),
    (hours.Hours, "hourUpdateRequestSchema"),
    (responses.Responses, "updateResponseRequest"),
    (agencies.Agencies, "agencyRequestSchema"),
    (qualifications.Qualifications, "qualificationRequestSchema"),
    (benchmarks.Benchmarks, "benchmarkRequestSchema"),
]
PAIR_IDS = [c.__name__ for c, _ in PAIRS]

#: Resources whose POST takes a different schema from their PUT.
CREATE_SCHEMAS = {
    hours.Hours: "hourRequestSchema",
    responses.Responses: "responseRequestSchema",
    teams.Teams: "teamRequestSchema",
}


@pytest.fixture(scope="module")
def schemas():
    with SPEC.open(encoding="utf-8") as fh:
        spec = yaml.safe_load(fh)
    # PUT /responses/{id} declares its schema inline.
    inline = spec["paths"]["/responses/{id}"]["put"]["requestBody"]["content"]
    return {
        **spec["components"]["schemas"],
        "updateResponseRequest": inline["application/json"]["schema"],
    }


@pytest.mark.parametrize(("cls", "schema"), PAIRS, ids=PAIR_IDS)
def test_request_fields_match_spec(schemas, cls, schema):
    assert cls.request_fields == frozenset(schemas[schema]["properties"])


@pytest.mark.parametrize(("cls", "schema"), PAIRS, ids=PAIR_IDS)
def test_required_fields_match_spec(schemas, cls, schema):
    assert cls.required_fields == frozenset(schemas[schema].get("required", ()))


def _is_numeric(prop):
    kind = prop.get("type")
    if kind == "array":
        kind = prop.get("items", {}).get("type")
    return kind in ("integer", "number")


@pytest.mark.parametrize(
    ("cls", "schema"), [*PAIRS, (teams.Teams, None)], ids=[*PAIR_IDS, "Teams"]
)
def test_numeric_fields_match_spec(schemas, cls, schema):
    """``Resource`` sends these as JSON numbers; everything else as declared."""
    names = [n for n in (schema, CREATE_SCHEMAS.get(cls)) if n]
    expected = {
        field
        for name in names
        for field, prop in schemas[name]["properties"].items()
        if _is_numeric(prop)
    }
    assert cls.numeric_fields == expected


def test_every_updatable_resource_is_covered():
    """A new UpdateMixin subclass must be added to PAIRS (and get an allowlist)."""
    covered = {cls for cls, _ in PAIRS}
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
