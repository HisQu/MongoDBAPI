# mongodbapi-search

The regest search language from MongoDBAPI as a small package: it turns what a user types into a
MongoDB Search request. It needs no database and no other packages, so the v1 app
(datamodel-workflow) and DMW v2 can both pin it.

## What is in it

- `regest_search_parser.parse_regest_search_query(raw_query)`: the typed query as a tree of dicts
  with five node types, `text`, `phrase`, `fuzzy`, `and` and `or`. An empty query gives `None`.
- `convert_query.query_to_mongodb(ast, path, exact_analyzer, partial_words=False, scoring_option=None)`:
  the tree as a MongoDB Search operator for `$search`.
  - `path`: the fields to search.
  - `exact_analyzer`: the name of the index's multi analyzer for exact words.
  - `partial_words`: bare words (`text` nodes) search the fields' own analyzer; otherwise they are
    exact phrases like quoted words.
  - `scoring_option="constant"`: every hit scores 1; anything else keeps MongoDB's own score (BM25).
- `convert_query.list_to_mongodb(asts, path, exact_analyzer, partial_words=False, scoring_option=None)`:
  several trees that must all match.
- `search_query_directives.parse_search_query_directives(raw_query)`: the search-field commands
  `/type:`, `/scoring:`, `/search_ontology`, `/header_label:`, `/subentry_label:` and `/clear`,
  e.g. `Henricus /type:annotated /header_label:[Person, Place=Bocholdia]`. It returns a dict with
  the remaining full-text `query` and one key per command, and raises `ValueError` for an unknown or
  malformed command. `resolve_annotation_labels(requested_labels, available_labels)` keeps the
  labels only if all of them exist. A Python port of the v1 frontend's `searchQueryDirectives.ts`.
- [`indexes/`](indexes/README.md): where the three index definitions belong (not written yet).

## How v1 and v2 use it

- **MongoDBAPI** depends on it. `MongoDBAPI.convert_query` keeps its old behaviour by adding RG's
  fields: without a path it searches `header` and `subentries` with partial words, with a path every
  word is exact, and the exact analyzer is `exact`.
- **v1** pins MongoDBAPI by commit as before. uv installs this package from the same commit's
  subfolder (MongoDBAPI's `[tool.uv.sources]`). pip ignores that table: install
  `./mongodbapi-search` first.
- **v2** pins only this package:

  ```toml
  [project]
  dependencies = ["mongodbapi-search"]

  [tool.uv.sources]
  mongodbapi-search = { git = "https://github.com/HisQu/MongoDBAPI", subdirectory = "mongodbapi-search", rev = "<commit>" }
  ```

## Tests

From this folder, in a few seconds, with no database:

```sh
uvx --with-editable . pytest
```

or `pip install -e . pytest` and `pytest`.
