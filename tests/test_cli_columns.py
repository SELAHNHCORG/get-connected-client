"""Every ``list`` table shows columns its model really has.

``output`` prints a blank cell for a name it does not find, so a renamed field
would otherwise empty a column without an error.
"""

import pytest

from get_connected_client import models
from get_connected_client.cli import (
    agencies,
    benchmarks,
    events,
    groups,
    hours,
    misc,
    needs,
    qualifications,
    responses,
    teams,
    users,
)

COLUMNS = [
    (agencies.LIST_COLUMNS, models.Agency),
    (benchmarks.LIST_COLUMNS, models.Benchmark),
    (events.LIST_COLUMNS, models.Event),
    (events.RSVP_COLUMNS, models.EventRsvp),
    (groups.LIST_COLUMNS, models.Group),
    (hours.LIST_COLUMNS, models.Hour),
    (misc.CLUSTER_COLUMNS, models.Cluster),
    (needs.LIST_COLUMNS, models.Need),
    (needs.RESPONSE_COLUMNS, models.Response),
    (qualifications.LIST_COLUMNS, models.Qualification),
    (responses.LIST_COLUMNS, models.Response),
    (teams.LIST_COLUMNS, models.Team),
    (users.LIST_COLUMNS, models.User),
]


@pytest.mark.parametrize(("columns", "model"), COLUMNS)
def test_list_columns_are_model_fields(columns, model):
    assert set(columns) <= set(model.model_fields)


def test_question_columns_are_model_fields():
    # ``asked_for`` is added by the command: the list the question came from.
    assert set(needs.QUESTION_COLUMNS) - {"asked_for"} <= set(
        models.Question.model_fields
    )
