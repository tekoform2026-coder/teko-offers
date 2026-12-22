"""
Ръчна корекция на панелите (раздел 2, потребителят 22.12.2026).

Алгоритъмът (teko_calculator.layout_element) и реденето по склада (stock_layout.py) не се пипат: върху готовото
разположение (по склада, ако е с отметка, иначе по алгоритъма) се сменят панели. Записва се като seg_rows на
страната (както при склада) - чертежите, сметката и аксесоарите следват новото разположение.

Главният начин - замени с готови решения (потребителят, 22.12.2026): {"scope": ключ на елемента или "*" (целият
проект), "h": редът (row_tag), "w": ширината на панела, "new": новите ширини ([] - панелът се маха и сегментът се
реди наново), "places": на колко места (None - навсякъде; при "*" - във всеки елемент)}. Място = панел на страна;
срещу него на отсрещната страна (A1) се сменя огледално, без да се брои.

„Разширено“ - ширините на сегмент: [{"face", "r", "h", "i", "total", "widths"}] - страна, ред (отдолу, от 0),
височината на реда, сегмент, сборът на сегмента и новите ширини (в реда на сегмента, както seg_rows). Огледалното
(A1 = A) се записва изрично. Корекция, която вече не пасва (друго разпределение по височина, друг сбор на сегмента),
не се прилага - връща се в skipped.

Редът: реденето (склад / алгоритъм) -> замените за проекта -> замените за елемента -> ширините по сегменти.
project["panels"] = {"swaps": [...], "edits": {ключ: [...]}} (normalize() чете и стария вид {ключ: [...]}).
"""
import re
from itertools import combinations_with_replacement

from stock_layout import _row_widths, _segment_rows
from teko_calculator import PanelRow, format_panel_code, is_compensator_row

SEPARATORS = re.compile(r"[|+,;/\s]+")


def row_tag(h):
    """Височината на реда като текст за записа - редът панели 15 („15п“) не е компенсатор TC 15."""
    return f"{int(h)}п" if isinstance(h, PanelRow) else str(int(h))


def allowed_widths(h):
    """Ширините на панелите, които ги има за ред h: както алгоритъма; в редове 150 / 120 и TC 5 / 10 / 15."""
    widths = list(_row_widths(h))
    if h >= 120:
        widths += [15, 10, 5]
    return sorted(set(widths), reverse=True)


def display_widths(face, i, widths):
    """Ширините на сегмента в реда на чертежа (обърнатите сегменти - отзад напред)."""
    return list(widths)[::-1] if i in face["flip"] else list(widths)


def widths_text(widths):
    return " | ".join(str(int(w)) for w in widths)


def parse_widths(text):
    """„60 | 60 | 30“ (или с „+“, „,“, интервали) -> [60, 60, 30]; грешно - None."""
    parts = [p for p in SEPARATORS.split(str(text or "").strip()) if p]
    try:
        widths = [float(p.replace(",", ".")) for p in parts]
    except ValueError:
        return None
    if not widths or any(w <= 0 or w != int(w) for w in widths):
        return None
    return [int(w) for w in widths]


def check_widths(widths, h, total):
    """Проблемът с новите ширини за ред h и сбор total - кодът на съобщението и стойностите; без проблем - None."""
    if widths is None:
        return ("bad", {})
    allowed = allowed_widths(h)
    wrong = [w for w in widths if w not in allowed]
    if wrong:
        return ("width", {"w": ", ".join(str(w) for w in wrong), "allowed": ", ".join(str(w) for w in allowed)})
    if sum(widths) != round(total):
        return ("sum", {"s": sum(widths), "total": round(total)})
    if sum(1 for w in widths if format_panel_code(w, h).startswith("TC")) > 1:
        return ("tc", {})
    return None


def editable_rows(layout):
    """
    Местата, които се коригират: [{"face", "r", "h", "i", "seg", "widths"}] - всеки сегмент от всеки ред на всяка
    страна (без компенсатора отгоре - той е една лента по цялата страна); widths - в реда на сегмента.
    """
    levels = layout["height_levels"]
    places = []
    for face in layout["faces"]:
        seg_rows = _segment_rows(face, levels)
        for r, h in enumerate(levels):
            if is_compensator_row(h):
                continue
            for i, seg in enumerate(face["segments"]):
                if seg > 0 and seg_rows[r][i]:
                    places.append({"face": face["name"], "r": r, "h": h, "i": i, "seg": seg,
                                   "widths": list(seg_rows[r][i])})
    return places


def partner_faces(name, names):
    """Отсрещните страни (огледалните): A <-> A1, B <-> B1; при Т-стена A <-> „A1 ляво“ и „A1 дясно“; челата - няма."""
    if name.startswith("Край"):
        return []
    if " " in name:          # „A1 ляво“ / „A1 дясно“
        base = name.split(" ")[0]
        return [base[:-1]] if base.endswith("1") and base[:-1] in names else []
    if name.endswith("1"):
        return [n for n in [name[:-1]] if n in names]
    return [n for n in names if n == name + "1" or n.startswith(name + "1 ")]


def _primary(name):
    """Страната, от която се броят местата (A, B ... и челата); A1, „A1 ляво“ ... следват огледално."""
    return not name.split(" ")[0].endswith("1")


def _partner_segments(layout, name, i):
    """Сегментите срещу сегмент i на страната name: на отсрещната страна, със същата дължина и посока."""
    faces = {f["name"]: f for f in layout["faces"]}
    face = faces[name]
    seg, flipped = face["segments"][i], i in face["flip"]
    return [(other, j) for other in partner_faces(name, list(faces))
            for j, other_seg in enumerate(faces[other]["segments"])
            if round(other_seg, 6) == round(seg, 6) and (j in faces[other]["flip"]) == flipped]


def mirror_edits(layout, edits):
    """
    Огледалното на корекциите: същите ширини на отсрещната страна - в сегмента със същата дължина и посока
    (обърнат / не), на същия ред. Изрично коригираните от потребителя места не се пипат.
    """
    own = {(e["face"], e["r"], e["i"]) for e in edits}
    result = list(edits)
    for e in edits:
        for name, j in _partner_segments(layout, e["face"], e["i"]):
            if (name, e["r"], j) not in own:
                own.add((name, e["r"], j))
                result.append({**e, "face": name, "i": j})
    return result


def _rebuild(layout, by_face):
    """seg_rows на страните -> rows и seg_rows в разположението (компенсаторът отгоре - без промяна)."""
    if not by_face:
        return layout
    levels = layout["height_levels"]
    new_faces = []
    for face in layout["faces"]:
        seg_rows = by_face.get(face["name"])
        if seg_rows is None:
            new_faces.append(face)
            continue
        rows = []
        for r, h in enumerate(levels):
            if is_compensator_row(h):
                rows.append(face["rows"][r])
                continue
            row = []
            for i in range(len(face["segments"])):
                widths = seg_rows[r][i]
                row += widths[::-1] if i in face["flip"] else widths
            rows.append(row)
        new_faces.append(dict(face, rows=rows, seg_rows=seg_rows))
    return dict(layout, faces=new_faces)


def apply_edits(layout, edits):
    """Ширините по сегменти („Разширено“): (ново разположение, неприложените корекции)."""
    if not edits:
        return layout, []
    levels = layout["height_levels"]
    by_face = {}
    skipped = []
    faces = {f["name"]: f for f in layout["faces"]}
    for e in edits:
        face = faces.get(e.get("face"))
        r, i = e.get("r"), e.get("i")
        if (face is None or not isinstance(r, int) or not isinstance(i, int) or r >= len(levels)
                or i >= len(face["segments"]) or row_tag(levels[r]) != e.get("h")):
            skipped.append(e)
            continue
        seg_rows = by_face.setdefault(face["name"], _segment_rows(face, levels))
        if round(sum(seg_rows[r][i])) != round(e.get("total", -1)):
            skipped.append(e)
            continue
        seg_rows[r][i] = [int(w) for w in e["widths"]]
    return _rebuild(layout, by_face), skipped


def swap_options(h, w, limit=8):
    """
    Готовите решения за панел с ширина w в ред h: по-малки панели от реда със същата обща ширина (2-4 бр., без
    компенсатори TC - те са само остатъкът на алгоритъма), от по-малко панели към повече, по-големите първи
    (60 -> 35 + 25, 30 + 30, 20 + 20 + 20 ...).
    """
    options = [x for x in allowed_widths(h) if x < w and not format_panel_code(x, h).startswith("TC")]
    found = []
    for n in range(2, 5):
        for combo in combinations_with_replacement(options, n):
            if sum(combo) == w and check_widths(list(combo), h, w) is None:
                found.append(sorted(combo, reverse=True))
    found.sort(key=lambda c: (len(c), [-x for x in c]))
    return found[:limit]


def resegment(widths, h, removed):
    """
    Сегментът наново без панела removed: същата обща ширина, най-малко панели, по-големите първи; първо без
    компенсатор TC, само ако не стане - с един. None - няма.
    """
    plain = [x for x in allowed_widths(h) if x != removed and not format_panel_code(x, h).startswith("TC")]
    return _fewest(widths, h, plain) or _fewest(widths, h, [x for x in allowed_widths(h) if x != removed])


def _fewest(widths, h, options):
    """Най-малко панели от options със сбора на widths (по-големите първи); None - няма."""
    total = int(round(sum(widths)))
    best = []

    def search(rest, chosen, start):
        if best and len(chosen) >= len(best[0]):
            return
        if rest == 0:
            if check_widths(chosen, h, total) is None and (not best or len(chosen) < len(best[0])):
                best[:] = [list(chosen)]
            return
        for k in range(start, len(options)):
            x = options[k]
            if x > rest:
                continue
            if best and len(chosen) + -(-rest // x) >= len(best[0]):
                return   # дори само с този (най-големия останал) - не е по-добре
            chosen.append(x)
            search(rest - x, chosen, k)
            chosen.pop()

    if options:
        search(total, [], 0)
    return best[0] if best else None


def apply_swap(layout, swap):
    """Замяната в разположението: (ново разположение, на колко места е сменено)."""
    levels = layout["height_levels"]
    faces = {f["name"]: f for f in layout["faces"]}
    w, new, limit = int(swap["w"]), [int(x) for x in swap.get("new") or []], swap.get("places")
    by_face, done = {}, 0

    def rows_of(name):
        return by_face.setdefault(name, _segment_rows(faces[name], levels))

    for face in layout["faces"]:
        name = face["name"]
        for r, h in enumerate(levels):
            if is_compensator_row(h) or row_tag(h) != swap["h"]:
                continue
            for i in range(len(face["segments"])):
                widths = rows_of(name)[r][i]
                if w not in widths or (limit is not None and done >= limit):
                    continue
                opposite = _partner_segments(layout, name, i)
                partners = [(other, j) for other, j in opposite if rows_of(other)[r][j] == widths]
                if not _primary(name) and any(_primary(other) for other, _j in partners):
                    continue   # огледалното на основната страна (A) - вече е сменено оттам
                if new:
                    out = []
                    for x in widths:
                        if x == w and (limit is None or done < limit):
                            out += new
                            done += 1
                        else:
                            out.append(x)
                else:
                    out = resegment(widths, h, w)
                    if out is None:
                        continue
                    done += 1
                rows_of(name)[r][i] = out
                for other, j in partners:
                    rows_of(other)[r][j] = list(out)
    return _rebuild(layout, by_face), done


def count_places(layout, tag, w):
    """На колко места (без огледалните) е панелът с ширина w в ред tag."""
    return apply_swap(layout, {"h": tag, "w": w, "new": [w]})[1]


def panel_choices(layout):
    """Панелите в разположението за замяна: [(tag, h, w, брой места)] - по редове отгоре надолу, от големите."""
    seen = {}
    for p in editable_rows(layout):
        for w in p["widths"]:
            seen.setdefault((row_tag(p["h"]), int(w)), p["h"])
    result = []
    for (tag, w), h in seen.items():
        n = count_places(layout, tag, w)
        if n:
            result.append((tag, h, w, n))
    result.sort(key=lambda x: (-int(x[1]), -x[2]))
    return result


def normalize(panels):
    """project["panels"] като {"swaps": [...], "edits": {ключ: [...]}}; старият вид {ключ: [...]} - edits."""
    panels = dict(panels or {})
    if set(panels) <= {"swaps", "edits"}:
        return {"swaps": list(panels.get("swaps") or []), "edits": dict(panels.get("edits") or {})}
    return {"swaps": [], "edits": panels}


def apply_all(layout, swaps, edits):
    """Замените (в реда им) и ширините по сегменти: (разположение, неприложените ширини, местата на всяка замяна)."""
    done = []
    for swap in swaps:
        layout, n = apply_swap(layout, swap)
        done.append(n)
    layout, skipped = apply_edits(layout, edits)
    return layout, skipped, done
