# openapi-breaking-changes

Compare two versions of an OpenAPI file and list the changes that could break existing clients. Use it in CI to catch them before release.

```console
$ api-diff old.yaml new.yaml
BREAKING  POST /users: request: field 'role' is now required
BREAKING  GET /users/{id}: response 200: field 'email' removed
2 breaking change(s) found
```

The exit status is 0 when nothing breaks, 1 when something does, and 2 for unreadable files.

## Install

Requires Python 3.11 or later. Reads OpenAPI 3.0 and 3.1, as YAML or JSON.

```bash
git clone https://github.com/cleverpony329-devcom/openapi-breaking-changes.git
pip install ./openapi-breaking-changes
```

In a CI job, compare with the main branch:

```bash
git show origin/main:openapi.yaml > old.yaml
api-diff old.yaml openapi.yaml
```

## What it checks

The same edit can be safe in one direction and breaking in the other:

| Change | In a request | In a response |
|---|---|---|
| Field becomes required | **Breaking** | Safe |
| Field removed | Safe* | **Breaking** |
| Enum value added | Safe | **Breaking** |
| Enum value removed | **Breaking** | Safe |
| `integer` becomes `number` | Safe | **Breaking** |

It also reports removed endpoints, content types and success responses, and parameters that are new and required or have become required.

\* Assuming the server ignores fields it doesn't know.

## Limitations

- `allOf`, `oneOf`, `anyOf` and `additionalProperties` aren't compared.
- Limits such as `maxLength` and `pattern`, and security requirements, aren't compared.
- References to other files aren't supported. Bundle the file first.
- A renamed path parameter looks like a removed endpoint.
- Changes in behaviour that the file doesn't describe can't be found.

"No breaking changes found" means none of the checks above failed, not that the release is guaranteed to be safe.

## Development

```bash
pip install -e ".[dev]"
ruff check . && pytest
```

## License

MIT
