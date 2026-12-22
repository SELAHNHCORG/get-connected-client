"""Every read model has exactly the fields of its schema in ``doc/api.yml``."""

from pathlib import Path

import pytest
import yaml

from get_connected_client import models

SPEC = Path(__file__).resolve().parents[1] / "doc" / "api.yml"

PAIRS = {
    "Agency": "agencyObject",
    "AgencyMini": "agencyMiniObject",
    "Benchmark": "benchmarkObject",
    "BenchmarkMini": "benchmarkMiniObject",
    "Category": "categoryObject",
    "Cause": "causeObject",
    "Cluster": "clusterObject",
    "Event": "eventObject",
    "EventRsvp": "eventRsvpObject",
    "Extra": "extraObject",
    "Group": "groupObject",
    "GroupMini": "groupMiniObject",
    "GroupUser": "GroupUserMiniObject",
    "Hour": "hourObject",
    "Impact": "impactObject",
    "InitiativeMini": "initiativeMiniObject",
    "Interest": "interestObject",
    "LoginResult": "loginObject",
    "Need": "needObject",
    "NeedMini": "needMiniObject",
    "Qualification": "qualificationObject",
    "QualificationUser": "qualificationUsersObject",
    "Question": "questionObject",
    "RegistrationAnswer": "RegistrationResponseAnswerObject",
    "Response": "responseObject",
    "ResponseAnswer": "ResponseAnswerObject",
    "Shift": "shiftObject",
    "Tag": "tagObject",
    "Team": "teamObject",
    "TeamMember": "teamMembersObject",
    "TeamMini": "teamMiniObject",
    "TrackMini": "trackMiniObject",
    "User": "userObject",
    "UserMini": "userMiniObject",
    "UserOneclick": "userOneclickObject",
    "UserOptouts": "userOptoutsObject",
    "UserQualification": "userQualificationsObject",
    "UserResponse": "userResponseObject",
}


@pytest.fixture(scope="module")
def spec():
    with SPEC.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@pytest.mark.parametrize(("model", "schema"), PAIRS.items(), ids=list(PAIRS))
def test_model_fields_match_spec(spec, model, schema):
    expected = set(spec["components"]["schemas"][schema]["properties"])
    assert set(getattr(models, model).model_fields) == expected


def test_need_questions_match_spec(spec):
    get = spec["paths"]["/needs/{id}/questions"]["get"]
    schema = get["responses"]["200"]["content"]["application/json"]["schema"]
    expected = set(schema["properties"]["data"]["properties"])
    assert set(models.NeedQuestions.model_fields) == expected


def test_every_model_is_paired():
    exempt = {"GalaxyModel", "NeedQuestions"}
    assert set(models.__all__) - exempt == set(PAIRS)
