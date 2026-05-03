import asyncio, sys
from config import config
from services.google_sheets import gsheets

async def peek():
    gsheets._ensure_connected()
    try:
        ws = gsheets.gc.open_by_key(config.sheet_id_packing).worksheet("Отчет по упаковке ")
        data = ws.get_all_values()
        for row in data[:3]:
            print(row)
    except Exception as e:
        print("ERROR:", str(e))

asyncio.run(peek())
