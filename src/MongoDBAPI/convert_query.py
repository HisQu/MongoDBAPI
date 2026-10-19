def query_to_mongodb(ast, path=None):
    search_path = ["header", "subentries"] if path is None else path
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

            if node_type == "phrase":
                results[node_id] = {
                    "phrase": {
                        "query": node["value"],
                        "path": search_path,
                        "score": {"function": {"constant": 1}}
                    }
                }

            elif node_type == "fuzzy":
                results[node_id] = {
                    "text": {
                        "query": node["value"],
                        "path": search_path,
                        "fuzzy": {
                            "maxEdits": node["distance"]
                        },
                    }
                }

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


def list_to_mongodb(asts, path=None):
    """Convert a list of query ASTs into a MongoDB AND compound query."""
    return {
        "compound": {
            "must": [query_to_mongodb(ast, path=path) for ast in asts]
        }
    }