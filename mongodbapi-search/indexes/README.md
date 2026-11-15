# Search index definitions (still to be written)

The mapping assumes three MongoDB Search indexes. Their definitions are in no repository yet; they
exist only on v1's running MongoDB. Write each one here as JSON, as `getSearchIndexes()` shows it,
so that the mapping and the indexes change together.

| File to write | Index | Collection | Fields the mapping searches |
|---|---|---|---|
| `regest_raw_search.json` | `regest_raw_search` | `RG_raw` | `header`, `subentries` |
| `annotation_label_search.json` | `annotation_label_search` | `annotations__<branch>` | `header_entities.type`, `header_entities.value`, `subentry_entities.type`, `subentry_entities.value` |
| `ontology_search.json` | `ontology_search` | `ontologies__<branch>` | `ontology_name`, `explanation`, `abox`, `tbox` |

What the mapping needs from them:

- Every field above has a multi analyzer with the name passed as `exact_analyzer` (MongoDBAPI
  passes `exact`). Phrases, fuzzy words, and bare words without `partial_words` search it.
- With `partial_words=True`, bare words search the field's own analyzer, so that analyzer decides
  what a partial word is. Today only `header` and `subentries` are searched this way.
