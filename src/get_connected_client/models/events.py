"""Models for the ``/events`` endpoints.

Field names are copied verbatim from ``doc/api.yml``; the API sends numeric
ids as strings and pydantic coerces them.
"""

from __future__ import annotations

from .base import GalaxyModel
from .common import Tag


class Event(GalaxyModel):
    """eventObject -- an agency event."""

    id: int | None = None
    domain_id: int | None = None
    event_area: str | None = None
    event_area_id: int | None = None
    event_title: str | None = None
    event_description: str | None = None
    event_location: str | None = None
    event_address: str | None = None
    event_address2: str | None = None
    event_city: str | None = None
    event_state: str | None = None
    event_postal: str | None = None
    event_email: str | None = None
    event_rsvp: str | None = None
    event_date_start: str | None = None
    event_date_end: str | None = None
    event_all_day: str | None = None
    event_comments: str | None = None
    tags: list[Tag] | None = None
    created_at: str | None = None
    updated_at: str | None = None
    event_country: str | None = None
    event_status: str | None = None
    agency_id: int | None = None
    agency_name: str | None = None
    agency_status: str | None = None


class EventRsvp(GalaxyModel):
    """eventRsvpObject -- one person's answer to an event invitation."""

    user_id: int | None = None
    user_fname: str | None = None
    user_lname: str | None = None
    user_email: str | None = None
    status: str | None = None
    updated_at: str | None = None
