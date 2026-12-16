# drawing_generator.py
import io
import os
import math
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from reportlab.lib.utils import ImageReader

from accessories_calculator import waler_levels_cm, NARROW_LIMIT_CM
from teko_calculator import (IN_CORNER_CM, is_compensator_row, thickness_label, t_wall_offset_label, face_row_pieces,
                             shaft_inside_label,
                             panel_height_cm)
from doc_lang import dt, dt_item, dt_face, dt_num

# Висока резолюция за чисти линии и четливи надписи
DPI_RESOLUTION = 300

# Настройки на шрифтовете и рендирането
matplotlib.rcParams['font.sans-serif'] = ['DejaVu Sans', 'Arial', 'sans-serif']
matplotlib.rcParams['font.family'] = 'sans-serif'
matplotlib.rcParams['text.antialiased'] = True
matplotlib.rcParams['path.simplify'] = False

# Цветова палитра TEKO
COLOR_PANEL = '#F1948A'         # Кофражен панел (розово-червен)
COLOR_PANEL_BORDER = '#681910'  # Кант на панел (тъмночервен)
COLOR_CORNER_EX = '#52BE80'     # Външен ъгъл EX (яркозелено)
COLOR_CORNER_IN = '#1E8449'     # Вътрешен ъгъл IN (тъмнозелено)
COLOR_WALER = '#27AE60'         # Ригел AW / Вертикализатори (зелено)
COLOR_CONCRETE = '#D5D8DC'      # Бетонно ядро (светлосиво)
COLOR_COMPENSATOR = '#C8D1DC'   # Компенсатор TC отгоре (сиво-синьо)

def setup_pdf_fonts():
    """Регистрира кирилски шрифт в ReportLab."""
    try:
        font_dir = os.path.join(matplotlib.get_data_path(), 'fonts', 'ttf')
        regular_path = os.path.join(font_dir, 'DejaVuSans.ttf')
        bold_path = os.path.join(font_dir, 'DejaVuSans-Bold.ttf')
        
        if os.path.exists(regular_path):
            pdfmetrics.registerFont(TTFont('DejaVuSans', regular_path))
        if os.path.exists(bold_path):
            pdfmetrics.registerFont(TTFont('DejaVuSans-Bold', bold_path))
        return True
    except Exception:
        return False

# ==========================================
# 1. ОБЩ 3D ИЗГЛЕД НА ЦЕЛИЯ ОБЕКТ
# ==========================================
def generate_overall_project_3d_buf(pdf_elements):
    fig = plt.figure(figsize=(7.5, 3.5), dpi=DPI_RESOLUTION)
    ax = fig.add_subplot(111, projection='3d')
    
    def draw_prism_3d(x0, y0, z0, dx, dy, dz, facecolor, edgecolor='#2C3E50', alpha=0.85):
        vertices = np.array([
            [x0, y0, z0], [x0+dx, y0, z0], [x0+dx, y0+dy, z0], [x0, y0+dy, z0],
            [x0, y0, z0+dz], [x0+dx, y0, z0+dz], [x0+dx, y0+dy, z0+dz], [x0, y0, z0+dz]
        ])
        faces = [
            [vertices[0], vertices[1], vertices[2], vertices[3]],
            [vertices[4], vertices[5], vertices[6], vertices[7]],
            [vertices[0], vertices[1], vertices[5], vertices[4]],
            [vertices[2], vertices[3], vertices[7], vertices[6]],
            [vertices[0], vertices[3], vertices[7], vertices[4]],
            [vertices[1], vertices[2], vertices[6], vertices[5]]
        ]
        poly = Poly3DCollection(faces, facecolors=facecolor, edgecolors=edgecolor, linewidths=0.5, alpha=alpha)
        ax.add_collection3d(poly)

    grid_cols = 3
    spacing_x = 250.0
    spacing_y = 250.0
    
    max_x, max_y, max_z = 300.0, 300.0, 300.0

    for idx, elem in enumerate(pdf_elements):
        row = idx // grid_cols
        col = idx % grid_cols
        
        pos_x = col * spacing_x
        pos_y = row * spacing_y
        
        l_a = float(elem.get('length_a_cm') or elem.get('length_cm') or 100)
        l_b = float(elem.get('length_b_cm') or elem.get('width_cm') or l_a)
        h_cm = float(elem.get('height_cm') or 300)
        thick = float(elem.get('thickness_cm') or 30)
        w_type = str(elem.get('type_bg') or elem.get('wall_type') or 'Стена')
        e_name = str(elem.get('name', f'E{idx+1}'))

        is_column = "колона" in w_type.lower() or "column" in w_type.lower() or "колона" in e_name.lower()
        dim_y = l_b if is_column else thick

        draw_prism_3d(pos_x, pos_y, 0, l_a, dim_y, h_cm, COLOR_CONCRETE, alpha=0.6)
        
        draw_prism_3d(pos_x - 10, pos_y - 10, 0, l_a + 20, 10, h_cm, COLOR_PANEL)
        draw_prism_3d(pos_x - 10, pos_y + dim_y, 0, l_a + 20, 10, h_cm, COLOR_PANEL)
        if is_column:
            draw_prism_3d(pos_x - 10, pos_y, 0, 10, dim_y, h_cm, COLOR_PANEL)
            draw_prism_3d(pos_x + l_a, pos_y, 0, 10, dim_y, h_cm, COLOR_PANEL)

        draw_prism_3d(pos_x - 10, pos_y - 10, 0, 10, 10, h_cm, COLOR_CORNER_EX)
        draw_prism_3d(pos_x + l_a, pos_y - 10, 0, 10, 10, h_cm, COLOR_CORNER_EX)
        if is_column:
            draw_prism_3d(pos_x - 10, pos_y + dim_y, 0, 10, 10, h_cm, COLOR_CORNER_EX)
            draw_prism_3d(pos_x + l_a, pos_y + dim_y, 0, 10, 10, h_cm, COLOR_CORNER_EX)

        ax.text(pos_x + l_a/2, pos_y + dim_y/2, h_cm + 60, e_name, 
                ha='center', va='bottom', fontsize=8, fontweight='bold', color='#111111')

        max_x = max(max_x, pos_x + l_a + 100)
        max_y = max(max_y, pos_y + dim_y + 100)
        max_z = max(max_z, h_cm + 100)

    ax.set_xlim(-50, max_x)
    ax.set_ylim(-50, max_y)
    ax.set_zlim(0, max_z)
    ax.set_box_aspect([max_x + 50, max_y + 50, max_z])
    
    ax.axis('off')
    ax.view_init(elev=26, azim=-55)
    ax.set_title(dt("3D Общ кофражен план на обект (Project Overview)"), fontsize=10, fontweight='bold', pad=10)
    
    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format='png', bbox_inches='tight', pad_inches=0.05, dpi=DPI_RESOLUTION)
    plt.close(fig)
    buf.seek(0)
    return buf

# ==========================================
# 2. ГЕОМЕТРИЯ В ПЛАН (ОБЩА ЗА ИЗГЛЕД ОТГОРЕ И 3D)
# ==========================================
PANEL_T = 10  # дебелина на панела/ъгъла в чертежа (cm)


class _concrete_path:
    """Проверка „в бетона ли е точката“ (`contains_point`). Пръстенът на шахтата (точката на началото се повтаря) -
    вътре във външния контур и извън вътрешния: като един многоъгълник линията от външния към вътрешния ъгъл
    е част от контура и ъгълът излиза празен (3D изгледът)."""

    def __init__(self, poly):
        from matplotlib.path import Path
        rings, cur = [], []
        for q in poly:
            if len(cur) > 2 and list(q) == list(cur[0]):
                rings.append(cur)
                cur = []
            else:
                cur.append(list(q))
        if cur:
            rings.append(cur)
        self.outer, self.holes = Path(rings[0]), [Path(r) for r in rings[1:]]

    def contains_point(self, p):
        return self.outer.contains_point(p) and not any(h.contains_point(p) for h in self.holes)

def _plan_geometry(layout):
    """
    Разполага страните от teko_calculator.layout_element в план.
    Връща (контур на бетона, {страна: (x0, y0, ос)}, [(тип ъгъл, x, y)]).
    Всяка страна е лента с дебелина PANEL_T, започваща от (x0, y0) по оста 'x' или 'y'.
    """
    T = PANEL_T
    t = layout["thickness_cm"]
    d = layout["dims"]
    t1, t2, t3 = d.get("t1", t), d.get("t2", t), d.get("t3", t)  # дебелините на рамената
    end_1, end_2 = layout["closed"][:2]
    typ = layout["type"]

    if typ == "column":
        a, b = d["a"], d["b"]
        poly = [[0, 0], [a, 0], [a, b], [0, b]]
        place = {"A": (0, -T, 'x'), "A1": (0, b, 'x'), "B": (-T, 0, 'y'), "B1": (a, 0, 'y')}
        corners = [("EX", -T, -T), ("EX", a, -T), ("EX", a, b), ("EX", -T, b)]

    elif typ == "wall":
        L = d["length"]
        poly = [[0, 0], [L, 0], [L, t], [0, t]]
        place = {"A": (0, -T, 'x'), "A1": (0, t, 'x'), "Край 1": (L, 0, 'y'), "Край 2": (-T, 0, 'y')}
        corners = []
        if end_1:
            corners += [("EX", L, -T), ("EX", L, t)]
        if end_2:
            corners += [("EX", -T, -T), ("EX", -T, t)]

    elif typ == "l_wall":
        l1, l2 = d["l1"], d["l2"]  # рамо A по x (дебелина t1), рамо B по y (дебелина t2)
        poly = [[0, 0], [l1, 0], [l1, t1], [t2, t1], [t2, l2], [0, l2]]
        place = {"A": (0, -T, 'x'), "A1": (t2 + IN_CORNER_CM, t1, 'x'),
                 "B": (-T, 0, 'y'), "B1": (t2, t1 + IN_CORNER_CM, 'y'),
                 "Край A": (l1, 0, 'y'), "Край B": (0, l2, 'x')}
        corners = [("EX", -T, -T), ("IN", t2, t1)]
        if end_1:
            corners += [("EX", l1, -T), ("EX", l1, t1)]
        if end_2:
            corners += [("EX", -T, l2), ("EX", t2, l2)]

    elif typ == "t_wall":  # полка A отгоре (дебелина t1), ребро B надолу (дебелина ts)
        l1, p = d["l1"], d["l3"]
        ts = t2
        # полката вляво от реброто - дебелина C (задното лице A е право); l2 е до предното лице на по-тънката
        # част: s - предното лице вдясно от реброто (дебелина t1), sl - вляво (дебелина C)
        tc = d.get("t3", t1)
        s, sl = d["l2"] - max(0, t1 - tc), d["l2"] - max(0, tc - t1)
        poly = [[0, sl], [p, sl], [p, 0], [p + ts, 0], [p + ts, s], [l1, s], [l1, s + t1], [0, s + t1]]
        place = {"A": (0, s + t1, 'x'), "A1 ляво": (0, sl - T, 'x'), "A1 дясно": (p + ts + T, s - T, 'x'),
                 "B": (p - T, 0, 'y'), "B1": (p + ts, 0, 'y'),
                 "Край 1": (l1, s, 'y'), "Край 2": (-T, sl, 'y'), "Край 3": (p, -T, 'x')}
        corners = [("IN", p - T, sl - T), ("IN", p + ts, s - T)]
        if end_1:
            corners += [("EX", l1, s + t1), ("EX", l1, s - T)]
        if end_2:
            corners += [("EX", -T, s + t1), ("EX", -T, sl - T)]
        if layout["closed"][2]:
            corners += [("EX", p - T, -T), ("EX", p + ts, -T)]

    elif typ == "shaft":
        # шахта: A отдолу, B вдясно, C отгоре, D вляво; бетонът - пръстен (външният контур, после вътрешният
        # в обратна посока - дупката е извън многоъгълника; линията между тях не се рисува - SHAFT_EDGES)
        A, B = d["l1"], d["l2"]
        poly = [[0, 0], [A, 0], [A, B], [0, B], [0, 0], [t, t], [t, B - t], [A - t, B - t], [A - t, t], [t, t]]
        k = t + IN_CORNER_CM
        place = {"A": (0, -T, 'x'), "B": (A, 0, 'y'), "C": (0, B, 'x'), "D": (-T, 0, 'y'),
                 "A1": (k, t, 'x'), "B1": (A - t - T, k, 'y'), "C1": (k, B - t - T, 'x'), "D1": (t, k, 'y')}
        corners = [("EX", -T, -T), ("EX", A, -T), ("EX", A, B), ("EX", -T, B),
                   ("IN", t, t), ("IN", A - t - T, t), ("IN", A - t - T, B - t - T), ("IN", t, B - t - T)]

    else:  # u_wall: рамо A вляво (t1), гръб B отдолу (t2), рамо C вдясно (t3)
        l1, m, l3 = d["l1"], d["l2"], d["l3"]
        poly = [[0, 0], [m, 0], [m, l3], [m - t3, l3], [m - t3, t2], [t1, t2], [t1, l1], [0, l1]]
        place = {"B": (0, -T, 'x'), "B1": (t1 + IN_CORNER_CM, t2, 'x'),
                 "A": (-T, 0, 'y'), "A1": (t1, t2 + IN_CORNER_CM, 'y'),
                 "C": (m, 0, 'y'), "C1": (m - t3 - T, t2 + IN_CORNER_CM, 'y'),
                 "Край A": (0, l1, 'x'), "Край C": (m - t3, l3, 'x')}
        corners = [("EX", -T, -T), ("EX", m, -T), ("IN", t1, t2), ("IN", m - t3 - T, t2)]
        if end_1:
            corners += [("EX", -T, l1), ("EX", t1, l1)]
        if end_2:
            corners += [("EX", m - t3 - T, l3), ("EX", m, l3)]

    # обединен елемент (floor_plan.group_layouts): страните, сменени при допира с друга част - свое място,
    # и ъглите IN, където край на друга част опира в страната
    place.update({name: tuple(v) for name, v in layout.get("face_place", {}).items()})
    corners = corners + [tuple(c) for c in layout.get("extra_corners", [])]
    if layout.get("wood"):   # „🪵 Без малки панели“ - бетонът спира, където започват дъските
        poly = wood_geometry(layout)[0]
    return poly, place, corners


def wood_geometry(layout):
    """
    „🪵 Без малки панели“ (wood_ends.py, 14.12.2026): разположението е с удължените страни - (контурът на бетона без
    дъските, [(x, y, w, h, см дъски, посока навън (ox, oy), край)] - от бетона до края на панелите на всеки свободен
    край: дъските и после шпилката през панелите (16.12.2026)) в координатите на _plan_geometry. Посоката навън е от
    бетона към края на панелите.
    """
    boards = layout["wood"]["ends"]
    wood = layout["wood"].get("ext", boards)
    e = lambda key: wood.get(key, 0)   # noqa: E731
    d = layout["dims"]
    t = layout["thickness_cm"]
    typ = layout["type"]
    if typ == "wall":
        L, th = d["length"], d["t"]
        poly = [[e("2"), 0], [L - e("1"), 0], [L - e("1"), th], [e("2"), th]]
        rects = [(L - e("1"), 0, e("1"), th, e("1"), (1, 0), "1"), (0, 0, e("2"), th, e("2"), (-1, 0), "2")]
    elif typ == "l_wall":
        l1, l2, t1, t2 = d["l1"], d["l2"], d["t1"], d["t2"]
        a, b = l1 - e("A"), l2 - e("B")
        poly = [[0, 0], [a, 0], [a, t1], [t2, t1], [t2, b], [0, b]]
        rects = [(a, 0, e("A"), t1, e("A"), (1, 0), "A"), (0, b, t2, e("B"), e("B"), (0, 1), "B")]
    elif typ == "u_wall":
        l1, m, l3 = d["l1"], d["l2"], d["l3"]
        t1, t2, t3 = d.get("t1", t), d.get("t2", t), d.get("t3", t)
        a, c = l1 - e("A"), l3 - e("C")
        poly = [[0, 0], [m, 0], [m, c], [m - t3, c], [m - t3, t2], [t1, t2], [t1, a], [0, a]]
        rects = [(0, a, t1, e("A"), e("A"), (0, 1), "A"), (m - t3, c, t3, e("C"), e("C"), (0, 1), "C")]
    else:   # t_wall - като в _plan_geometry
        l1, p, t1, ts = d["l1"], d["l3"], d["t1"], d["t2"]
        tc = d.get("t3", t1)
        s, sl = d["l2"] - max(0, t1 - tc), d["l2"] - max(0, tc - t1)
        x0, x1, y0 = e("2"), l1 - e("1"), e("3")
        poly = [[x0, sl], [p, sl], [p, y0], [p + ts, y0], [p + ts, s], [x1, s], [x1, s + t1], [x0, s + t1]]
        rects = [(x1, s, e("1"), t1, e("1"), (1, 0), "1"), (0, sl, e("2"), s + t1 - sl, e("2"), (-1, 0), "2"),
                 (p, 0, ts, e("3"), e("3"), (0, -1), "3")]
    rects = [r[:4] + (boards.get(r[6], r[4]),) + r[5:] for r in rects]
    return poly, [r for r in rects if r[4] > 0]


def wood_board_rect(rect):
    """Само дъските на един край от wood_geometry (до бетона) - без мястото на шпилката в края на панелите."""
    x, y, w, h, d, (ox, oy), _key = rect
    if ox:
        return (x, y, d, h) if ox > 0 else (x + w - d, y, d, h)
    return (x, y, w, d) if oy > 0 else (x, y + h - d, w, d)


# Челото с дъски, като на схемата (`reference/screenshots/teko-stop-end-wall-formwork-wooden-beams-boards.png`):
# дъската B до бетона по цялата ширина, гредите A зад нея - по една до всеки панел, празно между тях; шпилката - зад
# гредите, през отворите на панелите (на ROD_EDGE_CM от края им - схемата на TEKO, 16.12.2026), с шайба и гайка отвън. Само на чертежа - размерите на гредите и дъската са условни.
WOOD_BOARD_CM = 2.5            # дъската B (до бетона)
WOOD_BEAM_SHARE = 0.3          # всяка греда A - до 30 % от ширината на челото
WOOD_BEAM_MAX_CM = 10.0
WOOD_FILL = '#F3D27A'
WOOD_EDGE = '#9A7D0A'
ROD_FILL = '#4D4D4D'
ROD_PLATE_FILL = '#B8B8B8'
ROD_NUT_FILL = '#E6E6E6'
ROD_EDGE = '#2B2B2B'
ROD_D_CM = 1.2                 # шпилката TR 12


def wood_parts(layout):
    """
    Частите на челата с дъски в план: [(вид, x, y, w, h)] - "board" (B), "beam" (A), "rod", "plate", "nut"; и
    мястото на надписа на всяко чело: [(см дъски, x, y, завъртане, (ox, oy))] - зад шпилката, навън.
    """
    T = PANEL_T
    parts, labels = [], []
    for x, y, w, h, d, (ox, oy), _key in wood_geometry(layout)[1]:
        along_x = ox != 0
        width = h if along_x else w   # ширината на челото (между двата панела)

        def box(u0, u1, v0, v1):
            """u - от бетона навън, v - напречно (от единия панел към другия)."""
            if along_x:
                face = x if ox > 0 else x + w
                xa, xb = sorted((face + ox * u0, face + ox * u1))
                return xa, y + v0, xb - xa, v1 - v0
            face = y if oy > 0 else y + h
            ya, yb = sorted((face + oy * u0, face + oy * u1))
            return x + v0, ya, v1 - v0, yb - ya

        board = min(WOOD_BOARD_CM, d / 2)
        beam = min(width * WOOD_BEAM_SHARE, WOOD_BEAM_MAX_CM)
        parts.append(("board",) + box(0, board, 0, width))
        parts.append(("beam",) + box(board, d, 0, beam))
        parts.append(("beam",) + box(board, d, width - beam, width))
        ext = T + TOP_WALER_T + 1.5          # отвъд панела и ригела
        rc = d + ROD_D_CM / 2 + 0.1          # оста на шпилката - зад гредите, през панелите
        parts.append(("rod",) + box(rc - ROD_D_CM / 2, rc + ROD_D_CM / 2, -ext - 4.5, width + ext + 4.5))
        for v0, v1 in ((-ext - 1.2, -ext), (width + ext, width + ext + 1.2)):
            parts.append(("plate",) + box(rc - 4, rc + 4, v0, v1))
        for v0, v1 in ((-ext - 4, -ext - 1.2), (width + ext + 1.2, width + ext + 4)):
            parts.append(("nut",) + box(rc - 1.8, rc + 1.8, v0, v1))
        lx, ly, _w, _h = box(rc + 3, rc + 3, width / 2, width / 2)
        labels.append((d, lx, ly, 90 if along_x else 0, (ox, oy)))
    return parts, labels


_WOOD_STYLE = {"board": (WOOD_FILL, WOOD_EDGE), "beam": (WOOD_FILL, WOOD_EDGE), "rod": (ROD_FILL, ROD_EDGE),
               "plate": (ROD_PLATE_FILL, ROD_EDGE), "nut": (ROD_NUT_FILL, ROD_EDGE)}


def _wood_label_box(text, x, y, rot, out, pt_per_cm):
    """Средата и половините размери (cm) на надписа на челото - отместен навън с половината си дължина / височина."""
    half_len = TOP_BOARD_FS * _text_width_per_pt(text) / pt_per_cm / 2
    half_h = TOP_BOARD_FS * 0.75 / pt_per_cm / 2
    hx, hy = (half_h, half_len) if rot else (half_len, half_h)
    return x + out[0] * hx, y + out[1] * hy, hx, hy


def _wood_label(layout):
    """„A=200, B=150, дебелина 20 cm, дъски 10 / 5 cm“ - размерите на елемента (без дъските) и дъските на краищата."""
    wood = layout["wood"]
    ends = " / ".join(dt_num(v) for v in wood["ends"].values())
    return f"{_dims_label(wood['orig'])}, {dt('дъски')} {ends} cm"

def _closed_label(layout):
    """Кои челни краища са затворени: "няма", "край 1", "край 2" или "край 1 и 2"."""
    if layout.get("wood"):
        layout = layout["wood"]["orig"]   # затворени - с дъски или с панели
    ends =[str(i + 1) for i, c in enumerate(layout["closed"]) if c]
    return dt("край {ends}", ends=dt(" и ").join(ends)) if ends else dt("няма")

def _dims_label(layout):
    if layout.get("wood"):
        return _wood_label(layout)
    d = layout["dims"]
    typ = layout["type"]
    if typ == "column":
        return f"{dt_num(d['a'])}x{dt_num(d['b'])} cm"
    if typ == "wall":
        return f"L={dt_num(d['length'])} cm, B={dt_num(d['t'])} cm"
    if typ == "l_wall":
        return f"A={dt_num(d['l1'])}, B={dt_num(d['l2'])}, {thickness_label(layout, ' cm')}"
    if typ == "t_wall":
        offset = t_wall_offset_label(layout, " cm")
        return f"A={dt_num(d['l1'])}, B={dt_num(d['l2'])}, {offset + ', ' if offset else ''}{thickness_label(layout, ' cm')}"
    if typ == "shaft":
        return f"A={dt_num(d['l1'])}, B={dt_num(d['l2'])}, {thickness_label(layout, ' cm')}, {shaft_inside_label(layout, ' cm')}"
    return f"A={dt_num(d['l1'])}, B={dt_num(d['l2'])}, C={dt_num(d['l3'])}, {thickness_label(layout, ' cm')}"

# ==========================================
# 3. ИЗГЛЕД ОТГОРЕ (TOP VIEW)
# ==========================================
# Стил по еталонните PDF (Turkey.pdf, Жилищна сграда Шумен1.pdf)
TOP_PANEL = '#E5BEC0'
TOP_PANEL_BORDER = '#3A2E36'
COLOR_BOARD = '#F7DC34'         # Дървена дъска (вложка) под 5 см - жълто, само на чертежа
COLOR_BOARD_BORDER = '#9A7D0A'
TOP_EX = '#A0D784'
TOP_EX_BORDER = '#4F6B45'
TOP_IN = '#4A8F42'
TOP_CONCRETE = '#F1F4F9'
TOP_CONCRETE_BORDER = '#2C3E50'
TOP_GRID = '#E8EBEE'
TOP_TEXT = '#111111'
TOP_GRID_STEP_CM = 10
TOP_LABEL_FS = 9.5      # размер на надписите на панелите (pt)
TOP_LABEL_FS_MIN = 6.0  # под това надписът излиза до панела
TOP_MARGIN_CM = 18


def _text_width_per_pt(text):
    """Ширина на удебелен надпис (pt) при размер на шрифта 1 pt."""
    from matplotlib.textpath import TextPath
    from matplotlib.font_manager import FontProperties
    return TextPath((0, 0), text, size=1, prop=FontProperties(weight='bold')).get_extents().width


def _top_view_title(layout, name):
    """Надпис 'SZ02 колона A=80, B=40 cm' (името без водещото 'Колона'). Размерите са с буквите на
    страните - само '80x40' до име като 'K1-40/80' се четеше обратно (потребителят, 09.11.2026)."""
    if layout.get("wood", {}).get("column"):
        return _top_view_title(layout["wood"]["orig"], name)
    d = layout["dims"]
    if layout["type"] == "column":
        raw = str(name).strip()
        if raw.lower().startswith("колона"):
            raw = raw[len("колона"):].strip()
        return f"{raw} {dt('колона')} A={dt_num(d['a'])}, B={dt_num(d['b'])} cm".strip()
    return str(name)


TOP_WALER = '#5DBB63'
TOP_WALER_BORDER = '#2E7D32'
TOP_PROP = '#9BDB8F'
TOP_PROP_BORDER = '#3E8E41'
TOP_WALER_T = 4  # дебелина на ригела в изгледа отгоре (cm)
TOP_PROP_W = 3   # ширина на вертикализатора в изгледа отгоре (cm)
PROP_IN_CLEAR_CM = 20  # вертикализатор на вътрешна страна - поне толкова от ъгъла IN (перпендикулярната стена)
PROP_MIN_DRAW_CM = 12  # по-къс вертикализатор (няма място) не се рисува
PROP_SHIFTS_CM = (0, 20, -20, 40, -40)  # тясно място - вертикализаторът се измества по стената


def _face_strips(layout, place, poly):
    """
    Лентите с панели в план: {страна: (ос, начало, край по оста, долна и горна граница напречно, посока навън)}.
    Посоката навън (+1/-1 напречно на оста) е към страната без бетон.
    """
    from matplotlib.path import Path
    core = _concrete_path(poly)
    T = PANEL_T
    strips = {}
    for face in layout["faces"]:
        x0, y0, axis, *_ = place[face["name"]]
        length = face["length_cm"]
        a0, c0 = (x0, y0) if axis == 'x' else (y0, x0)
        mid = a0 + length / 2
        probe = (lambda c: (mid, c)) if axis == 'x' else (lambda c: (c, mid))
        # обединен елемент - страната може да продължава отвъд бетона на частта (посоката е записана)
        normal = face.get("normal") or (1 if core.contains_point(probe(c0 - 1)) else -1)
        strips[face["name"]] = (axis, a0, a0 + length, c0, c0 + T, normal)
    return strips


def _prop_marks(layout, strips):
    """Местата на вертикализаторите в план: [(страна, координата по оста)], по calculate_push_pull_props."""
    from accessories_calculator import _prop_positions, _props_on_sides, prop_face_names
    faces = {f["name"]: f for f in layout["faces"]}

    def covering(axis, coord, normal):
        return [n for n, (ax_, a0, a1, *_r, nrm) in strips.items()
                if ax_ == axis and nrm == normal and a0 <= coord <= a1 and not n.startswith("Край")]

    marks = []
    if layout.get("wood", {}).get("column"):   # колона с дъски - 2, по един на двете лица с панели
        for name in ("A", "A1"):
            marks.append((name, strips[name][1] + faces[name]["length_cm"] / 2))
    elif layout["type"] == "column":
        for name in ("A", "B"):
            marks.append((name, strips[name][1] + faces[name]["length_cm"] / 2))
    elif layout["type"] == "shaft":   # само отвън, на четирите страни (вътре няма място)
        for name in prop_face_names(layout, ("A", "B", "C", "D")):
            length = faces[name]["length_cm"]
            outer, _opposite = _props_on_sides(length, layout["height_cm"])
            marks += [(name, strips[name][1] + pos) for pos in _prop_positions(length, outer)]
    else:
        for name in prop_face_names(layout, ("A", "B", "C")):
            axis, a0, _a1, c_lo, _c_hi, normal = strips[name]
            length = faces[name]["length_cm"]
            outer, opposite = _props_on_sides(length, layout["height_cm"], layout["type"] == "wall")
            for pos in _prop_positions(length, outer):
                marks.append((name, a0 + pos))
            for pos in _prop_positions(length, opposite):
                coord = a0 + pos
                # от другата страна на същата стена (най-близката лента)
                names = covering(axis, coord, -normal) or [n for n, s in strips.items()
                                                           if s[0] == axis and s[5] == -normal and not n.startswith("Край")]
                if names:
                    opp = min(names, key=lambda n: abs(strips[n][3] - c_lo))
                    o_a0, o_a1 = strips[opp][1], strips[opp][2]
                    # при ъгъл IN наблизо е перпендикулярната стена - вертикализаторът се отдръпва от нея,
                    # иначе лежи успоредно на нея (върху ригела ѝ) вместо да укрепва своята стена
                    lo = o_a0 + (PROP_IN_CLEAR_CM if faces[opp]["start"] == "IN" else 0)
                    hi = o_a1 - (PROP_IN_CLEAR_CM if faces[opp]["end"] == "IN" else 0)
                    pos = min(max(coord, lo), hi) if lo <= hi else (o_a0 + o_a1) / 2
                    marks.append((opp, pos))
    return marks


def _top_accessories(layout, place, poly):
    """
    Ригели (ленти по външната страна на панелите) и вертикализатори с условна дължина.
    Връща (ригели като правоъгълници, вертикализатори като (начало, край)) в координати на плана.
    """
    T = PANEL_T
    strips = _face_strips(layout, place, poly)
    faces = {f["name"]: f for f in layout["faces"]}
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    prop_len = min(80.0, max(40.0, 0.3 * span))

    def to_xy(axis, along, cross):
        return (along, cross) if axis == 'x' else (cross, along)

    walers = []
    with_waler = set()
    for name, (axis, a0, a1, c_lo, c_hi, normal) in strips.items():
        if faces[name]["length_cm"] <= NARROW_LIMIT_CM:
            continue
        with_waler.add(name)
        ext = T + TOP_WALER_T  # над външните ъгли ригелите се застъпват
        s0 = a0 - (ext if faces[name]["start"] == "EX" else 0)
        s1 = a1 + (ext if faces[name]["end"] == "EX" else 0)
        edge = c_hi if normal > 0 else c_lo
        w_lo = edge if normal > 0 else edge - TOP_WALER_T
        x, y = to_xy(axis, s0, w_lo)
        w, h = (s1 - s0, TOP_WALER_T) if axis == 'x' else (TOP_WALER_T, s1 - s0)
        walers.append((x, y, w, h))

    # Препятствия: лентите с панели и ригелите - вертикализаторът спира преди тях;
    # ако се застъпва с вече начертан вертикализатор, не се рисува (в сметката си остава)
    boxes = [(x, y, x + w, y + h) for x, y, w, h in walers]
    for axis, a0, a1, c_lo, c_hi, _n in strips.values():
        (x0, y0), (x1, y1) = to_xy(axis, a0, c_lo), to_xy(axis, a1, c_hi)
        boxes.append((x0, y0, x1, y1))
    drawn = []

    def free_length(p0, d, length, obstacles):
        k = 0 if d[0] else 1  # ос на вертикализатора
        for bx0, by0, bx1, by1 in obstacles:
            lo, hi = (by0, by1) if k == 0 else (bx0, bx1)
            if lo - 3 < p0[1 - k] < hi + 3:
                near = (bx0, by0)[k] if d[k] > 0 else (bx1, by1)[k]
                dist = (near - p0[k]) * d[k]
                if dist > 0.5:
                    length = min(length, dist - 6)
        return length

    marks = _prop_marks(layout, strips)
    # първо външните страни (пълна дължина), после вътрешните - по-късите страни първи (симетрично)
    marks.sort(key=lambda m: (m[0] not in ("A", "B", "C", "D"), faces[m[0]]["length_cm"]))
    def overlaps(bx):
        return any(bx[0] < o[2] and o[0] < bx[2] and bx[1] < o[3] and o[1] < bx[3] for o in drawn)

    props = []
    for name, coord in marks:
        axis, a0, a1, c_lo, c_hi, normal = strips[name]
        edge = (c_hi if normal > 0 else c_lo) + (normal * TOP_WALER_T if name in with_waler else 0)
        d = to_xy(axis, 0, normal)
        # при тясно място (пресича вече начертан вертикализатор) се измества по стената с 20 / 40 см,
        # без да се доближава до ъгъл IN; избира се мястото, където е най-дълъг (при равни - най-малкото изместване)
        lo = a0 + (PROP_IN_CLEAR_CM if faces[name]["start"] == "IN" else 0)
        hi = a1 - (PROP_IN_CLEAR_CM if faces[name]["end"] == "IN" else 0)
        best = None
        for shift in PROP_SHIFTS_CM:
            pos = coord + shift
            if shift and not (lo <= pos <= hi):
                continue
            p0 = to_xy(axis, pos, edge)
            full = max(15.0, free_length(p0, d, prop_len, boxes))
            length = free_length(p0, d, full, drawn)   # скъсява се до вече начертан вертикализатор
            p1 = (p0[0] + d[0] * length, p0[1] + d[1] * length)
            bx = (min(p0[0], p1[0]) - 4, min(p0[1], p1[1]) - 4, max(p0[0], p1[0]) + 4, max(p0[1], p1[1]) + 4)
            if length < PROP_MIN_DRAW_CM or overlaps(bx):
                continue
            if best is None or length > best[0] + 1e-6:
                best = (length, p0, p1, bx)
            if length >= full - 1e-6:
                break
        if best is None:
            continue
        _length, p0, p1, bx = best
        props.append((p0, p1))
        drawn.append(bx)
    return walers, props


TOP_SIDE_FS = 10          # размер на буквите на страните (pt)
TOP_SIDE_COLOR = '#1F4E79'
TOP_SIDE_GAP_PT = 4       # от външния ръб на панела (или ригела) до буквата
TOP_DIM_FS = 9.5          # размерите на колоната („50 cm“, „25 cm“)


def _prop_points(props):
    """Точки по цялата дължина на всеки вертикализатор (не само основата му)."""
    return [(p0[0] + t * (p1[0] - p0[0]), p0[1] + t * (p1[1] - p0[1])) for p0, p1 in props for t in (0, 0.5, 1)]


def _column_a_dim(layout, strips, walers, props, pt_per_cm):
    """
    Размерът на страна A на колона - долу, до страна A и буквата A, на реда на буквата (потребителят,
    09.11.2026: отгоре, над наименованието, се четеше като част от него). Мястото по дължината е далеч
    от вертикализаторите. Връща (надпис, x, y, половината ширина на надписа в cm).
    """
    _axis, a0, a1, c_lo, _c_hi, _normal = strips["A"]
    text = f"{dt_num(layout['dims']['a'])} cm"
    half_w = TOP_DIM_FS * _text_width_per_pt(text) / 2 / pt_per_cm
    has_waler = any(x - 0.5 <= (a0 + a1) / 2 <= x + w + 0.5 and y - 0.5 <= c_lo - TOP_WALER_T / 2 <= y + h + 0.5
                    for x, y, w, h in walers)
    y = c_lo - (TOP_WALER_T if has_waler else 0) - (0.75 * TOP_DIM_FS / 2 + TOP_SIDE_GAP_PT) / pt_per_cm
    avoid = _prop_points(props)

    def score(frac):
        x = a0 + frac * (a1 - a0)
        dist = min((math.hypot(x - px, y - py) for px, py in avoid), default=1e9) - half_w
        return (min(dist, 25.0), -abs(frac - 0.5))

    frac = max((0.5, 0.65, 0.35, 0.8, 0.2), key=score)
    return text, a0 + frac * (a1 - a0), y, half_w


TOP_DIM_GAP_PT = 6        # между буквата B1 и размера под нея


def _column_b_dim(side_labels, pt_per_cm):
    """
    Размерът на страна B на колона (вертикален надпис) - под буквата B1, с малко разстояние, по средата ѝ
    (потребителят, 09.11.2026: при тясна колона, напр. 215x25, „25 cm“ се застъпваше с B1).
    Връща (x на средата, y на горния край).
    """
    lx, ly = next((x, y) for label, x, y in side_labels if label == "B1")
    return lx, ly - (0.75 * TOP_SIDE_FS / 2 + TOP_DIM_GAP_PT) / pt_per_cm


def _side_labels(layout, strips, walers, props, pt_per_cm):
    """
    Букви на страните (A, A1, B, B1 ...) извън кофража - от страната без бетон, след ригела.
    По дължината на страната се избира място далеч от вертикализаторите (за предпочитане в средата).
    Челните страни („Край ...“) не се надписват. pt_per_cm - мащабът на чертежа, за да не опира
    буквата в панела или ригела. Връща [(надпис, x, y)].
    """
    def to_xy(axis, along, cross):
        return (along, cross) if axis == 'x' else (cross, along)

    avoid = _prop_points(props)
    if layout["type"] == "column":
        # размерът на страна A е долу, на реда на буквата A (размерът на B е вдясно от буквата B1)
        _text, dx, dy, half_w = _column_a_dim(layout, strips, walers, props, pt_per_cm)
        avoid += [(dx - half_w, dy), (dx, dy), (dx + half_w, dy)]
    waler_boxes = [(x, y, x + w, y + h) for x, y, w, h in walers]
    labels = []
    for name, (axis, a0, a1, c_lo, c_hi, normal) in strips.items():
        if name.startswith("Край"):
            continue
        edge = c_hi if normal > 0 else c_lo
        mid_pt = to_xy(axis, (a0 + a1) / 2, edge + normal * (TOP_WALER_T / 2))
        has_waler = any(bx0 - 0.5 <= mid_pt[0] <= bx1 + 0.5 and by0 - 0.5 <= mid_pt[1] <= by1 + 0.5
                        for bx0, by0, bx1, by1 in waler_boxes)
        label = name.split()[0]
        # половината от буквата напречно на страната: ширина при вертикална страна, височина при хоризонтална
        half_pt = (0.62 * len(label) if axis == 'y' else 0.75) * TOP_SIDE_FS / 2
        gap_cm = (half_pt + TOP_SIDE_GAP_PT) / pt_per_cm
        cross = edge + normal * ((TOP_WALER_T if has_waler else 0) + gap_cm)

        def score(frac):
            x, y = to_xy(axis, a0 + frac * (a1 - a0), cross)
            dist = min((math.hypot(x - px, y - py) for px, py in avoid), default=1e9)
            return (min(dist, 25.0), -abs(frac - 0.5))

        frac = max((0.5, 0.35, 0.65, 0.2, 0.8), key=score)
        x, y = to_xy(axis, a0 + frac * (a1 - a0), cross)
        labels.append((label, x, y))
    return labels


TOP_BOARD_FS = 7          # надписът „ДЪСКА 2,5 см“ (pt)


def _board_labels(layout, place, strips, walers, props, side_labels, pt_per_cm):
    """
    Надписите на дъските в изгледа отгоре: [(текст, x, y, x на дъската, y на дъската)].
    Само на външните страни (A, B, C ...) - A1, B1 ... са срещу тях; челата са без дъска.
    Надписът е навън от страната, на първото място без вертикализатор, ригел, буква или панел.
    """
    T = PANEL_T
    blocked = [(x, y, x + w, y + h) for x, y, w, h in walers]
    blocked += [(min(a[0], b[0]) - 3, min(a[1], b[1]) - 3, max(a[0], b[0]) + 3, max(a[1], b[1]) + 3)
                for a, b in props]
    blocked += [(lx - 6, ly - 6, lx + 6, ly + 6) for _l, lx, ly in side_labels]
    blocked += [(min(a0, a1) if ax == 'x' else c0, c0 if ax == 'x' else min(a0, a1),
                 max(a0, a1) if ax == 'x' else c1, c1 if ax == 'x' else max(a0, a1))
                for ax, a0, a1, c0, c1, _n in strips.values()]

    def free(box):
        return not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in blocked)

    labels = []
    for face in layout["faces"]:
        if face["name"][1:2] == "1":
            continue
        x0, y0, axis, *rev = place[face["name"]]
        normal = strips[face["name"]][5]
        pieces = face_row_pieces(face, layout["height_levels"][0], face["rows"][0])
        s = 0
        for w, is_board, _panel_w in (pieces[::-1] if rev and rev[0] else pieces):
            if is_board:
                text = dt("ДЪСКА {w} см", w=dt_num(w))
                half_w = TOP_BOARD_FS * _text_width_per_pt(text) / pt_per_cm / 2 + 1
                half_h = TOP_BOARD_FS * 0.7 / pt_per_cm + 1
                bx, by = (x0 + s + w / 2, y0 + T / 2) if axis == 'x' else (x0 + T / 2, y0 + s + w / 2)
                tip = (bx, by + normal * T / 2) if axis == 'x' else (bx + normal * T / 2, by)
                spots = []
                for out in (20, 32, 45, 60):
                    for shift in (-35, 35, -70, 70, 0):
                        if axis == 'x':
                            spots.append((bx + shift, by + normal * (T / 2 + out)))
                        else:
                            spots.append((bx + normal * (T / 2 + out + half_w), by + shift))
                tx, ty = next((p for p in spots
                               if free((p[0] - half_w, p[1] - half_h, p[0] + half_w, p[1] + half_h))), spots[0])
                blocked.append((tx - half_w, ty - half_h, tx + half_w, ty + half_h))
                labels.append((text, tx, ty, *tip))
            s += w
    return labels


def generate_top_view_buf(layout, name="Елемент"):
    T = PANEL_T
    poly, place, corners = _plan_geometry(layout)
    walers, props = _top_accessories(layout, place, poly)

    # Граници на чертежа: бетон + ленти с панели + ъгли + ригели + вертикализатори
    xs = [p[0] for p in poly] + [x for _, x, _ in corners] + [x + T for _, x, _ in corners]
    ys = [p[1] for p in poly] + [y for _, _, y in corners] + [y + T for _, _, y in corners]
    for face in layout["faces"]:
        x0, y0, axis, *_ = place[face["name"]]
        length = sum(p[0] for p in face_row_pieces(face, layout["height_levels"][0], face["rows"][0]))
        xs += [x0, x0 + (length if axis == 'x' else T)]
        ys += [y0, y0 + (T if axis == 'x' else length)]
    for x, y, w, h in walers:
        xs += [x, x + w]
        ys += [y, y + h]
    for (px0, py0), (px1, py1) in props:
        xs += [px0 - 4, px1 - 4, px0 + 4, px1 + 4]
        ys += [py0 - 4, py1 - 4, py0 + 4, py1 + 4]

    fig_w = 6.0
    # Букви на страните: мащабът е приблизително този без тях (широчината на фигурата е постоянна)
    label_pt_per_cm = fig_w * 72 / (max(xs) - min(xs) + 2 * TOP_MARGIN_CM)
    side_labels = _side_labels(layout, _face_strips(layout, place, poly), walers, props, label_pt_per_cm)
    for _label, lx, ly in side_labels:
        xs += [lx - 5, lx + 5]
        ys += [ly - 5, ly + 5]
    board_labels = _board_labels(layout, place, _face_strips(layout, place, poly), walers, props,
                                 side_labels, label_pt_per_cm)
    for text, tx, ty, _bx, _by in board_labels:
        half_w = TOP_BOARD_FS * _text_width_per_pt(text) / label_pt_per_cm / 2
        xs += [tx - half_w, tx + half_w]
        ys += [ty - 5, ty + 5]
    # „🪵 Без малки панели“ - частите на челата и надписите им (в границите на чертежа)
    wood_parts_, wood_texts = [], []
    if layout.get("wood"):
        wood_parts_, spots = wood_parts(layout)
        for kind, x, y, w, h in wood_parts_:
            xs += [x, x + w]
            ys += [y, y + h]
        for d_cm, lx, ly, rot, out in spots:
            text = dt("ДЪСКИ {w} см", w=dt_num(d_cm))
            cx, cy, hx, hy = _wood_label_box(text, lx, ly, rot, out, label_pt_per_cm)
            wood_texts.append((text, cx, cy, rot))
            xs += [cx - hx, cx + hx]
            ys += [cy - hy, cy + hy]
    if layout["type"] == "column":
        a_dim = _column_a_dim(layout, _face_strips(layout, place, poly), walers, props, label_pt_per_cm)
        xs += [a_dim[1] - a_dim[3], a_dim[1] + a_dim[3]]
        ys += [a_dim[2] - 5]
        b_dim = _column_b_dim(side_labels, label_pt_per_cm)
        b_text = f"{dt_num(layout['dims']['b'])} cm"
        ys += [b_dim[1] - TOP_DIM_FS * _text_width_per_pt(b_text) / label_pt_per_cm - 3]
    x_min, x_max = min(xs) - TOP_MARGIN_CM, max(xs) + TOP_MARGIN_CM
    y_min, y_max = min(ys) - TOP_MARGIN_CM, max(ys) + TOP_MARGIN_CM + 8  # място за надписите отгоре

    fig_h = max(1.6, fig_w * (y_max - y_min) / (x_max - x_min))
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=DPI_RESOLUTION)

    # Мрежа през 10 cm
    g = TOP_GRID_STEP_CM
    for gx in range(int(math.ceil(x_min / g)) * g, int(x_max) + 1, g):
        ax.plot([gx, gx], [y_min, y_max], color=TOP_GRID, linewidth=0.6, zorder=0)
    for gy in range(int(math.ceil(y_min / g)) * g, int(y_max) + 1, g):
        ax.plot([x_min, x_max], [gy, gy], color=TOP_GRID, linewidth=0.6, zorder=0)

    if layout["type"] == "shaft":   # пръстен: запълването без контур, после външният и вътрешният контур
        ax.add_patch(patches.Polygon(poly, facecolor=TOP_CONCRETE, edgecolor='none', zorder=1))
        for ring in (poly[:4], poly[5:9]):
            ax.add_patch(patches.Polygon(ring, fill=False, edgecolor=TOP_CONCRETE_BORDER, linewidth=1.0, zorder=1))
    else:
        ax.add_patch(patches.Polygon(poly, facecolor=TOP_CONCRETE, edgecolor=TOP_CONCRETE_BORDER, linewidth=1.0,
                                     zorder=1))

    # Размер на надписа според мащаба: да се събира по дължината на панела (без застъпване);
    # ако и най-малкият размер не стига - надписът излиза до панела, към бетона, на два реда през един
    pt_per_cm = min(fig_w * 72 / (x_max - x_min), fig_h * 72 / (y_max - y_min))
    strips = _face_strips(layout, place, poly)

    # „🪵 Без малки панели“ - челата с дъски като на схемата: дъската B, гредите A, шпилката с шайбите и гайките;
    # надписът - навън, зад шпилката
    for kind, x, y, w, h in wood_parts_:
        fill, edge = _WOOD_STYLE[kind]
        ax.add_patch(patches.Rectangle((x, y), w, h, facecolor=fill, edgecolor=edge, linewidth=0.6,
                                       hatch='////' if kind == "rod" else None, zorder=5.5 if kind != "board"
                                       and kind != "beam" else 1.5))
    for text, tx, ty, rot in wood_texts:
        ax.text(tx, ty, text, ha='center', va='center', fontsize=TOP_BOARD_FS, fontweight='bold', color=TOP_TEXT,
                rotation=rot, zorder=7)

    # Долният ред на всяка страна; точка на всяка фуга между панели
    for face in layout["faces"]:
        x0, y0, axis, *rev = place[face["name"]]
        normal = strips[face["name"]][5]
        s = 0
        outside = 0
        pieces = face_row_pieces(face, layout["height_levels"][0], face["rows"][0])
        widths = pieces[::-1] if rev and rev[0] else pieces
        for i, (w, is_board, panel_w) in enumerate(widths):
            if is_board:
                # дървената дъска (под 5 см) - жълто; надписът е по-долу (_board_labels)
                rect = ((x0 + s, y0), w, T) if axis == 'x' else ((x0, y0 + s), T, w)
                ax.add_patch(patches.Rectangle(*rect, facecolor=COLOR_BOARD, edgecolor=COLOR_BOARD_BORDER,
                                               linewidth=0.6, zorder=2))
                s += w
                continue
            label = f"{int(panel_w)}"
            fs = min(TOP_LABEL_FS, w * pt_per_cm * 0.65 / _text_width_per_pt(label))
            cross = T / 2
            if fs < TOP_LABEL_FS_MIN:
                fs = TOP_LABEL_FS_MIN
                line_cm = fs * 1.15 / pt_per_cm
                step_in = T / 2 + 1 + line_cm * (0.5 + outside % 2)
                cross = T / 2 - normal * step_in
                outside += 1
            if axis == 'x':
                ax.add_patch(patches.Rectangle((x0 + s, y0), w, T, facecolor=TOP_PANEL, edgecolor=TOP_PANEL_BORDER, linewidth=0.7, zorder=2))
                ax.text(x0 + s + w/2, y0 + cross, label, ha='center', va='center', fontsize=fs, fontweight='bold', color=TOP_TEXT, zorder=4)
                if i > 0:
                    ax.plot(x0 + s, y0 + T/2, 'o', markersize=1.8, color=TOP_TEXT, zorder=5)
            else:
                ax.add_patch(patches.Rectangle((x0, y0 + s), T, w, facecolor=TOP_PANEL, edgecolor=TOP_PANEL_BORDER, linewidth=0.7, zorder=2))
                ax.text(x0 + cross, y0 + s + w/2, label, ha='center', va='center', fontsize=fs, fontweight='bold', color=TOP_TEXT, rotation=90, zorder=4)
                if i > 0:
                    ax.plot(x0 + T/2, y0 + s, 'o', markersize=1.8, color=TOP_TEXT, zorder=5)
            s += w

    # Ъгли: EX - светлозелено, IN - тъмнозелено; надписът е вътре в квадрата
    for kind, x, y in corners:
        if kind == "EX":
            ax.add_patch(patches.Rectangle((x, y), T, T, facecolor=TOP_EX, edgecolor=TOP_EX_BORDER, linewidth=0.7, zorder=3))
            ax.text(x + T/2, y + T/2, "EX", ha='center', va='center', fontsize=6.5, fontweight='bold', color=TOP_TEXT, zorder=4)
        else:
            ax.add_patch(patches.Rectangle((x, y), T, T, facecolor=TOP_IN, edgecolor=TOP_EX_BORDER, linewidth=0.7, zorder=3))
            ax.text(x + T/2, y + T/2, "IN", ha='center', va='center', fontsize=6.5, fontweight='bold', color='white', zorder=4)

    # Ригели по външната страна на панелите
    for x, y, w, h in walers:
        ax.add_patch(patches.Rectangle((x, y), w, h, facecolor=TOP_WALER, edgecolor=TOP_WALER_BORDER,
                                       linewidth=0.5, zorder=2.5))

    # Вертикализатори (условна дължина): тънък зелен правоъгълник с 3 точки, като в еталона
    for (px0, py0), (px1, py1) in props:
        w = TOP_PROP_W
        x, y = min(px0, px1), min(py0, py1)
        if px0 == px1:
            rect = (x - w / 2, y), w, abs(py1 - py0)
        else:
            rect = (x, y - w / 2), abs(px1 - px0), w
        ax.add_patch(patches.Rectangle(*rect, facecolor=TOP_EX, edgecolor=TOP_EX_BORDER, linewidth=0.7, zorder=6))
        for t in (0.25, 0.5, 0.75):
            ax.plot(px0 + t * (px1 - px0), py0 + t * (py1 - py0), 'o', markersize=1.2,
                    color=TOP_EX_BORDER, zorder=6.1)

    # Надписите на дъските, със стрелка към дъската
    for text, tx, ty, bx, by in board_labels:
        ax.annotate(text, xy=(bx, by), xytext=(tx, ty), ha='center', va='center', fontsize=TOP_BOARD_FS,
                    fontweight='bold', color=TOP_TEXT, zorder=7,
                    arrowprops=dict(arrowstyle='->', linewidth=0.7, color=TOP_TEXT))

    # Букви на страните извън кофража
    for label, lx, ly in side_labels:
        ax.text(lx, ly, label, ha='center', va='center', fontsize=TOP_SIDE_FS, fontweight='bold',
                color=TOP_SIDE_COLOR, zorder=7)

    # Надписи: наименование отгоре; при колона - размерът на A долу до буквата A, на B - вдясно (вертикално)
    top_y = max(ys)
    mid_x = (min(p[0] for p in poly) + max(p[0] for p in poly)) / 2
    if layout["type"] == "column":
        d = layout["dims"]
        text, dx, dy, _half_w = a_dim
        ax.text(dx, dy, text, ha='center', va='center', fontsize=TOP_DIM_FS, fontweight='bold', color=TOP_TEXT)
        # под буквата B1 (вдясно, където няма вертикализатор)
        ax.text(b_dim[0], b_dim[1], b_text, ha='center', va='top',
                fontsize=TOP_DIM_FS, fontweight='bold', color=TOP_TEXT, rotation=90)
    ax.text(mid_x, top_y + 2.5, _top_view_title(layout, name), ha='center', va='bottom', fontsize=11.5,
            fontweight='bold', color=TOP_TEXT)

    ax.set_xlim(x_min, x_max)
    ax.set_ylim(y_min, y_max)
    ax.set_aspect('equal', adjustable='box')
    ax.axis('off')
    plt.subplots_adjust(left=0, right=1, top=1, bottom=0)

    buf = io.BytesIO()
    plt.savefig(buf, format='png', bbox_inches='tight', pad_inches=0.02, dpi=DPI_RESOLUTION)
    plt.close(fig)
    buf.seek(0)
    return buf

# ==========================================
# 4. ИЗГЛЕД ОТПРЕД (FRONT VIEW) - ВСИЧКИ СТРАНИ
# ==========================================
FRONT_FIG_W_IN = 7.5  # ширина на фигурата на изгледа отпред (2 страни на ред)


def generate_front_view_buf(layout, name="Елемент"):
    """Изгледът отпред с всички страни в една картинка."""
    return _front_view_buf(layout, _front_faces(layout), title=True)


def generate_front_view_row_bufs(layout, name="Елемент"):
    """Изгледът отпред по редове (по 2 страни), за да се разпределя по страниците без празни места."""
    faces = _front_faces(layout)
    return [_front_view_buf(layout, faces[i:i + 2], title=(i == 0)) for i in range(0, len(faces), 2)]


def _front_faces(layout):
    return [f for f in layout["faces"] if not f["name"].startswith("Край")]


def _front_view_buf(layout, faces, title=True):
    h_levels = layout["height_levels"]
    waler_levels = waler_levels_cm(layout["height_cm"], h_levels[0] if h_levels else 150)
    h_cm = panel_height_cm(layout)  # на чертежа - височината на панелите (262 -> 265)

    n_rows = int(math.ceil(len(faces) / 2.0))
    fig, axes = plt.subplots(n_rows, 2, figsize=(FRONT_FIG_W_IN, 2.9 * n_rows), dpi=DPI_RESOLUTION, squeeze=False)

    def draw_side_front(ax, face):
        side_len = sum(p[0] for p in face_row_pieces(face, h_levels[0], face["rows"][0]))

        for edge, x in [("start", -10), ("end", side_len)]:
            kind = face[edge]
            if kind:
                color = COLOR_CORNER_EX if kind == "EX" else COLOR_CORNER_IN
                ax.add_patch(patches.Rectangle((x, 0), 10, h_cm, facecolor=color, edgecolor='black', linewidth=0.8, zorder=1))
                ax.text(x + 5, h_cm + 6, kind, ha='center', va='bottom', fontsize=5, fontweight='bold')

        waler_positions = []
        if side_len > NARROW_LIMIT_CM:
            waler_positions = waler_levels
            for w_y in waler_positions:
                if w_y < h_cm:
                    ax.add_patch(patches.Rectangle((-14, w_y - 4), side_len + 28, 8,
                                                   facecolor=COLOR_WALER, edgecolor='#1E8449', linewidth=0.6, alpha=0.9, zorder=2))

        top_y = h_cm + 20  # горна граница на чертежа
        curr_y = 0
        for h_val, row in zip(h_levels, face["rows"]):
            curr_x = 0
            # надписът е в средата на видимата част на панела (горният ред може да излиза над чертежа)
            label_y = (curr_y + min(curr_y + h_val, top_y)) / 2
            if is_compensator_row(h_val):
                # компенсаторът отгоре - една сива лента по цялата страна
                ax.add_patch(patches.Rectangle((0, curr_y), side_len, h_val, linewidth=0.8,
                                               edgecolor='#4A5560', facecolor=COLOR_COMPENSATOR, zorder=1))
                ax.text(side_len / 2, curr_y + h_val / 2, f"TC {int(h_val)} {dt('см')}", ha='center', va='center',
                        fontsize=4.5, color='#111111', fontweight='bold', zorder=5)
                curr_y += h_val
                continue
            for draw_w, is_board, w_val in face_row_pieces(face, h_val, row):
                if is_board:
                    # дървената дъска - жълта лента, без надпис (надписът е в изгледа отгоре)
                    ax.add_patch(patches.Rectangle((curr_x, curr_y), draw_w, h_val, linewidth=0.6,
                                                   edgecolor=COLOR_BOARD_BORDER, facecolor=COLOR_BOARD, zorder=1.5))
                    curr_x += draw_w
                    continue
                rect = patches.Rectangle((curr_x, curr_y), draw_w, h_val,
                                         linewidth=0.8, edgecolor=COLOR_PANEL_BORDER, facecolor=COLOR_PANEL, zorder=1)
                ax.add_patch(rect)
                if h_val < 60:
                    # ред легнали панели 20-35 см: надписът хоризонтално (120/20, 20/15)
                    text_str = f"{int(max(w_val, h_val))}/{int(min(w_val, h_val))}"
                    rotation = 0 if w_val >= 40 else 90
                else:
                    text_str = f"{int(h_val)}/{int(w_val)}" if h_val != 60 else f"{int(w_val)}/60"
                    rotation = 90
                ax.text(curr_x + draw_w / 2, label_y, text_str,
                        ha='center', va='center', fontsize=5 if h_val >= 60 else 4, color='#111111',
                        fontweight='bold', rotation=rotation, zorder=5,
                        bbox=dict(boxstyle='round,pad=0.15', facecolor='white', alpha=0.9, edgecolor='none'))
                curr_x += draw_w
            curr_y += h_val

        # „🪵 Без малки панели“ - шпилките зад дъските не се рисуват в изгледа отпред (потребителят, 16.12.2026)

        dim_line_x = -24
        ax.plot([dim_line_x, dim_line_x], [0, h_cm], color='#333333', linewidth=0.8, zorder=3)
        ax.plot([dim_line_x - 2, dim_line_x + 2], [0, 0], color='#333333', linewidth=0.8)
        ax.text(dim_line_x - 4, 0, "0", ha='right', va='center', fontsize=5, fontweight='bold', color='#333333')

        ax.plot([dim_line_x - 2, dim_line_x + 2], [h_cm, h_cm], color='#333333', linewidth=0.8)
        ax.text(dim_line_x - 4, h_cm, dt_num(h_cm), ha='right', va='center', fontsize=5, fontweight='bold', color='#333333')

        for w_y in waler_positions:
            if 0 < w_y < h_cm:
                ax.plot([dim_line_x - 3, dim_line_x + 3], [w_y, w_y], color='#27AE60', linewidth=1.2, zorder=4)
                ax.text(dim_line_x - 5, w_y, f"{int(w_y)}", ha='right', va='center', fontsize=5, fontweight='bold', color='#1E8449')

        ax.set_xlim(-35, side_len + 20)
        ax.set_ylim(-10, top_y)
        ax.set_aspect('equal', adjustable='box')
        ax.axis('off')
        ax.set_title(f"{dt('Страна')} {dt_face(face['name'])} ({dt_num(side_len)}x{dt_num(h_cm)} cm)",
                     fontsize=8, fontweight='bold')

    flat_axes = axes.flatten()
    for ax, face in zip(flat_axes, faces):
        draw_side_front(ax, face)
    for ax in flat_axes[len(faces):]:
        ax.axis('off')

    if title:
        fig.suptitle(dt("Изглед отпред (Front View)"), fontsize=9, fontweight='bold', y=0.99)
    plt.tight_layout()

    buf = io.BytesIO()
    plt.savefig(buf, format='png', bbox_inches='tight', pad_inches=0.05, dpi=DPI_RESOLUTION)
    plt.close(fig)
    buf.seek(0)
    return buf

# ==========================================
# 5. ИНДИВИДУАЛЕН 3D КОФРАЖЕН ИЗГЛЕД
# ==========================================
# Цветове на 3D изгледа (взети от еталона)
COLOR_3D_PANEL = '#E5BFBE'
COLOR_3D_COMPENSATOR = '#C8D1DC'
COLOR_3D_CORNER = '#A0D784'
COLOR_3D_CORNER_IN = '#4A8F42'
COLOR_3D_CORNER_EDGE = '#4F8F3A'
COLOR_3D_CONCRETE = '#A7A7A9'
COLOR_3D_EDGE = '#211018'
COLOR_3D_GRID = (0.80, 0.83, 0.87)

# Камера по тип елемент (височина и посока на гледане), като в еталона:
# колона - дългата страна вляво; стени - срещу външния ъгъл / външната страна
VIEW_3D = {
    "column": (28, 32),
    "wall": (28, -62),
    "l_wall": (30, -130),
    "u_wall": (32, -115),
    "t_wall": (30, -60),
    "shaft": (32, -55),
}


def generate_3d_axonometry_buf(layout, name="Елемент"):
    """
    3D изглед на елемент като в еталона: перспектива, реални пропорции, плътни цветове,
    бетон до височината на елемента и мрежа на земята. Ъглите стигат до горния край на панелите.
    Рисуват се само видимите и непокрити стени на кутиите (matplotlib няма z-buffer),
    а контурите са в същата колекция, за да се закриват от предните стени.
    """
    from mpl_toolkits.mplot3d.art3d import Line3DCollection
    from mpl_toolkits.mplot3d import proj3d
    from matplotlib.path import Path

    T = PANEL_T
    h = layout["height_cm"]
    top = sum(layout["height_levels"])  # горен край на панелите
    poly, place, corners = _plan_geometry(layout)
    elev, azim = VIEW_3D.get(layout["type"], (28, -62))

    # Кутии: (x0, y0, z0, dx, dy, dz, цвят, цвят на контура)
    boxes = []
    for face in layout["faces"]:
        x0, y0, axis, *rev = place[face["name"]]
        curr_z = 0
        for h_val, row in zip(layout["height_levels"], face["rows"]):
            s = 0
            col = COLOR_3D_COMPENSATOR if is_compensator_row(h_val) else COLOR_3D_PANEL
            pieces = face_row_pieces(face, h_val, row)
            for w_val, is_board, _panel_w in (pieces[::-1] if rev and rev[0] else pieces):
                c = COLOR_BOARD if is_board else col
                if axis == 'x':
                    boxes.append((x0 + s, y0, curr_z, w_val, T, h_val, c, COLOR_3D_EDGE))
                else:
                    boxes.append((x0, y0 + s, curr_z, T, w_val, h_val, c, COLOR_3D_EDGE))
                s += w_val
            curr_z += h_val
    for kind, x, y in corners:
        col = COLOR_3D_CORNER if kind == "EX" else COLOR_3D_CORNER_IN
        boxes.append((x, y, 0, T, T, top, col, COLOR_3D_CORNER_EDGE))

    core = _concrete_path(poly)

    # Бетонът - също кутии (ивици по y), за да се подрежда отзад-напред заедно с панелите:
    # при T-стена панелите зад реброто иначе се рисуват върху бетона
    ys_cut = sorted({p[1] for p in poly})
    xs_cut = sorted({p[0] for p in poly})
    for y0c, y1c in zip(ys_cut, ys_cut[1:]):
        ym = (y0c + y1c) / 2
        run = None
        for x0c, x1c in zip(xs_cut, xs_cut[1:]):
            if core.contains_point(((x0c + x1c) / 2, ym)):
                run = (run[0], x1c) if run else (x0c, x1c)
            elif run:
                boxes.append((run[0], y0c, 0, run[1] - run[0], y1c - y0c, h, COLOR_3D_CONCRETE, COLOR_3D_CONCRETE))
                run = None
        if run:
            boxes.append((run[0], y0c, 0, run[1] - run[0], y1c - y0c, h, COLOR_3D_CONCRETE, COLOR_3D_CONCRETE))
    # „🪵 Без малки панели“ - дъската и гредите до горния край на панелите, шпилките зад тях - по нивата (по 2 на
    # ниво - една над друга)
    if layout.get("wood"):
        from wood_ends import end_rods
        parts, _labels = wood_parts(layout)
        for kind, x, y, w, d_y in parts:
            if kind in ("board", "beam"):
                boxes.append((x, y, 0, w, d_y, top, WOOD_FILL, WOOD_EDGE))
        rods = [p for p in parts if p[0] in ("rod", "plate", "nut")]   # по 5 на чело (шпилка, 2 шайби, 2 гайки)
        ends = wood_geometry(layout)[1]
        solid = list(boxes)

        def cut_rod(x, y, w, d_y, z0, dz):
            """Шпилката минава през панелите - кутиите не бива да се пресичат: само парчетата извън тях."""
            along_x = w > d_y
            lo, hi = (x, x + w) if along_x else (y, y + d_y)
            cuts = []
            for bx, by, bz, bdx, bdy, bdz, *_ in solid:
                if bz < z0 + dz and z0 < bz + bdz and bx < x + w and x < bx + bdx and by < y + d_y and y < by + bdy:
                    cuts.append((bx, bx + bdx) if along_x else (by, by + bdy))
            pieces, start = [], lo
            for c0, c1 in sorted(cuts):
                if c0 > start:
                    pieces.append((start, min(c0, hi)))
                start = max(start, c1)
            if start < hi:
                pieces.append((start, hi))
            return [(a0, y, a1 - a0, d_y) if along_x else (x, a0, w, a1 - a0) for a0, a1 in pieces if a1 - a0 > 0.1]

        for i, (_x, _y, _w, _h, _d, _out, key) in enumerate(ends):
            levels = end_rods(layout, layout["wood"]["widths"][key])
            for kind, x, y, w, d_y in rods[i * 5:(i + 1) * 5]:
                size = ROD_D_CM if kind == "rod" else 8.0 if kind == "plate" else 3.6
                for z, _force, n in levels:
                    for k in range(n):
                        zc = z + (k - (n - 1) / 2) * 12
                        pieces = cut_rod(x, y, w, d_y, zc - size / 2, size) if kind == "rod" else [(x, y, w, d_y)]
                        for px, py, pw, pd in pieces:
                            boxes.append((px, py, zc - size / 2, pw, pd, size,
                                          ROD_FILL if kind == "rod" else ROD_PLATE_FILL, ROD_EDGE))

    def in_box(p, skip=None):
        for j, (bx, by, bz, dx, dy, dz, *_) in enumerate(boxes):
            if j != skip and bx < p[0] < bx + dx and by < p[1] < by + dy and bz < p[2] < bz + dz:
                return True
        return False

    def solid_at(p, skip):
        return (0 < p[2] < h and core.contains_point(p[:2])) or in_box(p, skip)

    er, ea = np.radians(elev), np.radians(azim)
    eye = np.array([np.cos(er) * np.cos(ea), np.cos(er) * np.sin(ea), np.sin(er)])

    box_faces = [[] for _ in boxes]  # видимите стени на всяка кутия: (четириъгълник, цвят, контур, дебелина)
    for i, (bx, by, bz, dx, dy, dz, col, ecol) in enumerate(boxes):
        lo, hi = np.array([bx, by, bz]), np.array([bx + dx, by + dy, bz + dz])
        for ax_i in range(3):
            for sign in (-1, 1):
                normal = np.zeros(3)
                normal[ax_i] = sign
                if normal @ eye <= 0:
                    continue
                u, v = [k for k in range(3) if k != ax_i]
                plane = hi[ax_i] if sign > 0 else lo[ax_i]
                # стена, допряна до друга кутия или до бетона, не се вижда
                # проби до самите ръбове: и тясна открита ивица (напр. над бетона) прави стената видима
                covered = True
                for pu in (lo[u] + 0.5, (lo[u] + hi[u]) / 2, hi[u] - 0.5):
                    for pv in (lo[v] + 0.5, (lo[v] + hi[v]) / 2, hi[v] - 0.5):
                        p = np.zeros(3)
                        p[ax_i] = plane + sign * 0.5
                        p[u], p[v] = pu, pv
                        if not solid_at(p, i):
                            covered = False
                if covered:
                    continue
                quad = []
                for cu, cv in ((lo[u], lo[v]), (hi[u], lo[v]), (hi[u], hi[v]), (lo[u], hi[v])):
                    q = np.zeros(3)
                    q[ax_i], q[u], q[v] = plane, cu, cv
                    quad.append(q)
                box_faces[i].append((quad, col, ecol, 0.8 if ecol == COLOR_3D_EDGE else 0.5))

    # Ред на рисуване отзад напред. Кутиите не се пресичат и са успоредни на осите, затова
    # за всяка двойка, която се застъпва на екрана, има ос, по която едната е изцяло зад другата.
    right = np.array([-np.sin(ea), np.cos(ea), 0.0])
    up = np.cross(eye, right)

    def screen_bbox(b):
        bx, by, bz, dx, dy, dz = b[:6]
        pts = np.array([[x, y, z] for x in (bx, bx + dx) for y in (by, by + dy) for z in (bz, bz + dz)])
        u, v = pts @ right, pts @ up
        return u.min(), u.max(), v.min(), v.max()

    def behind(a, b):
        for k in range(3):
            a_lo, a_hi = a[k], a[k] + a[k + 3]
            b_lo, b_hi = b[k], b[k] + b[k + 3]
            if eye[k] > 1e-9 and a_hi <= b_lo + 1e-6:
                return True
            if eye[k] < -1e-9 and a_lo >= b_hi - 1e-6:
                return True
        return False

    shown = [i for i in range(len(boxes)) if box_faces[i]]
    bbs = {i: screen_bbox(boxes[i]) for i in shown}
    after = {i: set() for i in shown}   # i трябва да е преди всички в after[i]
    n_before = {i: 0 for i in shown}
    for ii, i in enumerate(shown):
        for j in shown[ii + 1:]:
            bi, bj = bbs[i], bbs[j]
            if bi[1] <= bj[0] or bj[1] <= bi[0] or bi[3] <= bj[2] or bj[3] <= bi[2]:
                continue
            i_behind, j_behind = behind(boxes[i], boxes[j]), behind(boxes[j], boxes[i])
            if i_behind and j_behind:
                continue  # разделени по две оси в различни посоки - не се закриват
            if i_behind:
                after[i].add(j)
                n_before[j] += 1
            elif j_behind:
                after[j].add(i)
                n_before[i] += 1
    depth = {i: float(np.array(boxes[i][:3]) @ eye + np.array(boxes[i][3:6]) @ eye / 2) for i in shown}
    order, ready = [], sorted([i for i in shown if n_before[i] == 0], key=lambda i: depth[i])
    while ready:
        i = ready.pop(0)
        order.append(i)
        for j in after[i]:
            n_before[j] -= 1
            if n_before[j] == 0:
                ready.append(j)
        ready.sort(key=lambda k: depth[k])
    order += sorted(set(shown) - set(order), key=lambda i: depth[i])  # при цикъл - по дълбочина

    polys = []  # всички начертани четириъгълници - за мащаба

    fig = plt.figure(figsize=(5, 5), dpi=DPI_RESOLUTION)
    ax = fig.add_subplot(111, projection='3d')
    ax.set_position([0, 0, 1, 1])
    ax.computed_zorder = False

    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    plan_span = max(max(xs) - min(xs), max(ys) - min(ys)) + 2 * T

    # Мрежа на земята, избледняваща с отдалечаването
    step = 100
    reach = max(700, int(math.ceil(plan_span / step)) * step + 400)
    segs, seg_cols = [], []
    ticks = np.arange(-reach, reach + step, step)
    pieces = np.arange(-reach, reach + 25, 25)
    for t in ticks:
        for s0, s1 in zip(pieces[:-1], pieces[1:]):
            for p0, p1 in (((cx + t, cy + s0), (cx + t, cy + s1)), ((cx + s0, cy + t), (cx + s1, cy + t))):
                mx, my = (p0[0] + p1[0]) / 2 - cx, (p0[1] + p1[1]) / 2 - cy
                fade = max(0.0, 1 - (np.hypot(mx, my) / reach) ** 2)
                segs.append([(*p0, 0), (*p1, 0)])
                seg_cols.append((*COLOR_3D_GRID, fade))
    grid = Line3DCollection(segs, colors=seg_cols, linewidths=0.5, zorder=1)
    grid.set_clip_on(False)
    ax.add_collection3d(grid)

    for rank, i in enumerate(order):
        quads, cols, eds, ws = zip(*box_faces[i])
        polys += quads
        faces3d = Poly3DCollection(list(quads), facecolors=list(cols), edgecolors=list(eds),
                                   linewidths=list(ws), zorder=3 + rank * 1e-3)
        # при центрирането рамката на осите се измества - без изрязване по нея (иначе краят се отрязва)
        faces3d.set_clip_on(False)
        ax.add_collection3d(faces3d)

    half = max(plan_span, top) / 2
    ax.set_xlim(cx - half, cx + half)
    ax.set_ylim(cy - half, cy + half)
    ax.set_zlim(0.5 * top - half, 0.5 * top + half)
    ax.set_proj_type('persp', focal_length=0.45)
    ax.view_init(elev=elev, azim=azim)
    ax.axis('off')

    # Мащаб и център: елементът да запълва около 88% от кадъра
    pts = np.array([q for quad in polys for q in quad])
    zoom, pos = 1.0, [0, 0, 1, 1]
    for _ in range(3 if len(pts) else 0):  # без панели (напр. дължина 0) - нищо за мащабиране
        ax.set_box_aspect((1, 1, 1), zoom=zoom)
        ax.set_position(pos)
        fig.canvas.draw()
        px, py, _pz = proj3d.proj_transform(pts[:, 0], pts[:, 1], pts[:, 2], ax.get_proj())
        disp = ax.transData.transform(np.column_stack([px, py]))
        W, H = fig.bbox.width, fig.bbox.height
        zoom *= min(0.88 * W / np.ptp(disp[:, 0]), 0.88 * H / np.ptp(disp[:, 1]))
        pos = [pos[0] + (W / 2 - (disp[:, 0].min() + disp[:, 0].max()) / 2) / W,
               pos[1] + (H / 2 - (disp[:, 1].min() + disp[:, 1].max()) / 2) / H, 1, 1]

    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=DPI_RESOLUTION, facecolor='white')
    plt.close(fig)
    buf.seek(0)
    return buf

# ==========================================
# 6. ГЕНЕРИРАНЕ НА ЦЕЛИЯ ДОКУМЕНТ
# ==========================================
def _merged_element_pages(story, head, parts, title_style, subtitle_style, section_style, cell_style, cell_bold_style,
                          corrected):
    """
    Обединен елемент (потребителят, 29.11.2026): един елемент вместо частите му - изглед отгоре и 3D изглед на целия
    елемент (частите на местата им от 3D плана), изгледите отпред на всички страни и общата сметка. Всяка страна -
    своя буква A, B, C ... (само в този PDF; краищата - без букви). parts - елементите на частите (разположенията).
    """
    from floor_plan import group_detail_png, group_side_letters, group_view_pngs   # floor_plan внася този модул
    layouts = [part["layout"] for part in parts]
    sides = group_side_letters(layouts, head["pieces"], head["positions"])
    heights = list(dict.fromkeys(dt_num(panel_height_cm(lay)) for lay in layouts))
    story.append(Paragraph(f"<b>{dt('Чертеж и Спецификация: {name}', name=head['name'])}</b>", title_style))
    story.append(Paragraph(f"{dt('Тип:')} {dt('Обединен елемент')} | "
                           + "; ".join(f"{label} ({_dims_label(lay)})" for label, lay in zip(head["parts"], layouts))
                           + f" | {dt('Височина:')} {' / '.join(heights)} cm | {dt('Брой:')} 1", subtitle_style))
    story.append(Spacer(1, 4))
    # изгледът отгоре - подробно, като в прегледа (потребителят, 30.11.2026): панелите от долния ред с ширините, EX / IN,
    # ригелите, буквите; без вертикализаторите; на цялата ширина, 3D изгледът - под него
    top_buf = io.BytesIO(group_detail_png(layouts, head["pieces"], head["positions"], sides, dpi=200, fig_w=7.5))
    view_3d = group_view_pngs(head["pieces"], head["positions"])[1]
    for heading, buf, box_w, box_h in ((dt("TOP VIEW / ИЗГЛЕД ОТГОРЕ"), top_buf, 545, 400),
                                       (dt("3D VIEW / 3D ИЗГЛЕД"), view_3d, 400, 260)):
        w, h = ImageReader(buf).getSize()
        buf.seek(0)
        k = min(box_w / w, box_h / h)
        view = Table([[Paragraph(heading, section_style)], [RLImage(buf, width=w * k, height=h * k)]], colWidths=[545])
        view.setStyle(TableStyle([('ALIGN', (0, 1), (-1, 1), 'CENTER'),
                                  ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0)]))
        story.append(view)
        story.append(Spacer(1, 6))

    _front_rows(story, group_front_bufs(layouts, sides))
    story.append(Spacer(1, 6))

    story.append(Paragraph(f"<b>{dt('Необходим артикул за елемента')}</b>",
                           ParagraphStyle('GroupHeading', parent=title_style, fontSize=10, leading=12)))
    story.append(Spacer(1, 2))
    data = [[Paragraph(f"<b>{dt('Артикул / Код')}</b>", cell_bold_style),
             Paragraph(f"<b>{dt('Общо за {n} бр.', n=1)}</b>", cell_bold_style)]]
    for code, qty in sorted(head["bom"].items()):
        if code not in corrected:
            data.append([Paragraph(dt_item(code), cell_style), Paragraph(str(qty), cell_style)])
    table = Table(data, colWidths=[260, 110])
    table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#003366')),
                               ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                               ('BOTTOMPADDING', (0, 0), (-1, -1), 3), ('TOPPADDING', (0, 0), (-1, -1), 3),
                               ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CCCCCC'))]))
    story.append(table)


def group_front_bufs(layouts, sides, title=True):
    """
    Изгледите отпред на обединен елемент - страните с буквите на целия елемент (floor_plan.group_side_letters), по 2
    на ред (двойка - само от части с еднаква височина). PDF и прегледът на елементите.
    """
    faces = [(layouts[s["part"]], {**s["face"], "name": s["letter"]}) for s in sides]
    rows, i = [], 0
    while i < len(faces):
        lay, face = faces[i]
        pair = [face]
        if i + 1 < len(faces) and ((faces[i + 1][0]["height_levels"], faces[i + 1][0]["height_cm"]) ==
                                   (lay["height_levels"], lay["height_cm"])):
            pair.append(faces[i + 1][1])
        rows.append(_front_view_buf(lay, pair, title=title and i == 0))
        i += len(pair)
    return rows


def _front_rows(story, front_bufs):
    """Изгледът отпред по редове: всеки ред отива там, където има място (еднакъв мащаб за всички редове)."""
    pt_per_px = 420.0 / (FRONT_FIG_W_IN * DPI_RESOLUTION)
    for row_buf in front_bufs:
        row_w, row_h = ImageReader(row_buf).getSize()
        row_buf.seek(0)
        img_w, img_h = row_w * pt_per_px, row_h * pt_per_px
        if img_h > 680:
            img_w, img_h = img_w * 680 / img_h, 680
        row_table = Table([[RLImage(row_buf, width=img_w, height=img_h)]], colWidths=[480])
        row_table.setStyle(TableStyle([
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 2),
            ('TOPPADDING', (0,0), (-1,-1), 2),
        ]))
        story.append(row_table)


def generate_pdf_drawings(pdf_elements, bom_summary, proj_info, corrected=()):
    """
    corrected - кодовете, коригирани на ръка в таб 3 (потребителят, 26.11.2026): не са в таблицата на елемента,
    бройката им е само в общата сметка (bom_summary - вече с корекциите, без изтритите); чертежите не се пипат.
    """
    has_dejavu = setup_pdf_fonts()
    font_name = 'DejaVuSans' if has_dejavu else 'Helvetica'
    font_bold = 'DejaVuSans-Bold' if has_dejavu else 'Helvetica-Bold'
    
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        rightMargin=25, leftMargin=25, topMargin=25, bottomMargin=25
    )
    
    styles = getSampleStyleSheet()
    
    title_style = ParagraphStyle(
        'PDFTitle', parent=styles['Heading1'],
        fontName=font_bold, fontSize=13, leading=16,
        textColor=colors.HexColor('#003366'), spaceAfter=4
    )
    
    subtitle_style = ParagraphStyle(
        'PDFSubtitle', parent=styles['Normal'],
        fontName=font_name, fontSize=9, leading=12,
        textColor=colors.HexColor('#444444'), spaceAfter=8
    )

    section_style = ParagraphStyle('SectionLabel', parent=styles['Normal'], fontName=font_bold, fontSize=7.5,
                                   leading=10, textColor=colors.HexColor('#5B6B7A'), spaceAfter=4)
    cell_style = ParagraphStyle('CellText', parent=styles['Normal'], fontName=font_name, fontSize=8, leading=10)
    cell_bold_style = ParagraphStyle('CellTextBold', parent=styles['Normal'], fontName=font_bold, fontSize=8, leading=10, textColor=colors.white)

    story = []
    
    # стойността по подразбиране от таб 4 („Няма посочен клиент“) - на езика на документа
    client = proj_info.get('client') or 'Няма посочен клиент'
    if client == 'Няма посочен клиент':
        client = dt(client)
    project = proj_info.get('project') or dt('Обект TEKO')
    
    story.append(Paragraph(f"<b>{dt('КОФРАЖНА СИСТЕМА TEKO / TEKO FORMWORK SYSTEM')}</b>", title_style))
    story.append(Paragraph(f"<b>{dt('Обект:')}</b> {project} | <b>{dt('Клиент:')}</b> {client}", subtitle_style))
    story.append(Spacer(1, 8))

    # --- ОБОБЩЕНА КОЛИЧЕСТВЕНА СМЕТКА (PROJECT BOM) ---
    story.append(Paragraph(f"<b>{dt('Обобщена количествена сметка (Project BOM)')}</b>", title_style))
    story.append(Spacer(1, 4))
    
    table_data = [[
        Paragraph("<b>№</b>", cell_bold_style),
        Paragraph(f"<b>{dt('Артикул / Код')}</b>", cell_bold_style),
        Paragraph(f"<b>{dt('Система')}</b>", cell_bold_style),
        Paragraph(f"<b>{dt('Количество')} ({dt('бр.')})</b>", cell_bold_style)
    ]]
    
    idx = 1
    for code, qty in sorted(bom_summary.items()):
        table_data.append([
            Paragraph(str(idx), cell_style),
            Paragraph(dt_item(code), cell_style),
            Paragraph("TEKO", cell_style),
            Paragraph(str(qty), cell_style)
        ])
        idx += 1

    summary_table = Table(table_data, colWidths=[30, 270, 70, 110])
    summary_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#003366')),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CCCCCC')),
    ]))
    
    story.append(summary_table)
    story.append(PageBreak())

    # --- ИНДИВИДУАЛНИ ЧЕРТЕЖИ И СПЕЦИФИКАЦИИ ---
    skip = 0
    for idx, elem in enumerate(pdf_elements):
        if skip:   # частите на обединен елемент - вече са в него
            skip -= 1
            continue
        head = elem.get('group_head')
        if head:   # обединен елемент - един, вместо частите си (29.11.2026)
            size = head.get('size', 1)
            _merged_element_pages(story, head, pdf_elements[idx:idx + size], title_style, subtitle_style,
                                  section_style, cell_style, cell_bold_style, corrected)
            skip = size - 1
            if idx + size < len(pdf_elements):
                story.append(PageBreak())
            continue
        w_type = str(elem.get('wall_type') or 'Стена')
        e_name = str(elem.get('name', dt('Елемент {i}', i=idx + 1)))
        layout = elem['layout']
        e_count = int(elem.get('count') or 1)

        story.append(Paragraph(f"<b>{dt('Чертеж и Спецификация: {name}', name=e_name)}</b>", title_style))
        story.append(Paragraph(f"{dt('Тип:')} {w_type} | {dt('Размери:')} {_dims_label(layout)} | "
                               f"{dt('Височина:')} {dt_num(panel_height_cm(layout))} cm | "
                               f"{dt('Затворени краища:')} {_closed_label(layout)} | {dt('Брой:')} {e_count}",
                               subtitle_style))
        story.append(Spacer(1, 4))

        top_buf = generate_top_view_buf(layout, e_name)
        front_bufs = generate_front_view_row_bufs(layout, e_name)
        ax_buf = generate_3d_axonometry_buf(layout, e_name)

        # Изглед отгоре вляво и 3D изглед вдясно, на един ред
        top_w, top_h = ImageReader(top_buf).getSize()
        top_buf.seek(0)
        img_w, img_h = 250, 250 * top_h / top_w
        if img_h > 300:
            img_w, img_h = img_w * 300 / img_h, 300
        img_top = RLImage(top_buf, width=img_w, height=img_h)

        ax_w, ax_h = ImageReader(ax_buf).getSize()
        ax_buf.seek(0)
        box = 275
        scale = min(box / ax_w, box / ax_h)
        img_ax = RLImage(ax_buf, width=ax_w * scale, height=ax_h * scale)

        views_table = Table([
            [Paragraph(dt("TOP VIEW / ИЗГЛЕД ОТГОРЕ"), section_style), Paragraph(dt("3D VIEW / 3D ИЗГЛЕД"), section_style)],
            [img_top, img_ax],
        ], colWidths=[260, 285])
        views_table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (0, -1), 'LEFT'),
            ('ALIGN', (1, 1), (1, 1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, 0), 'BOTTOM'),
            ('VALIGN', (0, 1), (-1, 1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(views_table)
        story.append(Spacer(1, 6))

        # Изглед отпред по редове (по 2 страни): всеки ред отива там, където има място,
        # без празно пространство, когато целият изглед не се събира на страницата
        _front_rows(story, front_bufs)
        story.append(Spacer(1, 6))

        story.append(Paragraph(f"<b>{dt('Необходим артикул за елемента')}</b>", ParagraphStyle('SubHeading', parent=title_style, fontSize=10, leading=12)))
        story.append(Spacer(1, 2))

        elem_bom = elem['bom']  # умножена по броя

        elem_table_data = [[
            Paragraph(f"<b>{dt('Артикул / Код')}</b>", cell_bold_style),
            Paragraph(f"<b>{dt('За 1 бр.')}</b>", cell_bold_style),
            Paragraph(f"<b>{dt('Общо за {n} бр.', n=e_count)}</b>", cell_bold_style)
        ]]

        for code, qty in sorted(elem_bom.items()):
            if code in corrected:
                continue
            one = qty / e_count
            elem_table_data.append([
                Paragraph(dt_item(code), cell_style),
                Paragraph(str(int(one) if one == int(one) else round(one, 2)), cell_style),
                Paragraph(str(qty), cell_style)
            ])

        elem_table = Table(elem_table_data, colWidths=[260, 110, 110])
        elem_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#003366')),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CCCCCC')),
        ]))
        
        story.append(elem_table)

        if idx < len(pdf_elements) - 1:
            story.append(PageBreak())

    doc.build(story)
    buffer.seek(0)
    return buffer
