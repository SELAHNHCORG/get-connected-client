"""The interactive gates in front of every CLI write against production.

:func:`confirm_write` shows the body a command will send -- every ``create``,
every ``delete``, and an ``update --replace`` -- verbatim apart from number
conversion. :func:`confirm_patch` is the merged-``update`` gate: the body on
the wire is the required fields plus the changes, so it shows only the fields
that change. :func:`warn_missing_required` names the required fields the record
could not supply, and :func:`warn_blank_required` those it holds blank.
"""

from __future__ import annotations

import json
from typing import Any

import typer
from rich.table import Table
from rich.text import Text

from ..resources.base import PatchPlan
from ._output import console, err_console


def confirm_write(state: Any, description: str, payload: Any = None) -> None:
    """Show what is about to be written and require consent (unless ``--yes``).

    :raises typer.Abort: the operator declined.
    """
    if state.assume_yes:
        return
    console.print(f"[bold red]About to write to the API:[/] {description}")
    if payload is not None:
        console.print_json(json.dumps(payload, default=str))
    if not typer.confirm("Proceed?"):
        raise typer.Abort()


def _cell(value: Any) -> Text:
    """Render one table cell; user data goes through ``Text`` so a ``[`` in a
    value can never be read as rich markup."""
    if value is None:
        return Text("(none)", style="dim")
    if isinstance(value, str):
        return Text(value)
    return Text(json.dumps(value, default=str))


def warn_missing_required(plan: PatchPlan) -> None:
    """Say which required fields the merged body lacks, if any.

    Printed to stderr whether or not the prompt is shown, so ``--yes`` runs
    still hear about a PUT the API will almost certainly reject. It never
    blocks: the API is the authority and the vendored spec is imperfect.
    """
    if plan.missing_required:
        err_console.print(
            "[yellow]Warning:[/] the body lacks fields the API marks required: "
            + ", ".join(plan.missing_required)
            + " -- the write will likely be rejected (422). Pass them explicitly."
        )


def warn_blank_required(plan: PatchPlan) -> None:
    """Say which required fields the record holds blank, if any.

    Like :func:`warn_missing_required`: stderr, with or without ``--yes``, and
    never blocking.
    """
    if plan.blank_required:
        err_console.print(
            "[yellow]Warning:[/] these required fields are blank on the record: "
            + ", ".join(plan.blank_required)
            + " -- the API may reject them (422). Pass them explicitly."
        )


def warn_end_unchanged() -> None:
    """Say that an hour record's end time will not move with the update.

    Like :func:`warn_missing_required`: stderr, with or without ``--yes``, and
    never blocking.
    """
    err_console.print(
        "[yellow]Warning:[/] the end time was left unchanged: it could not be "
        "worked out from the start and hours. Pass hour_date_end in --data to set it."
    )


def confirm_patch(state: Any, description: str, plan: PatchPlan) -> None:
    """Show only what a merged update changes and require consent.

    The payload on the wire is the record's required fields plus the changes
    (see
    :meth:`~get_connected_client.resources.base.UpdateMixin.prepare_patch`).
    The table lists the changed fields alone, current value beside new, and
    the prompt says when required fields go with them.

    Values are folded across as many lines as they take, never truncated:
    for the same reason :mod:`~get_connected_client.cli._output` never
    ellipsises a value the operator must see, nobody should approve a write
    whose value the prompt cut short.

    :raises typer.Abort: the operator declined.
    """
    warn_missing_required(plan)
    warn_blank_required(plan)
    if state.assume_yes:
        return
    # Not every endpoint requires fields, and the caller may have named them all.
    suffix = " (with the record's required fields)" if plan.carried else ""
    console.print(f"[bold red]About to write to the API:[/] {description}{suffix}")
    table = Table(show_header=True, header_style="bold", box=None, pad_edge=False)
    table.add_column("field", overflow="fold")
    table.add_column("current", overflow="fold")
    table.add_column("new", overflow="fold")
    for change in plan.changes:
        table.add_row(change.field, _cell(change.old), _cell(change.new))
    console.print(table)
    if not typer.confirm("Proceed?"):
        raise typer.Abort()
