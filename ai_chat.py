"""
Корекции и въпроси с AI (потребителят, 30.11.2026): разговор с Gemini Flash в таб 1 (под 3D плана), с текст или
глас (🎤). Gemini не връща нова таблица, а действия (промени, добави, изтрий, брой, име на обединен елемент);
приложението ги проверява и показва „беше → става“, прилагат се само след „Приеми“. Сметките не са тук - след
„Приеми“ се смятат наново по алгоритъма (teko_calculator.py). gemini_agent2.py (разчитането) не се ползва.
"""
import json
import math

import pandas as pd
from google import genai
from google.genai import types

# Моделите - само Flash (бързи и евтини), със същия ключ като разчитането; първият, който отговори
MODELS = ["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-2.5-flash",
          "gemini-2.0-flash"]
HISTORY_TURNS = 10   # колко реплики от разговора се пращат
TYPES = ["column", "wall", "l_wall", "u_wall", "t_wall", "shaft"]
NUMBER_FIELDS = ["l1_cm", "thickness1_cm", "l2_cm", "thickness2_cm", "l3_cm", "thickness3_cm", "height_cm"]
FLAG_FIELDS = ["closed_end_1", "closed_end_2", "closed_end_3"]
# Полетата, които AI може да сменя (колоните на таблицата без обединяването - то е в 3D плана)
FIELD_LABELS = {"type": "Тип елемент", "name": "Наименование", "count": "Брой",
                "l1_cm": "Стена A", "thickness1_cm": "Дебелина стена A", "l2_cm": "Стена B",
                "thickness2_cm": "Дебелина стена B", "l3_cm": "Стена C", "thickness3_cm": "Дебелина стена C",
                "height_cm": "Височина", "closed_end_1": "Затворен край 1", "closed_end_2": "Затворен край 2",
                "closed_end_3": "Затворен край 3"}
MAX_CM = 5000   # по-дълго - грешка (50 м)
LANGUAGES = {"bg": "български", "en": "английски (English)"}

PROMPT = """
Ти си помощник в програма за кофраж TEKO. Потребителят коригира таблицата с кофражни елементи или пита за нея.
Таблицата е по-долу като JSON - всеки елемент с номер "row" (не го сменяй и не го измисляй).

Значение на полетата (всички дължини са в САНТИМЕТРИ; ако потребителят каже метри или милиметри - превърни):
- "type": column (колона), wall (права стена), l_wall (L-стена), u_wall (П-стена), t_wall (Т-стена), shaft (шахта).
- "name": наименованието (напр. "К16", "W3"); "count": брой еднакви елементи на реда.
- "l1_cm" = Стена A, "l2_cm" = Стена B, "l3_cm" = Стена C; "thickness1_cm" / "thickness2_cm" / "thickness3_cm" =
  дебелина на стена A / B / C. Колона: l1_cm и thickness1_cm са двете страни (напр. 40 x 50). Права стена: l1_cm е
  дължината, thickness1_cm - дебелината. L / П / Т - външните дължини. Т-стена: l1_cm е полката, l2_cm - реброто,
  l3_cm - мястото на реброто от левия край (празно = в средата). Шахта: l1_cm и l2_cm - външните размери (празно
  l2_cm = квадратна), една дебелина thickness1_cm. Празна дебелина B / C = като A.
- "height_cm": височина; празна = стандартната височина на етажа ({std} см).
- "closed_end_1" / "closed_end_2" / "closed_end_3": затворен край (true / празно) или отворен (false - опира в друг
  елемент). Права стена: край 1 - десният, край 2 - левият. Т-стена: край 3 - краят на реброто.
- "drawing": от кой чертеж е ("" - въведен ръчно). "group": обединен елемент, от който е частта ("" - самостоятелен).

Отговори в JSON:
- "heard": само при гласово съобщение - какво чу, дословно; иначе null.
- "answer": кратък отговор на {lang} език - какво ще промениш, или отговорът на въпроса. Ако командата е неясна
  (напр. два елемента с едно име, липсва размер) - питай и не давай действия.
- "actions": действията (празен списък при въпрос):
  - "edit": "row" и "fields" - само полетата, които се сменят (за всички бройки на реда);
  - "set_count": "row" и "count" - новият брой;
  - "delete": "row" и "count" - колко бройки се махат (null = целият ред);
  - "add": "fields" с "type", "name", "count" и размерите, "drawing" - към кой чертеж (както в таблицата, "" - без);
  - "rename_group": "group" (сегашното име на обединения елемент) и "new_name".
  Всяко действие с "reason" - защо (кратко, на {lang} език).
Не смятай панели и аксесоари - програмата ги смята сама по алгоритъма. На въпроси за бройките отговаряй от
"totals" (общо за проекта, ако е дадено), иначе кажи, че са в таб 2. Пиши само това, което е в таблицата.
"""

# допълнението за раздела „Тактово редене“ (01.12.2026): "takt" в данните - разпределението от програмата
SECTIONS = {"takt": """
Потребителят пише от раздела „Тактово редене“. Елементите се изпълняват на тактове: всеки брой е отделна единица
(обединен елемент - една), панелите се прехвърлят изцяло между тактовете, тактовете са приблизително еднакви по
кофражна площ (m², в допуска "tolerance_percent" от средното). Нужното от всеки артикул е най-голямото в един такт;
програмата търси разпределението с най-малко артикули. "takt" в данните: "count" - брой тактове, "units" - единиците
("unit" - номер, "element", "area" m², "takt", "pinned" - закрепена на ръка), "takts" - площта и артикулите на всеки
такт, "need_total" - артикули при тактовете, "at_once_total" - ако всичко е наведнъж, "use_in_offer" - дали офертата
и КСС са по тактовете. Не смятай разпределението сам - програмата го смята наново след всяка промяна.
Действия за тактовете (освен тези за таблицата):
  - "takt_move": "units" (номерата на единиците) и "takt" - преместват се и се закрепват в този такт;
  - "takt_count": "count" - нов брой тактове;
  - "takt_tolerance": "percent" - допускът по площ (%);
  - "takt_optimize": махат се всички закрепвания - програмата разпределя наново;
  - "takt_use": "use" (true / false) - офертата, КСС и складът по тактовете или за всичко наведнъж.
"""}
TAKT_OPS = ("takt_move", "takt_count", "takt_tolerance", "takt_optimize", "takt_use")
MAX_TAKTS = 20


def _schema():
    """Твърдият вид на отговора: обяснението и действията (полетата - числа / да-не / текст или null)."""
    S, T = types.Schema, types.Type
    number = S(type=T.NUMBER, nullable=True)
    flag = S(type=T.BOOLEAN, nullable=True)
    fields = {"type": S(type=T.STRING, enum=TYPES, nullable=True), "name": S(type=T.STRING, nullable=True),
              "count": S(type=T.INTEGER, nullable=True),
              **{f: number for f in NUMBER_FIELDS}, **{f: flag for f in FLAG_FIELDS}}
    action = {"op": S(type=T.STRING, enum=["edit", "set_count", "delete", "add", "rename_group", *TAKT_OPS]),
              "row": S(type=T.INTEGER, nullable=True), "count": S(type=T.INTEGER, nullable=True),
              "fields": S(type=T.OBJECT, nullable=True, properties=fields),
              "drawing": S(type=T.STRING, nullable=True), "group": S(type=T.STRING, nullable=True),
              "new_name": S(type=T.STRING, nullable=True),
              "units": S(type=T.ARRAY, nullable=True, items=S(type=T.INTEGER)), "takt": S(type=T.INTEGER, nullable=True),
              "percent": number, "use": flag, "reason": S(type=T.STRING, nullable=True)}
    return S(type=T.OBJECT,
             properties={"heard": S(type=T.STRING, nullable=True), "answer": S(type=T.STRING),
                         "actions": S(type=T.ARRAY, items=S(type=T.OBJECT, properties=action, required=["op"],
                                                            property_ordering=list(action)))},
             required=["answer", "actions"], property_ordering=["heard", "answer", "actions"])


def _clean(value):
    """Стойност от таблицата за JSON: празните (None, NaN, "") - пропускат се (None)."""
    if value is None or (isinstance(value, float) and math.isnan(value)) or value is pd.NA:
        return None
    if isinstance(value, str):
        return value.strip() or None
    if hasattr(value, "item"):   # numpy
        value = value.item()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def table_for_ai(df):
    """Таблицата за Gemini: номерът на реда, чертежът, обединеният елемент и попълнените колони."""
    rows = []
    for r, row in enumerate(df.reset_index(drop=True).to_dict("records")):
        item = {"row": r, "drawing": _clean(row.get("drawing")) or "", "group": _clean(row.get("group")) or ""}
        for col in FIELD_LABELS:
            value = _clean(row.get(col))
            if value is not None:
                item[col] = value
        rows.append(item)
    return rows


def ask(api_key, df, history, message=None, audio=None, std_height=300, language="bg", totals=None, models=None,
        section="table", takt=None):
    """
    Една реплика към Gemini: текст (message) или глас (audio - байтовете на записа, WAV). history - разговорът
    [{"role": "user" / "ai", "text"}], последните HISTORY_TURNS; section - разделът (SECTIONS); takt - разпределението по тактове (за "takt").
    Връща ({"heard", "answer", "actions"}, модела).
    """
    lang = LANGUAGES.get(language, LANGUAGES["bg"])
    prompt = PROMPT.replace("{std}", str(std_height)).replace("{lang}", lang) + SECTIONS.get(section, "")
    context = {"table": table_for_ai(df)}
    if totals:
        context["totals"] = totals
    if takt:
        context["takt"] = takt
    talk = "\n".join(f"{'Потребител' if h['role'] == 'user' else 'AI'}: {h['text']}"
                     for h in history[-HISTORY_TURNS:])
    contents = [prompt, "Таблицата:\n" + json.dumps(context, ensure_ascii=False)]
    if talk:
        contents.append("Разговорът досега:\n" + talk)
    if audio:
        contents += ["Новото съобщение е гласово (запис по-долу) - запиши в \"heard\" какво чу:",
                     types.Part.from_bytes(data=audio, mime_type="audio/wav")]
    else:
        contents.append("Новото съобщение: " + str(message or ""))
    client = genai.Client(api_key=api_key)
    config = types.GenerateContentConfig(response_mime_type="application/json", response_schema=_schema(),
                                         temperature=0.2)
    last_error = None
    for model in models or MODELS:
        try:
            response = client.models.generate_content(model=model, contents=contents, config=config)
            if response and response.text:
                answer = json.loads(response.text)
                answer.setdefault("actions", [])
                return answer, model
        except Exception as e:   # следващият модел
            last_error = e
    raise RuntimeError(f"Gemini не отговори: {last_error}")


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _fields_error(fields, adding):
    """Грешка в полетата на edit / add (текст) или None."""
    if not isinstance(fields, dict) or not any(v is not None for v in fields.values()):
        return "няма полета за промяна"
    for key, value in fields.items():
        if key not in FIELD_LABELS:
            return f"непознато поле „{key}“"
        if value is None:
            continue
        if key == "type" and value not in TYPES:
            return f"непознат тип „{value}“"
        if key == "count" and (_number(value) is None or _number(value) < 1 or not float(value).is_integer()):
            return f"бройката трябва да е цяло число от 1 нагоре ({value})"
        if key in NUMBER_FIELDS and not (_number(value) is not None and 0 < _number(value) <= MAX_CM):
            return f"{FIELD_LABELS[key]}: {value} не е дължина в см (до {MAX_CM})"
        if key in FLAG_FIELDS and not isinstance(value, bool):
            return f"{FIELD_LABELS[key]}: трябва да е да / не"
    if adding and not (fields.get("type") and fields.get("name")):
        return "новият елемент трябва да има тип и наименование"
    return None


def validate_actions(df, actions, drawings=(), group_key=str.lower):
    """
    Проверка на действията от Gemini: ([верните действия], [грешки - текст]). drawings - имената на чертежите;
    group_key - кога две имена на обединен елемент са едно (Е1 = Обединен елемент Е1).
    """
    n_rows = len(df)
    groups = {group_key(str(g)): str(g) for g in df.get("group", pd.Series(dtype=object)).dropna() if str(g).strip()}
    ok, errors = [], []
    for i, action in enumerate(actions, 1):
        op = action.get("op")
        row = action.get("row")
        err = None
        if op in ("edit", "set_count", "delete") and not (isinstance(row, int) and 0 <= row < n_rows):
            err = f"няма ред № {row}"
        elif op == "edit":
            err = _fields_error(action.get("fields"), adding=False)
        elif op == "set_count":
            count = action.get("count")
            if not (isinstance(count, int) and count >= 1):
                err = f"бройката трябва да е цяло число от 1 нагоре ({count}); за махане - изтриване"
        elif op == "delete":
            count = action.get("count")
            if count is not None and not (isinstance(count, int) and 1 <= count):
                err = f"неправилна бройка за изтриване ({count})"
        elif op == "add":
            err = _fields_error(action.get("fields"), adding=True)
            drawing = action.get("drawing") or ""
            if not err and drawing and drawing not in drawings:
                err = f"няма чертеж „{drawing}“"
        elif op == "rename_group":
            old, new = str(action.get("group") or ""), str(action.get("new_name") or "").strip()
            if group_key(old) not in groups:
                err = f"няма обединен елемент „{old}“"
            elif not new:
                err = "празно ново име"
            elif group_key(new) in groups and group_key(new) != group_key(old):
                err = f"името „{new}“ вече е заето"
        else:
            err = f"непознато действие „{op}“"
        if err:
            errors.append(f"{i}. {err}")
        else:
            ok.append(action)
    return ok, errors


def validate_takt_actions(actions, n_units, n_takts):
    """Действията за тактовете: ([верните], [грешки]); номерата на единиците - от 0 до n_units - 1."""
    ok, errors = [], []
    for i, action in enumerate(actions, 1):
        op, err = action.get("op"), None
        if op == "takt_move":
            units, takt = action.get("units") or [], action.get("takt")
            if not units:
                err = "няма единици за преместване"
            elif any(not (isinstance(u, int) and 0 <= u < n_units) for u in units):
                err = f"няма единица № {next(u for u in units if not (isinstance(u, int) and 0 <= u < n_units))}"
            elif not (isinstance(takt, int) and 1 <= takt <= n_takts):
                err = f"няма такт {takt} (тактовете са {n_takts})"
        elif op == "takt_count":
            count = action.get("count")
            if not (isinstance(count, int) and 1 <= count <= MAX_TAKTS):
                err = f"броят тактове трябва да е от 1 до {MAX_TAKTS} ({count})"
        elif op == "takt_tolerance":
            percent = _number(action.get("percent"))
            if percent is None or not 0 <= percent <= 100:
                err = f"допускът трябва да е от 0 до 100 % ({action.get('percent')})"
        elif op == "takt_use":
            if not isinstance(action.get("use"), bool):
                err = "трябва да е да / не"
        elif op != "takt_optimize":
            err = f"непознато действие „{op}“"
        if err:
            errors.append(f"{i}. {err}")
        else:
            ok.append(action)
    return ok, errors


def apply_takt_actions(settings, actions, units):
    """
    Прилага действията за тактовете към настройките {"count", "tol", "use", "pins"}; units - [{"id", "label",
    "takt"}] в реда на номерата. Връща (новите настройки, промените [{"element", "what", "was", "becomes"}]).
    """
    new = {**settings, "pins": dict(settings.get("pins") or {})}
    changes = []
    for action in actions:
        op = action["op"]
        if op == "takt_move":
            for u in action["units"]:
                unit = units[u]
                was = new["pins"].get(unit["id"], unit.get("takt"))
                new["pins"][unit["id"]] = action["takt"]
                changes.append({"element": unit["label"], "what": "Такт", "was": _show(was),
                                "becomes": str(action["takt"])})
        elif op == "takt_count":
            changes.append({"element": "", "what": "Брой тактове", "was": _show(new.get("count")),
                            "becomes": str(action["count"])})
            new["count"] = action["count"]
            new["pins"] = {k: v for k, v in new["pins"].items() if v <= action["count"]}
        elif op == "takt_tolerance":
            percent = _number(action["percent"])
            percent = int(percent) if percent.is_integer() else percent
            changes.append({"element": "", "what": "Допуск по площ (%)", "was": _show(new.get("tol")),
                            "becomes": str(percent)})
            new["tol"] = percent
        elif op == "takt_optimize":
            changes.append({"element": "", "what": "Закрепени единици", "was": str(len(new["pins"])),
                            "becomes": "0"})
            new["pins"] = {}
        elif op == "takt_use":
            changes.append({"element": "", "what": "Офертата и КСС по тактовете",
                            "was": _show(bool(new.get("use"))), "becomes": _show(action["use"])})
            new["use"] = action["use"]
    return new, changes


def _label(row, r):
    """„К16 (ред 4)“ - за таблицата „беше → става“ (номерът - от 1, както го вижда човек)."""
    name = _clean(row.get("name")) or ""
    return f"{name} (ред {r + 1})".strip()


def _show(value):
    value = _clean(value)
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "да" if value else "не"
    return str(value)


def apply_actions(df, actions, group_key=str.lower):
    """
    Прилага проверените действия: (новата таблица, промените [{"element", "what", "was", "becomes"}]).
    Редовете се изтриват накрая (номерата на другите действия остават верни), новите - в края на таблицата.
    """
    df = df.reset_index(drop=True).copy()
    for col in list(FIELD_LABELS) + ["drawing", "group"]:
        if col not in df.columns:
            df[col] = None
    df = df.astype({c: object for c in df.columns})
    changes, drop, added = [], {}, []
    for action in actions:
        op = action["op"]
        if op == "edit":
            r = action["row"]
            for key, value in action["fields"].items():
                if value is None or _show(df.at[r, key]) == _show(value):
                    continue
                changes.append({"element": _label(df.loc[r], r), "what": FIELD_LABELS[key],
                                "was": _show(df.at[r, key]), "becomes": _show(value)})
                df.at[r, key] = int(value) if key == "count" else value
        elif op == "set_count":
            r = action["row"]
            changes.append({"element": _label(df.loc[r], r), "what": "Брой", "was": _show(df.at[r, "count"]),
                            "becomes": str(action["count"])})
            df.at[r, "count"] = int(action["count"])
        elif op == "delete":
            r = action["row"]
            drop[r] = action.get("count")
        elif op == "add":
            row = {key: value for key, value in action["fields"].items() if value is not None}
            row.setdefault("count", 1)
            row["drawing"] = action.get("drawing") or ""
            added.append(row)
            sizes = ", ".join(f"{FIELD_LABELS[k]} {_show(v)}" for k, v in row.items() if k in NUMBER_FIELDS)
            changes.append({"element": f"{row.get('name', '')} (нов)", "what": "Добавен",
                            "was": "—", "becomes": f"{row['type']}, {row['count']} бр." + (f", {sizes}" if sizes else "")})
        elif op == "rename_group":
            old, new = action["group"], action["new_name"].strip()
            mask = df["group"].map(lambda g: isinstance(g, str) and group_key(g) == group_key(old))
            df.loc[mask, "group"] = new
            changes.append({"element": old, "what": "Име на обединения елемент", "was": old, "becomes": new})
    for r in sorted(drop, reverse=True):
        have = int(_number(df.at[r, "count"]) or 1)
        n = drop[r]
        label = _label(df.loc[r], r)
        if n is None or n >= have:
            changes.append({"element": label, "what": "Изтрит", "was": f"{have} бр.", "becomes": "—"})
            df = df.drop(index=r)
        else:
            changes.append({"element": label, "what": "Брой", "was": str(have), "becomes": str(have - n)})
            df.at[r, "count"] = have - n
    if added:
        df = pd.concat([df, pd.DataFrame(added)], ignore_index=True)
    return df.reset_index(drop=True), changes
