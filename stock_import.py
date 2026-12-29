"""
Складовата наличност от различни документи (потребителят, 29.12.2026): Excel (всички листове), CSV, Word (таблиците),
PDF с текст - чете програмата; снимка и сканиран PDF - Gemini Flash (със същия ключ; gemini_agent2.py не се ползва).
Колоните се търсят по синоними (Елемент / Артикул / Наименование ..., Наличност / Количество / Кол. ...), артикулите -
по точното име, по запомненото съпоставяне и по кода в името (stock_key() от app.py). Нищо не се записва тук -
app.py показва прегледа „във файла -> в склада“ и записва само след потвърждение; обновяват се само артикулите от
файла, другите остават.
"""
import csv
import io
import json
import math
import re

import pandas as pd

from doc_lang import TR

NEW_ROW = "➕ Нов ред"        # артикулът от файла става нов ред в склада
SKIP = "— пропусни —"        # редът от файла не се ползва

# Заглавията на колоните - сравняват се без главни букви, интервали, „:“ и пояснения в скоби („Количество (бр.)“)
NAME_HEADERS = ["Елемент", "Артикул", "Наименование", "Наименование на артикула", "Наименование на стоката",
                "Описание", "Стока", "Материал", "Продукт", "Име", "Item", "Article", "Description", "Name",
                "Product", "Material", *TR["Елемент"]]
CODE_HEADERS = ["Код", "Код на артикула", "Арт. №", "Арт.№", "Артикулен номер", "Номенклатурен номер", "Code",
                "Item code", "SKU", "Article No."]
UNIT_HEADERS = ["Мярка", "Мярка ед.", "М.ед.", "М. ед.", "Мерна единица", "Ед. мярка", "Ед.", "Unit", "UoM",
                *TR["Мярка"]]
# Наличността - по ред на предимство: първо колоните за склада, после общите („Оферта – софтуер.xlsx“ има и „Кол.“ -
# нужното за проекта, и „Наличност в склада“ - взима се второто)
QTY_HEADERS = [["Остава", "Наличност в склада", "Наличност в слада", *TR.get("Остава", ()), *TR.get("Наличност в склада", ())],
               ["Наличност", "Налично", "На склад", "Складова наличност", "Остатък", "Наличност (бр.)", "In stock",
                "Stock", "Available", "On hand", "Balance"],
               ["Количество", "Кол.", "Кол-во", "Брой", "Бр.", "Quantity", "Qty", "Qty."]]
STOP_WORDS = {"общо", "всичко", "total", "grand total", *(w.lower() for w in TR["ОБЩО"])}
HEADER_ROWS = 60      # заглавието се търси в първите толкова реда
MAX_AI_MB = 18        # над това - Gemini не приема файла в заявката
AI_MIME = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
           "webp": "image/webp"}


class NeedsAI(ValueError):
    """Файлът няма таблица с текст (снимка, сканиран PDF) - чете се с Gemini."""


def norm_header(value):
    s = " ".join(str(value or "").split()).lower()
    s = re.sub(r"\s*\(.*?\)", "", s).strip(" :*")
    return s


def norm_name(value):
    """Името за сравнение: без двойни интервали, без главни букви, кирилските А, В, Е ... като латинските."""
    s = " ".join(str(value or "").split()).upper()
    return s.translate(str.maketrans("АВЕКМНОРСТХ", "ABEKMHOPCTX"))


_NAMES = {norm_header(h) for h in NAME_HEADERS}
_CODES = {norm_header(h) for h in CODE_HEADERS}
_UNITS = {norm_header(h) for h in UNIT_HEADERS}
_QTY = [{norm_header(h) for h in group} for group in QTY_HEADERS]


def _cell(value):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    return value


# === Четене на файла: таблиците като списъци от редове ===

def read_tables(file_name, data):
    """
    Таблиците във файла: [{"source": откъде (лист, таблица, страница), "rows": [[клетки]]}].
    Снимка или PDF без текст - NeedsAI; стар .xls - ValueError с обяснение.
    """
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if ext in ("xlsx", "xlsm"):
        from openpyxl import load_workbook
        book = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        return [{"source": f"лист „{ws.title}“", "rows": [[_cell(v) for v in r] for r in ws.iter_rows(values_only=True)]}
                for ws in book.worksheets]
    if ext == "xls":
        raise ValueError("Старият формат .xls не се чете - отворете файла в Excel и го запишете като .xlsx.")
    if ext in ("csv", "txt"):
        return [{"source": "CSV", "rows": _csv_rows(data)}]
    if ext == "docx":
        from docx import Document
        doc = Document(io.BytesIO(data))
        tables = [{"source": f"таблица {i + 1}", "rows": [[c.text for c in row.cells] for row in table.rows]}
                  for i, table in enumerate(doc.tables)]
        if not tables:
            raise ValueError("В документа няма таблица.")
        return tables
    if ext == "pdf":
        return _pdf_tables(data)
    if ext in AI_MIME:
        raise NeedsAI("Снимка - чете се с AI.")
    raise ValueError(f"Непознат вид файл „.{ext}“.")


def _csv_rows(data):
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("utf-8", errors="replace")
    sample = text[:5000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    return [row for row in csv.reader(io.StringIO(text), dialect)]


def _pdf_tables(data):
    """PDF с текст: таблиците на всички страници една след друга (продължението на следващата страница - към
    същата таблица); без таблици - редовете на текста, разделени по два и повече интервала. Без текст - NeedsAI."""
    import pdfplumber
    rows, text_rows, letters = [], [], 0
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            letters += len(text.strip())
            for table in page.extract_tables():
                rows += [[_cell(c) for c in r] for r in table]
            text_rows += _word_rows(page)
    if letters < 20:
        raise NeedsAI("PDF без текст (сканиран) - чете се с AI.")
    tables = []
    if rows:
        rows = [r for r in rows if any(str(c).strip() for c in r)]
        tables.append({"source": "таблиците в PDF", "rows": rows})
    tables.append({"source": "текстът на PDF", "rows": text_rows})
    return tables


def _word_rows(page, gap_pt=8):
    """Редовете на текста като клетки: думите на един ред (по височина), нова клетка при празно над gap_pt точки.
    Празна клетка в таблицата се губи и колоните се изместват - затова е резерва, когато PDF-ът няма таблица."""
    lines = []
    for word in sorted(page.extract_words(keep_blank_chars=False), key=lambda w: (round(w["top"]), w["x0"])):
        if lines and abs(lines[-1][0] - word["top"]) <= 3:
            lines[-1][1].append(word)
        else:
            lines.append((word["top"], [word]))
    rows = []
    for _top, words in lines:
        words.sort(key=lambda w: w["x0"])
        cells, last = [], None
        for w in words:
            if last is not None and w["x0"] - last <= gap_pt:
                cells[-1] += " " + w["text"]
            else:
                cells.append(w["text"])
            last = w["x1"]
        rows.append(cells)
    return rows


# === Заглавието и колоните ===

def find_columns(row):
    """Колоните в един ред: {"name", "qty", "unit", "code"} -> номер на колоната (липсващите - None)."""
    cells = [norm_header(v) for v in row]
    found = {key: next((j for j, c in enumerate(cells) if c in names), None)
             for key, names in (("name", _NAMES), ("unit", _UNITS), ("code", _CODES))}
    found["qty"] = None
    for group in _QTY:     # първата група с намерена колона
        j = next((j for j, c in enumerate(cells) if c in group), None)
        if j is not None:
            found["qty"] = j
            break
    return found


def find_header(rows):
    """Редът със заглавията и колоните му: първият ред с име и наличност; иначе - първият с име; иначе (None, {})."""
    first_name = None
    for i, row in enumerate(rows[:HEADER_ROWS]):
        found = find_columns(row)
        if found["name"] is not None and found["qty"] is not None:
            return i, found
        if found["name"] is not None and first_name is None:
            first_name = (i, found)
    return first_name or (None, {"name": None, "qty": None, "unit": None, "code": None})


def parse_qty(value):
    """Бройката от клетка: число, „1 234,5“, „1.234,5“, „120 бр.“ - до цяло число, както го показва Excel (63,68 ->
    64); празно или текст - None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        s = str(value).replace("\xa0", " ").strip()
        m = re.search(r"-?\d[\d\s.,]*", s)
        if not m:
            return None
        s = re.sub(r"\s", "", m.group(0)).rstrip(".,")
        if "," in s and "." in s:          # последният знак е десетичният
            s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
        elif "," in s:
            s = s.replace(",", ".")
        elif s.count(".") > 1:              # 1.234.567 - хиляди
            s = s.replace(".", "")
        try:
            number = float(s)
        except ValueError:
            return None
    if not math.isfinite(number):
        return None
    return float(math.floor(number + 0.5 + 1e-9))


def table_records(rows, header, columns):
    """Редовете под заглавието: [{"line" (ред във файла, от 1), "name", "code", "unit", "qty", "raw"}];
    спира на „ОБЩО“, пропуска празните имена и повторените заглавия (на всяка страница на PDF)."""
    def get(row, key):
        j = columns.get(key)
        return row[j] if j is not None and j < len(row) else None

    header_row = [norm_header(v) for v in rows[header]] if header is not None else None
    records = []
    for i in range((header + 1) if header is not None else 0, len(rows)):
        row = rows[i]
        if header_row is not None and [norm_header(v) for v in row] == header_row:
            continue
        name = " ".join(str(get(row, "name") or "").split())
        if name.lower().rstrip(":") in STOP_WORDS:
            break
        if not name:
            continue
        code, unit, raw = get(row, "code"), get(row, "unit"), get(row, "qty")
        records.append({"line": i + 1, "name": name,
                        "code": " ".join(str(code).split()) if code not in (None, "") else "",
                        "unit": " ".join(str(unit).split()) if unit not in (None, "") else "",
                        "qty": parse_qty(raw), "raw": "" if raw is None else str(raw)})
    return records


def best_table(tables):
    """Първата таблица с намерено заглавие (име и наличност) и поне един ред - „Оферта – софтуер.xlsx“ има „Цена BG“
    и „Цена EN“, взима се първият; иначе - тази с най-много редове под заглавие с име."""
    best, best_count = 0, -1
    for k, table in enumerate(tables):
        header, columns = find_header(table["rows"])
        count = len(table_records(table["rows"], header, columns)) if header is not None else 0
        if columns.get("qty") is not None and count:
            return k
        if count > best_count:
            best, best_count = k, count
    return best


# === Съпоставяне с артикулите в склада ===

def map_key(record):
    """Ключът на запомненото съпоставяне: името (и кодът) от файла."""
    return norm_name(record["name"] + (f" [{record['code']}]" if record.get("code") else ""))


def match_records(records, stock_names, mapping=None, key_fn=None):
    """
    За всеки ред от файла - артикулът в склада и как е разпознат:
      „име“ - същото име; „запомнено“ - от предишен файл (mapping: ключ -> артикул или SKIP); „код“ - кодът в името
      (key_fn = stock_key) съвпада с точно един артикул; „двусмислено“ - с няколко (изборът - на ръка); „“ - не е
      разпознат (артикул = None).
    Връща копие на records с "target", "how", "options" (при двусмислено).
    """
    mapping = mapping or {}
    by_name = {}
    for name in stock_names:
        by_name.setdefault(norm_name(name), name)
    by_key = {}
    if key_fn:
        for name in stock_names:
            key = key_fn(name)
            if key:
                by_key.setdefault(key, []).append(name)
    out = []
    for rec in records:
        rec = dict(rec, target=None, how="", options=[])
        remembered = mapping.get(map_key(rec))
        if norm_name(rec["name"]) in by_name:
            rec.update(target=by_name[norm_name(rec["name"])], how="име")
        elif remembered and (remembered == SKIP or remembered in stock_names):
            rec.update(target=remembered, how="запомнено")
        elif key_fn:
            key = key_fn(rec["name"]) or (key_fn(rec["code"]) if rec.get("code") else None)
            names = by_key.get(key, []) if key else []
            if len(names) == 1:
                rec.update(target=names[0], how="код")
            elif names:
                rec.update(how="двусмислено", options=names)
        out.append(rec)
    return out


def apply_import(stock_df, rows):
    """
    Новата наличност: rows - [{"name", "unit", "qty", "target"}] след прегледа. Обновяват се само артикулите с
    target; няколко реда към един артикул - бройките се събират; NEW_ROW - нов ред в края (името и мярката от
    файла); SKIP / None / без бройка - не се пипа. Артикулите, които ги няма във файла, остават.
    Връща (новата таблица, отчет {"updated", "unchanged", "added", "skipped", "summed": [артикули], "no_qty"}).
    """
    stock = stock_df.reset_index(drop=True).copy()
    totals, units, counts, added = {}, {}, {}, []
    report = {"updated": 0, "unchanged": 0, "added": 0, "skipped": 0, "summed": [], "no_qty": 0}
    for row in rows:
        target, qty = row.get("target"), row.get("qty")
        if target in (None, "", SKIP):
            report["skipped"] += 1
            continue
        if qty is None or (isinstance(qty, float) and math.isnan(qty)):
            report["no_qty"] += 1
            continue
        if target == NEW_ROW:
            target = " ".join(str(row["name"]).split())
            if target not in totals and target not in added:
                added.append(target)
            units.setdefault(target, row.get("unit") or "бр")
        totals[target] = totals.get(target, 0.0) + float(qty)
        counts[target] = counts.get(target, 0) + 1
    report["summed"] = [name for name, c in counts.items() if c > 1]
    names = stock["Елемент"].astype(str).tolist()
    for name, qty in totals.items():
        if name in names:
            i = names.index(name)
            old = pd.to_numeric(pd.Series([stock.at[i, "Остава"]]), errors="coerce").iloc[0]
            if pd.notna(old) and float(old) == qty:
                report["unchanged"] += 1
            else:
                report["updated"] += 1
            stock.at[i, "Остава"] = qty
    new_rows = [{"Елемент": n, "Мярка": units[n], "Остава": totals[n]} for n in added if n not in names]
    if new_rows:
        stock = pd.concat([stock, pd.DataFrame(new_rows)], ignore_index=True)
    report["added"] = len(new_rows)
    stock["Остава"] = pd.to_numeric(stock["Остава"], errors="coerce")
    return stock, report


# === Gemini за снимки и сканирани PDF ===

AI_PROMPT = """
Това е документ със складова наличност (кофраж TEKO: панели TK, компенсатори TC, ъгли IN / EX, ригели AW,
ръкохватки H4 / H5 / H6 / H8, шпилки TR 12, гайки N12, вертикализатори PP и др.). Извади всеки ред на таблицата
с артикули:
- "name": наименованието точно както е написано (не го превеждай и не го поправяй);
- "code": кодът на артикула, ако има отделна колона (иначе null);
- "unit": мярката (бр, м, кг ...; иначе null);
- "qty": наличността в склада - число. Ако има няколко колони с количества, вземи наличността / остатъка в склада,
  не поръчаното, продаденото или нужното. Неясно число - null.
Пропусни заглавията, междинните и общите суми („ОБЩО“). В "notes" - кратко на {lang} език: коя колона е взета за
наличност и кои редове са неясни.
"""


def _ai_schema():
    from google.genai import types
    S, T = types.Schema, types.Type
    item = {"name": S(type=T.STRING), "code": S(type=T.STRING, nullable=True), "unit": S(type=T.STRING, nullable=True),
            "qty": S(type=T.NUMBER, nullable=True)}
    return S(type=T.OBJECT, properties={
        "notes": S(type=T.ARRAY, items=S(type=T.STRING)),
        "items": S(type=T.ARRAY, items=S(type=T.OBJECT, properties=item, required=["name"],
                                         property_ordering=list(item)))},
        required=["notes", "items"], property_ordering=["notes", "items"])


def read_with_ai(api_key, file_name, data, language="bg", models=None, tables=None):
    """
    Наличността с Gemini Flash: снимка / PDF - файлът направо; друг файл (Excel, Word, CSV) - таблиците му като
    текст (tables от read_tables). Връща (records като table_records, бележки, модел).
    """
    from google import genai
    from google.genai import types
    import ai_chat
    lang = ai_chat.LANGUAGES.get(language, ai_chat.LANGUAGES["bg"])
    contents = [AI_PROMPT.replace("{lang}", lang)]
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if ext in AI_MIME:
        if len(data) > MAX_AI_MB * 1024 * 1024:
            raise ValueError(f"Файлът е над {MAX_AI_MB} MB.")
        contents.append(types.Part.from_bytes(data=data, mime_type=AI_MIME[ext]))
    else:
        tables = tables if tables is not None else read_tables(file_name, data)
        text = "\n\n".join(f"{t['source']}:\n" + "\n".join(" | ".join(str(c) for c in r) for r in t["rows"] if any(
            str(c).strip() for c in r)) for t in tables)
        contents.append("Таблиците от файла (клетките - с „|“):\n" + text[:200000])
    client = genai.Client(api_key=api_key)
    config = types.GenerateContentConfig(response_mime_type="application/json", response_schema=_ai_schema(),
                                         temperature=0.1)
    last_error = None
    for model in models or ai_chat.MODELS:
        try:
            response = client.models.generate_content(model=model, contents=contents, config=config)
            if response and response.text:
                answer = json.loads(response.text)
                break
        except Exception as e:  # noqa: BLE001 - следващият модел
            last_error = e
    else:
        raise RuntimeError(f"Gemini не отговори: {last_error}")
    records = []
    for i, item in enumerate(answer.get("items") or []):
        name = " ".join(str(item.get("name") or "").split())
        if not name or name.lower() in STOP_WORDS:
            continue
        qty = item.get("qty")
        records.append({"line": i + 1, "name": name, "code": " ".join(str(item.get("code") or "").split()),
                        "unit": " ".join(str(item.get("unit") or "").split()), "qty": parse_qty(qty),
                        "raw": "" if qty is None else str(qty)})
    return records, [str(n) for n in answer.get("notes") or []], model
