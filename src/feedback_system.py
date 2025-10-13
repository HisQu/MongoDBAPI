from typing import Dict, Any, List

def check_tbox_impact(tbox_delta_info: Dict[str, Any], all_regest_data: Dict[str, Any], current_regest_id: str) -> List[str]:
    """
    Prüft, welche anderen Regesten potenziell von einer TBox-Änderung betroffen sind.

    Args:
        tbox_delta_info: Das Dictionary des TBox-Deltas, das hinzugefügt wird.
                         Erwartet einen Key wie 'affected_classes_properties' (Liste von Strings).
        all_regest_data: Die gesamten aktuellen Regesten-Daten.
        current_regest_id: Die ID des Regests, zu dem das Delta hinzugefügt wird (um Selbstprüfung zu vermeiden).

    Returns:
        Eine Liste von Regest-IDs, die potenziell überprüft werden müssen.
    """
    affected_ids = []
    changed_elements = tbox_delta_info.get("affected_classes_properties", []) # Extrahiere die geänderten Klassen/Properties

    if not changed_elements:
        print("Warnung: Kein 'affected_classes_properties' im TBox-Delta gefunden. Feedback nicht möglich.")
        return []

    print(f"Prüfe Auswirkungen von Änderungen an: {', '.join(changed_elements)}")

    for regest_id, regest_data in all_regest_data.items():
        if regest_id == current_regest_id:
            continue # Überspringe das aktuelle Regest

        spo_triples = regest_data.get("spo_triples", [])
        if not spo_triples:
            continue # Kein SPO, keine Überprüfung nötig

        is_potentially_affected = False
        for triple in spo_triples:
            # Einfache Prüfung: Ist eine Klasse aus dem Delta der Typ eines Subjekts/Objekts?
            # Oder ist eine Property aus dem Delta das Prädikat?
            # (Dies ist eine simple Heuristik, ggf. verfeinern!)
            subj = triple.get("subject")
            pred = triple.get("predicate")
            obj = triple.get("object")

            # Prüfe, ob der Typ eines Subjekts betroffen ist
            if pred == "rdf:type" and obj in changed_elements:
                 is_potentially_affected = True
                 break
            # Prüfe, ob der Typ eines Objekts betroffen ist (falls Objekt eine Instanz ist)
            # Hier bräuchte man ggf. Zugriff auf die Typdefinitionen oder muss Annahmen treffen
            # Bsp: if obj in changed_elements and some_logic_to_check_if_obj_is_instance: ...

            # Prüfe, ob das verwendete Prädikat betroffen ist
            if pred in changed_elements:
                is_potentially_affected = True
                break

            # Ggf. komplexere Prüfungen: Wenn eine Klasse geändert wurde,
            # prüfe, ob Subjekt oder Objekt Instanzen dieser Klasse sind
            # (Hierfür bräuchte man die rdf:type Tripel oder eine andere Typinformation)


        if is_potentially_affected:
            affected_ids.append(regest_id)
            print(f"  -> Regest {regest_id} könnte betroffen sein (verwendet: {pred} / Typ: {obj} falls pred='rdf:type').")


    return list(set(affected_ids)) # Dopplungen entfernen