"""Follow the user's desktop language, defaulting to English.

English keys are the message ids. A language is one catalog below it, so
adding a language means adding one dict; untranslated keys fall back to
English. Language changes apply live: `set_language` plus `translate_status`
for status strings that were already rendered.
"""

from gi.repository import GLib

LANGUAGES = ("en", "ru")


def resolve_language(choice="system"):
    if choice in LANGUAGES:
        return choice
    if choice != "system":
        # An unknown explicit choice means English, not the desktop
        # language: only "system" follows the locale.
        return "en"
    for language in GLib.get_language_names():
        code = language.lower().split("_")[0].split("-")[0].split(".")[0]
        if code in LANGUAGES:
            return code
    return "en"


CATALOG = {
    "ru": {
        "Could not save credentials": "Не удалось сохранить доступ",
        "Check permissions": "Проверьте права доступа",
        "Sign in to Nocturne": "Войти в Nocturne",
        "Sign in again": "Нужно войти снова",
        "Check glucose access": "Проверьте доступ к глюкозе",
        "Invalid data": "Ошибка данных",
        "Sign-in declined": "Вход не подтверждён",
        "Code expired. Sign in again": "Код истёк. Войдите снова",
        "No readings": "Нет измерений",
        "Check system time": "Проверьте часы",
        "No recent readings": "Нет свежих данных",
        "No CGM value": "Нет значения CGM",
        "Just now": "Только что",
        "{} min ago": "{} мин назад",
        "{} min": "{} мин",
        "mg/dL": "мг/дл",
        "mmol/L": "ммоль/л",
        "No readings in this period": "За этот период нет замеров",
        "Connect Nocturne": "Подключить Nocturne",
        "Read-only access to glucose": "Только чтение данных о глюкозе",
        "Continue  →": "Продолжить  →",
        "Last reading at ": "Последний замер в ",
        "Connecting…": "Соединение…",
        "Set up your server": "Настройте подключение",
        "Hide widget": "Скрыть виджет",
        "Keep above windows": "Поверх окон",
        "Move to top right": "Вернуть в правый верхний угол",
        "Refresh now": "Обновить сейчас",
        "Open Nocturne": "Открыть Nocturne",
        "Settings…": "Настройки…",
        "Quit": "Завершить работу",
        "Show widget": "Показать виджет",
        "Unpin widget": "Открепить виджет",
        "Pin above windows": "Закрепить поверх окон",
        "Hide to panel": "Скрыть до нажатия на индикатор",
        "Double-click to connect Nocturne": "Двойной щелчок — подключить Nocturne",
        "Double-click to open Nocturne\nRight-click for options": "Двойной щелчок — открыть Nocturne\nПравая кнопка — меню",
        "Could not open browser": "Не открылся браузер",
        "No saved sign-in yet. Retrying…": "Нет сохранённого входа. Повторяем…",
        "Keyring locked": "Связка ключей закрыта",
        "Opening Nocturne…": "Открываю Nocturne…",
        "Sign-in failed": "Вход не выполнен",
        "Device code  ": "Код входа  ",
        "Offline": "Нет связи",
        "Approve in browser": "Подтвердить в браузере",
        "Connect Nocturne…": "Подключить Nocturne…",
        "Cancel": "Отмена",
        "Save": "Сохранить",
        "Server address": "Адрес сервера",
        "Display name (optional)": "Имя на карточке (необязательно)",
        "Language": "Язык",
        "Follow Ubuntu": "Как в Ubuntu",
        "Display units": "Единицы измерения",
        "Start when I sign in": "Запускать при входе в систему",
        "Forget current server on this computer": "Забыть текущий сервер на этом компьютере",
        "Use an HTTPS address without a path or token.": "Нужен HTTPS-адрес без пути и токена.",
        "Only glucose readings are requested. Tokens stay in the system keyring.": "Только чтение глюкозы. Токены хранятся в системной связке ключей.",
        "Could not update autostart.": "Не удалось изменить автозапуск.",
        "The lower limit must be below the upper limit.": "Нижняя граница должна быть меньше верхней.",
        "Low": "Низкий",
        "High": "Высокий",
        "Very low": "Очень низкий",
        "Below range": "Ниже диапазона",
        "In range": "В диапазоне",
        "Above range": "Выше диапазона",
        "Very high": "Очень высокий",
        "Unavailable": "Нет данных",
        "Chart period": "Период графика",
        "1 hour": "1 час",
        "2 hours": "2 часа",
        "3 hours": "3 часа",
        "6 hours": "6 часов",
        "Threshold source": "Источник границ",
        "Nocturne thresholds": "Границы Nocturne",
        "Personal target range": "Персональный диапазон",
        "Custom thresholds": "Свои границы",
        "Lower limit": "Нижняя граница",
        "Upper limit": "Верхняя граница",
        "Applied": "Применяются",
        "Thresholds": "Границы",
        "Synced": "Обновлено",
        "Not synced": "Не синхронизировано",
        "Using saved thresholds": "Используются сохранённые границы",
        "Could not load thresholds": "Не удалось загрузить границы",
        "In force": "Действуют",
    },
}

LANG = resolve_language()
RU = LANG == "ru"


def set_language(choice):
    global LANG, RU
    LANG = resolve_language(choice)
    RU = LANG == "ru"


def translate_status(status):
    # Status strings may already be localized when the user changes languages.
    for catalog in CATALOG.values():
        for source, translated in catalog.items():
            if status in (source, translated):
                return tr(source)
            if source == "Device code  ":
                for prefix in (source, translated):
                    if status.startswith(prefix):
                        return tr(source) + status[len(prefix) :]
    return status


def tr(message):
    return CATALOG.get(LANG, {}).get(message, message)
