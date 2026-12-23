"""Reparto de barras en una seccion rectangular.

Unica fuente para `ColumnDetail`, el despiece y el cuadro de pilares: cuando cada
uno repartia por su cuenta, el mismo 8Ø20 salia con 4 barras en las caras
laterales en un plano y en las caras superior e inferior en el otro.
"""
from __future__ import annotations

from collections.abc import Sequence


def intermediate_bars_per_face(total: int, w: float, h: float) -> tuple[int, int]:
    """Barras intermedias (sin esquinas) en cada cara horizontal y vertical.

    Elige el reparto con menor separacion maxima entre barras contiguas. En un
    pilar cuadrado con 4k barras eso da caras iguales; si no se puede (6, 10...),
    el par sobrante va a las caras verticales.
    """
    pairs = max(0, (total - 4) // 2)
    n_w = min(range(pairs + 1), key=lambda i: (
        round(max(w / (i + 1), h / (pairs - i + 1)), 9), i))
    return n_w, pairs - n_w


def _expand(bars: Sequence[tuple[float, int]]) -> list[float]:
    return sorted((db for db, n in bars for _ in range(n)), reverse=True)


def perimeter_bars(b: float, h: float, edge: float,
                   bars: Sequence[tuple[float, int]]) -> list[tuple[float, float, float]]:
    """Barras (x, y, Ø) en el perimetro; `edge` = recubrimiento + cerco.

    Las mayores ocupan las esquinas y las demas se colocan por parejas opuestas.
    Cada barra apoya en el cerco segun su propio diametro. Un total impar repite
    la ultima posicion: no hay reparto simetrico.
    """
    dbs = _expand(bars)
    if not dbs:
        return []
    ref = edge + dbs[0] / 2
    w, v = b - 2 * ref, h - 2 * ref
    n_w, n_h = intermediate_bars_per_face(len(dbs), w, v)

    # (lado x, lado y, x, y): lado -1/+1 = apoyada en esa cara, 0 = intermedia
    slots = [(-1, -1, 0.0, 0.0), (1, 1, 0.0, 0.0), (1, -1, 0.0, 0.0), (-1, 1, 0.0, 0.0)]
    for i in range(1, n_w + 1):
        x = ref + i * w / (n_w + 1)
        slots += [(0, -1, x, 0.0), (0, 1, b - x, 0.0)]
    for i in range(1, n_h + 1):
        y = ref + i * v / (n_h + 1)
        slots += [(1, 0, 0.0, y), (-1, 0, 0.0, h - y)]
    while len(slots) < len(dbs):
        slots.append(slots[-1])

    out = []
    for db, (sx, sy, x, y) in zip(dbs, slots):
        o = edge + db / 2
        out.append((x if sx == 0 else (o if sx < 0 else b - o),
                    y if sy == 0 else (o if sy < 0 else h - o), db))
    return out


def row_diameters(bars: Sequence[tuple[float, int]]) -> list[float]:
    """Diametros de una capa de izquierda a derecha, con los mayores fuera."""
    dbs = _expand(bars)
    row = [0.0] * len(dbs)
    lo, hi = 0, len(dbs) - 1
    for k, db in enumerate(dbs):
        if k % 2 == 0:
            row[lo] = db
            lo += 1
        else:
            row[hi] = db
            hi -= 1
    return row


def bars_label(bars: Sequence[tuple[float, int]]) -> str:
    """Rotulo «4Ø25+4Ø16», de mayor a menor diametro."""
    groups: dict[float, int] = {}
    for db in _expand(bars):
        groups[db] = groups.get(db, 0) + 1
    return "+".join(f"{n}Ø{db:g}" for db, n in groups.items())
