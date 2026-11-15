import logging

logger = logging.getLogger(__name__)


def query_to_mongodb(ast, path, exact_analyzer, partial_words=False, scoring_option=None):
    """Convert a query AST into a MongoDB Search operator.

    path: the fields to search. exact_analyzer: the name of the index's
    multi analyzer for exact words. partial_words: bare words (text nodes)
    search the fields' own analyzer instead of exact words.
    """
    search_path = path
    exact_path = [{"value": item, "multi": exact_analyzer} for item in search_path]
    use_partial_text = partial_words

    stack = [(ast, False)]
    results = {}

    while stack:
        node, processed = stack.pop()
        node_id = id(node)

        if not processed:
            stack.append((node, True))

            for child in node.get("children", []):
                stack.append((child, False))

        else:
            node_type = node["type"]

            if node_type == "phrase" or (
                node_type == "text" and not use_partial_text
            ):
                phrase = {
                    "query": node["value"],
                    "path": exact_path,
                    "slop": 0
                }

                if scoring_option == "constant":
                    phrase["score"] = {
                        "constant": {"value": 1}
                    }

                results[node_id] = {"phrase": phrase}

            elif node_type == "text":
                text = {
                    "query": node["value"],
                    "path": search_path,
                }

                if scoring_option == "constant":
                    text["score"] = {
                        "constant": {"value": 1}
                    }

                results[node_id] = {"text": text}

            elif node_type == "fuzzy":
                fuzzy = {
                    "query": node["value"],
                    "path": exact_path,
                    "fuzzy": {
                        "maxEdits": node["distance"]
                    }
                }

                if scoring_option == "constant":
                    fuzzy["score"] = {
                        "constant": {"value": 1}
                    }

                results[node_id] = {"text": fuzzy}

            elif node_type == "and":
                results[node_id] = {
                    "compound": {
                        "must": [
                            results[id(child)]
                            for child in node["children"]
                        ]
                    }
                }

            elif node_type == "or":
                results[node_id] = {
                    "compound": {
                        "should": [
                            results[id(child)]
                            for child in node["children"]
                        ],
                        "minimumShouldMatch": 1
                    }
                }

    return results[id(ast)]


def list_to_mongodb(asts, path, exact_analyzer, partial_words=False, scoring_option=None):
    """Convert a list of query ASTs into a MongoDB AND compound query."""
    return {
        "compound": {
            "must": [
                query_to_mongodb(
                    ast,
                    path=path,
                    exact_analyzer=exact_analyzer,
                    partial_words=partial_words,
                    scoring_option=scoring_option,
                )
                for ast in asts
            ]
        }
    }