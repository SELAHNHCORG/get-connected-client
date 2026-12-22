"""The ``/responses`` namespace: plain CRUD, no sub-resources."""

from __future__ import annotations

from typing import Any

from ..models.responses import Response
from .base import (
    CreateMixin,
    DeleteMixin,
    GetMixin,
    ListMixin,
    Resource,
    UpdateMixin,
    _id,
)


class Responses(
    ListMixin[Response],
    GetMixin[Response],
    CreateMixin[Response],
    UpdateMixin[Response],
    DeleteMixin[Response],
    Resource[Response],
):
    """Volunteer responses (sign-ups) to needs.

    This namespace covers every ``/responses`` endpoint in ``doc/api.yml`` -- 2
    of 2 paths, 5 of 5 operations, full coverage. There are no sub-resources:
    just CRUD on the collection and the row --
    :meth:`~get_connected_client.resources.base.ListMixin.list`,
    :meth:`~get_connected_client.resources.base.GetMixin.get`,
    :meth:`~get_connected_client.resources.base.CreateMixin.create`,
    :meth:`~get_connected_client.resources.base.UpdateMixin.update`,
    :meth:`~get_connected_client.resources.base.DeleteMixin.delete`, inherited
    from the mixins.

    :meth:`~get_connected_client.resources.base.ListMixin.list` accepts
    ``show_inactive`` in addition to the standard paging filters::

        client.responses.list(show_inactive=True)

    .. note::
       The ``PUT`` changes only the note, phone, waiver agreement and existing
       answers; it can't move a response to another shift, need, user or
       team.
    """

    path = "/responses"
    model = Response
    request_fields = frozenset(
        {
            "need_id",
            "questions",
            "response_note",
            "response_phone",
            "response_waiver_agree",
            "user_id",
        }
    )

    required_fields = frozenset(
        {
            "need_id",
            "user_id",
        }
    )

    numeric_fields = frozenset(
        {
            "initiative_id",
            "need_id",
            "schedule_ids",
            "team_id",
            "user_id",
        }
    )

    def to_request(self, obj: Response) -> dict[str, Any]:
        """Flatten a fetched response into the shape ``PUT /responses/{id}`` wants.

        The two required write fields live inside nested read objects:
        ``need.id`` becomes ``need_id`` and ``user.id`` becomes ``user_id``.
        They identify the request only and do not move the response. Either
        can be passed explicitly if the nested object is absent.

        ``questions`` has no counterpart on the read object (its ``answers``
        are a different shape), so it is never in the result. Answers are
        left as they are unless ``questions=`` is passed to
        :meth:`~get_connected_client.resources.base.UpdateMixin.patch`.

        :param obj: the fetched response.
        :return: the request body.
        """
        body = super().to_request(obj)
        if (need_id := _id(obj.need)) is not None:
            body["need_id"] = need_id
        if (user_id := _id(obj.user)) is not None:
            body["user_id"] = user_id
        return body
