from mongodbapi_search.convert_query import list_to_mongodb, query_to_mongodb

PATH = ["header", "subentries"]
EXACT_PATH = [
    {"value": "header", "multi": "exact"},
    {"value": "subentries", "multi": "exact"},
]


def test_query_to_mongodb_phrase():
    ast = {"type": "phrase", "value": "friedrich"}

    assert query_to_mongodb(ast, path=PATH, exact_analyzer="exact") == {
        "phrase": {
            "query": "friedrich",
            "path": EXACT_PATH,
            "slop": 0,
        }
    }


def test_query_to_mongodb_phrase_constant_scoring():
    ast = {"type": "phrase", "value": "friedrich"}

    assert query_to_mongodb(ast, path=PATH, exact_analyzer="exact", scoring_option="constant") == {
        "phrase": {
            "query": "friedrich",
            "path": EXACT_PATH,
            "slop": 0,
            "score": {"constant": {"value": 1}},
        }
    }


def test_query_to_mongodb_phrase_omits_nonconstant_scoring():
    ast = {"type": "phrase", "value": "friedrich"}

    assert "score" not in query_to_mongodb(
        ast, path=PATH, exact_analyzer="exact", scoring_option="boost"
    )["phrase"]


def test_query_to_mongodb_fuzzy_and_compound():
    ast = {
        "type": "and",
        "children": [
            {"type": "phrase", "value": "erhard"},
            {
                "type": "or",
                "children": [
                    {"type": "phrase", "value": "ulm"},
                    {"type": "fuzzy", "value": "wien", "distance": 1},
                ],
            },
        ],
    }

    result = query_to_mongodb(ast, path=PATH, exact_analyzer="exact")

    assert result == {
        "compound": {
            "must": [
                {
                    "phrase": {
                        "query": "erhard",
                        "path": EXACT_PATH,
                        "slop": 0,
                    }
                },
                {
                    "compound": {
                        "should": [
                            {
                                "phrase": {
                                    "query": "ulm",
                                    "path": EXACT_PATH,
                                    "slop": 0,
                                }
                            },
                            {
                                "text": {
                                    "query": "wien",
                                    "path": EXACT_PATH,
                                    "fuzzy": {"maxEdits": 1},
                                }
                            },
                        ],
                        "minimumShouldMatch": 1,
                    }
                },
            ]
        }
    }


def test_query_to_mongodb_uses_the_given_exact_analyzer():
    ast = {"type": "phrase", "value": "friedrich"}

    assert query_to_mongodb(ast, path=["title"], exact_analyzer="verbatim") == {
        "phrase": {
            "query": "friedrich",
            "path": [{"value": "title", "multi": "verbatim"}],
            "slop": 0,
        }
    }


def test_query_to_mongodb_text_with_partial_words_uses_the_fields_analyzer():
    ast = {"type": "text", "value": "fried"}

    assert query_to_mongodb(
        ast, path=PATH, exact_analyzer="exact", partial_words=True
    ) == {
        "text": {
            "query": "fried",
            "path": ["header", "subentries"],
        }
    }


def test_query_to_mongodb_text_without_partial_words_is_an_exact_phrase():
    ast = {"type": "text", "value": "fried"}

    assert query_to_mongodb(ast, path=PATH, exact_analyzer="exact") == {
        "phrase": {
            "query": "fried",
            "path": EXACT_PATH,
            "slop": 0,
        }
    }


def test_list_to_mongodb_requires_every_query():
    asts = [
        {"type": "phrase", "value": "Person"},
        {"type": "text", "value": "Place"},
    ]

    assert list_to_mongodb(
        asts, path=["header_entities.type"], exact_analyzer="exact"
    ) == {
        "compound": {
            "must": [
                {
                    "phrase": {
                        "query": label,
                        "path": [
                            {"value": "header_entities.type", "multi": "exact"}
                        ],
                        "slop": 0,
                    }
                }
                for label in ["Person", "Place"]
            ]
        }
    }
