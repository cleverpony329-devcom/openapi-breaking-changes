import copy
import json

import pytest

from apidiff.cli import main
from apidiff.compare import breaking_changes

USER = {
    "type": "object",
    "required": ["id"],
    "properties": {
        "id": {"type": "integer"},
        "role": {"type": "string", "enum": ["admin", "member"]},
        "friends": {"type": "array", "items": {"$ref": "#/components/schemas/User"}},
    },
}
NEW_USER = copy.deepcopy(USER)
NEW_USER["properties"]["friends"]["items"]["$ref"] = "#/components/schemas/NewUser"
BODY = {"application/json": {"schema": {"$ref": "#/components/schemas/NewUser"}}}
REPLY = {"application/json": {"schema": {"$ref": "#/components/schemas/User"}}}
SPEC = {
    "openapi": "3.1.0",
    "paths": {
        "/users": {
            "parameters": [{"name": "team", "in": "query", "schema": {"type": "string"}}],
            "post": {
                "requestBody": {"content": BODY},
                "responses": {"201": {"content": REPLY}, "400": {}},
            },
        }
    },
    "components": {"schemas": {"User": USER, "NewUser": NEW_USER}},
}


@pytest.fixture
def new():
    return copy.deepcopy(SPEC)


def check(new):
    return [change.removeprefix("POST /users: ") for change in breaking_changes(SPEC, new)]


def test_same_file_has_no_changes(new):
    assert check(new) == []


def test_removed_endpoint(new):
    del new["paths"]["/users"]
    assert check(new) == ["endpoint removed"]


def test_additions_are_safe(new):
    new["paths"]["/teams"] = {"get": {"responses": {}}}
    schemas = new["components"]["schemas"]
    schemas["User"]["properties"]["email"] = {"type": "string"}
    schemas["NewUser"]["properties"]["email"] = {"type": "string"}
    schemas["NewUser"]["properties"]["role"]["enum"].append("guest")
    schemas["User"]["properties"]["role"]["enum"].remove("admin")
    del new["paths"]["/users"]["post"]["responses"]["400"]
    assert check(new) == []


def test_parameters(new):
    parameters = new["paths"]["/users"]["parameters"]
    parameters[0]["required"] = True
    parameters.append({"name": "X-Key", "in": "header", "required": True})
    assert check(new) == [
        "query parameter 'team' is now required",
        "header parameter 'x-key' added as required",
    ]


def test_stricter_request(new):
    schema = new["components"]["schemas"]["NewUser"]
    schema["required"].append("role")
    schema["properties"]["role"]["enum"] = ["member"]
    schema["properties"]["id"]["type"] = "string"
    new["paths"]["/users"]["post"]["requestBody"]["required"] = True
    assert check(new) == [
        "request body is now required",
        "request: field 'role' is now required",
        "request: field 'id' no longer accepts type integer",
        "request: field 'role' no longer accepts admin",
    ]


def test_weaker_response(new):
    schema = new["components"]["schemas"]["User"]
    schema["required"] = []
    schema["properties"]["id"]["type"] = ["integer", "null"]
    schema["properties"]["role"]["enum"].append("guest")
    del schema["properties"]["friends"]
    assert check(new) == [
        "response 201: field 'friends' removed",
        "response 201: field 'id' may now be missing",
        "response 201: field 'id' may now have type null",
        "response 201: field 'role' may now be guest",
    ]


def test_number_and_integer_depend_on_direction(new):
    for name in ("User", "NewUser"):
        new["components"]["schemas"][name]["properties"]["id"]["type"] = "number"
    assert check(new) == ["response 201: field 'id' may now have type number"]


@pytest.mark.parametrize("ref", ["other.yaml#/User", "#/components/schemas/Gone"])
def test_unsupported_references(new, ref):
    new["components"]["schemas"]["User"] = {"$ref": ref}
    with pytest.raises(ValueError, match="reference"):
        breaking_changes(SPEC, new)


def test_cli_exit_codes(new, tmp_path, capsys):
    old_file, new_file = tmp_path / "old.json", tmp_path / "new.yaml"
    old_file.write_text(json.dumps(SPEC))
    new_file.write_text("openapi: 3.1.0\npaths: {}\n")
    assert main([str(old_file), str(old_file)]) == 0
    assert main([str(old_file), str(new_file)]) == 1
    assert "BREAKING  POST /users: endpoint removed" in capsys.readouterr().out
    new_file.write_text("swagger: '2.0'")
    assert main([str(old_file), str(new_file)]) == 2
