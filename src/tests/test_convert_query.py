import MongoDBAPI.RG_raw as rg_raw


def test_query_to_mongodb_text_uses_partial_search_paths():
    ast = {"type": "text", "value": "fried"}

    assert rg_raw.query_to_mongodb(ast) == {
        "text": {
            "query": "fried",
            "path": ["header", "subentries"],
        }
    }


def test_query_to_mongodb_text_converts_custom_paths_and_scores():
    ast = {"type": "text", "value": "fried"}

    assert rg_raw.query_to_mongodb(
        ast, path=["header_entities.type"], scoring_option="constant"
    ) == {
        "phrase": {
            "query": "fried",
            "path": [{"value": "header_entities.type", "multi": "exact"}],
            "slop": 0,
            "score": {"constant": {"value": 1}},
        }
    }


def test_query_to_mongodb_text_is_exact_when_path_is_explicit():
    ast = {"type": "text", "value": "fried"}

    assert rg_raw.query_to_mongodb(
        ast, path=["header", "subentries"]
    ) == {
        "phrase": {
            "query": "fried",
            "path": [
                {"value": "header", "multi": "exact"},
                {"value": "subentries", "multi": "exact"},
            ],
            "slop": 0,
        }
    }
