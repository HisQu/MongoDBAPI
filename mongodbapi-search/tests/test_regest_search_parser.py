import pytest

from mongodbapi_search.regest_search_parser import parse_regest_search_query


@pytest.mark.parametrize(
    "query, expected",
    [
        (
            "Henricus",
            {"type": "text", "value": "Henricus"},
        ),
        (
            "Andreas",
            {"type": "text", "value": "Andreas"},
        ),
        (
            "Ortenburg",
            {"type": "text", "value": "Ortenburg"},
        ),
        (
            "Henricus de Bocholdia",
            {
                "type": "and",
                "children": [
                    {"type": "text", "value": "Henricus"},
                    {"type": "text", "value": "de"},
                    {"type": "text", "value": "Bocholdia"},
                ],
            },
        ),
        (
            "Henricus AND Bocholdia",
            {
                "type": "and",
                "children": [
                    {"type": "text", "value": "Henricus"},
                    {"type": "text", "value": "Bocholdia"},
                ],
            },
        ),
        (
            "Henricus OR Friderich",
            {
                "type": "or",
                "children": [
                    {"type": "text", "value": "Henricus"},
                    {"type": "text", "value": "Friderich"},
                ],
            },
        ),
        (
            '"Henricus de Bocholdia"',
            {"type": "phrase", "value": "Henricus de Bocholdia"},
        ),
        (
            'Johannes AND "Johannes"',
            {
                "type": "and",
                "children": [
                    {"type": "text", "value": "Johannes"},
                    {"type": "phrase", "value": "Johannes"},
                ],
            },
        ),
        (
            '"Henricus de Bocholdia"~3',
            {
                'type': 'and', 
                'children': [
                    {'type': 'fuzzy', 'value': 'Henricus', 'distance': 2}, 
                    {'type': 'fuzzy', 'value': 'de', 'distance': 2}, 
                    {'type': 'fuzzy', 'value': 'Bocholdia', 'distance': 2}
                ]
            }
        ),
        (
            'Friderich~2',
            {"type": "fuzzy", "value": "Friderich", "distance": 2},
        ),
        (
            '"Friedrich"~2',
            {"type": "fuzzy", "value": "Friedrich", "distance": 2},
        ),
        (
            'Friderich~1 AND "Henricus"',
            {
                "type": "and",
                "children": [
                    {"type": "fuzzy", "value": "Friderich", "distance": 1},
                    {"type": "phrase", "value": "Henricus"},
                ],
            },
        ),
        (
            "",
            None,
        ),
        (
            'Friderich~ and "Henrich',
            {
                "type": "and",
                "children": [
                    {"type": "fuzzy", "value": "Friderich", "distance": 2},
                    {"type": "text", "value": "Henrich"},
                ],
            },
        ),
    ],
)
def test_regest_search_parser(query, expected):
    assert parse_regest_search_query(query) == expected
