"""
Тактово редене (потребителят, 01.12.2026, `reference/screenshots/AI оптимизация.docx`): елементите на проекта се
разпределят в N такта, приблизително еднакви по кофражна площ (m², в допуска - напр. ±10 % от средното);
панелите и аксесоарите се прехвърлят изцяло между тактовете, елементите са независими. Нужното количество от всеки
артикул е най-голямото в един такт; разпределението е с най-малко артикули общо (сборът от тези количества).

Реденето и сметките на елементите не се пипат - тук се събират готовите сметки за 1 бр. Обединен елемент е една
единица (не се дели), всеки брой от ред с повече бройки - отделна.
"""
import random
import re
import time

import numpy as np

TIME_LIMIT_S = 2.0   # търсенето - до толкова секунди (на всеки рестарт - по равно)
RESTARTS = 6


def panel_area_m2(code):
    """Площта на един панел или компенсатор TC по кода („TK 150/60“ -> 0,9 m²); ъглите и аксесоарите - 0."""
    m = re.match(r"T[KC] (\d+)/(\d+)", str(code))
    return int(m.group(1)) * int(m.group(2)) / 10000.0 if m else 0.0


class _Problem:
    """Единиците, групирани по еднакви (площ и сметка) - местят се бройки от вид, не отделни единици."""

    def __init__(self, units, n, tol, pins):
        self.n = n
        self.codes = sorted({code for u in units for code in u["bom"]})
        col = {code: i for i, code in enumerate(self.codes)}
        self.fixed_qty = np.zeros((n, len(self.codes)))
        self.fixed_area = np.zeros(n)
        kinds = {}
        self.kind_units = []
        for i, u in enumerate(units):
            vec = np.zeros(len(self.codes))
            for code, qty in u["bom"].items():
                vec[col[code]] = qty
            pin = pins.get(u["id"])
            if pin is not None and 1 <= pin <= n:
                self.fixed_qty[pin - 1] += vec
                self.fixed_area[pin - 1] += u["area"]
                continue
            key = (round(u["area"], 4), tuple(vec))
            if key not in kinds:
                kinds[key] = len(self.kind_units)
                self.kind_units.append([])
            self.kind_units[kinds[key]].append(i)
        self.kind_vec = np.array([list(k[1]) for k in kinds], dtype=float).reshape(len(kinds), len(self.codes))
        self.kind_area = np.array([k[0] for k in kinds], dtype=float)
        total = sum(u["area"] for u in units)
        avg = total / n
        self.lo, self.hi = avg * (1 - tol), avg * (1 + tol)

    def cost(self, qty, area):
        """(отклонение извън допуска в m², брой артикули) - първо допускът, после артикулите."""
        viol = float(np.maximum(area - self.hi, 0).sum() + np.maximum(self.lo - area, 0).sum())
        return round(viol, 6), float(qty.max(axis=0).sum()) if len(self.codes) else 0.0

    def greedy(self, order):
        """Начално разпределение: всяка бройка - в такта с най-малко нови артикули, който остава под горната граница."""
        counts = np.zeros((len(self.kind_units), self.n), dtype=int)
        qty, area = self.fixed_qty.copy(), self.fixed_area.copy()
        for k in order:
            for _ in self.kind_units[k]:
                best = None
                for t in range(self.n):
                    fits = area[t] + self.kind_area[k] <= self.hi + 1e-9
                    qty[t] += self.kind_vec[k]
                    score = (not fits, float(qty.max(axis=0).sum()), area[t])
                    qty[t] -= self.kind_vec[k]
                    if best is None or score < best[0]:
                        best = (score, t)
                t = best[1]
                counts[k, t] += 1
                qty[t] += self.kind_vec[k]
                area[t] += self.kind_area[k]
        return counts, qty, area

    def improve(self, counts, qty, area, deadline):
        """Местене на една бройка и размяна на две от различен вид, докато има подобрение."""
        cost = self.cost(qty, area)
        kinds, n = range(len(self.kind_units)), range(self.n)
        improved = True
        while improved and time.time() < deadline:
            improved = False
            for k in kinds:
                for a in n:
                    if counts[k, a] == 0:
                        continue
                    for b in n:
                        if a == b:
                            continue
                        qty[a] -= self.kind_vec[k]; qty[b] += self.kind_vec[k]
                        area[a] -= self.kind_area[k]; area[b] += self.kind_area[k]
                        new = self.cost(qty, area)
                        if new < cost:
                            counts[k, a] -= 1; counts[k, b] += 1
                            cost, improved = new, True
                            break
                        qty[a] += self.kind_vec[k]; qty[b] -= self.kind_vec[k]
                        area[a] += self.kind_area[k]; area[b] -= self.kind_area[k]
            if improved:
                continue
            for k in kinds:
                for j in kinds:
                    if j <= k:
                        continue
                    for a in n:
                        if counts[k, a] == 0:
                            continue
                        for b in n:
                            if a == b or counts[j, b] == 0:
                                continue
                            move = self.kind_vec[k] - self.kind_vec[j]
                            darea = self.kind_area[k] - self.kind_area[j]
                            qty[a] -= move; qty[b] += move
                            area[a] -= darea; area[b] += darea
                            new = self.cost(qty, area)
                            if new < cost:
                                counts[k, a] -= 1; counts[k, b] += 1
                                counts[j, b] -= 1; counts[j, a] += 1
                                cost, improved = new, True
                                break
                            qty[a] += move; qty[b] -= move
                            area[a] += darea; area[b] -= darea
                        if improved or time.time() > deadline:
                            break
                    if improved or time.time() > deadline:
                        break
                if improved or time.time() > deadline:
                    break
        return counts, cost


def optimize(units, n, tol=0.10, pins=None, seed=0, time_limit=TIME_LIMIT_S):
    """
    units: [{"id", "area" (m² за 1 бр.), "bom" ({код: брой за 1 бр.})}]; n - броят тактове; tol - допускът по площ
    (0,10 = ±10 % от средното); pins: {id: такт (1 ... n)} - закрепените (премести на ръка / от AI).
    Връща {id: такт (1 ... n)}. Без случайност между две извиквания (seed).
    """
    n = max(1, int(n))
    pins = {k: int(v) for k, v in (pins or {}).items()}
    if not units:
        return {}
    problem = _Problem(units, n, tol, pins)
    rng = random.Random(seed)
    deadline_all = time.time() + time_limit
    best = None
    base = sorted(range(len(problem.kind_units)), key=lambda k: -problem.kind_area[k] * len(problem.kind_units[k]))
    for attempt in range(RESTARTS):
        order = list(base)
        if attempt:
            rng.shuffle(order)
        counts, qty, area = problem.greedy(order)
        left = max(deadline_all - time.time(), 0) / (RESTARTS - attempt)
        counts, cost = problem.improve(counts, qty, area, time.time() + left)
        if best is None or cost < best[1]:
            best = (counts.copy(), cost)
    counts = best[0]
    result = {u["id"]: pins[u["id"]] for u in units if 1 <= pins.get(u["id"], 0) <= n}
    for k, members in enumerate(problem.kind_units):
        it = iter(members)
        for t in range(n):
            for _ in range(counts[k, t]):
                result[units[next(it)]["id"]] = t + 1
    return result


def summary(units, assign, n):
    """
    По тактовете: [{"takt", "units", "area", "bom"}], нужното {код: най-много в един такт} и наведнъж {код: сбор}.
    """
    takts = [{"takt": t + 1, "units": [], "area": 0.0, "bom": {}} for t in range(n)]
    at_once = {}
    for u in units:
        t = assign.get(u["id"])
        for code, qty in u["bom"].items():
            at_once[code] = at_once.get(code, 0) + qty
        if t is None or not 1 <= t <= n:
            continue
        takt = takts[t - 1]
        takt["units"].append(u)
        takt["area"] += u["area"]
        for code, qty in u["bom"].items():
            takt["bom"][code] = takt["bom"].get(code, 0) + qty
    need = {code: max(tk["bom"].get(code, 0) for tk in takts) for code in at_once}
    return takts, {c: q for c, q in need.items() if q}, at_once
