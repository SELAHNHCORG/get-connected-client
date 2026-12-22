"""``galaxy hours`` -- the /hours endpoints on the command line.

Every command that changes anything on the server goes through
:mod:`~get_connected_client.cli._confirm` first.

The paths shown in those prompts are built with the resource's own
:meth:`~get_connected_client.resources.base.Resource.url`, never hand-typed, so
what the operator is asked to approve is exactly what goes on the wire.
"""

from __future__ import annotations

import json
from typing import Any

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.table import Table

from ..client import MAX_PER_PAGE
from ..resources.hours import CopyPlan, CopyResult, CopyStep, DescriptionCheck
from ._confirm import confirm_write, warn_end_unchanged
from ._output import (
    OutputFormat,
    console,
    err_console,
    output,
    output_one,
    output_result,
)
from ._state import _merge_fields, get_state, handle_errors
from ._times import format_time, merged_end, parse_time, replaced_end
from ._update import REPLACE, reject_id, run_update

hours_app = typer.Typer(help="Manage hours.", no_args_is_help=True)

#: Columns for the ``list`` table -- enough to identify a row and act on it.
LIST_COLUMNS = ["id", "hour_hours", "hour_date_start", "hour_status"]

_ID = typer.Argument(..., help="ID of the hour record.")


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


@hours_app.command("list")
@handle_errors
def list_hours(
    ctx: typer.Context,
    per_page: int = typer.Option(
        MAX_PER_PAGE, "--per-page", max=MAX_PER_PAGE, min=1, help="Rows per request."
    ),
    since_id: int | None = typer.Option(
        None, "--since-id", help="Only ids above this."
    ),
    since_created: str | None = typer.Option(
        None, "--since-created", help="Created since 'YYYY-MM-DD HH:MM'."
    ),
    since_updated: str | None = typer.Option(
        None, "--since-updated", help="Updated since 'YYYY-MM-DD HH:MM'."
    ),
    show_inactive: bool | None = typer.Option(
        None,
        "--show-inactive/--no-show-inactive",
        help="Include inactive hour records; omit for the server default.",
    ),
) -> None:
    """List hour records, paging through every match."""
    state = get_state(ctx)
    rows = state.client.hours.list(
        per_page=per_page,
        since_id=since_id,
        since_created=since_created,
        since_updated=since_updated,
        # Tri-state, passed through untouched: None omits the parameter and
        # takes the server default, True sends Yes, False sends No.
        show_inactive=show_inactive,
    )
    output(state, rows, LIST_COLUMNS, title="Hours")


@hours_app.command("get")
@handle_errors
def get_hour(ctx: typer.Context, id: int = _ID) -> None:
    """Show one hour record."""
    state = get_state(ctx)
    output_one(state, state.client.hours.get(id))


def _hour_fields(
    data: str | None,
    user_id: int | None,
    response_id: int | None,
    hours: str | None,
    miles: str | None,
    start: str | None,
    status: str | None,
) -> dict[str, Any]:
    """Map the friendly options onto the spec's ``hour_*``/``*_id`` field names."""
    return _merge_fields(
        data,
        user_id=user_id,
        response_id=response_id,
        hour_hours=hours,
        hour_miles=miles,
        hour_start=start,
        hour_status=status,
    )


@hours_app.command("create")
@handle_errors
def create_hour(
    ctx: typer.Context,
    user_id: int | None = typer.Option(
        None, "--user-id", help="ID of the user the hours belong to."
    ),
    response_id: int | None = typer.Option(
        None, "--response-id", help="ID of the need response these hours are for."
    ),
    hours: str | None = typer.Option(None, "--hours", help="Number of hours."),
    miles: str | None = typer.Option(None, "--miles", help="Number of miles."),
    start: str | None = typer.Option(
        None, "--start", help="Start datetime, e.g. '2024-03-01 08:00:00'."
    ),
    status: str | None = typer.Option(
        None,
        "--status",
        help="approved, inactive, pending, denied or entered.",
    ),
    data: str | None = typer.Option(
        None, "--data", help="JSON object of any further hour_* fields."
    ),
) -> None:
    """Create an hour record."""
    state = get_state(ctx)
    fields = _hour_fields(data, user_id, response_id, hours, miles, start, status)
    confirm_write(state, f"POST {state.client.hours.url()}", fields)
    output_result(state, state.client.hours.create(**fields))


def _normal_start(start: str) -> str:
    """``--start`` in the form it is sent, or a usage error.

    The API validates ``hour_start`` but saves ``hour_date_start`` as sent, and
    the value goes under the second name, so it is checked here.
    """
    parsed = parse_time(start)
    if parsed is None:
        raise typer.BadParameter(
            "must be a date and time with no timezone offset, e.g. "
            "'2024-03-01 08:00:00'",
            param_hint="--start",
        )
    return format_time(parsed)


def _with_times(
    state: Any, id: int, fields: dict[str, Any], *, replace: bool
) -> dict[str, Any]:
    """Make an update of the start or the length move the end time too.

    ``PUT /hours/{id}`` ignores ``hour_start``, so it is sent as
    ``hour_date_start``, and the end is computed by
    :func:`~get_connected_client.cli._times.merged_end` -- or, with *replace*,
    which fetches nothing,
    :func:`~get_connected_client.cli._times.replaced_end`. An ``hour_date_end``
    from ``--data`` is left alone. Warns when the end should move but cannot
    be worked out.
    """
    fields = dict(fields)
    if "hour_start" in fields:
        fields.setdefault("hour_date_start", fields.pop("hour_start"))
    timed = fields.keys() & {"hour_date_start", "hour_hours"}
    if "hour_date_end" in fields or not timed:
        return fields
    if replace:
        end = replaced_end(fields)
    else:
        record = state.client.hours.get(id)
        changes, end = merged_end(
            fields, record.hour_date_start, record.hour_date_end, record.hour_hours
        )
        if not changes:
            return fields
    if end is not None:
        fields["hour_date_end"] = end
    elif fields.get("hour_date_start", "") is not None:  # not a null start
        warn_end_unchanged()
    return fields


@hours_app.command("update")
@handle_errors
def update_hour(
    ctx: typer.Context,
    id: int = _ID,
    hours: str | None = typer.Option(
        None,
        "--hours",
        help=(
            "Number of hours; the end becomes the start plus these (with "
            "--replace, only if --start is also given)."
        ),
    ),
    miles: str | None = typer.Option(None, "--miles", help="Number of miles."),
    start: str | None = typer.Option(
        None,
        "--start",
        help=(
            "Start, 'YYYY-MM-DD HH:MM[:SS]' or a date for midnight, without a "
            "timezone offset. The end moves with it (with --replace, only if "
            "--hours is also given)."
        ),
    ),
    status: str | None = typer.Option(
        None,
        "--status",
        help="approved, inactive, pending, denied or entered.",
    ),
    data: str | None = typer.Option(
        None,
        "--data",
        help="JSON object of any further hour_* fields; dates are sent as written.",
    ),
    replace: bool = REPLACE,
) -> None:
    """Update an hour record, merging the fields you name over the current one.

    A new start moves the end by the same amount; new hours set the end to the
    start plus those hours. With --replace nothing is fetched, so the end is
    set only when both are given. A warning says when the end should have moved
    but could not be worked out.
    """
    state = get_state(ctx)
    if start is not None:
        start = _normal_start(start)
    fields = _hour_fields(data, None, None, hours, miles, start, status)
    reject_id(fields)
    run_update(
        state,
        state.client.hours,
        id,
        _with_times(state, id, fields, replace=replace),
        replace=replace,
    )


@hours_app.command("delete")
@handle_errors
def delete_hour(ctx: typer.Context, id: int = _ID) -> None:
    """Delete an hour record (a soft delete: the record is marked inactive)."""
    state = get_state(ctx)
    confirm_write(state, f"DELETE {state.client.hours.url(id)}")
    state.client.hours.delete(id)
    output_result(state)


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


def _print_plan(plan: CopyPlan, target: Console) -> None:
    """Print the plan's steps as a table on *target*."""
    table = Table(
        title=f"Copy hours: user {plan.source_user} -> user {plan.target_user}"
    )
    for col in _PLAN_COLUMNS:
        table.add_column(col)
    for step in plan.steps:
        row = _step_row(step)
        table.add_row(*[str(row[c]) for c in _PLAN_COLUMNS])
    target.print(table)


def _envelope(plan: CopyPlan, results: list[CopyResult] | None) -> dict[str, Any]:
    """The one JSON object ``--json`` prints, whatever the run did."""
    return {
        "source_user": plan.source_user,
        "target_user": plan.target_user,
        "already_present": [h.id for h in plan.already_present],
        "denied": [h.id for h in plan.denied],
        "steps": [{**_step_row(s), "body": s.body} for s in plan.steps],
        "results": None if results is None else [_result_row(r) for r in results],
    }


def _result_row(result: CopyResult) -> dict[str, Any]:
    check = result.description_check
    return {
        "source_id": result.step.source.id,
        "kind": result.step.kind.value,
        "new_id": result.created_id,
        "error": str(result.error) if result.error else None,
        "description_check": check.value if check else None,
    }


def _result_text(result: CopyResult) -> str:
    if isinstance(result.error, ValidationError):
        return "error: response unreadable; the hour may exist - re-run to reconcile"
    return f"error: {result.error}" if result.error else "created"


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
    (same start and hours) are skipped, so a re-run copies only what
    is missing. Denied hours are not copied. A need hour is attached to the target's response to that
    need; if the target has none, it is copied as a stand-alone hour with
    the need's name in its description. Not copied: the end date (the server
    computes it), source, parent, type and original creation time.
    """
    if source_user == target_user:
        raise typer.BadParameter("SOURCE_USER and TARGET_USER must differ.")
    state = get_state(ctx)
    hours = state.client.hours
    plan = hours.plan_copy(source_user, target_user)
    as_json = state.format is OutputFormat.JSON

    if not as_json:
        if plan.steps:
            _print_plan(plan, console)
        if plan.already_present:
            ids = ", ".join(str(h.id) for h in plan.already_present)
            err_console.print(f"Already on the target, skipped: {ids}")
        if plan.denied:
            ids = ", ".join(str(h.id) for h in plan.denied)
            err_console.print(f"Denied, not copied: {ids}")
        if not plan.steps:
            err_console.print("nothing to copy")
    if dry_run or not plan.steps:
        if as_json:
            console.print_json(json.dumps(_envelope(plan, None), default=str))
        return
    if as_json and not state.assume_yes:
        # stdout is reserved for the JSON object; show the plan on stderr so
        # the operator sees what they approve.
        _print_plan(plan, err_console)

    confirm_write(
        state,
        f"POST {hours.url()} x{len(plan.steps)} "
        f"(user {source_user} -> user {target_user})",
    )
    results = hours.copy(plan)

    if as_json:
        console.print_json(json.dumps(_envelope(plan, results), default=str))
    else:
        output(
            state,
            [{**_result_row(r), "result": _result_text(r)} for r in results],
            _RESULT_COLUMNS,
        )
    for r in results:
        origin = f"(from {r.step.source.id})"
        if r.description_check is DescriptionCheck.DROPPED:
            err_console.print(
                f"[yellow]warning:[/] hour {r.created_id} {origin} "
                "did not keep its hour_description; the need name was not saved."
            )
        elif r.description_check is DescriptionCheck.UNVERIFIED:
            err_console.print(
                f"[yellow]warning:[/] could not confirm hour "
                f"{r.created_id if r.created_id is not None else '?'} {origin} "
                "kept its hour_description."
            )
    if any(r.error for r in results):
        raise typer.Exit(code=1)
