from mongodbapi_search.convert_query import query_to_mongodb

PATH = ["header", "subentries"]


def test_query_to_mongodb_phrase():
    ast = {"type": "phrase", "value": "friedrich"}

    assert query_to_mongodb(ast, path=PATH, exact_analyzer="exact") == {
        "phrase": {
            "query": "friedrich",
            "path": ["header", "subentries"],
        }
    }


def test_query_to_mongodb_phrase_constant_scoring():
    ast = {"type": "phrase", "value": "friedrich"}

    assert query_to_mongodb(ast, path=PATH, exact_analyzer="exact", scoring_option="constant") == {
        "phrase": {
            "query": "friedrich",
            "path": ["header", "subentries"],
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
                        "path": ["header", "subentries"],
                    }
                },
                {
                    "compound": {
                        "should": [
                            {
                                "phrase": {
                                    "query": "ulm",
                                    "path": ["header", "subentries"],
                                }
                            },
                            {
                                "text": {
                                    "query": "wien",
                                    "path": ["header", "subentries"],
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
