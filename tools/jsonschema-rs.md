# jsonschema-rs compatibility and known problems

VerifiedOS uses `jsonschema-rs` 0.60.3 to accelerate eligible successful checks.
The shared validator preserves the behavior of `jsonschema` 4.26.0 with the
repository's strict integer type checker. Replacing that validator outright
would change which values pass, when errors surface, and what callers receive.
This inventory covers the pinned Python binding, the repository's adapter, and
published upstream fixes relevant to changing engines.
[Locked versions](uv.lock) · [Shared validator](vos/schema.py) ·
[Engine-selection contract](../PLAN.md#dependency-review-implementation)

## Reproduced differences

The examples use the locked CPython 3.14 environment, Draft 2020-12, disabled
format assertions, and offline resolution. **Rust** means the unadapted
`jsonschema_rs.Draft202012Validator`. **Python** means the strict type checker
and offline registry used by the shared validator.
[Pinned binding documentation](https://pypi.org/project/jsonschema-rs/0.60.3/) ·
[Maintained controls](tests/test_schema.py)

| Area | Example | Rust 0.60.3 | Python contract | Effect on the shared validator |
| --- | --- | --- | --- | --- |
| Integer typing | `{"type":"integer"}` with JSON `1.0` or `1e0` | Accepts | Rejects because the decoder produces a Python `float` | Uses Python when a float appears anywhere in the instance. |
| Decimal arithmetic | `{"multipleOf":0.1}` with `0.3` | Accepts | Rejects with the locked Python implementation's binary float arithmetic | Uses Python for float-valued schema constraints and instances. |
| Non-finite Python values | `{"type":"number"}` with `float("nan")` | Rejects | Accepts the Python float as a number | Uses Python for floats. Non-finite values are outside JSON and individual readers can refuse them before validation. |
| String patterns | `{"pattern":"a$"}` with `"a\n"`, or `^\w+$` with `"é"` | Rejects | Accepts | Runs the pattern with Python `re.search` through a custom keyword. This also preserves matches inside `not` and `propertyNames`. |
| Regex object keys | `patternProperties` maps `^\w+$` to `false`, with the object `{"é":42}` | Accepts because the key misses the pattern | Rejects because the key matches and its value hits the false schema | Uses Python for schemas containing `patternProperties`, including interactions with `additionalProperties`. |
| Missing references in dormant branches | `then` refers to a missing external schema and `if` is false for the instance | Fails during construction even with `offline=True` | Accepts when the branch is dormant and refuses an unresolved reference when reached | Falls back to Python if Rust cannot compile the schema. |
| Schema checking | A property subschema declares `{"type":"invented-type"}` and the property is absent | Raises `ValidationError` during construction | With checking requested, raises `SchemaError`. With checking omitted, accepts the instance without visiting the property | Keeps schema checking caller-controlled and uses Python if Rust refuses to compile. |
| Python container types | `{"type":"array"}` with `()` | Accepts the tuple | Rejects because the tuple is outside the Python validator's array type | Uses Python for instances outside the allowed built-in JSON types. |
| Object keys | `{"type":"object"}` with `{1: 2}` | Raises a key-conversion `ValueError` | Accepts when the schema only checks the object type | Uses Python when a dict contains a non-string key. |
| Unicode conversion | `{"type":"string"}` with a Python string containing a lone surrogate, such as `"\ud800"` | Raises `UnicodeEncodeError` | Accepts the Python string | Falls back when conversion raises. A Rust parse failure for a surrogate escape in schema JSON also leaves compilation to Python. |
| Diagnostic API | An object field `second` contains `False` under `{"type":"integer"}` | Path list `["second"]` and message `false is not of type "integer"` | JSONPath `$.second` and message `False is not of type 'integer'` | Returns Python errors so callers retain paths, exception types, wording, and their existing ordering. The authored-schema helper sorts findings by JSONPath. |

Draft 2020-12 includes whole-valued numbers in `integer`, and exact decimal
arithmetic makes `0.3` a multiple of `0.1`. Those two Rust results follow the
draft. VerifiedOS requires a stricter decoded type and preserves the locked
Python arithmetic behavior. Both engines reject `true` for `type: integer`,
match `1.0` against `const: 1`, and distinguish an integer of `2**128` from a
minimum of `2**128 + 1`. The draft recommends ECMAScript regex syntax, while
the repository's existing regex contract comes from Python `re`.
[Draft validation vocabulary](https://json-schema.org/draft/2020-12/draft-bhutton-json-schema-validation-01) ·
[Pinned binding documentation](https://pypi.org/project/jsonschema-rs/0.60.3/) ·
[Maintained controls](tests/test_schema.py)

## Integration limits

1. **Plain JSON eligibility.** The adapter checks schema and instance trees
   before calling Rust. It allows exact built-in `dict`, `list`, `int`, `bool`,
   `str`, and `None`, with string keys. Floats, Python subclasses, and repeated
   instance container identities go to Python. This includes two references to
   the same acyclic list. Schema serialization can also disqualify an input.
   These checks define the adapter's domain. The Rust binding accepts some
   values outside it, such as tuples and `Decimal("0.1")`.
   [Eligibility and fallback](vos/schema.py)
2. **Draft and reference scope.** Schemas declaring a different dialect, along
   with schemas containing `$dynamicRef` or `$recursiveRef`, use Python. This is
   an eligibility restriction. The binding supports multiple drafts, and
   upstream has fixed several dynamic and recursive resolution defects since
   the pin. Both shared paths resolve locally with no implicit retrieval.
   Direct use of the Rust API needs an explicit `offline=True` to disable
   its default HTTP and filesystem retrieval. The shared Python path supplies
   an empty `referencing.Registry`.
   [Shared validator](vos/schema.py) ·
   [Pinned retrieval API](https://pypi.org/project/jsonschema-rs/0.60.3/#external-references) ·
   [Upstream reference fixes](https://github.com/Stranger6667/jsonschema/releases/tag/python-v0.62.0)
3. **Meta-schema, parsing and formats.** Authored schema JSON is decoded with a
   duplicate-key check before either engine runs. Directly compiling a JSON
   string containing `"type":"object","type":"array"` in 0.60.3 kept the last
   member in the local probe. The shared path also preserves the caller's
   meta-schema checking policy and leaves format assertions disabled. The Rust
   binding offers its own meta-schema and format APIs.
   [Authored schema loader](vos/schema.py) · [Duplicate-key hook](vos/jsonutil.py) ·
   [Pinned binding documentation](https://pypi.org/project/jsonschema-rs/0.60.3/)
4. **Cost of preserving behavior.** Eligibility still walks the input in Python.
   The `pattern` callback uses Python `re` and its matching behavior, including
   the absence of the Rust engine's configurable match limits. On rejection or
   a caught binding exception, the adapter evaluates with Python to determine
   the final result and produce diagnostics. Both `is_valid` and `iter_errors`
   use this path, so a Rust rejection by itself cannot change a caller's
   decision. A Rust acceptance returns immediately, so agreement on accepted
   inputs is essential. The relevant speed comparison is the whole adapter on
   the same inputs, including invalid cases and Python fallbacks.
   [Shared validator](vos/schema.py) ·
   [Pinned regex options](https://pypi.org/project/jsonschema-rs/0.60.3/#regular-expression-configuration) ·
   [Hosted performance checks](performance.md)
5. **Native binding distribution.** Both validators are in the tool environment.
   The Rust dependency also requires a wheel compatible with the host's
   platform and Python ABI, or a native source build. The lock records wheel
   and source hashes. PyPI lists the pinned files without publish provenance
   attestations, so the hashes establish artifact identity and the index
   supplies no corresponding build attestation.
   [Locked distributions](uv.lock) ·
   [Pinned release files and provenance](https://pypi.org/project/jsonschema-rs/0.60.3/#files)

## Upstream fixes after the pin

- **0.61.0** corrected whole-float comparisons beyond `2**53`, the treatment
  of line terminators by regex dot, and reference cases involving numeric
  object keys or IDs inside union branches. The shared validator already
  excludes floats and adapts ordinary `pattern`. Static reference graphs
  still need caller-level parity checks.
  [0.61.0 release notes](https://github.com/Stranger6667/jsonschema/releases/tag/python-v0.61.0)
- **0.61.1 and 0.61.2** addressed a regex failure with large bounded repeats
  and relative references in registered resources whose registration URI
  differed from the declared `$id`.
  [0.61.1 release notes](https://github.com/Stranger6667/jsonschema/releases/tag/python-v0.61.1) ·
  [0.61.2 release notes](https://github.com/Stranger6667/jsonschema/releases/tag/python-v0.61.2)
- **0.62.0** corrected dynamic and recursive scope, static references to dynamic
  anchors, reference cycles, and dialect selection in referenced subschemas.
  It also fixed error location and annotation cases, including
  `unevaluatedProperties` and `unevaluatedItems`, and a `multipleOf` error
  involving very small decimals and large integer divisors. Its optional
  `syntax="engine"` exposes the selected Rust regex engine's syntax. Python
  `re` compatibility still needs evidence.
  [0.62.0 release notes](https://github.com/Stranger6667/jsonschema/releases/tag/python-v0.62.0)

These fixes are upstream reports. The local probes used the pinned wheel;
the published 0.63.2 wheel still needs the repository's compatibility checks
before it can qualify for the shared path.
[PyPI release history](https://pypi.org/project/jsonschema-rs/#history) ·
[Engine-selection contract](../PLAN.md#dependency-review-implementation)

## Census boundary

The native census is a separate consumer. It tries Rust on the checked-in
default schema and retains its own Python validation and diagnostic path.
Its integer policy deliberately accepts whole-valued floats. It compiles
only the checked-in schema with Rust, while supplied schemas use the local
reader. The direct Rust constructor omits `offline=True` and the current
default schema uses local references. Full census parity, corruption controls
and timing use the hosted workflow.
[Census validator](rocq-census/census.py) ·
[Default census schema](rocq-census/census-schema.json) ·
[Census controls](tests/test_sail_support_census.py) ·
[Hosted census contract](../docs/implementation/contracts/sail-support-census.md#hosted-only-execution)

## Reproduce the main decision differences

Run this in the locked tool environment with `tools/` as the working
directory. Each tuple after the case name prints the raw Rust verdict followed
by the shared validator's verdict.

```python
from jsonschema_rs import Draft202012Validator
from vos.schema import strict_integer_validator

cases = [
    ("whole float", {"type": "integer"}, 1.0),
    ("decimal multiple", {"multipleOf": 0.1}, 0.3),
    ("end anchor", {"pattern": "a$"}, "a\n"),
    ("unicode word", {"pattern": r"^\w+$"}, "é"),
    ("unicode key", {"patternProperties": {r"^\w+$": False}}, {"é": 42}),
    ("tuple", {"type": "array"}, ()),
]

for name, schema, value in cases:
    rust = Draft202012Validator(schema, offline=True, validate_formats=False)
    shared = strict_integer_validator(schema)
    print(name, (rust.is_valid(value), shared.is_valid(value)))
```

```text
whole float (True, False)
decimal multiple (True, False)
end anchor (False, True)
unicode word (False, True)
unicode key (True, False)
tuple (True, False)
```
