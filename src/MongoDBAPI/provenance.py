from typing import Optional

from pydantic import BaseModel


class GenerationDependency(BaseModel):
    """Provenance for generated annotation and ontology documents."""

    ner_commit: Optional[str] = None
    opa_commit: Optional[str] = None
    gta_commit: Optional[str] = None
    haiu_commit: Optional[str] = None
