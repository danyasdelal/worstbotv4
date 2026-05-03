import asyncio, sys
from config import config
from services.google_sheets import gsheets

async def check():
    gsheets._ensure_connected()
    if not gsheets.gc:
        print('Connection failed')
        sys.exit(1)
    
    ids = {
        'DDS': config.sheet_id_dds,
        'Logistics': config.sheet_id_logistics,
        'Loaders': config.sheet_id_loaders,
        'Schedule': config.sheet_id_schedule,
        'Packing': config.sheet_id_packing
    }
    
    all_ok = True
    for name, sheet_id in ids.items():
        try:
            sh = gsheets.gc.open_by_key(sheet_id)
            print(f'OK: {name}')
        except Exception as e:
            print(f'ERROR: {name} - {type(e).__name__}: {e}')
            all_ok = False
            
    if all_ok:
        print("\nSUCCESS")
    else:
        print("\nFAIL")

asyncio.run(check())
