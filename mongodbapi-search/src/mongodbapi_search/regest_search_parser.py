def parse_regest_search_query(raw_query: str) -> dict:
    stripped_query = raw_query.strip()
    max_fuzzy_distance = 2

    # Datenstruktur initialisieren 
    or_dict = dict()
    or_dict["type"] = "or"
    or_dict["children"] = []

    and_dict = dict()
    and_dict["type"] = "and"
    and_dict["children"] = []

    or_dict["children"].append(and_dict)

    cur_pos = 0

    while cur_pos < len(stripped_query):
        if stripped_query[cur_pos] == '"': # Phrase oder Fuzzy
            new_pos = stripped_query[cur_pos+1:].find('"') + cur_pos + 1

            if new_pos == cur_pos:
                cur_pos = cur_pos + 1 # Nicht geschlossenes Anführungszeichen wird ignoriert
                continue

            #checken ob Fuzzy
            if new_pos<len(stripped_query)-1 and stripped_query[new_pos+1] == "~":
                i = new_pos + 2
                start = i
                while i < len(stripped_query) and stripped_query[i].isdigit():
                    i += 1
                if i > start:
                    distance = int(stripped_query[start:i])
                else:
                    distance = max_fuzzy_distance

                spilt_string = stripped_query[cur_pos+1:new_pos].split(" ")
                for word in spilt_string:
                    fuzzy_dict = dict()
                    fuzzy_dict["type"] = "fuzzy"
                    fuzzy_dict["value"] = word
                    fuzzy_dict["distance"] = distance if distance < max_fuzzy_distance else max_fuzzy_distance

                    or_dict["children"][-1]["children"].append(fuzzy_dict)

                cur_pos = new_pos + 2 + (i - start)
            else:
                #Einfügen
                phrase_dict = dict()
                phrase_dict["type"] = "phrase"
                phrase_dict["value"] = stripped_query[cur_pos+1:new_pos]

                or_dict["children"][-1]["children"].append(phrase_dict)

                cur_pos = new_pos + 1
        elif stripped_query[cur_pos:cur_pos+4].upper() == "AND ":
            cur_pos = cur_pos + 3
        elif stripped_query[cur_pos] == " ": # AND
            cur_pos = cur_pos + 1
        elif stripped_query[cur_pos:cur_pos+3].upper() == "OR ":
            and_dict = dict()
            and_dict["type"] = "and"
            and_dict["children"] = []

            or_dict["children"].append(and_dict)

            cur_pos = cur_pos + 2
        else: # einzelnes Wort oder Fuzzy

            next_fuzzy = stripped_query[cur_pos:].find("~")
            next_word = stripped_query[cur_pos:].find(" ")
            next_qoute = stripped_query[cur_pos:].find('"')

            valid_values = [x for x in [next_word, next_fuzzy, next_qoute] if x != -1]
            minimum = min(valid_values) if valid_values else -2

            if minimum == next_fuzzy:
                i = minimum + cur_pos + 1
                start = i
                while i < len(stripped_query) and stripped_query[i].isdigit():
                    i += 1
                if i > start:
                    distance = int(stripped_query[start:i])
                else:
                    distance = max_fuzzy_distance


                fuzzy_dict = dict()
                fuzzy_dict["type"] = "fuzzy"
                fuzzy_dict["value"] = stripped_query[cur_pos:minimum+cur_pos]
                fuzzy_dict["distance"] = distance if distance < max_fuzzy_distance else max_fuzzy_distance

                or_dict["children"][-1]["children"].append(fuzzy_dict)

                cur_pos = minimum + 1 + cur_pos + (i - start)
            elif minimum == next_qoute or minimum == next_word:
                text_dict = dict()
                text_dict["type"] = "text"
                text_dict["value"] = stripped_query[cur_pos:minimum+cur_pos]
                or_dict["children"][-1]["children"].append(text_dict)

                cur_pos = minimum + 1 + cur_pos
            else:
                text_dict = dict()
                text_dict["type"] = "text"
                text_dict["value"] = stripped_query[cur_pos:]

                or_dict["children"][-1]["children"].append(text_dict)

                cur_pos = len(stripped_query)

    # Unnötiges OR und ANDs entfernen

    or_dict["children"] = list((x for x in or_dict["children"] if len(x["children"]) != 0))

    new_children = []
    for x in or_dict["children"]:
        if len(x["children"]) == 1:
            new_children.append(x["children"][0])
        else:
            new_children.append(x)

    or_dict["children"] = new_children


    if len(or_dict["children"]) == 1:
        return or_dict["children"][0]

    if len(or_dict["children"]) == 0:
        #return nothing -> sollte eigentlich nicht passieren da eine leere search_syntax nicht mitgegeben wird
        return

    return or_dict