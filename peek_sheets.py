import asyncio, sys, json
from config import config
from services.google_sheets import gsheets

async def peek():
    gsheets._ensure_connected()
    if not gsheets.gc:
        print('Connection failed')
        sys.exit(1)
    
    docs = {
        'ОПиУ_чистый': '1lvzdAHPjVD7gKo7vxUPNg3Z_qIwmid-UtDDZulJVmbU',
        'Прайс_Cities_финал': '1TOLz27D27iHu8O8Zpq3pKlQtVQcyQLwjaWkHYlisA4Q',
        'Логистика_v2': '1LnXuKgBR4_G2AnCgyzc_2Mfmzw7jKZMVOTR9I-QaPUs'
    }
    
    result = {}
    for name, doc_id in docs.items():
        try:
            sh = gsheets.gc.open_by_key(doc_id)
            result[name] = [ws.title for ws in sh.worksheets()]
        except Exception as e:
            result[name] = [f"ERROR: {str(e)}"]

    with open('sheets_info.json', 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

asyncio.run(peek())
