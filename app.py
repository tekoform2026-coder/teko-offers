import io
import json
import math
import re
import hmac
import hashlib
import threading
import time
import fitz  # PyMuPDF
import pandas as pd
from PIL import Image
import streamlit as st
import docx
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from gemini_agent2 import analyze_blueprint, partial_answer
import ai_chat
import takt as takt_mod
import wood_ends
import manual_panels
from drawing_generator import (generate_pdf_drawings, generate_top_view_buf, generate_front_view_buf,
                               group_front_bufs)
from excel_export import (KSS_ITEMS, generate_excel, takt_distribution_excel, stock_to_excel, stock_from_excel,
                          prices_from_excel)
import projects_store
import stock_import
from accessories_calculator import calculate_accessories
from teko_calculator import (solve_height_cm, layout_element, count_panels, is_compensator_row, thickness_label,
                             panel_height_cm, format_panel_code, PANEL_ROW_15,
                             t_wall_offset_label, shaft_inside_label)
from stock_layout import plan_project
from weights_db import get_item_weight
from i18n import t, t_item, init_language, language_switch, lang as ui_lang, MANUAL_HELP_BG
from doc_lang import DOC_FLAGS, DOC_LANGUAGES, document_language, dt, dt_num
from floor_plan import (ROW_WIDTH_CM, apply_floor_edit, apply_floor_group, close_gaps, default_positions,
                        drawing_places, floor_component, gemini_outlines, generate_floor_pdf, group_layouts, group_of,
                        GROUP_WORD, group_detail_png, group_side_letters, group_title,
                        keep_concrete, pdf_shapes, piece_boxes, piece_plan, touching_ends)

init_language()
st.set_page_config(
    page_title=t("TEKO - Вертикален Кофраж и Оферти"),
    page_icon="🏗",
    layout="wide"
)

# === СИСТЕМА ЗА ЗАЩИТА С ПАРОЛА ===
LOGIN_COOKIE = "teko_login"   # „Запомни този компютър“ (потребителят, 20.11.2026)
LOGIN_REMEMBER_DAYS = 90

def app_password():
    """Паролата от secrets (password); празна - без вход (локално, на компютъра)."""
    try:
        return str(st.secrets.get("password", ""))
    except FileNotFoundError:
        return ""

def login_token(secret_pass):
    """Знакът в бисквитката „Запомни този компютър“ - изчислен от паролата (самата парола не се пази);
    при смяна на паролата старите бисквитки спират да важат."""
    return hmac.new(secret_pass.encode("utf-8"), b"teko-login-remember", hashlib.sha256).hexdigest()

def set_login_cookie(value, days):
    """Бисквитката в браузъра (days = 0 - изтрива я)."""
    st.html(f"<script>document.cookie = '{LOGIN_COOKIE}={value}; max-age={days * 86400}; path=/; "
            f"SameSite=Lax';</script>", unsafe_allow_javascript=True)

def check_password():
    """Вход с парола от secrets (password); без парола в secrets (локално, на компютъра) - без вход.
    Запомнен компютър (бисквитка с login_token) - направо, без парола, до изхода или смяната на паролата."""
    secret_pass = app_password()
    if not secret_pass or st.session_state.get("password_correct"):
        return True
    if not st.session_state.get("logged_out"):   # след „Изход“ бисквитката на тази сесия не важи
        try:
            saved = str(st.context.cookies.get(LOGIN_COOKIE) or "")
        except Exception:
            saved = ""
        if saved and hmac.compare_digest(saved.encode("utf-8"), login_token(secret_pass).encode("utf-8")):
            st.session_state["password_correct"] = True
            return True
    if st.session_state.pop("clear_login_cookie", False):
        set_login_cookie("", 0)
    st.title(t("🔒 Вход в системата TEKO"))
    with st.form("login"):
        user_pass = st.text_input(t("🔑 Въведете парола за достъп:"), type="password")
        remember = st.checkbox(t("Запомни този компютър ({d} дни)", d=LOGIN_REMEMBER_DAYS),
                               help=t("Следващия път влизате направо, без парола. Не отмятайте на чужд компютър. "
                                      "Изход - с бутона „🚪 Изход“ в страничното меню; при смяна на паролата всички "
                                      "запомнени компютри се изписват сами."))
        if st.form_submit_button(t("Вход")):
            # като байтове - с текст compare_digest приема само латиница (парола на кирилица дава грешка)
            if hmac.compare_digest(user_pass.encode("utf-8"), secret_pass.encode("utf-8")):
                st.session_state["password_correct"] = True
                st.session_state.pop("logged_out", None)
                if remember:   # записва се при следващото показване (след st.rerun)
                    st.session_state["login_cookie"] = login_token(secret_pass)
                st.rerun()
            st.error(t("❌ Грешна парола! Опитайте отново."))
    return False

if not check_password():
    st.stop()
if st.session_state.get("login_cookie"):
    set_login_cookie(st.session_state.pop("login_cookie"), LOGIN_REMEMBER_DAYS)
# ==================================

def set_cell_background(cell, hex_color):
    """Задава цвят на фона на клетка от таблица."""
    shading_elm = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading_elm)

# === СТЪПКА 3: Описание на редовете по височина ===
def format_height_breakdown_text(height_cm, layout=None):
    """
    Форматира височината на елемента в ясен текст за използваните нива от панели.
    layout: разположението на елемента (основата може да е сменена според дължините).
    """
    h_cm = round(float(height_cm or 300))
    h_levels = layout["height_levels"] if layout else solve_height_cm(h_cm)
    parts = []
    for idx, h_val in enumerate(h_levels, 1):
        if is_compensator_row(h_val):
            parts.append(t("Ред {i}: Компенсатор TC ({h} cm)", i=idx, h=h_val))
        elif h_val <= 60:
            parts.append(t("Ред {i}: Полегнал ({h} cm)", i=idx, h=h_val))
        else:
            parts.append(t("Ред {i}: Изправен ({h} cm)", i=idx, h=h_val))
    return " | ".join(parts)

# === СТЪПКА 4: Проверка за нестандартни размери ===
def ui_num(value):
    """Размер в см за надпис на екрана - както в документите (262,5), на английски екран - с точка (262.5)."""
    with document_language("en" if ui_lang() == "en" else "bg"):
        return dt_num(value)


def check_element_dimensions(row):
    """
    Проверява дали въведените размери са кратни на стандартните модули на TEKO (5 cm за ширина и височина).
    """
    warnings = []
    h_cm = round(_row_float(row, "height_cm", 300))
    elem_type = str(row.get("type", "wall"))
    name = format_element_label(elem_type, str(row.get("name", "Елемент")))

    # Задължителните размери за типа; празен или 0 (напр. непопълнен от Gemini) - сметката не е вярна
    missing = [t(label) for col, label in REQUIRED_DIMENSIONS.get(elem_type, [])
               if not _row_float(row, col, 0) > 0]
    if missing:
        warnings.append(t("• **{name}**: липсва размер ({missing}) - празен или 0. Попълнете го в таблицата, иначе "
                          "сметката и чертежът не са верни.", name=name, missing=", ".join(missing)))

    if h_cm % 5 != 0:
        warnings.append(t("• **{name}**: Височина {h} cm не е кратна на 5 cm (закръгля се нагоре до 5 cm).",
                          name=name, h=h_cm))

    def board_warning(label, col, default):
        """
        Дължина, некратна на 5 cm: панелите - надолу до 5 cm, остатъкът под 5 cm - дървена дъска
        (само на чертежа). Кратните на 5 (и 5 / 10 / 15 cm в реда - компенсатор TC) - без предупреждение.
        """
        value = _row_float(row, col, default)
        panels = math.floor(round(value, 6) / 5.0) * 5
        board = round(value - panels, 6)
        if board > 0:
            warnings.append(t("• **{name}**: {label} {value} cm не е кратна на 5 cm - панели до {panels} cm + "
                              "дървена дъска {board} cm (само на чертежа, не влиза в сметката и площта).",
                              name=name, label=t(label), value=ui_num(value), panels=ui_num(panels), board=ui_num(board)))

    if elem_type == "column":
        board_warning("Стена A", "l1_cm", 50)
        board_warning("Дебелина стена A", "thickness_cm", 25)
    elif elem_type == "wall":
        board_warning("Дължината", "l1_cm", 500)
    elif elem_type == "l_wall":
        board_warning("Стена A", "l1_cm", 200)
        board_warning("Стена B", "l2_cm", 200)
    elif elem_type == "u_wall":
        board_warning("Стена A", "l1_cm", 200)
        board_warning("Стена B", "l2_cm", 200)
        board_warning("Стена C", "l3_cm", 200)
    elif elem_type == "shaft":
        board_warning("Стена A", "l1_cm", 200)
        board_warning("Стена B", "l2_cm", 200)
        # шахта: една дебелина (стена A), без Стена C и затворени краища - другите полета не се ползват
        unused = [label for col, label in (("l3_cm", "Стена C"), ("thickness2_cm", "Дебелина стена B"),
                                           ("thickness3_cm", "Дебелина стена C"))
                  if _row_float(row, col, None)]
        if unused:
            warnings.append(t("• **{name}**: При шахта не се ползват {fields} - дебелината е „Дебелина стена A“ за "
                              "четирите стени, празна Стена B = квадратна шахта.", name=name,
                              fields=", ".join(t(u) for u in unused)))
    elif elem_type == "t_wall":
        l1_cm = _row_float(row, "l1_cm", 200)
        l2_cm = _row_float(row, "l2_cm", 200)
        # реброто: „Дебелина стена B“, празна = дебелина стена A
        t_cm = _row_float(row, "thickness2_cm", None) or _row_float(row, "thickness_cm", 25)
        # Стена C: от левия край на полката до лявото лице на реброто; празно = реброто е в средата
        l3_cm = _row_float(row, "l3_cm", 0)
        board_warning("Стена A", "l1_cm", 200)
        board_warning("Стена B", "l2_cm", 200)
        if round(l3_cm, 6) % 5 != 0:
            warnings.append(t("• **{name}**: Мястото на реброто (Стена C = {l3} cm) не е кратно на 5 cm.",
                              name=name, l3=ui_num(l3_cm)))
        # от всяка страна на реброто трябва да остане място за IN (10 cm) и поне 5 cm панел
        if l3_cm and (l3_cm - 10 < 5 or l1_cm - l3_cm - t_cm - 10 < 5):
            warnings.append(t("• **{name}**: Реброто на {l3} cm от левия край не оставя място за ъгъл IN (10 cm) и "
                              "поне 5 cm панел от двете страни на полката ({l1} cm) - проверете Стена C.",
                              name=name, l3=ui_num(l3_cm), l1=ui_num(l1_cm)))
        if (not l3_cm and (l1_cm - t_cm) / 2 <= 10) or l2_cm <= 10:
            warnings.append(t("• **{name}**: Страна A ({l1} cm) или B ({l2} cm) е твърде къса за T-стена с дебелина "
                              "{t} cm - проверете Стена A и Стена B.", name=name, l1=ui_num(l1_cm), l2=ui_num(l2_cm), t=ui_num(t_cm)))

    # Правдоподобност (потребителят, 20.11.2026) - само предупреждение, размерите не се сменят:
    # необичайна дебелина или височина, права стена по-къса от дебелината, стена без място за панела до EX
    if elem_type in WALL_THICKNESS_COLUMNS and elem_type != "column":
        n_walls = 3 if elem_type == "t_wall" else WALL_THICKNESS_COLUMNS[elem_type]
        for col, label in list(zip(("thickness_cm", "thickness2_cm", "thickness3_cm"),
                                   ("Дебелина стена A", "Дебелина стена B", "Дебелина стена C")))[:n_walls]:
            value = _row_float(row, col, None)
            if value and not 10 <= value <= 100:
                warnings.append(t("• **{name}**: {label} {value} cm е необичайна (обикновено 10-100 cm) - проверете "
                                  "размера.", name=name, label=t(label), value=ui_num(value)))
    h_raw = _row_float(row, "height_cm", None)
    if h_raw and not 20 <= h_raw <= 1200:
        warnings.append(t("• **{name}**: Височина {h} cm е необичайна (обикновено 20-1200 cm) - проверете размера.",
                          name=name, h=ui_num(h_raw)))
    t1 = _row_float(row, "thickness_cm", None) or _row_float(row, "thickness1_cm", None)
    if elem_type == "wall" and t1:
        length = _row_float(row, "l1_cm", 0)
        if 0 < length < t1:
            warnings.append(t("• **{name}**: Дължината ({l} cm) е по-малка от дебелината ({t} cm) - разменени ли са?",
                              name=name, l=ui_num(length), t=ui_num(t1)))
    if elem_type == "shaft" and t1:   # всяка стена - между два ъгъла: 2 x (дебелина + 10) + поне 5 см панел
        for label, col in (("Стена A", "l1_cm"), ("Стена B", "l2_cm")):
            length = _row_float(row, col, 0)
            if 0 < length < 2 * (t1 + 10) + 5:
                warnings.append(t("• **{name}**: {label} ({l} cm) е твърде къса - до ъглите са нужни {k} cm и поне "
                                  "5 cm панел. Проверете размерите.", name=name, label=t(label), l=ui_num(length),
                                  k=ui_num(2 * (t1 + 10))))
    if elem_type in ("l_wall", "u_wall") and t1:
        t2 = _row_float(row, "thickness2_cm", None) or t1
        t3 = _row_float(row, "thickness3_cm", None) or t1
        if elem_type == "l_wall":   # до EX: дебелината на перпендикулярната стена + 10 (ъгъл IN)
            arms = [("Стена A", "l1_cm", t2 + 10), ("Стена B", "l2_cm", t1 + 10)]
        else:                       # гърбът B - между двата ъгъла
            arms = [("Стена A", "l1_cm", t2 + 10), ("Стена B", "l2_cm", t1 + t3 + 20), ("Стена C", "l3_cm", t2 + 10)]
        for label, col, need in arms:
            length = _row_float(row, col, 0)
            if 0 < length < need + 5:
                warnings.append(t("• **{name}**: {label} ({l} cm) е твърде къса - до ъглите са нужни {k} cm и поне "
                                  "5 cm панел. Проверете размерите.", name=name, label=t(label), l=ui_num(length),
                                  k=ui_num(need)))

    # Размерите са в см - стойност под 10 най-вероятно е въведена в метри (напр. 2.5 вместо 250)
    small = [f"{col} = {row.get(col):g}" for col in LENGTH_COLUMNS
             if pd.notna(pd.to_numeric(row.get(col), errors="coerce")) and 0 < float(row.get(col)) < 10]
    if small:
        warnings.append(t("• **{name}**: {small} - размерите са в **сантиметри**; въведени ли са в метри? "
                          "(напр. 2.5 м = 250 см)", name=name, small=", ".join(small)))

    return warnings

def _row_float(row, key, default):
    val = row.get(key)
    return float(val) if pd.notna(val) and val != "" else default

DEFAULT_HEIGHT_CM = 270

# Размерите в таблицата са в сантиметри
LENGTH_COLUMNS = ["width_cm", "length_cm", "thickness_cm", "l1_cm", "l2_cm", "l3_cm", "height_cm",
                  "thickness1_cm", "thickness2_cm", "thickness3_cm"]

# Размерите, без които елементът не може да се сметне (Стена C на Т-стена е по желание);
# thickness_cm = „Дебелина стена A“ (thickness_to_walls)
REQUIRED_DIMENSIONS = {
    "column": [("thickness_cm", "Дебелина стена A"), ("l1_cm", "Стена A"), ("height_cm", "Височина")],
    "wall": [("thickness_cm", "Дебелина стена A"), ("l1_cm", "Стена A"), ("height_cm", "Височина")],
    "l_wall": [("thickness_cm", "Дебелина стена A"), ("l1_cm", "Стена A"), ("l2_cm", "Стена B"),
               ("height_cm", "Височина")],
    "u_wall": [("thickness_cm", "Дебелина стена A"), ("l1_cm", "Стена A"), ("l2_cm", "Стена B"),
               ("l3_cm", "Стена C"), ("height_cm", "Височина")],
    "t_wall": [("thickness_cm", "Дебелина стена A"), ("l1_cm", "Стена A"), ("l2_cm", "Стена B"),
               ("height_cm", "Височина")],
    "shaft": [("thickness_cm", "Дебелина стена A"), ("l1_cm", "Стена A"), ("height_cm", "Височина")],  # B празна = A
}

# Дебелина стена A / B / C (thickness1_cm ...); общата „Дебелина“ (thickness_cm) не се показва
ARM_THICKNESS_COLUMNS = ("thickness1_cm", "thickness2_cm", "thickness3_cm")
# Стените на всеки тип, за които се показва дебелина (колона и права стена - само A)
WALL_THICKNESS_COLUMNS = {"column": 1, "wall": 1, "l_wall": 2, "t_wall": 2, "u_wall": 3, "shaft": 1}

# Колоните на таблицата по реда на показване; дължината на права стена и колона е в „Стена A“,
# другият размер на колоната - в „Дебелина стена A“; thickness_cm остава в данните (архив, Gemini), скрита
# Тип елемент: в таблицата се виждат имената, в данните (архив, Gemini) остават кодовете
TYPE_LABELS = {"column": "Колона", "wall": "Права стена", "l_wall": "L-стена", "u_wall": "П-стена", "t_wall": "T-стена",
               "shaft": "Шахта"}
TABLE_COLUMNS = ["type", "name", "count", "l1_cm", "thickness1_cm", "l2_cm", "thickness2_cm", "l3_cm",
                 "thickness3_cm", "height_cm", "closed_end_1", "closed_end_2", "closed_end_3", "group"]
# group - „Обединен елемент“ (името; потребителят, 27.11.2026), group_pos - мястото на частта в 3D плана (JSON)
DATA_COLUMNS = TABLE_COLUMNS + ["thickness_cm", "drawing", "group_pos"]

# Чертежи (потребителят, 18.11.2026): всеки разчетен чертеж добавя своите елементи в отделна таблица под
# заглавие „Чертеж N: име на файла“; drawing е името на чертежа, празно - без чертеж (ръчно, стари проекти).
# Сметките (табове 3-6) са за всички чертежи заедно.
TABLE_EDITOR_KEY = "elements_form_editor"

def group_label(name):
    """„Обединен елемент Е1“ (или цялото име - „Асансьорна шахта“) - на езика на документа."""
    return group_title(name)

def group_key(name):
    """За сравнение на имената: „Е1“ и „Обединен елемент Е1“ са едно и също."""
    return group_title(name, GROUP_WORD).lower()

def group_ui(name):
    """Името на обединения елемент на екрана (на езика на интерфейса)."""
    return group_title(name, t(GROUP_WORD))

def drawing_name(value):
    return "" if value is None or (not isinstance(value, str) and pd.isna(value)) else str(value).strip()

def drawing_groups(df):
    """[(име на чертежа, редовете му)] по реда на първата поява; "" - редовете без чертеж."""
    if "drawing" not in df.columns:
        return [("", df)] if len(df) else []
    names = df["drawing"].map(drawing_name)
    return [(name, df[names == name]) for name in dict.fromkeys(names)]

def join_drawing_groups(groups):
    """Обратно в една таблица: чертежите един след друг, всеки ред с името на своя чертеж."""
    parts = []
    for name, part in groups:
        part = part.copy()
        part["drawing"] = name or None
        parts.append(part)
    parts = [p for p in parts if len(p)]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=DATA_COLUMNS)

def known_drawings():
    """Имената на чертежите на проекта по реда на качване: запазените с проекта и тези само в сесията."""
    pid = st.session_state.get("current_project")
    project = st.session_state["projects"].get(pid) or {}
    names = list(project.get("drawings") or {})
    names += [name for (p, name) in st.session_state.get("drawing_files", {}) if p == pid and name]
    return list(dict.fromkeys(names))

def project_drawing_groups(df):
    """
    Чертежите на проекта (потребителят, 11.12.2026 - няколко чертежа в 3D плана): тези от таблицата и качените с
    „➕ Добави нов чертеж“, още без елементи - всеки след чертежа, качен преди него (новите - най-отдолу).
    """
    groups = drawing_groups(df)
    order = known_drawings()
    for name in order:
        if name in [n for n, _part in groups]:
            continue
        before = [n for n in order[:order.index(name)] if n in [g for g, _part in groups]]
        at = [g for g, _part in groups].index(before[-1]) + 1 if before else len(groups)
        groups.insert(at, (name, df.iloc[0:0]))
    return groups

def insert_drawing_group(groups, drawing, part):
    """Елементите на нов чертеж в таблицата - на мястото на чертежа сред разделите на 3D плана (иначе най-отдолу)."""
    names = [n for n, _part in project_drawing_groups(join_drawing_groups(groups))]
    if drawing not in names:
        return groups + [(drawing, part)]
    before = [n for n in names[:names.index(drawing)] if n in [g for g, _p in groups]]
    at = [g for g, _p in groups].index(before[-1]) + 1 if before else 0
    return groups[:at] + [(drawing, part)] + groups[at:]

def drawing_numbers():
    """Номерът на всеки чертеж („Чертеж 2“) - по разделите в 3D плана (и чертежите без елементи)."""
    return {name: i for i, (name, _part) in enumerate(project_drawing_groups(st.session_state["edited_df"]), 1)}

def drawing_file_name(name):
    """Името на файла на чертежа (както е качен) - от сесията или от проекта, без теглене от Drive; "" - няма."""
    file = st.session_state.get("drawing_files", {}).get(drawing_file_key(name))
    if file:
        return file["name"]
    project = st.session_state["projects"].get(st.session_state.get("current_project")) or {}
    return ((project.get("drawings") or {}).get(name) or {}).get("file_name") or ""

def drawing_title(i, name):
    """
    „Чертеж 2: план.pdf“ (i - от 0); с друго име - и файлът: „Чертеж 2: Етаж 2 (план.pdf)“ (потребителят,
    11.12.2026); името „Чертеж 2“ - не два пъти; без чертеж - „Без чертеж (въведени ръчно)“.
    """
    if not name:
        return t("Без чертеж (въведени ръчно)")
    title = name if name == t("Чертеж {i}", i=i + 1) else t("Чертеж {i}: {name}", i=i + 1, name=name)
    file_name = drawing_file_name(name)
    return f"{title} ({file_name})" if file_name and file_name != name else title

def file_suffix(drawing):
    """Името на чертежа за името на файла (без знаците, които Windows не приема)."""
    return "_" + re.sub(r'[\\/:*?"<>|\s]+', "_", drawing).strip("_") if drawing else ""

def rename_drawing_everywhere(dname, new_name, names):
    """
    Чертежът сменя името си: редовете в таблицата, забележките, файлът, местата от Gemini и в 3D плана (и с
    проекта). Грешка (текст) или None.
    """
    new_name = new_name.strip()
    if not new_name or new_name in [n for n in names if n != dname]:
        return t("Името е празно или вече има такъв чертеж.")
    if new_name == dname:
        return None
    df = st.session_state["edited_df"]
    if "drawing" in df.columns:
        df.loc[df["drawing"].map(drawing_name) == dname, "drawing"] = new_name
    notes = st.session_state.get("drawing_notes", {})
    if dname in notes:
        notes[new_name] = notes.pop(dname)
    for store_key in ("drawing_files", "drawing_places"):
        saved = st.session_state.get(store_key, {})
        if drawing_file_key(dname) in saved:
            saved[drawing_file_key(new_name)] = saved.pop(drawing_file_key(dname))
    projects_store.rename_drawing(st.session_state["projects"], st.session_state["current_project"],
                                  dname, new_name)
    reset_table_editors()
    save_current_project()
    st.session_state.pop("floor_pdf_all", None)
    return None

def document_scope(df_calc, key, on_change=None):
    """
    За кои чертежи е файлът (потребителят, 11.12.2026): всички (общ файл) или един. -> (редовете, името на чертежа
    или None - всички). С един чертеж - без избор. Корекциите от таб 3 и тактовете са за целия проект - при един
    чертеж не се прилагат.
    """
    groups = [(name, part) for name, part in drawing_groups(df_calc) if len(part)]
    if len(groups) < 2:
        return df_calc, None
    numbers = drawing_numbers()
    titles = [drawing_title(numbers.get(name, i + 1) - 1, name) for i, (name, _part) in enumerate(groups)]
    options = [None] + list(range(len(groups)))
    choice = st.selectbox(t("За кои чертежи:"), options, key=key, on_change=on_change,
                          format_func=lambda i: t("📚 Всички чертежи (общ файл)") if i is None else titles[i])
    if choice is None or choice >= len(groups):
        return df_calc, None
    st.caption(t("Само за този чертеж - без корекциите на бройките и без тактовете (те са за целия проект)."))
    return groups[choice][1], groups[choice][0] or t("Без чертеж (въведени ръчно)")

def drawing_file_key(drawing):
    return (st.session_state.get("current_project"), drawing)

def keep_drawing_file(drawing, file):
    """Файлът на разчетения чертеж ({name, type, data}) - в сесията, за фона в 3D плана; връща го."""
    st.session_state.setdefault("drawing_files", {})[drawing_file_key(drawing)] = file
    return file

def store_drawing_file(drawing, file):
    """
    Чертежът - и с проекта (потребителят, 30.11.2026): файлът в Google Drive, забележките на AI и местата от
    Gemini - в лист „Чертежи“. Без Drive в secrets - нищо (както преди, само в сесията).
    """
    pid = st.session_state.get("current_project")
    if not projects_store.has_drive() or pid not in st.session_state["projects"]:
        return
    if len(file["data"]) > projects_store.DRIVE_MAX_MB * 1024 * 1024:
        st.warning(t("⚠️ Чертежът „{name}“ е над {mb} MB - не е запазен с проекта (пази се само докато страницата "
                     "е отворена).", name=drawing, mb=projects_store.DRIVE_MAX_MB))
        return
    try:
        with st.spinner(t("Записване на чертежа в Google Drive...")):
            projects_store.save_drawing(st.session_state["projects"], pid, drawing, file["name"], file["type"],
                                        file["data"], notes=st.session_state.get("drawing_notes", {}).get(drawing),
                                        places=st.session_state.get("drawing_places", {}).get(drawing_file_key(drawing)))
        st.success(t("☁️ Чертежът „{name}“ е запазен с проекта в Google Drive.", name=drawing))
    except Exception as exc:  # noqa: BLE001 - чертежът остава в сесията, разчитането не се губи
        st.warning(t("⚠️ Чертежът „{name}“ не можа да се запише в Google Drive: {error}", name=drawing, error=exc))

def drawing_file(drawing):
    """
    Файлът на чертежа за фона: разчетеният в таб 1 (в сесията), качения в момента в таб 1 със същото име или
    запазеният с проекта в Google Drive (веднъж за сесията). None - няма го.
    """
    saved = st.session_state.get("drawing_files", {}).get(drawing_file_key(drawing))
    if saved:
        return saved
    current_upload = st.session_state.get("blueprint_upload")
    if drawing and current_upload is not None and current_upload.name == drawing:
        return {"name": current_upload.name, "type": current_upload.type, "data": current_upload.getvalue()}
    project = st.session_state["projects"].get(st.session_state.get("current_project")) or {}
    info = (project.get("drawings") or {}).get(drawing) if drawing else None
    failed = st.session_state.setdefault("drawing_files_failed", set())
    if not info or drawing_file_key(drawing) in failed:
        return None
    try:
        with st.spinner(t("Зареждане на чертежа от Google Drive...")):
            loaded = projects_store.load_drawing_file(info)
    except Exception as exc:  # noqa: BLE001 - без фон, не се опитва пак в тази сесия
        st.warning(t("⚠️ Чертежът „{name}“ не можа да се зареди от Google Drive: {error}", name=drawing, error=exc))
        loaded = None
    if not loaded:
        failed.add(drawing_file_key(drawing))
        return None
    file = {"name": info["file_name"], "type": info["type"], "data": loaded["data"]}
    st.session_state.setdefault("drawing_files", {})[drawing_file_key(drawing)] = file
    return file

def unique_drawing_name(name, existing):
    """„план.pdf“, а ако го има - „план.pdf (2)“, „план.pdf (3)“ ..."""
    if name not in existing:
        return name
    n = 2
    while f"{name} ({n})" in existing:
        n += 1
    return f"{name} ({n})"

def reset_table_editors():
    """Таблиците на чертежите се показват наново от записаните данни (след смяна на редовете или чертежите)."""
    for key in [k for k in st.session_state if str(k).startswith(TABLE_EDITOR_KEY)]:
        st.session_state.pop(key, None)

def thickness_to_walls(df, migrate=True):
    """
    „Дебелина стена A / B / C“ вместо общата „Дебелина“ (потребителят, 09.11.2026). Празна „Дебелина
    стена B / C“ = като стена A, така че една стойност в A е дебелината на целия елемент; B / C, равни на A,
    се изчистват. Празна A се попълва от общата дебелина (thickness_cm - стари проекти, Gemini), после
    thickness_cm = дебелина стена A - сметките са както досега.
    migrate: стар ред с A, различна от общата - празните B / C са били общата дебелина и я получават
    (при „Запази и Изчисли“ - не: там thickness_cm е старата A, а празните B / C са „като новата A“).
    """
    df = df.copy()
    for col in ARM_THICKNESS_COLUMNS + ("thickness_cm",):
        if col not in df.columns:
            df[col] = None
    common = pd.to_numeric(df["thickness_cm"], errors="coerce")
    t1 = pd.to_numeric(df["thickness1_cm"], errors="coerce")
    t1 = t1.where(t1 > 0, common)
    n_walls = df["type"].map(WALL_THICKNESS_COLUMNS).fillna(1) if "type" in df.columns else 1
    for i, col in enumerate(ARM_THICKNESS_COLUMNS[1:], 2):
        value = pd.to_numeric(df[col], errors="coerce")
        value = value.where(value > 0)
        if migrate:
            old_common = value.isna() & (n_walls >= i) & common.notna() & (common != t1)
            value = value.where(~old_common, common)
        df[col] = value.where(value != t1)
    df["thickness1_cm"] = t1
    df["thickness_cm"] = t1
    return df

def columns_to_cm(df):
    """Стари колони в метри (width_m, height_m ...) -> същите в сантиметри (width_cm, height_cm ...).
    Старата „Дължина“ (length_cm, напр. от Gemini) отива в „Стена A“ (l1_cm),
    старата „Ширина“ на колона (width_cm) - в „Дебелина“ (thickness_cm), ако там е празно или 0."""
    df = df.copy()
    for col_cm in LENGTH_COLUMNS:
        col_m = col_cm[:-3] + "_m"
        if col_m in df.columns:
            meters = pd.to_numeric(df[col_m], errors="coerce") * 100
            df[col_cm] = df[col_cm].fillna(meters) if col_cm in df.columns else meters
            df = df.drop(columns=[col_m])
    # Празна или 0 (Gemini връща 0 за непопълнено поле) се попълва от старата колона
    for old, new in (("length_cm", "l1_cm"), ("width_cm", "thickness_cm")):
        if old not in df.columns:
            continue
        if new in df.columns:
            current = pd.to_numeric(df[new], errors="coerce")
            df[new] = df[new].where(current.fillna(0) != 0, df[old])
        else:
            df[new] = df[old]
        df = df.drop(columns=[old])
    return df

def fill_default_height(df, height_cm):
    """Празната „Височина“ се смята със стандартната височина на етажа; въведената остава."""
    df = df.copy()
    if "height_cm" not in df.columns:
        df["height_cm"] = None
    df["height_cm"] = pd.to_numeric(df["height_cm"], errors="coerce").fillna(height_cm)
    return df

def _row_bool(row, key, default=False):
    val = row.get(key)
    return bool(val) if pd.notna(val) and val != "" else default

CLOSED_END_COLUMNS = ("closed_end_1", "closed_end_2", "closed_end_3")

def _closed_end(row, key):
    """Краищата на стените са затворени по подразбиране; отворен е само край с махната отметка."""
    return _row_bool(row, key, default=True)

def row_to_layout(elem_type, row):
    """Превежда ред от таблицата към разположение на панелите (teko_calculator.layout_element)."""
    h_cm = _row_float(row, "height_cm", 300)
    t_cm = _row_float(row, "thickness_cm", 25)
    closed = {"closed_end_1": _closed_end(row, "closed_end_1"),
              "closed_end_2": _closed_end(row, "closed_end_2")}
    # празна „Дебелина стена B / C“ = дебелина стена A (thickness_cm, thickness_to_walls)
    arms = {col: _row_float(row, col, None) for col in ("thickness1_cm", "thickness2_cm", "thickness3_cm")}

    if elem_type == "column":
        # страна A = „Стена A“ (l1_cm), страна B = „Дебелина стена A“: колона 80x30 - A 80, B 30
        return layout_element("column", h_cm,
                              width_cm=_row_float(row, "l1_cm", 50),
                              length_cm=t_cm)
    elif elem_type == "wall":
        return layout_element("wall", h_cm, length_cm=_row_float(row, "l1_cm", 500),
                              thickness_cm=t_cm, **closed)
    elif elem_type == "l_wall":
        return layout_element("l_wall", h_cm,
                              l1_cm=_row_float(row, "l1_cm", 200),
                              l2_cm=_row_float(row, "l2_cm", 200),
                              thickness_cm=t_cm, thickness1_cm=arms["thickness1_cm"],
                              thickness2_cm=arms["thickness2_cm"], **closed)
    elif elem_type == "u_wall":
        return layout_element("u_wall", h_cm,
                              l1_cm=_row_float(row, "l1_cm", 200),
                              l2_cm=_row_float(row, "l2_cm", 200),
                              l3_cm=_row_float(row, "l3_cm", 200),
                              thickness_cm=t_cm, **arms, **closed)
    elif elem_type == "t_wall":
        return layout_element("t_wall", h_cm,
                              l1_cm=_row_float(row, "l1_cm", 200),
                              l2_cm=_row_float(row, "l2_cm", 200),
                              l3_cm=_row_float(row, "l3_cm", 0),  # мястото на реброто; празно = средата
                              thickness_cm=t_cm, **arms,   # дебелина C - полката вляво от реброто
                              closed_end_3=_closed_end(row, "closed_end_3"), **closed)
    elif elem_type == "shaft":
        # шахта: Стена A, Стена B (празна = квадратна), една дебелина - стена A; външни размери
        return layout_element("shaft", h_cm, l1_cm=_row_float(row, "l1_cm", 200),
                              l2_cm=_row_float(row, "l2_cm", 0), thickness_cm=t_cm)
    return None

def row_layout_key(elem_type, row):
    """Размерите, от които зависи разположението (без броя и името) - еднаквите редове имат един ключ."""
    sizes = ("height_cm", "thickness_cm", "l1_cm", "l2_cm", "l3_cm", "thickness1_cm", "thickness2_cm", "thickness3_cm")
    return ((elem_type,) + tuple(_row_float(row, col, None) for col in sizes)
            + tuple(_closed_end(row, col) for col in CLOSED_END_COLUMNS))

def element_layout(elem_type, row):
    """
    Разположението на реда: част на обединен елемент - общото редене на частите (update_group_plan); при „Редене
    според складовата наличност“ - от плана (stock_layout.py), иначе - алгоритъмът (row_to_layout); отгоре -
    ръчната корекция на панелите от раздел 2 (не за обединените елементи).
    """
    if group_of(row):
        grouped = st.session_state.get("group_plan", {}).get(group_layout_key(elem_type, row))
        if grouped:
            return grouped
        return base_layout(elem_type, row)
    layout = base_layout(elem_type, row)
    swaps, edits = manual_rules(elem_type, row)
    if layout is None or not (swaps or edits):
        return layout
    return manual_panels.apply_all(layout, swaps, edits)[0]

# Ръчна корекция на панелите (раздел 2, потребителят 22.12.2026; логиката - в manual_panels.py): върху реденето по
# склада (с отметката) или по алгоритъма - замени с готови решения (за елемента или целия проект) и в „Разширено“
# ширините по сегменти. Пази се с проекта: project["panels"] = {"swaps": [...], "edits": {ключ: [...]}}; ключът -
# размерите (row_layout_key), еднаквите редове имат една корекция; сменени размери - корекцията се маха.
def stored_panels():
    """Ръчната корекция на панелите на отворения проект: {"swaps": [...], "edits": {ключ на елемента: [...]}}."""
    project = projects_store.get_project(st.session_state.get("projects", {}),
                                         st.session_state.get("current_project"))
    return manual_panels.normalize((project or {}).get("panels"))

def manual_key(elem_type, row):
    """Ключът на елемента за ръчната корекция - размерите (както row_layout_key), като текст."""
    return json.dumps(row_layout_key(elem_type, row), ensure_ascii=False)

def manual_rules(elem_type, row):
    """Ръчната корекция на реда: (замените - за проекта, после за елемента; ширините по сегменти); обединените - без."""
    if group_of(row):
        return [], []
    panels = stored_panels()
    key = manual_key(elem_type, row)
    swaps = ([s for s in panels["swaps"] if s.get("scope") == "*"]
             + [s for s in panels["swaps"] if s.get("scope") == key])
    return swaps, panels["edits"].get(key) or []

def base_layout(elem_type, row):
    """Разположението на реда без общото редене на обединен елемент (склад или алгоритъм)."""
    planned = st.session_state.get("stock_plan", {}).get(row_layout_key(elem_type, row))
    return planned["layout"] if planned else row_to_layout(elem_type, row)

def group_layout_key(elem_type, row):
    """Частта на обединен елемент: групата, мястото ѝ в плана и размерите."""
    pos = row.get("group_pos")
    return (group_of(row), pos if isinstance(pos, str) else "", row_layout_key(elem_type, row))

def group_position(row):
    """Мястото на частта на обединен елемент в 3D плана (колона group_pos, JSON) или None."""
    try:
        pos = json.loads(row.get("group_pos") or "")
        return {"x": float(pos["x"]), "y": float(pos["y"]), "rot": float(pos.get("rot", 0) or 0),
                "mir": bool(pos.get("mir"))}
    except (TypeError, ValueError, KeyError):
        return None

def calc_units(df):
    """
    Единиците за сметките, PDF и офертата: [(група или „“, [(индекс, ред)])] по реда на таблицата - всеки ред
    отделно, частите на обединен елемент - заедно (на мястото на първата си част).
    """
    units, at = [], {}
    for idx, row in df.iterrows():
        g = group_of(row)
        if g and g in at:
            units[at[g]][1].append((idx, row))
            continue
        if g:
            at[g] = len(units)
        units.append((g, [(idx, row)]))
    return units

def update_group_plan(df_calc):
    """
    Обединени елементи - общото редене (потребителят, 27.11.2026, за проверка; floor_plan.group_layouts): край в
    страната на друга част - 2 x IN; страни една след друга по една линия - една страна. В
    st.session_state["group_plan"] по group_layout_key; смята се наново при промяна на таблицата или склада.
    """
    signature = (df_calc.to_json(), repr(st.session_state.get("stock_plan_signature")))
    if st.session_state.get("group_plan_signature") == signature and "group_plan" in st.session_state:
        return
    st.session_state.pop("excel_bytes", None)
    plan = {}
    for group, items in calc_units(df_calc):
        if not group or len(items) < 2:
            continue
        parts = []
        for _, row in items:
            elem_type = str(row.get("type", "wall"))
            try:
                layout = base_layout(elem_type, row)
            except Exception:
                layout = None
            pos = group_position(row)
            if layout is None or pos is None:
                parts = []
                break
            parts.append((group_layout_key(elem_type, row), layout, pos))
        if not parts:
            continue
        try:
            layouts = group_layouts([(layout, pos) for _key, layout, pos in parts])
        except Exception as exc:   # за проверка - частите остават по алгоритъма
            st.warning(t("⚠️ {name}: общото редене не стана ({err}) - частите са редени поотделно.",
                         name=group_ui(group), err=exc))
            continue
        plan.update({key: lay for (key, _l, _p), lay in zip(parts, layouts)})
    st.session_state["group_plan"] = plan
    st.session_state["group_plan_signature"] = signature

def get_element_teko_panels(elem_type, row):
    cnt = int(_row_float(row, "count", 1))
    layout = element_layout(elem_type, row)
    if layout is None:
        return {}
    return count_panels(layout, cnt)

def get_element_accessories(elem_type, row, layout=None):
    cnt = int(_row_float(row, "count", 1))
    layout = layout or element_layout(elem_type, row)
    if layout is None:
        return {}

    h_cm = layout["height_cm"]
    h_levels = layout["height_levels"]
    widths_a = layout["faces"][0]["rows"][0]

    if elem_type == "column":
        dims = layout["dims"]
        acc = calculate_accessories("column", dims["a"], dims["b"], h_cm, widths_a, h_levels, layout=layout)
    elif elem_type == "wall":
        dims = layout["dims"]
        acc = calculate_accessories("wall", dims["length"], dims["t"], h_cm, widths_a, h_levels, layout=layout)
    elif elem_type == "l_wall":
        dims = layout["dims"]
        acc = calculate_accessories("L-образна стена", dims["l1"], dims["l2"], h_cm, widths_a, h_levels, layout=layout)
    elif elem_type == "t_wall":
        dims = layout["dims"]
        # обединен елемент - реброто може да е продължено от страна на друга част
        stem = next((f["length_cm"] for f in layout["faces"] if f["name"] == "B"), dims["l2"])
        acc = calculate_accessories("T-образна стена", dims["l1"], stem, h_cm, widths_a, h_levels, layout=layout)
    elif elem_type == "shaft":
        dims = layout["dims"]
        acc = calculate_accessories("Шахта", dims["l1"], dims["l2"], h_cm, widths_a, h_levels, layout=layout)
    else:
        dims = layout["dims"]
        acc = calculate_accessories("П-образна стена", dims["l1"] + dims["l2"] + dims["l3"], dims["t"], h_cm, widths_a, h_levels, layout=layout)

    res = {}
    for code, qty in acc["bom_summary"].items():
        res[code] = qty * cnt
    return res

# Складова наличност (таб 6): елементите в реда от „1. Наличности.xlsx“ (лист „Складова наличност“).
# Таблицата се редактира в таб 6 и се пази в архива (лист „Наличност“, обща за всички проекти);
# без архив - само докато страницата е отворена. Празен архив - този списък с празна наличност.
# Складът - същите артикули и ред като „Кол. сметка“ в Excel („1. Оферта – софтуер.xlsx“, потребителят 18.11.2026);
# наличността не е в кода - зарежда се от файл („📥 Зареди наличност от файл“, stock_import.py) или се пише в таблицата
STOCK_ITEMS = [(name, "бр") for name, _codes in KSS_ITEMS]
STOCK_COLUMNS = ["Елемент", "Мярка", "Остава"]

def default_stock_df():
    stock_df = pd.DataFrame(STOCK_ITEMS, columns=STOCK_COLUMNS[:2])
    stock_df["Остава"] = pd.Series([None] * len(stock_df), dtype="float")
    return stock_df

def load_stock_once():
    """Наличността от архива - веднъж за сесията (F5 зарежда наново); без архив или празен лист - STOCK_ITEMS."""
    if "stock_df" in st.session_state:
        return
    stock_df, modified = None, None
    try:
        stock_df, modified = projects_store.load_stock()
    except Exception as exc:  # noqa: BLE001 - архивът не е достъпен, таб 6 работи без него
        st.session_state["stock_error"] = f"{type(exc).__name__}: {exc}"
    st.session_state["stock_df"] = stock_df if stock_df is not None else default_stock_df()
    st.session_state["stock_modified"] = modified

def reload_stock():
    """„🔄 Обнови от архива“ (потребителят, 20.11.2026): наличността наново от Google, без F5 - незаписаните
    промени в таблицата се губят."""
    for key in ("stock_df", "stock_error", "stock_modified", "stock_editor", "excel_bytes"):
        st.session_state.pop(key, None)
    load_stock_once()

def store_stock(stock_df):
    """Записва наличността в сесията и в архива; при грешка в архива - съобщение в таб 6."""
    st.session_state["stock_df"] = stock_df.reset_index(drop=True)
    st.session_state.pop("stock_error", None)
    st.session_state.pop("excel_bytes", None)   # колоната „Наличност в склада“ в Excel - наново
    try:
        st.session_state["stock_modified"] = projects_store.save_stock(st.session_state["stock_df"])
    except Exception as exc:  # noqa: BLE001
        st.session_state["stock_error"] = f"{type(exc).__name__}: {exc}"

_LATIN = str.maketrans("АВЕКМНОРСТХ", "ABEKMHOPCTX")  # кирилски букви, които изглеждат като латински

def stock_key(name):
    """
    Общ ключ за името в склада и кода от сметката: „Панел TEKO TK 150/60“ и „TK 150/60 (полегнал)“ -> TK 150/60,
    „Ръкохватка H8 зелени“ -> H8, „Шпилка d12 TR12“ и „Шпилка TR 12“ -> TR12. Без ключ (FP, AC, EС240) - None.
    """
    s = re.sub(r"\s+", "", str(name).upper().translate(_LATIN))
    for pattern, fmt in ((r"TK(\d+)/(\d+)", "TK {}/{}"), (r"TC(\d+)/(\d+)", "TC {}/{}"),
                         (r"(IN|EX)(\d+)", "{}{}"), (r"AW(\d+)", "AW {}"), (r"(TR12)", "{}"),
                         (r"(N12)", "{}"), (r"(PP)", "{}"), (r"H(\d)(?!\d)", "H{}")):
        m = re.search(pattern, s)
        if m:
            return fmt.format(*m.groups())
    return None

def project_requirements(df_calc):
    """
    Нужните бройки за проекта (панели и аксесоари, по броя елементи), събрани по stock_key;
    с корекциите от таб 3 (продадено по-малко - по-малко от склада).
    """
    bom = {}
    for _, row in df_calc.iterrows():
        elem_type = str(row.get("type", "wall"))
        try:
            items = {**get_element_teko_panels(elem_type, row), **get_element_accessories(elem_type, row)}
        except Exception:
            continue  # грешен ред - предупреждението за размерите е в таб 3
        for code, qty in items.items():
            bom[code] = bom.get(code, 0) + qty
    need = {}
    for code, qty in apply_corrections(takt_bom(bom, df_calc)).items():   # тактовете (01.12.2026), после корекциите
        key = stock_key(code)
        if key and qty:
            need[key] = need.get(key, 0) + qty
    return need

# ==========================================
# КОРЕКЦИИ НА БРОЙКИТЕ (таб 3, потребителят 26.11.2026)
# ==========================================
# Общите бройки на проекта (панели и аксесоари) се коригират на ръка - напр. по-малко вертикализатори, защото
# клиентът вече ги има. Реденето и сметките на елементите не се пипат; корекцията е върху общата сметка и
# влиза в теглата в таб 3, „Кол. сметка“ в Excel, общата сметка в PDF и нужното от склада (таб 6).
# Пази се с проекта: {код: [коригиран брой, изчислен брой при корекцията]}.
BOM_PANEL_PREFIXES = ("TK ", "TC ")

def stored_corrections():
    """Корекциите на отворения проект: {код: [коригиран брой, изчислен брой при корекцията]}."""
    project = projects_store.get_project(st.session_state.get("projects", {}),
                                         st.session_state.get("current_project"))
    return dict((project or {}).get("corrections") or {})

def apply_corrections(bom, corrections=None):
    """Сметката {код: брой} с корекциите от таб 3 (коригираният брой вместо изчисления; 0 - изтрит)."""
    corrections = stored_corrections() if corrections is None else corrections
    result = dict(bom)
    for code, (qty, _calc) in corrections.items():
        result[code] = qty
    return {code: qty for code, qty in result.items() if qty}

def corrected_bom():
    """Само коригираните бройки {код: брой} - за Excel (generate_excel)."""
    return {code: qty for code, (qty, _calc) in stored_corrections().items()}

# ==========================================
# ТАКТОВО РЕДЕНЕ (потребителят, 01.12.2026, `reference/screenshots/AI оптимизация.docx`)
# ==========================================
# Елементите - в N такта, приблизително еднакви по кофражна площ; нужното от артикул - най-много в един такт;
# разпределението с най-малко артикули (takt.py). Закрепените единици (на ръка или от AI) не се местят. С отметката
# „Офертата и КСС по тактовете“ - „Кол. сметка“ в Excel, общата сметка в PDF, офертата и нужното от склада.
TAKT_DEFAULT = {"count": 2, "tol": 10, "use": False, "pins": {}}

def stored_takt():
    """Настройките на тактовото редене на отворения проект: {"count", "tol" (%), "use", "pins": {id: такт}}."""
    project = projects_store.get_project(st.session_state.get("projects", {}),
                                         st.session_state.get("current_project"))
    return {**TAKT_DEFAULT, **((project or {}).get("takt") or {})}

def save_takt(settings):
    """Записва настройките с проекта; готовият Excel - наново (Кол. сметка може да е по тактовете)."""
    pid = st.session_state.get("current_project")
    if pid in st.session_state.get("projects", {}):
        projects_store.save_project(st.session_state["projects"], pid, takt=settings)
    st.session_state.pop("excel_bytes", None)

def takt_units(df_calc):
    """
    Единиците за тактовете: всеки брой от реда - отделна (id - от типа, името, размерите и поредния брой, както в
    3D плана), обединен елемент - една. Сметката и площта - за 1 бр. (реденето по алгоритъма). "title" - името на
    езика на документа („Колона К1“, „Обединен елемент Е1“) за Excel „Разпределение на елементите по тактове“.
    """
    units, seen = [], {}
    for group, items in calc_units(df_calc):
        parts = []
        for _, row in items:
            elem_type = str(row.get("type", "wall"))
            one = row.copy()
            one["count"] = 1
            try:
                bom = {**get_element_teko_panels(elem_type, one), **get_element_accessories(elem_type, one)}
                area = element_dims_and_area(elem_type, one)[1]
            except Exception:
                continue   # грешен ред - предупреждението за размерите е в таб 2
            parts.append((row, elem_type, bom, area))
        if not parts:
            continue
        if group:
            bom = {}
            for _row, _type, part_bom, _area in parts:
                for code, qty in part_bom.items():
                    bom[code] = bom.get(code, 0) + qty
            units.append({"id": "group|" + group_key(group), "label": "🔗 " + group_ui(group), "kind": group_ui(group),
                          "area": sum(p[3] for p in parts), "bom": bom, "title": group_label(group)})
            continue
        row, elem_type, bom, area = parts[0]
        name = "" if pd.isna(row.get("name")) else str(row.get("name"))
        base = "|".join([elem_type, name] + [str(_row_float(row, col, "")) for col in
                                             ("l1_cm", "l2_cm", "l3_cm", "thickness_cm", "height_cm")])
        seen[base] = seen.get(base, 0) + 1
        label = name or format_element_label(elem_type, name)
        cnt = int(_row_float(row, "count", 1))
        for k in range(cnt):
            units.append({"id": f"{base}|{seen[base]}|{k}", "label": label + (f" ({k + 1}/{cnt})" if cnt > 1 else ""),
                          "kind": label, "area": area, "bom": bom,
                          "title": format_element_label(elem_type, name)})
    return units

def takt_result(df_calc, settings=None):
    """
    Разпределението: (единиците, {id: такт}, тактовете, нужното {код: брой}, наведнъж {код: брой}). Пресмята се
    само при промяна (таблица, брой тактове, допуск, закрепени) - пази се в сесията.
    """
    settings = settings or stored_takt()
    units = takt_units(df_calc)
    n = int(settings["count"])
    key = json.dumps([[(u["id"], round(u["area"], 4), sorted(u["bom"].items())) for u in units], n,
                      settings["tol"], sorted(settings["pins"].items())], ensure_ascii=False)
    cache = st.session_state.get("takt_cache")
    if cache and cache[0] == key:
        assign = cache[1]
    else:
        assign = takt_mod.optimize(units, n, float(settings["tol"]) / 100.0, settings["pins"])
        st.session_state["takt_cache"] = (key, assign)
    takts, need, at_once = takt_mod.summary(units, assign, n)
    return units, assign, takts, need, at_once

def takt_bom(bom, df_calc):
    """При „Офертата и КСС по тактовете“ - бройките на артикулите по тактовете, иначе - сметката както е."""
    if df_calc.empty or not stored_takt().get("use"):
        return bom
    need = takt_result(df_calc)[3]
    return {code: need.get(code, qty) for code, qty in bom.items()}

def takt_totals(df_calc):
    """Общите бройки по тактовете за „Кол. сметка“ ({код: брой}) или None - без тактове."""
    if df_calc.empty or not stored_takt().get("use"):
        return None
    return takt_result(df_calc)[3]

def takt_offer_area(df_calc):
    """Кофражната площ при тактовете (m²): панелите и компенсаторите TC от нужното; None - без тактове."""
    if df_calc.empty or not stored_takt().get("use"):
        return None
    _units, _assign, takts, need, _at_once = takt_result(df_calc)
    return sum(qty * takt_mod.panel_area_m2(code) for code, qty in need.items()), takts

def bom_item_codes(panels):
    """Артикулите, които могат да се добавят в таблицата Панели (panels=True) или Аксесоари: кодовете от КСС."""
    codes = []
    for name, item_codes in KSS_ITEMS:
        for code in item_codes or [name]:   # FP, AC, Тапа нямат код - по името
            if code.startswith(BOM_PANEL_PREFIXES) == panels and code not in codes:
                codes.append(code)
    return codes

def stock_available():
    """
    Въведената наличност по stock_key: ({ключ: наличност}, всички ключове в склада). Редовете с един ключ
    се събират (H8 зелени + сиви); празна наличност не се брои.
    """
    stock_df = st.session_state.get("stock_df")
    available, listed = {}, set()
    if stock_df is None:
        return available, listed
    for _, row in stock_df.iterrows():
        key = stock_key(row.get("Елемент", ""))
        if not key:
            continue
        listed.add(key)
        qty = pd.to_numeric(row.get("Остава"), errors="coerce")
        if pd.notna(qty):
            available[key] = available.get(key, 0) + float(qty)
    return available, listed

def update_stock_plan(df_calc):
    """
    „Редене според складовата наличност“ (stock_layout.py): разположенията на всички елементи според склада,
    в st.session_state["stock_plan"]; без отметката или без въведена наличност - празно (алгоритъмът).
    Смята се наново само при промяна на таблицата, наличността или отметката.
    """
    on = bool(st.session_state.get("stock_layout_on")) and not df_calc.empty
    stock_df = st.session_state.get("stock_df")
    signature = (df_calc.to_json(), None if stock_df is None else stock_df.to_json()) if on else None
    if st.session_state.get("stock_plan_signature", None) == signature and "stock_plan" in st.session_state:
        return
    st.session_state.pop("excel_bytes", None)  # старият Excel е с другото разположение
    st.session_state["stock_plan_signature"] = signature
    if not on:
        st.session_state["stock_plan"] = {}
        return
    elements, index = [], {}
    for _, row in df_calc.iterrows():
        elem_type = str(row.get("type", "wall"))
        try:
            layout = row_to_layout(elem_type, row)
        except Exception:
            continue  # грешен ред - предупреждението за размерите е в таб 3
        if layout is None:
            continue
        key = row_layout_key(elem_type, row)
        cnt = int(_row_float(row, "count", 1))
        if key in index:   # еднакви редове - един елемент, броят се събира
            elements[index[key]][2] += cnt
        else:
            index[key] = len(elements)
            elements.append([key, layout, cnt])
    available, _ = stock_available()
    st.session_state["stock_plan"] = plan_project([tuple(e) for e in elements], available, stock_key)
    st.session_state["stock_plan_signature"] = signature

def stock_plan_signature(elem_type, row):
    """Разположението на реда според склада (или обединения елемент) и ръчната корекция като текст - за кеша на
    прегледа; без промяна - празно."""
    if group_of(row) and st.session_state.get("group_plan", {}).get(group_layout_key(elem_type, row)):
        layout = element_layout(elem_type, row)
        return repr(([f["name"] for f in layout["faces"]], [f["rows"] for f in layout["faces"]]))
    rules = manual_rules(elem_type, row)
    manual = json.dumps(rules, ensure_ascii=False) if any(rules) else ""
    planned = st.session_state.get("stock_plan", {}).get(row_layout_key(elem_type, row))
    if not planned or not (planned["replaced"] or planned["levels_changed"]):
        return manual
    layout = planned["layout"]
    return repr((layout["height_levels"], [face["rows"] for face in layout["faces"]])) + manual

def show_stock_layout_notes(df_calc):
    """Какво е сменено при „Редене според складовата наличност“ (табове 1 и 3)."""
    if not st.session_state.get("stock_layout_on"):
        return
    plan = st.session_state.get("stock_plan", {})
    if not plan:
        st.info(t("ℹ️ Редене според складовата наличност: няма въведена наличност - панелите са по алгоритъма."))
        return
    names = {}
    for _, row in df_calc.iterrows():
        elem_type = str(row.get("type", "wall"))
        names.setdefault(row_layout_key(elem_type, row), []).append(format_element_label(elem_type, row.get("name", "")))
    lines, short_lines = [], []
    for key, result in plan.items():
        label = ", ".join(names.get(key, []))
        if result["levels_changed"]:
            levels = " + ".join(str(h) for h in result["layout"]["height_levels"])
            lines.append(t("- **{e}**: пренареден по височина - {levels} см", e=label, levels=levels))
        moved = {}
        for old, new, qty in result["replaced"]:
            item = (old, " + ".join(new))
            moved[item] = moved.get(item, 0) + qty
        for (old, new), qty in moved.items():
            lines.append(t("- **{e}**: {old} → {new} ({n} места)", e=label, old=t_item(old), new=t_item(new), n=qty))
        # недостигът, който не стана със замени (21.12.2026: преди тук излизаше „✅ всички са налични“)
        if result["short"]:
            missing = ", ".join(t("{k} - не стигат {n} бр.", k=t_item(k), n=f"{q:g}") for k, q in result["short"].items())
            short_lines.append(t("- **{e}**: {missing}", e=label, missing=missing))
    if lines:
        st.info(t("🔁 Редене според складовата наличност - сменени панели:") + "\n" + "\n".join(lines))
    if short_lines:
        st.warning(t("⚠️ Редене според складовата наличност - не може да се нареди изцяло от склада (няма с какво "
                     "да се заменят):") + "\n" + "\n".join(short_lines))
    short, _missing = stock_shortages(df_calc)
    if any(not k.startswith(BOM_PANEL_PREFIXES) for k, _q, _a in short):
        st.caption(t("Аксесоарите (ригели, ъгли, ръкохватки, шпилки ...) не се заменят - следват панелите."))
    if lines or short_lines:
        return
    if any(k.startswith(BOM_PANEL_PREFIXES) for k, _q, _a in short):
        # замените са по таблицата; обединените елементи и корекциите от таб 3 сменят сметката след тях
        st.info(t("ℹ️ Редене според складовата наличност: по таблицата панелите стигат - недостигът по-долу е от "
                  "обединените елементи или корекциите в таб 3."))
    else:
        st.info(t("✅ Редене според складовата наличност: всички панели по алгоритъма са налични."))

def load_prices_once():
    """Единичните цени (потребителят, 20.11.2026) от архива - веднъж за сесията; без архив - само в сесията."""
    if "prices_df" in st.session_state:
        return
    prices_df, modified = None, None
    try:
        prices_df, modified = projects_store.load_prices()
    except Exception as exc:  # noqa: BLE001 - архивът не е достъпен, Excel е без цени
        st.session_state["prices_error"] = f"{type(exc).__name__}: {exc}"
    st.session_state["prices_df"] = prices_df
    st.session_state["prices_modified"] = modified

def store_prices(prices_df):
    """Записва цените в сесията и в архива (лист „Цени“); готовият Excel се прави наново."""
    st.session_state["prices_df"] = prices_df.reset_index(drop=True)
    st.session_state.pop("prices_error", None)
    st.session_state.pop("excel_bytes", None)
    try:
        st.session_state["prices_modified"] = projects_store.save_prices(st.session_state["prices_df"])
    except Exception as exc:  # noqa: BLE001
        st.session_state["prices_error"] = f"{type(exc).__name__}: {exc}"

def kss_prices():
    """
    Цените за колоната „Ед. Цена“ в „Кол. сметка“ (Excel): {наименование в КСС: цена}. По името, иначе по
    stock_key (първата цена с този код); FP, AC, Тапа нямат код - само по името.
    """
    prices_df = st.session_state.get("prices_df")
    if prices_df is None:
        return {}
    by_name, by_key = {}, {}
    for _, row in prices_df.iterrows():
        price = pd.to_numeric(row.get("Ед. цена"), errors="coerce")
        if pd.notna(price) and price > 0:
            name = " ".join(str(row.get("Елемент", "")).split())
            by_name.setdefault(name, float(price))
            if stock_key(name):
                by_key.setdefault(stock_key(name), float(price))
    result = {}
    for name in [n for n, _codes in KSS_ITEMS]:
        if name in by_name:
            result[name] = by_name[name]
        elif stock_key(name) in by_key:
            result[name] = by_key[stock_key(name)]
    return result

def render_prices_box():
    """„💶 Цени от Excel“ в таб 3 (вариант А, 20.11.2026): цените влизат в колона „Ед. Цена“ на „Кол. сметка“."""
    load_prices_once()
    prices_df = st.session_state.get("prices_df")
    count = 0 if prices_df is None else len(prices_df)
    modified = st.session_state.get("prices_modified")
    if count:
        st.caption(t("💶 Цени в Excel: {n} артикула", n=count) +
                   (t(" (заредени на {d})", d=modified.strftime("%d.%m.%Y %H:%M")) if modified else ""))
    else:
        st.caption(t("💶 Няма заредени цени - колоната „Ед. Цена“ в Excel е празна (попълва се на ръка)."))
    if st.session_state.get("prices_error"):
        st.warning(t("⚠️ Цените не са записани в архива: {error}", error=st.session_state["prices_error"]))
    with st.expander(t("💶 Цени от Excel")):
        uploaded = st.file_uploader(t("Excel с цени („1. Оферта – софтуер.xlsx“ - колони Елемент и Ед. Цена):"),
                                    type=["xlsx"], key="prices_upload")
        if uploaded is not None and st.button(t("📥 Зареди цените"), key="load_prices",
                                              help=t("Заменя всички цени с тези от файла и ги записва - важат за "
                                                     "всички проекти.")):
            try:
                loaded = prices_from_excel(uploaded)
            except Exception as exc:  # noqa: BLE001 - грешен файл
                st.error(t("Файлът не може да се прочете: {error}", error=exc))
            else:
                if loaded.empty:
                    st.error(t("Във файла няма цени под „Ед. Цена“."))
                else:
                    store_prices(loaded)
                    st.success(t("✅ Заредени {n} цени от Excel. Създайте Excel наново.", n=len(loaded)))

def kss_stock():
    """
    Наличността за колоната „Наличност в склада“ в „Кол. сметка“ (Excel): {наименование в КСС: наличност}.
    По името в склада, иначе по stock_key (FP, AC, Тапа нямат код - само по името).
    """
    stock_df = st.session_state.get("stock_df")
    if stock_df is None:
        return {}
    by_name = {}
    for _, row in stock_df.iterrows():
        qty = pd.to_numeric(row.get("Остава"), errors="coerce")
        if pd.notna(qty):
            name = " ".join(str(row.get("Елемент", "")).split())
            by_name[name] = by_name.get(name, 0) + float(qty)
    available, _ = stock_available()
    result = {}
    for name in [n for n, _codes in KSS_ITEMS]:
        if name in by_name:
            result[name] = by_name[name]
        elif stock_key(name) in available:
            result[name] = available[stock_key(name)]
    return result

def stock_need(stock_df, df_calc):
    """„Нужно за проекта“ за всеки ред на склада (по stock_key; без проект или без код - празно)."""
    need = project_requirements(df_calc) if not df_calc.empty else {}
    return [need.get(stock_key(name)) or None for name in stock_df["Елемент"].fillna("")]

def stock_shortages(df_calc):
    """
    Сравнение със складовата наличност: (не стигат [(ключ, нужни, на склад)], няма ги в склада [(ключ, нужни)]).
    Редовете в склада с един ключ се събират (H8 зелени + сиви). Празна наличност не се проверява;
    без нито една въведена наличност - няма предупреждения.
    """
    if st.session_state.get("stock_df") is None or df_calc.empty:
        return [], []
    available, listed = stock_available()
    if not available:
        return [], []
    need = project_requirements(df_calc)
    short = [(k, q, available[k]) for k, q in need.items() if k in available and q > available[k]]
    missing = [(k, q) for k, q in need.items() if k not in listed]
    return short, missing

def show_stock_warnings(df_calc):
    """Предупреждения при недостиг в склада (табове 1, 3 и 6)."""
    short, missing = stock_shortages(df_calc)
    if short:
        lines = [t("- **{k}**: нужни {q} бр., на склад {a} бр. (не стигат {d} бр.)",
                   k=k, q=f"{q:g}", a=f"{a:g}", d=f"{q - a:g}") for k, q, a in short]
        st.warning(t("⚠️ Не стигат в склада (таб „Складова наличност“):") + "\n" + "\n".join(lines))
    if missing:
        lines = [t("- **{k}**: нужни {q} бр.", k=k, q=f"{q:g}") for k, q in missing]
        st.warning(t("⚠️ Няма ги в складовата наличност:") + "\n" + "\n".join(lines))

def element_dims_and_area(elem_type, row):
    """
    Надпис с размерите (в см) и кофражната площ (m²) на реда, умножена по броя елементи.
    Площта е по панелите: ширина x височина на всеки панел и компенсатор TC от разположението
    (с челата); без ъглите EX / IN и без дървената дъска.
    """
    cnt = int(_row_float(row, "count", 1))
    h = _row_float(row, "height_cm", 300)
    t = _row_float(row, "thickness_cm", 25)
    if elem_type not in ("column", "wall", "l_wall", "u_wall", "t_wall", "shaft"):
        return "", 0.0
    panels = element_layout(elem_type, row)
    hp = panel_height_cm(panels)  # H в надписа - височината на панелите (262 -> 265)
    panel_area = sum(sum(widths) * h_val for face in panels["faces"]
                     for h_val, widths in zip(panels["height_levels"], face["rows"])) / 10000.0
    if elem_type in ("l_wall", "u_wall", "t_wall"):
        # с „Дебелина стена A / B / C“: една дебелина (B=30 см) или по стени (стена A дебелина 30 см, ...)
        layout = element_layout(elem_type, row)
        t = layout["dims"]["t1"]
        b_str = f"B={dt_num(t)} см" if thickness_label(layout).startswith(dt("дебелина")) else thickness_label(layout)
    if elem_type == "column":
        w, l = t, _row_float(row, "l1_cm", 50)
        perimeter = 2 * (w + l)
        dim_str = f"{dt_num(l)}x{dt_num(w)} см, H={dt_num(hp)} см"   # A x B, както на чертежа
    elif elem_type == "wall":
        l = _row_float(row, "l1_cm", 500)
        perimeter = 2 * l
        dim_str = f"L={dt_num(l)} см, B={dt_num(t)} см, H={dt_num(hp)} см"
    elif elem_type == "l_wall":
        l1, l2 = _row_float(row, "l1_cm", 200), _row_float(row, "l2_cm", 200)
        perimeter = 2 * (l1 + l2)
        dim_str = f"L={dt_num(l1)}+{dt_num(l2)} см, {b_str}, H={dt_num(hp)} см"
    elif elem_type == "u_wall":
        l1, l2, l3 = _row_float(row, "l1_cm", 200), _row_float(row, "l2_cm", 200), _row_float(row, "l3_cm", 200)
        perimeter = 2 * (l1 + l2 + l3)
        dim_str = f"L={dt_num(l1)}+{dt_num(l2)}+{dt_num(l3)} см, {b_str}, H={dt_num(hp)} см"
    elif elem_type == "t_wall":
        l1, l2 = _row_float(row, "l1_cm", 200), _row_float(row, "l2_cm", 200)
        perimeter = 2 * (l1 + l2)
        offset = t_wall_offset_label(layout)
        dim_str = f"T: A={dt_num(l1)} см, B={dt_num(l2)} см, {offset + ', ' if offset else ''}{thickness_label(layout)}, H={dt_num(hp)} см"
    elif elem_type == "shaft":
        d = panels["dims"]
        perimeter = 2 * (d["l1"] + d["l2"])
        dim_str = f"A={dt_num(d['l1'])} см, B={dt_num(d['l2'])} см, {thickness_label(panels)}, {shaft_inside_label(panels)}, H={dt_num(hp)} см"
    else:
        return "", 0.0
    return dim_str.replace(" см", " " + dt("см")), panel_area * cnt   # мерната единица на езика на документа

DISPLAY_TYPES = {
    "column": "Колона",
    "wall": "Права Стена",
    "l_wall": "L-образна Стена",
    "u_wall": "П-образна Стена",
    "t_wall": "T-образна Стена",
    "shaft": "Шахта",
}

def build_drawing_elements(df):
    """
    Елементите за чертежите (PDF и Excel): наименование, тип, брой, разположение и сметка. Частите на обединен
    елемент (27.11.2026) - една след друга, с името му („Обединен елемент Е1 - П-стена“); първата носи group_head:
    името, частите, общата сметка и местата им в 3D плана (общ изглед в PDF).
    """
    elements = []
    for group, items in calc_units(df):
        start = len(elements)
        for _, row in items:
            elem_type = str(row.get("type", "wall"))
            name = str(row.get("name", "Елемент"))
            layout = element_layout(elem_type, row)
            if layout is None:
                continue
            elem_bom = dict(get_element_teko_panels(elem_type, row))
            for acc_code, acc_qty in get_element_accessories(elem_type, row).items():
                elem_bom[acc_code] = elem_bom.get(acc_code, 0) + acc_qty
            label = format_element_label(elem_type, name)
            elements.append({
                "name": f"{group_label(group)} - {label}" if group else label,
                "wall_type": dt(DISPLAY_TYPES[elem_type]),
                "count": int(_row_float(row, "count", 1)),
                "layout": layout,
                "bom": elem_bom
            })
        if group and len(elements) > start:
            bom = {}
            for elem in elements[start:]:
                for code, qty in elem["bom"].items():
                    bom[code] = bom.get(code, 0) + qty
            part_df = pd.DataFrame([row for _, row in items]).reset_index(drop=True)
            pieces = floor_pieces(part_df)
            positions = {p["id"]: p["group_pos"] for p in pieces if p["group_pos"]}
            elements[start]["group_head"] = {
                "name": group_label(group), "parts": [p["label"] for p in pieces], "bom": bom,
                "pieces": pieces, "positions": default_positions(pieces, positions),
                "size": len(elements) - start}   # в PDF-а - един елемент вместо частите (29.11.2026)
    return elements

# === Преглед на елементите под таблицата ===
@st.cache_data(show_spinner=False, max_entries=300)
def preview_top_png(row_items, plan_sig=""):
    """Изгледът отгоре (PNG) на реда; кешира се по стойностите на реда и разположението според склада."""
    row = dict(row_items)
    elem_type = str(row.get("type", "wall"))
    layout = element_layout(elem_type, row)
    return generate_top_view_buf(layout, format_element_label(elem_type, row.get("name", ""))).getvalue()

@st.cache_data(show_spinner=False, max_entries=300)
def preview_front_png(row_items, plan_sig=""):
    """Изгледът отпред (PNG) на реда; кешира се по стойностите на реда и разположението според склада."""
    row = dict(row_items)
    elem_type = str(row.get("type", "wall"))
    layout = element_layout(elem_type, row)
    return generate_front_view_buf(layout, format_element_label(elem_type, row.get("name", ""))).getvalue()

def preview_counts(elem_type, row):
    """Бройките за реда по групи: панели, ъгли, ригели, вертикализатори, ръкохватки, шпилки."""
    acc = get_element_accessories(elem_type, row)
    def group(word):
        return sum(qty for code, qty in acc.items() if word in code)
    # думите на български - на екрана се превеждат (t)
    return [("панела", sum(get_element_teko_panels(elem_type, row).values())),
            ("ъгли", group("ъгъл")),
            ("ригели", group("Ригел")),
            ("верт.", group("Вертикализатор")),
            ("ръкохватки", group("Ръкохватка")),
            ("шпилки", group("Шпилка"))]

def render_element_preview(idx, row):
    """Сгъваемо поле за един ред: размери, бройки, изглед отгоре и (с отметка) изглед отпред."""
    elem_type = str(row.get("type", "wall"))
    if elem_type not in DISPLAY_TYPES:
        return
    label = format_element_label(elem_type, row.get("name", ""))
    dim_str, _ = element_dims_and_area(elem_type, row)
    cnt = int(_row_float(row, "count", 1))
    ends = CLOSED_END_COLUMNS if elem_type == "t_wall" else CLOSED_END_COLUMNS[:2]
    closed = "" if elem_type in ("column", "shaft") else t(", затворени краища: {n}", n=sum(_closed_end(row, k) for k in ends))
    title = f"{label} · {t(DISPLAY_TYPES[elem_type])} — {t_item(dim_str)}{closed}, {cnt} {t('бр.')}"
    with st.expander(title):
        for w in check_element_dimensions(row):
            st.warning(w)
        row_items = tuple(row.items())
        plan_sig = stock_plan_signature(elem_type, row)
        try:
            counts = preview_counts(elem_type, row)
            top_png = preview_top_png(row_items, plan_sig)
        except Exception as e:
            st.error(t("Елементът не може да се начертае - проверете размерите ({error}).", error=e))
            return
        st.markdown(t("Количества ({n} бр.): ", n=cnt)
                    + " ".join(f":gray-badge[{qty} {t(word)}]" for word, qty in counts))
        st.image(top_png, caption=t("Изглед отгоре"), width=700)
        if st.checkbox(t("Покажи изгледа отпред"), key=f"preview_front_{idx}"):
            st.image(preview_front_png(row_items, plan_sig), caption=t("Изглед отпред"), width=900)

def group_geometry(rows):
    """
    Частите на обединен елемент (редовете му): разположенията (общото редене), елементите в плана, местата им от
    3D плана и страните с буквите (A / A1 ...).
    """
    df = pd.DataFrame(rows).reset_index(drop=True)
    pieces = floor_pieces(df)
    layouts = [element_layout(str(df.iloc[p["row"]].get("type", "wall")), df.iloc[p["row"]]) for p in pieces]
    positions = default_positions(pieces, {p["id"]: p["group_pos"] for p in pieces if p["group_pos"]})
    return layouts, pieces, positions, group_side_letters(layouts, pieces, positions)

@st.cache_data(show_spinner=False, max_entries=100)
def preview_group_png(rows_items, plan_sig=""):
    """
    Изгледът отгоре (PNG) на обединен елемент - частите на местата им от 3D плана, подробно като при другите
    елементи (панели, ъгли, ригели) и с буквите на страните; без вертикализаторите (потребителят, 30.11.2026).
    """
    layouts, pieces, positions, sides = group_geometry([dict(items) for items in rows_items])
    return group_detail_png(layouts, pieces, positions, sides)

@st.cache_data(show_spinner=False, max_entries=100)
def preview_group_front_pngs(rows_items, plan_sig=""):
    """Изгледите отпред (PNG) на обединен елемент - страните с буквите на целия елемент."""
    layouts, _pieces, _positions, sides = group_geometry([dict(items) for items in rows_items])
    return [buf.getvalue() for buf in group_front_bufs(layouts, sides)]

def face_field(elem_type, face):
    """Коя колона на таблицата сменя дължината на страната (face - името ѝ в частта: „A“, „A1 ляво“, „B1 (2)“)."""
    letter = face[:1]
    if elem_type == "column":
        return "Стена A (см)" if letter == "A" else "Дебелина стена A (см)"
    if elem_type == "shaft":
        return "Стена A (см)" if letter in "AC" else "Стена B (см)"
    if elem_type == "t_wall" and face.startswith("A1 ляво"):
        return "Стена C (см)"
    if elem_type == "t_wall" and face.startswith("A1 дясно"):
        return "Стена A (см)"
    return {"A": "Стена A (см)", "B": "Стена B (см)", "C": "Стена C (см)"}.get(letter, "")

def ui_face(name):
    """„A1 ляво“, „Край 1“ на езика на екрана."""
    return " ".join(t(w) if w in ("ляво", "дясно", "среда", "Край") else w for w in str(name).split())

def group_sides_table(rows):
    """
    Страните на обединения елемент - за справка в таблицата (потребителят, 30.11.2026): буквата (както в PDF-а и
    прегледа), дължината на кофража, частта и колоната, с която се сменя. Обща страна (две части по една линия) -
    и двете части.
    """
    layouts, pieces, positions, sides = group_geometry(rows)
    data = []
    for s in sides:
        k, face = s["part"], s["face"]["name"]
        names = [pieces[j]["label"] for j in s["parts"] if j < len(pieces)]
        field = face_field(layouts[k]["type"], face)
        data.append({t("Страна"): ui_face(s["letter"]),
                     t("Дължина на кофража (см)"): ui_num(round(s["length"], 1)),
                     t("Част"): " + ".join(names) + (" " + t("(обща страна)") if len(names) > 1 else ""),
                     t("Сменя се с"): f"{pieces[k]['label']}: {t('страна')} {ui_face(face)} → {t(field)}"
                                      if field else ""})
    return pd.DataFrame(data)

def render_group_preview(group, rows):
    """
    Обединен елемент в прегледа (потребителят, 29.11.2026, снимка „Преразглеждане на елементите“): едно сгъваемо поле
    вместо частите - частите с размерите, общите бройки, изгледът отгоре на целия елемент, изгледите отпред на частите.
    """
    parts = [(idx, row, str(row.get("type", "wall"))) for idx, row in rows.iterrows()]
    labels = [format_element_label(elem_type, row.get("name", "")) for _idx, row, elem_type in parts]
    dims = "; ".join(f"{label} ({t_item(element_dims_and_area(elem_type, row)[0])})"
                     for label, (_idx, row, elem_type) in zip(labels, parts))
    with st.expander(f"🔗 {group_ui(group)} — {dims}, 1 {t('бр.')}"):
        for _idx, row, _type in parts:
            for w in check_element_dimensions(row):
                st.warning(w)
        try:
            totals = {}
            for _idx, row, elem_type in parts:
                for word, qty in preview_counts(elem_type, row):
                    totals[word] = totals.get(word, 0) + qty
            top_png = preview_group_png(tuple(tuple(row.items()) for _idx, row, _type in parts),
                                        repr(st.session_state.get("group_plan_signature")))
        except Exception as e:
            st.error(t("Елементът не може да се начертае - проверете размерите ({error}).", error=e))
            return
        st.markdown(t("Количества ({n} бр.): ", n=1)
                    + " ".join(f":gray-badge[{qty} {t(word)}]" for word, qty in totals.items()))
        st.image(top_png, caption=t("Изглед отгоре"), width=900)
        if st.checkbox(t("Покажи изгледа отпред"), key=f"preview_front_group_{group}_{parts[0][0]}"):
            # страните с буквите на целия елемент - както в PDF-а и изгледа отгоре (30.11.2026)
            for png in preview_group_front_pngs(tuple(tuple(row.items()) for _idx, row, _type in parts),
                                                repr(st.session_state.get("group_plan_signature"))):
                st.image(png, width=900)
            st.caption(t("Изглед отпред"))

def format_element_label(elem_type, name):
    name_str = str(name).strip() if name else ""
    if elem_type == "column":
        return name_str if name_str.lower().startswith("колона") else f"{dt('Колона')} {name_str}".strip()
    elif elem_type == "wall":
        return name_str if name_str.lower().startswith("стена") else f"{dt('Стена')} {name_str}".strip()
    elif elem_type == "l_wall":
        return name_str if (name_str.lower().startswith("l-стена") or name_str.lower().startswith("стена")) else f"{dt('L-стена')} {name_str}".strip()
    elif elem_type == "u_wall":
        return name_str if (name_str.lower().startswith("п-стена") or name_str.lower().startswith("стена")) else f"{dt('П-стена')} {name_str}".strip()
    elif elem_type == "t_wall":
        return name_str if (name_str.lower().startswith("t-стена") or name_str.lower().startswith("стена")) else f"{dt('T-стена')} {name_str}".strip()
    elif elem_type == "shaft":
        return name_str if name_str.lower().startswith("шахта") else f"{dt('Шахта')} {name_str}".strip()
    return name_str

EXTRA_PAGE_MAX_PX = 3500  # страниците след първата - най-много толкова пиксела по дългата страна
PREVIEW_MAX_PX = 1460  # картината на чертежа на екрана - колкото е най-широкото показване в Streamlit

def process_uploaded_file(uploaded_file):
    """Чертежът като списък от изображения: всички страници на PDF, без ограничение на броя (детайлите,
    напр. страничен изглед с височината, често са на следващите страници); първата - 200 dpi."""
    uploaded_file.seek(0)
    if uploaded_file.type == "application/pdf":
        doc = fitz.open(stream=uploaded_file.read(), filetype="pdf")
        images = []
        for i in range(doc.page_count):
            page = doc.load_page(i)
            dpi = 200 if i == 0 else min(200, int(EXTRA_PAGE_MAX_PX * 72 / max(page.rect.width, page.rect.height)))
            pix = page.get_pixmap(dpi=dpi)
            # точките направо в картина (без запис в PNG и отваряне обратно - същите точки, по-бързо)
            images.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
        return images
    else:
        return [Image.open(uploaded_file)]

PDF_DIRECT_MAX_MB = 50      # Gemini приема PDF до 50 MB (над ~18 MB - през File API, в gemini_agent2.py)
PDF_DIRECT_MIN_NUMBERS = 20  # най-малко толкова числа в текстовия слой - иначе е сканиран / кóтите са линии
# Как да се разчете PDF (потребителят, 20.11.2026): автоматично - по текстовия слой; или избрано на ръка
READ_MODES = ["Автоматично", "Като текст (PDF)", "Като картина"]
# моделите за разчитане (потребителят, 24.11.2026, по страницата на Google): 3.1 Pro е само „-preview“,
# 2.5 Pro спира на 01.12.2026; Gemini 4 - нов, за проба
READ_MODELS = ["gemini-3.8-flash", "gemini-3.1-pro-preview", "gemini-3.6-flash", "gemini-4-hydrogen"]

def pdf_for_gemini(uploaded_file, mode="Автоматично"):
    """PDF-ът направо към Gemini (потребителят, 20.11.2026): кóтите от текстовия слой се четат като текст, без
    смаляване на голямата картина. Автоматично - само при текстов слой с числа (плотиран PDF); „Като текст“ -
    винаги; „Като картина“ - никога. Над 50 MB или не PDF - None: страниците като изображения, както преди
    (сканиран / принтиран чертеж, кóти като линии)."""
    if (mode == "Като картина" or uploaded_file.type != "application/pdf"
            or uploaded_file.size > PDF_DIRECT_MAX_MB * 1024 * 1024):
        return None
    uploaded_file.seek(0)
    data = uploaded_file.read()
    if mode == "Като текст (PDF)":
        return data
    numbers = 0
    with fitz.open(stream=data, filetype="pdf") as doc:
        for page in doc:
            numbers += sum(any(ch.isdigit() for ch in word[4]) for word in page.get_text("words"))
            if numbers >= PDF_DIRECT_MIN_NUMBERS:
                return data
    return None

def uploaded_preview(uploaded_file):
    """Първата страница за екрана (смалена до ширината на показване) и броят страници. Прави се веднъж
    за качения файл и се пази, докато е качен - кликовете в таба не рисуват чертежа наново.
    Към Gemini отиват пълните страници от process_uploaded_file."""
    key = (uploaded_file.file_id, uploaded_file.size)
    saved = st.session_state.get("upload_preview")
    if saved and saved[0] == key:
        return saved[1], saved[2]
    uploaded_file.seek(0)
    if uploaded_file.type == "application/pdf":
        doc = fitz.open(stream=uploaded_file.read(), filetype="pdf")
        n_pages = doc.page_count
        pix = doc.load_page(0).get_pixmap(dpi=200)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    else:
        n_pages = 1
        img = Image.open(uploaded_file)
        img.load()
    if img.width > PREVIEW_MAX_PX:  # както st.image смалява сам при всяко показване
        img = img.resize((PREVIEW_MAX_PX, int(img.height * PREVIEW_MAX_PX / img.width)), Image.BILINEAR)
    st.session_state["upload_preview"] = (key, img, n_pages)
    return img, n_pages

def generate_word_offer(client_name, project_name, offer_date, offer_type, price_per_m2, detailed_rows, total_area, subtotal, vat_amount, grand_total):
    doc = docx.Document()
    
    for section in doc.sections:
        section.top_margin = Inches(0.7)
        section.bottom_margin = Inches(0.7)
        section.left_margin = Inches(0.8)
        section.right_margin = Inches(0.8)

    GREEN_COLOR = RGBColor(46, 125, 50)
    BLUE_COLOR = RGBColor(0, 51, 102)
    BLUE_HEX = "003366"

    is_sale = any(w in offer_type.lower() for w in ("покуп", "закуп", "продажба"))

    p_logo = doc.add_paragraph()
    p_logo.paragraph_format.space_before = Pt(0)
    p_logo.paragraph_format.space_after = Pt(2)
    r_logo = p_logo.add_run("TEKO")
    r_logo.bold = True
    r_logo.font.size = Pt(26)
    r_logo.font.color.rgb = GREEN_COLOR

    p_comp = doc.add_paragraph()
    p_comp.paragraph_format.space_after = Pt(12)
    p_comp.paragraph_format.line_spacing = 1.15

    r_comp = p_comp.add_run(dt("ТЕКО България ООД | ЕИК 208141542\n"))
    r_comp.bold = True
    r_comp.font.size = Pt(10.5)
    r_comp.font.color.rgb = BLUE_COLOR

    r_addr = p_comp.add_run(dt(
        "2700 Благоевград, ул. „Ал. Стамболийски” №9, ет. 1\n"
        "www.tekoform.com | e-mail: bulgaria@tekoform.com | тел: +359 879 044 188"
    ))
    r_addr.font.size = Pt(8.5)
    r_addr.font.color.rgb = RGBColor(90, 90, 90)

    p_title = doc.add_paragraph()
    run_title = p_title.add_run(dt("ОФЕРТА\nЗа закупуване на пластмасова кофражна система TEKO") if is_sale
                                else dt("ОФЕРТА\nЗа наемане на пластмасова кофражна система TEKO"))
    run_title.bold = True
    run_title.font.size = Pt(14)
    run_title.font.color.rgb = BLUE_COLOR
    p_title.paragraph_format.space_after = Pt(10)

    p_info = doc.add_paragraph()
    p_info.paragraph_format.line_spacing = 1.25
    p_info.paragraph_format.space_after = Pt(12)
    p_info.add_run(dt("До: ")).bold = True
    p_info.add_run(f"{client_name}\n")
    p_info.add_run(dt("Относно: ")).bold = True
    p_info.add_run(dt("Кофриране на стоманобетонови елементи за обект: „{project}“\n", project=project_name))
    p_info.add_run(dt("Дата: ")).bold = True
    p_info.add_run(f"{offer_date.strftime('%d.%m.%Y')}{dt(' г.')}")

    table = doc.add_table(rows=1, cols=6)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    hdr_cells = table.rows[0].cells
    headers = [dt(h) for h in ("Елемент", "Размери", "Брой", "Площ (m²)", "Ед. цена (€/m²)", "Обща сума (€)")]
    
    for i, header_text in enumerate(headers):
        hdr_cells[i].text = header_text
        set_cell_background(hdr_cells[i], BLUE_HEX)
        p = hdr_cells[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in p.runs:
            run.font.bold = True
            run.font.color.rgb = RGBColor(255, 255, 255)
            run.font.size = Pt(9.5)

    for row_data in detailed_rows:
        row_cells = table.add_row().cells
        row_cells[0].text = str(row_data["Елемент"])
        row_cells[1].text = str(row_data["Размери"])
        row_cells[2].text = f"{row_data['Брой']} {dt('бр.')}"
        row_cells[3].text = f"{row_data['Площ (m²)']:.2f} m²"
        row_cells[4].text = f"{price_per_m2:.2f} €"
        row_cells[5].text = f"{row_data['Обща сума (€)']:.2f} €"
        
        for i, c in enumerate(row_cells):
            p = c.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if i > 0 else WD_ALIGN_PARAGRAPH.LEFT
            for r in p.runs:
                r.font.size = Pt(9)

    doc.add_paragraph().paragraph_format.space_after = Pt(10)

    p_summary = doc.add_paragraph()
    p_summary.paragraph_format.line_spacing = 1.25
    p_summary.paragraph_format.space_after = Pt(12)
    
    p_summary.add_run(dt("Обща кофражна площ: {area} m²\n", area=f"{total_area:.2f}")).bold = True
    p_summary.add_run(dt("Обща стойност за покупка (без ДДС): {value} €\n" if is_sale
                         else "Обща стойност за наем (без ДДС): {value} €\n", value=f"{subtotal:.2f}")).bold = True
    p_summary.add_run(dt("ДДС (20%): {value} €\n", value=f"{vat_amount:.2f}"))
    
    run_total = p_summary.add_run(dt("ОБЩО ЗА ПЛАЩАНЕ: {value} €", value=f"{grand_total:.2f}"))
    run_total.bold = True
    run_total.font.size = Pt(11)
    run_total.font.color.rgb = BLUE_COLOR

    notes_p = doc.add_paragraph()
    notes_p.paragraph_format.space_before = Pt(8)
    notes_p.paragraph_format.space_after = Pt(12)
    notes_p.paragraph_format.line_spacing = 1.15
    
    run_th = notes_p.add_run(dt("Условия на офертата:\n"))
    run_th.bold = True
    run_th.font.color.rgb = BLUE_COLOR

    terms = [
        "1. Всички цени са посочени в евро (€) без включен ДДС.",
        "2. Начин на плащане: 100% авансово плащане при потвърждение на поръчката.",
        "3. Срок за доставка: До 5 работни дни след постъпване на плащането.",
        "4. Гаранция: 12 месеца за фабрични дефекти при спазване на инструкциите за работа.",
        "5. Забележка: В цената не са включени анкери, тапи, кофражно масло и пластмасови тръби.",
        "6. Място на вземане: Склад на фирмата (Транспортът е за сметка на Купувача/Наемателя)."
    ]
    for term in terms:
        r = notes_p.add_run(f"{dt(term)}\n")
        r.font.size = Pt(8.5)

    p_sign = doc.add_paragraph()
    p_sign.paragraph_format.space_before = Pt(8)
    p_sign.add_run(dt("С уважение,\n")).bold = True
    run_sign = p_sign.add_run(dt("Екипът на ТЕКО България ООД\nwww.tekoform.com"))
    run_sign.font.color.rgb = BLUE_COLOR
    run_sign.bold = True

    target_stream = io.BytesIO()
    doc.save(target_stream)
    target_stream.seek(0)
    return target_stream

try:
    api_key = st.secrets.get("GEMINI_API_KEY", "")
except FileNotFoundError:
    # Няма secrets.toml - ключът се въвежда в страничното меню
    api_key = ""

if "blueprint_data" not in st.session_state:
    st.session_state["blueprint_data"] = None
if "used_model" not in st.session_state:
    st.session_state["used_model"] = None

EMPTY_DF = pd.DataFrame(columns=DATA_COLUMNS)

if "edited_df" not in st.session_state:
    st.session_state["edited_df"] = EMPTY_DF.copy()
else:
    # стари колони и обща дебелина (архив, Gemini) -> „Дебелина стена A / B / C“
    st.session_state["edited_df"] = thickness_to_walls(columns_to_cm(st.session_state["edited_df"]))

with st.sidebar:
    st.header(t("⚙️ Настройки"))
    if not api_key:
        api_key = st.text_input(t("Въведете Gemini API Key:"), type="password", key="api_key_input")
    else:
        st.success(t("🔑 API Ключът е зареден!"))
    if app_password() and st.button(t("🚪 Изход"), key="logout",
                                    help=t("Изход от приложението; ако компютърът е запомнен - забравя го.")):
        st.session_state.update(password_correct=False, logged_out=True, clear_login_cookie=True)
        st.rerun()

# === ГОРНА ЛЕНТА И ВИД НА СТРАНИЦАТА „ПРОЕКТИ“ (по снимка 19 в reference/screenshots) ===
language_switch()  # езикът - горе вдясно, над лентата
st.markdown("""
    <style>
    .teko-header {display: flex; align-items: center; gap: 14px; background: #0f1b2d; color: #fff;
                  padding: 14px 22px; border-radius: 10px; margin-bottom: 18px;}
    .teko-logo {background: #fff; width: 42px; height: 42px; border-radius: 8px; display: flex;
                align-items: center; justify-content: center; flex-shrink: 0;}
    .teko-title {font-weight: 800; font-size: 19px; line-height: 1.2;}
    .teko-right {margin-left: auto; color: #a7c9b3; font-size: 13px;}
    .teko-projects-title {font-size: 26px !important; font-weight: 700; color: #0f172a; margin: 0;}
    .teko-right-head {text-align: right;}
    .st-key-new_project button {background: #0b84d8; color: #fff; border: none; font-weight: 600;}
    .st-key-new_project button:hover {background: #0a73bd; color: #fff;}
    .st-key-projects_table {background: #fff; border-radius: 10px; gap: 0;}
    .st-key-projects_head {background: #f8fafc; border-bottom: 1px solid #e5e7eb; padding: 12px 16px;}
    .st-key-projects_head p {color: #475569; font-weight: 700; font-size: 14px;}
    [class*="st-key-prow_"] {border-bottom: 1px solid #eef0f3; padding: 4px 16px;}
    [class*="st-key-prow_"] p {font-size: 14px; color: #1f2937;}
    .teko-mono {font-family: ui-monospace, Consolas, monospace; font-size: 13px; color: #475569;}
    [class*="st-key-open_"] button {padding: 0; justify-content: flex-start; text-align: left;}
    [class*="st-key-open_"] button p {color: #0b6fb8; font-weight: 500; font-size: 15px;}
    [class*="st-key-act_"] {flex-wrap: nowrap;}
    [class*="st-key-dup_"] button p, [class*="st-key-del_"] button p {white-space: nowrap;}
    [class*="st-key-dup_"] button p {color: #475569; font-size: 13px;}
    [class*="st-key-del_"] button p {color: #94a3b8; font-size: 13px;}
    </style>
    <div class="teko-header">
      <div class="teko-logo"><svg width="32" height="26" viewBox="-3 -3 106 83">
        <polygon points="1.5,0 98.5,0 100,1.5 100,17.1 98.5,18.6 69.2,18.6 67.7,20.1 67.7,74.9 66.2,76.4
                         33.2,76.4 31.7,74.9 31.7,20.1 30.2,18.6 1.5,18.6 0,17.1 0,1.5"
                 fill="#0bb81f" stroke="#000" stroke-width="3.5" stroke-linejoin="round"/></svg></div>
      <div class="teko-title">""" + t("ТЕКО Система за кофражно планиране") + """</div>
      <div class="teko-right">""" + t("ТЕКО България ООД") + """</div>
    </div>
""", unsafe_allow_html=True)

# === ПЪРВА СТРАНИЦА: ПРОЕКТИ (архив в Google Sheets; без ключ в secrets - само докато страницата е отворена) ===
@st.cache_resource(show_spinner=False)
def connect_projects_archive():
    """Връзка с таблицата „TEKO Проекти“ (веднъж за приложението); (архив, грешка)."""
    try:
        info = st.secrets.get("gcp_service_account")
        sheet_id = st.secrets.get("PROJECTS_SHEET_ID", "")
    except FileNotFoundError:
        return None, None
    if not info or not sheet_id:
        return None, None
    try:
        return projects_store.connect_google_sheets(info, sheet_id), None
    except Exception as exc:  # noqa: BLE001 - архивът не е достъпен, приложението работи без него
        return None, f"{type(exc).__name__}: {exc}"

archive, archive_error = connect_projects_archive()
projects_store.use_archive(archive)

@st.cache_resource(show_spinner=False)
def connect_drawings_drive():
    """Файловете на чертежите - в Google Drive през Apps Script на потребителя (secrets [google_drive])."""
    try:
        conf = st.secrets.get("google_drive")
    except FileNotFoundError:
        return None
    if not conf or not conf.get("script_url") or not conf.get("key"):
        return None
    return projects_store.AppsScriptDrive(conf["script_url"], conf["key"])

projects_store.use_drive(connect_drawings_drive())

if "projects" not in st.session_state:
    st.session_state["projects"] = {}
if "current_project" not in st.session_state:
    st.session_state["current_project"] = None

STD_HEIGHT_CHOICES = ["270 см", "300 см"]

def open_project(pid):
    """Зарежда проекта в табовете: таблицата с елементите и стандартната височина."""
    project = projects_store.get_project(st.session_state["projects"], pid)
    if project is None:  # друго изпълнение на страницата е обновило списъка от Google преди записа
        st.session_state["open_project_failed"] = True
        return
    st.session_state["current_project"] = pid
    elements = project["elements"]
    st.session_state["edited_df"] = EMPTY_DF.copy() if elements is None else elements.copy()
    for key in ("excel_bytes", "delete_project_id", "drawing_notes", "delete_drawing", "floor_pdf_all"):
        st.session_state.pop(key, None)
    # запазените с проекта чертежи: забележките на AI и местата от Gemini (файлът - при нужда, drawing_file)
    for name, info in (project.get("drawings") or {}).items():
        if info.get("notes"):
            st.session_state.setdefault("drawing_notes", {})[name] = list(info["notes"])
        if info.get("places"):
            st.session_state.setdefault("drawing_places", {})[drawing_file_key(name)] = info["places"]
    reset_table_editors()
    st.session_state["blueprint_data"] = None
    h = project["std_height_cm"]
    st.session_state["std_height_cm"] = h
    st.session_state["stock_layout_on"] = bool(project.get("stock_layout", False))
    choice = f"{h} см"
    if choice in STD_HEIGHT_CHOICES:
        st.session_state["std_height_choice_cm"] = choice
    else:
        st.session_state["std_height_choice_cm"] = "Друга"
        st.session_state["std_height_other_cm"] = h

def save_current_project():
    """Записва таблицата и стандартната височина в отворения проект."""
    pid = st.session_state["current_project"]
    if pid in st.session_state["projects"]:
        projects_store.save_project(st.session_state["projects"], pid,
                                    elements=st.session_state["edited_df"],
                                    std_height_cm=st.session_state.get("std_height_cm", DEFAULT_HEIGHT_CM),
                                    stock_layout=st.session_state.get("stock_layout_on", False))

def close_project():
    save_current_project()
    st.session_state["current_project"] = None

def create_project():
    pid = projects_store.new_project(st.session_state["projects"],
                                     st.session_state.get("new_project_name", ""),
                                     st.session_state.get("new_project_client", ""),
                                     st.session_state.get("new_project_date"),
                                     std_height_cm=DEFAULT_HEIGHT_CM)
    for key in ("new_project_name", "new_project_client", "new_project_date"):
        st.session_state.pop(key, None)
    open_project(pid)

def duplicate_project(pid):
    projects_store.duplicate_project(st.session_state["projects"], pid)

def delete_project(pid):
    projects_store.delete_project(st.session_state["projects"], pid)
    st.session_state.pop("delete_project_id", None)

def render_projects_page():
    _, page, _ = st.columns([1, 6, 1])
    with page:
        col_h, col_new = st.columns([5, 1], vertical_alignment="center")
        col_h.markdown(f'<p class="teko-projects-title">{t("Проекти")}</p>', unsafe_allow_html=True)
        with col_new.container(key="new_project"):
            with st.popover(t("Нов проект"), use_container_width=True):
                st.text_input(t("Име на проекта:"), key="new_project_name")
                st.text_input(t("Клиент:"), key="new_project_client")
                st.date_input(t("Дата:"), key="new_project_date")
                st.button(t("Създай и отвори"), type="primary", on_click=create_project, use_container_width=True)

        if archive_error:
            st.error(t("Архивът в Google не е достъпен ({error}). Проектите се пазят само докато страницата е "
                       "отворена.", error=archive_error))
        elif not projects_store.has_archive():
            st.caption(t("Без архив (няма ключ за Google в secrets): проектите се губят при презареждане."))
        else:
            try:
                projects_store.refresh(st.session_state["projects"])
            except Exception as exc:  # noqa: BLE001
                st.error(t("Списъкът не може да се зареди от Google: {error}", error=exc))

        if st.session_state.pop("open_project_failed", False):
            st.warning(t("Презаредете страницата (F5). Проектът е създаден и записан, но не можа да се отвори "
                         "веднага, защото бутонът „Създай и отвори“ беше натиснат твърде бързо след въвеждането "
                         "на името. Следващия път изчакайте 2-3 секунди, преди да натиснете бутона."))

        rows = projects_store.project_rows(st.session_state["projects"])
        if not rows:
            st.info(t("ℹ️ Няма проекти. Натиснете „Нов проект“."))
            return
        widths = [3.6, 2.8, 1.4, 1.7, 2.3]
        with st.container(border=True, key="projects_table"):
            with st.container(key="projects_head"):
                head = st.columns(widths, vertical_alignment="center")
                for col, title in zip(head, ["Име", "Клиент", "Дата", "Последна промяна"]):
                    col.markdown(t(title))
                head[-1].markdown(f'<p class="teko-right-head">{t("Действия")}</p>', unsafe_allow_html=True)
            for row in rows:
                pid = row["id"]
                with st.container(key=f"prow_{pid}"):
                    c_name, c_client, c_date, c_mod, c_act = st.columns(widths, vertical_alignment="center")
                    actions = c_act.container(horizontal=True, horizontal_alignment="right", gap="small",
                                              key=f"act_{pid}")
                    c_name.button(row["Име"], key=f"open_{pid}", type="tertiary", on_click=open_project, args=(pid,))
                    c_client.markdown(row["Клиент"] or "")
                    c_date.markdown(f'<span class="teko-mono">{row["Дата"]}</span>', unsafe_allow_html=True)
                    c_mod.markdown(f'<span class="teko-mono">{row["Последна промяна"]}</span>',
                                   unsafe_allow_html=True)
                    actions.button(t("Дублирай"), key=f"dup_{pid}", type="tertiary", width="content", on_click=duplicate_project,
                                 args=(pid,))
                    if st.session_state.get("delete_project_id") == pid:
                        actions.button(t("Потвърди"), key=f"delok_{pid}", type="primary", width="content", on_click=delete_project,
                                     args=(pid,),
                                     help=t("Проектът се маха от списъка (в архива остава с отметка „Изтрит“)."))
                    else:
                        actions.button(t("Изтрий"), key=f"del_{pid}", type="tertiary", width="content",
                                     on_click=st.session_state.__setitem__, args=("delete_project_id", pid))

current = projects_store.get_project(st.session_state["projects"], st.session_state["current_project"])
if current is None:
    st.session_state["current_project"] = None
    render_projects_page()
    st.stop()

def rename_current_project(pid):
    """Записва новото име, клиент и дата от „✏️ Промени“."""
    projects_store.rename_project(st.session_state["projects"], pid,
                                  st.session_state.get(f"rename_name_{pid}", ""),
                                  st.session_state.get(f"rename_client_{pid}", ""),
                                  st.session_state.get(f"rename_date_{pid}"))
    for key in (f"rename_name_{pid}", f"rename_client_{pid}", f"rename_date_{pid}"):
        st.session_state.pop(key, None)

col_proj, col_edit, col_back = st.columns([4, 1, 1], vertical_alignment="center")
col_proj.subheader(f"📁 {current['name']}" + (f" · {current['client']}" if current["client"] else ""))
with col_edit.popover(t("✏️ Промени"), use_container_width=True,
                      help=t("Промяна на името на проекта, клиента (възложителя) и датата.")):
    pid = current["id"]
    st.text_input(t("Име на проекта:"), value=current["name"], key=f"rename_name_{pid}")
    st.text_input(t("Клиент (възложител):"), value=current["client"], key=f"rename_client_{pid}")
    st.date_input(t("Дата:"), value=current["date"], key=f"rename_date_{pid}")
    st.button(t("Запази"), type="primary", on_click=rename_current_project, args=(pid,), use_container_width=True)
col_back.button(t("← Проекти"), on_click=close_project, use_container_width=True,
                help=t("Записва таблицата и се връща към списъка с проекти."))

load_stock_once()  # преди табовете - предупрежденията за наличността са и в табове 1 и 3
# номерата - по реда на табовете (26.11.2026); 3D планът - в таб 1 на мястото на таблица 1, таблица 1 - в таб 2
# (потребителят, 29.11.2026), „Таблица с кофражни елементи“ (30.11.2026); спецификацията (стар таб 3) - в таб 2 под
# таблицата, „Тактово редене“ - последен (01.12.2026); заглавията вътре („3.“ ... „7.“) не са преномерирани
tab1, tab2, tab4, tab5, tab6, tab7, tab8 = st.tabs([t(label) for label in (
    "📐 Чертеж и Редактиране",
    "✏️ Таблица с кофражни елементи",
    "📄 PDF Чертежи",
    "📄 Оферта",
    "📦 Складова наличност",
    "🔁 Тактово редене",
    "🪵 Без малки панели",   # потребителят, 14.12.2026 - дъски на свободните краища вместо малки панели
)])

def element_column_config():
    """Колоните на таблицата с елементите (една и съща за всеки чертеж)."""
    return {
        "type": st.column_config.SelectboxColumn(t("Тип елемент"), options=list(TYPE_LABELS), required=True, default="wall", width="auto",
                                                 format_func=lambda code: t(TYPE_LABELS.get(code, code))),
        "name": st.column_config.TextColumn(t("Наименование / Маркировка"), width="auto"),
        "count": st.column_config.NumberColumn(t("Брой"), min_value=1, step=1, default=1, width="auto"),
        "l1_cm": st.column_config.NumberColumn(t("Стена A (см)"), format="%g", width="auto",
                                               help=t("При права стена и колона - дължината")),
        "thickness1_cm": st.column_config.NumberColumn(t("Дебелина стена A (см)"), format="%g", width="auto"),
        "l2_cm": st.column_config.NumberColumn(t("Стена B (см)"), format="%g", width="auto"),
        "thickness2_cm": st.column_config.NumberColumn(t("Дебелина стена B (см)"), format="%g", width="auto",
                                                       help=t("L-, П- и Т-стена; празна = като стена A "
                                                              "(попълва се само когато е различна)")),
        "l3_cm": st.column_config.NumberColumn(t("Стена C (см)"), format="%g", width="auto",
                                               help=t("При Т-стена: от левия край на полката до лявото лице "
                                                      "на реброто; празно = реброто е в средата")),
        "thickness3_cm": st.column_config.NumberColumn(t("Дебелина стена C (см)"), format="%g", width="auto",
                                                       help=t("П-стена; при Т-стена - полката вляво от реброто "
                                                              "(дължината „Стена C“); празна = като стена A "
                                                              "(попълва се само когато е различна)")),
        "height_cm": st.column_config.NumberColumn(t("Височина (см)"), format="%g", width="auto"),
        "closed_end_1": st.column_config.CheckboxColumn(t("Затворен край 1"), default=True, width="auto"),
        "closed_end_2": st.column_config.CheckboxColumn(t("Затворен край 2"), default=True, width="auto"),
        "closed_end_3": st.column_config.CheckboxColumn(t("Затворен край 3 (само T-стена)"), default=True, width="auto"),
        "group": st.column_config.TextColumn(t("🔗 Обединен елемент"), width="auto",
                                             help=t("Частите на един обединен елемент (от таб 2 - „🔗 Обедини“) - "
                                                    "в сметките, PDF, Excel и офертата излизат като един елемент. "
                                                    "Изтрито име - частта става отделен елемент."))
    }

SOURCE_NOTE_PREFIX = "📍 "   # бележка „откъде е елементът“ (source от Gemini) - отделно от забележките

# Двойна проверка (потребителят, 20.11.2026): полетата от сравнението - с имената на колоните в таблицата
DOUBLE_CHECK_LABELS = {"count": "Брой", "l1_cm": "Стена A", "thickness_cm": "Дебелина стена A",
                       "l2_cm": "Стена B", "thickness2_cm": "Дебелина стена B", "l3_cm": "Стена C",
                       "thickness3_cm": "Дебелина стена C", "height_cm": "Височина",
                       "closed_end_1": "Затворен край 1", "closed_end_2": "Затворен край 2",
                       "closed_end_3": "Затворен край 3"}

def double_check_notes(differences):
    """Разликите между двете разчитания (gemini_agent2._compare_readings) - като забележки на AI."""
    def show(value):
        if isinstance(value, bool):
            return t("да") if value else t("не")
        return "-" if value is None else f"{value:g}" if isinstance(value, (int, float)) else str(value)

    if not differences:
        return [t("🔁 Двойна проверка: двете разчитания съвпадат.")]
    notes = []
    for d in differences:
        if d["kind"] == "failed":
            notes.append(t("🔁 Двойната проверка не мина: {error}", error=d.get("error", "")))
        elif d["kind"] == "only_first":
            notes.append(t("🔁 Двойна проверка: {name} е само в първото разчитане (в таблицата е) - проверете го.",
                           name=d["name"]))
        elif d["kind"] == "only_second":
            notes.append(t("🔁 Двойна проверка: {name} е само във второто разчитане (не е в таблицата) - проверете "
                           "чертежа.", name=d["name"]))
        else:
            notes.append(t("🔁 Двойна проверка: {name} - {field}: {first} (в таблицата) / {second} (второ "
                           "разчитане).", name=d["name"], field=t(DOUBLE_CHECK_LABELS.get(d["field"], d["field"])),
                           first=show(d["first"]), second=show(d["second"])))
    return notes

def render_drawing_notes():
    """
    Забележките на AI (противоречия и несигурности в чертежа) - точно над таблица 1, по чертежи, с по-малък шрифт.
    Пазят се докато страницата е отворена.
    """
    notes = st.session_state.get("drawing_notes", {})
    numbers = drawing_numbers()
    shown = [(name, items) for name, items in notes.items() if items and name in numbers]
    if not shown:
        return
    with st.container(key="drawing_notes_box"):
        st.markdown("<style>.st-key-drawing_notes_box [data-testid='stAlert'] p, "
                    ".st-key-drawing_notes_box [data-testid='stAlert'] li {font-size: 13px; line-height: 1.35;}</style>",
                    unsafe_allow_html=True)
        for name, items in shown:
            remarks = [note for note in items if not str(note).startswith(SOURCE_NOTE_PREFIX)]
            sources = [note[len(SOURCE_NOTE_PREFIX):] for note in items if str(note).startswith(SOURCE_NOTE_PREFIX)]
            if remarks:
                st.warning("**" + t("⚠️ Забележки на AI - Чертеж {i}: {name}", i=numbers[name], name=name) + "**\n"
                           + "\n".join(f"- {t(note)}" for note in remarks))   # t() - само TRUNCATED_NOTE
            if sources:   # откъде е всеки елемент (страница, оси) - сгънато, може да са много
                with st.expander(t("📍 Откъде е всеки елемент - Чертеж {i}: {name} ({n})", i=numbers[name],
                                   name=name, n=len(sources))):
                    st.markdown("\n".join(f"- {s}" for s in sources))

def render_uploaded_drawings():
    """
    „Качен чертеж“ (потребителят, 30.11.2026) - под „Качване на чертеж и AI разчитане“, по един ред на чертеж: името
    на файла, размерът, кога е качен и къде е (в Google Drive с проекта или само докато страницата е отворена).
    """
    project = st.session_state["projects"].get(st.session_state.get("current_project")) or {}
    saved = project.get("drawings") or {}
    session_files = st.session_state.get("drawing_files", {})
    numbers = drawing_numbers()   # и чертежите без елементи - по разделите в 3D плана
    names = [name for name in numbers if name]
    names += [name for name in saved if name not in names]
    lines = []
    for name in names:
        i = numbers.get(name, len(numbers) + 1)
        info, file = saved.get(name), session_files.get(drawing_file_key(name))
        if info:
            size, file_name = info.get("size") or 0, info.get("file_name") or name
            where = t("☁️ в Google Drive с проекта")
            when = info["uploaded"].strftime("%d.%m.%Y %H:%M") if info.get("uploaded") else ""
        elif file:
            size, file_name, when = len(file["data"]), file["name"], ""
            where = t("⚠️ само докато страницата е отворена (не е запазен с проекта)")
        else:
            continue
        parts = [f"**{file_name}**", t("Чертеж {i}: {name}", i=i, name=name) if name != file_name
                 else t("Чертеж {i}", i=i), f"{ui_num(round(size / 1024 / 1024, 1))} MB"]
        if when:
            parts.append(t("качен {date}", date=when))
        lines.append("📎 " + " · ".join(parts) + " · " + where)
    if lines:
        st.markdown("**" + t("Качен чертеж") + ":**  \n" + "  \n".join(lines))

def render_drawing_manager(groups):
    """Чертежите в проекта: преименуване и изтриване (с потвърждение). Незаписаните промени в таблиците се губят.
    groups - и чертежите без елементи (качени в 3D плана)."""
    numbers = drawing_numbers()
    with st.expander(t("📄 Чертежи в проекта ({n}) - преименуване и изтриване", n=len(groups))):
        st.caption(t("Първо натиснете „💾 Запази и Изчисли“ - незаписаните промени в таблиците се губят."))
        for i, (dname, part) in enumerate(groups):
            c_name, c_save, c_del = st.columns([4, 1, 1], vertical_alignment="bottom")
            if not dname:   # въведените ръчно - без име, затова само изтриване (потребителят, 23.11.2026)
                c_name.text_input(t("Без чертеж ({n} елемента)", n=len(part)),
                                  value=t("Без чертеж (въведени ръчно)"), disabled=True, key=f"drawing_name_{i}_")
            else:
                new_name = c_name.text_input(t("Чертеж {i} ({n} елемента)", i=numbers.get(dname, i + 1), n=len(part)),
                                             value=dname,
                                             key=f"drawing_name_{i}_{dname}")
            if dname and c_save.button(t("✏️ Преименувай"), key=f"rename_drawing_{i}", use_container_width=True):
                error = rename_drawing_everywhere(dname, new_name, [n for n, _p in groups])
                if error:
                    st.warning(error)
                else:
                    st.rerun()
            if st.session_state.get("delete_drawing") == dname:
                c_del.button(t("Отказ"), key=f"cancel_delete_drawing_{i}", use_container_width=True,
                             on_click=lambda: st.session_state.pop("delete_drawing", None))
                st.warning(t("Да се изтрият ли {n} елемента на „{name}“?", n=len(part),
                             name=dname or t("Без чертеж (въведени ръчно)")))
                if st.button(t("🗑 Да, изтрий чертежа") if dname else t("🗑 Да, изтрий таблицата"),
                             key=f"confirm_delete_drawing_{i}", type="primary"):
                    st.session_state["edited_df"] = join_drawing_groups([g for g in groups if g[0] != dname])
                    st.session_state.get("drawing_notes", {}).pop(dname, None)
                    st.session_state.get("drawing_files", {}).pop(drawing_file_key(dname), None)
                    st.session_state.get("drawing_places", {}).pop(drawing_file_key(dname), None)
                    # и запазеното с проекта (листове „Чертежи“ и „3D план“, файлът - в кошчето на Drive)
                    projects_store.remove_drawing(st.session_state["projects"],
                                                  st.session_state["current_project"], dname or "")
                    st.session_state.pop("delete_drawing", None)
                    reset_table_editors()
                    save_current_project()
                    st.session_state.pop("excel_bytes", None)
                    st.session_state.pop("floor_pdf_all", None)
                    st.rerun()
            elif c_del.button(t("🗑 Изтрий"), key=f"delete_drawing_{i}", use_container_width=True):
                st.session_state["delete_drawing"] = dname
                st.rerun()

# „⏹ Спри разчитането“ (потребителят, 02.12.2026): Gemini разчита във фонова нишка и пише на части; при „Спри“ -
# написаното дотук (целите елементи), запазва се само след „💾 Запази“. Заявката към Google не може да се върне -
# довършва се на заден план и отговорът се изхвърля.
STOPPED_NOTE = ("Разчитането е спряно с „⏹ Спри разчитането“ - в таблицата са само елементите, които Gemini беше "
                "написал дотук; останалите липсват.")

def elapsed_label(seconds):
    """Времето на разчитането: „45 с“, от 60 с - „1 мин 5 с“ (потребителят, 02.12.2026)."""
    minutes, secs = divmod(int(seconds), 60)
    return t("{m} мин {s} с", m=minutes, s=secs) if minutes else t("{s} с", s=secs)

def start_reading(api_key, processed_img, pdf_bytes, model, double_check, drawing, replace_drawing, uploaded_file,
                  floor=None, floor_open=None):
    """Разчитането - във фонова нишка; състоянието - в st.session_state["reading_job"] (остава при презареждане).
    floor / floor_open - от раздела на чертежа в 3D плана (името му и ключът на раздела)."""
    job = {"progress": {"text": "", "model": model}, "stop": threading.Event(), "started": time.monotonic(),
           "drawing": drawing, "replace": replace_drawing, "pdf": bool(pdf_bytes), "double_check": double_check,
           "file": {"name": uploaded_file.name, "type": uploaded_file.type, "data": uploaded_file.getvalue()},
           "result": None, "error": None, "done": False, "stopped": None, "floor": floor, "floor_open": floor_open}
    notes_language = st.session_state.get("lang", "bg")

    def run():   # без st.* - нишката е извън Streamlit
        try:
            job["result"] = analyze_blueprint(processed_img, api_key, model_choice=model,
                                              notes_language=notes_language, pdf_bytes=pdf_bytes,
                                              double_check=double_check, stop=job["stop"], progress=job["progress"])
        except Exception as exc:  # noqa: BLE001 - показва се в render_reading_job()
            job["error"] = exc
        finally:
            job["done"] = True

    threading.Thread(target=run, daemon=True).start()
    st.session_state["reading_job"] = job

def stop_reading():
    """„⏹ Спри разчитането“: нишката спира при следващата част; написаното дотук - за избора „Запази / Изхвърли“."""
    job = st.session_state.get("reading_job")
    if job and not job["done"]:
        job["stop"].set()
        job["stopped"] = partial_answer(job["progress"]["text"])

def apply_reading(job, blueprint_data, used_model):
    """Разчетеният чертеж - в таблицата и в проекта (отделна таблица на чертежа или на мястото на старата)."""
    drawing = job["drawing"]
    st.session_state["blueprint_data"] = blueprint_data
    st.session_state["used_model"] = used_model
    elements_list = blueprint_data.get("elements", [])
    # откъде е всеки елемент - само бележка, не колона (потребителят, 20.11.2026)
    sources = [SOURCE_NOTE_PREFIX + f"{e.get('name') or '?'}: {e.pop('source')}"
               for e in elements_list if isinstance(e, dict) and e.get("source")]
    for e in elements_list:
        if isinstance(e, dict):
            e.pop("source", None)
    # местата в плана - за таб 2 (потребителят, 24.11.2026), не колона
    st.session_state.setdefault("drawing_places", {})[drawing_file_key(drawing)] = [
        {"type": e.get("type"), "name": e.get("name"), "places": e.pop("places", None)}
        for e in elements_list if isinstance(e, dict)]

    df_ai = columns_to_cm(pd.DataFrame(elements_list))
    for col in DATA_COLUMNS:
        if col not in df_ai.columns:
            df_ai[col] = True if col in CLOSED_END_COLUMNS else None
    # затворени краища от Gemini: false - краят опира в друг елемент (отворен);
    # true и null (не се вижда) - затворен, както по подразбиране
    for col in CLOSED_END_COLUMNS:
        df_ai[col] = [str(v).lower() != "false" for v in df_ai[col]]
    df_ai["drawing"] = drawing
    groups = drawing_groups(st.session_state["edited_df"])
    new_part = thickness_to_walls(df_ai)
    if job["replace"] and drawing in [n for n, _part in groups]:   # на мястото на старите елементи на чертежа
        groups = [(n, new_part if n == drawing else part) for n, part in groups]
    else:   # нов чертеж или чертеж без елементи (от 3D плана) - на мястото на раздела му
        groups = insert_drawing_group(groups, drawing, new_part)
    st.session_state["edited_df"] = join_drawing_groups(groups)
    reset_table_editors()
    save_current_project()   # платеното разчитане не се губи при F5
    st.session_state.pop("excel_bytes", None)
    st.session_state.pop("floor_pdf_all", None)
    message = (t("✅ Готово! Разчетено с: **{model}**", model=used_model) + " " +
               t("Чертеж „{name}“: {n} елемента - записани в проекта.", name=drawing, n=len(new_part)) + " " +
               (t("Изпратен като PDF (с текста в него).") if job["pdf"] else
                t("Изпратен като изображения на страниците.")) +
               (" " + t("Качен през File API (голям файл) и изтрит след разчитането.")
                if blueprint_data.get("file_api") else ""))
    st.success(message)
    # противоречия и несигурности в чертежа - потребителят проверява таблицата;
    # показват се точно над таблица 1 (render_drawing_notes)
    notes = list(blueprint_data.get("notes") or [])
    if job["double_check"] and not blueprint_data.get("stopped"):
        notes += double_check_notes(blueprint_data.get("double_check") or [])
    st.session_state.setdefault("drawing_notes", {})[drawing] = notes + sources
    # самият чертеж - за фона в 3D плана (без ново качване) и с проекта в Google Drive (потребителят, 30.11.2026)
    store_drawing_file(drawing, keep_drawing_file(drawing, job["file"]))
    if job.get("floor") is not None:   # от раздела на чертежа в 3D плана - съобщението след презареждането
        st.session_state["floor_read_msg"] = (drawing, message)
        st.session_state.setdefault("floor_open", {})[job["floor_open"]] = True
        st.rerun()

def render_reading_job(floor=None):
    """Текущото разчитане: време и „⏹ Спри разчитането“, докато Gemini пише; после - резултатът в таблицата или
    (след „Спри“) изборът да се запази написаното дотук. floor - разчитане от раздела на този чертеж в 3D плана
    (показва се там, не в „Качване на чертеж и AI разчитане“)."""
    job = st.session_state.get("reading_job")
    if not job or job.get("floor") != floor:
        return
    sfx = "" if floor is None else "_" + job["floor_open"]   # ключовете на бутоните - различни в раздела
    if job["stopped"] is not None:
        data = job["stopped"]
        n = len(data["elements"])
        if not n:
            st.session_state.pop("reading_job", None)
            st.warning(t("⛔ Разчитането е спряно. Gemini още не беше написал нито един елемент - нищо не е записано."))
            return
        st.warning(t("⛔ Разчитането е спряно. Gemini беше написал {n} елемента от чертежа „{name}“ - останалите "
                     "липсват.", n=n, name=job["drawing"]))
        c_keep, c_drop = st.columns(2)
        if c_keep.button(t("💾 Запази разчетените {n} елемента", n=n), type="primary", key="reading_keep" + sfx,
                         use_container_width=True):
            st.session_state.pop("reading_job", None)
            data["notes"] = [STOPPED_NOTE] + data["notes"]
            data["stopped"] = True
            try:
                apply_reading(job, data, job["progress"].get("model"))
            except Exception as e:
                st.error(t("Грешка при анализа: {error}", error=e))
        elif c_drop.button(t("🗑 Изхвърли"), key="reading_drop" + sfx, use_container_width=True):
            st.session_state.pop("reading_job", None)
            st.info(t("Разчетеното е изхвърлено - нищо не е записано."))
        return
    status = st.empty()
    st.button(t("⏹ Спри разчитането"), key="reading_stop" + sfx, on_click=stop_reading, use_container_width=True)
    while not job["done"]:   # клик на „Спри“ (или друг бутон) прекъсва цикъла - разчитането продължава
        written = job["progress"]["text"].count('"type"')
        status.info(t("⏳ Извличане на вертикални кофражни елементи... {time}",
                      time=elapsed_label(time.monotonic() - job["started"]))
                    + (" " + t("Написани елементи: {n}", n=written) if written else ""))
        time.sleep(0.5)
    st.session_state.pop("reading_job", None)
    status.empty()
    if job["error"] is not None:
        st.error(t("Грешка при анализа: {error}", error=job["error"]))
        return
    res = job["result"]
    blueprint_data, used_model = res if isinstance(res, tuple) else (res, None)
    try:
        apply_reading(job, blueprint_data, used_model)
    except Exception as e:
        st.error(t("Грешка при анализа: {error}", error=e))

with tab1:
    st.header(t("1. Избор на начин за въвеждане на елементи"))
    
    input_mode = st.radio(
        t("Изберете режим на работа:"),
        ["🤖 Автоматично разчитане от чертежи", "⌨️ Ръчно въвеждане (Таблица)"],
        format_func=t,
        horizontal=True,
        key="input_mode"
    )

    if input_mode == "🤖 Автоматично разчитане от чертежи":
        st.subheader(t("Качване на чертеж и AI разчитане"))
        uploaded_box = st.container()   # „Качен чертеж“ - попълва се след разчитането (и новия чертеж)
        uploaded_file = st.file_uploader(t("Изберете чертеж (PDF, PNG, JPG):"), type=["pdf", "png", "jpg", "jpeg"],
                                         key="blueprint_upload")

        if uploaded_file:
            col_img, col_actions = st.columns([1, 1])
            with col_img:
                st.subheader(t("🖼️ Преглед на файла"))
                try:
                    preview_img, n_pages = uploaded_preview(uploaded_file)
                    st.image(preview_img, use_container_width=True,
                             caption=t("Качен чертеж") + (t(" - стр. 1 от {n}; към AI отиват всички {n}", n=n_pages)
                                                          if n_pages > 1 else ""))
                    file_ok = True
                except Exception as e:
                    st.error(t("Грешка при зареждането: {error}", error=e))
                    file_ok = False

            with col_actions:
                st.subheader(t("AI Разчитане"))
                
                selected_model = st.selectbox(
                    t("Избери AI модел за разчитане:"),
                    options=READ_MODELS,
                    index=0,
                    help=t("Изберете кой модел на Gemini да анализира чертежа."),
                    key="ai_model"
                )
                read_mode = "Като картина"
                if uploaded_file.type == "application/pdf":
                    read_mode = st.radio(
                        t("Как да се разчете чертежът:"), READ_MODES, format_func=t, horizontal=True,
                        key="read_mode",
                        help=t("Автоматично: плотиран PDF (с текст вътре) - като PDF, кóтите се четат от текста; "
                               "сканиран или принтиран PDF (без текст) - като картини на страниците. Изберете "
                               "на ръка, ако автоматичният избор не е подходящ (напр. кóтите са линии, а не текст)."))
                double_check = st.checkbox(
                    t("🔁 Двойна проверка (разчита чертежа два пъти и сравнява)"), value=False, key="double_check",
                    help=t("Разликите между двете разчитания излизат в забележките на AI - там проверете таблицата. "
                           "Отнема двойно време и изразходва двойно от безплатното ограничение на ключа."))

                # Чертежът се добавя в отделна таблица под таблиците на вече разчетените (18.11.2026);
                # повторно разчитане на същия файл - замяна на елементите му или нов чертеж
                drawing = uploaded_file.name
                existing = [name for name, _part in project_drawing_groups(st.session_state["edited_df"]) if name]
                replace_drawing = False
                if drawing in existing:
                    choice = st.radio(t("Чертеж „{name}“ вече е разчетен в този проект:", name=drawing),
                                      ["Замени елементите му", "Добави като нов чертеж"], format_func=t,
                                      key="drawing_again")
                    replace_drawing = choice == "Замени елементите му"
                    if not replace_drawing:
                        drawing = unique_drawing_name(drawing, existing)
                elif existing:
                    st.caption(t("Елементите ще се добавят като Чертеж {n} под вече разчетените.",
                                 n=len(project_drawing_groups(st.session_state["edited_df"])) + 1))

                if not api_key:
                    st.warning(t("⚠️ Моля, въведете Gemini API Key в страничното меню."))
                else:
                    if st.button(t("🔍 Разчети чертежа с Vision AI"), type="primary", use_container_width=True,
                                 key="read_blueprint", disabled="reading_job" in st.session_state):
                        # пълните страници за Gemini се рисуват само тук, не при всеки клик
                        processed_img = pdf_bytes = None
                        if file_ok:
                            try:
                                # PDF с текстов слой - направо; иначе страниците като изображения
                                pdf_bytes = pdf_for_gemini(uploaded_file, read_mode)
                                if not pdf_bytes:
                                    processed_img = process_uploaded_file(uploaded_file)
                            except Exception as e:
                                st.error(t("Грешка при зареждането: {error}", error=e))
                        if processed_img or pdf_bytes:
                            start_reading(api_key, processed_img, pdf_bytes, selected_model, double_check, drawing,
                                          replace_drawing, uploaded_file)
                render_reading_job()
        else:
            render_reading_job()   # разчитане, пуснато преди файлът да е махнат от полето
        with uploaded_box:
            render_uploaded_drawings()
    else:
        st.subheader(t("⌨️ Ръчно въвеждане и управление в таблицата"))
        st.markdown(t(MANUAL_HELP_BG))

    st.divider()
    floor_box = st.container()     # 3D планът - чертае се, след като таблица 1 (таб 2) е обработена
    ai_box = st.container()        # „💬 Корекции и въпроси с AI“ - под 3D плана
    preview_box = st.container()   # прегледът на елементите - под 3D плана

MANUAL_CELL_LIMIT = 49000   # клетка в Google - до 50 000 знака

MANUAL_ERRORS = {
    "bad": "напишете ширините на панелите, напр. „60 | 60 | 30 | 30“",
    "width": "няма панел с ширина {w} см за този ред (има: {allowed})",
    "sum": "сборът е {s} см, а трябва да е {total} см",
    "tc": "най-много един компенсатор TC в сегмента",
}

def save_manual_panels(panels, message=None):
    """Записва ръчната корекция с проекта; готовите файлове - наново; презарежда цялата страница."""
    if len(json.dumps(panels, ensure_ascii=False)) > MANUAL_CELL_LIMIT:
        st.error(t("❌ Ръчните корекции са твърде много, за да се запазят в архива (над 49 000 знака). Махнете "
                   "корекцията на някой елемент."))
        return
    projects_store.save_project(st.session_state["projects"], st.session_state["current_project"], panels=panels)
    for key in ("excel_bytes", "floor_pdf_all"):
        st.session_state.pop(key, None)
    st.session_state["manual_editor_version"] = st.session_state.get("manual_editor_version", 0) + 1
    if message:
        st.session_state["manual_message"] = message
    st.rerun()

def manual_elements(df_calc):
    """Елементите за ръчна корекция - по ключ (еднаквите редове заедно), без обединените: {ключ: (тип, ред, имена)}."""
    found = {}
    for _, row in df_calc.iterrows():
        if group_of(row):
            continue
        elem_type = str(row.get("type", "wall"))
        try:
            key = manual_key(elem_type, row)
        except Exception:
            continue
        if key in found:
            found[key][2].append(format_element_label(elem_type, row.get("name", "")))
        else:
            found[key] = (elem_type, row, [format_element_label(elem_type, row.get("name", ""))])
    return found

def prune_manual_panels(found):
    """Корекциите на елементи със сменени размери (или изтрити) се махат - сегментите вече са други."""
    panels = stored_panels()
    gone = {key for key in panels["edits"] if key not in found}
    gone |= {s.get("scope") for s in panels["swaps"] if s.get("scope") != "*" and s.get("scope") not in found}
    if not gone:
        return
    panels["edits"] = {k: v for k, v in panels["edits"].items() if k not in gone}
    panels["swaps"] = [s for s in panels["swaps"] if s.get("scope") not in gone]
    projects_store.save_project(st.session_state["projects"], st.session_state["current_project"], panels=panels)
    st.warning(t("⚠️ Ръчната корекция на панелите на {n} елемента е махната - размерите им са сменени или са изтрити.",
                 n=len(gone)))

def manual_row_height(tag):
    """Височината на реда от записа („150“, „15п“ - редът панели 15)."""
    return PANEL_ROW_15 if str(tag).endswith("п") else int(tag)

def manual_codes_text(widths, h):
    """[30, 30] -> „2 x TK 150/30“; [35, 25] -> „TK 150/35 + TK 150/25“."""
    counts = {}
    for w in widths:
        code = t_item(format_panel_code(w, h))
        counts[code] = counts.get(code, 0) + 1
    return " + ".join(f"{n} x {code}" if n > 1 else code for code, n in counts.items())

def manual_swap_text(swap):
    """„TK 150/60 → 2 x TK 150/30 (4 места)“ - замяната с думи."""
    h = manual_row_height(swap["h"])
    old = t_item(format_panel_code(int(swap["w"]), h))
    new = manual_codes_text(swap["new"], h) if swap.get("new") else t("махнат - сегментът е нареден наново")
    places = t("всички места") if swap.get("places") is None else t("до {n} места", n=swap["places"])
    if swap.get("scope") == "*":
        places += ", " + t("във всеки елемент на проекта")
    return f"{old} → {new} ({places})"

def manual_edits_form(key, layout, edits, before_col, panels):
    """„Разширено“: ширините по сегменти в таблица - върху реденето със замените (за редките случаи)."""
    faces = {f["name"]: f for f in layout["faces"]}
    current, _skipped = manual_panels.apply_edits(layout, edits)
    now_rows = {(p["face"], p["r"], p["i"]): p["widths"] for p in manual_panels.editable_rows(current)}
    table = []
    for p in manual_panels.editable_rows(layout):
        face = faces[p["face"]]
        now = now_rows.get((p["face"], p["r"], p["i"]), p["widths"])
        shown = manual_panels.widths_text(manual_panels.display_widths(face, p["i"], now))
        table.append({"face": p["face"], "r": p["r"], "i": p["i"], "h": manual_panels.row_tag(p["h"]),
                      "total": sum(p["widths"]), "shown": shown,
                      t("Страна"): ui_face(p["face"]),
                      t("Ред (см)"): f"{p['r'] + 1}: {int(p['h'])}",
                      t("Сегмент (см)"): ui_num(p["seg"]),
                      before_col: manual_panels.widths_text(manual_panels.display_widths(face, p["i"], p["widths"])),
                      t("Ръчно"): shown})
    version = st.session_state.get("manual_editor_version", 0)
    with st.form(f"manual_form_{version}", border=False):
        edited = st.data_editor(
            pd.DataFrame(table), hide_index=True, use_container_width=True, key=f"manual_editor_{version}",
            column_order=[t("Страна"), t("Ред (см)"), t("Сегмент (см)"), before_col, t("Ръчно")],
            disabled=[t("Страна"), t("Ред (см)"), t("Сегмент (см)"), before_col],
            column_config={t("Ръчно"): st.column_config.TextColumn(t("Ръчно"), help=t(
                "Ширините на панелите отляво надясно, както в изгледа отпред, разделени с „|“."))})
        mirror = st.checkbox(t("↔️ Огледално - същите панели на отсрещната страна (A → A1)"), value=True,
                             key=f"manual_mirror_{version}",
                             help=t("Шпилките минават през фугите между панелите - затова отсрещните страни са "
                                    "огледални. Сменено ръчно и на отсрещната страна - остава както е написано."))
        col_save, col_reset, _col = st.columns([1, 1, 2])
        save_btn = col_save.form_submit_button(t("💾 Обнови и запази"), use_container_width=True,
                                               key="manual_edits_save")
        reset_btn = col_reset.form_submit_button(t("↺ Без ширините по сегменти"), use_container_width=True,
                                                 disabled=not edits, key="manual_edits_reset")
    if reset_btn:
        panels["edits"].pop(key, None)
        save_manual_panels(panels, t("✅ Ширините по сегменти са махнати."))
    if not save_btn:
        return
    # сменените сега (touched) - и огледално на отсрещната страна; другите (kept) остават, освен където огледалното
    # ги покрива
    touched, kept, errors = [], [], []
    for _, r in edited.iterrows():
        face = faces[r["face"]]
        text = str(r[t("Ръчно")] or "").strip()
        widths = manual_panels.parse_widths(text)
        if not text or (widths is not None and widths == manual_panels.parse_widths(r[before_col])):
            continue   # без промяна (празно - както преди корекцията)
        h = layout["height_levels"][int(r["r"])]
        problem = manual_panels.check_widths(widths, h, r["total"])
        if problem:
            code, values = problem
            errors.append(f"- **{r[t('Страна')]}, {t('ред')} {r[t('Ред (см)')]}**: " + t(MANUAL_ERRORS[code], **values))
            continue
        edit = {"face": r["face"], "r": int(r["r"]), "h": r["h"], "i": int(r["i"]),
                "total": int(round(r["total"])), "widths": manual_panels.display_widths(face, int(r["i"]), widths)}
        (kept if widths == manual_panels.parse_widths(r["shown"]) else touched).append(edit)
    if errors:
        st.error(t("❌ Корекцията не е запазена - поправете:") + "\n" + "\n".join(errors))
        return
    new_edits = manual_panels.mirror_edits(layout, touched) if mirror else touched
    places = {(e["face"], e["r"], e["i"]) for e in new_edits}
    new_edits += [e for e in kept if (e["face"], e["r"], e["i"]) not in places]
    if new_edits:
        panels["edits"][key] = new_edits
    else:
        panels["edits"].pop(key, None)
    save_manual_panels(panels, t("✅ Ръчната корекция е запазена - важи за целия проект."))

@st.fragment
def render_manual_panels(df_calc):
    """
    „🔧 Ръчна корекция на панелите“ (раздел 2, под таблицата, не е сгънато; потребителят 22.12.2026): замяна на панел
    с готово решение (по-малки панели със същата ширина или „махни панела“) - за избрания елемент или целия проект, на
    всички или на част от местата; огледално на отсрещната страна. Върху реденето по склада (с отметката) или по
    алгоритъма. В сгънатото „Разширено“ - ширините по сегменти. Отделна част (st.fragment) - изборът не презарежда
    цялата страница; записът - да (сметките в другите табове следват).
    """
    st.subheader(t("🔧 Ръчна корекция на панелите"))
    st.caption(t("Изберете елемент, панела в него и с какво да се замени - програмата предлага само готови решения със "
                 "същата ширина от панелите, които ги има. Срещу всяко място на отсрещната страна (A1) се сменя "
                 "огледално. Замяната е върху реденето по склада (когато е с отметка) или по алгоритъма и важи за "
                 "целия проект - сметките, чертежите, офертата, склада и тактовете; аксесоарите следват. Обединените "
                 "елементи и таб „Без малки панели“ - без замени. Сменени размери на елемента - замените му се махат."))
    message = st.session_state.pop("manual_message", None)
    if message:
        st.success(message)
    if df_calc.empty:
        st.info(t("ℹ️ Въведете елементи в Таб 1 и натиснете 'Запази и Изчисли'."))
        return
    found = manual_elements(df_calc)
    prune_manual_panels(found)
    if not found:
        st.info(t("ℹ️ Няма елементи за ръчна корекция (обединените елементи - без)."))
        return
    panels = stored_panels()

    def label(key):
        elem_type, row, names = found[key]
        dims, _area = element_dims_and_area(elem_type, row)
        own = key in panels["edits"] or any(s.get("scope") == key for s in panels["swaps"])
        return f"{'🔧 ' if own else ''}{', '.join(names)} — {t_item(dims)}"

    keys = list(found)
    if st.session_state.get("manual_element") not in keys:   # сменен или изтрит елемент - първият
        st.session_state.pop("manual_element", None)
    key = st.selectbox(t("Елемент:"), keys, format_func=label, key="manual_element")
    elem_type, row, _names = found[key]
    try:
        base = base_layout(elem_type, row)
    except Exception as exc:  # noqa: BLE001 - грешни размери: предупреждението е под таблицата
        st.error(t("Елементът не може да се начертае - проверете размерите ({error}).", error=exc))
        return
    if base is None:
        return
    swaps, edits = manual_rules(elem_type, row)
    current, skipped, done = manual_panels.apply_all(base, swaps, edits)
    stock_on = bool(st.session_state.get("stock_plan", {}).get(row_layout_key(elem_type, row)))
    before_col = t("По склада") if stock_on else t("По алгоритъма")
    st.markdown(t("**Панели в елемента (за 1 бр.):** ")
                + " ".join(f":gray-badge[{t_item(code)} – {qty} {t('бр.')}]"
                           for code, qty in count_panels(current).items()))

    # --- замяна с готово решение ---
    choices = manual_panels.panel_choices(current)
    if not choices:
        st.info(t("ℹ️ В елемента няма панели за замяна."))
    else:
        available, _listed = stock_available()

        def panel_label(k):
            tag, h, w, n = choices[k]
            return t("{code} - ред {h} см ({n} места)", code=t_item(format_panel_code(w, h)), h=int(h), n=n)

        if st.session_state.get("manual_swap_panel", 0) >= len(choices):
            st.session_state.pop("manual_swap_panel", None)
        col_old, col_new = st.columns(2)
        pick = col_old.selectbox(t("Замени панел:"), range(len(choices)), format_func=panel_label,
                                 key="manual_swap_panel")
        tag, h, w, n = choices[pick]
        options = manual_panels.swap_options(h, w)

        def option_label(k):
            if k == len(options):
                return t("Махни този панел - сегментът се реди наново от другите панели")
            text = manual_codes_text(options[k], h)
            stock = [available.get(stock_key(format_panel_code(x, h))) for x in dict.fromkeys(options[k])]
            if any(v is not None for v in stock):
                text += " " + t("(на склад: {q})", q=" / ".join("–" if v is None else f"{v:g}" for v in stock))
            return text

        if st.session_state.get("manual_swap_new", 0) > len(options):
            st.session_state.pop("manual_swap_new", None)
        new_k = col_new.selectbox(t("С:"), range(len(options) + 1), format_func=option_label, key="manual_swap_new")
        col_scope, col_all, col_n = st.columns([2, 1, 1], vertical_alignment="bottom")
        scope = col_scope.radio(t("За:"), ["element", "project"], horizontal=True, key="manual_swap_scope",
                                format_func=lambda x: t("този елемент") if x == "element"
                                else t("всички елементи в проекта с този панел"))
        everywhere = col_all.checkbox(t("на всички места"), value=True, key="manual_swap_all")
        places = None
        if not everywhere:
            places = int(col_n.number_input(
                t("Колко места") if scope == "element" else t("Колко места във всеки елемент"),
                min_value=1, max_value=n if scope == "element" else 999, value=1, step=1, key="manual_swap_places"))
        if st.button(t("💾 Замени и запази"), type="primary", key="manual_swap_save"):
            swap = {"scope": key if scope == "element" else "*", "h": tag, "w": int(w),
                    "new": options[new_k] if new_k < len(options) else [], "places": places}
            panels["swaps"].append(swap)
            save_manual_panels(panels, t("✅ Замяната е запазена - важи за целия проект: {what}",
                                         what=manual_swap_text(swap)))

    # --- направените замени ---
    if swaps:
        st.markdown(t("**Направени замени** (за този елемент):"))
        for swap, n_done in zip(swaps, done):
            idx = next(i for i, s in enumerate(panels["swaps"]) if s is swap or s == swap)
            col_text, col_del = st.columns([5, 1], vertical_alignment="center")
            note = t("сменени {n} места", n=n_done) if n_done else t("⚠️ няма такъв панел - не е сменено нищо")
            col_text.markdown(f"- {manual_swap_text(swap)} – {note}")
            if col_del.button(t("✖ Махни"), key=f"manual_swap_del_{idx}"):
                panels["swaps"].pop(idx)
                save_manual_panels(panels, t("✅ Замяната е махната."))
        own = [s for s in panels["swaps"] if s.get("scope") == key]
        if own and st.button(t("↺ Махни замените на този елемент"), key="manual_swap_reset"):
            panels["swaps"] = [s for s in panels["swaps"] if s.get("scope") != key]
            save_manual_panels(panels, t("✅ Замените на елемента са махнати - панелите са {how}.",
                                         how=t("по склада") if stock_on else t("по алгоритъма")))
    if skipped:
        st.warning(t("⚠️ {n} от корекциите на този елемент не се прилагат - реденето отдолу е сменено (по склада или "
                     "по височина). Проверете и запазете наново.", n=len(skipped)))

    # --- разликата и изгледите отпред ---
    if any(done) or (edits and len(skipped) < len(edits)):
        one = pd.Series(dict(row, count=1))
        bom_before = {**count_panels(base), **get_element_accessories(elem_type, one, layout=base)}
        bom_after = {**count_panels(current), **get_element_accessories(elem_type, one, layout=current)}
        diff = [{t("Артикул"): t_item(code), before_col: bom_before.get(code, 0), t("Ръчно"): bom_after.get(code, 0),
                 t("Разлика"): bom_after.get(code, 0) - bom_before.get(code, 0)}
                for code in list(bom_before) + [c for c in bom_after if c not in bom_before]
                if bom_before.get(code, 0) != bom_after.get(code, 0)]
        st.markdown(t("**Разлика за 1 бр.** (панели и аксесоари):"))
        if diff:
            st.dataframe(pd.DataFrame(diff), hide_index=True)
        else:
            st.caption(t("Бройките са същите - сменено е само мястото на панелите."))
        name = format_element_label(elem_type, row.get("name", ""))
        col_b, col_a = st.columns(2)
        col_b.image(generate_front_view_buf(base, name).getvalue(), caption=before_col, use_container_width=True)
        col_a.image(generate_front_view_buf(current, name).getvalue(), caption=t("С ръчната корекция"),
                    use_container_width=True)

    with st.expander(t("⚙️ Разширено - ширините по сегменти (за редките случаи)")):
        st.caption(t("Ширините на всеки сегмент отляво надясно, както в изгледа отпред (напр. „60 | 60 | 30 | 30“). "
                     "Сборът остава същият, панелите - само такива, каквито има за реда. Прилага се след замените."))
        after_swaps = manual_panels.apply_all(base, swaps, [])[0]
        manual_edits_form(key, after_swaps, edits, before_col, panels)

with tab2:
    st.header(t("2. Таблица с кофражни елементи"))
    st.subheader(t("📏 Стандартна височина на етажа"))
    std_choice = st.radio(
        t("Стандартна височина за всички елементи:"),
        ["270 см", "300 см", "Друга"],
        format_func=t,
        index=0,
        horizontal=True,
        key="std_height_choice_cm"
    )
    if std_choice == "Друга":
        std_height = st.number_input(t("Височина (см):"), min_value=60, max_value=1200, value=DEFAULT_HEIGHT_CM,
                                     step=10, key="std_height_other_cm")
    else:
        std_height = int(std_choice.split()[0])
    st.session_state["std_height_cm"] = std_height
    st.caption(t("Елементите с празна „Височина (см)“ в таблицата се смятат с {h} см. Височината, въведена в "
                 "таблицата, остава с предимство.", h=std_height))
    if st.button(t("↕️ Приложи {h} см към всички редове", h=std_height), key="apply_std_height",
                 help=t("Записва стандартната височина във всички редове на таблицата, включително разчетените от "
                        "чертежа. Незапазените промени в таблицата се губят - първо натиснете „Запази и Изчисли“.")):
        df_all = st.session_state["edited_df"].copy()
        if df_all.empty:
            st.info(t("ℹ️ Таблицата е празна - няма редове за промяна."))
        else:
            df_all["height_cm"] = std_height
            st.session_state["edited_df"] = df_all
            reset_table_editors()  # таблиците се показват наново с новите височини
            st.success(t("✅ Височина {h} см е записана в {n} реда.", h=std_height, n=len(df_all)))

    st.checkbox(t("📦 Редене според складовата наличност"), key="stock_layout_on", on_change=save_current_project,
                help=t("Панелите се редят по алгоритъма. Когато някой панел не стига в склада (таб „Складова "
                       "наличност“), той се заменя с най-малко по-малки налични панели в същия ред; ако няма по-малки - "
                       "сегментът се реди наново от наличните (и по-големи) панели; ако и така не стига - елементът се "
                       "пренарежда по височина (напр. 300 = 120 + 120 + 60). Когато не може изцяло - частично, с най-малък "
                       "недостиг. Най-големите елементи вземат от склада първи. Аксесоарите не се заменят. "
                       "Отметката се пази в проекта."))
    render_drawing_notes()   # забележките на AI - точно над таблица 1
    st.subheader(t("✏️ Таблица с кофражни елементи"))
    
    st.markdown("""
        <style>
        [data-testid="stDataEditor"] th div {
            font-size: 11.5px !important;
            white-space: normal !important;
            overflow: visible !important;
        }
        </style>
    """, unsafe_allow_html=True)

    groups = drawing_groups(st.session_state["edited_df"]) or [("", st.session_state["edited_df"])]
    named = any(name for name, _part in groups)
    all_groups = project_drawing_groups(st.session_state["edited_df"])   # и качените в 3D плана без елементи
    if any(name for name, _part in all_groups):
        render_drawing_manager([g for g in all_groups if g[0] or len(g[1])])
    numbers = drawing_numbers()
    side_tables = []   # (контейнер, частите) - страните на обединените елементи
    with st.form("manual_elements_form"):
        edited_groups, merged = [], []
        for i, (dname, part) in enumerate(groups):
            if named:   # отделна таблица за всеки чертеж, под заглавие
                title = (t("📄 Чертеж {i}: {name}", i=numbers.get(dname, i + 1), name=dname) if dname
                         else t("📄 Без чертеж (въведени ръчно)"))
                st.markdown(f"#### {title}")
                st.caption(t("{n} елемента", n=len(part)))
            # „Обединен елемент“ - текст (празната колона pandas я пази като число и редакторът не я пуска)
            # (и при празна таблица - празен списък pandas го прави float, затова изрично текст)
            part = part.assign(group=pd.Series([group_of({"group": v}) for v in part.get("group", [None] * len(part))],
                                               index=part.index, dtype="string"))
            # частите на обединените елементи - в отделния раздел под таблиците (потребителят, 29.11.2026)
            in_group = part["group"].fillna("").str.strip() != ""
            for gname in dict.fromkeys(part.loc[in_group, "group"]):
                merged.append((i, dname, gname, part[part["group"] == gname]))
            edited = st.data_editor(
                part[~in_group],
                num_rows="delete",  # нов ред - само с „➕ Добави елемент“, без „+“ под всяка колона
                column_config=element_column_config(),
                column_order=TABLE_COLUMNS,
                hide_index=True,
                use_container_width=True,
                key=f"{TABLE_EDITOR_KEY}_{i}"
            )
            edited_groups.append((dname, [edited]))
        if merged:   # всеки обединен елемент - сгънато поле с частите му (дължини, дебелини ...)
            st.markdown("#### " + t("🔗 Обединени елементи"))
            st.caption(t("Частите на всеки обединен елемент - за промяна на дължините и дебелините. Изтрито име в "
                         "„🔗 Обединен елемент“ - частта става отделен елемент. Местата на частите - в 3D плана "
                         "(таб 1)."))
            all_groups = {group_key(g) for _i, _d, g, _p in merged}
            for j, (i, dname, gname, gpart) in enumerate(merged):
                title = t("🔗 {name} - {n} части", name=group_ui(gname), n=len(gpart))
                if named:
                    title += " | " + (t("Чертеж {i}: {name}", i=i + 1, name=dname) if dname
                                      else t("Без чертеж (въведени ръчно)"))
                with st.expander(title):
                    # името - цялото (потребителят, 30.11.2026), напр. „Асансьорна шахта“; важи за всички части
                    new_gname = (st.text_input(t("Име на обединения елемент"), value=group_title(gname, GROUP_WORD),
                                               key=f"group_name_{j}_{gname}",
                                               help=t("Цялото име се сменя - напр. „Асансьорна шахта“ вместо "
                                                      "„Обединен елемент Е1“. Важи след „💾 Запази и Изчисли“."))
                                 or "").strip()
                    edited = st.data_editor(gpart, num_rows="delete", column_config=element_column_config(),
                                            column_order=TABLE_COLUMNS, hide_index=True, use_container_width=True,
                                            key=f"{TABLE_EDITOR_KEY}_g{j}")
                    # страните A, A1, B ... - както в PDF-а и прегледа; чертаят се в края на файла
                    # (render_side_tables - ползва floor_pieces и общото редене)
                    side_tables.append((st.container(), gpart))
                if new_gname and group_key(new_gname) != group_key(gname):
                    if group_key(new_gname) in all_groups - {group_key(gname)}:
                        st.warning(t("Името „{name}“ вече е заето - обединеният елемент остава „{old}“.",
                                     name=new_gname, old=group_ui(gname)))
                    else:
                        group_col = edited["group"].astype(object)
                        edited = edited.assign(group=group_col.where(group_col != gname, new_gname))
                edited_groups[i][1].append(edited)
        # редовете - пак в реда на таблицата (индексът е от записаните данни)
        edited_groups = [(dname, pd.concat(parts).sort_index(kind="stable")) for dname, parts in edited_groups]

        # „Към кой чертеж?“ - съществуващите таблици, „Без чертеж“ (и когато я няма - създава се) и нова таблица
        # с име (потребителят, 23.11.2026); формата не презарежда при избор, затова името е винаги видимо
        drawing_options = list(range(len(groups)))
        if all(name for name, _part in groups):
            drawing_options.append("manual")
        drawing_options.append("new")
        col_new_type, col_drawing, col_new_name, col_add = st.columns([2, 2, 2, 1], vertical_alignment="bottom")
        target = col_drawing.selectbox(
            t("Към кой чертеж?"), options=drawing_options, index=len(groups) - 1,
            format_func=lambda i: (t("➕ Нова таблица…") if i == "new"
                                   else t("Без чертеж (въведени ръчно)") if i == "manual" or not groups[i][0]
                                   else t("Чертеж {i}: {name}", i=numbers.get(groups[i][0], i + 1),
                                          name=groups[i][0])),
            key="new_element_drawing")
        new_table_name = col_new_name.text_input(
            t("Име на новата таблица"), placeholder=t("напр. Етаж 2 - ръчно"), key="new_table_name",
            help=t("Само при „➕ Нова таблица…“ в „Към кой чертеж?“."))
        new_type = col_new_type.selectbox(t("Какъв елемент да се добави?"), options=list(TYPE_LABELS), index=None,
                                          format_func=lambda code: t(TYPE_LABELS.get(code, code)),
                                          placeholder=t("Изберете тип елемент"), key="new_element_type")
        new_table_name = (new_table_name or "").strip()
        add_btn = col_add.form_submit_button(t("➕ Добави елемент"), use_container_width=True,
                                             help=t("Записва таблицата и добавя нов ред от избрания тип "
                                                    "(1 бр., затворени краища)."), key="add_element")
        submit_btn = st.form_submit_button(t("💾 Запази и Изчисли"), type="primary", use_container_width=True,
                                           key="save_table")
        if add_btn and new_type is None:
            st.warning(t("Изберете тип елемент и натиснете отново „➕ Добави елемент“."))
        elif add_btn and target == "new" and (not new_table_name
                                              or new_table_name in [name for name, _part in all_groups]):
            st.warning(t("Напишете име на новата таблица, което го няма в проекта, и натиснете отново "
                         "„➕ Добави елемент“."))
        elif add_btn or submit_btn:
            if add_btn:
                # новият ред - с всички колони на таблицата, иначе празните (дължини, височина ...) изчезват;
                # в края на избрания чертеж, а „Без чертеж“ (когато я няма) и новата таблица - най-отдолу
                if target in ("manual", "new"):
                    edited_groups.append(("" if target == "manual" else new_table_name,
                                          edited_groups[0][1].iloc[0:0]))
                    target = len(edited_groups) - 1
                dname, part = edited_groups[target]
                new_row = pd.DataFrame([{"type": new_type, "name": "", "count": 1, "closed_end_1": True, "closed_end_2": True,
                                         "closed_end_3": True}], columns=part.columns)
                edited_groups[target] = (dname, pd.concat([part, new_row], ignore_index=True))
                st.session_state.pop("new_element_type", None)  # изборът се изчиства за следващия елемент
                if target == len(edited_groups) - 1:   # новата таблица е последна - избрана за следващия елемент
                    st.session_state.pop("new_element_drawing", None)
                st.session_state.pop("new_table_name", None)
            reset_table_editors()  # таблиците се показват наново с новия ред
            st.session_state["edited_df"] = thickness_to_walls(join_drawing_groups(edited_groups), migrate=False)
            save_current_project()
            st.session_state.pop("excel_bytes", None)  # старият Excel вече не отговаря на таблицата
            st.session_state.pop("floor_pdf_all", None)
            # Таблицата се разпознава по данните си: без презареждане следващата промяна
            # се прави в старата таблица и при следващия запис се губи (връщат се предишните стойности).
            st.session_state["table_saved"] = True
            st.rerun()
    if st.session_state.pop("table_saved", False):
        st.success(t("✅ Данните са запазени и преизчислени успешно! Можете да проверите резултатите в следващите табове."))
    df_saved = fill_default_height(st.session_state["edited_df"],
                                   st.session_state.get("std_height_cm", DEFAULT_HEIGHT_CM))
    update_stock_plan(df_saved)
    update_group_plan(df_saved)
    show_stock_layout_notes(df_saved)
    show_stock_warnings(df_saved)
    st.divider()
    render_manual_panels(df_saved)

def render_elements_preview():
    """
    „👁 Преглед на елементите“ под 3D плана в таб 1 (контейнерът preview_box). Вика се в края на файла - обединеният
    елемент ползва floor_pieces() и др., описани по-долу (иначе „name 'floor_pieces' is not defined“).
    """
    st.subheader(t("👁 Преглед на елементите"))
    st.caption(t("Прегледът показва записаните данни - обновява се след „Запази и Изчисли“. Полетата се отварят без "
                 "презареждане; отметката „Покажи изгледа отпред“ презарежда страницата, затова първо запишете "
                 "промените в таблицата."))
    df_preview = fill_default_height(st.session_state["edited_df"],
                                     st.session_state.get("std_height_cm", DEFAULT_HEIGHT_CM))
    if df_preview.empty:
        st.info(t("ℹ️ Няма записани елементи за преглед."))
    preview_groups = drawing_groups(df_preview)
    preview_named = any(name for name, _part in preview_groups)
    for i, (dname, part) in enumerate(preview_groups):
        if preview_named:   # по чертежи, както таблиците
            st.markdown("**" + (t("📄 Чертеж {i}: {name}", i=drawing_numbers().get(dname, i + 1), name=dname) if dname
                                else t("📄 Без чертеж (въведени ръчно)")) + "**")
        shown = set()
        part_groups = part.apply(group_of, axis=1) if len(part) else pd.Series(dtype=object)
        for idx, row in part.iterrows():
            group = part_groups[idx]
            if not group:
                render_element_preview(idx, row)
            elif group not in shown:   # обединен елемент - едно поле на мястото на първата си част
                shown.add(group)
                render_group_preview(group, part[part_groups == group])

# Windows не рисува флагчета-емоджи (показва „DE“) - шрифт само с флагчетата, за падащите менюта; без него
# (напр. без интернет) остават двете букви
FLAG_FONT_CSS = """
    <style>
    @font-face {font-family: "Twemoji Country Flags"; font-display: swap; unicode-range: U+1F1E6-1F1FF;
        src: url("https://cdn.jsdelivr.net/npm/country-flag-emoji-polyfill@0.1.8/dist/TwemojiCountryFlags.woff2")
             format("woff2");}
    [data-testid="stSelectbox"] *, [role="listbox"] *, [role="option"], [role="option"] * {
        font-family: "Twemoji Country Flags", "Source Sans", sans-serif !important;}
    </style>
"""

def doc_language_select(key, on_change=None):
    """Падащо меню до бутона на файла: езикът на документа (doc_lang) с флагче, по подразбиране български."""
    st.markdown(FLAG_FONT_CSS, unsafe_allow_html=True)
    return st.selectbox(t("Език на документа:"), list(DOC_LANGUAGES),
                        format_func=lambda code: f"{DOC_FLAGS[code]} {DOC_LANGUAGES[code]}", key=key,
                        on_change=on_change, width=260,
                        help=t("Езикът, на който се генерира файлът (екранът не се сменя)."))

def bom_summary_table(calc_summary, corrections, panels):
    """
    Таблицата Панели (panels=True) или Аксесоари в таб 3 с корекциите: (DataFrame, общо тегло в kg).
    „Изчислено“ - от реденето; „Общ брой“ - коригираният брой (без корекция - изчисленият); теглата - по него.
    """
    codes = set(calc_summary) | {c for c in corrections if c.startswith(BOM_PANEL_PREFIXES) == panels}
    rows, total_w = [], 0.0
    for code in sorted(codes):
        qty = corrections[code][0] if code in corrections else calc_summary.get(code, 0)
        unit_w = get_item_weight(code)
        total_w += unit_w * qty
        rows.append({
            t("Код на панела / коф. елемент") if panels else t("Аксесоар / Окомплектовка"): t_item(code),
            t("Изчислено (бр.)"): calc_summary.get(code, 0),
            t("Общ брой (бр.)"): qty,
            t("Ед. тегло (kg)"): round(unit_w, 2),
            t("Общо тегло (kg)"): round(unit_w * qty, 2),
        })
    df = pd.DataFrame(rows, columns=[t("Код на панела / коф. елемент") if panels else t("Аксесоар / Окомплектовка"),
                                     t("Изчислено (бр.)"), t("Общ брой (бр.)"), t("Ед. тегло (kg)"),
                                     t("Общо тегло (kg)")])
    if not df.empty:
        df.index = range(1, len(df) + 1)
    return df, total_w

def corrections_from_tables(edited, calc):
    """
    Корекциите от редактираните таблици в таб 3: {код: [брой, изчислен]} само където бройката се различава
    от изчислената. Изтрит ред - 0; нов ред - избраният артикул и бройката; два реда с един артикул - сборът.
    """
    final = {}
    for df, panels in edited:
        codes = bom_item_codes(panels) + [c for c in calc if c.startswith(BOM_PANEL_PREFIXES) == panels]
        labels = {t_item(code): code for code in codes}
        for _, row in df.iterrows():
            code = labels.get(row.iloc[0])
            qty = pd.to_numeric(row[t("Общ брой (бр.)")], errors="coerce")
            if code is None or pd.isna(qty):
                continue
            final[code] = final.get(code, 0) + max(0, int(round(float(qty))))
    result = {}
    for code in set(final) | set(calc):
        qty, calc_qty = final.get(code, 0), calc.get(code, 0)
        if qty != calc_qty:
            result[code] = [qty, calc_qty]
    return result

def save_corrections(corrections):
    """Записва корекциите в проекта (и в архива) и презарежда цялата страница - табове 1, 4 и 6 следват."""
    projects_store.save_project(st.session_state["projects"], st.session_state["current_project"],
                                corrections=corrections)
    st.session_state.pop("excel_bytes", None)   # готовият Excel е със старите бройки
    st.session_state["bom_editor_version"] = st.session_state.get("bom_editor_version", 0) + 1
    st.rerun()

def render_bom_corrections(df_panels, w_panels, df_acc, w_acc, calc, corrections):
    """
    Таблиците Панели и Аксесоари в таб 3 - редактируеми (потребителят, 26.11.2026): смяна на бройката,
    изтриване на ред (кошчето) и нов ред („+“) с артикул от КСС; важи след „💾 Запази корекциите“.
    """
    if corrections:
        lines = []
        for code, (qty, calc_then) in sorted(corrections.items()):
            line = t("- **{item}**: изчислено {c} бр. → {q} бр.", item=t_item(code), c=calc.get(code, 0), q=qty)
            if calc.get(code, 0) != calc_then:
                line += t(" ⚠️ изчисленото се е сменило след корекцията (беше {old} бр.) - проверете",
                          old=calc_then)
            lines.append(line)
        st.info(t("✏️ Коригирани бройки (влизат в теглото, Excel „Кол. сметка“, PDF и склада):") + "\n" +
                "\n".join(lines))
    version = st.session_state.get("bom_editor_version", 0)
    tables = []
    with st.form("bom_corrections_form", border=False):
        col_p1, col_p2 = st.columns(2)
        for col, df, weight, panels in ((col_p1, df_panels, w_panels, True), (col_p2, df_acc, w_acc, False)):
            with col:
                if panels:
                    st.subheader(t("📦 Панели TEKO (Общо: {w} kg)", w=f"{weight:.2f}"))
                else:
                    st.subheader(t("Аксесоари и Ъгли (Общо: {w} kg)", w=f"{weight:.2f}"))
                options = [t_item(code) for code in
                           bom_item_codes(panels) + sorted(c for c in calc if c.startswith(BOM_PANEL_PREFIXES) == panels)]
                options = list(dict.fromkeys(options))
                edited = st.data_editor(
                    df, key=f"bom_{'panels' if panels else 'acc'}_{version}", num_rows="dynamic",
                    use_container_width=True,
                    column_config={
                        df.columns[0]: st.column_config.SelectboxColumn(options=options, required=True),
                        t("Изчислено (бр.)"): st.column_config.NumberColumn(disabled=True, format="%d"),
                        t("Общ брой (бр.)"): st.column_config.NumberColumn(min_value=0, step=1, format="%d",
                                                                         required=True),
                        t("Ед. тегло (kg)"): st.column_config.NumberColumn(disabled=True),
                        t("Общо тегло (kg)"): st.column_config.NumberColumn(disabled=True),
                    })
                tables.append((edited, panels))
        st.caption(t("✏️ Бройките могат да се коригират (напр. по-малко вертикализатори - клиентът вече ги има): "
                     "сменете „Общ брой“, изтрийте ред (кошчето) или добавете артикул („+“ под таблицата). "
                     "Реденето и сметките на елементите не се сменят."))
        saved = st.form_submit_button(t("💾 Запази корекциите"), type="primary")
    if saved:
        save_corrections(corrections_from_tables(tables, calc))
    if corrections and st.button(t("↺ Върни изчислените бройки"), key="reset_bom_corrections",
                                 help=t("Маха всички корекции - бройките стават пак изчислените.")):
        save_corrections({})

# Табове 3-5: всеки е отделна част (st.fragment) - поле или бутон в таба презарежда само него.
# Таблицата се сменя само в таб 1, а това презарежда цялата страница и всички табове.
@st.fragment
def render_specification_tab(df_calc):
    st.header(t("3. Спецификация на кофражните елементи и панели TEKO"))
    
    if df_calc.empty or len(df_calc) == 0:
        st.info(t("ℹ️ Въведете елементи в Таб 1 и натиснете 'Запази и Изчисли'."))
    else:
        detailed_rows = []
        all_warnings = []
        total_a = 0.0
        project_panels_summary = {}
        project_accessories_summary = {}

        # обединен елемент (27.11.2026) - един ред: частите с размерите си, сборът от панелите и площта
        for group, items in calc_units(df_calc):
            unit = {"labels": [], "dims": [], "area": 0.0, "heights": [], "panels": {}, "count": 1}
            for _, row in items:
                cnt = int(_row_float(row, "count", 1))
                h = _row_float(row, "height_cm", 300)
                elem_type = str(row.get("type", "wall"))
                name = str(row.get("name", "Елемент"))

                row_warns = check_element_dimensions(row)
                all_warnings.extend(row_warns)

                elem_label = format_element_label(elem_type, name)
                dim_str, area = element_dims_and_area(elem_type, row)

                total_a += area

                h_breakdown_str = format_height_breakdown_text(h, element_layout(elem_type, row))

                panels_dict = get_element_teko_panels(elem_type, row)
                for p_name, p_qty in panels_dict.items():
                    project_panels_summary[p_name] = project_panels_summary.get(p_name, 0) + p_qty
                    unit["panels"][p_name] = unit["panels"].get(p_name, 0) + p_qty

                acc_dict = get_element_accessories(elem_type, row)
                for acc_name, acc_qty in acc_dict.items():
                    project_accessories_summary[acc_name] = project_accessories_summary.get(acc_name, 0) + acc_qty

                unit["labels"].append(elem_label)
                unit["dims"].append(t_item(dim_str))
                unit["area"] += area
                unit["heights"].append(h_breakdown_str)
                unit["count"] = cnt

            panels_str = ", ".join([f"{t_item(k)} ({v} {t('бр.')})" for k, v in unit["panels"].items()])
            detailed_rows.append({
                t("Елемент"): "🔗 " + group_ui(group) if group else unit["labels"][0],
                t("Размери"): ("; ".join(f"{lb}: {d}" for lb, d in zip(unit["labels"], unit["dims"])) if group
                               else unit["dims"][0]),
                t("Брой"): 1 if group else unit["count"],
                t("Площ (m²)"): round(unit["area"], 2),
                t("Разпределение по височина"): " / ".join(dict.fromkeys(unit["heights"])),
                t("Панели TEKO (Вид и брой)"): panels_str
            })

        df_detailed = pd.DataFrame(detailed_rows)
        if not df_detailed.empty:
            df_detailed.index = range(1, len(df_detailed) + 1)

        corrections = stored_corrections()
        df_panels_sum, total_panels_weight = bom_summary_table(project_panels_summary, corrections, True)
        df_acc_sum, total_acc_weight = bom_summary_table(project_accessories_summary, corrections, False)

        total_formwork_weight = total_panels_weight + total_acc_weight

        col_m1, col_m2 = st.columns(2)
        with col_m1:
            st.metric(t("📊 ОБЩА КОФРАЖНА ПЛОЩ"), f"{total_a:.2f} m²")
        with col_m2:
            st.metric(t("⚖️ ОБЩО ТЕГЛО НА КОФРАЖА"), f"{total_formwork_weight:.2f} kg ({total_formwork_weight/1000.0:.2f} t)")

        if all_warnings:
            with st.expander(t("⚠️ Предупреждения за нестандартни размери в кофражните елементи"), expanded=True):
                for w_msg in all_warnings:
                    st.markdown(w_msg)
        show_stock_layout_notes(df_calc)
        show_stock_warnings(df_calc)

        st.subheader(t("📋 Спецификация на кофражните елементи и съответните панели"))
        st.dataframe(df_detailed, use_container_width=True)

        st.divider()
        render_bom_corrections(df_panels_sum, total_panels_weight, df_acc_sum, total_acc_weight,
                               {**project_panels_summary, **project_accessories_summary}, corrections)

        st.divider()
        st.subheader(t("📊 КСС и чертежи в Excel"))
        st.caption(t("Лист „Кол. сметка“ - артикулите в реда на офертата; лист за всеки елемент - изглед отгоре и "
                     "изглед отпред от клетки (1 клетка = 5 см) за редакция; лист с всички панели за копиране."))
        # смяна на езика - готовият файл вече не отговаря, създава се наново
        render_prices_box()
        excel_lang = doc_language_select("doc_lang_excel", on_change=lambda: st.session_state.pop("excel_bytes", None))
        df_excel, excel_drawing = document_scope(df_calc, "scope_excel",
                                                 on_change=lambda: st.session_state.pop("excel_bytes", None))
        if st.button(t("📊 Създай Excel (КСС и чертежи)"), key="make_excel"):
            with st.spinner(t("Генериране на Excel...")), document_language(excel_lang):
                whole = excel_drawing is None   # корекциите и тактовете - само за целия проект
                st.session_state["excel_bytes"] = generate_excel(build_drawing_elements(df_excel),
                                                                 kss_stock(), kss_prices(),
                                                                 corrected_bom() if whole else {},
                                                                 totals=takt_totals(df_excel) if whole else None
                                                                 ).getvalue()
                st.session_state["excel_name"] = f"Teko_KSS_i_Chertezhi{file_suffix(excel_drawing)}.xlsx"
        if st.session_state.get("excel_bytes"):
            st.download_button(
                label=t("📥 Изтегли КСС и чертежи (Excel .xlsx)"),
                data=st.session_state["excel_bytes"],
                file_name=st.session_state.get("excel_name", "Teko_KSS_i_Chertezhi.xlsx"),
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )

@st.fragment
def render_pdf_tab(df_calc, current):
    st.header(t("4. Генериране на PDF чертежи и спецификации"))
    if df_calc.empty or len(df_calc) == 0:
        st.info(t("ℹ️ Въведете елементи в Таб 1, за да генерирате чертежи."))
    else:
        proj_name_input = st.text_input(t("Наименование на обекта:"), value=current["name"])
        client_name_input = st.text_input(t("Име на клиент / инвеститор:"),
                                          value=current["client"] or "Няма посочен клиент")

        pdf_lang = doc_language_select("doc_lang_pdf")
        df_pdf, pdf_drawing = document_scope(df_calc, "scope_pdf")
        if st.button(t("📄 Генерирай PDF Чертежи на обект"), type="primary", key="make_pdf"):
            with st.spinner(t("Генериране на векторни чертежи и PDF документ...")), document_language(pdf_lang):
                pdf_elements = build_drawing_elements(df_pdf)

                # общата сметка - сборът от сметките на елементите (същите числа като в таб 3)
                project_full_bom = {}
                for elem in pdf_elements:
                    for code, qty in elem["bom"].items():
                        project_full_bom[code] = project_full_bom.get(code, 0) + qty
                # тактовото редене (01.12.2026), после корекциите от таб 3 - само за целия проект
                if pdf_drawing is None:
                    project_full_bom = apply_corrections(takt_bom(project_full_bom, df_calc))

                proj_info = {
                    "project": proj_name_input + (f" - {pdf_drawing}" if pdf_drawing else ""),
                    "client": client_name_input
                }

                pdf_bytes = generate_pdf_drawings(pdf_elements, project_full_bom, proj_info,
                                                  corrected=set(stored_corrections()) if pdf_drawing is None else set())
                st.success(t("✅ PDF чертежите бяха генерирани успешно!"))
                st.download_button(
                    label=t("📥 Изтегли пълен PDF с чертежи и спецификации"),
                    data=pdf_bytes,
                    file_name=f"Teko_Drawings_And_Specification{file_suffix(pdf_drawing)}.pdf",
                    mime="application/pdf",
                    use_container_width=True
                )

@st.fragment
def render_offer_tab(df_calc, current):
    st.header(t("5. Търговска оферта"))
    if df_calc.empty or len(df_calc) == 0:
        st.info(t("ℹ️ Въведете елементи в Таб 1, за да генерирате оферта."))
    else:
        col_o1, col_o2 = st.columns(2)
        with col_o1:
            offer_client = st.text_input(t("Клиент / Инвеститор:"), value=current["client"] or "Строителна Компания ООД")
            offer_project = st.text_input(t("Име на обект:"), value=current["name"])
            offer_date_val = st.date_input(t("Дата на офертата:"), value=current["date"])
        with col_o2:
            # стойностите остават на български - отиват в Word офертата (на български)
            offer_type_sel = st.selectbox(t("Тип на офертата:"),
                                          ["Наем на кофраж (€/m² за месец)", "Покупка на нов кофраж (€/m²)"],
                                          format_func=t, key="offer_type")
            default_price = 18.0 if "наем" in offer_type_sel.lower() else 125.0
            price_m2 = st.number_input(t("Цена на m² (€):"), min_value=0.0, value=default_price, step=0.5)

        offer_lang = doc_language_select("doc_lang_offer")
        df_offer, offer_drawing = document_scope(df_calc, "scope_offer")
        if st.button(t("📄 Създай Word оферта"), type="primary", key="make_offer"):
            with document_language(offer_lang):   # таблицата и документът - на езика на офертата
                total_a = sum(element_dims_and_area(str(row.get("type", "wall")), row)[1] for _, row in df_offer.iterrows())
                subtotal_val = total_a * price_m2
                vat_val = subtotal_val * 0.20
                grand_total_val = subtotal_val + vat_val

                offer_table_rows = []
                for group, items in calc_units(df_offer):   # обединен елемент - един ред (27.11.2026)
                    labels, dims, area, cnt = [], [], 0.0, 1
                    for _, row in items:
                        cnt = int(_row_float(row, "count", 1))
                        elem_type = str(row.get("type", "wall"))
                        name = str(row.get("name", "Елемент"))
                        dim_str, row_area = element_dims_and_area(elem_type, row)
                        labels.append(format_element_label(elem_type, name))
                        dims.append(dim_str)
                        area += row_area

                    offer_table_rows.append({
                        "Елемент": group_label(group) if group else labels[0],
                        "Размери": "; ".join(f"{lb}: {d}" for lb, d in zip(labels, dims)) if group else dims[0],
                        "Брой": 1 if group else cnt,
                        "Площ (m²)": area,
                        "Обща сума (€)": area * price_m2
                    })

                # тактово редене (01.12.2026): площта - на панелите, нужни при тактовете; един ред с тактовете
                by_takt = takt_offer_area(df_calc) if offer_drawing is None else None
                if by_takt:
                    total_a, takts = by_takt
                    subtotal_val = total_a * price_m2
                    vat_val = subtotal_val * 0.20
                    grand_total_val = subtotal_val + vat_val
                    parts = []
                    for tk in takts:
                        kinds = {}
                        for u in tk["units"]:
                            kinds[u["kind"]] = kinds.get(u["kind"], 0) + 1
                        names = ", ".join(k if c == 1 else f"{k} x{c}" for k, c in kinds.items())
                        parts.append(f"{dt('Такт {n}', n=tk['takt'])} ({dt_num(tk['area'])} m²): {names}")
                    offer_table_rows = [{
                        "Елемент": dt("Кофраж за {n} такта", n=len(takts)),
                        "Размери": dt("най-голямото количество от всеки панел в един такт") + "; " + "; ".join(parts),
                        "Брой": 1, "Площ (m²)": total_a, "Обща сума (€)": total_a * price_m2}]

                word_stream = generate_word_offer(
                    offer_client, offer_project + (f" - {offer_drawing}" if offer_drawing else ""), offer_date_val, offer_type_sel,
                    price_m2, offer_table_rows, total_a, subtotal_val, vat_val, grand_total_val
                )

                st.success(t("✅ Търговската оферта беше генерирана успешно в Word формат!"))
                st.download_button(
                    label=t("📥 Изтегли оферта (Word .docx)"),
                    data=word_stream,
                    file_name=f"Teko_Commercial_Offer{file_suffix(offer_drawing)}.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    use_container_width=True
                )


# === Наличност от различни документи (потребителят, 29.12.2026): stock_import.py ===
STOCK_HOW = {"име": "✅ име", "запомнено": "🧠 запомнено", "код": "🔤 код", "двусмислено": "⚠️ изберете", "": "❓",
             "AI": "🤖 AI"}


def stock_map():
    """Запомненото съпоставяне (имената от файловете -> артикулите) - веднъж за сесията."""
    if "stock_map" not in st.session_state:
        try:
            st.session_state["stock_map"] = projects_store.load_stock_map()
        except Exception:  # noqa: BLE001 - без архив - само в сесията
            st.session_state["stock_map"] = {}
    return st.session_state["stock_map"]


def read_stock_file(uploaded, use_ai):
    """Чете файла в st.session_state["stock_import"]: таблиците (или редовете от AI) и бележките."""
    data = uploaded.getvalue()
    job = {"file": uploaded.name, "size": uploaded.size, "tables": [], "records": None, "notes": [], "model": None}
    tables = None
    if not use_ai:
        try:
            tables = stock_import.read_tables(uploaded.name, data)
        except stock_import.NeedsAI:
            use_ai = True
        except Exception as exc:  # noqa: BLE001 - грешен файл
            st.session_state["stock_import"] = None
            st.error(t("Файлът не може да се прочете: {error}", error=exc))
            return
    if use_ai:
        if not api_key:
            st.error(t("Файлът се чете с AI, но няма ключ за Gemini (GEMINI_API_KEY)."))
            return
        try:
            with st.spinner(t("Gemini чете наличността...")):
                records, notes, model = stock_import.read_with_ai(api_key, uploaded.name, data, language=ui_lang(),
                                                                  tables=tables)
        except Exception as exc:  # noqa: BLE001
            st.error(t("⚠️ Грешка: {error}", error=exc))
            return
        job.update(records=records, notes=notes, model=model)
    else:
        job["tables"] = tables
        job["table"] = stock_import.best_table(tables)
    st.session_state["stock_import"] = job
    st.session_state["stock_import_n"] = st.session_state.get("stock_import_n", 0) + 1   # нови ключове на полетата


def stock_import_columns(job, n):
    """Таблицата и колоните (намерени сами, сменят се на ръка) -> редовете от файла."""
    tables = job["tables"]
    if len(tables) > 1:
        labels = [f"{tb['source']} ({len(tb['rows'])} {t('реда')})" for tb in tables]
        job["table"] = st.selectbox(t("Таблица във файла:"), range(len(tables)), index=job["table"],
                                    format_func=lambda k: labels[k], key=f"stock_imp_table_{n}")
    rows = tables[job["table"]]["rows"]
    if not rows:
        st.warning(t("Таблицата е празна."))
        return []
    header, found = stock_import.find_header(rows)
    ok = header is not None and found.get("qty") is not None
    width = max(len(r) for r in rows[:stock_import.HEADER_ROWS + 50])
    with st.expander(t("Колоните - намерени сами") if ok else t("⚠️ Колоните не са намерени - посочете ги"),
                     expanded=not ok):
        line = st.number_input(t("Ред със заглавията (във файла):"), min_value=1, max_value=len(rows),
                               value=(header or 0) + 1, key=f"stock_imp_header_{n}_{job['table']}")
        head = rows[line - 1]
        if line - 1 != header:
            found = stock_import.find_columns(head)
        letter = lambda j: chr(65 + j) if j < 26 else chr(64 + j // 26) + chr(65 + j % 26)
        options = [None] + list(range(width))
        label = lambda j: "—" if j is None else (f"{letter(j)}: {head[j]}" if j < len(head) and str(head[j]).strip()
                                                 else letter(j))
        columns = {}
        for col, (key, title) in zip(st.columns(4), (("name", "Наименование"), ("qty", "Наличност"),
                                                     ("unit", "Мярка"), ("code", "Код"))):
            columns[key] = col.selectbox(t(title), options, index=options.index(found.get(key)), format_func=label,
                                         key=f"stock_imp_{key}_{n}_{job['table']}_{line}")
    if columns["name"] is None or columns["qty"] is None:
        st.warning(t("Посочете колоните с наименованието и наличността."))
        return []
    return stock_import.table_records(rows, line - 1, columns)


def render_stock_import():
    """„📥 Зареди наличност от файл“: файлът -> преглед „във файла -> в склада“ -> „Потвърди и запиши“."""
    st.subheader(t("📥 Зареди наличност от файл"))
    st.caption(t("Excel (всички листове), CSV, Word, PDF - чете програмата; снимка и сканиран PDF - Gemini. Колоните "
                 "и артикулите се разпознават сами, неразпознатите се съпоставят на ръка (запомня се за следващия "
                 "файл). Обновяват се само артикулите от файла - другите остават. Записва се след „✅ Потвърди и "
                 "запиши“; предишната наличност остава в историята."))
    uploaded = st.file_uploader(t("Файл с наличност:"), key="stock_upload",
                                type=["xlsx", "xlsm", "xls", "csv", "txt", "docx", "pdf", "png", "jpg", "jpeg", "webp"])
    col_how, col_read = st.columns([3, 1], vertical_alignment="bottom")
    how = col_how.radio(t("Как да се прочете:"), ["Автоматично", "С AI (Gemini)"], format_func=t, horizontal=True,
                        key="stock_import_how",
                        help=t("Автоматично - таблицата се чете от програмата, снимка и сканиран PDF - с AI. "
                               "„С AI“ - и за файл с необичайна подредба (изразходва от ограничението на ключа)."))
    if col_read.button(t("🔍 Прочети файла"), key="stock_import_read", disabled=uploaded is None,
                       use_container_width=True):
        read_stock_file(uploaded, how != "Автоматично")
    if st.session_state.get("stock_imported"):
        st.success(st.session_state.pop("stock_imported"))
    job = st.session_state.get("stock_import")
    if not job:
        return
    if uploaded is None or uploaded.name != job["file"] or uploaded.size != job["size"]:
        st.session_state["stock_import"] = None
        return
    n = st.session_state.get("stock_import_n", 0)
    ai = job["records"] is not None
    if ai:
        st.info(t("🤖 Прочетено с AI ({model}) - проверете бройките.", model=job["model"]))
        for note in job["notes"]:
            st.caption("🤖 " + note)
        records = job["records"]
    else:
        records = stock_import_columns(job, n)
    if not records:
        if ai:
            st.warning(t("AI не намери артикули във файла."))
        return
    stock_df = st.session_state["stock_df"]
    names = [str(x) for x in stock_df["Елемент"].tolist() if pd.notna(x) and str(x).strip()]
    matched = stock_import.match_records(records, names, stock_map(), stock_key)
    old = dict(zip(stock_df["Елемент"].astype(str), pd.to_numeric(stock_df["Остава"], errors="coerce")))
    choices = names + [stock_import.NEW_ROW, stock_import.SKIP]
    view = pd.DataFrame([{
        "line": r["line"], "name": r["name"], "code": r["code"], "unit": r["unit"], "qty": r["qty"],
        "target": r["target"] or (stock_import.SKIP if r["qty"] is None else None),
        "old": old.get(r["target"]) if r["target"] else None,
        "how": t(STOCK_HOW[r["how"]]) + (f" ({' / '.join(r['options'])})" if r["options"] else "")}
        for r in matched])
    view["qty"] = pd.to_numeric(view["qty"], errors="coerce")
    view["old"] = pd.to_numeric(view["old"], errors="coerce")
    st.markdown(t("**{file}**: {n} реда - разпознати {ok}, за избор {unknown}, без бройка {no_qty}.",
                  file=job["file"], n=len(view), ok=sum(1 for r in matched if r["target"]),
                  unknown=int(view["target"].isna().sum()), no_qty=int(view["qty"].isna().sum())))
    shown = ["line", "name"] + (["code"] if view["code"].astype(bool).any() else []) + ["unit", "qty", "target",
                                                                                         "old", "how"]
    edited = st.data_editor(
        view, hide_index=True, use_container_width=True, column_order=shown,
        height=min(35 * (len(view) + 1) + 3, 600), disabled=["line", "name", "code", "unit", "old", "how"],
        column_config={"line": st.column_config.NumberColumn(t("Ред"), width=50, format="%d"),
                       "name": st.column_config.TextColumn(t("Във файла"), width=240),
                       "code": st.column_config.TextColumn(t("Код"), width=90),
                       "unit": st.column_config.TextColumn(t("Мярка"), width=60),
                       "qty": st.column_config.NumberColumn(t("Кол. във файла"), width=100, format="%g", min_value=0),
                       "target": st.column_config.SelectboxColumn(
                           t("→ Артикул в склада"), options=choices, width=240,
                           help=t("„➕ Нов ред“ - добавя се в склада с името от файла; „— пропусни —“ - не се "
                                  "ползва.")),
                       "old": st.column_config.NumberColumn(t("Беше"), width=70, format="%g"),
                       "how": st.column_config.TextColumn(t("Разпознат"), width=140)},
        key=f"stock_import_editor_{n}")
    rows = edited.to_dict("records")
    new_stock, report = stock_import.apply_import(stock_df, rows)
    missing = len(set(names) - {r["target"] for r in rows})
    st.caption(t("Ще се обновят {updated}, без промяна {unchanged}, нови редове {added}, пропуснати {skipped}; "
                 "{missing} артикула от склада ги няма във файла - остават, както са.", missing=missing,
                 **{k: report[k] for k in ("updated", "unchanged", "added", "skipped")}))
    if report["summed"]:
        st.caption(t("➕ Събрани от няколко реда във файла: {items}", items=", ".join(report["summed"])))
    pending = sum(1 for r in rows if not r["target"] or (isinstance(r["target"], float) and pd.isna(r["target"])))
    if pending:
        st.warning(t("{n} реда не са съпоставени - изберете артикул, „➕ Нов ред“ или „— пропусни —“.", n=pending))
    col_ok, col_cancel = st.columns(2)
    if col_ok.button(t("✅ Потвърди и запиши"), type="primary", disabled=bool(pending), key="stock_import_ok",
                     use_container_width=True):
        mapping = dict(stock_map())
        for rec, row in zip(matched, rows):   # и „пропусни“; не - същото име (разпознава се и така) и новите редове
            if rec["how"] != "име" and row["target"] and row["target"] != stock_import.NEW_ROW:
                mapping[stock_import.map_key(rec)] = row["target"]
        if mapping != stock_map():
            st.session_state["stock_map"] = mapping
            try:
                projects_store.save_stock_map(mapping)
            except Exception as exc:  # noqa: BLE001 - съпоставянето остава в сесията
                st.session_state["stock_error"] = f"{type(exc).__name__}: {exc}"
        store_stock(new_stock)
        st.session_state.pop("stock_editor", None)
        st.session_state["stock_import"] = None
        st.session_state["stock_imported"] = t(
            "✅ Наличността е обновена от „{file}“: обновени {updated}, нови {added}, без промяна {unchanged}.",
            file=job["file"], **{k: report[k] for k in ("updated", "added", "unchanged")})
        st.rerun()
    if col_cancel.button(t("✖ Откажи"), key="stock_import_cancel", use_container_width=True):
        st.session_state["stock_import"] = None
        st.rerun(scope="fragment")


@st.fragment
def render_stock_tab(df_calc):
    st.header(t("6. Складова наличност"))
    show_stock_warnings(df_calc)
    if st.session_state.get("stock_error"):
        st.error(t("Архивът в Google не е достъпен ({error}). Наличността се пази само докато страницата е "
                   "отворена.", error=st.session_state["stock_error"]))
    if projects_store.has_archive():
        modified = st.session_state.get("stock_modified")
        # Последната промяна - на отделен ред, видимо над таблицата (потребителят, 20.11.2026)
        col_date, col_reload = st.columns([3, 1], vertical_alignment="center")
        col_date.markdown("🕒 " + (t("Последна промяна на наличността: **{date}**",
                                     date=modified.strftime('%d.%m.%Y %H:%M')) if modified
                                   else t("Наличността още не е записана в архива.")))
        if col_reload.button(t("🔄 Обнови от архива"), key="reload_stock",
                             help=t("Зарежда наличността наново от Google (промените от други компютри) - без F5. "
                                    "Незаписаните промени в таблицата се губят.")):
            reload_stock()
            st.rerun()  # цялата страница - предупрежденията и реденето по склада също
        st.caption(t("Имената, мярката и наличността се редактират в таблицата; ред се добавя с „+“ под таблицата, "
                     "изтрива се с отметка вляво и кошчето. „💾 Запази наличността“ записва в Google (общо за всички "
                     "проекти) и обновява предупрежденията в табовете; предишната наличност остава в лист "
                     "„Наличност - история“. Промяна от друг компютър - с „🔄 Обнови от архива“."))
    else:
        st.caption(t("Имената, мярката и наличността се редактират в таблицата; ред се добавя с „+“ под таблицата, "
                     "изтрива се с отметка вляво и кошчето. „💾 Запази наличността“ обновява предупрежденията в "
                     "табовете. Без архив (няма ключ за Google в secrets) наличността се губи при презареждане."))
    with st.form("stock_form"):
        # Като „1. Оферта – софтуер.xlsx“: Наличност в склада, Нужно за проекта (отвореният проект) и Остават -
        # последните две се смятат и не се редактират; недостигът е в червено.
        # Без разтягане на таблицата: при разтягане Streamlit разпределя ширината и не спазва колоните.
        shown = st.session_state["stock_df"].copy()
        shown["Нужно"] = pd.Series(stock_need(shown, df_calc), index=shown.index, dtype="float")
        shown["Остават"] = pd.to_numeric(shown["Остава"], errors="coerce") - shown["Нужно"].fillna(0)
        red = lambda v: "color: #9C0006; background-color: #FFC7CE" if pd.notna(v) and v < 0 else ""
        # Styler-ът показва числата по своему (260.000000, nan) - затова и форматът: 260, 16963.55, празно
        number = lambda v: "" if pd.isna(v) else f"{v:.10g}"
        styled = shown.style.map(red, subset=["Остават"]).format(number, subset=["Остава", "Нужно", "Остават"])
        edited_stock = st.data_editor(
            styled, num_rows="dynamic", hide_index=True, width="content",
            height=35 * (len(shown) + 2) + 3,
            column_config={"Елемент": st.column_config.TextColumn(t("Елемент"), width=240),
                           "Мярка": st.column_config.TextColumn(t("Мярка"), width=80),
                           "Остава": st.column_config.NumberColumn(t("Наличност в склада"), width=140, min_value=0,
                                                                   format="%g"),
                           "Нужно": st.column_config.NumberColumn(t("Нужно за проекта"), width=140, format="%g"),
                           "Остават": st.column_config.NumberColumn(t("Остават"), width=140, format="%g")},
            column_order=STOCK_COLUMNS + ["Нужно", "Остават"], disabled=["Нужно", "Остават"], key="stock_editor")
        if st.form_submit_button(t("💾 Запази наличността"), type="primary", key="save_stock"):
            store_stock(edited_stock[STOCK_COLUMNS])
            # както в таб 1: таблицата се показва наново от записаните данни, иначе следващата промяна се губи
            st.session_state.pop("stock_editor", None)
            st.rerun()  # цялата страница - предупрежденията в табове 1 и 3 също се обновяват

    st.subheader("Excel")
    stock_lang = doc_language_select("doc_lang_stock")
    with document_language(stock_lang):  # заглавията на файла; имената в склада са данни - както са въведени
        stock_xlsx = stock_to_excel(st.session_state["stock_df"],
                                    stock_need(st.session_state["stock_df"], df_calc)).getvalue()
    st.download_button(t("📤 Изтегли като Excel"), data=stock_xlsx,
                       file_name="Складова_наличност.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       help=t("Записаната наличност (без незаписаните промени в таблицата) и нужното за проекта, "
                              "подредени като „1. Оферта – софтуер.xlsx“."), key="download_stock")
    render_stock_import()


# === 3D план на етажа (таб 2, потребителят 22.11.2026) ===
# Елементите на един чертеж се подреждат с мишката в изглед отгоре (приблизително) и се чертаят заедно в 3D -
# отделен PDF. Местата се пазят само докато страницата е отворена (не се записват в архива).
FLOOR_BG_MAX_PX = 2400  # чертежът като фон - най-много толкова пиксела по дългата страна
FLOOR_BG_WIDTH_CM = 3000  # картина без мащаб - приема се толкова широка, докато не се нагласи с − / +


def floor_pieces(df_part):
    """
    Елементите на един чертеж за 3D плана - по един за всеки брой. id - от типа, името и размерите
    (остава същото при промяна на други редове в таблицата); row - индексът на реда, k - поредният брой.
    """
    pieces, seen = [], {}
    for idx, row in df_part.iterrows():
        elem_type = str(row.get("type", "wall"))
        layout = element_layout(elem_type, row)
        if layout is None:
            continue
        name = "" if pd.isna(row.get("name")) else str(row.get("name"))
        base = "|".join([elem_type, name] + [str(_row_float(row, col, "")) for col in
                                             ("l1_cm", "l2_cm", "l3_cm", "thickness_cm", "height_cm")])
        seen[base] = seen.get(base, 0) + 1
        plan, boxes = piece_plan(layout), piece_boxes(layout)
        label = format_element_label(elem_type, name)
        cnt = int(_row_float(row, "count", 1))
        group = group_of(row)
        for k in range(cnt):
            pieces.append({**plan, "boxes": boxes, "id": f"{base}|{seen[base]}|{k}", "type": elem_type, "name": name,
                           "label": label + (f" ({k + 1})" if cnt > 1 else ""), "row": idx, "k": k, "count": cnt,
                           "group": group, "group_pos": group_position(row) if group else None})
    return pieces




# Промени от плана (потребителят, 24.11.2026, вариант А): нов елемент, промяна на име и размери, копирай / постави,
# изтрий - направо в таблица 1 и в архива; сметките (табове 3-6) следват таблицата
FLOOR_FIELDS = {"column": ["l1_cm", "thickness1_cm", "height_cm"],
                "wall": ["l1_cm", "thickness1_cm", "height_cm"],
                "l_wall": ["l1_cm", "thickness1_cm", "l2_cm", "thickness2_cm", "height_cm"],
                "u_wall": ["l1_cm", "thickness1_cm", "l2_cm", "thickness2_cm", "l3_cm", "thickness3_cm", "height_cm"],
                "t_wall": ["l1_cm", "thickness1_cm", "l2_cm", "thickness2_cm", "l3_cm", "thickness3_cm", "height_cm"],
                "shaft": ["l1_cm", "thickness1_cm", "l2_cm", "height_cm"]}
FLOOR_FIELD_LABELS = {"l1_cm": "Стена A (см)", "thickness1_cm": "Дебелина стена A (см)", "l2_cm": "Стена B (см)",
                      "thickness2_cm": "Дебелина стена B (см)", "l3_cm": "Стена C (см)",
                      "thickness3_cm": "Дебелина стена C (см)", "height_cm": "Височина (см)"}
FLOOR_ENDS = {"column": 0, "wall": 2, "l_wall": 2, "u_wall": 2, "t_wall": 3, "shaft": 0}   # затворените краища на типа
FLOOR_END_LABELS = ("Затворен край 1", "Затворен край 2", "Затворен край 3 (само T-стена)")


def element_signature(row):
    """
    Еднакви елементи (копие = още един брой на същия ред): чертеж, тип, име, стените и дебелините на типа (празна
    дебелина B / C = като A), височина (празна = стандартната), затворените краища.
    """
    elem_type = str(row.get("type") or "wall")
    num = lambda col: _row_float(row, col, None)
    n_walls = WALL_THICKNESS_COLUMNS.get(elem_type, 1)
    t1 = num("thickness1_cm") or num("thickness_cm")
    lengths = ("l1_cm",) if n_walls == 1 else ("l1_cm", "l2_cm", "l3_cm")
    name = row.get("name")
    name = "" if name is None or (not isinstance(name, str) and pd.isna(name)) else str(name).strip()
    return (drawing_name(row.get("drawing")), elem_type, name, tuple(num(c) or 0 for c in lengths),
            tuple([t1] + [num(c) or t1 for c in ARM_THICKNESS_COLUMNS[1:n_walls]]),
            num("height_cm") or st.session_state.get("std_height_cm", DEFAULT_HEIGHT_CM),
            tuple(_closed_end(row, c) for c in CLOSED_END_COLUMNS[:FLOOR_ENDS.get(elem_type, 2)]), group_of(row))


def floor_element_fields(prefix, elem_type, row):
    """Полетата на елемента в таб 2 (както колоните на таблица 1) -> стойностите; row - сегашните (или {})."""
    name = row.get("name")
    name = "" if name is None or (not isinstance(name, str) and pd.isna(name)) else str(name)
    values = {"name": st.text_input(t("Наименование / Маркировка"), value=name, key=f"{prefix}_name").strip()}
    cols = st.columns(4)
    for i, col in enumerate(FLOOR_FIELDS.get(elem_type, FLOOR_FIELDS["wall"])):
        hint = None
        if col == "height_cm":
            hint = t("Празно = стандартната височина на проекта")
        elif col in ARM_THICKNESS_COLUMNS[1:]:
            hint = t("Празна = като стена A")
        elif col == "l3_cm" and elem_type == "t_wall":
            hint = t("При Т-стена: от левия край на полката до лявото лице на реброто; празно = реброто е в средата")
        elif col == "l2_cm" and elem_type == "shaft":
            hint = t("Празна = квадратна шахта (B = A)")
        values[col] = cols[i % 4].number_input(t(FLOOR_FIELD_LABELS[col]), min_value=0.0,
                                               value=_row_float(row, col, None), step=5.0, format="%g",
                                               key=f"{prefix}_{col}", help=hint)
    n_ends = FLOOR_ENDS.get(elem_type, 2)
    if n_ends:
        cols = st.columns(4)
        for i, col in enumerate(CLOSED_END_COLUMNS[:n_ends]):
            values[col] = cols[i].checkbox(t(FLOOR_END_LABELS[i]), value=_closed_end(row, col), key=f"{prefix}_{col}")
    return values


def floor_missing(elem_type, values):
    """Задължителните размери без стойност (както в таблица 1; празната височина е стандартната)."""
    cols = {"thickness_cm": "thickness1_cm"}
    return [t(label) for col, label in REQUIRED_DIMENSIONS.get(elem_type, [])
            if col != "height_cm" and not (values.get(cols.get(col, col)) or 0) > 0]


def floor_apply(store, pieces, drawing, action, place=None, row_width_cm=ROW_WIDTH_CM, edit=None):
    """
    Промяна от 3D плана -> таблица 1 (записва проекта и презарежда цялата страница). Местата следват бройките:
    поставеното копие - на place, новите елементи - под чертежа; след промяна всички остават, където са.
    Избран след презареждането: новият / копираният / промененият брой.
    """
    df = st.session_state["edited_df"].reset_index(drop=True)
    new_df, moves, added = edit or apply_floor_edit(df, action, element_signature)
    new_df = thickness_to_walls(new_df, migrate=False)
    std = st.session_state.get("std_height_cm", DEFAULT_HEIGHT_CM)
    part = next((g for name, g in drawing_groups(fill_default_height(new_df, std)) if name == drawing),
                new_df.iloc[0:0])
    new_pieces = floor_pieces(part)
    new_id = {(p["row"], p["k"]): p["id"] for p in new_pieces}
    old_to_new = {p["id"]: new_id.get(moves.get((p["row"], p["k"]))) for p in pieces}
    remap = lambda items: {old_to_new[pid]: v for pid, v in items if old_to_new.get(pid)}
    positions = remap(store["positions"].items())
    store["how"] = remap(store.get("how", {}).items())
    store["moved"] = set(remap((pid, True) for pid in store.get("moved", set())))
    added_ids = [new_id[tok] for tok in added if tok in new_id]
    if place is not None:
        positions.update({pid: dict(place) for pid in added_ids})
    store["positions"] = default_positions(new_pieces, positions, row_width_cm=row_width_cm)
    store["fixed"] = set(store["positions"])   # след промяна - всички остават, където са (не се местят по чертежа)
    edited = next((p["id"] for p in pieces if (p["row"], p["k"]) == (action.get("row"), action.get("k"))), None)
    store["sel"] = added_ids[0] if added_ids else old_to_new.get(edited) if action["a"] == "edit" else None
    store["keep_view"] = True
    store["edit_n"] = store.get("edit_n", 0) + 1
    for key in ("pdf", "dialog", "multi"):
        store.pop(key, None)
    st.session_state.pop("floor_pdf_all", None)   # и общият 3D PDF
    reset_table_editors()
    st.session_state["edited_df"] = new_df
    save_current_project()
    save_floor_positions(store, new_pieces, drawing)
    st.session_state.pop("excel_bytes", None)
    st.session_state["floor_saved"] = True
    st.rerun()


def floor_background(file, page):
    """
    Чертежът като фон: сива JPEG картина (data URL и байтовете), размерите в пиксели и точки на PDF на пиксел.
    file: {"name", "type", "data"} (drawing_file) или качен файл.
    """
    import base64
    if not isinstance(file, dict):
        file = {"name": file.name, "type": file.type, "data": file.getvalue()}
    data = file["data"]
    pt_per_px = None
    shapes, labels = [], []
    if file["type"] == "application/pdf":
        with fitz.open(stream=data, filetype="pdf") as doc:
            pg = doc.load_page(page - 1)
            zoom = FLOOR_BG_MAX_PX / max(pg.rect.width, pg.rect.height)
            pix = pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            pt_per_px = 1 / zoom
            try:   # векторен PDF - контурите на бетона и надписите (за местата на елементите)
                shapes, labels = pdf_shapes(pg, pt_per_px)
            except Exception:  # noqa: BLE001 - необичаен PDF: без контури, само Gemini
                shapes, labels = [], []
    else:
        img = Image.open(io.BytesIO(data))
        img.thumbnail((FLOOR_BG_MAX_PX, FLOOR_BG_MAX_PX))
    buf = io.BytesIO()
    img.convert("L").save(buf, format="JPEG", quality=60)
    return {"url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), "jpeg": buf.getvalue(),
            "w_px": img.width, "h_px": img.height, "pt_per_px": pt_per_px,
            "cm_per_px": FLOOR_BG_WIDTH_CM / img.width, "shapes": shapes, "labels": labels}


def floor_scale_changed(store, key, drawing=None):
    """Мащаб 1:N на PDF чертежа -> см на пиксел (1 pt = 2,54 / 72 см на хартията); от полето (drawing) - и с проекта."""
    bg = store["bg"]
    bg["cm_per_px"] = bg["pt_per_px"] * 2.54 / 72 * st.session_state[key]
    if drawing is not None:
        save_floor_scale(store, drawing)


def save_floor_scale(store, drawing):
    """
    Мащабът на фона - с проекта (потребителят, 02.12.2026, лист „3D план“): ширината на листа в см на етажа, само
    когато е нагласен на ръка (➖ / ➕, полето 1:N); равен на определения при зареждането - не.
    """
    bg = store["bg"]
    pid = st.session_state.get("current_project")
    if pid not in st.session_state["projects"]:
        return
    manual = abs(bg["cm_per_px"] / bg["base_cm_per_px"] - 1) > 1e-6
    try:
        projects_store.save_floor_scale(st.session_state["projects"], pid, drawing,
                                        bg["w_px"] * bg["cm_per_px"] if manual else None)
    except Exception as exc:  # noqa: BLE001 - мащабът остава в сесията
        st.warning(t("⚠️ Мащабът на чертежа не можа да се запише: {error}", error=exc))


def set_floor_bg_scale(store, drawing, cm_per_px):
    """„💾 Запази мащаба“ (➖ / ➕ / ↺ в лентата): новият мащаб на фона (записва се); полето 1:N го следва при
    следващото изпълнение (вече е начертано), изгледът остава."""
    bg = store["bg"]
    bg["cm_per_px"] = cm_per_px
    if bg["pt_per_px"]:
        store["scale_sync"] = round(cm_per_px / (bg["pt_per_px"] * 2.54 / 72), 1)
    save_floor_scale(store, drawing)
    store["keep_view"] = True
    store.pop("pdf", None)   # готовият PDF е със стария мащаб


def floor_bg_value(bg):
    """Мащабът на фона за лентата: PDF - N от 1:N; картина - % от определения при зареждането."""
    if bg["pt_per_px"]:
        return round(bg["cm_per_px"] / (bg["pt_per_px"] * 2.54 / 72), 1)
    return round(100 * bg["cm_per_px"] / bg["base_cm_per_px"], 1)


def floor_bg_label(bg):
    value = ui_num(floor_bg_value(bg))
    return f"1:{value}" if bg["pt_per_px"] else f"{value} %"


FLOOR_STANDARD_SCALES = (10, 20, 25, 50, 75, 100, 125, 150, 200, 250, 500, 1000)


def places_pages(places):
    """Страниците с местата от Gemini (за всеки брой - една)."""
    pages = []
    for e in places or []:
        for place in e.get("places") or []:
            try:
                pages.append(int(place.get("page") or 1))
            except (TypeError, ValueError, AttributeError):
                pass
    return pages


def floor_auto_scale(store, scale_key, pieces, places):
    """
    Мащабът по елементите (потребителят, 24.11.2026) - веднъж при зареждане на фона: по контурите от векторния
    PDF, иначе по контурите от Gemini (приблизително). PDF - най-близкият стандартен мащаб (до 8 %).
    """
    bg = store["bg"]
    outlines = gemini_outlines(places, bg["page"], bg["w_px"], bg["h_px"])
    _pos, _how, est = drawing_places(pieces, bg["w_px"], bg["h_px"], bg["cm_per_px"], outlines,
                                     bg["shapes"], bg["labels"])
    if not est:
        return
    if bg["pt_per_px"]:
        n = est / (bg["pt_per_px"] * 2.54 / 72)
        near = min(FLOOR_STANDARD_SCALES, key=lambda sc: abs(sc - n) / sc)
        n = near if abs(near - n) / near <= 0.08 else max(1, round(n))
        st.session_state[scale_key] = float(n)
        floor_scale_changed(store, scale_key)
        bg["auto_scale"] = n
    else:
        bg["cm_per_px"] = est
        bg["auto_scale"] = True


def floor_add_dialog(store, pieces, drawing, fkey, row_width_cm, pid=None):
    """Нов елемент - тип и полетата като в таблица 1; „Постави под чертежа“ -> в края на таблицата на чертежа."""
    prefix = f"floor_{fkey}_{store.get('edit_n', 0)}"
    new_type = st.selectbox(t("Какъв елемент да се добави?"), options=list(TYPE_LABELS),
                            format_func=lambda code: t(TYPE_LABELS.get(code, code)), key=f"floor_add_type_{fkey}")
    with st.form(f"{prefix}_add_form", border=False):
        values = floor_element_fields(f"{prefix}_add_{new_type}", new_type, {})
        count = st.number_input(t("Брой"), min_value=1, value=1, step=1, key=f"{prefix}_add_count")
        col_ok, col_no = st.columns(2)
        ok = col_ok.form_submit_button(t("📍 Постави под чертежа"), type="primary", use_container_width=True)
        cancel = col_no.form_submit_button(t("Отказ"), use_container_width=True)
    missing = floor_missing(new_type, values)
    if ok and missing:
        st.error(t("Попълнете: {missing}.", missing=", ".join(missing)))
    elif ok:
        floor_apply(store, pieces, drawing, {"a": "add", "count": int(count),
                                             "values": {**values, "type": new_type, "drawing": drawing or None}},
                    row_width_cm=row_width_cm)
    if cancel:
        close_floor_dialog(store)


def floor_edit_dialog(store, pieces, drawing, fkey, row_width_cm, pid=None):
    """Името и размерите на избрания елемент; при брой над 1 - само този брой (нов ред) или целият ред."""
    p = next((q for q in pieces if q["id"] == pid), None)
    df = st.session_state["edited_df"].reset_index(drop=True)
    if p is None or p["row"] >= len(df):
        close_floor_dialog(store)
    prefix = f"floor_{fkey}_{store.get('edit_n', 0)}"
    st.markdown(f"**{p['label']}** ({t(TYPE_LABELS.get(p['type'], p['type']))})")
    with st.form(f"{prefix}_edit_form_{hashlib.md5(p['id'].encode()).hexdigest()[:8]}", border=False):
        values = floor_element_fields(f"{prefix}_edit_{p['row']}_{p['k']}", p["type"], df.iloc[p["row"]].to_dict())
        every = False
        if p["count"] > 1:
            every = st.checkbox(t("Важи за всички {n} бр. от реда", n=p["count"]), key=f"{prefix}_edit_all",
                                help=t("Без отметка - само този брой: той става нов ред в таблицата."))
        col_ok, col_no = st.columns(2)
        save = col_ok.form_submit_button(t("💾 Запази промените"), type="primary", use_container_width=True)
        cancel = col_no.form_submit_button(t("Отказ"), use_container_width=True)
    missing = floor_missing(p["type"], values)
    if save and missing:
        st.error(t("Попълнете: {missing}.", missing=", ".join(missing)))
    elif save:
        floor_apply(store, pieces, drawing, {"a": "edit", "row": p["row"], "k": p["k"], "values": values,
                                             "all": every}, row_width_cm=row_width_cm)
    if cancel:
        close_floor_dialog(store)


def floor_delete_dialog(store, pieces, drawing, fkey, row_width_cm, pid=None):
    """Потвърждение за изтриване: бройката -1, при 1 бр. - редът."""
    p = next((q for q in pieces if q["id"] == pid), None)
    if p is None:
        close_floor_dialog(store)
    st.write(t("Да се изтрие ли „{name}“? Бройката в таблицата с кофражни елементи намалява с 1 (при 1 бр. редът се маха).",
               name=p["label"]))
    col_yes, col_no = st.columns(2)
    if col_yes.button(t("🗑 Да, изтрий"), type="primary", key=f"floor_{fkey}_del_yes", use_container_width=True):
        floor_apply(store, pieces, drawing, {"a": "delete", "row": p["row"], "k": p["k"]}, row_width_cm=row_width_cm)
    if col_no.button(t("Отказ"), key=f"floor_{fkey}_del_no", use_container_width=True):
        close_floor_dialog(store)


END_NAMES = {"closed_end_1": "край 1", "closed_end_2": "край 2", "closed_end_3": "край 3"}


def floor_merge_dialog(store, pieces, drawing, fkey, row_width_cm, pid=None):
    """
    Обединяване (потребителят, 27.11.2026): избраните с Ctrl / Shift + клик - един „Обединен елемент <име>“.
    Краищата, които опират в друга част, се отварят (с отметка - потвърждение); всяка част става свой ред (1 бр.)
    с групата и мястото си в плана (group_pos - пази се в архива).
    """
    by_id = {p["id"]: p for p in pieces}
    ids = [i for i in store["dialog"].get("ids", []) if i in by_id]
    old = list(dict.fromkeys(by_id[i]["group"] for i in ids if by_id[i]["group"]))   # обединен в избора - целият
    ids = list(dict.fromkeys(ids + [p["id"] for p in pieces if p["group"] and p["group"] in old]))
    if len(ids) < 2:
        close_floor_dialog(store)
    parts = [by_id[i] for i in ids]
    df = st.session_state["edited_df"].reset_index(drop=True)
    existing = {group_of(row) for _, row in df.iterrows()} - {""}
    # цялото име се сменя (потребителят, 30.11.2026) - и „Обединен елемент“, напр. „Асансьорна шахта“
    taken = {group_key(g) for g in existing} - {group_key(g) for g in old}
    default = (group_title(old[0], GROUP_WORD) if old else
               next(f"{GROUP_WORD} Е{n}" for n in range(1, 1000) if group_key(f"Е{n}") not in taken))
    touching = touching_ends(parts, store["positions"])
    st.markdown(t("**Части ({n}):** {names}", n=len(parts), names=", ".join(p["label"] for p in parts)))
    with st.form(f"floor_{fkey}_merge_form", border=False):
        name = st.text_input(t("Име на обединения елемент"), value=default, key=f"floor_{fkey}_merge_name")
        st.caption(t("В сметките, PDF, Excel и офертата излиза като „{name}“ (името може да се смени цялото, напр. "
                     "„Асансьорна шахта“). Допрените части се доближават до бетона, страните по една линия се редят "
                     "като една, край в страната на друга част - 2 x IN.", name=group_ui(name or default)))
        opens = []
        if touching:
            st.markdown(t("**Краища, които опират в друга част** - отварят се (без чело и 2 x EX):"))
        for part_id, col, other in touching:
            p = by_id[part_id]
            label = t("{part}: {end} опира в {other}", part=p["label"], end=t(END_NAMES[col]),
                      other=by_id[other]["label"])
            if _closed_end(df.iloc[p["row"]], col):
                opens.append((p, col, st.checkbox(label, value=True, key=f"floor_{fkey}_open_{part_id}_{col}")))
            else:
                st.caption(t("{label} - вече е отворен.", label=label))
        if not touching:
            st.info(t("Няма краища, които опират в друга част - затворените краища остават затворени."))
        col_ok, col_no = st.columns(2)
        ok = col_ok.form_submit_button(t("🔗 Обедини"), type="primary", use_container_width=True)
        cancel = col_no.form_submit_button(t("Отказ"), use_container_width=True)
    name = (name or "").strip()
    if old and group_key(name) == group_key(old[0]):
        name = old[0]   # същото име - без промяна
    if ok and (not name or group_key(name) in taken):
        st.error(t("Напишете име, което го няма в проекта."))
    elif ok:
        changes = {(p["row"], p["k"]): {"group": name} for p in parts}
        for p, col, on in opens:
            if on:
                changes[(p["row"], p["k"])][col] = False
        # отворените допрени краища - частите се доближават, докато бетонът опре (без празнината от челата)
        kept = {(p["id"], col) for p, col, on in opens if not on}
        shift = close_gaps(parts, store["positions"], [x for x in touching if (x[0], x[1]) not in kept])
        for p in parts:
            pos = store["positions"][p["id"]]
            dx, dy = shift.get(p["id"], (0.0, 0.0))
            pos = {**pos, "x": pos["x"] + dx, "y": pos["y"] + dy}
            values = changes[(p["row"], p["k"])]
            if len(values) > 1:   # отворен край - бетонът остава на мястото си (центърът е с кофража)
                row = {**df.iloc[p["row"]].to_dict(), **values}
                row["height_cm"] = row.get("height_cm") or st.session_state.get("std_height_cm", DEFAULT_HEIGHT_CM)
                layout = row_to_layout(p["type"], pd.Series(row))
                if layout is not None:
                    pos = keep_concrete(pos, p, piece_plan(layout))
            values["group_pos"] = json.dumps({"x": round(pos["x"], 1), "y": round(pos["y"], 1),
                                              "rot": round(pos.get("rot", 0) or 0, 1), "mir": bool(pos.get("mir"))})
        for g in old:   # друго име на вече обединен - и останалите му части (ако не са в избора)
            for p in pieces:
                if p["group"] == g and (p["row"], p["k"]) not in changes:
                    changes[(p["row"], p["k"])] = {"group": name}
        floor_apply(store, pieces, drawing, {"a": "group"}, row_width_cm=row_width_cm,
                    edit=apply_floor_group(df, changes, element_signature))
    if cancel:
        close_floor_dialog(store)


def floor_rename_dialog(store, pieces, drawing, fkey, row_width_cm, pid=None):
    """
    Ново име на обединения елемент (потребителят, 30.11.2026): цялото име, и „Обединен елемент“ - напр.
    „Асансьорна шахта“; сменя се във всички части (колоната „🔗 Обединен елемент“ в таблицата).
    """
    group = store["dialog"].get("group")
    members = [p for p in pieces if p["group"] == group]
    if not group or not members:
        close_floor_dialog(store)
    df = st.session_state["edited_df"].reset_index(drop=True)
    taken = {group_key(group_of(row)) for _, row in df.iterrows()} - {group_key(""), group_key(group)}
    with st.form(f"floor_{fkey}_rename_form", border=False):
        name = st.text_input(t("Име на обединения елемент"), value=group_title(group, GROUP_WORD),
                             key=f"floor_{fkey}_rename_name")
        st.caption(t("Цялото име се сменя - напр. „Асансьорна шахта“ вместо „Обединен елемент Е1“. Излиза така в "
                     "сметките, PDF, Excel и офертата."))
        col_ok, col_no = st.columns(2)
        ok = col_ok.form_submit_button(t("💾 Запази"), type="primary", use_container_width=True)
        cancel = col_no.form_submit_button(t("Отказ"), use_container_width=True)
    name = (name or "").strip()
    if ok and (not name or group_key(name) in taken):
        st.error(t("Напишете име, което го няма в проекта."))
    elif ok and group_key(name) == group_key(group):
        close_floor_dialog(store)
    elif ok:
        changes = {(p["row"], p["k"]): {"group": name} for p in members}
        floor_apply(store, pieces, drawing, {"a": "group"}, row_width_cm=row_width_cm,
                    edit=apply_floor_group(df, changes, element_signature))
    if cancel:
        close_floor_dialog(store)


def floor_ungroup(store, pieces, drawing, group, row_width_cm):
    """„✂️ Раздели“: частите стават отделни елементи (отворените краища остават отворени)."""
    df = st.session_state["edited_df"].reset_index(drop=True)
    changes = {(p["row"], p["k"]): {"group": None, "group_pos": None} for p in pieces if p["group"] == group}
    floor_apply(store, pieces, drawing, {"a": "group"}, row_width_cm=row_width_cm,
                edit=apply_floor_group(df, changes, element_signature))


def save_floor_positions(store, pieces, drawing):
    """
    Местата в 3D плана - с проекта (потребителят, 30.11.2026, лист „3D план“): нагласените (преместени с мишката и
    след промяна от плана); без обединените - те са в group_pos. Записва се само при промяна.
    """
    pid = st.session_state.get("current_project")
    if pid not in st.session_state["projects"]:
        return
    kept = store.get("moved", set()) | store.get("fixed", set())
    positions = {p["id"]: store["positions"][p["id"]] for p in pieces
                 if p["id"] in kept and not p["group"] and p["id"] in store["positions"]}
    try:
        if not projects_store.save_floor_positions(st.session_state["projects"], pid, drawing, positions):
            st.warning(t("⚠️ Местата в 3D плана са твърде много за архива - пазят се само докато страницата е "
                         "отворена."))
    except Exception as exc:  # noqa: BLE001 - местата остават в сесията
        st.warning(t("⚠️ Местата в 3D плана не можаха да се запишат: {error}", error=exc))

def save_group_positions(pieces, positions, ids):
    """Преместен / завъртян обединен елемент - мястото на частите му в таблицата (group_pos) и в архива."""
    df = st.session_state["edited_df"].reset_index(drop=True)
    if "group_pos" not in df.columns:
        df["group_pos"] = None
    df["group_pos"] = df["group_pos"].astype(object)
    by_id = {p["id"]: p for p in pieces}
    for pid in ids:
        pos = positions[pid]
        df.at[by_id[pid]["row"], "group_pos"] = json.dumps(
            {"x": round(pos["x"], 1), "y": round(pos["y"], 1), "rot": round(pos.get("rot", 0) or 0, 1),
             "mir": bool(pos.get("mir"))})
    reset_table_editors()
    st.session_state["edited_df"] = df
    save_current_project()


def close_floor_dialog(store):
    store.pop("dialog", None)
    st.rerun()


def show_floor_dialog(store, pieces, drawing, fkey, row_width_cm):
    """
    Изскачащ прозорец (потребителят, 24.11.2026, вариант 3) - отворен, докато е в store["dialog"] (и при
    презареждане на страницата); затваря се със „Запази“ (floor_apply), „Отказ“ или X.
    """
    kind, pid = store["dialog"]["kind"], store["dialog"].get("pid")
    title, body, width = {"add": (t("➕ Нов елемент"), floor_add_dialog, "large"),
                          "edit": (t("✏️ Размери на елемента"), floor_edit_dialog, "large"),
                          "merge": (t("🔗 Обединяване на елементи"), floor_merge_dialog, "large"),
                          "rename": (t("✏️ Име на обединения елемент"), floor_rename_dialog, "small"),
                          "delete": (t("🗑 Изтриване"), floor_delete_dialog, "small")}[kind]
    st.dialog(title, width=width, on_dismiss=lambda: store.pop("dialog", None))(body)(
        store, pieces, drawing, fkey, row_width_cm, pid)


def render_side_tables(side_tables):
    """
    Страните на обединените елементи в таблицата (потребителят, 30.11.2026): A, A1, B ... - както в PDF-а и
    прегледа, за справка коя дължина коя колона сменя.
    """
    std = st.session_state.get("std_height_cm", DEFAULT_HEIGHT_CM)
    for box, gpart in side_tables:
        with box:
            try:
                sides_df = group_sides_table(fill_default_height(gpart.astype(object), std))
            except Exception as exc:  # noqa: BLE001 - само справка
                st.caption(t("Страните не могат да се покажат - проверете размерите ({error}).", error=exc))
                continue
            if len(sides_df):
                st.markdown("**" + t("Страни (както в PDF-а и прегледа)") + "**")
                st.dataframe(sides_df, hide_index=True, use_container_width=True)
                st.caption(t("Дължините се сменят в таблицата на частите отгоре. Обща страна (две части по една "
                             "линия) - от дължините на двете части."))

def render_floor_edit(store, pieces, drawing, fkey, result, row_width_cm, side):
    """
    Промени от плана (потребителят, 24.11.2026, вариант 3): полетата - в изскачащ прозорец, не под плана.
    Вдясно от плана (side): „➕ Нов елемент“ и „✏️ Размери“ на избрания (или двоен клик върху елемент);
    „🗑 Изтрий“ от лентата - прозорец за потвърждение, „Постави“ - веднага. Всичко отива в таблица 1 (floor_apply).
    """
    by_id = {p["id"]: p for p in pieces}
    sel = getattr(result, "sel", None)
    if sel is not None:   # "" - нищо не е избрано
        store["sel"] = sel or None
    multi = getattr(result, "multi", None)
    if multi is not None:
        store["multi"] = [i for i in multi if i in by_id]
    action = getattr(result, "action", None) or {}
    if action.get("a") == "edit" and action.get("id") in by_id:   # двоен клик
        store["sel"] = action["id"]
        store["dialog"] = {"kind": "edit", "pid": action["id"]}
    elif action.get("a") == "delete" and action.get("id") in by_id:
        store["dialog"] = {"kind": "delete", "pid": action["id"]}
    elif action.get("a") == "paste" and action.get("id") in by_id:
        p = by_id[action["id"]]
        place = {"x": action["x"], "y": action["y"], "rot": action.get("rot", 0), "mir": bool(action.get("mir"))}
        if p["group"]:   # копие на част от обединен елемент - отделен елемент
            row = st.session_state["edited_df"].reset_index(drop=True).iloc[p["row"]].to_dict()
            values = {k: v for k, v in row.items() if k not in ("group", "group_pos", "count")}
            floor_apply(store, pieces, drawing, {"a": "add", "count": 1, "values": values}, place, row_width_cm)
        else:
            floor_apply(store, pieces, drawing, {"a": "copy", "row": p["row"], "k": p["k"]}, place, row_width_cm)

    sel_piece = by_id.get(store.get("sel"))
    with side:
        if st.button(t("➕ Нов елемент"), type="primary", key=f"floor_new_{fkey}", use_container_width=True):
            store["dialog"] = {"kind": "add"}
        if st.button(t("✏️ Размери"), key=f"floor_edit_{fkey}", disabled=sel_piece is None,
                     use_container_width=True,
                     help=t("Името и размерите на избрания елемент (или двоен клик върху него).")):
            store["dialog"] = {"kind": "edit", "pid": sel_piece["id"]}
        multi = [i for i in store.get("multi", []) if i in by_id]
        if st.button(t("🔗 Обедини"), key=f"floor_merge_{fkey}", disabled=len(multi) < 2, use_container_width=True,
                     help=t("Ctrl + клик (или Shift + клик) върху елементите в плана, после „🔗 Обедини“ - един "
                            "обединен елемент с ново име в сметките, PDF, Excel и офертата.")):
            store["dialog"] = {"kind": "merge", "ids": multi}
        if sel_piece and sel_piece["group"]:
            if st.button(t("✏️ Име"), key=f"floor_rename_{fkey}", use_container_width=True,
                         help=t("Ново име на обединения елемент - цялото, напр. „Асансьорна шахта“.")):
                store["dialog"] = {"kind": "rename", "group": sel_piece["group"]}
            if st.button(t("✂️ Раздели"), key=f"floor_split_{fkey}", use_container_width=True,
                         help=t("Частите на „{name}“ стават отделни елементи (отворените краища остават отворени - "
                                "сложете отметките в таблицата с кофражни елементи, ако трябва).", name=group_ui(sel_piece["group"]))):
                floor_ungroup(store, pieces, drawing, sel_piece["group"], row_width_cm)
        st.caption(t("Избран: {name}", name=sel_piece["label"]) if sel_piece
                   else t("Кликнете елемент в плана, за да го изберете."))
        if sel_piece and sel_piece["group"]:
            st.caption(t("🔗 Част от „{name}“.", name=group_ui(sel_piece["group"])))
        st.caption(t("Ctrl + клик - избор на няколко елемента за „🔗 Обедини“."))
    if store.get("dialog"):
        show_floor_dialog(store, pieces, drawing, fkey, row_width_cm)


class StoredFile(io.BytesIO):
    """Запазеният файл на чертежа ({name, type, data}) като качен в st.file_uploader - за разчитането от 3D плана."""
    def __init__(self, file):
        super().__init__(file["data"])
        self.name, self.type, self.size = file["name"], file["type"], len(file["data"])


def drawing_file_ok(file):
    """Файлът на чертежа се отваря (PDF или картина) - иначе 3D планът е без фон."""
    try:
        if file["type"] == "application/pdf":
            with fitz.open(stream=file["data"], filetype="pdf") as doc:
                return doc.page_count > 0
        with Image.open(io.BytesIO(file["data"])) as img:
            img.verify()
        return True
    except Exception:  # noqa: BLE001 - повреден или непълен файл
        return False


def floor_key(drawing):
    """Ключът на чертежа в 3D плана (местата в сесията, полетата на раздела)."""
    return hashlib.md5(f"{st.session_state.get('current_project')}|{drawing}".encode()).hexdigest()[:10]


def render_new_drawing(names):
    """
    „➕ Добави нов чертеж“ (потребителят, 11.12.2026): файл и име (по желание) - запазва се с проекта (без елементи)
    и най-отдолу се добавя още един 3D раздел за него; старите чертежи остават. Без име - името на файла, както при
    разчитането в таб 1 (вече има такъв - „план.pdf (2)“).
    """
    with st.form("new_drawing_form", clear_on_submit=True, border=False):
        name = st.text_input(t("Име на чертежа (по желание):"), placeholder=t("по подразбиране - името на файла"),
                             key="new_drawing_name")
        upload = st.file_uploader(t("Чертеж (PDF или картина):"), type=["pdf", "png", "jpg", "jpeg"],
                                  key="new_drawing_file")
        ok = st.form_submit_button(t("➕ Създай чертежа"), type="primary", use_container_width=True)
    if not ok:
        return
    if upload is None:
        st.warning(t("Изберете файла на чертежа (PDF или картина)."))
        return
    name = name.strip() or unique_drawing_name(upload.name, names)
    if name in names:
        st.warning(t("Името е празно или вече има такъв чертеж."))
        return
    file = keep_drawing_file(name, {"name": upload.name, "type": upload.type, "data": upload.getvalue()})
    store_drawing_file(name, file)   # с проекта в Google Drive (без Drive - само докато страницата е отворена)
    st.session_state.setdefault("floor_open", {})[floor_key(name)] = True
    st.rerun()


def render_floor_reading(drawing, part, names, fkey):
    """
    „🤖 AI разчитане на чертежа“ в раздела на чертежа (потребителят, 11.12.2026): като „Качване на чертеж и AI
    разчитане“ в таб 1, но с файла на чертежа. Чертеж с елементи - „Замени елементите му“ или „Добави като нов
    чертеж“ (нов раздел най-отдолу).
    """
    msg = st.session_state.get("floor_read_msg")
    if msg and msg[0] == drawing:
        st.session_state.pop("floor_read_msg", None)
        st.success(msg[1])
    job = st.session_state.get("reading_job")
    if job and job.get("floor") == drawing:
        render_reading_job(floor=drawing)
        return
    file = drawing_file(drawing)
    with st.expander(t("🤖 AI разчитане на чертежа"), expanded=part.empty and file is not None):
        if file is None:
            st.caption(t("Файлът на чертежа не е зареден - качете го в „🖼️ Чертежът като фон“ отдолу."))
            return
        if not api_key:
            st.warning(t("⚠️ Моля, въведете Gemini API Key в страничното меню."))
            return
        model = st.selectbox(t("Избери AI модел за разчитане:"), READ_MODELS, key=f"floor_ai_model_{fkey}",
                             help=t("Изберете кой модел на Gemini да анализира чертежа."))
        read_mode = "Като картина"
        if file["type"] == "application/pdf":
            read_mode = st.radio(t("Как да се разчете чертежът:"), READ_MODES, format_func=t, horizontal=True,
                                 key=f"floor_read_mode_{fkey}")
        double_check = st.checkbox(t("🔁 Двойна проверка (разчита чертежа два пъти и сравнява)"), value=False,
                                   key=f"floor_double_check_{fkey}",
                                   help=t("Разликите между двете разчитания излизат в забележките на AI - там "
                                          "проверете таблицата. Отнема двойно време и изразходва двойно от "
                                          "безплатното ограничение на ключа."))
        target, replace = drawing, True
        if len(part):
            choice = st.radio(t("Чертеж „{name}“ вече е разчетен в този проект:", name=drawing),
                              ["Замени елементите му", "Добави като нов чертеж"], format_func=t,
                              key=f"floor_read_again_{fkey}")
            replace = choice == "Замени елементите му"
            if not replace:
                target = unique_drawing_name(drawing, names)
                st.caption(t("Елементите ще се добавят като нов чертеж „{name}“ най-отдолу.", name=target))
        if job:
            st.caption(t("⏳ Друг чертеж се разчита в момента - изчакайте го."))
        if st.button(t("🔍 Разчети чертежа с Vision AI"), type="primary", key=f"floor_read_{fkey}",
                     use_container_width=True, disabled=job is not None):
            upload = StoredFile(file)
            try:   # PDF с текстов слой - направо; иначе страниците като изображения
                pdf_bytes = pdf_for_gemini(upload, read_mode)
                processed_img = None if pdf_bytes else process_uploaded_file(upload)
            except Exception as e:
                st.error(t("Грешка при зареждането: {error}", error=e))
                return
            start_reading(api_key, processed_img, pdf_bytes, model, double_check, target, replace, upload,
                          floor=drawing, floor_open=floor_key(target))
            st.rerun()


def floor_store_for_pdf(drawing, part, current):
    """
    Местата и фонът на чертеж за общия 3D PDF: от сесията, ако е отварян в 3D плана; иначе - както при отваряне
    (фонът от файла с мащаба, запазените места, другите - по чертежа или под него).
    """
    fkey = floor_key(drawing)
    opened = st.session_state.get("floor_plans", {}).get(fkey)
    if opened and "auto_key" in opened:
        return opened, fkey
    saved = (current.get("floor") or {}).get(drawing) or {}
    store = {"positions": {pid: dict(pos) for pid, pos in saved.items()}, "bg": None}
    pieces = floor_pieces(part)
    file = drawing_file(drawing)
    if file is not None and drawing_file_ok(file):
        page = int(st.session_state.get(f"floor_bg_page_{fkey}", 1))
        places = st.session_state.get("drawing_places", {}).get(drawing_file_key(drawing))
        if file["type"] == "application/pdf":
            with fitz.open(stream=file["data"], filetype="pdf") as doc:
                if f"floor_bg_page_{fkey}" not in st.session_state:   # страницата с плана (от разчитането)
                    pages = [pg for pg in places_pages(places) if pg <= doc.page_count]
                    page = max(set(pages), key=pages.count) if pages else 1
                page = min(max(page, 1), doc.page_count)
        bg = store["bg"] = floor_background(file, page)
        bg["page"] = page
        scale_key = f"floor_bg_scale_{fkey}"
        if bg["pt_per_px"]:
            bg["cm_per_px"] = bg["pt_per_px"] * 2.54 / 72 * float(st.session_state.get(scale_key, 50.0))
        if st.session_state.get(f"floor_auto_{fkey}", True):
            if scale_key not in st.session_state:
                floor_auto_scale(store, scale_key, pieces, places)
            auto, _how, _scale = drawing_places(
                pieces, bg["w_px"], bg["h_px"], bg["cm_per_px"],
                gemini_outlines(places, page, bg["w_px"], bg["h_px"]), bg["shapes"], bg["labels"])
            store["positions"] = {**auto, **store["positions"]}
        saved_width = (current.get("floor_bg") or {}).get(drawing)
        if saved_width:
            bg["cm_per_px"] = saved_width / bg["w_px"]
    for p in pieces:   # обединените - на местата си от таблицата
        if p["group_pos"]:
            store["positions"][p["id"]] = dict(p["group_pos"])
    ids = {p["id"] for p in pieces}
    known = {pid: pos for pid, pos in store["positions"].items() if pid in ids}
    bg = store["bg"]
    store["positions"] = default_positions(pieces, known,
                                           row_width_cm=bg["w_px"] * bg["cm_per_px"] if bg else ROW_WIDTH_CM)
    return store, fkey


def floor_pdf(drawing, part, current, store, fkey):
    """3D PDF на един чертеж (на езика на документа - вика се в document_language); фонът - целият лист."""
    info = {"project": current["name"], "client": current["client"] or dt("Няма посочен клиент"),
            "drawing": drawing,
            "date": current["date"].strftime("%d.%m.%Y") if hasattr(current["date"], "strftime") else ""}
    background = None
    bg = store.get("bg")
    if bg and st.session_state.get(f"floor_bg_pdf_{fkey}", True):
        background = {"image": Image.open(io.BytesIO(bg["jpeg"])), "cm_per_px": bg["cm_per_px"], "full": True}
    return generate_floor_pdf(floor_pieces(part), store["positions"], info, background)


def floor_pdf_all(groups, current):
    """Общият 3D PDF (потребителят, 11.12.2026): по една страница за всеки чертеж с елементи."""
    out = fitz.open()
    for drawing, part in groups:
        if part.empty:
            continue
        store, fkey = floor_store_for_pdf(drawing, part, current)
        with fitz.open(stream=floor_pdf(drawing, part, current, store, fkey), filetype="pdf") as doc:
            out.insert_pdf(doc)
    data = out.tobytes()
    out.close()
    return data


@st.fragment
def render_floor_tab(df_calc, current):
    st.subheader(t("🏗️ 3D план"))
    if st.session_state.pop("floor_saved", False):
        st.success(t("✅ Таблицата с кофражни елементи е обновена и проектът е записан."))
    df_calc = df_calc.reset_index(drop=True)   # редовете по позиция - както в таблица 1 (промените от плана)
    # всички чертежи един под друг, и новите - още без елементи (потребителят, 11.12.2026)
    groups = [(name, part) for name, part in project_drawing_groups(df_calc) if len(part) or name]
    if not groups:   # празен проект - първият елемент може и от плана
        st.info(t("ℹ️ Няма елементи - добавете ги с „➕ Нов елемент“ вдясно от плана или в таблицата с кофражни елементи."))
        groups = [("", df_calc.iloc[0:0])]
    names = [name for name, _part in groups]
    opened = st.session_state.setdefault("floor_open", {})
    job = st.session_state.get("reading_job") or {}
    for i, (drawing, part) in enumerate(groups):
        fkey = floor_key(drawing)
        # сгънати (по-малко памет и по-бързо в облака) - отворен е последният, докато не се смени на ръка
        is_open = opened.get(fkey, i == len(groups) - 1) or (bool(drawing) and job.get("floor") == drawing)
        with st.container(border=True, key=f"floor_section_{fkey}"):
            render_floor_drawing(i, drawing, part, names, current, fkey, is_open)
    # най-долу: нов чертеж (още един такъв раздел), езикът на PDF-ите и общият PDF
    with_all = sum(1 for _name, g in groups if len(g)) > 1   # при повече от един чертеж с елементи
    col_new, col_lang, col_all = st.columns(3, vertical_alignment="bottom")
    with col_new.popover(t("➕ Добави нов чертеж"), use_container_width=True):
        render_new_drawing(names)
    with col_lang:
        floor_lang = doc_language_select("doc_lang_floor")
    if with_all and col_all.button(t("📚 Общ 3D PDF (всички чертежи)"), key="make_floor_pdf_all",
                                   type="primary", use_container_width=True,
                                   help=t("По една страница за всеки чертеж - с местата и фона, запазени за него.")):
        with st.spinner(t("Чертане на 3D плана...")), document_language(floor_lang):
            st.session_state["floor_pdf_all"] = floor_pdf_all(groups, current)
    if with_all and st.session_state.get("floor_pdf_all"):
        st.download_button(t("📥 Изтегли общия 3D план (PDF)"), data=st.session_state["floor_pdf_all"],
                           file_name="Teko_3D_Plan_vsichki.pdf", mime="application/pdf", use_container_width=True,
                           key="download_floor_pdf_all")


def render_floor_drawing(i, drawing, part, names, current, fkey, is_open):
    """Един чертеж в 3D плана: заглавие, име, сгъване, AI разчитане, фонът, планът, елементите и неговият 3D PDF."""
    col_title, col_name, col_open = st.columns([5, 1, 1], vertical_alignment="bottom")
    col_title.markdown("### 📄 " + drawing_title(i, drawing))
    col_title.caption(t("{n} елемента", n=len(part)))
    opened = st.session_state.setdefault("floor_open", {})
    if drawing:   # „Без чертеж (въведени ръчно)“ - без име (както в таблицата)
        with col_name.popover(t("✏️ Име"), use_container_width=True):
            new_name = st.text_input(t("Име на чертежа:"), value=drawing, key=f"floor_rename_drawing_{fkey}")
            if st.button(t("✏️ Преименувай"), key=f"floor_rename_drawing_ok_{fkey}", type="primary",
                         use_container_width=True):
                error = rename_drawing_everywhere(drawing, new_name, names)
                if error:
                    st.warning(error)
                else:
                    opened[floor_key(new_name.strip())] = is_open
                    st.rerun()
    col_open.button(t("▾ Сгъни") if is_open else t("▸ Отвори"), key=f"floor_toggle_{fkey}",
                    use_container_width=True, on_click=lambda: opened.__setitem__(fkey, not is_open))
    if not is_open:
        return
    if drawing:
        render_floor_reading(drawing, part, names, fkey)
    plans = st.session_state.setdefault("floor_plans", {})
    if fkey not in plans:   # местата, запазени с проекта (30.11.2026) - остават, където са (не се местят по чертежа)
        saved = (current.get("floor") or {}).get(drawing) or {}
        plans[fkey] = {"positions": {pid: dict(pos) for pid, pos in saved.items()}, "bg": None, "reset": 0,
                       "fixed": set(saved)}
    store = plans[fkey]
    pieces = floor_pieces(part)

    places = None   # местата от Gemini - само за разчетения чертеж
    with st.expander(t("🖼️ Чертежът като фон"), expanded=True):
        auto_on = st.checkbox(t("📍 Постави елементите по чертежа"), value=True, key=f"floor_auto_{fkey}",
                              help=t("Местата от разчитането с Gemini (приблизително) и от контурите на бетона във "
                                     "векторен PDF (точно). Елементите, преместени с мишката, остават, където са."))
        # фонът - сам от разчетения в таб 1 чертеж; друг файл - само ако няма или трябва друг
        own = drawing_file(drawing)
        other = st.file_uploader(t("Друг файл за фон (PDF или картина) - само ако не е разчетеният в таб 1:")
                                 if own else t("Чертеж (PDF или картина):"),
                                 type=["pdf", "png", "jpg", "jpeg"], key=f"floor_bg_file_{fkey}")
        file = None
        if store.get("bg_off"):   # скрит с „Скрий фона“
            if st.button(t("🖼️ Покажи фона"), key=f"floor_bg_on_{fkey}"):
                store["bg_off"] = False
                st.rerun(scope="fragment")
        elif other is not None:
            file = {"name": other.name, "type": other.type, "data": other.getvalue()}
            if own is None and drawing:   # файлът на чертежа (напр. стар проект) - запазва се с проекта
                st.session_state.setdefault("drawing_files", {})[drawing_file_key(drawing)] = file
                store_drawing_file(drawing, file)
        elif own:
            file = own
            places = st.session_state.get("drawing_places", {}).get(drawing_file_key(drawing))
            st.caption(t("Фонът е чертежът от таб 1: „{name}“.", name=own["name"]))
        elif drawing and projects_store.has_drive():
            st.caption(t("Файлът на „{name}“ не е запазен с проекта - качете го тук (ще се запази) или го "
                         "разчетете в таб 1.", name=drawing))
        elif drawing:
            st.caption(t("Файлът на „{name}“ не е зареден (пази се само докато страницата е отворена) - качете го "
                         "тук или в таб 1.", name=drawing))
        if file is not None and not drawing_file_ok(file):   # повреден файл - без фон, другите чертежи остават
            st.warning(t("⚠️ Файлът „{name}“ не може да се отвори - качете го отново тук.", name=file["name"]))
            file = None
        if file is not None:
            page = 1
            if file["type"] == "application/pdf":
                with fitz.open(stream=file["data"], filetype="pdf") as doc:
                    n_pages = doc.page_count
                if n_pages > 1:
                    pages = [pg for pg in places_pages(places) if pg <= n_pages]   # страницата с плана
                    page = st.number_input(t("Страница:"), min_value=1, max_value=n_pages,
                                           value=max(set(pages), key=pages.count) if pages else 1, step=1,
                                           key=f"floor_bg_page_{fkey}")
            src = (file["name"], len(file["data"]), page, len(places_pages(places)))
            if store["bg"] is None or store["bg"].get("src") != src:
                store["bg"] = floor_background(file, page)
                store["bg"]["src"], store["bg"]["page"] = src, page
                scale_key = f"floor_bg_scale_{fkey}"
                if store["bg"]["pt_per_px"]:  # PDF - по мащаба 1:N (по подразбиране 1:50)
                    st.session_state.setdefault(scale_key, 50.0)
                    floor_scale_changed(store, scale_key)
                if auto_on:   # мащабът - по елементите на чертежа
                    floor_auto_scale(store, scale_key, pieces, places)
                store["bg"]["base_cm_per_px"] = store["bg"]["cm_per_px"]   # „↺“ - определеният при зареждането
                saved_width = (current.get("floor_bg") or {}).get(drawing)
                if saved_width:   # нагласеният на ръка - с проекта (потребителят, 02.12.2026)
                    store["bg"]["cm_per_px"] = saved_width / store["bg"]["w_px"]
                    if store["bg"]["pt_per_px"]:
                        st.session_state[scale_key] = round(
                            store["bg"]["cm_per_px"] / (store["bg"]["pt_per_px"] * 2.54 / 72), 1)
        if file is None:
            store["bg"] = None
        bg = store["bg"]
        if bg:
            bg.setdefault("base_cm_per_px", bg["cm_per_px"])
            col_scale, col_op = st.columns(2)
            if bg["pt_per_px"]:
                scale_key = f"floor_bg_scale_{fkey}"
                if "scale_sync" in store:   # след „💾 Запази мащаба“
                    st.session_state[scale_key] = store.pop("scale_sync")
                st.session_state[scale_key] = float(st.session_state.get(scale_key, 50.0))
                col_scale.number_input(t("Мащаб на чертежа 1:"), min_value=1.0, step=0.1, format="%.1f",
                                       key=scale_key, on_change=floor_scale_changed, args=(store, scale_key, drawing),
                                       help=t("Мащабът, в който е начертан листът (напр. 1:50). Сканиран лист "
                                              "може да е с друг размер - тогава го нагласете с − / + в групата "
                                              "„🗺️ Фон“ над плана."))
            bg["opacity"] = col_op.slider(t("Видимост на фона"), 0.1, 1.0, 0.45, 0.05, key=f"floor_bg_op_{fkey}")
            if st.button(t("🙈 Скрий фона"), key=f"floor_bg_del_{fkey}"):
                store["bg"], store["bg_off"] = None, True
                st.rerun(scope="fragment")
            st.checkbox(t("Фонът в PDF-а (бледо, под елементите)"), value=True, key=f"floor_bg_pdf_{fkey}")
            manual = abs(bg["cm_per_px"] / bg["base_cm_per_px"] - 1) > 1e-6
            if manual:
                st.caption(t("🗺️ Мащабът на чертежа е нагласен на ръка ({scale}) и се пази с проекта; „↺“ в "
                             "оранжевата група над плана връща определения при зареждането.",
                             scale=floor_bg_label(bg)))
            elif bg.get("auto_scale"):
                st.caption(t("📏 Мащабът е определен по елементите на чертежа: 1:{n}.", n=bg["auto_scale"])
                           if bg["pt_per_px"] else t("📏 Мащабът е определен по елементите на чертежа."))

    bg = store["bg"]
    bg_data = None
    if bg:
        bg_data = {"url": bg["url"], "w": bg["w_px"] * bg["cm_per_px"], "h": bg["h_px"] * bg["cm_per_px"],
                   "opacity": bg.get("opacity", 0.45), "base_w": bg["w_px"] * bg["base_cm_per_px"],
                   "pdf": bool(bg["pt_per_px"]), "n": floor_bg_value(bg)}
    ids = {p["id"] for p in pieces}
    # местата от чертежа (потребителят, 24.11.2026) - наново при друг фон, мащаб или елементи; преместените с
    # мишката остават
    auto_key = (bg["src"] if bg else None, bg["cm_per_px"] if bg else None, auto_on, tuple(sorted(ids)))
    if store.pop("keep_places", False) and store.get("auto_key") != auto_key:   # след „💾 Запази мащаба“
        store["auto_key"] = auto_key
        store.setdefault("fixed", set()).update(pid for pid in store["positions"] if pid in ids)
        save_floor_positions(store, pieces, drawing)
    if store.get("auto_key") != auto_key:
        auto, how = {}, {}
        if bg and auto_on:
            auto, how, _scale = drawing_places(
                pieces, bg["w_px"], bg["h_px"], bg["cm_per_px"],
                gemini_outlines(places, bg["page"], bg["w_px"], bg["h_px"]), bg["shapes"], bg["labels"])
        moved_ids = store.setdefault("moved", set())
        fixed_ids = store.setdefault("fixed", set())   # след промяна от плана - остават, където са
        kept = moved_ids | fixed_ids
        store["positions"] = {pid: pos for pid, pos in store["positions"].items() if pid in kept}
        store["positions"].update({pid: pos for pid, pos in auto.items() if pid not in kept})
        store["how"] = {**{pid: h for pid, h in store.get("how", {}).items() if pid in fixed_ids - moved_ids},
                        **{pid: h for pid, h in how.items() if pid not in kept}}
        store["auto_key"] = auto_key
        store["auto_n"] = store.get("auto_n", 0) + 1   # компонентът взима новите места
        store.pop("pdf", None)
        st.session_state.pop("floor_pdf_all", None)   # и общият 3D PDF
    # обединените елементи - на местата си от таблицата (group_pos, пази се в архива); веднъж за всяка стойност
    # (фрагментът се презарежда със старата таблица - иначе ще ги върне назад)
    seen = store.setdefault("group_seen", {})
    for p in pieces:
        if p["group_pos"] and seen.get(p["id"]) != p["group_pos"]:
            store["positions"][p["id"]] = dict(p["group_pos"])
            store.setdefault("fixed", set()).add(p["id"])
            seen[p["id"]] = p["group_pos"]
    known = {pid: pos for pid, pos in store["positions"].items() if pid in ids}
    # новите елементи - на редове под чертежа (фонът е от y = 0 нагоре), оттам се влачат до мястото си
    store["positions"] = default_positions(pieces, known,
                                           row_width_cm=bg_data["w"] if bg_data else ROW_WIDTH_CM)

    st.caption(t("Влачете елементите с мишката до мястото им (приблизително е достатъчно). Клик върху елемент го "
                 "избира: кръгчето над него го върти под всякакъв ъгъл (през 5°, със Shift - през 1°), „Ъгъл“ - "
                 "точен ъгъл, „↺ 90°“ / „↻ 90°“ (или клавиш R) - на 90°, „⇋ Огледално“ (или M) го обръща. Колелцето "
                 "приближава, влачене на празно място мести изгледа. Местата, които нагласите, се пазят с проекта."))
    st.caption(t("„➕ Нов елемент“ (вдясно от плана) и „✏️ Размери“ на избрания елемент (или двоен клик върху него) "
                 "отварят прозорец с полетата. В лентата: „⧉ Копирай“ (Ctrl+C) и „📋 Постави“ (Ctrl+V - там, където "
                 "е мишката) - още един брой, „🗑 Изтрий“ (Delete). Промените отиват направо в таблицата с кофражни "
                 "елементи и се записват - незаписаните промени в нея се губят."))
    if bg and auto_on:
        how = list(store.get("how", {}).values())
        if how:
            st.caption(t("📍 По чертежа: {n} от {total} елемента ({pdf} по контура в PDF-а, {gemini} по Gemini - "
                         "приблизително). Другите са под чертежа - влачете ги до мястото им.", n=len(how),
                         total=len(pieces), pdf=how.count("pdf"), gemini=how.count("gemini")))
        else:
            st.caption(t("📍 Местата на елементите не са намерени в чертежа (няма места от разчитането и контури в "
                         "PDF-а до имената им) - влачете ги с мишката."))
    # нов ключ при ново поставяне по чертежа - иначе компонентът връща старите места и ги записва като преместени
    ckey = f"floor_{fkey}_{store['reset']}_{store.get('auto_n', 0)}_{store.get('edit_n', 0)}"
    data = {
        "pieces": [{**{k: p[k] for k in ("id", "label", "poly", "rings", "forms", "cx", "cy", "w", "h", "group")},
                    "gtitle": group_title(p["group"], t(GROUP_WORD)) if p["group"] else ""}
                   for p in pieces],
        "positions": store["positions"],
        "bg": bg_data,
        "token": f"{ckey}|{bg_data['w'] if bg_data else 0}",
        "view_key": fkey,
        "keep_view": store.pop("keep_view", False),
        "select": store.get("sel"),
        "texts": {"rotl": t("↺ 90°"), "rotr": t("↻ 90°"), "angle": t("Ъгъл:"), "mir": t("⇋ Огледално"),
                  "fit": t("⤢ Целият план"),
                  "hint": t("Влачете елементите; клик върху елемент го избира."),
                  "selected": t("Избран: {name} - кръгчето го върти.", name="{name}"),
                  "copy": t("⧉ Копирай"), "paste": t("📋 Постави"), "del": t("🗑 Изтрий"),
                  "copied": t("Копиран: {name} - Ctrl+V го поставя там, където е мишката.", name="{name}"),
                  "multi": t("Избрани {n} - „🔗 Обедини“ вдясно ги обединява (Ctrl + клик - добави / махни).",
                             n="{n}"),
                  "group": "🔗 {name}",
                  "bg": t("🗺️ Фон:"), "bgminus": "−", "bgplus": "+", "bgreset": "↺",
                  "bgtip": t("Мащабът само на чертежа отдолу: − / + - с 1 % (със Shift - с 0,1 %), само на екрана; "
                             "„💾 Запази мащаба“ го записва. Елементите остават в истинските си размери - нагласете "
                             "чертежа, докато бетонът му съвпадне с тях."),
                  "bgresettip": t("Мащабът, определен при зареждането на чертежа"),
                  "bgsave": t("💾 Запази мащаба"),
                  "bgsavetip": t("Записва мащаба с проекта; елементите остават, където са."),
                  "dec": "." if ui_lang() == "en" else ","},
    }
    col_plan, col_side = st.columns([5, 1])   # вдясно - „➕ Нов елемент“ и „✏️ Размери“
    with col_plan:
        result = floor_component()(data=data, key=ckey, on_positions_change=lambda: None,
                                   on_sel_change=lambda: None,
                                   on_action_change=lambda: None, on_multi_change=lambda: None)
    moved = getattr(result, "positions", None)
    if moved:
        moved = {pid: pos for pid, pos in moved.items() if pid in ids}
        changed = {pid for pid, pos in moved.items() if store["positions"].get(pid) != pos}
        if changed:
            store.setdefault("moved", set()).update(changed)   # остават при ново поставяне по чертежа
            store["positions"].update(moved)
            store.pop("pdf", None)  # готовият PDF е със старите места
            st.session_state.pop("floor_pdf_all", None)   # и общият 3D PDF
            by_id = {p["id"]: p for p in pieces}
            grouped = [pid for pid in changed if by_id[pid]["group"]]
            if grouped:   # обединен елемент - мястото се записва (остава след F5)
                save_group_positions(pieces, store["positions"], grouped)
                seen.update({pid: dict(store["positions"][pid]) for pid in grouped})
            save_floor_positions(store, pieces, drawing)   # другите - в лист „3D план“
    action = getattr(result, "action", None) or {}
    # „💾 Запази мащаба“ (потребителят, 03.12.2026): − / + / ↺ са само на екрана, тук идва последната ширина;
    # елементите остават, където са (запазват се като нагласени - и след F5)
    if bg and action.get("a") in ("bg_scale", "bg_reset"):
        if action["a"] == "bg_scale" and action.get("w"):
            base_w = bg["w_px"] * bg["base_cm_per_px"]
            width = min(max(float(action["w"]), base_w / 10), base_w * 10)
            set_floor_bg_scale(store, drawing, width / bg["w_px"])
        else:
            set_floor_bg_scale(store, drawing, bg["base_cm_per_px"])
        store["keep_places"] = True
        st.rerun(scope="fragment")
    render_floor_edit(store, pieces, drawing, fkey, result, bg_data["w"] if bg_data else ROW_WIDTH_CM, col_side)
    if bg:
        with col_side:
            st.caption(t("🗺️ **Мащаб на чертежа:** − / + в оранжевата група „🗺️ Фон“ над плана сменят размера само на чертежа "
                         "отдолу (със Shift - по-фино), само на екрана. Нагласете го, докато бетонът на чертежа съвпадне с "
                         "елементите, и натиснете „💾 Запази мащаба“ - пази се с проекта, елементите остават, където са."))

    col_reset, col_pdf = st.columns(2, vertical_alignment="bottom")
    if col_reset.button(t("↺ Подреди наново"), key=f"floor_reset_{fkey}",
                        help=t("Връща елементите на местата им по чертежа, другите - един до друг под него "
                               "(преместеното с мишката се губи).")):
        store["positions"], store["moved"], store["fixed"] = {}, set(), set()
        store.pop("auto_key", None)
        store["reset"] += 1
        store.pop("pdf", None)
        st.session_state.pop("floor_pdf_all", None)
        save_floor_positions(store, pieces, drawing)   # запазените места се махат
        st.rerun(scope="fragment")
    # езикът - от полето най-долу в таба (стойността му е известна още преди да се покаже)
    floor_lang = st.session_state.get("doc_lang_floor", next(iter(DOC_LANGUAGES)))
    if col_pdf.button(t("📄 Генерирай 3D PDF на този чертеж"), type="primary", key=f"make_floor_pdf_{fkey}",
                      use_container_width=True, disabled=not pieces):
        with st.spinner(t("Чертане на 3D плана...")), document_language(floor_lang):
            store["pdf"] = floor_pdf(drawing, part, current, store, fkey)   # имената - на езика на документа
    if store.get("pdf"):
        st.download_button(t("📥 Изтегли 3D плана на чертежа (PDF)"), data=store["pdf"],
                           file_name=f"Teko_3D_Plan{file_suffix(drawing)}.pdf", mime="application/pdf",
                           use_container_width=True, key=f"download_floor_pdf_{fkey}")


# === Корекции и въпроси с AI (потребителят, 30.11.2026): разговор с Gemini Flash под 3D плана ===
AI_CHATS = {"table": "ai_chat", "takt": "ai_chat_takt"}   # разговорът в таб 1 и в „Тактово редене“ - отделни


def ai_messages(scope="table"):
    """Разговорът на отворения проект - само докато страницата е отворена (приетите промени са в таблицата)."""
    return st.session_state.setdefault(AI_CHATS[scope], {}).setdefault(st.session_state.get("current_project"), [])


def ai_send(df_calc, message=None, audio=None, scope="table"):
    """Реплика към Gemini (текст или глас); отговорът и проверените действия - в разговора („Приеми“ / „Откажи“)."""
    messages = ai_messages(scope)
    df = st.session_state["edited_df"].reset_index(drop=True)
    try:
        totals = project_requirements(df_calc)
    except Exception:
        totals = None
    takt_info, takt_list = (takt_for_ai(df_calc) if scope == "takt" else (None, []))
    history = [{"role": m["role"], "text": m["text"]} for m in messages]
    if message:
        messages.append({"role": "user", "text": message})
    try:
        with st.spinner(t("Gemini мисли...")):
            answer, model = ai_chat.ask(api_key, df, history, message=message, audio=audio,
                                        std_height=st.session_state.get("std_height_cm", DEFAULT_HEIGHT_CM),
                                        language=ui_lang(), totals=totals, section=scope, takt=takt_info)
    except Exception as e:
        messages.append({"role": "ai", "text": t("⚠️ Грешка: {error}", error=e)})
        return
    if audio:
        messages.append({"role": "user", "text": "🎤 " + (answer.get("heard") or t("(не се разбра)"))})
    drawings = [d for d in df.get("drawing", pd.Series(dtype=object)).dropna().astype(str).unique() if d]
    all_actions = answer.get("actions") or []
    takt_actions = [a for a in all_actions if a.get("op") in ai_chat.TAKT_OPS]
    actions, errors = ai_chat.validate_actions(df, [a for a in all_actions if a.get("op") not in ai_chat.TAKT_OPS],
                                               drawings, group_key=group_key)
    if scope == "takt":
        takt_actions, takt_errors = ai_chat.validate_takt_actions(takt_actions, len(takt_list),
                                                                  int(stored_takt()["count"]))
        errors += takt_errors
    else:
        errors += [t("„{op}“ - само в раздела „Тактово редене“", op=a.get("op")) for a in takt_actions]
        takt_actions = []
    entry = {"role": "ai", "text": answer.get("answer") or "", "errors": errors, "model": model}
    changes = []
    if actions:
        changes += ai_chat.apply_actions(df, actions, group_key=group_key)[1]
    if takt_actions:
        changes += ai_chat.apply_takt_actions(stored_takt(), takt_actions, takt_list)[1]
    if changes:
        entry.update(actions=actions, takt_actions=takt_actions, takt_units=takt_list, changes=changes,
                     status="pending", table=json.dumps(ai_chat.table_for_ai(df), ensure_ascii=False))
    messages.append(entry)


def takt_for_ai(df_calc):
    """Разпределението по тактовете за Gemini и единиците по номера [{"id", "label", "takt"}]."""
    settings = stored_takt()
    try:
        units, assign, takts, need, at_once = takt_result(df_calc, settings)
    except Exception:
        return None, []
    listed = [{"id": u["id"], "label": u["label"], "takt": assign.get(u["id"])} for u in units]
    info = {"count": int(settings["count"]), "tolerance_percent": settings["tol"], "use_in_offer": bool(settings["use"]),
            "units": [{"unit": i, "element": u["label"], "area": round(u["area"], 2), "takt": assign.get(u["id"]),
                       "pinned": u["id"] in settings["pins"]} for i, u in enumerate(units)],
            "takts": [{"takt": tk["takt"], "area": round(tk["area"], 2), "articles": tk["bom"]} for tk in takts],
            "need_total": int(sum(need.values())), "at_once_total": int(sum(at_once.values()))}
    return info, listed


def ai_apply(entry):
    """„Приеми“: промените - в таблицата и в проекта (както промяна от 3D плана); предишната - за „Върни“."""
    df = st.session_state["edited_df"].reset_index(drop=True)
    if json.dumps(ai_chat.table_for_ai(df), ensure_ascii=False) != entry["table"]:
        entry["status"] = "stale"   # таблицата е сменена след отговора - номерата на редовете може да са други
        st.rerun()
    pid = st.session_state.get("current_project")
    for key in ("ai_undo", "ai_undo_takt"):   # „Върни“ - само последното „Приеми“
        st.session_state.get(key, {}).pop(pid, None)
    if entry.get("actions"):
        new_df, _changes = ai_chat.apply_actions(df, entry["actions"], group_key=group_key)
        st.session_state.setdefault("ai_undo", {})[pid] = df
        reset_table_editors()
        st.session_state["edited_df"] = thickness_to_walls(new_df, migrate=False)
        save_current_project()
    if entry.get("takt_actions"):   # тактовете (01.12.2026) - настройките и закрепените единици
        old = stored_takt()
        new, _changes = ai_chat.apply_takt_actions(old, entry["takt_actions"], entry["takt_units"])
        st.session_state.setdefault("ai_undo_takt", {})[pid] = old
        save_takt(new)
    st.session_state.pop("excel_bytes", None)
    st.session_state.pop("floor_pdf_all", None)
    entry["status"] = "applied"
    st.rerun()


def ai_undo(scope="table"):
    """„↩ Върни“: таблицата отпреди последното „Приеми“ (едно и също за двата разговора - таблицата е една)."""
    pid = st.session_state.get("current_project")
    old = st.session_state.get("ai_undo", {}).pop(pid, None)
    old_takt = st.session_state.get("ai_undo_takt", {}).pop(pid, None)
    if old is None and old_takt is None:
        return
    if old is not None:
        reset_table_editors()
        st.session_state["edited_df"] = old
        save_current_project()
    if old_takt is not None:
        save_takt(old_takt)
    st.session_state.pop("excel_bytes", None)
    st.session_state.pop("floor_pdf_all", None)
    ai_messages(scope).append({"role": "ai", "text": t("↩ Последната приета промяна е върната.")})
    st.rerun()


def render_ai_chat(df_calc, scope="table"):
    """
    „💬 Корекции и въпроси с AI“ под 3D плана: команда или въпрос с текст или с глас (🎤); Gemini Flash връща
    действия, приложението ги проверява и показва „беше → става“; в таблицата - само след „✅ Приеми“.
    scope="takt" - същото в „Тактово редене“ (отделен разговор и ключове, винаги разгънато).
    """
    messages = ai_messages(scope)
    p = "" if scope == "table" else f"{scope}_"   # ключовете на полетата - различни за двата разговора
    with st.expander(t("💬 Корекции и въпроси с AI (Gemini)"), expanded=bool(messages) or scope != "table"):
        if scope == "takt":
            st.caption(t("Напишете или кажете, напр. „К5 и К7 в такт 2“, „3 такта“, „допуск 15 %“, „разпредели "
                         "наново“, „колко вертикализатора спестяваме?“. Промените влизат само след „✅ Приеми“; "
                         "разговорът се пази, докато страницата е отворена, приетите промени - с проекта."))
        else:
            st.caption(t("Напишете или кажете, напр. „К16 да е 40 x 40“, „всички стени на чертеж 2 - височина 300“, "
                         "„изтрий L3“, „колко колони има?“. Промените влизат в таблицата само след „✅ Приеми“; "
                         "разговорът се пази, докато страницата е отворена, приетите промени - с проекта."))
        history_box = st.container()
        if not api_key:
            st.info(t("Няма Gemini API ключ - въведете го в страничното меню."))
        else:
            col_text, col_voice = st.columns([3, 1], vertical_alignment="bottom")
            with col_text:
                with st.form(f"{p}ai_chat_form", clear_on_submit=True, border=False):
                    col_in, col_btn = st.columns([5, 1], vertical_alignment="bottom")
                    text = col_in.text_input(t("Команда или въпрос"), key=f"{p}ai_chat_text",
                                             placeholder=t("напр. К5 в такт 2" if scope == "takt"
                                                           else "напр. К16 да е 40 x 40"))
                    sent = col_btn.form_submit_button(t("➤ Изпрати"), use_container_width=True)
            with col_voice:
                voice = st.audio_input(t("🎤 Кажете"), key=f"{p}ai_chat_voice")
            if sent and text.strip():
                ai_send(df_calc, message=text.strip(), scope=scope)
            if voice is not None:
                data = voice.getvalue()
                digest = hashlib.sha1(data).hexdigest()
                if st.session_state.get(f"{p}ai_voice_done") != digest:   # един запис - една заявка
                    st.session_state[f"{p}ai_voice_done"] = digest
                    ai_send(df_calc, audio=data, scope=scope)
        with history_box:
            for i, m in enumerate(messages):
                with st.chat_message("user" if m["role"] == "user" else "assistant"):
                    st.markdown(m["text"] or "…")
                    for err in m.get("errors", []):
                        st.warning(t("Действие, което не може да се приложи: {error}", error=err))
                    if not m.get("changes"):
                        continue
                    st.dataframe(pd.DataFrame([{t("Елемент"): c["element"], t("Какво"): t(c["what"]),
                                                t("Беше"): c["was"], t("Става"): c["becomes"]}
                                               for c in m["changes"]]), hide_index=True, use_container_width=True)
                    status = m.get("status")
                    if status == "pending":
                        col_ok, col_no, _ = st.columns([1, 1, 3])
                        if col_ok.button(t("✅ Приеми"), key=f"{p}ai_ok_{i}", type="primary"):
                            ai_apply(m)
                        if col_no.button(t("✖ Откажи"), key=f"{p}ai_no_{i}"):
                            m["status"] = "rejected"
                            st.rerun()
                    elif status == "applied":
                        st.success(t("✅ Прието - записано в таблицата и в проекта."))
                    elif status == "rejected":
                        st.caption(t("✖ Отказано - таблицата не е променена."))
                    elif status == "stale":
                        st.warning(t("Таблицата е сменена след този отговор - напишете командата отново."))
            pid = st.session_state.get("current_project")
            if (st.session_state.get("ai_undo", {}).get(pid) is not None
                    or st.session_state.get("ai_undo_takt", {}).get(pid) is not None):
                if st.button(t("↩ Върни последната приета промяна"), key=f"{p}ai_undo_btn"):
                    ai_undo(scope)


# === Тактово редене (потребителят, 01.12.2026; логиката - в takt.py и „ТАКТОВО РЕДЕНЕ“ по-горе) ===
@st.fragment
def takt_distribution_bytes(df_calc, current, settings):
    """
    Excel „Разпределение на елементите по тактове“ (потребителят, 27.12.2026; вика се в document_language): за
    всеки такт - елементите му (еднаквите бройки от един ред - заедно), броят и площта.
    """
    _units, _assign, takts, _need, _at_once = takt_result(df_calc, settings)
    data = []
    for tk in takts:
        rows = {}
        for u in tk["units"]:
            key = u["id"] if u["id"].startswith("group|") else u["id"].rsplit("|", 2)[0]   # редът, без поредния брой
            item = rows.setdefault(key, [u["title"], 0, 0.0])
            item[1] += 1
            item[2] += u["area"]
        data.append((tk["takt"], [tuple(item) for item in rows.values()]))
    return takt_distribution_excel(current["name"], data).getvalue()

def render_takt_distribution(df_calc, current, settings, assign):
    """Бутонът за Excel „Разпределение на елементите по тактове“; готовият файл важи при същото разпределение и език."""
    st.divider()
    st.subheader(t("📊 Разпределение на елементите по тактове"))
    st.caption(t("Excel: за всеки такт - елементите му с броя и площта, общо за такта и за всички."))
    lang = doc_language_select("doc_lang_takt")
    sig = json.dumps([df_calc.to_json(), sorted(assign.items()), lang], ensure_ascii=False, default=str)
    if st.button(t("📊 Създай Excel - разпределение по тактове"), key="takt_make_excel", type="primary"):
        with st.spinner(t("Генериране на Excel...")), document_language(lang):
            st.session_state["takt_excel"] = (sig, takt_distribution_bytes(df_calc, current, settings))
    excel = st.session_state.get("takt_excel")
    if excel and excel[0] == sig:
        st.download_button(t("📥 Изтегли разпределението по тактове (Excel)"), excel[1], key="takt_dl_excel",
                           file_name="Teko_Razpredelenie_po_taktove.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

def render_takt_tab(df_calc, current):
    st.header(t("7. Тактово редене"))
    st.caption(t("Елементите се разпределят в тактове, приблизително еднакви по кофражна площ (в допуска). Панелите "
                 "и аксесоарите се прехвърлят изцяло между тактовете, затова от всеки артикул е нужно най-голямото "
                 "количество в един такт. Програмата търси разпределението с най-малко артикули; всеки брой е "
                 "отделен елемент, обединеният елемент - един."))
    if df_calc.empty:
        st.info(t("ℹ️ Въведете елементи в Таб 1 и натиснете 'Запази и Изчисли'."))
        render_ai_chat(df_calc, scope="takt")
        return
    settings = stored_takt()
    with st.form("takt_settings_form", border=False):
        col_n, col_tol, col_use = st.columns([1, 1, 2], vertical_alignment="bottom")
        count = col_n.number_input(t("Брой тактове"), min_value=1, max_value=ai_chat.MAX_TAKTS,
                                   value=int(settings["count"]), step=1)
        tol = col_tol.number_input(t("Допуск по площ (%)"), min_value=0, max_value=100,
                                   value=int(round(float(settings["tol"]))), step=1,
                                   help=t("Колко може всеки такт да се различава от средната площ. "
                                          "По-голям допуск - по-малко артикули."))
        use = col_use.checkbox(t("Офертата и КСС по тактовете"), value=bool(settings["use"]),
                               help=t("„Кол. сметка“ в Excel, общата сметка в PDF, Word офертата и нужното от "
                                      "склада - с бройките при тактовете, а не за всичко наведнъж."))
        if st.form_submit_button(t("💾 Запази настройките"), type="primary"):
            pins = {k: v for k, v in settings["pins"].items() if v <= count}
            save_takt({**settings, "count": int(count), "tol": int(tol), "use": bool(use), "pins": pins})
            st.rerun()

    with st.spinner(t("Разпределяне по тактове...")):
        units, assign, takts, need, at_once = takt_result(df_calc, settings)
    n = int(settings["count"])
    need_sum, once_sum = int(sum(need.values())), int(sum(at_once.values()))
    avg = sum(u["area"] for u in units) / n if n else 0
    c1, c2, c3 = st.columns(3)
    c1.metric(t("Артикули при {n} такта", n=n), f"{need_sum} {t('бр.')}")
    c2.metric(t("Всичко наведнъж"), f"{once_sum} {t('бр.')}")
    c3.metric(t("Спестени"), f"{once_sum - need_sum} {t('бр.')}",
              f"{(once_sum - need_sum) / once_sum * 100:.0f} %" if once_sum else None)
    if settings["use"]:
        st.info(t("📄 Офертата, „Кол. сметка“ в Excel, общата сметка в PDF и нужното от склада са по тактовете."))
    tol_abs = avg * float(settings["tol"]) / 100.0
    if any(abs(tk["area"] - avg) > tol_abs + 0.01 for tk in takts):
        st.warning(t("⚠️ Някои тактове са извън допуска по площ - елементите не могат да се разделят по-равно "
                     "(напр. един голям елемент) или има закрепени. Увеличете допуска или махнете закрепванията."))

    st.subheader(t("📋 Тактове"))
    rows = []
    for tk in takts:
        kinds = {}
        for u in tk["units"]:
            kinds[u["kind"]] = kinds.get(u["kind"], 0) + 1
        rows.append({t("Такт"): tk["takt"],
                     t("Елементи"): ", ".join(k if c == 1 else f"{k} x{c}" for k, c in kinds.items()),
                     t("Брой елементи"): len(tk["units"]),
                     t("Площ (m²)"): round(tk["area"], 2),
                     t("Разлика от средното"): f"{(tk['area'] - avg) / avg * 100:+.1f} %" if avg else "",
                     t("Артикули (бр.)"): int(sum(tk["bom"].values()))})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    st.subheader(t("📦 Артикули по тактовете"))
    order = [c for c in bom_item_codes(True) + bom_item_codes(False) if c in at_once]
    order += sorted(c for c in at_once if c not in order)
    art = []
    for code in order:
        row = {t("Артикул"): t_item(code)}
        for tk in takts:
            row[t("Такт {n}", n=tk["takt"])] = int(tk["bom"].get(code, 0))
        row[t("Нужно при тактовете")] = int(need.get(code, 0))
        row[t("Всичко наведнъж")] = int(at_once[code])
        row[t("Спестени")] = int(at_once[code] - need.get(code, 0))
        art.append(row)
    st.dataframe(pd.DataFrame(art), hide_index=True, use_container_width=True)

    st.subheader(t("✋ Разпределение на елементите"))
    st.caption(t("Сменете такта на елемент - той се закрепва там (📌), другите се разпределят наново. "
                 "„↺ Разпредели наново“ маха всички закрепвания."))
    pins = settings["pins"]
    edit_df = pd.DataFrame([{"id": u["id"], t("Елемент"): u["label"], t("Площ (m²)"): round(u["area"], 2),
                             t("Такт"): assign.get(u["id"]), "📌": u["id"] in pins} for u in units])
    with st.form("takt_assign_form", border=False):
        edited = st.data_editor(
            edit_df, hide_index=True, use_container_width=True, key="takt_assign_editor",
            column_order=[t("Елемент"), t("Площ (m²)"), t("Такт"), "📌"],
            disabled=[t("Елемент"), t("Площ (m²)")],
            column_config={t("Такт"): st.column_config.SelectboxColumn(t("Такт"), options=list(range(1, n + 1)),
                                                                        required=True),
                           "📌": st.column_config.CheckboxColumn("📌", help=t("Закрепен в този такт"))})
        saved = st.form_submit_button(t("💾 Запази разпределението"))
    if saved:
        new_pins = {}
        for (_, before), (_, after) in zip(edit_df.iterrows(), edited.iterrows()):
            takt_no = int(after[t("Такт")])
            if takt_no != before[t("Такт")] or bool(after["📌"]):
                new_pins[before["id"]] = takt_no
        save_takt({**settings, "pins": new_pins})
        st.rerun()
    if pins and st.button(t("↺ Разпредели наново"), key="takt_reset_pins"):
        save_takt({**settings, "pins": {}})
        st.rerun()

    render_takt_distribution(df_calc, current, settings, assign)
    render_ai_chat(df_calc, scope="takt")


# === „🪵 Без малки панели“ (потребителят, 14.12.2026; логиката - в wood_ends.py) ===
# Вариант на реденето с дъски на свободните краища (колоните - от по-тесните страни) вместо малките панели, които в
# склада бързо свършват. Отделно от другите табове: таблицата, сметките, офертата и складът там остават по алгоритъма.
WOOD_ROD_CODES = (wood_ends.WOOD_ROD_CODE, wood_ends.WOOD_NUT_CODE)

def stored_wood():
    """Настройките на „Без малки панели“ на отворения проект: {"avoid", "max_cm", "rod_kn", "rods", "skip"}."""
    project = projects_store.get_project(st.session_state.get("projects", {}),
                                         st.session_state.get("current_project"))
    return {**wood_ends.DEFAULT_SETTINGS, **((project or {}).get("wood") or {})}

def save_wood(settings):
    """Записва настройките с проекта; готовите файлове на таба - наново."""
    pid = st.session_state.get("current_project")
    if pid in st.session_state.get("projects", {}):
        projects_store.save_project(st.session_state["projects"], pid, wood=settings)
    for key in ("wood_pdf", "wood_excel", "wood_offer"):
        st.session_state.pop(key, None)

def wood_row_id(elem_type, row):
    """Редът в таблицата за отметката „С дъски“ - типът, името и размерите (без броя)."""
    sizes = ("l1_cm", "l2_cm", "l3_cm", "thickness_cm", "thickness1_cm", "thickness2_cm", "thickness3_cm",
             "height_cm")
    return "|".join([elem_type, str(row.get("name", "")).strip()]
                    + [f"{_row_float(row, c, 0):g}" for c in sizes]
                    + [str(int(_closed_end(row, c))) for c in CLOSED_END_COLUMNS])

def wood_rows(df_calc, settings):
    """
    Всеки ред на таблицата: сметката по алгоритъма (както в табове 2-6) и с дъски. Обединените елементи и редовете
    без избягвани панели остават. Кешира се по таблицата и настройките.
    """
    signature = (df_calc.to_json(), json.dumps(settings, sort_keys=True, default=str),
                 repr(st.session_state.get("stock_plan_signature")), repr(st.session_state.get("group_plan_signature")),
                 json.dumps(stored_panels(), sort_keys=True, ensure_ascii=False))
    cached = st.session_state.get("wood_cache")
    if cached and cached[0] == signature:
        return cached[1]
    avoid = [c for c in settings["avoid"] if c in wood_ends.AVOID_CHOICES]
    skip = set(settings.get("skip") or [])
    rows = []
    for group, items in calc_units(df_calc):
        for idx, row in items:
            elem_type = str(row.get("type", "wall"))
            try:
                base = element_layout(elem_type, row)
            except Exception:
                base = None
            if base is None:
                continue
            cnt = int(_row_float(row, "count", 1))
            bom_alg = {**get_element_teko_panels(elem_type, row), **get_element_accessories(elem_type, row)}
            item = {"idx": idx, "row": row, "type": elem_type, "group": group, "count": cnt,
                    "id": wood_row_id(elem_type, row), "label": format_element_label(elem_type, row.get("name", "")),
                    "base": base, "bom_alg": bom_alg, "layout": base, "bom": bom_alg, "wood": None, "reason": "",
                    "area_alg": wood_ends.panel_area_m2(base) * cnt}
            if group:
                item["reason"] = "обединен елемент - не се променя"
            else:
                try:
                    alg = row_to_layout(elem_type, row)
                    wood, reason = wood_ends.wood_variant(alg, avoid, settings["max_cm"], settings["rod_kn"])
                except Exception as exc:   # noqa: BLE001 - грешни размери: елементът остава
                    wood, reason = None, str(exc)
                item["reason"] = reason
                item["candidate"] = wood
                if wood is not None:   # за 1 бр., само изправените редове (както избира wood_ends)
                    item["av_before"] = wood_ends.avoided_count(alg, avoid)
                    item["av_after"] = wood_ends.avoided_count(wood, avoid)
                if wood is not None and item["id"] not in skip:
                    one = {**count_panels(wood), **wood_ends.wood_accessories(wood, settings["rod_kn"])}
                    item.update(layout=wood, wood=wood, bom={code: qty * cnt for code, qty in one.items()})
            item["area"] = wood_ends.panel_area_m2(item["layout"]) * cnt
            rows.append(item)
    st.session_state["wood_cache"] = (signature, rows)
    return rows

def wood_bom(rows, key="bom", rods=True):
    """Сборът на сметките на редовете; без шпилките зад дъските, когато отметката е махната."""
    total = {}
    for item in rows:
        for code, qty in item[key].items():
            if rods or code not in WOOD_ROD_CODES:
                total[code] = total.get(code, 0) + qty
    return total

def wood_need_by_key(bom, rods=True):
    """Нужното по stock_key (както в склада); без шпилките зад дъските, когато отметката е махната."""
    need = {}
    for code, qty in bom.items():
        key = stock_key(code)
        if key and qty and (rods or code not in WOOD_ROD_CODES):
            need[key] = need.get(key, 0) + qty
    return need

def show_wood_stock_warnings(bom_alg, bom_wood, rods):
    """
    Недостигът в склада за варианта с дъски (потребителят, 22.12.2026) - като show_stock_warnings(), но по сметката
    с дъски, с недостига по алгоритъма за сравнение и липсите, които дъските махат. Без корекциите и тактовете
    (тук не важат); без нито една въведена наличност - нищо.
    """
    available, listed = stock_available()
    if not available:
        return
    need_alg, need_wood = wood_need_by_key(bom_alg), wood_need_by_key(bom_wood, rods)
    short, fixed = [], []
    for key, qty in need_wood.items():
        if key in available and qty > available[key]:
            alg_short = need_alg.get(key, 0) - available[key]
            line = t("- **{k}**: нужни {q} бр., на склад {a} бр. (не стигат {d} бр.)",
                     k=key, q=f"{qty:g}", a=f"{available[key]:g}", d=f"{qty - available[key]:g}")
            if alg_short <= 0:
                line += " - " + t("по алгоритъма стигат")
            elif alg_short != qty - available[key]:
                line += " - " + t("по алгоритъма не стигат {d}", d=f"{alg_short:g}")
            short.append(line)
    for key, qty in need_alg.items():
        if key in available and qty > available[key] and need_wood.get(key, 0) <= available[key]:
            fixed.append(key)
    missing = [t("- **{k}**: нужни {q} бр.", k=k, q=f"{q:g}") for k, q in need_wood.items() if k not in listed]
    if short:
        st.warning(t("⚠️ С дъски не стигат в склада (таб „Складова наличност“):") + "\n" + "\n".join(short))
    if fixed:
        st.success(t("✅ С дъските отпадат липсите на: {items}", items=", ".join(fixed)))
    if missing:
        st.warning(t("⚠️ Няма ги в складовата наличност:") + "\n" + "\n".join(missing))
    if not short and not missing:
        st.success(t("✅ С дъски всички панели и аксесоари стигат"))
    st.caption(t("Корекциите на бройките и тактовете тук не важат - недостигът „по алгоритъма“ може да се различава "
                 "от предупреждението в таб 1."))

def wood_ends_text(wood, unit="см"):
    """„10 / 10 см“ - дъските на краищата."""
    return " / ".join(ui_num(v) for v in wood["wood"]["ends"].values()) + f" {t(unit)}"

def wood_drawing_elements(df_calc, rows, rods):
    """Елементите за PDF и Excel (build_drawing_elements) - с дъските там, където е избрано."""
    elements = build_drawing_elements(df_calc)
    for elem, item in zip(elements, rows):
        if item["wood"] is not None:
            elem["layout"] = item["wood"]
        elem["bom"] = {code: qty for code, qty in item["bom"].items() if rods or code not in WOOD_ROD_CODES}
    return elements

def wood_offer_rows(rows, price):
    """Редовете на Word офертата: размерите (с дъските на краищата) и площта по панелите."""
    result, groups = [], {}
    for item in rows:
        dim_str, _area = element_dims_and_area(item["type"], item["row"])
        if item["wood"] is not None:
            ends = " / ".join(dt_num(v) for v in item["wood"]["wood"]["ends"].values())
            dim_str += f", {dt('дъски')} {ends} {dt('см')}"
        if item["group"]:
            if item["group"] in groups:
                g = groups[item["group"]]
                g["Размери"] += f"; {item['label']}: {dim_str}"
                g["Площ (m²)"] += item["area"]
                g["Обща сума (€)"] = g["Площ (m²)"] * price
                continue
            groups[item["group"]] = g = {"Елемент": group_label(item["group"]),
                                         "Размери": f"{item['label']}: {dim_str}", "Брой": 1,
                                         "Площ (m²)": item["area"], "Обща сума (€)": item["area"] * price}
            result.append(g)
            continue
        result.append({"Елемент": item["label"], "Размери": dim_str, "Брой": item["count"],
                       "Площ (m²)": item["area"], "Обща сума (€)": item["area"] * price})
    return result

def render_wood_rods(rows, settings):
    """Сгънато поле: шпилките зад дъските по нивата на всеки край - натискът и броят."""
    lines = []
    for item in rows:
        wood = item["wood"]
        if wood is None:
            continue
        for key, wood_cm in wood["wood"]["ends"].items():
            width = wood["wood"]["widths"][key]
            levels = wood_ends.end_rods(wood, width, settings["rod_kn"])
            lines.append({t("Елемент"): item["label"],
                          t("Край"): key,
                          t("Ширина на челото (см)"): ui_num(width),
                          t("Дъски (см)"): ui_num(wood_cm),
                          t("По нивата: височина - сила - брой"): "; ".join(
                              f"{ui_num(y)} {t('см')}: {f:.1f} kN{' ⚠️' if f > settings['rod_kn'] else ''} → {n}"
                              for y, f, n in levels),
                          t("На край (бр.)"): sum(n for _y, _f, n in levels),
                          t("Брой елементи"): item["count"]})
    with st.expander(t("🔩 Шпилки зад дъските - изчисление"), expanded=False):
        st.caption(t("Шпилките минават през панелите, на 5 см от края им (като на схемата на TEKO), по една на ниво: "
                     "първата на 30 см, после през 30 см нагоре, а където е ригел - 10 см под него. Натискът на "
                     "прясния бетон (25 kN/m³ x дълбочината, най-много 60 kN/m²) върху лентата до средата между "
                     "съседните нива - само проверка: ⚠️ - над товара на една шпилка TR 12 ({kn} kN). Това е оценка, "
                     "не данни на TEKO - проверка от конструктор.",
                     kn=ui_num(settings["rod_kn"])))
        if lines:
            st.dataframe(pd.DataFrame(lines), hide_index=True, use_container_width=True)
        else:
            st.info(t("Няма елементи с дъски."))

@st.fragment
def render_wood_tab(df_calc, current):
    st.header(t("8. Без малки панели"))
    st.caption(t("Вариант на реденето с дървени дъски (правят се на обекта) на свободните краища на стените и на "
                 "колоните от по-тесните страни, вместо малките панели, които в склада бързо свършват. Панелите на "
                 "двете лица продължават отвъд бетона, шпилките минават зад дъските. Таблицата, сметките, офертата и "
                 "складът в другите табове не се сменят - файловете на варианта са тук."))
    st.info(t("ℹ️ Редовете легнали (по височина) не се променят. Дъските само се рисуват - не влизат в сметката и "
              "офертата; площта е по панелите. Корекциите на бройките и тактовете не важат тук."))
    if df_calc.empty:
        st.info(t("ℹ️ Въведете елементи в Таб 1 и натиснете 'Запази и Изчисли'."))
        return
    settings = stored_wood()
    with st.spinner(t("Изчисляване на варианта с дъски...")):
        rows = wood_rows(df_calc, settings)

    with st.form("wood_settings_form", border=False):
        st.markdown(t("**Панели, които да се избягват** (дъските се слагат само ако ги махат):"))
        chosen = []
        for height in (150, 120):
            cols = st.columns(4)
            for col, width in zip(cols, (35, 30, 25, 20)):
                code = f"TK {height}/{width}"
                if col.checkbox(code, value=code in settings["avoid"], key=f"wood_avoid_{height}_{width}"):
                    chosen.append(code)
        col_max, col_kn, _col_free = st.columns([1, 1, 2], vertical_alignment="bottom")
        max_cm = col_max.number_input(t("Дъски на край - до (см)"), min_value=wood_ends.WOOD_MIN_CM,
                                      max_value=wood_ends.WOOD_MAX_CM, step=wood_ends.WOOD_STEP_CM,
                                      value=float(settings["max_cm"]), key="wood_max_cm")
        rod_kn = col_kn.number_input(t("Допустим товар на шпилка TR 12 (kN)"), min_value=1.0, max_value=100.0,
                                     step=0.5, value=float(settings["rod_kn"]), key="wood_rod_kn",
                                     help=t("Оценка - не данни на TEKO. Само за проверка на натиска - шпилките "
                                            "зад дъските са през 30 см."))
        st.markdown(t("**Елементи** - махнете отметката, за да остане елементът по алгоритъма:"))
        table = []
        for item in rows:
            cand = item.get("candidate")
            if cand is not None:
                now = t("избягвани панели {a} → {b} бр.; дъски {w}", a=item["av_before"], b=item["av_after"],
                        w=wood_ends_text(cand))
            else:
                now = t(item["reason"]) if item["reason"] else ""
            table.append({"id": item["id"], t("С дъски"): cand is not None and item["id"] not in set(settings["skip"]),
                          t("Елемент"): item["label"], t("Брой"): item["count"],
                          t("Вариант с дъски (за 1 бр.)"): now})
        edit_df = pd.DataFrame(table).drop_duplicates(subset="id")
        edited = st.data_editor(edit_df, hide_index=True, use_container_width=True, key="wood_elements_editor",
                                column_order=[t("С дъски"), t("Елемент"), t("Брой"), t("Вариант с дъски (за 1 бр.)")],
                                disabled=[t("Елемент"), t("Брой"), t("Вариант с дъски (за 1 бр.)")],
                                column_config={t("С дъски"): st.column_config.CheckboxColumn(t("С дъски"))})
        if st.form_submit_button(t("💾 Запази и изчисли"), type="primary"):
            possible = {item["id"] for item in rows if item.get("candidate") is not None}
            skip = [r["id"] for _, r in edited.iterrows() if r["id"] in possible and not bool(r[t("С дъски")])]
            save_wood({**settings, "avoid": chosen, "max_cm": float(max_cm), "rod_kn": float(rod_kn),
                       "skip": skip})
            st.rerun()

    # шпилките зад дъските - отделна отметка извън формата, важи веднага (потребителят, 14.12.2026)
    st.checkbox(t("🔩 Шпилките зад дъските - в офертата, КСС и PDF"), value=bool(settings["rods"]), key="wood_rods",
                on_change=lambda: save_wood({**stored_wood(), "rods": bool(st.session_state["wood_rods"])}),
                help=t("Без отметка шпилките и гайките зад дъските не влизат във файловете (на екрана остават, "
                       "отделен ред)."))
    settings = stored_wood()

    # --- Сравнение ---
    bom_alg = wood_bom(rows, "bom_alg")
    bom_wood = wood_bom(rows, "bom")
    area_alg = sum(item["area_alg"] for item in rows)
    area_wood = sum(item["area"] for item in rows)
    used = sum(1 for item in rows if item["wood"] is not None)
    avoid = set(settings["avoid"])
    av_alg = sum(q for c, q in bom_alg.items() if c in avoid)
    av_wood = sum(q for c, q in bom_wood.items() if c in avoid)
    c1, c2, c3 = st.columns(3)
    c1.metric(t("Елементи с дъски"), f"{used} / {len(rows)}")
    c2.metric(t("Избягвани панели"), f"{av_wood} {t('бр.')}", f"{av_wood - av_alg:+d} {t('бр.')}", delta_color="inverse")
    c3.metric(t("Кофражна площ"), f"{area_wood:.2f} m²", f"{area_wood - area_alg:+.2f} m²", delta_color="off")
    if av_wood:
        st.caption(t("Остават избягвани панели там, където няма свободен край (до ъгъл, срещу реброто на Т-стена) "
                     "или в редовете легнали."))
    show_wood_stock_warnings(bom_alg, bom_wood, settings["rods"])

    st.subheader(t("📦 Сравнение: по алгоритъма и с дъски"))
    available, _listed = stock_available()
    order = [c for c in bom_item_codes(True) + bom_item_codes(False) if c in bom_alg or c in bom_wood]
    order += sorted(c for c in set(bom_alg) | set(bom_wood) if c not in order)
    need_by_key = wood_need_by_key(bom_wood, settings["rods"])
    comp = []
    for code in order:
        a, w = int(bom_alg.get(code, 0)), int(bom_wood.get(code, 0))
        key = stock_key(code)
        label = t_item(code)
        if code in WOOD_ROD_CODES and not settings["rods"]:
            label += " " + t("(не е във файловете)")
        comp.append({t("Артикул"): label, t("По алгоритъма"): a, t("С дъски"): w, t("Разлика"): w - a,
                     t("Наличност в склада"): available.get(key),
                     t("Остават (с дъски)"): (available[key] - need_by_key.get(key, 0)) if key in available else None})
    comp_df = pd.DataFrame(comp)
    st.dataframe(comp_df.style.format({t("Наличност в склада"): "{:g}", t("Остават (с дъски)"): "{:g}"}, na_rep="")
                 .map(lambda v: "color: #C00000; font-weight: bold" if isinstance(v, (int, float)) and v == v
                      and v < 0 else "", subset=[t("Остават (с дъски)")]),
                 hide_index=True, use_container_width=True)
    st.caption(t("„Остават“ - наличността минус нужното за целия проект с дъски (шпилките - заедно с другите "
                 "TR 12); празна наличност не се проверява."))
    render_wood_rods(rows, settings)

    # --- Файлове ---
    st.divider()
    st.subheader(t("📄 Файлове - вариант с дъски"))
    lang_code = doc_language_select("doc_lang_wood", on_change=lambda: [st.session_state.pop(k, None) for k in
                                                                         ("wood_pdf", "wood_excel", "wood_offer")])
    col_type, col_price = st.columns(2)
    offer_type = col_type.selectbox(t("Тип на офертата:"),
                                    ["Наем на кофраж (€/m² за месец)", "Покупка на нов кофраж (€/m²)"],
                                    format_func=t, key="wood_offer_type")
    price = col_price.number_input(t("Цена на m² (€):"), min_value=0.0, step=0.5, key="wood_offer_price",
                                   value=18.0 if "наем" in offer_type.lower() else 125.0)
    b1, b2, b3 = st.columns(3)
    rods_in = bool(settings["rods"])
    if b1.button(t("📄 PDF чертежи (с дъски)"), key="wood_make_pdf", use_container_width=True):
        with st.spinner(t("Генериране на векторни чертежи и PDF документ...")), document_language(lang_code):
            elements = wood_drawing_elements(df_calc, rows, rods_in)
            total = {}
            for elem in elements:
                for code, qty in elem["bom"].items():
                    total[code] = total.get(code, 0) + qty
            st.session_state["wood_pdf"] = generate_pdf_drawings(
                elements, total, {"project": f"{current['name']} - {dt('дъски')}", "client": current["client"]}
            ).getvalue()
    if b2.button(t("📊 Excel КСС и чертежи (с дъски)"), key="wood_make_excel", use_container_width=True):
        with st.spinner(t("Генериране на Excel...")), document_language(lang_code):
            st.session_state["wood_excel"] = generate_excel(wood_drawing_elements(df_calc, rows, rods_in),
                                                            kss_stock(), kss_prices()).getvalue()
    if b3.button(t("📄 Word оферта (с дъски)"), key="wood_make_offer", use_container_width=True):
        with document_language(lang_code):
            offer_rows = wood_offer_rows(rows, price)
            total_a = sum(r["Площ (m²)"] for r in offer_rows)
            subtotal = total_a * price
            st.session_state["wood_offer"] = generate_word_offer(
                current["client"] or "", current["name"], current["date"], offer_type, price, offer_rows,
                total_a, subtotal, subtotal * 0.20, subtotal * 1.20).getvalue()
    d1, d2, d3 = st.columns(3)
    if st.session_state.get("wood_pdf"):
        d1.download_button(t("📥 Изтегли PDF (с дъски)"), st.session_state["wood_pdf"], key="wood_dl_pdf",
                           file_name="Teko_Drawings_Wood_Ends.pdf", mime="application/pdf", use_container_width=True)
    if st.session_state.get("wood_excel"):
        d2.download_button(t("📥 Изтегли Excel (с дъски)"), st.session_state["wood_excel"], key="wood_dl_excel",
                           file_name="Teko_KSS_Wood_Ends.xlsx", use_container_width=True,
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if st.session_state.get("wood_offer"):
        d3.download_button(t("📥 Изтегли оферта (с дъски)"), st.session_state["wood_offer"], key="wood_dl_offer",
                           file_name="Teko_Commercial_Offer_Wood_Ends.docx", use_container_width=True,
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


df_calc = fill_default_height(st.session_state["edited_df"],
                              st.session_state.get("std_height_cm", DEFAULT_HEIGHT_CM))
update_stock_plan(df_calc)
update_group_plan(df_calc)
with floor_box:
    render_floor_tab(df_calc, current)
with ai_box:
    render_ai_chat(df_calc)
with preview_box:
    render_elements_preview()
render_side_tables(side_tables)
with tab2:   # спецификацията - под таблицата с кофражни елементи (01.12.2026)
    render_specification_tab(df_calc)
with tab4:
    render_pdf_tab(df_calc, current)
with tab5:
    render_offer_tab(df_calc, current)
with tab6:
    render_stock_tab(df_calc)
with tab7:
    render_takt_tab(df_calc, current)
with tab8:
    render_wood_tab(df_calc, current)
