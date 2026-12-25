"""Compare two OpenAPI 3 documents.

The direction matters. Clients send requests, so a request breaks when the API
starts to demand more. Clients read responses, so a response breaks when the
API promises less.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")

Node = dict[str, Any]


class Spec:
    def __init__(self, document: Node) -> None:
        self.document = document

    def resolve(self, node: Any) -> Node:
        """Follow local $ref links."""
        seen = set()
        while isinstance(node, dict) and "$ref" in node:
            ref = node["$ref"]
            if not isinstance(ref, str) or not ref.startswith("#/"):
                raise ValueError(f"only references inside the file are supported: {ref}")
            if ref in seen:
                raise ValueError(f"reference points to itself: {ref}")
            seen.add(ref)
            node = self.document
            for part in ref[2:].split("/"):
                try:
                    node = node[part.replace("~1", "/").replace("~0", "~")]
                except (KeyError, TypeError) as exc:
                    raise ValueError(f"reference not found: {ref}") from exc
        return node if isinstance(node, dict) else {}


def _types(schema: Node) -> set[str]:
    """The allowed types, or an empty set when anything is allowed."""
    declared = schema.get("type")
    types = set(declared) if isinstance(declared, list) else {declared} if declared else set()
    if types and schema.get("nullable"):  # OpenAPI 3.0 style
        types.add("null")
    if "number" in types:
        types.add("integer")  # every integer is a number
    return types


def _narrower(before: set, after: set) -> set:
    """Values that were allowed and no longer are. An empty set allows everything."""
    if not after:
        return set()
    return before - after if before else {"any other value"}


def _list(values: set) -> str:
    return ", ".join(sorted(map(str, values)))


class Comparison:
    def __init__(self, old: Node, new: Node) -> None:
        self.old, self.new = Spec(old), Spec(new)

    def run(self) -> Iterator[str]:
        new_paths = self.new.document.get("paths") or {}
        for path, old_item in (self.old.document.get("paths") or {}).items():
            old_item = self.old.resolve(old_item)
            new_item = self.new.resolve(new_paths.get(path))
            for method in METHODS:
                if method not in old_item:
                    continue
                name = f"{method.upper()} {path}"
                if method not in new_item:
                    yield f"{name}: endpoint removed"
                    continue
                yield from self._operation(name, old_item, new_item, method)

    def _operation(self, name: str, old_item: Node, new_item: Node, method: str) -> Iterator[str]:
        old, new = old_item[method], new_item[method]
        yield from self._parameters(name, old_item, new_item, old, new)

        old_body = self.old.resolve(old.get("requestBody"))
        new_body = self.new.resolve(new.get("requestBody"))
        if new_body.get("required") and not old_body.get("required"):
            yield f"{name}: request body is now required"
        if old_body and new_body:
            yield from self._content(f"{name}: request", old_body, new_body, request=True)

        new_responses = new.get("responses") or {}
        for status, old_response in (old.get("responses") or {}).items():
            if status not in new_responses:
                if str(status).startswith("2"):
                    yield f"{name}: response {status} removed"
                continue
            yield from self._content(
                f"{name}: response {status}",
                self.old.resolve(old_response),
                self.new.resolve(new_responses[status]),
                request=False,
            )

    def _parameters(
        self, name: str, old_item: Node, new_item: Node, old: Node, new: Node
    ) -> Iterator[str]:
        def collect(spec: Spec, *sources: Node) -> dict[tuple[str, str], Node]:
            found = {}
            for source in sources:  # the operation overrides the path
                for item in source.get("parameters") or []:
                    item = spec.resolve(item)
                    place = item.get("in", "")
                    label = item.get("name", "")
                    found[place, label.lower() if place == "header" else label] = item
            return found

        before = collect(self.old, old_item, old)
        after = collect(self.new, new_item, new)
        for (place, label), item in after.items():
            where = f"{name}: {place} parameter '{label}'"
            previous = before.get((place, label))
            if item.get("required") and not (previous or {}).get("required"):
                yield f"{where} is now required" if previous else f"{where} added as required"
            if previous:
                yield from self._schema(
                    where, previous.get("schema"), item.get("schema"), True, frozenset()
                )

    def _content(self, where: str, old: Node, new: Node, request: bool) -> Iterator[str]:
        new_content = new.get("content") or {}
        for media, old_media in (old.get("content") or {}).items():
            if media not in new_content:
                yield f"{where}: {media} removed"
                continue
            yield from self._schema(
                where,
                old_media.get("schema"),
                new_content[media].get("schema"),
                request,
                frozenset(),
            )

    def _schema(
        self, where: str, old: Any, new: Any, request: bool, seen: frozenset
    ) -> Iterator[str]:
        old, new = self.old.resolve(old), self.new.resolve(new)
        pair = id(old), id(new)
        if pair in seen:  # a schema that contains itself
            return
        seen |= {pair}

        old_types, new_types = _types(old), _types(new)
        old_enum, new_enum = set(map(str, old.get("enum", []))), set(map(str, new.get("enum", [])))
        if request:
            if lost := _narrower(old_types, new_types):
                yield f"{where} no longer accepts type {_list(lost)}"
            if lost := _narrower(old_enum, new_enum):
                yield f"{where} no longer accepts {_list(lost)}"
        else:
            if extra := _narrower(new_types, old_types):
                yield f"{where} may now have type {_list(extra)}"
            if extra := _narrower(new_enum, old_enum):
                yield f"{where} may now be {_list(extra)}"

        old_fields, new_fields = old.get("properties") or {}, new.get("properties") or {}
        old_required, new_required = set(old.get("required", [])), set(new.get("required", []))
        if request:
            for field in sorted(new_required - old_required):
                yield f"{where}: field '{field}' is now required"
        else:
            for field in sorted(old_fields.keys() - new_fields.keys()):
                yield f"{where}: field '{field}' removed"
            for field in sorted((old_required - new_required) & new_fields.keys()):
                yield f"{where}: field '{field}' may now be missing"
        for field in old_fields:
            if field in new_fields:
                yield from self._schema(
                    f"{where}: field '{field}'", old_fields[field], new_fields[field], request, seen
                )
        if "items" in old and "items" in new:
            where = f"{where}: list item"
            yield from self._schema(where, old["items"], new["items"], request, seen)


def breaking_changes(old: Node, new: Node) -> list[str]:
    return list(dict.fromkeys(Comparison(old, new).run()))
