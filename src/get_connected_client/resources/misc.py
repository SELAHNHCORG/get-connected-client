"""The ``/clusters`` namespace, plus the site's read-only lookup lists.

``Clusters`` is a small namespace with no ``patch`` (agencies attach to
clusters; see :meth:`~get_connected_client.resources.agencies.Agencies.clusters`).
``Lookups`` bundles four unrelated flat GET-only endpoints -- ``/causes``,
``/interests``, ``/impacts`` and ``/questions/registration`` -- that share
no ``{id}`` and no request shape, only the fact that each is a fixed list
the site defines up front.
"""

from __future__ import annotations

import builtins
from typing import Any

from ..models.common import Cause, Cluster, Impact, Interest, Question
from .base import DeleteMixin, GetMixin, ListMixin, Resource


class Clusters(
    ListMixin[Cluster], GetMixin[Cluster], DeleteMixin[Cluster], Resource[Cluster]
):
    """Clusters -- named groupings agencies attach to.

    This namespace covers every ``/clusters`` endpoint in ``doc/api.yml`` --
    2 of 2 paths, 5 of 5 operations, full coverage. Only active clusters are
    returned.

    :meth:`create` and :meth:`update` are defined here, not inherited: both
    answer with the site's whole list of active clusters. There is no
    ``patch``, since a cluster has one writable field.

    ``GET /clusters`` declares no query parameters at all in the spec -- not
    even the usual paging trio ``per_page``/``since_id``/``since_created`` --
    unlike every other list endpoint in this API.
    :meth:`~get_connected_client.resources.base.ListMixin.list` still accepts
    them, for the same call signature as every other namespace; any
    unrecognized parameter is simply not documented as doing anything.
    """

    path = "/clusters"
    model = Cluster

    def _all(self, payload: Any) -> builtins.list[Cluster]:
        """Parse the full cluster list that a write answers with."""
        rows = payload.get("data") if isinstance(payload, dict) else None
        if isinstance(rows, dict):
            rows = [rows]
        if not isinstance(rows, list):
            return []
        return [self._parse(row) for row in rows if isinstance(row, dict)]

    def create(self, *, name: str) -> builtins.list[Cluster]:
        """Create a cluster. Find it by *name* in the returned list."""
        body = self._wire_body({"name": name})
        return self._all(self._client.request("POST", self._url(), json=body))

    def update(self, id: int, *, name: str) -> builtins.list[Cluster]:
        """Rename a cluster; the agencies in it follow the new name."""
        body = self._wire_body({"name": name})
        return self._all(self._client.request("PUT", self._url(id), json=body))


class Lookups(Resource[Cause]):
    """Read-only site-wide lookups, each with no ``{id}`` of its own.

    Covers ``/causes``, ``/interests``, ``/impacts`` and
    ``/questions/registration`` -- 4 of 4 paths, 4 of 4 operations, full
    coverage. ``path``/``model`` are unused placeholders required by
    :class:`~get_connected_client.resources.base.Resource`: each method below
    names its own endpoint and return model directly, since the four
    endpoints have nothing in common but being flat, unpaginated, GET-only
    lists.
    """

    path = ""
    model = Cause

    def causes(self) -> list[Cause]:
        """The site's available causes."""
        return self._get_list("/causes", Cause)

    def interests(self) -> list[Interest]:
        """The site's available interests."""
        return self._get_list("/interests", Interest)

    def impacts(self) -> list[Impact]:
        """The site's available impact areas."""
        return self._get_list("/impacts", Impact)

    def registration_questions(self) -> list[Question]:
        """The site's custom registration questions."""
        return self._get_list("/questions/registration", Question)
