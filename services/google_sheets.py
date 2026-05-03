import asyncio
import gspread
import logging
from datetime import datetime


class GoogleSheetsService:
    def __init__(self, credentials_path="credentials.json"):
        self._credentials_path = credentials_path
        self.gc = None  # Ленивая инициализация — не блокирует старт бота

    def _ensure_connected(self):
        """Подключается к Google Sheets при первом обращении (ленивая инициализация)."""
        if self.gc is None:
            try:
                self.gc = gspread.service_account(filename=self._credentials_path)
                logging.info("Google Sheets API initialized.")
            except Exception as e:
                logging.error(f"Failed to init GSpread: {e}")
                self.gc = None

    # ------------------------------------------------------------------ #
    #  Внутренние синхронные методы (запускаются через executor)           #
    # ------------------------------------------------------------------ #

    def _sync_append_row(self, sheet_id: str, list_name: str, row_data: list) -> bool:
        self._ensure_connected()
        if not self.gc:
            return False
        try:
            sh = self.gc.open_by_key(sheet_id)
            worksheet = sh.worksheet(list_name)
            col_a = worksheet.col_values(1)

            first_empty = 1
            for i in range(len(col_a) - 1, -1, -1):
                if col_a[i] and col_a[i].strip() != "":
                    first_empty = i + 2
                    break

            range_str = f"A{first_empty}:Z{first_empty}"
            worksheet.update(values=[row_data], range_name=range_str)
            logging.info(f"Sheets: append OK → {list_name} (sheet {sheet_id[:8]}...)")
            return True
        except Exception as e:
            logging.error(f"Robust append failed, falling back: {e}")
            try:
                if 'worksheet' in locals():
                    worksheet.append_row(row_data)
                    return True
                else:
                    logging.error("Worksheet not found.")
                    return False
            except Exception as e2:
                logging.error(f"Fallback append failed: {e2}")
                return False

    def _sync_update_dds_matrix(self, sheet_id, sheet_name, date_str, subcategory, amount) -> bool:
        self._ensure_connected()
        if not self.gc:
            return False
        try:
            ws = self.gc.open_by_key(sheet_id).worksheet(sheet_name)
            all_values = ws.get_all_values()

            target_strs = [date_str]
            try:
                if "." in date_str:
                    parts = date_str.split(".")
                    d = int(parts[0])
                    m = int(parts[1])
                    months = {
                        1: "янв", 2: "фев", 3: "мар", 4: "апр",
                        5: "ма", 6: "июн", 7: "июл", 8: "авг",
                        9: "сен", 10: "окт", 11: "ноя", 12: "дек"
                    }
                    if m in months:
                        target_strs.append(f"{d} {months[m]}")
            except Exception:
                pass

            target_col = -1
            for r_idx in range(min(15, len(all_values))):
                for c_idx, val in enumerate(all_values[r_idx]):
                    val_str = str(val).lower()
                    for t in target_strs:
                        if t.lower() in val_str:
                            target_col = c_idx + 1
                            break
                    if target_col != -1:
                        break
                if target_col != -1:
                    break

            target_row = -1
            subcat_clean = subcategory.lower().replace(" ", "").replace("·", "")
            for r_idx, row_data in enumerate(all_values):
                if len(row_data) > 0:
                    row_val = str(row_data[0]).lower().replace(" ", "").replace("·", "")
                    if row_val and (subcat_clean in row_val or row_val in subcat_clean):
                        target_row = r_idx + 1
                        break

            if target_col != -1 and target_row != -1:
                current = all_values[target_row - 1][target_col - 1]
                try:
                    cleaned = str(current).replace(" ", "").replace(",", ".")
                    cleaned = "".join(c for c in cleaned if c.isdigit() or c in ".,-")
                    current_val = float(cleaned) if cleaned else 0.0
                except Exception:
                    current_val = 0.0

                new_val = current_val + float(amount)
                ws.update_cell(target_row, target_col, new_val)
                logging.info(f"Updated DDS matrix: row={target_row}, col={target_col}, new_val={new_val}")
                return True
            else:
                logging.error(
                    f"DDS mapping not found: date={date_str}(col={target_col}), "
                    f"subcat={subcategory}(row={target_row})"
                )
                return False
        except Exception as e:
            logging.error(f"DDS matrix update failed: {e}")
            return False

    # ------------------------------------------------------------------ #
    #  Публичные async-методы                                              #
    # ------------------------------------------------------------------ #

    async def append_row(self, sheet_id: str, list_name: str, row_data: list) -> bool:
        """Асинхронная запись строки — не блокирует event loop."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, self._sync_append_row, sheet_id, list_name, row_data
        )

    async def update_dds_matrix(self, sheet_id, sheet_name, date_str, subcategory, amount) -> bool:
        """Асинхронное обновление матрицы ДДС — не блокирует event loop."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, self._sync_update_dds_matrix, sheet_id, sheet_name, date_str, subcategory, amount
        )

    def _sync_get_packing_catalog(self) -> dict:
        self._ensure_connected()
        if not self.gc:
            return {}
        try:
            from config import config
            ws = self.gc.open_by_key(config.sheet_id_packing).worksheet("Цена за единицу справочник")
            data = ws.get_all_values()
            
            catalog = {}
            current_client = None
            
            for row in data:
                if not any(row):
                    continue
                col0 = row[0].strip() if len(row) > 0 else ""
                col1 = row[1].strip() if len(row) > 1 else ""
                col2 = row[2].strip() if len(row) > 2 else ""

                if col0 == "Название":
                    continue

                if col0 and not col1 and not col2:
                    current_client = col0
                    catalog[current_client] = {}
                elif current_client and col0 and col2:
                    price_str = col2.replace(',', '.').replace(' ', '').strip()
                    try:
                        price = float(price_str)
                        catalog[current_client][col0] = price
                    except ValueError:
                        pass
            return catalog
        except Exception as e:
            logging.error(f"Failed to get packing catalog: {e}")
            return {}

    async def get_packing_catalog(self) -> dict:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_get_packing_catalog)

    @staticmethod
    def get_current_sheet_name() -> str:
        """Возвращает имя вкладки ДДС для текущего месяца (например 'ОДДС апрель')."""
        months_ru = {
            1: "январь", 2: "февраль", 3: "март", 4: "апрель",
            5: "май", 6: "июнь", 7: "июль", 8: "август",
            9: "сентябрь", 10: "октябрь", 11: "ноябрь", 12: "декабрь"
        }
        now = datetime.now()
        return f"ОДДС {months_ru[now.month]}"


# Экземпляр создаётся при импорте, но подключение к Google происходит лениво
# при первом реальном вызове append_row / update_dds_matrix
gsheets = GoogleSheetsService()
