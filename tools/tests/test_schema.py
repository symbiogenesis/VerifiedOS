# SPDX-License-Identifier: Apache-2.0
"""Strict integer boundaries, schema policy and lightweight import behavior."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jsonschema import Draft202012Validator, validators
from jsonschema.exceptions import SchemaError
from jsonschema_rs import Draft202012Validator as CompiledValidator
from referencing import Registry

from tests.harness import Case, ensure
from vos.schema import strict_integer_validator, validate


def _integer_values() -> None:
    validator = strict_integer_validator({
        "type": "object", "properties": {
            "items": {"type": "array", "items": {"type": "integer"}},
            "enabled": {"type": "boolean"}}, "required": ["items", "enabled"]},
        check_schema=True)
    # Generate related integer and float spellings through the real JSON decoder.
    spellings = ["true", "false", "null", '"1"', "[]", "{}"]
    for number in range(-3, 4):
        spellings.extend((str(number), f"{number}.0", f"{number}.5", f"{number}e0"))
    spellings.extend((str(2 ** 128), str(-(2 ** 128))))
    for spelling in spellings:
        value = json.loads(spelling)
        errors = list(validator.iter_errors({"items": [0, value], "enabled": True}))
        expected = spelling.lstrip("-").isdigit()
        ensure(bool(errors) != expected, f"wrong strict-integer decision for {spelling}")
        if errors:
            ensure(errors[0].json_path == "$.items[1]", "nested diagnostic path changed")
    ensure(not validator.is_valid({"items": [1], "enabled": 1}),
           "integer policy must preserve boolean validation")


def _caller_schema_policy() -> None:
    invalid = {"type": "invented-type"}
    strict_integer_validator(invalid)
    try:
        strict_integer_validator(invalid, check_schema=True)
    except SchemaError:
        pass
    else:
        raise AssertionError("requested schema self-validation was skipped")
    # Constants are a caller-owned policy: JSON Schema equates 1 and 1.0 here.
    ensure(strict_integer_validator({"const": 1}).is_valid(1.0),
           "integer consolidation changed const semantics")
    ensure(strict_integer_validator(True).is_valid(None), "true schema changed")
    ensure(not strict_integer_validator(False).is_valid(None), "false schema changed")
    errors = list(strict_integer_validator({
        "properties": {"second": {"type": "integer"}, "first": {"type": "integer"}}
    }).iter_errors({"first": False, "second": 1.0}))
    ensure([error.json_path for error in errors] == ["$.second", "$.first"],
           "caller schema diagnostic order changed")


def _lazy_import() -> None:
    done = subprocess.run(
        [sys.executable, "-c", "import sys; import vos.schema; "
         "raise SystemExit(any(n.partition('.')[0] in {'jsonschema', 'jsonschema_rs'} "
         "for n in sys.modules))"], capture_output=True, text=True, check=False,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])})
    ensure(done.returncode == 0, f"schema helper eagerly loads jsonschema: {done.stderr}")


def _engine_boundaries() -> None:
    def is_integer(checker: object, value: object) -> bool:
        return type(value) is int

    authority = validators.extend(
        Draft202012Validator,
        type_checker=Draft202012Validator.TYPE_CHECKER.redefine("integer", is_integer))
    fixtures: list[tuple[dict[str, object], object]] = [
        ({"type": "integer"}, 1.0),
        ({"type": "integer"}, True),
        ({"type": "integer", "minimum": 2**128}, 2**128),
        ({"type": "integer", "minimum": 2**128 + 1}, 2**128),
        ({"multipleOf": 0.1}, 0.3),
        ({"type": "array"}, ()),
        ({"pattern": "a$"}, "a\n"),
        ({"pattern": r"^\w+$"}, "\u00e9"),
        ({"not": {"pattern": r"^\w+$"}}, "\u00e9"),
        ({"propertyNames": {"pattern": r"^\w+$"}}, {"\u00e9": 42}),
        ({"patternProperties": {r"^\w+$": False}}, {"\u00e9": 42}),
        ({"if": {"const": "resolve"}, "then": {"$ref": "https://example.invalid/outside"}},
          "branch is dormant"),
    ]
    unadapted = CompiledValidator({"type": "integer"}, offline=True)
    ensure(unadapted.is_valid(1.0), "strict integer probe no longer distinguishes the engines")
    compiled = strict_integer_validator({"pattern": r"^\w+$"})._compiled
    ensure(compiled is not None and compiled.is_valid("\u00e9"),
           "ordinary schema patterns must retain accelerated Python-compatible acceptance")
    for schema, value in fixtures:
        expected = authority(schema, registry=Registry())
        actual = strict_integer_validator(schema)
        expected_errors = [(e.json_path, e.message) for e in expected.iter_errors(value)]
        actual_errors = [(e.json_path, e.message) for e in actual.iter_errors(value)]
        ensure(actual_errors == expected_errors
               and actual.is_valid(value) == (not expected_errors),
               f"compiled/Python decisions or diagnostics disagree for {schema!r} on {value!r}")


def _authored_schema() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-schema-") as directory:
        path = Path(directory) / "policy.schema.json"
        path.write_text(json.dumps({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object", "required": ["count"], "additionalProperties": False,
            "properties": {"count": {"type": "integer"}}}), encoding="utf-8")
        validate(path, {"count": 1})
        for value in ({"count": True}, {"count": 1.0}, {"count": 1.5}, {},
                      {"count": 1, "extra": 2}):
            try:
                validate(path, value)
            except ValueError as error:
                ensure(str(path) in str(error) and "$" in str(error),
                       f"a finding lost its schema or data path: {error}")
            else:
                raise AssertionError(f"authored schema admitted {value!r}")
        for contents in (None, "{", '{"type":"object","type":"array"}',
                         '{"type":"unknown"}', "null", "[]", "\ufffd",
                         '{"$ref":"#/$defs/missing"}',
                         '{"$ref":"https://example.invalid/unavailable.schema.json"}',
                         '{"$dynamicRef":"https://example.invalid/unavailable.schema.json"}'):
            if contents is None:
                path.unlink()
            else:
                path.write_text(contents, encoding="utf-8")
            try:
                validate(path, {})
            except ValueError as error:
                ensure(str(path) in str(error) and "cannot read a valid schema" in str(error),
                       f"malformed owner diagnostic lost context: {error}")
            else:
                raise AssertionError(f"schema owner did not refuse {contents!r}")
        path.write_text('false', encoding="utf-8")
        try:
            validate(path, {})
        except ValueError as error:
            ensure("$: False schema" in str(error)
                   and "cannot read a valid schema" not in str(error),
                   f"a false schema must produce an ordinary data finding: {error}")
        else:
            raise AssertionError("a false schema admitted data")
        path.write_text('{"$defs":{"count":{"type":"integer"}},'
                        '"$ref":"#/$defs/count"}', encoding="utf-8")
        validate(path, 1)


def cases() -> list[Case]:
    return [Case("generated-strict-integer-values", _integer_values),
            Case("caller-schema-policy-and-diagnostics", _caller_schema_policy),
            Case("compiled-and-python-engine-boundaries", _engine_boundaries),
            Case("authored-schema-refusals", _authored_schema),
            Case("lazy-jsonschema-import", _lazy_import)]
