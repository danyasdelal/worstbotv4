import json

with open('prices.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

catalog = {}
current_client = None

for row in data:
    if not any(row):
        continue
    
    col0 = row[0].strip() if len(row) > 0 else ""
    col1 = row[1].strip() if len(row) > 1 else ""
    col2 = row[2].strip() if len(row) > 2 else ""

    if col0 and not col1 and col0 != "Название" and not col0.isdigit():
        current_client = col0
        catalog[current_client] = {}
    elif current_client and col0 and col0 != "Название":
        price_str = col2.replace(',', '.').strip()
        try:
            price = float(price_str)
            catalog[current_client][col0] = price
        except ValueError:
            pass

print(json.dumps(catalog, indent=2, ensure_ascii=False))
