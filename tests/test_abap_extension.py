"""ABAP extension wiring checks."""
from __future__ import annotations

from graphify.extractors.abap import extract_abap
from graphify.extractors.abap_cds import extract_abap_cds


def test_abap_registered_as_code_extension():
    from graphify.detect import CODE_EXTENSIONS

    assert ".abap" in CODE_EXTENSIONS
    assert ".asddls" in CODE_EXTENSIONS


def test_abap_dispatch_registered():
    from graphify.extract import _DISPATCH

    assert _DISPATCH.get(".abap") is extract_abap
    assert _DISPATCH.get(".asddls") is extract_abap_cds


def test_abap_language_families_registered():
    from graphify.analyze import _LANG_FAMILY
    from graphify.extract import _LANG_FAMILY_BY_EXT

    assert _LANG_FAMILY_BY_EXT.get(".abap") == "abap"
    assert _LANG_FAMILY_BY_EXT.get(".asddls") == "abap"
    assert _LANG_FAMILY.get(".abap") == "abap"
    assert _LANG_FAMILY.get(".asddls") == "abap"


def test_abap_case_insensitive_resolution_registered():
    from graphify.extract import _CASE_INSENSITIVE_EXTS

    assert ".abap" in _CASE_INSENSITIVE_EXTS
    assert ".asddls" in _CASE_INSENSITIVE_EXTS


def test_abap_hook_extension_registered():
    from graphify.cli import _HOOK_SOURCE_EXTS

    assert ".abap" in _HOOK_SOURCE_EXTS
    assert ".asddls" in _HOOK_SOURCE_EXTS
