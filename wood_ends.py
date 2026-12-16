"""
wood_ends.py
„🪵 Без малки панели“ (потребителят, 14.12.2026): вариант на реденето с дървени чела вместо малки панели, които
в склада бързо свършват (`reference/screenshots/teko-stop-end-wall-formwork-*`).

  - Дърво само на свободните краища (затворените) на стените и на колоните - от по-тесните страни. Панелите на
    двете лица продължават отвъд бетона с ширината на дъските, шпилките минават зад дъските.
  - Дъските е до 30 см на край (от 5 см) и се взима само ако маха избягваните панели (списъкът с отметки в таба);
    ширината на дъските - без избягвани панели, после без дъски под 5 см, после най-малко панели, после най-тясно.
  - Редовете легнали (по височина) не се пипат - сметнати са по алгоритъма за новата дължина на страната.
  - Дъските само се рисува - не влиза в сметката, площта е по панелите.
  - Ригели, вертикализатори, ръкохватки, ъгли - по сегашните правила върху новото разположение. Колона - 2
    вертикализатора (правилото за колона), шпилки през бетона - само на фугите между панелите.
  - Шпилките зад дъските - отделен ред: минават през панелите (през отвора в рамката, на ROD_EDGE_CM от края им -
    панелите излизат отвъд дъските с толкова), като на схемата на TEKO (`reference/screenshots/47. Изглед
    шпилкиpng.png`); по една на ниво - първата на 30 см, после през 30 см нагоре, а където е ригел - 10 см под
    него (потребителят, 16.12.2026). Натискът на бетона върху челото (25 kN/m³, най-много 60 kN/m²) - само
    проверка спрямо товара на една шпилка TR 12 (10 kN, оценка - не данни на TEKO), броят не зависи от него.

Алгоритъмът за редене (teko_calculator.py) не се пипа - разположението е layout_element() с удължените страни.
"""
from teko_calculator import count_panels, format_panel_code, is_compensator_row, layout_element
from accessories_calculator import (PROP_CODE, _first_row_height, _row_at_height, calculate_corners,
                                    calculate_handles, calculate_push_pull_props, calculate_tie_rods,
                                    calculate_walers, waler_heights_cm)

# панелите, които дъските заменя (по ширина, в изправените редове 150 / 120); 60-ците не се избягват
AVOID_CHOICES = [f"TK {h}/{w}" for h in (150, 120) for w in (35, 30, 25, 20)]
DEFAULT_AVOID = ["TK 150/20", "TK 120/20"]
WOOD_MIN_CM = 5.0
WOOD_MAX_CM = 30.0
WOOD_STEP_CM = 2.5
ROD_EDGE_CM = 5.0           # шпилката - през отвора в рамката на панела, на 5 см от края му (по схемата на TEKO)
ROD_FIRST_CM = 30.0         # първата шпилка от долу (потребителят, 16.12.2026)
ROD_STEP_CM = 30.0          # после през 30 см нагоре
ROD_WALER_SKIP_CM = 10.0    # шпилка на нивото на ригел - 10 см под него
ROD_LOAD_KN = 10.0          # допустим товар на една шпилка TR 12 зад дъските (оценка)
CONCRETE_KN_M3 = 25.0       # хидростатичен натиск на прясния бетон
PRESSURE_MAX_KN_M2 = 60.0   # границата при бетониране (потребителят, 14.12.2026)
WOOD_ROD_CODE = "Шпилка TR 12 (зад дъските)"
WOOD_NUT_CODE = "Гайка N12 (зад дъските)"
WOOD_TYPES = ("column", "wall", "l_wall", "u_wall", "t_wall")

DEFAULT_SETTINGS = {"avoid": list(DEFAULT_AVOID), "max_cm": WOOD_MAX_CM, "rod_kn": ROD_LOAD_KN,
                    "rods": True, "skip": []}

# краищата на всеки тип: (ключ, индекс в layout["closed"])
_ENDS = {
    "wall": (("1", 0), ("2", 1)),
    "l_wall": (("A", 0), ("B", 1)),
    "u_wall": (("A", 0), ("C", 1)),
    "t_wall": (("1", 0), ("2", 1), ("3", 2)),
}


def end_width(layout, key):
    """Ширината на челото (дебелината на стената на този край) - ширината на дъските напречно."""
    d = layout["dims"]
    t = layout["thickness_cm"]
    typ = layout["type"]
    if typ == "wall":
        return d["t"]
    if typ == "l_wall":
        return d["t1"] if key == "A" else d["t2"]
    if typ == "u_wall":
        return d["t1"] if key == "A" else d.get("t3", t)
    if typ == "t_wall":
        return {"1": d["t1"], "2": d.get("t3", d["t1"]), "3": d["t2"]}[key]
    return t


def _ext(wood):
    """Колко излизат панелите отвъд бетона: дъските + до шпилката в края на панела."""
    return {key: cm + ROD_EDGE_CM for key, cm in wood.items()}


def _build(layout, wood, opened):
    """layout_element() със страните, удължени с дъските и шпилката (wood - {край: см дъски}), и отворените краища."""
    ext = _ext(wood)
    typ = layout["type"]
    d = layout["dims"]
    h = layout["height_cm"]
    closed = list(layout["closed"])
    for key, idx in _ENDS[typ]:
        if key in opened:
            closed[idx] = False
    e = lambda key: ext.get(key, 0)   # noqa: E731
    if typ == "wall":
        return layout_element("wall", h, length_cm=d["length"] + e("1") + e("2"), thickness_cm=d["t"],
                              closed_end_1=closed[0], closed_end_2=closed[1])
    if typ == "l_wall":
        return layout_element("l_wall", h, l1_cm=d["l1"] + e("A"), l2_cm=d["l2"] + e("B"), thickness_cm=d["t"],
                              thickness1_cm=d["t1"], thickness2_cm=d["t2"],
                              closed_end_1=closed[0], closed_end_2=closed[1])
    if typ == "u_wall":
        return layout_element("u_wall", h, l1_cm=d["l1"] + e("A"), l2_cm=d["l2"], l3_cm=d["l3"] + e("C"),
                              thickness_cm=d["t"], thickness1_cm=d["t1"], thickness2_cm=d["t2"],
                              thickness3_cm=d["t3"], closed_end_1=closed[0], closed_end_2=closed[1])
    # t_wall: краят 2 (вляво) мести и реброто с толкова, колкото е дъските
    return layout_element("t_wall", h, l1_cm=d["l1"] + e("1") + e("2"), l2_cm=d["l2"] + e("3"),
                          l3_cm=d["l3"] + e("2"), thickness_cm=d["t"], thickness1_cm=d["t1"],
                          thickness2_cm=d["t2"], thickness3_cm=d.get("t3"),
                          closed_end_1=closed[0], closed_end_2=closed[1], closed_end_3=closed[2])


def avoided_count(layout, avoid):
    """Избягваните панели в изправените редове 150 / 120 (редовете легнали не се броят - не се пипат)."""
    avoid = set(avoid)
    n = 0
    for face in layout["faces"]:
        for h, row in zip(layout["height_levels"], face["rows"]):
            if h in (150, 120) and not is_compensator_row(h):
                n += sum(1 for w in row if format_panel_code(w, h) in avoid)
    return n


def _score(layout, avoid, wood_cm):
    boards = sum(1 for face in layout["faces"] for b in face.get("boards", []) if b)
    return (avoided_count(layout, avoid), boards, sum(count_panels(layout).values()), wood_cm)


def _choices(max_cm):
    top = max(WOOD_MIN_CM, min(WOOD_MAX_CM, float(max_cm or WOOD_MAX_CM)))
    n = int(round((top - WOOD_MIN_CM) / WOOD_STEP_CM))
    return [WOOD_MIN_CM + i * WOOD_STEP_CM for i in range(n + 1)]


def _column(layout, avoid, max_cm):
    a, b = layout["dims"]["a"], layout["dims"]["b"]
    long_side, short_side = max(a, b), min(a, b)
    base = avoided_count(layout, avoid)
    best = None
    for wood in _choices(max_cm):
        try:
            cand = layout_element("wall", layout["height_cm"], length_cm=long_side + 2 * (wood + ROD_EDGE_CM),
                                  thickness_cm=short_side, closed_end_1=False, closed_end_2=False)
        except Exception:   # noqa: BLE001 - неподходяща дължина
            continue
        score = _score(cand, avoid, wood)
        if best is None or score < best[0]:
            best = (score, wood, cand)
    if best is None or best[0][0] >= base:
        return None
    _s, wood, cand = best
    cand["wood"] = {"column": True, "ends": {"1": wood, "2": wood}, "ext": _ext({"1": wood, "2": wood}),
                    "widths": {"1": short_side, "2": short_side}, "orig": layout}
    return cand


def _straight_wall(layout, avoid, max_cm):
    """Права стена - двата края заедно (страната е една): най-малко дъски общо, после по равно на двата края."""
    options = [[None] + _choices(max_cm) if closed else [None] for closed in layout["closed"][:2]]
    base = avoided_count(layout, avoid)
    best = None
    for d1 in options[0]:
        for d2 in options[1]:
            ext = {k: v for k, v in (("1", d1), ("2", d2)) if v is not None}
            if not ext:
                continue
            try:
                cand = _build(layout, ext, set(ext))
            except Exception:   # noqa: BLE001
                continue
            score = _score(cand, avoid, sum(ext.values())) + (abs((d1 or 0) - (d2 or 0)),)
            if best is None or score < best[0]:
                best = (score, ext, cand)
    if best is None or best[0][0] >= base:
        return None
    _s, ext, cand = best
    cand["wood"] = {"column": False, "ends": ext, "ext": _ext(ext), "widths": {k: end_width(layout, k) for k in ext}, "orig": layout}
    return cand


def _walls(layout, avoid, max_cm):
    """L / П / Т-стена: краищата са на различни страни - всеки поотделно, по реда им."""
    if layout["type"] == "wall":
        return _straight_wall(layout, avoid, max_cm)
    ext, opened, current = {}, set(), layout
    for key, idx in _ENDS[layout["type"]]:
        if not layout["closed"][idx]:
            continue   # отворен край - опира в друг елемент, не е свободен
        base = avoided_count(current, avoid)
        if base == 0:
            break
        best = None
        for wood in _choices(max_cm):
            try:
                cand = _build(layout, {**ext, key: wood}, opened | {key})
            except Exception:   # noqa: BLE001
                continue
            score = _score(cand, avoid, wood)
            if best is None or score < best[0]:
                best = (score, wood, cand)
        if best is not None and best[0][0] < base:
            ext[key] = best[1]
            opened.add(key)
            current = best[2]
    if not ext:
        return None
    current["wood"] = {"column": False, "ends": ext, "ext": _ext(ext), "widths": {k: end_width(layout, k) for k in ext},
                       "orig": layout}
    return current


# страните, които завършват на всеки свободен край: {тип: {край: [(страна, "start" / "end")]}} - за шпилките зад
# дъските в изгледа отпред (колоната е подредена като права стена)
_END_FACES = {
    "wall": {"1": [("A", "end"), ("A1", "end")], "2": [("A", "start"), ("A1", "start")]},
    "l_wall": {"A": [("A", "end"), ("A1", "end")], "B": [("B", "end"), ("B1", "end")]},
    "u_wall": {"A": [("A", "end"), ("A1", "end")], "C": [("C", "end"), ("C1", "end")]},
    "t_wall": {"1": [("A", "end"), ("A1 дясно", "end")], "2": [("A", "start"), ("A1 ляво", "start")],
               "3": [("B", "start"), ("B1", "start")]},
}


def _mark_faces(layout):
    """face["wood"] = {"start" / "end": край} - страните, които завършват на края с дъски."""
    for key in layout["wood"]["ends"]:
        for name, edge in _END_FACES[layout["type"]][key]:
            for face in layout["faces"]:
                if face["name"] == name:
                    face.setdefault("wood", {})[edge] = key


def wood_variant(layout, avoid, max_cm=WOOD_MAX_CM, rod_kn=ROD_LOAD_KN):
    """
    Разположението с дъски за елемента (layout - по алгоритъма) или (None, причина).
    Връща (layout с ключ "wood", "") - wood: column, ends {край: см дъски}, widths {край: ширина на челото},
    orig (разположението по алгоритъма), rod_kn (товарът на една шпилка - за проверката на натиска).
    """
    typ = layout["type"]
    if typ not in WOOD_TYPES:
        return None, "няма свободни краища"
    if not avoid:
        return None, "не са избрани панели за избягване"
    if avoided_count(layout, avoid) == 0:
        return None, "без избягвани панели"
    result = _column(layout, avoid, max_cm) if typ == "column" else _walls(layout, avoid, max_cm)
    if result is None:
        return None, ("няма затворен край" if typ != "column" and not any(layout["closed"])
                      else "дъските не махат избягваните панели")
    result["wood"]["rod_kn"] = float(rod_kn or ROD_LOAD_KN)
    _mark_faces(result)
    return result, ""


# ==========================================
# ШПИЛКИ ЗАД ДЪСКИТЕ
# ==========================================
def pressure_kn_m2(depth_m):
    """Натискът на прясния бетон на дълбочина depth_m под горния ръб: 25 kN/m³, най-много 60 kN/m²."""
    return min(CONCRETE_KN_M3 * max(0.0, depth_m), PRESSURE_MAX_KN_M2)


def _band_force(y0, y1, height_m, steps=200):
    """Силата (kN) на 1 m ширина между височините y0 и y1 (m, от долу)."""
    dy = (y1 - y0) / steps
    return sum(pressure_kn_m2(height_m - (y0 + (i + 0.5) * dy)) for i in range(steps)) * dy


def rod_levels_cm(height_cm, walers=()):
    """
    Височините на шпилките зад дъските: 30, 60, 90 ... см под горния ръб; на нивото на ригел (до 10 см от него) -
    10 см под ригела; по-нисък елемент - средата.
    """
    h = float(height_cm or 0)
    levels, y = [], ROD_FIRST_CM
    while y < h:
        clash = [w for w in walers if abs(y - w) < ROD_WALER_SKIP_CM]
        levels.append(min(clash) - ROD_WALER_SKIP_CM if clash else y)
        y += ROD_STEP_CM
    return levels or [h / 2.0]


def end_rods(layout, width_cm, rod_kn=None):
    """
    Шпилките зад дъските на един край, отдолу нагоре: [(височина cm, сила kN, брой)] - по една на ниво
    (rod_levels_cm). Силата - лентата до средата между съседните нива; само за проверка спрямо товара на шпилката.
    """
    h = float(layout["height_cm"])
    levels = rod_levels_cm(h, waler_heights_cm(h, 120 if _first_row_height(layout) == 120 else 150))
    bounds = [0.0] + [(a + b) / 2 for a, b in zip(levels, levels[1:])] + [h]
    return [(y, width_cm / 100.0 * _band_force(y0 / 100.0, y1 / 100.0, h / 100.0), 1)
            for y, y0, y1 in zip(levels, bounds, bounds[1:])]


def wood_rods(layout, rod_kn=None):
    """Всички шпилки зад дъските на елемента (за 1 бр.)."""
    wood = layout.get("wood") or {}
    return sum(n for key in wood.get("ends", {}) for _y, _f, n in end_rods(layout, wood["widths"][key], rod_kn))


def wood_accessories(layout, rod_kn=None):
    """Аксесоарите на разположението с дъски (за 1 бр.): сегашните правила + шпилките зад дъските (отделен ред)."""
    wood = layout["wood"]
    bom = {}

    def add(items):
        for code, qty in items.items():
            if qty:
                bom[code] = bom.get(code, 0) + qty

    add(calculate_walers(layout)["bom"])
    add(calculate_handles(layout)["bom"])
    add(calculate_corners(layout))
    if wood["column"]:
        add({PROP_CODE: 2})   # колона - 2 вертикализатора (правилото за колона)
        # през бетона - само на фугите между панелите на страната (при един панел - няма)
        levels = layout["height_levels"]
        face = layout["faces"][0]
        first = 120 if _first_row_height(layout) == 120 else 150
        rods = sum(max(0, len(face["rows"][_row_at_height(levels, y)]) - 1)
                   for y in waler_heights_cm(layout["height_cm"], first))
        add({"Шпилка TR 12": rods, "Гайка N12": 2 * rods})
    else:
        add(calculate_push_pull_props(layout)["bom"])
        first = "120x60_standing" if _first_row_height(layout) == 120 else "150x60_standing"
        add(calculate_tie_rods(layout["type"], 0, 0, layout["height_cm"], first_row_panel_type=first,
                               layout=layout)["bom"])
    rods = wood_rods(layout, rod_kn)
    add({WOOD_ROD_CODE: rods, WOOD_NUT_CODE: 2 * rods})
    return bom


def panel_area_m2(layout):
    """Кофражната площ по панелите (както в таб 2) - без ъглите и без дъските."""
    return sum(sum(widths) * h for face in layout["faces"]
               for h, widths in zip(layout["height_levels"], face["rows"])) / 10000.0
