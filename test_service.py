import asyncio
from services.google_sheets import gsheets

async def main():
    print("Fetching catalog...")
    cat = await gsheets.get_packing_catalog()
    print("Catalog:", cat)

asyncio.run(main())
