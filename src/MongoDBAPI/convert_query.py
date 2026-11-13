import logging

logger = logging.getLogger(__name__)


def query_to_mongodb(ast, path=None, scoring_option=None):
    search_path = ["header", "subentries"] if path is None else path
    exact_path = [{"value": item, "multi": "exact"} for item in search_path]
    use_partial_text = path is None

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


def list_to_mongodb(asts, path=None, scoring_option=None):
    """Convert a list of query ASTs into a MongoDB AND compound query."""
    return {
        "compound": {
            "must": [
                query_to_mongodb(
                    ast,
                    path=path,
                    scoring_option=scoring_option,
                )
                for ast in asts
            ]
        }
    }