"""Deterministic structural extraction for ABAP source files."""
from __future__ import annotations

import re
from pathlib import Path

from graphify.extractors.base import _file_stem, _make_id, _read_source_text


_IDENTIFIER = r"(?:/[A-Za-z0-9_]+/)?[A-Za-z_][A-Za-z0-9_~]*"
_CLASS_RE = re.compile(
    rf"^\s*CLASS\s+(?P<name>{_IDENTIFIER})\s+(?P<kind>DEFINITION|IMPLEMENTATION)\b",
    re.IGNORECASE,
)
_INTERFACE_RE = re.compile(rf"^\s*INTERFACE\s+(?P<name>{_IDENTIFIER})\b", re.IGNORECASE)
_ENDCLASS_RE = re.compile(r"^\s*ENDCLASS\b", re.IGNORECASE)
_METHOD_START_RE = re.compile(rf"^\s*METHOD\s+(?P<name>{_IDENTIFIER})\s*\.", re.IGNORECASE)
_METHOD_END_RE = re.compile(r"^\s*ENDMETHOD\b", re.IGNORECASE)
_FORM_START_RE = re.compile(r"^\s*FORM\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)\b", re.IGNORECASE)
_FORM_END_RE = re.compile(r"^\s*ENDFORM\b", re.IGNORECASE)
_FUNCTION_START_RE = re.compile(rf"^\s*FUNCTION\s+(?P<name>{_IDENTIFIER})\s*\.", re.IGNORECASE)
_FUNCTION_END_RE = re.compile(r"^\s*ENDFUNCTION\b", re.IGNORECASE)
_INSTANCE_CALL_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*->(?P<name>[A-Za-z_][A-Za-z0-9_~]*)\s*\(", re.IGNORECASE)
_STATIC_CALL_RE = re.compile(rf"(?<![A-Za-z0-9_~/])(?P<class>{_IDENTIFIER})=>(?P<name>[A-Za-z_][A-Za-z0-9_~]*)\s*\(", re.IGNORECASE)
_CALL_METHOD_INSTANCE_RE = re.compile(
    r"\bCALL\s+METHOD\s+[A-Za-z_][A-Za-z0-9_]*->(?P<name>[A-Za-z_][A-Za-z0-9_~]*)\b",
    re.IGNORECASE,
)
_CALL_METHOD_STATIC_RE = re.compile(
    rf"\bCALL\s+METHOD\s+(?P<class>{_IDENTIFIER})=>(?P<name>[A-Za-z_][A-Za-z0-9_~]*)\b",
    re.IGNORECASE,
)
_CALL_METHOD_BARE_RE = re.compile(r"\bCALL\s+METHOD\s+(?P<name>[A-Za-z_][A-Za-z0-9_~]*)\b(?!\s*(?:->|=>))", re.IGNORECASE)
_CALL_FUNCTION_RE = re.compile(r"\bCALL\s+FUNCTION\s+'(?P<name>[^']+)'", re.IGNORECASE)
_PERFORM_RE = re.compile(r"\bPERFORM\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)\b", re.IGNORECASE)
_TYPE_REF_RE = re.compile(rf"\bTYPE\s+REF\s+TO\s+(?P<name>{_IDENTIFIER})\b", re.IGNORECASE)
_TYPE_RE = re.compile(rf"\bTYPE\s+(?P<name>{_IDENTIFIER})\b", re.IGNORECASE)

_ABAP_TYPE_KEYWORDS = frozenset({
    "REF",
    "TABLE",
    "STANDARD",
    "SORTED",
    "HASHED",
    "LINE",
    "RANGE",
})

_ABAP_BUILTIN_TYPES = frozenset({
    "ANY",
    "DATA",
    "OBJECT",
    "SIMPLE",
    "CLIKE",
    "CSEQUENCE",
    "XSEQUENCE",
    "NUMERIC",
    "C",
    "N",
    "X",
    "I",
    "INT1",
    "INT2",
    "INT4",
    "INT8",
    "P",
    "F",
    "STRING",
    "XSTRING",
    "D",
    "T",
    "UTCLONG",
    "TIMESTAMP",
    "TIMESTAMPL",
    "DECFLOAT16",
    "DECFLOAT34",
    "SSTRING",
    "ABAP_BOOL",
    "CHAR",
    "NUMC",
    "RAW",
})


def _strip_inline_comment(line: str) -> str:
    out: list[str] = []
    i = 0
    in_string = False
    while i < len(line):
        ch = line[i]
        if ch == "'":
            out.append(ch)
            if in_string:
                if i + 1 < len(line) and line[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                in_string = False
            else:
                in_string = True
            i += 1
            continue
        if ch == '"' and not in_string:
            break
        out.append(ch)
        i += 1
    return "".join(out)


def _is_builtin_type(type_name: str) -> bool:
    upper = type_name.upper()
    return upper in _ABAP_TYPE_KEYWORDS or upper in _ABAP_BUILTIN_TYPES


def extract_abap(path: Path) -> dict:
    try:
        raw = _read_source_text(path, warn=False)
    except Exception as exc:
        return {"nodes": [], "edges": [], "error": str(exc)}

    str_path = str(path)
    stem = _file_stem(path)
    nodes: list[dict] = []
    edges: list[dict] = []
    used_ids: set[str] = set()
    node_keys: dict[tuple[str, ...], str] = {}
    edge_keys: set[tuple[str, str, str, str]] = set()

    def _guarded_id(*parts: str) -> str:
        base = _make_id(*parts)
        if base not in used_ids:
            used_ids.add(base)
            return base
        idx = 2
        while True:
            cand = _make_id(base, str(idx))
            if cand not in used_ids:
                used_ids.add(cand)
                return cand
            idx += 1

    def _add_node(kind: str, label: str, line: int, key: tuple[str, ...], *id_parts: str) -> str:
        existing = node_keys.get(key)
        if existing:
            return existing
        nid = _guarded_id(*id_parts)
        nodes.append({
            "id": nid,
            "label": label,
            "file_type": "code",
            "source_file": str_path,
            "source_location": f"L{line}",
            "metadata": {"language": "abap", "kind": kind},
        })
        node_keys[key] = nid
        return nid

    def _add_edge(source: str, target: str, relation: str, line: int, context: str | None = None) -> None:
        ctx = context or ""
        edge_key = (source, target, relation, ctx)
        if edge_key in edge_keys:
            return
        edge_keys.add(edge_key)
        edge: dict[str, object] = {
            "source": source,
            "target": target,
            "relation": relation,
            "confidence": "EXTRACTED",
            "source_file": str_path,
            "source_location": f"L{line}",
            "weight": 1.0,
        }
        if context:
            edge["context"] = context
        edges.append(edge)

    file_nid = _add_node("file", path.name, 1, ("file", str_path), str_path)

    class_nids: dict[str, str] = {}
    interface_nids: dict[str, str] = {}
    form_nids: dict[str, str] = {}
    function_nids: dict[str, str] = {}
    method_nids: dict[tuple[str, str], str] = {}

    active_impl_class_nid: str | None = None
    active_scope_nid: str | None = None

    def _scope_node() -> str:
        if active_scope_nid:
            return active_scope_nid
        if active_impl_class_nid:
            return active_impl_class_nid
        return file_nid

    def _ensure_class(name: str, line: int) -> str:
        key = name.upper()
        nid = class_nids.get(key)
        if nid:
            return nid
        nid = _add_node("class", name, line, ("class", key), stem, "class", name)
        class_nids[key] = nid
        _add_edge(file_nid, nid, "contains", line)
        return nid

    def _ensure_interface(name: str, line: int) -> str:
        key = name.upper()
        nid = interface_nids.get(key)
        if nid:
            return nid
        nid = _add_node("interface", name, line, ("interface", key), stem, "interface", name)
        interface_nids[key] = nid
        _add_edge(file_nid, nid, "contains", line)
        return nid

    def _ensure_method(parent_nid: str, method_name: str, line: int) -> str:
        key = (parent_nid, method_name.upper())
        nid = method_nids.get(key)
        if nid:
            return nid
        nid = _add_node(
            "method",
            f"{method_name}()",
            line,
            ("method", parent_nid, method_name.upper()),
            parent_nid,
            "method",
            method_name,
        )
        method_nids[key] = nid
        _add_edge(parent_nid, nid, "contains", line)
        return nid

    def _ensure_unbound_method(method_name: str, line: int) -> str:
        return _add_node(
            "method",
            f"{method_name}()",
            line,
            ("method_unbound", method_name.upper()),
            stem,
            "method",
            method_name,
        )

    def _ensure_form(name: str, line: int) -> str:
        key = name.upper()
        nid = form_nids.get(key)
        if nid:
            return nid
        nid = _add_node("form", f"{name}()", line, ("form", key), stem, "form", name)
        form_nids[key] = nid
        _add_edge(file_nid, nid, "contains", line)
        return nid

    def _ensure_function(name: str, line: int) -> str:
        key = name.upper()
        nid = function_nids.get(key)
        if nid:
            return nid
        nid = _add_node("function", name, line, ("function", key), stem, "function", name)
        function_nids[key] = nid
        _add_edge(file_nid, nid, "contains", line)
        return nid

    def _ensure_type(type_name: str, line: int) -> str:
        upper = type_name.upper()
        if upper in class_nids:
            return class_nids[upper]
        if upper in interface_nids:
            return interface_nids[upper]
        return _add_node("type", type_name, line, ("type", upper), stem, "type", type_name)

    for line_no, raw_line in enumerate(raw.splitlines(), start=1):
        if raw_line.startswith("*"):
            continue
        line = _strip_inline_comment(raw_line)
        if not line.strip():
            continue

        class_match = _CLASS_RE.match(line)
        if class_match:
            class_name = class_match.group("name")
            kind = class_match.group("kind").upper()
            class_nid = _ensure_class(class_name, line_no)
            if kind == "IMPLEMENTATION":
                active_impl_class_nid = class_nid
            continue

        if _ENDCLASS_RE.match(line):
            active_impl_class_nid = None
            continue

        interface_match = _INTERFACE_RE.match(line)
        if interface_match:
            _ensure_interface(interface_match.group("name"), line_no)
            continue

        method_match = _METHOD_START_RE.match(line)
        if method_match:
            parent_nid = active_impl_class_nid or file_nid
            active_scope_nid = _ensure_method(parent_nid, method_match.group("name"), line_no)
            continue

        if _METHOD_END_RE.match(line):
            active_scope_nid = None
            continue

        form_match = _FORM_START_RE.match(line)
        if form_match:
            active_scope_nid = _ensure_form(form_match.group("name"), line_no)
            continue

        if _FORM_END_RE.match(line):
            active_scope_nid = None
            continue

        function_match = _FUNCTION_START_RE.match(line)
        if function_match:
            active_scope_nid = _ensure_function(function_match.group("name"), line_no)
            continue

        if _FUNCTION_END_RE.match(line):
            active_scope_nid = None
            continue

        scope_nid = _scope_node()

        for match in _STATIC_CALL_RE.finditer(line):
            class_nid = _ensure_class(match.group("class"), line_no)
            callee_nid = _ensure_method(class_nid, match.group("name"), line_no)
            _add_edge(scope_nid, callee_nid, "calls", line_no, context="call")

        for match in _INSTANCE_CALL_RE.finditer(line):
            callee_nid = _ensure_unbound_method(match.group("name"), line_no)
            _add_edge(scope_nid, callee_nid, "calls", line_no, context="call")

        for match in _CALL_METHOD_STATIC_RE.finditer(line):
            class_nid = _ensure_class(match.group("class"), line_no)
            callee_nid = _ensure_method(class_nid, match.group("name"), line_no)
            _add_edge(scope_nid, callee_nid, "calls", line_no, context="call")

        for match in _CALL_METHOD_INSTANCE_RE.finditer(line):
            callee_nid = _ensure_unbound_method(match.group("name"), line_no)
            _add_edge(scope_nid, callee_nid, "calls", line_no, context="call")

        for match in _CALL_METHOD_BARE_RE.finditer(line):
            method_name = match.group("name")
            callee_nid = _ensure_unbound_method(method_name, line_no)
            _add_edge(scope_nid, callee_nid, "calls", line_no, context="call")

        for match in _CALL_FUNCTION_RE.finditer(line):
            target_nid = _ensure_function(match.group("name"), line_no)
            _add_edge(scope_nid, target_nid, "calls", line_no, context="call")

        for match in _PERFORM_RE.finditer(line):
            target_nid = _ensure_form(match.group("name"), line_no)
            _add_edge(scope_nid, target_nid, "calls", line_no, context="call")

        type_ref_spans: list[tuple[int, int]] = []
        for match in _TYPE_REF_RE.finditer(line):
            type_name = match.group("name")
            if _is_builtin_type(type_name):
                continue
            type_ref_spans.append(match.span())
            target_nid = _ensure_type(type_name, line_no)
            _add_edge(scope_nid, target_nid, "references", line_no, context="type")

        for match in _TYPE_RE.finditer(line):
            start = match.start()
            if any(begin <= start < end for begin, end in type_ref_spans):
                continue
            type_name = match.group("name")
            if _is_builtin_type(type_name):
                continue
            target_nid = _ensure_type(type_name, line_no)
            _add_edge(scope_nid, target_nid, "references", line_no, context="type")

    return {"nodes": nodes, "edges": edges, "input_tokens": 0, "output_tokens": 0}
