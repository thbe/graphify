"""ABAP extension wiring checks."""
from __future__ import annotations

from graphify.extractors.abap import extract_abap


def test_abap_registered_as_code_extension():
    from graphify.detect import CODE_EXTENSIONS

    assert ".abap" in CODE_EXTENSIONS


def test_abap_dispatch_registered():
    from graphify.extract import _DISPATCH

    assert _DISPATCH.get(".abap") is extract_abap


def test_abap_language_families_registered():
    from graphify.analyze import _LANG_FAMILY
    from graphify.extract import _LANG_FAMILY_BY_EXT

    assert _LANG_FAMILY_BY_EXT.get(".abap") == "abap"
    assert _LANG_FAMILY.get(".abap") == "abap"


def test_abap_case_insensitive_resolution_registered():
    from graphify.extract import _CASE_INSENSITIVE_EXTS

    assert ".abap" in _CASE_INSENSITIVE_EXTS


def test_abap_hook_extension_registered():
    from graphify.cli import _HOOK_SOURCE_EXTS

    assert ".abap" in _HOOK_SOURCE_EXTS
