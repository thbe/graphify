"""Deterministic structural extraction for ABAP CDS (.asddls) files."""
from __future__ import annotations

import re
from pathlib import Path

from graphify.extractors.base import _file_stem, _make_id, _read_source_text


_IDENTIFIER = r"(?:/[A-Za-z0-9_]+/)?[A-Za-z_][A-Za-z0-9_~]*"

_DEFINE_VIEW_RE = re.compile(
    rf"^\s*define\s+(?:root\s+)?(?:view\s+entity|view)\s+(?P<name>{_IDENTIFIER})\b",
    re.IGNORECASE | re.MULTILINE,
)
_EXTEND_VIEW_RE = re.compile(
    rf"^\s*extend\s+view\s+(?P<base>{_IDENTIFIER})\s+with\s+(?P<name>{_IDENTIFIER})\b",
    re.IGNORECASE | re.MULTILINE,
)
_SOURCE_SELECT_RE = re.compile(
    rf"\bas\s+select(?:\s+distinct)?\s+from\s+(?P<source>{_IDENTIFIER})(?:\s*\(|\b)",
    re.IGNORECASE,
)
_SOURCE_PROJECTION_RE = re.compile(
    rf"\bas\s+projection\s+on\s+(?P<source>{_IDENTIFIER})(?:\s*\(|\b)",
    re.IGNORECASE,
)
_JOIN_RE = re.compile(
    rf"\b(?:(?:inner|left(?:\s+outer)?|right(?:\s+outer)?|full(?:\s+outer)?|cross)\s+)?join\s+(?P<source>{_IDENTIFIER})(?:\s*\(|\b)",
    re.IGNORECASE,
)
_ASSOCIATION_RE = re.compile(
    rf"\bassociation(?:\s*\[[^\]]+\])?\s+to\s+(?P<source>{_IDENTIFIER})(?:\s*\(|\b)",
    re.IGNORECASE,
)


def _strip_comments(text: str) -> str:
    out: list[str] = []
    i = 0
    in_string = False
    block_depth = 0
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""

        if block_depth > 0:
            if ch == "/" and nxt == "*":
                block_depth += 1
                out.extend("  ")
                i += 2
                continue
            if ch == "*" and nxt == "/":
                block_depth -= 1
                out.extend("  ")
                i += 2
                continue
            out.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        if not in_string and ch == "/" and nxt == "*":
            block_depth = 1
            out.extend("  ")
            i += 2
            continue

        if not in_string and ch == "/" and nxt == "/":
            out.extend("  ")
            i += 2
            while i < len(text) and text[i] != "\n":
                out.append(" ")
                i += 1
            continue

        if ch == "'":
            out.append(ch)
            if in_string and i + 1 < len(text) and text[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_string = not in_string
            i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def extract_abap_cds(path: Path) -> dict:
    try:
        raw = _read_source_text(path, warn=False)
    except Exception as exc:
        return {"nodes": [], "edges": [], "error": str(exc)}

    clean = _strip_comments(raw)
    str_path = str(path)
    stem = _file_stem(path)

    nodes: list[dict] = []
    edges: list[dict] = []
    used_ids: set[str] = set()
    edge_keys: set[tuple[str, str, str, str]] = set()
    entity_nodes: dict[tuple[str, str], str] = {}
    dependency_nodes: dict[str, str] = {}

    def _line_for(offset: int) -> int:
        return clean.count("\n", 0, offset) + 1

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

    def _add_node(
        *,
        kind: str,
        key: tuple[str, ...],
        label: str,
        line: int,
        id_parts: tuple[str, ...],
        source_file: str,
        source_location: str,
    ) -> str:
        if len(key) == 2 and key[0] == "entity" and key in entity_nodes:
            return entity_nodes[key]
        if len(key) == 2 and key[0] == "dependency" and key[1] in dependency_nodes:
            return dependency_nodes[key[1]]

        nid = _guarded_id(*id_parts)
        nodes.append({
            "id": nid,
            "label": label,
            "file_type": "code",
            "source_file": source_file,
            "source_location": source_location,
            "metadata": {"language": "abap_cds", "kind": kind},
        })

        if len(key) == 2 and key[0] == "entity":
            entity_nodes[key] = nid
        elif len(key) == 2 and key[0] == "dependency":
            dependency_nodes[key[1]] = nid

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

    file_nid = _add_node(
        kind="file",
        key=("entity", str_path),
        label=path.name,
        line=1,
        id_parts=(str_path,),
        source_file=str_path,
        source_location="L1",
    )

    declarations: list[tuple[int, str, str, str | None]] = []
    for match in _DEFINE_VIEW_RE.finditer(clean):
        declarations.append((match.start(), "view", match.group("name"), None))
    for match in _EXTEND_VIEW_RE.finditer(clean):
        declarations.append((match.start(), "extend", match.group("name"), match.group("base")))
    declarations.sort(key=lambda item: item[0])

    if not declarations:
        return {"nodes": nodes, "edges": edges, "input_tokens": 0, "output_tokens": 0}

    for idx, (start, decl_kind, decl_name, decl_base) in enumerate(declarations):
        end = declarations[idx + 1][0] if idx + 1 < len(declarations) else len(clean)
        segment = clean[start:end]
        line = _line_for(start)

        entity_nid = _add_node(
            kind="cds_view" if decl_kind == "view" else "cds_extension",
            key=("entity", f"{decl_kind}:{decl_name.upper()}"),
            label=decl_name,
            line=line,
            id_parts=(stem, decl_kind, decl_name),
            source_file=str_path,
            source_location=f"L{line}",
        )
        _add_edge(file_nid, entity_nid, "contains", line)

        if decl_base:
            base_line = line
            base_nid = _add_node(
                kind="cds_dependency",
                key=("dependency", decl_base.upper()),
                label=decl_base,
                line=base_line,
                id_parts=("cds", "dep", decl_base),
                source_file="",
                source_location="",
            )
            _add_edge(entity_nid, base_nid, "depends_on", base_line, context="extend")

        source_matches = list(_SOURCE_SELECT_RE.finditer(segment)) + list(_SOURCE_PROJECTION_RE.finditer(segment))
        for source_match in source_matches:
            source_name = source_match.group("source")
            source_line = _line_for(start + source_match.start())
            source_nid = _add_node(
                kind="cds_dependency",
                key=("dependency", source_name.upper()),
                label=source_name,
                line=source_line,
                id_parts=("cds", "dep", source_name),
                source_file="",
                source_location="",
            )
            _add_edge(entity_nid, source_nid, "source", source_line, context="from")
            _add_edge(entity_nid, source_nid, "depends_on", source_line, context="source")

        for join_match in _JOIN_RE.finditer(segment):
            source_name = join_match.group("source")
            join_line = _line_for(start + join_match.start())
            join_nid = _add_node(
                kind="cds_dependency",
                key=("dependency", source_name.upper()),
                label=source_name,
                line=join_line,
                id_parts=("cds", "dep", source_name),
                source_file="",
                source_location="",
            )
            _add_edge(entity_nid, join_nid, "joins", join_line, context="join")
            _add_edge(entity_nid, join_nid, "depends_on", join_line, context="join")

        for assoc_match in _ASSOCIATION_RE.finditer(segment):
            source_name = assoc_match.group("source")
            assoc_line = _line_for(start + assoc_match.start())
            assoc_nid = _add_node(
                kind="cds_dependency",
                key=("dependency", source_name.upper()),
                label=source_name,
                line=assoc_line,
                id_parts=("cds", "dep", source_name),
                source_file="",
                source_location="",
            )
            _add_edge(entity_nid, assoc_nid, "depends_on", assoc_line, context="association")

    return {"nodes": nodes, "edges": edges, "input_tokens": 0, "output_tokens": 0}
