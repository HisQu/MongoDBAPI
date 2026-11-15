"""Regest search for MongoDBAPI: mongodbapi-search's mapping with RG's fields.

Without a path, it searches header and subentries with partial words.
With a path, every word is exact.
"""

from mongodbapi_search import convert_query

REGEST_SEARCH_PATH = ["header", "subentries"]
EXACT_ANALYZER = "exact"


def query_to_mongodb(ast, path=None, scoring_option=None):
    return convert_query.query_to_mongodb(
        ast,
        path=REGEST_SEARCH_PATH if path is None else path,
        exact_analyzer=EXACT_ANALYZER,
        partial_words=path is None,
        scoring_option=scoring_option,
    )


def list_to_mongodb(asts, path=None, scoring_option=None):
    return convert_query.list_to_mongodb(
        asts,
        path=REGEST_SEARCH_PATH if path is None else path,
        exact_analyzer=EXACT_ANALYZER,
        partial_words=path is None,
        scoring_option=scoring_option,
    )
