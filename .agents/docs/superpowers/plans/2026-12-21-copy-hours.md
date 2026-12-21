# Copy Hours Between Users Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers-extended-cc:subagent-driven-development (recommended) or superpowers-extended-cc:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Copy every hour record from one Get Connected user to another, via `client.hours.plan_copy()` / `client.hours.copy()` and `galaxy hours copy SOURCE TARGET`.

**Architecture:** `plan_copy` only reads. It fetches both users' hours and the target's responses to the needs involved, and returns a `CopyPlan` of POST bodies, each labelled `individual`, `linked` or `standalone`, plus the hours the target already has. `copy` POSTs each body, carries on past failures, and re-fetches stand-alone copies to check `hour_description` was kept. The CLI command prints the plan, asks once, runs it and prints the results.

**Tech Stack:** Python, httpx, pydantic, typer/rich (CLI extra), pytest + respx.

**Spec:** `.agents/docs/superpowers/specs/2026-12-21-copy-hours-design.md`

**Conventions:**
- Run tests with `just test <path>` (project venv, `--no-sync`).
- Commits are GPG-signed. If `git commit` fails with "signing failed: Timeout", keep the work staged, write the message to a scratch file, and ask the user to unlock the key. Then `git commit -F <file>`. Never use `--no-gpg-sign`.
- Every commit message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- No test may reach the real API. Everything goes through the `api` respx fixture.

---

### Task 1: Live check that `POST /hours` keeps `hour_description`

**Goal:** Find out, against the real API, whether `hour_description` is kept on create, and what `POST /hours` returns.

**Files:** none (the result goes in the spec in Step 4).

**Acceptance Criteria:**
- [ ] The user chose the test user id and approved the write.
- [ ] We know whether a created hour's `hour_description` round-trips.
- [ ] We know whether `POST /hours` returns `{"data": {...id...}}`.
- [ ] The probe hour is deleted (soft delete).

**Verify:** `galaxy --json hours get <new-id>` shows `hour_description` (or doesn't).

**Steps:**

This task writes to production. **The controller does it, not a subagent, and only after the user names a test user id `U` and approves the three commands below.**

- [ ] **Step 1: Create a probe hour**

```bash
uv run galaxy --json --yes hours create --user-id U --hours 0.25 \
  --start '2026-12-21 09:00:00' --status pending \
  --data '{"hour_description":"copy-hours probe"}'
```

Note the raw output: does it contain a `data` object with an `id`?

- [ ] **Step 2: Read it back**

```bash
uv run galaxy --json hours get <new-id>
```

Check `hour_description == "copy-hours probe"`.

- [ ] **Step 3: Delete the probe**

```bash
uv run galaxy --yes hours delete <new-id>
```

- [ ] **Step 4: Record the outcome and decide**

Add an "Observed" bullet under "API facts driving the design" in the spec, giving the date and both findings. Then:
- Description kept: carry on with Task 2.
- Description dropped: **stop** and ask the user where the need name should go instead. Don't build the stand-alone path as written.
- POST returns no id: carry on. `copy` already treats a missing id as `description_dropped`. Say so in the spec note.

Commit the spec change:

```bash
git add .agents/docs/superpowers/specs/2026-12-21-copy-hours-design.md
git commit -m "docs: record live POST /hours hour_description check" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: `plan_copy` and the copy types

**Goal:** `Hours.plan_copy(source_user, target_user)` returns a `CopyPlan`, without writing anything.

**Files:**
- Modify: `src/get_connected_client/resources/hours.py`
- Modify: `tests/conftest.py` (`NOT_ENDPOINTS`)
- Create: `tests/test_copy_hours.py`

**Acceptance Criteria:**
- [ ] An hour with no need → `INDIVIDUAL`, `user_id` rewritten to the target, no `response_id`.
- [ ] A need hour where the target has a response → `LINKED`, with `response_id` set to the target's response id.
- [ ] A need hour where the target has no response → `STANDALONE`, `hour_description = "Need: <title>"`, followed by ` — <original>` when the source had a description.
- [ ] Source hours matching a target hour on `(hour_date_start, hour_hours, hour_status)` land in `already_present`, matched one-to-one.
- [ ] `/needs/{id}/responses` is fetched once per need.
- [ ] `source_user == target_user` raises `ValueError` before any request.
- [ ] Works on a read-only client.
- [ ] `test_hours_covers_every_spec_operation` still passes.

**Verify:** `just test tests/test_copy_hours.py tests/test_events_hours.py` → all pass

**Steps:**

- [ ] **Step 1: Write the failing tests**

Create `tests/test_copy_hours.py`:

```python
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
    """Mock both users' hours and the two needs' responses."""
    api.get(f"/users/{SOURCE}/hours").respond(
        json={"data": source if source is not None else [INDIVIDUAL, LINKED, STANDALONE]}
    )
    api.get(f"/users/{TARGET}/hours").respond(json={"data": target or []})
    r30 = api.get("/needs/30/responses").respond(json={"data": RESPONSES_30})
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
```

- [ ] **Step 2: Run the tests and check they fail**

Run: `just test tests/test_copy_hours.py`
Expected: collection error, `ImportError: cannot import name 'CopyKind'`.

- [ ] **Step 3: Implement**

In `src/get_connected_client/resources/hours.py`, replace the import block with:

```python
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import Enum
from typing import Any

from ..exceptions import GalaxyError
from ..models.common import NeedMini
from ..models.hours import Hour
from .base import (
    CreateMixin,
    DeleteMixin,
    GetMixin,
    ListMixin,
    Resource,
    UpdateMixin,
    _id_str,
    _id_strs,
)


class CopyKind(str, Enum):
    """How :meth:`Hours.plan_copy` re-creates one source hour on the target."""

    #: The source hour has no need; it is copied as-is.
    INDIVIDUAL = "individual"
    #: A need hour; the target has a response to that need, so the copy is
    #: attached to it through ``response_id``.
    LINKED = "linked"
    #: A need hour; the target never responded to that need, so the copy is
    #: a stand-alone hour with the need's name in ``hour_description``.
    STANDALONE = "standalone"


@dataclass(frozen=True)
class CopyStep:
    """One hour :meth:`Hours.copy` will POST: the source row and its new body."""

    source: Hour
    body: dict[str, Any]
    kind: CopyKind


@dataclass(frozen=True)
class CopyPlan:
    """What :meth:`Hours.copy` will do, worked out by :meth:`Hours.plan_copy`.

    ``already_present`` holds the source hours the target already has (same
    start, hours and status), which are not copied again.
    """

    source_user: int
    target_user: int
    steps: list[CopyStep]
    already_present: list[Hour]


@dataclass(frozen=True)
class CopyResult:
    """The outcome of one :class:`CopyStep`.

    ``error`` is set when the POST failed. ``description_dropped`` is set on a
    stand-alone copy whose re-fetched record lacks the ``hour_description``
    that was sent -- the field is not in the API's request schema.
    """

    step: CopyStep
    created: Hour | dict[str, Any] | None = None
    error: GalaxyError | None = None
    description_dropped: bool = False

    @property
    def created_id(self) -> int | None:
        """The new hour's id, when the API returned one."""
        return _new_id(self.created)


def _new_id(created: Hour | dict[str, Any] | None) -> int | None:
    """Pull the id out of whatever :meth:`~CreateMixin.create` returned."""
    if isinstance(created, Hour):
        return created.id
    if isinstance(created, dict):
        try:
            return int(created["id"])
        except (KeyError, TypeError, ValueError):
            return None
    return None


def _hour_key(hour: Hour) -> tuple[str, str, str]:
    """What makes two hours "the same" for :meth:`Hours.plan_copy`'s skip."""
    return (hour.hour_date_start or "", hour.hour_hours or "", hour.hour_status or "")


def _need_description(need: NeedMini, original: str | None) -> str:
    """The ``hour_description`` of a stand-alone copy of a need hour."""
    text = f"Need: {need.need_title or f'#{need.id}'}"
    return f"{text} — {original}" if original else text
```

Add these methods at the end of the `Hours` class, after `to_request`:

```python
    # -- copy between users ----------------------------------------------

    def plan_copy(self, source_user: int, target_user: int) -> CopyPlan:
        """Work out how to copy every hour of *source_user* to *target_user*.

        Only reads, so it works on a read-only client. Each source hour
        becomes a :class:`CopyStep` whose body is :meth:`to_request` with
        ``user_id`` set to the target:

        * no need -- :attr:`CopyKind.INDIVIDUAL`;
        * a need the target has responded to -- :attr:`CopyKind.LINKED`,
          with the target's ``response_id``;
        * a need the target has not responded to --
          :attr:`CopyKind.STANDALONE`, with ``Need: <title>`` in
          ``hour_description`` (``POST /hours`` refuses a need hour for a
          user with no response to it).

        A source hour the target already has -- same ``hour_date_start``,
        ``hour_hours`` and ``hour_status``, matched one-to-one -- goes to
        :attr:`CopyPlan.already_present` instead, so a re-run copies only
        what is missing.

        Lost on copy, because the request schema cannot carry them:
        ``hour_date_end``, ``hour_source``, ``hour_parent``, ``hour_type``
        and the original ``created_at``.

        :raises ValueError: *source_user* and *target_user* are the same.
        """
        if source_user == target_user:
            raise ValueError("source and target user must differ")
        users = self._client.users
        source = users.hours(source_user)
        present = Counter(_hour_key(h) for h in users.hours(target_user))
        responses: dict[int, int | None] = {}
        steps: list[CopyStep] = []
        skipped: list[Hour] = []
        for hour in source:
            key = _hour_key(hour)
            if present[key]:
                present[key] -= 1
                skipped.append(hour)
                continue
            body = self.to_request(hour)
            body["user_id"] = str(target_user)
            need = hour.need
            if need is None or need.id is None:
                kind = CopyKind.INDIVIDUAL
            else:
                if need.id not in responses:
                    responses[need.id] = self._response_of(need.id, target_user)
                response_id = responses[need.id]
                if response_id is not None:
                    kind = CopyKind.LINKED
                    body["response_id"] = str(response_id)
                else:
                    kind = CopyKind.STANDALONE
                    body["hour_description"] = _need_description(
                        need, hour.hour_description
                    )
            steps.append(CopyStep(source=hour, body=body, kind=kind))
        return CopyPlan(
            source_user=source_user,
            target_user=target_user,
            steps=steps,
            already_present=skipped,
        )

    def _response_of(self, need_id: int, user_id: int) -> int | None:
        """The id of *user_id*'s response to *need_id*, if they have one."""
        for response in self._client.needs.responses(need_id):
            if response.user is not None and response.user.id == user_id:
                return response.id
        return None
```

In `tests/conftest.py`, change `NOT_ENDPOINTS` and its comment:

```python
#: Public methods on resource classes that are not API operations: ``url``
#: builds paths, ``to_request`` translates a model, the others compose
#: existing endpoints (see ``resources/base.py`` and ``resources/hours.py``).
#: The ``*_covers_every_spec_operation`` tests exclude them so their
#: operation counts stay honest.
NOT_ENDPOINTS = frozenset(
    {"url", "to_request", "prepare_patch", "patch", "plan_copy", "copy"}
)
```

Also change the `Hours` class docstring's first paragraph so it doesn't claim "There are no sub-resources: just CRUD": add one sentence after it, "It also offers :meth:`plan_copy` and :meth:`copy`, which re-create one user's hours on another user's account using only those endpoints." Change the module docstring to `"""The ``/hours`` namespace: plain CRUD, plus copying hours between users."""`.

- [ ] **Step 4: Run the tests and check they pass**

Run: `just test tests/test_copy_hours.py tests/test_events_hours.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/get_connected_client/resources/hours.py tests/conftest.py tests/test_copy_hours.py
git commit -m "feat(hours): plan_copy works out how to copy one user's hours to another" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: `Hours.copy` runs a plan

**Goal:** `Hours.copy(plan)` POSTs each step, records failures without stopping, and flags stand-alone copies whose description wasn't kept.

**Files:**
- Modify: `src/get_connected_client/resources/hours.py`
- Modify: `tests/test_copy_hours.py`

**Acceptance Criteria:**
- [ ] One POST to `/hours` per step, in order, with exactly the step's body.
- [ ] A failing POST becomes a `CopyResult` with `error` set, and the later steps still run.
- [ ] A stand-alone copy is re-fetched; `description_dropped` is set when the description differs, when the GET fails, or when the create returned no id.
- [ ] Individual and linked copies aren't re-fetched.
- [ ] A read-only client raises `ReadOnlyError` and makes no POST.

**Verify:** `just test tests/test_copy_hours.py` → all pass

**Steps:**

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_copy_hours.py`:

```python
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
        json={"data": {"id": "102", "hour_description": "Need: Coat Drive — sorting"}}
    )

    results = client.hours.copy(plan)

    sent = [json.loads(call.request.content) for call in post.calls]
    assert sent == [step.body for step in plan.steps]
    assert [r.created_id for r in results] == [100, 101, 102]
    assert all(r.error is None for r in results)
    assert not any(r.description_dropped for r in results)


def test_copy_only_refetches_standalone(client, api):
    mock_reads(api, source=[INDIVIDUAL, LINKED])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    api.post("/hours").mock(side_effect=[created(100), created(101)])
    client.hours.copy(plan)
    assert not any(c.request.url.path.endswith(("/hours/100", "/hours/101")) for c in api.calls)


def test_copy_flags_dropped_description(client, api):
    mock_reads(api, source=[STANDALONE])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    api.post("/hours").mock(side_effect=[created(102)])
    api.get("/hours/102").respond(json={"data": {"id": "102", "hour_description": ""}})
    (result,) = client.hours.copy(plan)
    assert result.error is None
    assert result.description_dropped


def test_copy_flags_dropped_description_when_no_id(client, api):
    mock_reads(api, source=[STANDALONE])
    plan = client.hours.plan_copy(SOURCE, TARGET)
    api.post("/hours").respond(status_code=201)
    (result,) = client.hours.copy(plan)
    assert result.created_id is None
    assert result.description_dropped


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
    post = api.post("/hours").respond(status_code=201)
    monkeypatch.setenv("GALAXY_READ_ONLY", "true")
    with pytest.raises(ReadOnlyError):
        client.hours.copy(plan)
    assert not post.called
```

- [ ] **Step 2: Run the tests and check they fail**

Run: `just test tests/test_copy_hours.py`
Expected: the six new tests fail with `AttributeError: 'Hours' object has no attribute 'copy'`.

- [ ] **Step 3: Implement**

Add `ReadOnlyError` to the exceptions import in `resources/hours.py`:

```python
from ..exceptions import GalaxyError, ReadOnlyError
```

Add these after `_response_of` in the `Hours` class:

```python
    def copy(self, plan: CopyPlan) -> list[CopyResult]:
        """POST every step of *plan*, carrying on past a failed one.

        Each failure is recorded on its :class:`CopyResult`; nothing is
        rolled back. A stand-alone copy is fetched again to check its
        ``hour_description`` was kept, since that field is not in the
        request schema.

        :raises ReadOnlyError: the client is read-only. Raised by the first
            POST, so nothing is written.
        """
        results: list[CopyResult] = []
        for step in plan.steps:
            try:
                created = self.create(**step.body)
            except ReadOnlyError:
                raise
            except GalaxyError as error:
                results.append(CopyResult(step=step, error=error))
                continue
            dropped = step.kind is CopyKind.STANDALONE and not self._kept(
                _new_id(created), step.body["hour_description"]
            )
            results.append(
                CopyResult(step=step, created=created, description_dropped=dropped)
            )
        return results

    def _kept(self, hour_id: int | None, description: str) -> bool:
        """Whether hour *hour_id* reads back with *description*."""
        if hour_id is None:
            return False
        try:
            return self.get(hour_id).hour_description == description
        except GalaxyError:
            return False
```

If `self.create` is typed to return `Hour | dict[str, Any] | None`, `created` already matches `CopyResult.created`. If `self.get` can return a non-`Hour`, mypy will say so: guard it with `isinstance(fetched, Hour)`.

- [ ] **Step 4: Run the tests and check they pass**

Run: `just test tests/test_copy_hours.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/get_connected_client/resources/hours.py tests/test_copy_hours.py
git commit -m "feat(hours): copy runs a copy plan and checks stand-alone descriptions" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: `galaxy hours copy` CLI command

**Goal:** `galaxy hours copy SOURCE_USER TARGET_USER [--dry-run]` shows the plan, asks once, copies, and reports.

**Files:**
- Modify: `src/get_connected_client/cli/hours.py`
- Modify: `tests/test_copy_hours.py`
- Modify: `tests/test_events_hours.py` (`test_cli_hours_help_lists_every_command`)

**Acceptance Criteria:**
- [ ] `--dry-run` prints the plan and makes no POST.
- [ ] Declining the prompt makes no POST and exits non-zero.
- [ ] `--yes` copies and prints one result row per step.
- [ ] Exit code is 1 if any step failed, 0 otherwise. A dropped description is a warning on stderr, not a failure.
- [ ] Nothing to copy → "nothing to copy", exit 0, no prompt.
- [ ] Same source and target → usage error (exit 2), no requests.
- [ ] `--json` prints the plan (on a dry run or when there's nothing to copy) or the results as JSON.

**Verify:** `just test tests/test_copy_hours.py tests/test_events_hours.py` → all pass

**Steps:**

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_copy_hours.py`:

```python
# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def test_cli_copy_dry_run_makes_no_writes(api, cli_env):
    mock_reads(api)
    post = api.post("/hours").respond(status_code=201)
    result = runner.invoke(app, ["--json", "hours", "copy", "5", "6", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert not post.called
    plan = json.loads(result.output)
    assert plan["source_user"] == 5 and plan["target_user"] == 6
    assert [s["kind"] for s in plan["steps"]] == ["individual", "linked", "standalone"]
    assert plan["steps"][1]["body"]["response_id"] == "900"
    assert plan["already_present"] == []


def test_cli_copy_table_dry_run(api, cli_env):
    mock_reads(api)
    result = runner.invoke(app, ["hours", "copy", "5", "6", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Food Drive" in result.output
    assert "standalone" in result.output


def test_cli_copy_declined_makes_no_writes(api, cli_env):
    mock_reads(api)
    post = api.post("/hours").respond(status_code=201)
    result = runner.invoke(app, ["hours", "copy", "5", "6"], input="n\n")
    assert result.exit_code != 0
    assert not post.called
    assert "POST /hours" in result.output


def test_cli_copy_runs_and_reports(api, cli_env):
    mock_reads(api)
    api.post("/hours").mock(side_effect=[created(100), created(101), created(102)])
    api.get("/hours/102").respond(
        json={"data": {"id": "102", "hour_description": "Need: Coat Drive — sorting"}}
    )
    result = runner.invoke(app, ["--json", "--yes", "hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert [r["new_id"] for r in rows] == [100, 101, 102]
    assert all(r["error"] is None for r in rows)


def test_cli_copy_failure_exits_1(api, cli_env):
    mock_reads(api, source=[INDIVIDUAL, LINKED])
    api.post("/hours").mock(
        side_effect=[httpx.Response(422, json={"message": "bad"}), created(101)]
    )
    result = runner.invoke(app, ["--json", "--yes", "hours", "copy", "5", "6"])
    assert result.exit_code == 1
    rows = json.loads(result.output)
    assert rows[0]["error"] and rows[1]["new_id"] == 101


def test_cli_copy_dropped_description_warns(api, cli_env):
    mock_reads(api, source=[STANDALONE])
    api.post("/hours").mock(side_effect=[created(102)])
    api.get("/hours/102").respond(json={"data": {"id": "102"}})
    result = runner.invoke(app, ["--yes", "hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    assert "hour_description" in result.stderr


def test_cli_copy_nothing_to_copy(api, cli_env):
    twin = {**INDIVIDUAL, "id": "50", "user": {"id": "6"}}
    mock_reads(api, source=[INDIVIDUAL], target=[twin])
    post = api.post("/hours").respond(status_code=201)
    result = runner.invoke(app, ["hours", "copy", "5", "6"])
    assert result.exit_code == 0, result.output
    assert "nothing to copy" in result.output
    assert not post.called


def test_cli_copy_same_user_is_usage_error(api, cli_env):
    result = runner.invoke(app, ["hours", "copy", "5", "5"])
    assert result.exit_code == 2
    assert not api.calls
```

In `tests/test_events_hours.py`, `test_cli_hours_help_lists_every_command`, change the tuple to:

```python
    for command in ("list", "get", "create", "update", "delete", "copy"):
```

- [ ] **Step 2: Run the tests and check they fail**

Run: `just test tests/test_copy_hours.py`
Expected: the CLI tests fail with exit code 2 ("No such command 'copy'").

- [ ] **Step 3: Implement**

In `src/get_connected_client/cli/hours.py`, extend the imports:

```python
import json
from typing import Any

import typer

from ..client import MAX_PER_PAGE
from ..resources.hours import CopyPlan, CopyResult, CopyStep
from ._confirm import confirm_write
from ._output import OutputFormat, console, err_console, output, output_one, output_result
from ._state import _merge_fields, get_state, handle_errors
from ._update import REPLACE, run_update
```

Append at the end of the file:

```python
# ---------------------------------------------------------------------------
# copy
# ---------------------------------------------------------------------------

_PLAN_COLUMNS = ["source_id", "start", "hours", "status", "kind", "need"]
_RESULT_COLUMNS = ["source_id", "kind", "new_id", "result"]


def _step_row(step: CopyStep) -> dict[str, Any]:
    hour = step.source
    return {
        "source_id": hour.id,
        "start": hour.hour_date_start or "",
        "hours": hour.hour_hours or "",
        "status": hour.hour_status or "",
        "kind": step.kind.value,
        "need": (hour.need.need_title or hour.need.id) if hour.need else "",
    }


def _plan_json(plan: CopyPlan) -> dict[str, Any]:
    return {
        "source_user": plan.source_user,
        "target_user": plan.target_user,
        "steps": [{**_step_row(s), "body": s.body} for s in plan.steps],
        "already_present": [h.id for h in plan.already_present],
    }


def _result_row(result: CopyResult) -> dict[str, Any]:
    return {
        "source_id": result.step.source.id,
        "kind": result.step.kind.value,
        "new_id": result.created_id,
        "error": str(result.error) if result.error else None,
        "description_dropped": result.description_dropped,
    }


@hours_app.command("copy")
@handle_errors
def copy_hours(
    ctx: typer.Context,
    source_user: int = typer.Argument(..., help="ID of the user to copy hours from."),
    target_user: int = typer.Argument(..., help="ID of the user to copy hours to."),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would be copied, then stop."
    ),
) -> None:
    """Copy every hour record from one user to another.

    The source's hours are left untouched. Hours the target already has
    (same start, hours and status) are skipped, so a re-run copies only what
    is missing. A need hour is attached to the target's response to that
    need; if the target has none, it is copied as a stand-alone hour with
    the need's name in its description. End date, source and original
    creation time are not copied: the API cannot write them.
    """
    if source_user == target_user:
        raise typer.BadParameter("SOURCE_USER and TARGET_USER must differ.")
    state = get_state(ctx)
    hours = state.client.hours
    plan = hours.plan_copy(source_user, target_user)
    as_json = state.format is OutputFormat.JSON

    if as_json and (dry_run or not plan.steps):
        console.print_json(json.dumps(_plan_json(plan), default=str))
        return
    if not as_json:
        output(
            state,
            [_step_row(s) for s in plan.steps],
            _PLAN_COLUMNS,
            title=f"Copy hours: user {source_user} -> user {target_user}",
        )
        if plan.already_present:
            ids = ", ".join(str(h.id) for h in plan.already_present)
            console.print(f"Already on the target, skipped: {ids}")
    if not plan.steps:
        console.print("nothing to copy")
        return
    if dry_run:
        return

    confirm_write(
        state,
        f"POST {hours.url()} x{len(plan.steps)} "
        f"(user {source_user} -> user {target_user})",
    )
    results = hours.copy(plan)

    if as_json:
        console.print_json(json.dumps([_result_row(r) for r in results], default=str))
    else:
        output(
            state,
            [
                {
                    **_result_row(r),
                    "result": f"error: {r.error}" if r.error else "created",
                }
                for r in results
            ],
            _RESULT_COLUMNS,
        )
    for r in results:
        if r.description_dropped:
            err_console.print(
                f"[yellow]warning:[/] hour {r.created_id} (from {r.step.source.id}) "
                "did not keep its hour_description; the need name was not saved."
            )
    if any(r.error for r in results):
        raise typer.Exit(code=1)
```

`typer.BadParameter` isn't a `GalaxyError`, so `handle_errors` lets it through and click turns it into a usage error (exit 2).

- [ ] **Step 4: Run the tests and check they pass**

Run: `just test tests/test_copy_hours.py tests/test_events_hours.py`
Expected: all pass. If the table assertions fail because rich wraps narrow columns, assert on a column that fits rather than widening the console.

- [ ] **Step 5: Commit**

```bash
git add src/get_connected_client/cli/hours.py tests/test_copy_hours.py tests/test_events_hours.py
git commit -m "feat(cli): galaxy hours copy copies one user's hours to another" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Docs

**Goal:** Document the command and its limits.

**Files:**
- Modify: `doc/source/cli.rst` (after the `hours` typer block, around line 158)

**Acceptance Criteria:**
- [ ] `cli.rst` has a "Copying hours between users" subsection covering the three kinds, the skip, `--dry-run`, and what's lost.
- [ ] `just check-docs` passes.

The API reference already picks up `CopyKind`, `CopyStep`, `CopyPlan`, `CopyResult`, `plan_copy` and `copy` through `automodule :members:`, so `api.rst` needs no change.

**Verify:** `just check-docs` → no errors

**Steps:**

- [ ] **Step 1: Add the section**

In `doc/source/cli.rst`, directly after the `.. typer:: get_connected_client.cli:app:hours` block (before the `responses` heading), insert:

```rst
Copying hours between users
^^^^^^^^^^^^^^^^^^^^^^^^^^^

``galaxy hours copy SOURCE_USER TARGET_USER`` re-creates every hour of one
user on another -- for example when a volunteer has two accounts. The
source's hours are left alone. Run it with ``--dry-run`` first to see the
plan.

Each hour is copied one of three ways:

* **individual** -- an hour not logged against a need, copied as-is.
* **linked** -- a need hour where the target has also responded to that
  need; the copy is attached to the target's response.
* **standalone** -- a need hour where the target never responded to the
  need. The API refuses a need hour without a response, so the copy is a
  plain hour whose description starts ``Need: <need title>``.

Hours the target already has -- same start, hours and status -- are
skipped, so running the command again copies only what is missing. A failed
hour doesn't stop the rest; the command exits 1 if any failed.

The API cannot write an hour's end date, source, parent or original
creation time, so the copies don't have them.
```

Check the heading character matches the level below `~` that this file uses. If the file has no level below `~`, use `^` as shown.

- [ ] **Step 2: Lint the docs**

Run: `just check-docs`
Expected: no errors.

- [ ] **Step 3: Commit**

```bash
git add doc/source/cli.rst
git commit -m "docs: galaxy hours copy" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Full checks

**Goal:** Lint, types and the whole test suite pass.

**Files:** whatever the checks flag.

**Acceptance Criteria:**
- [ ] `just check` passes.
- [ ] `just check-types` passes (mypy + pyright).
- [ ] `just test` passes, whole suite.

**Verify:** `just check && just check-types && just test` → exit 0

**Steps:**

- [ ] **Step 1: Run the checks**

```bash
just fix && just check && just check-types && just test
```

- [ ] **Step 2: Fix anything flagged**, re-run until clean. Likely spots: line length in `cli/hours.py` imports, the long test lines, and the type of `self.get(...)` in `Hours._kept`.

- [ ] **Step 3: Commit (if anything changed)**

```bash
git add -u
git commit -m "chore: lint and type fixes for copy-hours" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
