import gspread
from google.oauth2.service_account import Credentials

SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets',
    'https://www.googleapis.com/auth/drive'
]

def load_scenario(table_url: str):
    try:
        credentials = Credentials.from_service_account_file('credentials.json', scopes=SCOPES)
        gc = gspread.authorize(credentials)
        sh = gc.open_by_url(table_url)
        worksheet = sh.worksheet("Сценарий")
        scenario_data = worksheet.get_all_records()
        return scenario_data
    except Exception as e:
        print(f"❌ Ошибка при загрузке таблицы: {e}")
        return None

# === НОВАЯ ФУНКЦИЯ ДЛЯ СОХРАНЕНИЯ ===
def save_answer(table_url: str, row_data: list):
    """
    Сохраняет ответ пользователя на лист 'Ответы'.
    row_data - это список значений для колонок, например: [Дата, ID, Имя, Станция, Ответ]
    """
    try:
        credentials = Credentials.from_service_account_file('credentials.json', scopes=SCOPES)
        gc = gspread.authorize(credentials)
        sh = gc.open_by_url(table_url)
        
        # Подключаемся к листу "Ответы"
        worksheet = sh.worksheet("Ответы")
        
        # Добавляем строку в самый низ таблицы
        worksheet.append_row(row_data)
        return True
    except Exception as e:
        print(f"❌ Ошибка при сохранении ответа: {e}")
        return False
