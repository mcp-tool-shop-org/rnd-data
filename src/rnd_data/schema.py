"""JSON Schema loader and stdlib validator for rnd-data manifests."""

from __future__ import annotations

import copy
import functools
import json
import os
import re
from pathlib import Path, PureWindowsPath
from typing import Any

RUN_SCHEMA = "rnd-data-run/v1"
STORE_SCHEMA = "rnd-data-store/v1"
DEFAULT_CREATOR = "mcp-tool-shop"
DEFAULT_COPYRIGHT = "Copyright (c) 2026 mcp-tool-shop"

SCHEMA_FILES = {
    RUN_SCHEMA: "run-v1.schema.json",
    STORE_SCHEMA: "store-v1.schema.json",
}

_SCHEMAS_DIR = Path(__file__).resolve().parent / "schemas"
_LEGACY_RND_WATCH_RE = re.compile(r"^rnd-watch(?:--.+)?\Z")
_SAFE_REL_POSIX_RE = re.compile(r"^(?![A-Za-z]:)(?!.*(?:^|/)\.\.(?:/|$))[^/\\][^\\]*\Z")
_DRIVE_RE = re.compile(r"^[A-Za-z]:")


@functools.lru_cache(maxsize=1)
def _load_raw_schemas() -> dict[str, dict[str, Any]]:
    """Load both bundled JSON Schemas from disk once per process."""
    return {
        schema_id: json.loads((_SCHEMAS_DIR / filename).read_text(encoding="utf-8"))
        for schema_id, filename in SCHEMA_FILES.items()
    }


def load_schemas() -> dict[str, dict[str, Any]]:
    """Return fresh copies of both bundled JSON Schemas keyed by their schema identifier."""
    return copy.deepcopy(_load_raw_schemas())


def is_legacy_rnd_watch_id(run_id: object) -> bool:
    """True when `run_id` is one of the 4 early rnd-watch manifests without `kind`."""
    return isinstance(run_id, str) and bool(_LEGACY_RND_WATCH_RE.match(run_id))


def is_safe_rel_posix_path(path: object) -> bool:
    """True when `path` is a safe relative POSIX path.

    Rejects empty strings, leading '/', '..', '.', empty segments, ':', backslashes, drives, and control chars.
    """
    if not isinstance(path, str) or not path:
        return False
    if any(ch in path for ch in ("\n", "\r", "\x00", "\\", ":")):
        return False
    if (
        _DRIVE_RE.match(path)
        or os.path.splitdrive(path)[0]
        or PureWindowsPath(path).drive
        or PureWindowsPath(path).is_absolute()
        or path.startswith("/")
    ):
        return False
    if any(part in ("", ".", "..") for part in path.split("/")):
        return False
    return bool(_SAFE_REL_POSIX_RE.match(path))


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _matches_type(value: object, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return _is_int(value)
    if expected == "null":
        return value is None
    return False


def _resolve_ref(ref: str, root_schema: dict[str, Any]) -> dict[str, Any]:
    if not ref.startswith("#/"):
        raise ValueError(f"unsupported schema reference: {ref}")
    node: Any = root_schema
    for part in ref[2:].split("/"):
        node = node[part]
    return node


class _CompiledNode:
    """Pre-resolved schema node with compiled regexes for fast stdlib validation."""

    __slots__ = (
        "type",
        "has_const",
        "const",
        "enum",
        "enum_allowed",
        "not_schema",
        "min_length",
        "pattern_raw",
        "pattern_re",
        "pattern_rejects_trailing_nl",
        "minimum",
        "min_items",
        "items",
        "min_properties",
        "required",
        "properties",
        "additional_properties",
        "property_names",
        "if_schema",
        "then_required",
        "one_of",
    )

    def __init__(self, schema: dict[str, Any], root_schema: dict[str, Any]) -> None:
        self.type: str | None = schema.get("type")
        self.has_const: bool = "const" in schema
        self.const: Any = schema.get("const")

        raw_enum = schema.get("enum")
        if raw_enum is not None:
            self.enum: tuple[Any, ...] | None = tuple(raw_enum)
            self.enum_allowed: str = ", ".join(repr(x) for x in raw_enum)
        else:
            self.enum = None
            self.enum_allowed = ""

        self.not_schema: _CompiledNode | None = (
            _compile_node(schema["not"], root_schema) if "not" in schema else None
        )
        self.min_length: int | None = schema.get("minLength")

        pat = schema.get("pattern")
        if pat is not None:
            self.pattern_raw: str | None = pat
            self.pattern_re: re.Pattern[str] | None = re.compile(pat)
            self.pattern_rejects_trailing_nl: bool = pat.endswith("$") and not pat.endswith(r"\$")
        else:
            self.pattern_raw = None
            self.pattern_re = None
            self.pattern_rejects_trailing_nl = False

        self.minimum: int | None = schema.get("minimum")
        self.min_items: int | None = schema.get("minItems")
        self.items: _CompiledNode | None = (
            _compile_node(schema["items"], root_schema) if "items" in schema else None
        )

        self.min_properties: int | None = schema.get("minProperties")
        self.required: tuple[str, ...] = tuple(schema.get("required", ()))
        self.properties: dict[str, _CompiledNode] = {
            k: _compile_node(v, root_schema) for k, v in schema.get("properties", {}).items()
        }

        add_props = schema.get("additionalProperties", True)
        if isinstance(add_props, dict):
            self.additional_properties: bool | _CompiledNode = _compile_node(add_props, root_schema)
        else:
            self.additional_properties = add_props

        self.property_names: _CompiledNode | None = (
            _compile_node(schema["propertyNames"], root_schema) if "propertyNames" in schema else None
        )

        if "if" in schema and "then" in schema:
            self.if_schema: _CompiledNode | None = _compile_node(schema["if"], root_schema)
            self.then_required: tuple[str, ...] = tuple(schema["then"].get("required", ()))
        else:
            self.if_schema = None
            self.then_required = ()

        self.one_of: tuple[_CompiledNode, ...] | None = (
            tuple(_compile_node(sub, root_schema) for sub in schema["oneOf"])
            if "oneOf" in schema
            else None
        )


def _compile_node(schema: dict[str, Any], root_schema: dict[str, Any]) -> _CompiledNode:
    if "$ref" in schema:
        return _compile_node(_resolve_ref(schema["$ref"], root_schema), root_schema)
    return _CompiledNode(schema, root_schema)


@functools.lru_cache(maxsize=1)
def _load_compiled_schemas() -> dict[str, _CompiledNode]:
    """Compile both bundled JSON Schemas once per process."""
    return {
        schema_id: _compile_node(raw_schema, raw_schema)
        for schema_id, raw_schema in _load_raw_schemas().items()
    }


def _validate_node(
    value: Any,
    node: _CompiledNode,
    where: str,
    problems: list[str],
) -> None:
    """Validate `value` against a compiled schema node, appending redacted problem strings."""
    start_len = len(problems)

    if node.type is not None and not _matches_type(value, node.type):
        if where.endswith(".sha256") and node.type == "null":
            problems.append(f"{where}: private entry must not carry a sha256 value")
        elif where.endswith(".licence") and node.type == "null":
            problems.append(f"{where}: private entry must have null licence")
        else:
            problems.append(f"{where}: expected {node.type}")
        return

    if node.has_const and value != node.const:
        problems.append(f"{where}: must be {node.const!r}")
        return

    if node.enum is not None and value not in node.enum:
        problems.append(f"{where}: must be one of {node.enum_allowed}")
        return

    if node.not_schema is not None:
        sub_problems: list[str] = []
        _validate_node(value, node.not_schema, where, sub_problems)
        if not sub_problems:
            problems.append(f"{where}: value is not allowed")
            return

    if isinstance(value, str):
        if node.min_length is not None and len(value) < node.min_length:
            problems.append(f"{where}: must be a non-empty string")
        if node.pattern_re is not None:
            trailing_nl_violation = node.pattern_rejects_trailing_nl and value.endswith("\n")
            if trailing_nl_violation or not node.pattern_re.match(value):
                if where.endswith((".path", ".location")):
                    problems.append(
                        f"{where}: unsafe path "
                        "(must be a relative POSIX path with no leading '/', '..', backslash or drive)"
                    )
                else:
                    problems.append(f"{where}: does not match required pattern {node.pattern_raw}")
        return

    if _is_int(value):
        if node.minimum is not None and value < node.minimum:
            problems.append(f"{where}: must be >= {node.minimum}")
        return

    if isinstance(value, list):
        if node.min_items is not None and len(value) < node.min_items:
            problems.append(f"{where}: must contain at least {node.min_items} item(s)")
        item_schema = node.items
        if item_schema is not None:
            for idx, item in enumerate(value):
                _validate_node(item, item_schema, f"{where}[{idx}]", problems)
        return

    if isinstance(value, dict):
        if node.min_properties is not None and len(value) < node.min_properties:
            problems.append(f"{where}: must contain at least {node.min_properties} property")

        for req in node.required:
            if req not in value:
                problems.append(f"{where}: missing required key {req!r}")

        props = node.properties
        add_props = node.additional_properties
        prop_names = node.property_names
        is_root = where == "<root>"

        for k, v in value.items():
            child_where = k if is_root else f"{where}.{k}"
            if prop_names is not None:
                _validate_node(k, prop_names, f"{child_where} (key)", problems)
            prop_node = props.get(k)
            if prop_node is not None:
                _validate_node(v, prop_node, child_where, problems)
            elif add_props is False:
                problems.append(f"{where}: unknown key {k!r}")
            elif isinstance(add_props, _CompiledNode):
                _validate_node(v, add_props, child_where, problems)

        if node.if_schema is not None:
            cond_problems: list[str] = []
            _validate_node(value, node.if_schema, where, cond_problems)
            if not cond_problems:
                for req in node.then_required:
                    if req not in value:
                        if req == "kind":
                            problems.append(
                                f"{where}: missing required key 'kind' (only rnd-watch manifests may omit kind)"
                            )
                        else:
                            problems.append(f"{where}: missing required key {req!r}")

        if node.one_of is not None and len(problems) == start_len:
            vis = value.get("visibility")
            if vis == "public":
                _validate_node(value, node.one_of[0], where, problems)
            elif vis == "private":
                _validate_node(value, node.one_of[1], where, problems)
            else:
                branch_ok = False
                for sub in node.one_of:
                    branch_problems: list[str] = []
                    _validate_node(value, sub, where, branch_problems)
                    if not branch_problems:
                        branch_ok = True
                        break
                if not branch_ok:
                    problems.append(f"{where}: does not match any allowed file entry variant")


def validate_document(data: Any) -> list[str]:
    """Validate a parsed JSON object against its declared rnd-data schema."""
    if not isinstance(data, dict):
        return ["<root>: manifest must be a JSON object"]

    schema_id = data.get("schema")
    if not isinstance(schema_id, str) or not schema_id:
        return ["schema: missing required 'schema' string"]

    schemas = _load_compiled_schemas()
    schema = schemas.get(schema_id)
    if schema is None:
        return [
            f"schema: unknown schema {schema_id!r}; expected {RUN_SCHEMA!r} or {STORE_SCHEMA!r}"
        ]

    problems: list[str] = []
    _validate_node(data, schema, "<root>", problems)

    if schema_id == RUN_SCHEMA:
        paths_by_sha: dict[str, set[str]] = {}
        files = data.get("files")
        if isinstance(files, list):
            for idx, entry in enumerate(files):
                if not isinstance(entry, dict):
                    continue
                p = entry.get("path")
                where_path = f"files[{idx}].path"
                if isinstance(p, str) and not is_safe_rel_posix_path(p):
                    msg = (
                        f"{where_path}: unsafe path "
                        "(must be a relative POSIX path with no leading '/', '..', backslash or drive)"
                    )
                    if msg not in problems:
                        problems.append(msg)
                elif entry.get("visibility") == "public":
                    sha = entry.get("sha256")
                    if isinstance(sha, str) and isinstance(p, str):
                        paths_by_sha.setdefault(sha, set()).add(p)

        run_id = data.get("id")
        copies = data.get("copies")
        if isinstance(copies, list):
            for idx, copy in enumerate(copies):
                if not isinstance(copy, dict):
                    continue
                cloc = copy.get("location")
                where_loc = f"copies[{idx}].location"
                loc_safe = True
                if isinstance(cloc, str) and not is_safe_rel_posix_path(cloc):
                    msg = (
                        f"{where_loc}: unsafe path "
                        "(must be a relative POSIX path with no leading '/', '..', backslash or drive)"
                    )
                    if msg not in problems:
                        problems.append(msg)
                    loc_safe = False

                cstore = copy.get("store")
                csha = copy.get("sha256")
                if isinstance(csha, str) and len(csha) == 64 and csha not in paths_by_sha:
                    problems.append(
                        f"copies[{idx}].sha256: copy sha256 is not declared on any "
                        "public file entry in this manifest"
                    )

                if not isinstance(cstore, str):
                    continue

                norm_store = cstore.strip().lower()
                if not norm_store:
                    msg = f"copies[{idx}].store: must be a non-empty string"
                    if msg not in problems:
                        problems.append(msg)
                elif norm_store == "rnd-data-private":
                    problems.append(f"copies[{idx}].store: public manifest must not name private store")
                elif not loc_safe:
                    continue
                elif cstore == "d":
                    if isinstance(csha, str) and len(csha) == 64 and cloc != f"blobs/{csha[:2]}/{csha}":
                        problems.append(
                            f"{where_loc}: store 'd' copy location must be "
                            "blobs/<sha256[0:2]>/<sha256> for its sha256"
                        )
                elif cstore == "rnd-data":
                    allowed_locs = (
                        {f"runs/{run_id}/files/{p}" for p in paths_by_sha.get(csha, set())}
                        if isinstance(run_id, str) and isinstance(csha, str)
                        else set()
                    )
                    if cloc not in allowed_locs:
                        problems.append(
                            f"{where_loc}: store 'rnd-data' copy location must be "
                            "runs/<id>/files/<path> for a public entry with this sha256"
                        )
                else:
                    if isinstance(csha, str) and len(csha) == 64 and cloc != f"blobs/{csha[:2]}/{csha}":
                        problems.append(
                            f"{where_loc}: blob store copy location must be "
                            "blobs/<sha256[0:2]>/<sha256> for its sha256"
                        )

    return problems


def load_and_validate_file(path: str | Path) -> tuple[str | None, list[str], Any]:
    """Read and parse a JSON file once, validate it, and return `(schema_id, problems, data)`."""
    file_path = Path(path)
    try:
        raw = file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None, ["not valid UTF-8"], None
    except OSError as exc:
        return None, [f"cannot read file ({exc.strerror or type(exc).__name__})"], None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, [f"not valid JSON (line {exc.lineno}, column {exc.colno})"], None

    schema_id = data.get("schema") if isinstance(data, dict) else None
    return (schema_id if isinstance(schema_id, str) else None), validate_document(data), data


def validate_file(path: str | Path) -> tuple[str | None, list[str]]:
    """Read a JSON file from `path` and validate it against its declared schema."""
    schema_id, problems, _ = load_and_validate_file(path)
    return schema_id, problems
