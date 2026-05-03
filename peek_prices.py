import asyncio, sys, json
from config import config
from services.google_sheets import gsheets

async def peek():
    gsheets._ensure_connected()
    if not gsheets.gc:
        print('Connection failed')
        sys.exit(1)
    
    try:
        sh = gsheets.gc.open_by_key(config.sheet_id_packing)
        ws = sh.worksheet("Цена за единицу справочник")
        data = ws.get_all_values()
        with open('prices.json', 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("ERROR:", str(e))

asyncio.run(peek())
