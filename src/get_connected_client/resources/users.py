"""The ``/users`` namespace: CRUD plus every user sub-resource."""

from __future__ import annotations

from typing import Any

from ..models.common import (
    AgencyMini,
    BenchmarkMini,
    Cause,
    Extra,
    Interest,
    Tag,
    TrackMini,
)
from ..models.hours import Hour
from ..models.users import (
    RegistrationAnswer,
    User,
    UserOneclick,
    UserOptouts,
    UserQualification,
    UserResponse,
)
from .base import (
    CreateMixin,
    DeleteMixin,
    GetMixin,
    ListMixin,
    Resource,
    UpdateMixin,
    _number,
)


class Users(
    ListMixin[User],
    GetMixin[User],
    CreateMixin[User],
    UpdateMixin[User],
    DeleteMixin[User],
    Resource[User],
):
    """Users and everything hanging off them.

    This namespace covers every ``/users`` endpoint in ``doc/api.yml``
    except the credential-exchange pair -- ``/users/authenticate`` and
    ``/users/login`` -- which live on
    :class:`~get_connected_client.resources.auth.Auth` instead: 21 of 23
    paths, 32 of 34 operations, one method apiece. Rather than enumerate the rest here
    (a list that rots the moment one is added), they group as:

    * **CRUD** on the collection and the row --
      :meth:`~get_connected_client.resources.base.ListMixin.list`,
      :meth:`~get_connected_client.resources.base.GetMixin.get`,
      :meth:`~get_connected_client.resources.base.CreateMixin.create`,
      :meth:`~get_connected_client.resources.base.UpdateMixin.update`,
      :meth:`~get_connected_client.resources.base.DeleteMixin.delete`,
      inherited from the mixins.
    * **Membership** sub-resources, each a read plus add/remove --
      :meth:`agencies`, :meth:`causes`, :meth:`interests` and :meth:`tags`,
      with :meth:`benchmarks` read-and-remove only.
    * **Read-only** sub-resources -- :meth:`hours`, :meth:`qualifications`,
      :meth:`responses` and :meth:`tracks`.
    * **Read/replace** sub-resources, where the write supersedes everything
      stored -- :meth:`extras`/:meth:`set_extras`,
      :meth:`registration_answers`/:meth:`set_registration_answers` and
      :meth:`optouts`/:meth:`add_optout`/:meth:`remove_optout`.
    * **Actions** -- :meth:`send_welcome_email` and :meth:`oneclick`.

    :meth:`~get_connected_client.resources.base.ListMixin.list` accepts the
    endpoint's own filters on top of the standard paging ones::

        client.users.list(user_status="active", user_email_like="@example.com")

    Supported filters: ``user_status``, ``user_fname``, ``user_lname``,
    ``user_email``, ``user_fname_like``, ``user_lname_like`` and
    ``user_email_like``.

    :meth:`~get_connected_client.resources.base.CreateMixin.create` sends mail:
    the site's new-member welcome email goes to the new user, whatever their
    ``user_status``, unless the site skips that template.
    """

    path = "/users"
    model = User
    request_fields = frozenset(
        {
            "user_address",
            "user_address2",
            "user_age_range",
            "user_birthday",
            "user_city",
            "user_comments",
            "user_company",
            "user_company_title",
            "user_country",
            "user_county",
            "user_department",
            "user_disaster",
            "user_email",
            "user_ethnicity",
            "user_fname",
            "user_gender",
            "user_grad_semester",
            "user_grad_year",
            "user_lname",
            "user_mname",
            "user_notes",
            "user_phone",
            "user_phone_cell",
            "user_postal",
            "user_reference_id",
            "user_state",
            "user_status",
            "user_username",
        }
    )

    required_fields = frozenset(
        {
            "user_email",
            "user_fname",
            "user_lname",
            "user_status",
        }
    )

    numeric_fields = frozenset(
        {
            "user_grad_year",
        }
    )

    # -- agencies ---------------------------------------------------------

    def agencies(self, id: int) -> list[AgencyMini]:
        """The agencies this user has fanned."""
        return self._get_list(self._url(id, "agencies"), AgencyMini)

    def add_agency(self, id: int, agency_id: int) -> Any:
        """Fan *agency_id* on behalf of this user."""
        return self._client.request("POST", self._url(id, "agencies", agency_id))

    def remove_agency(self, id: int, agency_id: int) -> Any:
        """Drop this user's fan relationship with *agency_id*."""
        return self._client.request("DELETE", self._url(id, "agencies", agency_id))

    # -- benchmarks -------------------------------------------------------

    def benchmarks(self, id: int) -> list[BenchmarkMini]:
        """The benchmarks (service milestones) this user has earned."""
        return self._get_list(self._url(id, "benchmarks"), BenchmarkMini)

    def remove_benchmark(self, id: int, benchmark_id: int) -> Any:
        """Take *benchmark_id* away from this user."""
        return self._client.request("DELETE", self._url(id, "benchmarks", benchmark_id))

    # -- causes -----------------------------------------------------------

    def causes(self, id: int) -> list[Cause]:
        """The causes this user cares about."""
        return self._get_list(self._url(id, "causes"), Cause)

    def add_cause(self, id: int, cause_id: int) -> Any:
        """Assign *cause_id* to this user."""
        return self._client.request("POST", self._url(id, "causes", cause_id))

    def remove_cause(self, id: int, cause_id: int) -> Any:
        """Unassign *cause_id* from this user."""
        return self._client.request("DELETE", self._url(id, "causes", cause_id))

    # -- extras -----------------------------------------------------------

    def extras(self, id: int, subset: str | None = None) -> list[Extra]:
        """This user's custom key/value data.

        :param subset: ``"regExtra"`` (the server default) or ``"profile"``.
        :return: the stored pairs, or ``[]`` when the user has none -- the
            API answers 404 rather than an empty list.
        """
        return self._get_list(
            self._url(id, "extras"),
            Extra,
            params={"subset": subset} if subset is not None else None,
        )

    def set_extras(
        self,
        id: int,
        extras: list[dict[str, Any]] | dict[str, Any],
        subset: str | None = None,
    ) -> Any:
        """Replace this user's extras with *extras*.

        The spec's shape is ``{"extras": [{"key": ..., "value": ...}, ...]}``.
        The payload is the *entirety* of the user's extras for the subset, so
        an update must resend the pairs it wants to keep.

        :param extras: either the bare ``[{"key": ..., "value": ...}, ...]``
            list -- wrapped in the ``{"extras": ...}`` envelope for you -- or
            a dict that already contains that envelope, sent verbatim.
        :param subset: ``"regExtra"`` (the server default) or ``"profile"``.
        """
        body = {"extras": extras} if isinstance(extras, list) else extras
        params = {"subset": subset} if subset is not None else None
        return self._client.request(
            "POST", self._url(id, "extras"), params=params, json=body
        )

    # -- hours ------------------------------------------------------------

    def hours(self, id: int) -> list[Hour]:
        """The volunteer hours this user has submitted."""
        return self._get_list(self._url(id, "hours"), Hour)

    # -- interests --------------------------------------------------------

    def interests(self, id: int) -> list[Interest]:
        """The interests assigned to this user."""
        return self._get_list(self._url(id, "interests"), Interest)

    def add_interest(self, id: int, interest_id: int) -> Any:
        """Assign *interest_id* to this user."""
        return self._client.request("POST", self._url(id, "interests", interest_id))

    def remove_interest(self, id: int, interest_id: int) -> Any:
        """Unassign *interest_id* from this user."""
        return self._client.request("DELETE", self._url(id, "interests", interest_id))

    # -- messaging --------------------------------------------------------

    def send_welcome_email(self, id: int) -> Any:
        """Send this user the site's welcome email.

        A GET with a side effect: the spec models it as a read, but it puts
        mail in someone's inbox. Treat it as a write.
        """
        return self._client.request(
            "GET", self._url(id, "welcomeEmail"), treat_as_write=True
        )

    # Flagged treat_as_write like send_welcome_email: the spec models this as
    # a GET, but it mints a passwordless credential. That is the same artifact
    # /users/authenticate returns, and that endpoint is gated by read-only
    # mode, so gating this one keeps the guarantee consistent -- a read-only
    # client cannot hand out a login by either route.
    def oneclick(self, id: int) -> UserOneclick:
        """Mint a one-click (passwordless) login link for this user.

        A GET with a side effect: it issues a credential, so it is treated
        as a write and refused in read-only mode (see the note above this
        method).

        :raises ReadOnlyError: the client is in read-only mode.
        """
        payload = self._client.request(
            "GET", self._url(id, "oneclick"), treat_as_write=True
        )
        # Same unwrap-then-validate as _get_one, spelled out here because
        # _get_one has no way to pass treat_as_write through to the client.
        data = (
            payload["data"]
            if isinstance(payload, dict) and "data" in payload
            else payload
        )
        return self._parse(data, UserOneclick)

    def optouts(self, id: int) -> UserOptouts:
        """The message areas this user has opted out of.

        :raises NotFoundError: the user has not opted out of anything.
        """
        return self._get_one(self._url(id, "optouts"), UserOptouts)

    def add_optout(self, id: int, optout_areas: list[str]) -> Any:
        """Opt this user out of messaging.

        :param optout_areas: area names, or ``["all"]``. The list
            *supersedes* whatever was stored before::

                client.users.add_optout(5, ["blast"])

            ``["all"]`` opts the user out of all email, and so does an empty
            list.
        """
        return self._client.request(
            "POST", self._url(id, "optouts"), json={"optout_areas": optout_areas}
        )

    def remove_optout(self, id: int, optout_areas: list[str]) -> Any:
        """Remove areas from this user's opt-out list.

        :param optout_areas: unlike :meth:`add_optout`, this names only the
            areas to lift, leaving the rest of the opt-outs in place. A list
            that contains ``"all"``, or is empty, removes every opt-out.
        """
        return self._client.request(
            "DELETE", self._url(id, "optouts"), json={"optout_areas": optout_areas}
        )

    # -- qualifications ---------------------------------------------------

    def qualifications(self, id: int) -> list[UserQualification]:
        """The qualifications this user holds."""
        return self._get_list(self._url(id, "qualifications"), UserQualification)

    # -- registration questions -------------------------------------------

    def registration_answers(self, id: int) -> list[RegistrationAnswer]:
        """This user's answers to the site's custom registration questions."""
        return self._get_list(
            self._url(id, "registrationQuestions"), RegistrationAnswer
        )

    def set_registration_answers(self, id: int, answers: list[dict[str, Any]]) -> Any:
        """Store this user's answers to the custom registration questions.

        :param answers: the spec's ``answers`` array -- objects of
            ``{"question_id": ..., "answer": [...]}``. It is wrapped in the
            required ``{"answers": ...}`` envelope for you, and each
            ``question_id`` is sent as a number.
        """
        answers = [
            {**item, "question_id": _number(item["question_id"])}
            if isinstance(item, dict) and "question_id" in item
            else item
            for item in answers
        ]
        return self._client.request(
            "POST", self._url(id, "registrationQuestions"), json={"answers": answers}
        )

    # -- responses / tracks -----------------------------------------------

    def responses(self, id: int) -> list[UserResponse]:
        """The needs this user has signed up for."""
        return self._get_list(self._url(id, "responses"), UserResponse)

    def tracks(self, id: int) -> list[TrackMini]:
        """The tracks this user belongs to."""
        return self._get_list(self._url(id, "tracks"), TrackMini)

    # -- tags -------------------------------------------------------------

    def tags(self, id: int) -> list[Tag]:
        """The tags on this user."""
        return self._get_list(self._url(id, "tags"), Tag)

    def add_tags(self, id: int, tags: list[str]) -> Any:
        """Add *tags* -- names, not ids -- to this user."""
        return self._client.request("POST", self._url(id, "tags"), json={"tags": tags})

    def remove_tag(self, id: int, tag_id: int) -> Any:
        """Remove the tag with this id from the user."""
        return self._client.request("DELETE", self._url(id, "tags", tag_id))
