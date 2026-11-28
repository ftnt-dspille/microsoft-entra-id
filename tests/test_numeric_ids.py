"""FortiSOAR Jinja renders "1" as the integer 1; id inputs must accept it."""
from typed.microsoft_entra_id import OPERATION_MODELS


def test_numeric_user_is_coerced_to_str():
    model = OPERATION_MODELS["get_user"][0]
    assert model.model_validate({"user": 1}).user == "1"


def test_numeric_group_id_is_coerced_to_str():
    model = OPERATION_MODELS["get_group_users"][0]
    assert model.model_validate({"groupID": 7}).groupID == "7"
