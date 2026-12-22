"""The ``/events`` namespace: CRUD plus the RSVP list."""

from __future__ import annotations

from typing import Any

from ..models.events import Event, EventRsvp
from .base import (
    CreateMixin,
    DeleteMixin,
    GetMixin,
    ListMixin,
    Resource,
    UpdateMixin,
    _names,
)


class Events(
    ListMixin[Event],
    GetMixin[Event],
    CreateMixin[Event],
    UpdateMixin[Event],
    DeleteMixin[Event],
    Resource[Event],
):
    """Agency events.

    This namespace covers every ``/events`` endpoint in ``doc/api.yml`` -- 3 of
    3 paths, 6 of 6 operations, full coverage. They group as:

    * **CRUD** on the collection and the row --
      :meth:`~get_connected_client.resources.base.ListMixin.list`,
      :meth:`~get_connected_client.resources.base.GetMixin.get`,
      :meth:`~get_connected_client.resources.base.CreateMixin.create`,
      :meth:`~get_connected_client.resources.base.UpdateMixin.update`,
      :meth:`~get_connected_client.resources.base.DeleteMixin.delete`,
      inherited from the mixins.
    * **Read-only** sub-resource -- :meth:`rsvps`.

    :meth:`~get_connected_client.resources.base.ListMixin.list` accepts
    ``show_inactive`` in addition to the standard paging filters.
    """

    path = "/events"
    model = Event
    request_fields = frozenset(
        {
            "event_address",
            "event_address2",
            "event_all_day",
            "event_area",
            "event_area_id",
            "event_capacity",
            "event_city",
            "event_comments",
            "event_contact",
            "event_country",
            "event_date_end",
            "event_date_start",
            "event_description",
            "event_email",
            "event_location",
            "event_phone",
            "event_postal",
            "event_rsvp",
            "event_state",
            "event_status",
            "event_time_zone",
            "event_title",
            "tags",
        }
    )

    required_fields = frozenset(
        {
            "event_area",
            "event_area_id",
            "event_date_end",
            "event_date_start",
            "event_description",
            "event_title",
        }
    )

    numeric_fields = frozenset(
        {
            "event_area_id",
            "event_capacity",
        }
    )

    def to_request(self, obj: Event) -> dict[str, Any]:
        """Flatten a fetched event into the shape ``PUT /events/{id}`` wants.

        The read object's ``tags`` are objects; the request schema takes their
        names (an empty name is not a tag). The event's tags are replaced only
        when ``tags`` is sent, so
        :meth:`~get_connected_client.resources.base.UpdateMixin.patch` leaves
        them alone unless it is supplied.

        Four request fields have no counterpart on the read object, so they
        are never in the result: ``event_capacity``, ``event_contact``,
        ``event_phone`` and ``event_time_zone``. Pass them explicitly to
        :meth:`~get_connected_client.resources.base.UpdateMixin.patch` to set
        them.

        The required fields (``event_area``, ``event_area_id``,
        ``event_date_start``, ``event_date_end``, ``event_description`` and
        ``event_title``) come from the read object; a fetched event missing
        one yields a body without it, so supply it explicitly to
        :meth:`~get_connected_client.resources.base.UpdateMixin.patch` in that
        case.

        :param obj: the fetched event.
        :return: the request body.
        """
        body = super().to_request(obj)
        if obj.tags is not None:
            body["tags"] = _names(obj.tags)
        return body

    # -- RSVPs ------------------------------------------------------------

    def rsvps(self, id: int) -> list[EventRsvp]:
        """Everyone invited to this event, with their answer. Read-only."""
        return self._get_list(self._url(id, "rsvp"), EventRsvp)
