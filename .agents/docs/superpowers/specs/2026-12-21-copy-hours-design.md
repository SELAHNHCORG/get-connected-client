# Copy Hours Between Users — Design

**Date:** 2026-12-21
**Status:** Approved

## Problem

A volunteer sometimes ends up with two Get Connected accounts, and their
hours sit on the wrong one. The API has no merge or reassign operation for
users, so the hours have to be re-created on the account being kept. Doing
that by hand with `galaxy hours create` is slow and loses the need link.

## Goal

Copy every hour record from a source user to a target user with one command
(or one library call). Re-running it is safe. The source user's hours are left
untouched.

## Non-goals

- Merging any other user data (profile, agencies, tags, responses, ...).
- Moving or deleting the source hours. This is a copy.
- Creating responses for the target to need hours it never signed up for.
- Copying soft-deleted (inactive) hours. `/users/{id}/hours` doesn't return
  them, and the copy works with what it returns.

## API facts driving the design

- `POST /hours` takes `hourRequestSchema`: `hour_hours`, `hour_start`,
  `hour_status` (required), plus `hour_miles`, `hour_location`,
  `hour_contact_name`, `hour_contact_details`, `hour_relationship`,
  `response_id`, `user_id`, `group_ids`. `Hours.to_request()` already turns a
  fetched `Hour` into this shape.
- A need-linked hour is tied to the volunteer's response through
  `response_id`. The read object never returns it, and POSTing a need hour for
  a user with no response to that need gets **403 "User has not responded to
  that need"**.
- `hour_description` is on the read object but **not in the request
  schema**. Whether POST keeps it is unverified.
- These aren't copied (not writable, or server-computed): the end date,
  source, parent, type and original creation time.
- `GET /users/{id}/hours` takes no paging parameters, so
  `users.hours(id)` returns the whole list.
- `GET /needs/{id}/responses` lists a need's responses with their `user`, so
  we can find the target's response.
- **Observed 2026-12-21** (live probe: hour 21747304 created on a staff
  account, then soft-deleted):
  - `POST /hours` **keeps** `hour_description`, both in its own response
    and on a later `GET`.
  - `POST /hours` answers with `{"data": {...}}`, the full hour including
    `id`, so `create()` returns an `Hour`.
  - The server fills in `hour_date_end` (start + hours) and sets
    `hour_source` to `"Galaxy API Insert"`, so a copy is marked as
    API-inserted.
  - The POST response gives `hour_date_start` without seconds
    (`2026-12-21 09:00`), but `GET` returns `2026-12-21 09:00:00`. The
    already-present key compares only `GET`-fetched rows, so it stays
    consistent.
  - The raw row has an `hour_response_id` (`"0"` for an individual hour)
    that the spec and `Hour` model don't list. The copy doesn't need it.
    It does contradict the `Hours` docstring's "never returned by GET"
    claim about `response_id`, which should be looked at separately.

## Design

### Library: `resources/hours.py`

New types (dataclasses, next to `PatchPlan`'s style in `resources/base.py`):

```python
class CopyKind(str, Enum):
    INDIVIDUAL = "individual"   # source hour had no need
    LINKED = "linked"           # need hour; target has a response -> response_id
    STANDALONE = "standalone"   # need hour; target has no response -> need name in description

@dataclass(frozen=True)
class CopyStep:
    source: Hour
    body: dict[str, Any]
    kind: CopyKind

@dataclass(frozen=True)
class CopyPlan:
    source_user: int
    target_user: int
    steps: list[CopyStep]
    already_present: list[Hour]   # source hours the target already has
    denied: list[Hour]            # source hours with status denied; not copied

@dataclass(frozen=True)
class CopyResult:
    step: CopyStep
    created: Hour | dict[str, Any] | None = None
    error: GalaxyError | None = None
    description_dropped: bool = False
```

`Hours.plan_copy(source_user: int, target_user: int) -> CopyPlan`
(only reads, works with read-only mode):

1. Refuse `source_user == target_user` with `ValueError`.
2. `src = client.users.hours(source_user)`,
   `dst = client.users.hours(target_user)`.
3. **Already-present key:** `(hour_date_start, hour_hours)` (hours
   compared as numbers; status ignored, since the API may change it).
   Source hours with status `denied` (any case) go in `denied` and are not
   copied; this is checked first so a denied hour never consumes a target twin. A source hour whose key matches a target hour goes
   in `already_present` and isn't copied. Matching is one-to-one: two
   identical source hours need two matching target hours.
4. Otherwise `body = to_request(hour)`, then set `user_id = str(target_user)`.
   `response_id` is never carried over: `to_request` can't produce it, and
   the source's response belongs to the source user.
5. If `hour.need` is null, the step is `INDIVIDUAL`.
6. If `hour.need` is set, look up `client.needs.responses(need.id)` (cached
   per need id for this plan) for a response with `user.id == target_user`.
   - Found: `body["response_id"] = str(response.id)`, kind `LINKED`.
   - Not found: kind `STANDALONE`;
     `body["hour_description"] = "Need: <need_title or #id>"`, followed by
     `" - <original hour_description>"` when the source had one.

`Hours.copy(plan: CopyPlan) -> list[CopyResult]`:

- For each step, `self.create(**step.body)`. Catch `GalaxyError` per step,
  record it, and carry on with the next step.
- For `STANDALONE` steps that succeeded, `get()` the new hour and set
  `description_dropped=True` if its `hour_description` doesn't hold what we
  sent. If the create returned no id, skip the check and treat it as dropped.
- Writes go through `create`, so read-only mode raises `ReadOnlyError`
  before the first POST. That error is not caught per step; it ends the run.

### CLI: `galaxy hours copy SOURCE_USER TARGET_USER`

In `cli/hours.py`. Options: `--dry-run`, plus the global `--yes`/`--json`.

1. Build the plan and print it: a table of the steps (source hour id, start,
   hours, status, kind, need title), then the already-present hours.
2. If there are no steps, say so and exit 0. If `--dry-run` is set, stop
   here.
3. Call `confirm_write` once, with `POST /hours ×N (source → target)`.
4. Run `copy` and print each result: the new hour id, an error, or a warning
   that the description was dropped.
5. Exit 1 if any step failed. A dropped description is a warning, not a
   failure.

With `--json` the command always prints one object on stdout:
`{"source_user", "target_user", "already_present": [ids], "denied": [ids], "steps": [... with
body], "results": null | [rows]}`. `results` is `null` on a dry run or when
there is nothing to copy. Each result row has `description_check` (`kept`,
`dropped`, `unverified` or `null`). Without `--yes` (and not `--dry-run`) the
plan table goes to stderr before the confirmation, so the operator sees what
they approve. Status lines ("nothing to copy", already-present ids) go to
stderr, and no plan table is printed when there are no steps.

## Error handling

| Situation | Behaviour |
|---|---|
| source == target | `ValueError` / CLI usage error before any request |
| Source has no hours | empty plan, "nothing to copy", exit 0 |
| Source or target user doesn't exist | `users.hours` returns `[]` on 404. The source then has nothing to copy; a missing target fails on the first POST (422) |
| One POST fails (422/403/5xx) | that step is recorded as failed, the rest still run, exit 1 |
| Read-only mode | `ReadOnlyError` on the first write |
| `hour_description` not kept | `description_dropped`, shown as a warning |

## Testing

Mocked-API tests in `tests/test_events_hours.py` style (or a new
`tests/test_copy_hours.py`):

- the plan covers an individual hour, a linked hour (with `response_id`) and
  a stand-alone hour (need name in the description, original description
  kept)
- `user_id` is rewritten and the source's `response_id` is never sent
- already-present skip, including one-to-one matching of duplicates
- responses are fetched once per need
- `copy` carries on past a failed POST and reports it
- `description_dropped` is set when the re-fetch lacks the description
- read-only mode blocks the copy
- CLI: `--dry-run` makes no writes, declining the prompt makes no writes,
  exit code 1 on a failure, `--json` output

## Pre-implementation check

Before relying on the stand-alone path, POST one hour with `hour_description`
against the live API and GET it back. If the field isn't kept, choose a new
place for the need name before building that path.

## Docs

Add the command to `doc/source/cli.rst` and the library methods to
`doc/source/api.rst`. Document what is lost on copy.
