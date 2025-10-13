import json
import os
from typing import Dict, Any, List, Optional, Tuple
from .feedback_system import check_tbox_impact # Importiere die Feedback-Funktion

DATA_FILE_PATH = os.path.join('data', 'regests_data.json') # Pfad zur JSON-Datei

def load_data(filepath: str = DATA_FILE_PATH) -> Dict[str, Any]:
    """Lädt die Regesten-Daten aus der JSON-Datei."""
    if not os.path.exists(filepath):
        return {} # Leeres Dict zurückgeben, wenn Datei nicht existiert
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        print(f"Warnung: Konnte Datei {filepath} nicht laden oder sie ist leer/korrupt.")
        return {}

def save_data(data: Dict[str, Any], filepath: str = DATA_FILE_PATH) -> None:
    """Speichert die Regesten-Daten in die JSON-Datei."""
    os.makedirs(os.path.dirname(filepath), exist_ok=True) # Erstelle Ordner, falls nicht vorhanden
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False) # indent für Lesbarkeit

def get_regest(regest_id: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Holt die Daten für eine spezifische Regest-ID."""
    return data.get(regest_id)

def add_regest_data(regest_id: str, data_to_add: Dict[str, Any], existing_data: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """
    Fügt Daten zu einem Regest hinzu oder aktualisiert bestehende Daten.
    Kann auch nur Teilaspekte hinzufügen.
    Gibt die aktualisierten Gesamtdaten und eine Liste potenziell betroffener Regest-IDs zurück.
    """
    potential_impact_ids = []

    # Initialisiere das Regest-Objekt, falls es neu ist
    if regest_id not in existing_data:
        existing_data[regest_id] = {
            "raw_text": None,
            "annotated_entities": [],
            "annotation_guideline_delta": None,
            "ontology_tbox_delta": None,
            "competency_questions": [],
            "spo_triples": []
        }

    # --- Feedback-Mechanismus-Integration ---
    # Prüfe, ob ein TBox-Delta hinzugefügt/geändert wird
    if "ontology_tbox_delta" in data_to_add and data_to_add["ontology_tbox_delta"]:
        tbox_delta_info = data_to_add["ontology_tbox_delta"]
        # Rufe die Feedback-Funktion auf, BEVOR die Daten zusammengeführt werden
        potential_impact_ids = check_tbox_impact(tbox_delta_info, existing_data, regest_id)

    # --- Daten zusammenführen/aktualisieren ---
    # Iteriere durch die hinzuzufügenden Daten und update das bestehende Objekt
    for key, value in data_to_add.items():
        if value is not None: # Nur aktualisieren, wenn neue Daten vorhanden sind
             # Spezielle Behandlung für Listen (Entities, CQs, Triples) - Anhängen statt überschreiben?
             # Hier wird aktuell überschrieben. Ggf. anpassen, falls Anhängen gewünscht ist.
             # Beispiel für Anhängen bei Listen (optional):
             # if isinstance(existing_data[regest_id].get(key), list) and isinstance(value, list):
             #    existing_data[regest_id][key].extend(v for v in value if v not in existing_data[regest_id][key]) # Dopplungen vermeiden
             # else:
             #    existing_data[regest_id][key] = value
            existing_data[regest_id][key] = value


    return existing_data, potential_impact_ids