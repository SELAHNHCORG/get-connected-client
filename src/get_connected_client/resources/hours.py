"""The ``/hours`` namespace: plain CRUD, plus copying hours between users."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any

from pydantic import ValidationError

from ..exceptions import GalaxyError, ReadOnlyError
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


class DescriptionCheck(str, Enum):
    """Whether a stand-alone copy's ``hour_description`` was read back intact."""

    #: The re-read hour has the description that was sent.
    KEPT = "kept"
    #: The re-read succeeded and the description differs: the server dropped it.
    DROPPED = "dropped"
    #: No id came back, or the re-read failed, so nothing is known.
    UNVERIFIED = "unverified"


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
    start and hours; status is ignored, since the API may change it), which
    are not copied again. ``denied`` holds the source hours with status
    ``denied``, which are never copied.
    """

    source_user: int
    target_user: int
    steps: list[CopyStep]
    already_present: list[Hour]
    denied: list[Hour]


@dataclass(frozen=True)
class CopyResult:
    """The outcome of one :class:`CopyStep`.

    ``error`` is set when the POST failed. ``description_check`` is ``None``
    for a step that is not stand-alone and for a failed step. For a created
    stand-alone copy it says whether the ``hour_description`` that was sent
    (the field is not in the API's request schema) was read back:
    :attr:`DescriptionCheck.DROPPED` only when the re-read succeeded and the
    text differs, :attr:`DescriptionCheck.UNVERIFIED` when no id came back or
    the re-read failed.

    ``error`` is a :class:`GalaxyError` for a refused POST. A pydantic
    ``ValidationError`` means the API answered with a body the model rejects,
    so the hour may have been created anyway (a re-run's already-present skip
    will see it).
    """

    step: CopyStep
    created: Hour | dict[str, Any] | None = None
    error: Exception | None = None
    description_check: DescriptionCheck | None = None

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


def _hour_key(hour: Hour) -> tuple[str, str]:
    """What makes two hours "the same" for :meth:`Hours.plan_copy`'s skip.

    The start and the hours; status is left out because the API may save a
    copy under a different status. ``hour_hours`` is compared as a number, so ``"3"`` equals ``"3.00"``; a
    value that is not a number is compared as written.
    """
    raw = hour.hour_hours or ""
    try:
        hours = format(Decimal(raw).normalize(), "f")
    except InvalidOperation:
        hours = raw
    return (hour.hour_date_start or "", hours)


def _need_description(need: NeedMini, original: str | None) -> str:
    """The ``hour_description`` of a stand-alone copy of a need hour."""
    text = f"Need: {need.need_title or f'#{need.id}'}"
    return f"{text} - {original}" if original else text


#: Longest ``hour_description`` that ``POST /hours`` accepts.
_DESCRIPTION_MAX = 255

#: Fields a copy takes from the source hour under the same name.
_COPIED_FIELDS = (
    "hour_hours",
    "hour_status",
    "hour_miles",
    "hour_location",
    "hour_contact_name",
    "hour_contact_details",
    "hour_relationship",
)


def _copy_body(hour: Hour, target_user: int) -> dict[str, Any]:
    """The ``POST /hours`` body that re-creates *hour* on *target_user*.

    Built apart from :meth:`Hours.to_request`, which describes the PUT: the
    two endpoints take different schemas.
    """
    body: dict[str, Any] = {
        name: value
        for name in _COPIED_FIELDS
        if (value := getattr(hour, name)) is not None
    }
    if hour.hour_date_start is not None:
        body["hour_start"] = hour.hour_date_start
    if hour.groups is not None:
        body["group_ids"] = _id_strs(hour.groups)
    body["user_id"] = str(target_user)
    if hour.hour_description:
        body["hour_description"] = hour.hour_description[:_DESCRIPTION_MAX]
    return body


class Hours(
    ListMixin[Hour],
    GetMixin[Hour],
    CreateMixin[Hour],
    UpdateMixin[Hour],
    DeleteMixin[Hour],
    Resource[Hour],
):
    """Volunteer hour records.

    This namespace covers every ``/hours`` endpoint in ``doc/api.yml`` -- 2 of
    2 paths, 5 of 5 operations, full coverage. There are no sub-resources: just
    CRUD on the collection and the row --
    :meth:`~get_connected_client.resources.base.ListMixin.list`,
    :meth:`~get_connected_client.resources.base.GetMixin.get`,
    :meth:`~get_connected_client.resources.base.CreateMixin.create`,
    :meth:`~get_connected_client.resources.base.UpdateMixin.update`,
    :meth:`~get_connected_client.resources.base.DeleteMixin.delete`, inherited
    from the mixins.

    It also offers :meth:`plan_copy` and :meth:`copy`, which re-create one
    user's hours on another user's account using ``/hours`` plus reads of ``/users/{id}/hours`` and
    ``/needs/{id}/responses``.

    Unlike ``/events``, ``/hours`` list does accept ``show_inactive``::

        client.hours.list(show_inactive=True)

    .. note::
       ``response_id`` ties an hour to the response it was logged against
       and is **never returned by** ``GET`` -- the read object carries a
       ``need`` object instead, and ``need.id`` is not a response id.
       :meth:`to_request` therefore cannot carry it, and a merged update on a
       need-linked hour (``hour_type == "need"``) sends it absent, which may
       detach the hour from its response. Look the id up with
       ``client.needs.responses(hour.need.id)`` and match on the volunteer
       (``response.user.id == hour.user.id``), then pass ``response_id=`` to
       :meth:`~get_connected_client.resources.base.UpdateMixin.patch` to
       preserve the link.
    """

    path = "/hours"
    model = Hour
    request_fields = frozenset(
        {
            "group_ids",
            "hour_contact_details",
            "hour_contact_name",
            "hour_hours",
            "hour_location",
            "hour_miles",
            "hour_relationship",
            "hour_start",
            "hour_status",
            "response_id",
            "user_id",
        }
    )

    required_fields = frozenset(
        {
            "hour_hours",
            "hour_start",
            "hour_status",
        }
    )

    def to_request(self, obj: Hour) -> dict[str, Any]:
        """Flatten a fetched hour record into the shape ``PUT /hours/{id}`` wants.

        The request schema names the volunteer as ``user_id``, the groups as
        ``group_ids`` and the start as ``hour_start``; the read object nests
        the first two and calls the third ``hour_date_start``. Ids are sent
        as strings.

        ``response_id`` has no counterpart on the read object at all -- see
        the class docstring's note. ``hour_start`` is required by the PUT,
        so a fetched record with no ``hour_date_start`` yields a body
        without it and the caller must supply it.

        :param obj: the fetched hour record.
        :return: the request body.
        """
        body = super().to_request(obj)
        if obj.hour_date_start is not None:
            body["hour_start"] = obj.hour_date_start
        if (user_id := _id_str(obj.user)) is not None:
            body["user_id"] = user_id
        if obj.groups is not None:
            body["group_ids"] = _id_strs(obj.groups)
        return body

    # -- copy between users ----------------------------------------------

    def plan_copy(self, source_user: int, target_user: int) -> CopyPlan:
        """Work out how to copy every hour of *source_user* to *target_user*.

        Only reads, so it works on a read-only client. Each source hour
        becomes a :class:`CopyStep` whose body is the source hour in
        ``POST /hours`` shape:

        * no need -- :attr:`CopyKind.INDIVIDUAL`;
        * a need the target has responded to -- :attr:`CopyKind.LINKED`,
          with the target's ``response_id``;
        * a need the target has not responded to --
          :attr:`CopyKind.STANDALONE`, with ``Need: <title>`` in
          ``hour_description`` (``POST /hours`` refuses a need hour for a
          user with no response to it). A need object with no id cannot be
          looked up, so it is stand-alone too.

        An original ``hour_description`` is carried on every kind (a
        stand-alone copy prefixes it with the need name), cut to the 255
        characters the API accepts.

        A source hour whose ``hour_status`` is ``denied`` (any case) is not
        copied; it goes to :attr:`CopyPlan.denied`. This is decided before the
        next check, so a denied hour never uses up a twin on the target.

        A source hour the target already has -- same ``hour_date_start`` and
        ``hour_hours``, whatever the status, matched one-to-one -- goes to
        :attr:`CopyPlan.already_present` instead, so a re-run copies only
        what is missing.

        Not copied, because the request schema cannot carry them (or the
        server computes them): the end date, source, parent, type and the
        original creation time.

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
        denied: list[Hour] = []
        for hour in source:
            if (hour.hour_status or "").lower() == "denied":
                denied.append(hour)
                continue
            key = _hour_key(hour)
            if present[key]:
                present[key] -= 1
                skipped.append(hour)
                continue
            body = _copy_body(hour, target_user)
            need = hour.need
            if need is None:
                kind = CopyKind.INDIVIDUAL
            else:
                response_id = None
                if need.id is not None:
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
                    )[:_DESCRIPTION_MAX]
            steps.append(CopyStep(source=hour, body=body, kind=kind))
        return CopyPlan(
            source_user=source_user,
            target_user=target_user,
            steps=steps,
            already_present=skipped,
            denied=denied,
        )

    def _response_of(self, need_id: int, user_id: int) -> int | None:
        """The id of *user_id*'s first response to *need_id*, if they have one.

        The response's status is not considered.
        """
        for response in self._client.needs.responses(need_id):
            if response.user is not None and response.user.id == user_id:
                return response.id
        return None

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
            except (GalaxyError, ValidationError) as error:
                results.append(CopyResult(step=step, error=error))
                continue
            check = None
            if step.kind is CopyKind.STANDALONE:
                check = self._kept(
                    _new_id(created), step.body.get("hour_description", "")
                )
            results.append(
                CopyResult(step=step, created=created, description_check=check)
            )
        return results

    def _kept(self, hour_id: int | None, description: str) -> DescriptionCheck:
        """Re-read hour *hour_id* and compare its description with *description*."""
        if hour_id is None:
            return DescriptionCheck.UNVERIFIED
        try:
            fetched = self.get(hour_id).hour_description
        except (GalaxyError, ValidationError):
            return DescriptionCheck.UNVERIFIED
        same = " ".join((fetched or "").split()) == " ".join(description.split())
        return DescriptionCheck.KEPT if same else DescriptionCheck.DROPPED
