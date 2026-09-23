import os
import json
import re

def convert_to_dict_schema(data):
    """
    Converts a list of entries into a dictionary, with each entry's 'id' as the key.
    This version preserves the full header and subentry content.
    """
    converted = {}
    for entry in data:
        regesta_id = entry.get("id")
        if not regesta_id:
            print(f"--> Skipping an entry in the current file because it has no 'id'.")
            continue

        # Create a new entry, but remove the 'id' field from the value part
        new_entry_value = entry.copy()
        del new_entry_value["id"]
        
        converted[regesta_id] = new_entry_value
        
    return converted


def reformat_json_output(json_string):
    """
    Applies regex substitutions to make the JSON string more compact and tidy.
    """
    # Compacts {"type": "value"} style objects to a single line
    formatted_json = re.sub(r'{\s*\n\s*\"type\"', '{"type"', json_string)
    formatted_json = re.sub(r',\s*\n\s*\"value\"', ', "value"', formatted_json)
    formatted_json = re.sub(r'"value":\s*(".*?)"\s*\n\s*\}', r'"value": \1"}', formatted_json)
    return formatted_json


def process_file(input_path, output_path):
    """
    Reads a single JSON file, converts it, and writes the result to a new file.
    """
    with open(input_path, "r", encoding="utf-8") as infile:
        data = json.load(infile)

    # Perform the main structural transformation
    transformed_data = convert_to_dict_schema(data)

    # Dump the transformed data to a string with standard indentation
    initial_json_string = json.dumps(transformed_data, ensure_ascii=False, indent=4)

    # Apply the custom reformatting
    final_json_string = reformat_json_output(initial_json_string)

    # Write the final, reformatted string to the output file
    with open(output_path, "w", encoding="utf-8") as outfile:
        outfile.write(final_json_string)


def batch_convert_in_current_directory():
    """
    Processes all JSON files in the current directory and saves them
    with an '_updated.json' suffix in the same directory.
    """
    # os.listdir('.') lists files in the current directory
    for filename in os.listdir('.'):
        # Condition 1: Must be a JSON file
        # Condition 2: Must NOT be an already updated file (prevents re-converting)
        if filename.endswith(".json") and not filename.endswith("_updated.json"):
            
            input_path = filename
            base_filename = filename.rsplit('.json', 1)[0]
            output_filename = f"{base_filename}_updated.json"

            try:
                process_file(input_path, output_filename)
                print(f"Converted: {filename}  ->  {output_filename}")
            except json.JSONDecodeError as e:
                print(f"Error decoding JSON in {filename}: {e}")
            except Exception as e:
                print(f"An unexpected error occurred with {filename}: {e}")


def query_to_mongodb(ast):
    stack = [(ast, False)]
    results = {}

    while stack:
        node, processed = stack.pop()
        node_id = id(node)

        if not processed:
            stack.append((node, True))

            for child in node.get("children", []):
                stack.append((child, False))

        else:
            node_type = node["type"]

            if node_type == "phrase":
                results[node_id] = {
                    "phrase": {
                        "query": node["value"],
                        "path": ["header", "subentries"]
                    }
                }

            elif node_type == "fuzzy":
                results[node_id] = {
                    "text": {
                        "query": node["value"],
                        "path": ["header", "subentries"],
                        "fuzzy": {
                            "maxEdits": node["distance"]
                        }
                    }
                }

            elif node_type == "and":
                results[node_id] = {
                    "compound": {
                        "must": [
                            results[id(child)]
                            for child in node["children"]
                        ]
                    }
                }

            elif node_type == "or":
                results[node_id] = {
                    "compound": {
                        "should": [
                            results[id(child)]
                            for child in node["children"]
                        ],
                        "minimumShouldMatch": 1
                    }
                }

    return results[id(ast)]

# --- Main execution block ---
if __name__ == "__main__":
    print("Starting conversion of JSON files in the current directory...")
    batch_convert_in_current_directory()
    print("\nConversion complete.")