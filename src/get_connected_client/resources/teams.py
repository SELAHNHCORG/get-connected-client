"""The ``/teams`` namespace: list/get/create/delete plus membership."""

from __future__ import annotations

from typing import Any

from ..models.teams import Team
from .base import CreateMixin, DeleteMixin, GetMixin, ListMixin, Resource


class Teams(
    ListMixin[Team],
    GetMixin[Team],
    CreateMixin[Team],
    DeleteMixin[Team],
    Resource[Team],
):
    """Teams -- a group of volunteers responding together to a single need.

    This namespace covers every ``/teams`` endpoint in ``doc/api.yml`` -- 3
    of 3 paths, 6 of 6 operations, full coverage, nothing excluded. They
    group as:

    * **CRUD**, minus update --
      :meth:`~get_connected_client.resources.base.ListMixin.list`,
      :meth:`~get_connected_client.resources.base.GetMixin.get`,
      :meth:`~get_connected_client.resources.base.CreateMixin.create`,
      :meth:`~get_connected_client.resources.base.DeleteMixin.delete`,
      inherited from the mixins. There is no ``UpdateMixin``: the spec defines
      no ``PUT /teams/{id}``.
    * **Membership** -- :meth:`add_member`/:meth:`remove_member`.

    :meth:`~get_connected_client.resources.base.ListMixin.list` accepts
    ``show_inactive`` in addition to the standard paging filters.
    """

    path = "/teams"
    model = Team
    numeric_fields = frozenset({"need_id", "sch_id", "user_id"})

    # -- members ------------------------------------------------------

    def add_member(
        self, id: int, member: int, *, sch_id: int, leader: bool = False
    ) -> Any:
        """Sign *member* (a user id) up for the team's need.

        Both options apply only to a new sign-up: a user already signed up
        with the team keeps their shift and leader flag (an inactive sign-up is
        reactivated).

        :param sch_id: the shift for a new sign-up; an active shift of the
            team's need.
        :param leader: make a new sign-up a team leader.
        """
        body: dict[str, Any] = {"sch_id": sch_id}
        if leader:
            body["leader"] = "Yes"
        return self._client.request(
            "POST", self._url(id, "member", member), json=self._wire_body(body)
        )

    def remove_member(self, id: int, member: int) -> Any:
        """Detach *member* (a user id) from this team."""
        return self._client.request("DELETE", self._url(id, "member", member))
