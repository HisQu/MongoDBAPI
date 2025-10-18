from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any

# Verwendung von dataclasses zur Strukturierung und Typ-Hinting.
# Macht den Code lesbarer und weniger fehleranfällig.

@dataclass
class AnnotatedEntity:
    value: str
    text_part: str

@dataclass
class Delta:
    version: str
    changes_summary: str
    # Für TBoxDelta spezifisch:
    affected_classes_properties: Optional[List[str]] = None

@dataclass
class SPOTriple:
    subject: str
    predicate: str
    object: str

@dataclass
class RegestData:
    raw_text: Optional[str] = None
    annotated_entities: List[AnnotatedEntity] = field(default_factory=list)
    annotation_guideline_delta: Optional[Delta] = None
    ontology_tbox_delta: Optional[Delta] = None
    competency_questions: List[str] = field(default_factory=list)
    spo_triples: List[SPOTriple] = field(default_factory=list)

# Hinweis: Die data_manager.py und feedback_system.py verwenden aktuell
# Standard-Dictionaries. Um diese Modelle dort zu nutzen, müssten die
# Funktionen angepasst werden, um Instanzen dieser Klassen zu erwarten/erzeugen
# und ggf. Serialisierung/Deserialisierung von/zu JSON zu handhaben (z.B. mit dataclasses_json).
# Für dieses initiale Setup bleiben wir bei Dictionaries in data_manager.py
# zur einfacheren Handhabung mit der json-Bibliothek.