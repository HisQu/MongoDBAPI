from typing import Optional

from pydantic import BaseModel


class GenerationDependency(BaseModel):
    """Provenance for generated annotation and ontology documents."""

    ner_commit: Optional[str] = None
    opa_commit: Optional[str] = None
