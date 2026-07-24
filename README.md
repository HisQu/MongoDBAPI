# MongoDBAPI

A comprehensive backend toolkit for managing users, semantic annotations, and ontologies for historical documents (Regests). This library provides an async-first data access layer for digital humanities applications working with medieval German historical sources.

## Table of content

<!-- toc -->

- [About this Repository](#about-this-repository)
- [Core Functionality](#core-functionality)
  * [Raw Regest Management](#raw-regest-management)
  * [Annotation Management](#annotation-management)
  * [Ontology Management](#ontology-management)
  * [User Management](#user-management)
  * [Additional Features](#additional-features)
- [Usage](#usage)
  * [Generation provenance](#generation-provenance)
  * [Runtime-scoped annotation and ontology collections](#runtime-scoped-annotation-and-ontology-collections)
- [Installing Instructions](#installing-instructions)
  * [Prerequisites](#prerequisites)
  * [Step by Step](#step-by-step)

<!-- tocstop -->

<br/>

## About this Repository

This repository is a component of the research data infrastructure "Historische Quellen" (abbreviated as 'HisQu'). It serves as a collaborative initiative aimed at fostering the systematic organization, analysis, and accessibility of historical sources.

For more detailed information about the goals, scope, and participating institutions, please visit the official website at [https://hisqu.de/](https://hisqu.de/).

This library provides a robust, async-first data access layer that allows researchers to manage rich, structured data (annotations and OWL-style ontologies) linked to a primary corpus of historical texts.

## Core Functionality

### Raw Regest Management
The [`RG_raw.py`](src/MongoDBAPI/RG_raw.py) module handles the primary historical document corpus:

- **Document Storage**: Store raw historical documents (Regests) with headers and subentries
- **Text Resolution**: Support for resolved versions with abbreviations expanded
- **Pagination**: Retrieve unannotated documents in paginated format for annotation workflows
- **CRUD Operations**: Complete create, read, update, delete operations for raw documents


### Annotation Management
The [`annotated.py`](src/MongoDBAPI/annotated.py) module manages semantic annotations:

- **Entity Annotation**: Store named entity annotations for headers and subentries
- **Version Control**: Support multiple annotation versions per document
- **Competency Questions**: Link research questions to annotations
- **Cross-referencing**: Link annotations to ontologies and annotators


### Ontology Management
The [`ontologies.py`](src/MongoDBAPI/ontologies.py) module handles OWL-style ontologies:

- **TBox/ABox Storage**: Store both terminological and assertional knowledge
- **Cross-linking**: Connect ontologies to specific historical documents
- **Creator Tracking**: Link ontologies to their creators
- **Bulk Operations**: Efficient retrieval and management of ontology collections


### User Management
The [`flask_mongo.py`](src/MongoDBAPI/flask_mongo.py) module provides authentication and user tracking:

- **User Registration**: Secure user creation with password validation
- **JWT Authentication**: Token-based authentication system
- **Activity Tracking**: Monitor user creations (annotations, ontologies)
- **Chat History**: Store conversation logs with AI assistants

### Additional Features

- **Thread Management** ([`thread_manager.py`](src/MongoDBAPI/thread_manager.py)): Conversation tracking for multi-turn interactions
- **Database Connectivity** ([`database_connector.py`](src/MongoDBAPI/database_connector.py)): Async MongoDB connection management with connection pooling
- **Data Conversion** ([`convert.py`](src/MongoDBAPI/convert.py)): Utilities for transforming JSON data formats
- **Feedback System** ([`feedback_system.py`](src/MongoDBAPI/feedback_system.py)): Cross-impact analysis for ontology changes

## Usage

This project is a library meant to be imported into other applications (like web servers or data processing scripts). All data access functions are asynchronous and must be awaited.

**Example Usage:**
```python
import asyncio
from MongoDBAPI.RG_raw import add_regest_raw, RegestRawCreate
from MongoDBAPI.annotated import add_annotated_regest, AnnotatedRegestCreate

async def main():
    # Add a raw historical document
    regest = RegestRawCreate(
        id="REG001",
        header="Historical document header",
        subentries=["Entry 1", "Entry 2"]
    )
    raw_id = await add_regest_raw(regest)
    
    # Add semantic annotations
    annotation = AnnotatedRegestCreate(
        version="1.0",
        regest_id="REG001",
        header_entities=[{"type": "Person", "value": "Johannes"}],
        subentry_entities=[]
    )
    annotation_id = await add_annotated_regest(annotation)

asyncio.run(main())
```

**Important Notes:**
- All modules follow a consistent async CRUD pattern
- Cross-collection validation ensures data integrity
- Environment variables control database connections and default collection names

### Generation provenance

`AnnotatedRegestCreate` and `OntologyCreate` accept an optional `dependency`
value. `GenerationDependency` preserves the exact source revisions used by
generation pipelines:

```python
annotation = AnnotatedRegestCreate(
    version="1.0",
    regest_id="REG001",
    dependency={
        "ner_commit": "<full-commit>",
        "gta_commit": "<full-commit>",
    },
)
```

The supported fields are `ner_commit`, `opa_commit`, `gta_commit`, and
`haiu_commit`. Missing fields remain `None`, which keeps existing database
documents compatible.

### Runtime-scoped annotation and ontology collections

The default annotation and ontology APIs remain valid and continue to use the
collection names configured when the modules are imported:

```python
await add_annotated_regest(annotation)
await add_ontology(ontology)
```

Applications that need runtime-selected storage, for example one physical
collection per branch, can use `MongoDBAPI.collection_scopes` without mutating
environment variables or module globals. Scoped collections are physically
separate MongoDB collections named `{base_collection}__{branch_slug}`.

```python
from MongoDBAPI import collection_scopes

scope = collection_scopes.build_annotation_ontology_scope(
    branch_slug="development_test",
    annotation_base_collection="annotations",
    ontology_base_collection="ontologies",
)
repo = collection_scopes.create_annotation_ontology_repository(scope)

await repo.ensure_indexes()

annotation_id = await repo.annotations.add_annotated_regest(annotation)
annotation = await repo.annotations.get_by_regest_id_and_version("REG001", "1.0")
annotations = await repo.annotations.get_by_regest_id("REG001")
await repo.annotations.update("REG001", "1.0", {"competency_questions": []})
await repo.annotations.delete_by_mongo_id(annotation_id)

ontology_id = await repo.ontologies.add_ontology(ontology)
ontology = await repo.ontologies.get_by_regest_id_and_version("REG001", "1.0")
ontologies = await repo.ontologies.get_by_regest_id("REG001")
await repo.ontologies.delete(ontology_id)
```

Branch slugs must start with a lowercase letter or number and may contain only
lowercase letters, numbers, hyphens, and underscores.

## Installing Instructions

### Prerequisites
- [Python](https://wiki.python.org/moin/BeginnersGuide/Download) 3.10 or higher
- A running MongoDB instance accessible from your machine

### Step by Step

1. **Clone the repository:**
   ```bash
   git clone https://github.com/HisQu/MongoDBAPI.git
   cd MongoDBAPI
   ```

2. **Create and activate a virtual environment:**
   ```bash
   # Create the virtual environment
   python -m venv venv
   # Activate it (on macOS/Linux)
   source venv/bin/activate
   # Or on Windows
   venv\Scripts\activate
   ```

3. **Install the package in development mode:**
   ```bash
   pip install -e .
   ```
   The `-e` flag installs the package in "editable" mode, perfect for development.

4. **Set up environment variables:**
   Create a `.env` file in the project root:
   ```env
   MONGO_URI=mongodb://localhost:27017
   MONGO_DB=UserData
   JWT_SECRET=your-secret-key-here
   ```

5. **Verify installation:**
   Run the test suite to ensure everything is working:
   ```bash
   python -m pytest src/tests/ -v
   ```
