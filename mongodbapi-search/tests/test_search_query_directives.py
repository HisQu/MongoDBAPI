"""Simeon's cases from datamodel-workflow's searchQueryDirectives.test.ts, in Python."""

import re

import pytest

from mongodbapi_search.search_query_directives import (
    parse_search_query_directives,
    resolve_annotation_labels,
)


def test_extracts_directives_and_leaves_the_full_text_query():
    assert parse_search_query_directives(
        "Henricus /type:annotated /scoring:Bm_25 /search_ontology /header_label:[Person, Place] /subentry_label:Date"
    ) == {
        "query": "Henricus",
        "regest_type": "annotated",
        "scoring_option": "Bm_25",
        "search_ontology_boxes": True,
        "header_annotation_labels": ["Person", "Place"],
        "subentry_annotation_labels": ["Date"],
    }


def test_uses_the_default_for_unsupported_values():
    assert parse_search_query_directives("/type:unknown /scoring:unknown") == {
        "query": "",
        "regest_type": "all",
        "scoring_option": "constant",
    }


def test_parses_specific_header_and_subentry_label_values():
    assert parse_search_query_directives(
        "Johannes /header_label:[Person=Johannes, Place=Bocholdia] /subentry_label:Event=Schlacht"
    ) == {
        "query": "Johannes",
        "header_annotation_labels": [],
        "specific_header_annotation_labels": ["Person", "Place"],
        "specific_header_annotation_values": ["Johannes", "Bocholdia"],
        "subentry_annotation_labels": [],
        "specific_subentry_annotation_labels": ["Event"],
        "specific_subentry_annotation_values": ["Schlacht"],
    }


def test_preserves_label_only_filters_alongside_value_specific_filters():
    assert parse_search_query_directives("/header_label:[Person, Place=Bocholdia]") == {
        "query": "",
        "header_annotation_labels": ["Person"],
        "specific_header_annotation_labels": ["Place"],
        "specific_header_annotation_values": ["Bocholdia"],
    }


def test_recognizes_clear_and_removes_it_from_the_search_query():
    assert parse_search_query_directives(" /clear ") == {"query": "", "clear": True}


def test_rejects_a_value_supplied_to_clear():
    with pytest.raises(ValueError, match=re.escape("The /clear directive does not accept a value.")):
        parse_search_query_directives("/clear:true")


def test_rejects_the_previous_equals_syntax():
    with pytest.raises(ValueError, match=re.escape("Use ':' instead of '=' to assign search directive values.")):
        parse_search_query_directives("/type=raw")


def test_keeps_short_regest_ids_containing_a_slash_intact():
    assert parse_search_query_directives("3/57")["query"] == "3/57"


def test_rejects_unknown_directives():
    with pytest.raises(ValueError, match=re.escape("Unknown search directive: /unknown")):
        parse_search_query_directives("term /unknown:value")


def test_resolves_available_labels_and_defaults_to_no_labels_for_unknown_values():
    assert resolve_annotation_labels(["Person", "Place"], ["Person", "Place"]) == ["Person", "Place"]
    assert resolve_annotation_labels(["Missing"], ["Person", "Place"]) == []
