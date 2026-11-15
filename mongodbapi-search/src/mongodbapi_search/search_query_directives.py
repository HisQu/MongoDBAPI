"""Search-field commands such as /type:raw, a Python port of
datamodel-workflow's frontend/src/utils/searchQueryDirectives.ts.

parse_search_query_directives returns a dict with the remaining full-text
query under "query" and only the keys whose command was given.
"""

import re

DIRECTIVE_PATTERN = re.compile(r"/([A-Za-z_][A-Za-z0-9_]*)(?::(\[[^/\]]*\]|[^\s/]*))?")
EQUALS_DIRECTIVE_PATTERN = re.compile(r"/[A-Za-z_][A-Za-z0-9_]*=")

REGEST_TYPES = ("all", "raw", "annotated", "ontology")
SCORING_OPTIONS = ("constant", "Bm_25")


def get_directive_value(value):
    trimmed = (value or "").strip()
    if trimmed.startswith("[") and trimmed.endswith("]"):
        return trimmed[1:-1].strip()
    return trimmed


def parse_annotation_filters(value):
    entries = [entry.strip() for entry in get_directive_value(value).split(",")]
    result = {"labels": [], "specific_labels": [], "specific_values": []}

    for entry in filter(None, entries):
        label, equals, annotation_value = entry.partition("=")
        if not equals:
            result["labels"].append(entry)
            continue

        label = label.strip()
        annotation_value = annotation_value.strip()
        if not label or not annotation_value:
            result["labels"].append(label or entry)
            continue
        result["specific_labels"].append(label)
        result["specific_values"].append(annotation_value)

    return result


def parse_search_query_directives(raw_query):
    if EQUALS_DIRECTIVE_PATTERN.search(raw_query):
        raise ValueError("Use ':' instead of '=' to assign search directive values.")

    parsed = {}

    def apply_directive(match):
        name, value = match.group(1), match.group(2)

        if name == "clear":
            if value is not None:
                raise ValueError("The /clear directive does not accept a value.")
            parsed["clear"] = True
        elif name == "type":
            regest_type = get_directive_value(value)
            parsed["regest_type"] = regest_type if regest_type in REGEST_TYPES else "all"
        elif name == "scoring":
            scoring = get_directive_value(value)
            parsed["scoring_option"] = scoring if scoring in SCORING_OPTIONS else "constant"
        elif name == "search_ontology":
            if value is not None:
                raise ValueError("The /search_ontology directive does not accept a value.")
            parsed["search_ontology_boxes"] = True
        elif name == "header_label":
            filters = parse_annotation_filters(value)
            parsed["header_annotation_labels"] = filters["labels"]
            if filters["specific_labels"]:
                parsed["specific_header_annotation_labels"] = filters["specific_labels"]
                parsed["specific_header_annotation_values"] = filters["specific_values"]
        elif name == "subentry_label":
            filters = parse_annotation_filters(value)
            parsed["subentry_annotation_labels"] = filters["labels"]
            if filters["specific_labels"]:
                parsed["specific_subentry_annotation_labels"] = filters["specific_labels"]
                parsed["specific_subentry_annotation_values"] = filters["specific_values"]
        else:
            raise ValueError(f"Unknown search directive: /{name}")
        return " "

    query = DIRECTIVE_PATTERN.sub(apply_directive, raw_query)
    return {"query": re.sub(r"\s+", " ", query).strip(), **parsed}


def resolve_annotation_labels(requested_labels, available_labels):
    available = set(available_labels)
    return requested_labels if all(label in available for label in requested_labels) else []
