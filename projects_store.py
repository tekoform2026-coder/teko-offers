"""
Проекти: списък, нов, запис, дублиране, изтриване.

Проектите са в речник `store` (в app.py това е st.session_state["projects"]). С архив (Google Sheets,
use_archive) всяка промяна се записва и в таблицата „TEKO Проекти“, а refresh() зарежда общия списък.
Без архив (напр. в тестовете или без ключ в secrets) проектите се губят при презареждане.
Проект: id, name, client, date, created, modified, elements (таблицата с елементите), std_height_cm,
stock_layout (отметката „Редене според складовата наличност“), corrections (корекциите на бройките в таб 3:
{код: [коригиран брой, изчислен брой при корекцията]}; 26.11.2026), takt (тактовото редене: {"count", "tol",
"use", "pins"}; 01.12.2026 - в архива колона „Тактове“, JSON), wood („🪵 Без малки панели“: {"avoid", "max_cm",
"rod_kn", "rods", "skip"}; 14.12.2026 - колона „Без малки панели“, JSON), panels (ръчната корекция на панелите в раздел 2:
{ключ на елемента: [{"face", "r", "h", "i", "total", "widths"}]}; 22.12.2026 - колона „Ръчни панели“, JSON).

Складовата наличност (таб 6) е обща за всички проекти: load_stock() / save_stock(), в архива - лист „Наличност“;
при всеки запис предишната наличност се добавя в лист „Наличност - история“ (резервно копие).
Единичните цени (за „Кол. сметка“ в Excel) са общи: load_prices() / save_prices(), в архива - лист „Цени“.

Чертежите на проекта (потребителят, 30.11.2026): project["drawings"] = {име на чертежа: {file_id, file_name, type,
size, uploaded, notes, places}}; в архива - лист „Чертежи“ (един ред = чертеж), самият файл - в Google Drive на
потребителя, папка „TEKO Чертежи“, през негов Apps Script (AppsScriptDrive, use_drive). Без скрипт - само в сесията.
Местата в 3D плана (30.11.2026): project["floor"] = {име на чертежа: {id на броя: {x, y, rot, mir}}} - само
нагласените (преместени с мишката, след промяна от плана); в архива - лист „3D план“ (един ред = чертеж).
Мащабът на фона (02.12.2026): project["floor_bg"] = {име на чертежа: ширината на листа в см на етажа} - само
нагласеният на ръка (➖ / ➕, полето 1:N, „Мащаб по кота“); в лист „3D план“, колона „Ширина на фона (см)“.
"""
import base64
import json
import math
import urllib.request
import uuid
from datetime import date, datetime

import pandas as pd

COPY_SUFFIX = " (копие)"

# Колоните на таблицата с елементите, които се пазят в архива (като TABLE_COLUMNS в app.py).
# Дебелините на рамената и чертежът са накрая, за да се четат правилно и редовете, записани преди тях.
# drawing - от кой чертеж е елементът (името на файла, разчетен с Gemini; 18.11.2026); празно - без чертеж
# group / group_pos - обединен елемент: името и мястото на частта в 3D плана (JSON; 27.11.2026)
ELEMENT_COLUMNS = ["type", "name", "count", "thickness_cm", "l1_cm", "l2_cm", "l3_cm", "height_cm",
                   "closed_end_1", "closed_end_2", "closed_end_3",
                   "thickness1_cm", "thickness2_cm", "thickness3_cm", "drawing", "group", "group_pos"]

_archive = None
_drive = None


def use_archive(archive):
    """Задава архива (GoogleSheetsArchive) за всички следващи промени; None - без архив."""
    global _archive
    _archive = archive


def has_archive():
    return _archive is not None


def use_drive(drive):
    """Задава мястото за файловете на чертежите (AppsScriptDrive); None - файловете само в сесията."""
    global _drive
    _drive = drive


def has_drive():
    """Файловете на чертежите се пазят - има и архив (лист „Чертежи“), и Drive."""
    return _drive is not None and _archive is not None


def refresh(store):
    """Зарежда общия списък от архива (без изтритите); без архив - нищо не прави."""
    if _archive is None:
        return
    fresh = _archive.load()
    store.clear()
    store.update(fresh)


def _now(now):
    return now or datetime.now()


def new_project(store, name, client="", project_date=None, std_height_cm=270, elements=None, now=None,
                stock_layout=False, corrections=None, drawings=None, floor=None, takt=None, floor_bg=None,
                wood=None, panels=None):
    """Създава празен проект и връща неговото id."""
    stamp = _now(now)
    pid = uuid.uuid4().hex
    store[pid] = {
        "id": pid,
        "name": name.strip() or "Нов проект",
        "client": client.strip(),
        "date": project_date or stamp.date(),
        "created": stamp,
        "modified": stamp,
        "elements": None if elements is None else elements.copy(),
        "std_height_cm": std_height_cm,
        "stock_layout": bool(stock_layout),
        "corrections": dict(corrections or {}),
        "takt": dict(takt or {}),
        "wood": dict(wood or {}),
        "panels": dict(panels or {}),
        "drawings": {name: dict(info) for name, info in (drawings or {}).items()},
        "floor": {name: dict(places) for name, places in (floor or {}).items()},
        "floor_bg": dict(floor_bg or {}),
    }
    if _archive is not None:
        _archive.write_project(store[pid], with_elements=True)
        if store[pid]["drawings"]:
            _archive.write_drawings(pid, drawing_rows(store[pid]["drawings"]))
        if store[pid]["floor"] or store[pid]["floor_bg"]:
            _archive.write_floor(pid, floor_rows(store[pid]["floor"], stamp, store[pid]["floor_bg"]))
    return pid


def list_projects(store):
    """Проектите, последно променените най-отгоре."""
    return sorted(store.values(), key=lambda p: p["modified"], reverse=True)


def get_project(store, pid):
    return store.get(pid)


def save_project(store, pid, elements=None, std_height_cm=None, now=None, stock_layout=None, corrections=None,
                 takt=None, wood=None, panels=None):
    """
    Записва таблицата, височината, редене по склада, корекциите на бройките (таб 3) и тактовото редене в проекта;
    „Последна промяна“ се мени само ако има промяна.
    """
    project = store[pid]
    changed = elements_changed = False
    if elements is not None:
        old = project["elements"]
        if old is None or element_rows(elements) != element_rows(old):
            project["elements"] = elements.copy()
            changed = elements_changed = True
    if std_height_cm is not None and std_height_cm != project["std_height_cm"]:
        project["std_height_cm"] = std_height_cm
        changed = True
    if stock_layout is not None and bool(stock_layout) != project.get("stock_layout", False):
        project["stock_layout"] = bool(stock_layout)
        changed = True
    if corrections is not None and dict(corrections) != project.get("corrections", {}):
        project["corrections"] = dict(corrections)
        changed = True
    if takt is not None and dict(takt) != project.get("takt", {}):
        project["takt"] = dict(takt)
        changed = True
    if wood is not None and dict(wood) != project.get("wood", {}):
        project["wood"] = dict(wood)
        changed = True
    if panels is not None and dict(panels) != project.get("panels", {}):
        project["panels"] = dict(panels)
        changed = True
    if changed:
        project["modified"] = _now(now)
        if _archive is not None:
            _archive.write_project(project, with_elements=elements_changed)
    return changed


def rename_project(store, pid, name, client, project_date, now=None):
    """Сменя името, клиента и датата на проекта; „Последна промяна“ се мени само ако има промяна."""
    project = store[pid]
    name = name.strip() or project["name"]
    client = client.strip()
    project_date = project_date or project["date"]
    if (name, client, project_date) == (project["name"], project["client"], project["date"]):
        return False
    project.update(name=name, client=client, date=project_date, modified=_now(now))
    if _archive is not None:
        _archive.write_project(project, with_elements=False)
    return True


def duplicate_project(store, pid, now=None):
    """Копие на проекта с „(копие)“ в името; таблицата е отделна, не обща с оригинала. Чертежите сочат към
    същите файлове в Drive (без копие)."""
    src = store[pid]
    return new_project(store, src["name"] + COPY_SUFFIX, src["client"], src["date"],
                       src["std_height_cm"], src["elements"], now=now,
                       stock_layout=src.get("stock_layout", False), corrections=src.get("corrections"),
                       drawings=src.get("drawings"), floor=src.get("floor"), takt=src.get("takt"),
                       floor_bg=src.get("floor_bg"), wood=src.get("wood"), panels=src.get("panels"))


def delete_project(store, pid):
    """Изтриване с кошче: в архива проектът се отбелязва „Изтрит“ и остава в таблицата; редовете му в лист
    „Чертежи“ се махат, а файловете на чертежите отиват в кошчето на Drive, ако друг проект не ги ползва
    (потребителят, 08.12.2026 - преди оставаха в Drive завинаги)."""
    project = store.pop(pid, None)
    if project is not None and _archive is not None:
        _archive.mark_deleted(pid)
        drawings = project.get("drawings") or {}
        if drawings:
            _archive.write_drawings(pid, [])
            for info in drawings.values():
                _trash_if_unused(info.get("file_id"))


# ==========================================
# Чертежите на проекта (30.11.2026)
# ==========================================
DRIVE_MAX_MB = 35   # през Apps Script файлът отива като base64 в JSON (до ~50 MB заявка)


def save_drawing(store, pid, name, file_name, file_type, data, notes=None, places=None, now=None):
    """
    Качва файла на чертежа в Drive и го записва в проекта (лист „Чертежи“); стар файл със същото име на чертеж
    отива в кошчето на Drive, ако друг проект не го ползва. Без Drive или над DRIVE_MAX_MB - нищо (False).
    """
    if not has_drive() or len(data) > DRIVE_MAX_MB * 1024 * 1024:
        return False
    project = store[pid]
    file_id = _drive.upload(file_name, file_type, data)
    drawings = project.setdefault("drawings", {})
    old = drawings.get(name)
    drawings[name] = {"file_id": file_id, "file_name": file_name, "type": file_type, "size": len(data),
                      "uploaded": _now(now), "notes": list(notes or []), "places": places}
    _archive.write_drawings(pid, drawing_rows(drawings))
    if old:
        _trash_if_unused(old["file_id"])
    return True


def rename_drawing(store, pid, old_name, new_name, now=None):
    """Чертежът сменя името си и в листовете „Чертежи“ и „3D план“ (файлът в Drive остава)."""
    project = store[pid]
    drawings = project.setdefault("drawings", {})
    if old_name in drawings and new_name not in drawings:
        drawings[new_name] = drawings.pop(old_name)
        if _archive is not None:
            _archive.write_drawings(pid, drawing_rows(drawings))
    floor, floor_bg = project.setdefault("floor", {}), project.setdefault("floor_bg", {})
    moved = False
    for saved in (floor, floor_bg):
        if old_name in saved and new_name not in saved:
            saved[new_name] = saved.pop(old_name)
            moved = True
    if moved and _archive is not None:
        _archive.write_floor(pid, floor_rows(floor, _now(now), floor_bg))


def remove_drawing(store, pid, name, now=None):
    """
    Изтрит чертеж (и ръчна таблица - name ""): редовете в „Чертежи“ и „3D план“ се махат, файлът - в кошчето на
    Drive, ако друг проект не го ползва.
    """
    project = store[pid]
    had_places = project.setdefault("floor", {}).pop(name, None) is not None
    had_scale = project.setdefault("floor_bg", {}).pop(name, None) is not None
    if (had_places or had_scale) and _archive is not None:
        _archive.write_floor(pid, floor_rows(project["floor"], _now(now), project["floor_bg"]))
    info = project.setdefault("drawings", {}).pop(name, None)
    if info is None or _archive is None:
        return
    _archive.write_drawings(pid, drawing_rows(project["drawings"]))
    _trash_if_unused(info["file_id"])


def save_floor_positions(store, pid, drawing, positions, now=None):
    """
    Местата в 3D плана на един чертеж ({id на броя: {x, y, rot, mir}}; празно - няма нагласени) - в проекта и в
    лист „3D план“, само при промяна. False - твърде много за една клетка (пазят се само в сесията).
    """
    project = store[pid]
    floor = project.setdefault("floor", {})
    clean = {key: _floor_pos(pos) for key, pos in positions.items()}
    if clean == floor.get(drawing, {}):
        return True
    text = _floor_cell(clean)
    if clean and not text:
        return False
    if clean:
        floor[drawing] = clean
    else:
        floor.pop(drawing, None)
    if _archive is not None:
        _archive.write_floor_drawing(pid, drawing, text, _now(now), _bg_cell(project, drawing))
    return True


def save_floor_scale(store, pid, drawing, width_cm, now=None):
    """
    Мащабът на фона в 3D плана (потребителят, 02.12.2026): ширината на листа в см на етажа; None - определеният при
    зареждането (↺). В проекта и в лист „3D план“ (редът на чертежа, с местата), само при промяна.
    """
    project = store[pid]
    floor_bg = project.setdefault("floor_bg", {})
    width_cm = round(float(width_cm), 1) if width_cm else None
    if floor_bg.get(drawing) == width_cm:
        return
    if width_cm:
        floor_bg[drawing] = width_cm
    else:
        floor_bg.pop(drawing, None)
    if _archive is not None:
        text = _floor_cell(project.setdefault("floor", {}).get(drawing, {}))
        _archive.write_floor_drawing(pid, drawing, text, _now(now), _bg_cell(project, drawing))


def _bg_cell(project, drawing):
    width = (project.get("floor_bg") or {}).get(drawing)
    return width if width else ""


def _bg_from_cell(value):
    try:
        width = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return width if width > 0 else None


def _floor_pos(pos):
    return {"x": round(float(pos.get("x", 0) or 0), 1), "y": round(float(pos.get("y", 0) or 0), 1),
            "rot": round(float(pos.get("rot", 0) or 0), 1), "mir": bool(pos.get("mir"))}


def _floor_cell(places):
    """Местата -> JSON {id: [x, y, rot, mir]}; над CELL_MAX знака - "" (не се събира в клетка)."""
    if not places:
        return ""
    text = json.dumps({key: [p["x"], p["y"], p["rot"], int(p["mir"])] for key, p in places.items()},
                      ensure_ascii=False, separators=(",", ":"))
    return text if len(text) <= CELL_MAX else ""


def _floor_from_cell(value):
    data = _parse_json(value, {})
    places = {}
    if isinstance(data, dict):
        for key, item in data.items():
            try:
                x, y, rot, mir = item
                places[str(key)] = _floor_pos({"x": x, "y": y, "rot": rot, "mir": mir})
            except (TypeError, ValueError):
                continue
    return places


def floor_rows(floor, stamp, floor_bg=None):
    """Местата и мащабът на фона на проекта -> редове за лист „3D план“ (без project_id и Ред №)."""
    floor_bg = floor_bg or {}
    rows = []
    for name in dict.fromkeys([*floor, *floor_bg]):
        text = _floor_cell(floor.get(name, {}))
        if text or floor_bg.get(name):
            rows.append([name, text, stamp.isoformat(timespec="seconds"), floor_bg.get(name) or ""])
    return rows


def load_drawing_file(info):
    """Файлът на чертежа от Drive: {name, type, data}; None - няма Drive или файлът липсва."""
    if _drive is None or not info.get("file_id"):
        return None
    return _drive.download(info["file_id"])


def _trash_if_unused(file_id):
    """В кошчето на Drive - само ако никой проект (и изтритите - може да се върнат) не го ползва."""
    if _drive is not None and file_id and not _archive.drawing_file_used(file_id):
        try:
            _drive.trash(file_id)
        except Exception:  # noqa: BLE001 - остава в Drive, не пречи
            pass


def load_stock():
    """Складовата наличност от архива: (таблица Елемент / Мярка / Остава, последна промяна); без архив
    или празен лист - (None, None)."""
    if _archive is None:
        return None, None
    return _archive.load_stock()


def save_stock(stock_df, now=None):
    """Записва складовата наличност в архива (целия лист наново); връща времето на записа."""
    stamp = _now(now)
    if _archive is not None:
        _archive.write_stock(stock_rows(stock_df), stamp)
    return stamp


def load_stock_map():
    """Запомненото съпоставяне {име във файла: артикул в склада (или „— пропусни —“)}; без архив - {}."""
    if _archive is None:
        return {}
    return _archive.load_stock_map()


def save_stock_map(mapping, now=None):
    """Записва съпоставянето в архива (лист „Наличност - съпоставяне“); връща времето на записа."""
    stamp = _now(now)
    if _archive is not None:
        _archive.write_stock_map(mapping, stamp)
    return stamp


def load_prices():
    """Единичните цени от архива: (таблица Елемент / Ед. цена, последна промяна); без архив или празен лист -
    (None, None)."""
    if _archive is None:
        return None, None
    return _archive.load_prices()


def save_prices(prices_df, now=None):
    """Записва единичните цени в архива (целия лист наново); връща времето на записа."""
    stamp = _now(now)
    if _archive is not None:
        rows = [[_cell(rec.get(col)) for col in PRICE_COLUMNS] for rec in prices_df.to_dict("records")]
        _archive.write_prices([r for r in rows if str(r[0]).strip()], stamp)
    return stamp


def project_rows(store):
    """Редове за таблицата на страницата „Проекти“ (като в другата програма)."""
    return [{"id": p["id"], "Име": p["name"], "Клиент": p["client"],
             "Дата": pd.Timestamp(p["date"]).strftime("%Y-%m-%d"),
             "Последна промяна": p["modified"].strftime("%d.%m.%Y г.")}
            for p in list_projects(store)]


# ==========================================
# Стойности за архива
# ==========================================
def _cell(value):
    """Стойност от таблицата с елементите -> клетка: празно, число, отметка (bool) или текст."""
    if value is None or (isinstance(value, float) and math.isnan(value)) or value is pd.NA:
        return ""
    if isinstance(value, (bool,)) or type(value).__name__ == "bool_":
        return bool(value)
    if isinstance(value, (int, float)) or hasattr(value, "item"):
        number = float(value)
        if math.isnan(number):
            return ""
        return int(number) if number == int(number) else number
    return str(value)


def element_rows(elements):
    """Таблицата с елементите -> редове от клетки (само ELEMENT_COLUMNS); служи и за сравнение."""
    if elements is None:
        return []
    return [[_cell(rec.get(col)) for col in ELEMENT_COLUMNS] for rec in elements.to_dict("records")]


def stock_rows(stock_df):
    """Таблицата с наличността -> редове [Елемент, Мярка, Остава]; празните редове (без име) се пропускат."""
    rows = []
    for rec in stock_df.to_dict("records"):
        row = [_cell(rec.get(col)) for col in STOCK_COLUMNS]
        if str(row[0]).strip():
            rows.append(row)
    return rows


def _elements_from_rows(rows):
    """Редове от архива -> таблица с елементите; празните клетки са празни (None)."""
    if not rows:
        return None
    records = [{col: (None if value == "" else value) for col, value in zip(ELEMENT_COLUMNS, row)}
               for row in rows]
    return pd.DataFrame(records, columns=ELEMENT_COLUMNS)


CELL_MAX = 49000   # клетка в Google Sheets - до 50 000 знака


def _json_cell(value):
    """JSON в клетка; по-дълъг от CELL_MAX - празно (забележките - колкото се съберат)."""
    if not value:
        return ""
    if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
        while value and len(json.dumps(value, ensure_ascii=False)) > CELL_MAX:
            value = value[:-1]
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return text if len(text) <= CELL_MAX else ""


def _parse_json(value, default):
    try:
        return json.loads(value) if str(value).strip() else default
    except (TypeError, ValueError):
        return default


def drawing_rows(drawings):
    """Чертежите на проекта -> редове за лист „Чертежи“ (без project_id и Ред №)."""
    return [[name, info["file_id"], info["file_name"], info["type"], info["size"],
             info["uploaded"].isoformat(timespec="seconds") if info.get("uploaded") else "",
             _json_cell(info.get("notes")),
             _json_cell(info.get("places"))]
            for name, info in drawings.items()]


def _drawings_from_rows(rows):
    drawings = {}
    for name, file_id, file_name, file_type, size, uploaded, notes, places in rows:
        if not str(name).strip() or not str(file_id).strip():
            continue
        drawings[str(name)] = {"file_id": str(file_id), "file_name": str(file_name), "type": str(file_type),
                               "size": int(size) if size != "" else 0,
                               "uploaded": _parse_datetime(uploaded) if uploaded != "" else None,
                               "notes": _parse_json(notes, []), "places": _parse_json(places, None)}
    return drawings


def _parse_corrections(value):
    """Колоната „Корекции“ (JSON): {код: [брой, изчислен]}; празна или повредена - без корекции."""
    try:
        data = json.loads(value) if str(value).strip() else {}
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    result = {}
    for code, pair in data.items():
        try:
            qty, calc = pair
            result[str(code)] = [int(qty), int(calc)]
        except (TypeError, ValueError):
            continue
    return result


def _parse_takt(value):
    """Колоната „Тактове“ (JSON): {"count", "tol", "use", "pins": {id: такт}}; празна или повредена - {}."""
    try:
        data = json.loads(value) if str(value).strip() else {}
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _parse_date(value):
    if isinstance(value, (int, float)):   # дата като число на Google (дни от 30.12.1899)
        return (pd.Timestamp("1899-12-30") + pd.Timedelta(days=value)).date()
    return date.fromisoformat(str(value)[:10])


def _parse_datetime(value):
    if isinstance(value, (int, float)):
        return (pd.Timestamp("1899-12-30") + pd.Timedelta(days=value)).to_pydatetime()
    return datetime.fromisoformat(str(value))


# ==========================================
# Архив в Google Sheets
# ==========================================
PROJECTS_SHEET = "Проекти"
ELEMENTS_SHEET = "Елементи"
PROJECT_HEADER = ["id", "Име", "Клиент", "Дата", "Създаден", "Последна промяна",
                  "Стандартна височина", "Изтрит", "Редене по склада", "Корекции", "Тактове",
                  "Без малки панели", "Неогледално по склада", "Ръчни панели"]
# „Неогледално по склада“ - не се ползва (отметката е махната, 27.12.2026); колоната остава празна, за да не се
# разместят „Ръчни панели“ в съществуващия лист (колоните се четат по място)
ELEMENT_HEADER = ["project_id", "Ред №"] + ELEMENT_COLUMNS
DELETED_MARK = "да"
STOCK_LAYOUT_MARK = "да"   # „Редене по склада“ - отметката е включена
STOCK_SHEET = "Наличност"
STOCK_COLUMNS = ["Елемент", "Мярка", "Остава"]
# „Последна промяна“ е само на първия ред с данни
STOCK_HEADER = ["Ред №"] + STOCK_COLUMNS + ["Последна промяна"]
# Резервно копие (потребителят, 20.11.2026): предишната наличност при всеки запис, с времето на замяната
STOCK_HISTORY_SHEET = "Наличност - история"
STOCK_HISTORY_HEADER = ["Заменена на"] + STOCK_HEADER
# Единичните цени (потребителят, 20.11.2026) - от „💶 Цени от Excel“ в таб 3, не в кода
PRICES_SHEET = "Цени"
PRICE_COLUMNS = ["Елемент", "Ед. цена"]
PRICES_HEADER = ["Ред №"] + PRICE_COLUMNS + ["Последна промяна"]
# Съпоставянето на имената от файловете с наличност (потребителят, 29.12.2026) - запомня се за следващия файл
STOCK_MAP_SHEET = "Наличност - съпоставяне"
STOCK_MAP_HEADER = ["Име във файла", "Артикул в склада", "Последна промяна"]
# Чертежите на проектите (потребителят, 30.11.2026) - файлът е в Drive, тук - ID-то му, забележките на AI и местата
DRAWINGS_SHEET = "Чертежи"
DRAWINGS_HEADER = ["project_id", "Ред №", "Чертеж", "Файл в Drive", "Име на файла", "Тип", "Размер (байта)",
                   "Качен", "Забележки", "Места"]
# Местата в 3D плана (потребителят, 30.11.2026) - един ред = чертеж на проект ("" - въведените ръчно)
FLOOR_SHEET = "3D план"
FLOOR_HEADER = ["project_id", "Ред №", "Чертеж", "Места", "Последна промяна", "Ширина на фона (см)"]


class GoogleSheetsArchive:
    """
    Таблица „TEKO Проекти“ с осем листа: „Проекти“ (един ред = проект), „Елементи“
    (един ред = елемент, с project_id), „Наличност“ (складовата наличност, обща за всички проекти),
    „Наличност - история“ (предишните наличности - резервно копие при всеки запис), „Цени“ (единичните цени
    за „Кол. сметка“ в Excel), „Наличност - съпоставяне“ (имената от файловете с наличност -> артикулите), „Чертежи“ (един ред = чертеж на проект, файлът - в Drive) и „3D план“ (местата
    на елементите, един ред = чертеж на проект).
    Листовете и заглавията се създават при първото пускане.
    spreadsheet е gspread.Spreadsheet (или същият интерфейс в тестовете).
    """

    def __init__(self, spreadsheet):
        self.projects = self._sheet(spreadsheet, PROJECTS_SHEET, PROJECT_HEADER)
        self.elements = self._sheet(spreadsheet, ELEMENTS_SHEET, ELEMENT_HEADER)
        self.stock = self._sheet(spreadsheet, STOCK_SHEET, STOCK_HEADER)
        self.stock_history = self._sheet(spreadsheet, STOCK_HISTORY_SHEET, STOCK_HISTORY_HEADER)
        self.prices = self._sheet(spreadsheet, PRICES_SHEET, PRICES_HEADER)
        self.stock_map = self._sheet(spreadsheet, STOCK_MAP_SHEET, STOCK_MAP_HEADER)
        self.drawings = self._sheet(spreadsheet, DRAWINGS_SHEET, DRAWINGS_HEADER)
        self.floor = self._sheet(spreadsheet, FLOOR_SHEET, FLOOR_HEADER)

    @staticmethod
    def _sheet(spreadsheet, title, header):
        titles = [ws.title for ws in spreadsheet.worksheets()]
        if title in titles:
            ws = spreadsheet.worksheet(title)
        else:
            ws = spreadsheet.add_worksheet(title=title, rows=100, cols=len(header))
        # нова колона в заглавието (напр. „Редене по склада“ в стария лист „Проекти“) - листът се разширява
        if getattr(ws, "col_count", len(header)) < len(header):
            ws.add_cols(len(header) - ws.col_count)
        if ws.row_values(1)[:len(header)] != header:
            ws.update(values=[header], range_name="A1", value_input_option="RAW")
        return ws

    @staticmethod
    def _values(ws):
        return ws.get_all_values(value_render_option="UNFORMATTED_VALUE")[1:]

    def load(self):
        """Всички проекти без изтритите: {id: проект}."""
        by_project = {}
        for row in self._values(self.elements):
            row = list(row) + [""] * (len(ELEMENT_HEADER) - len(row))
            by_project.setdefault(row[0], []).append(row)
        drawings_by_project = {}
        for row in self._values(self.drawings):
            row = list(row) + [""] * (len(DRAWINGS_HEADER) - len(row))
            drawings_by_project.setdefault(row[0], []).append(row)
        floor_by_project, floor_bg_by_project = {}, {}
        for row in self._values(self.floor):
            row = list(row) + [""] * (len(FLOOR_HEADER) - len(row))
            places = _floor_from_cell(row[3])
            if places:
                floor_by_project.setdefault(row[0], {})[str(row[2])] = places
            width = _bg_from_cell(row[5])
            if width:
                floor_bg_by_project.setdefault(row[0], {})[str(row[2])] = width
        store = {}
        for row in self._values(self.projects):
            row = list(row) + [""] * (len(PROJECT_HEADER) - len(row))
            pid, name, client, day, created, modified, height, deleted, by_stock, corrections, takt, wood, _no_mirror, panels = \
                row[:len(PROJECT_HEADER)]
            if not pid or str(deleted).strip().lower() == DELETED_MARK:
                continue
            rows = sorted(by_project.get(pid, []), key=lambda r: r[1])
            store[pid] = {
                "id": pid, "name": str(name), "client": str(client),
                "date": _parse_date(day), "created": _parse_datetime(created),
                "modified": _parse_datetime(modified),
                "elements": _elements_from_rows([r[2:] for r in rows]),
                "std_height_cm": int(height) if height != "" else 270,
                "stock_layout": str(by_stock).strip().lower() == STOCK_LAYOUT_MARK,
                "corrections": _parse_corrections(corrections),
                "takt": _parse_takt(takt),
                "wood": _parse_takt(wood),
                "panels": _parse_takt(panels),
                "drawings": _drawings_from_rows(
                    [r[2:len(DRAWINGS_HEADER)] for r in sorted(drawings_by_project.get(pid, []), key=lambda r: r[1])]),
                "floor": floor_by_project.get(pid, {}),
                "floor_bg": floor_bg_by_project.get(pid, {}),
            }
        return store

    def _project_row_number(self, pid):
        ids = self.projects.col_values(1)
        return ids.index(pid) + 1 if pid in ids else None

    def write_project(self, project, with_elements=True):
        """Записва реда на проекта (нов или съществуващ) и при нужда - елементите му наново."""
        values = [project["id"], project["name"], project["client"],
                  pd.Timestamp(project["date"]).strftime("%Y-%m-%d"),
                  project["created"].isoformat(timespec="seconds"),
                  project["modified"].isoformat(timespec="seconds"),
                  project["std_height_cm"], "", STOCK_LAYOUT_MARK if project.get("stock_layout") else "",
                  json.dumps(project["corrections"], ensure_ascii=False) if project.get("corrections") else "",
                  json.dumps(project["takt"], ensure_ascii=False) if project.get("takt") else "",
                  json.dumps(project["wood"], ensure_ascii=False) if project.get("wood") else "",
                  "",   # „Неогледално по склада“ - не се ползва
                  json.dumps(project["panels"], ensure_ascii=False) if project.get("panels") else ""]
        number = self._project_row_number(project["id"])
        if number is None:
            self.projects.append_rows([values], value_input_option="RAW")
        else:
            self.projects.update(values=[values], range_name=f"A{number}", value_input_option="RAW")
        if with_elements:
            self._write_elements(project["id"], element_rows(project["elements"]))

    def _write_elements(self, pid, rows):
        self._replace_project_rows(self.elements, pid, rows)

    def write_drawings(self, pid, rows):
        """Чертежите на проекта - наново (редовете от drawing_rows)."""
        self._replace_project_rows(self.drawings, pid, rows)

    def write_floor(self, pid, rows):
        """Местата в 3D плана на всички чертежи на проекта - наново (редовете от floor_rows)."""
        self._replace_project_rows(self.floor, pid, rows)

    def write_floor_drawing(self, pid, drawing, text, modified, bg=""):
        """Местата и мащабът на фона на един чертеж - само неговият ред (при всяко преместване); без двете - редът
        се маха."""
        rows = self.floor.get_all_values()
        number = next((i + 1 for i, r in enumerate(rows) if i > 0 and r and r[0] == pid
                       and (r[2] if len(r) > 2 else "") == drawing), None)
        if not text and not bg:
            if number is not None:
                self.floor.delete_rows(number, number)
            return
        stamp = modified.isoformat(timespec="seconds")
        if number is not None:
            self.floor.update(values=[[text, stamp, bg]], range_name=f"D{number}", value_input_option="RAW")
        else:
            order = 1 + sum(1 for r in rows[1:] if r and r[0] == pid)
            self.floor.append_rows([[pid, order, drawing, text, stamp, bg]], value_input_option="RAW")

    def drawing_file_used(self, file_id):
        """Файлът в Drive е на някой чертеж (и на изтрит проект)."""
        column = DRAWINGS_HEADER.index("Файл в Drive") + 1
        return file_id in self.drawings.col_values(column)[1:]

    @staticmethod
    def _replace_project_rows(ws, pid, rows):
        """Старите редове на проекта се трият (те са един до друг), новите се добавят в края."""
        ids = ws.col_values(1)
        numbers = [i + 1 for i, value in enumerate(ids) if i > 0 and value == pid]
        # отзад напред, за да не се местят номерата на още неизтритите
        blocks = []
        for n in numbers:
            if blocks and n == blocks[-1][1] + 1:
                blocks[-1][1] = n
            else:
                blocks.append([n, n])
        for start, end in reversed(blocks):
            ws.delete_rows(start, end)
        if rows:
            ws.append_rows([[pid, i + 1] + row for i, row in enumerate(rows)], value_input_option="RAW")

    def mark_deleted(self, pid):
        number = self._project_row_number(pid)
        if number is not None:
            column = chr(ord("A") + PROJECT_HEADER.index("Изтрит"))
            self.projects.update(values=[[DELETED_MARK]], range_name=f"{column}{number}",
                                 value_input_option="RAW")


    def load_stock(self):
        rows = [list(r) + [""] * (len(STOCK_HEADER) - len(r)) for r in self._values(self.stock)]
        rows = sorted((r for r in rows if str(r[1]).strip()), key=lambda r: r[0])
        if not rows:
            return None, None
        stock_df = pd.DataFrame([{col: (None if value == "" else value) for col, value in zip(STOCK_COLUMNS, r[1:4])}
                                 for r in rows], columns=STOCK_COLUMNS)
        stock_df["Остава"] = pd.to_numeric(stock_df["Остава"], errors="coerce")
        stock_df[["Елемент", "Мярка"]] = stock_df[["Елемент", "Мярка"]].astype(object)
        modified = _parse_datetime(rows[0][4]) if rows[0][4] != "" else None
        return stock_df, modified

    def write_stock(self, rows, modified):
        """Старите редове отиват в „Наличност - история“ и се трият, новите се добавят (с „Последна промяна“
        на първия)."""
        old = [list(r) + [""] * (len(STOCK_HEADER) - len(r)) for r in self._values(self.stock)]
        old = [r[:len(STOCK_HEADER)] for r in old if str(r[1]).strip()]
        if old:
            stamp = modified.isoformat(timespec="seconds")
            self.stock_history.append_rows([[stamp] + r for r in old], value_input_option="RAW")
        count = len(self.stock.col_values(1))
        if count > 1:
            self.stock.delete_rows(2, count)
        values = [[i + 1] + row + [modified.isoformat(timespec="seconds") if i == 0 else ""]
                  for i, row in enumerate(rows)]
        if values:
            self.stock.append_rows(values, value_input_option="RAW")

    def load_prices(self):
        rows = [list(r) + [""] * (len(PRICES_HEADER) - len(r)) for r in self._values(self.prices)]
        rows = sorted((r for r in rows if str(r[1]).strip()), key=lambda r: r[0])
        if not rows:
            return None, None
        prices_df = pd.DataFrame([{"Елемент": str(r[1]), "Ед. цена": r[2]} for r in rows], columns=PRICE_COLUMNS)
        prices_df["Ед. цена"] = pd.to_numeric(prices_df["Ед. цена"], errors="coerce")
        modified = _parse_datetime(rows[0][3]) if rows[0][3] != "" else None
        return prices_df, modified

    def load_stock_map(self):
        return {str(r[0]): str(r[1]) for r in self._values(self.stock_map) if len(r) > 1 and str(r[0]).strip()}

    def write_stock_map(self, mapping, modified):
        """Целият лист наново (съпоставянията са малко - стотици реда)."""
        count = len(self.stock_map.col_values(1))
        if count > 1:
            self.stock_map.delete_rows(2, count)
        stamp = modified.isoformat(timespec="seconds")
        values = [[key, target, stamp] for key, target in sorted(mapping.items())]
        if values:
            self.stock_map.append_rows(values, value_input_option="RAW")

    def write_prices(self, rows, modified):
        """Старите редове се трият, новите се добавят (с „Последна промяна“ на първия)."""
        count = len(self.prices.col_values(1))
        if count > 1:
            self.prices.delete_rows(2, count)
        values = [[i + 1] + row + [modified.isoformat(timespec="seconds") if i == 0 else ""]
                  for i, row in enumerate(rows)]
        if values:
            self.prices.append_rows(values, value_input_option="RAW")


class AppsScriptDrive:
    """
    Файловете на чертежите в Google Drive на потребителя - през негов Apps Script (web app „Execute as: Me“),
    защитен с ключ (TEKO_KEY в Script properties). Скриптът пази файловете в папка „TEKO Чертежи“ и връща / трие
    само тях. Service account-ът няма място в Drive при обикновен Gmail - затова скрипт (30.11.2026).
    """

    def __init__(self, url, key, timeout=300):
        self.url, self.key, self.timeout = url, key, timeout

    def _call(self, action, **fields):
        body = json.dumps({"key": self.key, "action": action, **fields}).encode()
        request = urllib.request.Request(self.url, data=body, headers={"Content-Type": "application/json"})
        # скриптът отговаря с пренасочване към googleusercontent.com - urllib го следва с GET
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            answer = json.loads(response.read().decode())
        if not answer.get("ok"):
            raise RuntimeError(f"Drive: {answer.get('error')}")
        return answer

    def upload(self, name, file_type, data):
        return self._call("upload", name=name, type=file_type, data=base64.b64encode(data).decode())["id"]

    def download(self, file_id):
        answer = self._call("download", id=file_id)
        return {"name": answer["name"], "type": answer["type"], "data": base64.b64decode(answer["data"])}

    def trash(self, file_id):
        self._call("trash", id=file_id)


def connect_google_sheets(service_account_info, sheet_id):
    """Архив от secrets: ключът на service account (речник) и ID-то на таблицата."""
    import gspread
    client = gspread.service_account_from_dict(dict(service_account_info))
    return GoogleSheetsArchive(client.open_by_key(sheet_id))
