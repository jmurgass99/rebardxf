"""
beam_section.py — RC beam cross-section and elevation DXF detail.
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from .bar_layout import bars_label, row_diameters
from .core import DXFDocument, Layer


@dataclass
class BeamDetail:
    """
    RC beam detail: cross-section + simplified elevation with stirrup spacing.
    """
    b: float
    h: float
    cover: float = 30.0
    bars_top: list[tuple[float, int]] = field(default_factory=lambda: [(20.0, 2)])
    bars_bot: list[tuple[float, int]] = field(default_factory=lambda: [(20.0, 3)])
    db_stirrup: float = 8.0
    s_critical: float = 100.0    # mm
    s_central: float  = 200.0    # mm
    span: float = 5000.0          # mm (for elevation)
    lc_critical: float = 500.0    # mm (critical zone length at each end)
    label: str = "V-1"
    fc: float = 28.0
    Fy: float = 420.0

    def as_top(self) -> float:
        return sum(math.pi * db**2 / 4 * n for db, n in self.bars_top)

    def as_bot(self) -> float:
        return sum(math.pi * db**2 / 4 * n for db, n in self.bars_bot)

    def _bar_x_positions(self, n: int, db_ref: float | None = None) -> list[float]:
        """Evenly spaced x positions for n bars in the section width."""
        if db_ref is None:
            db_ref = max(db for db, _ in self.bars_bot)
        d = self.cover + self.db_stirrup + db_ref / 2
        usable = self.b - 2 * d
        if n == 1:
            return [self.b / 2]
        return [d + i * usable / (n - 1) for i in range(n)]

    def _draw_row(self, doc: DXFDocument, x0: float, n: int, db_ref: float,
                  bars: list[tuple[float, int]], y_of) -> None:
        """Una capa: las barras mayores fuera y cada una apoyada en el cerco."""
        edge = self.cover + self.db_stirrup
        for i, (x, db) in enumerate(zip(self._bar_x_positions(n, db_ref=db_ref),
                                        row_diameters(bars))):
            if n > 1 and i == 0:
                x = edge + db / 2
            elif n > 1 and i == n - 1:
                x = self.b - edge - db / 2
            doc.draw_rebar_circle(x0 + x, y_of(db), db, layer=Layer.REBAR)

    def draw_section(self, output_path: str | None = None,
                     x_offset: float = 0.0,
                     y_offset: float = 0.0) -> DXFDocument:
        """Generate cross-section DXF."""
        if output_path is None:
            output_path = f"{self.label}_section.dxf"

        doc = DXFDocument(output_path)
        x0, y0 = x_offset, y_offset

        # Section outline
        doc.rectangle(x0, y0, self.b, self.h, layer=Layer.CONCRETE, lineweight=0.50)
        doc.hatch_concrete([
            (x0, y0), (x0 + self.b, y0),
            (x0 + self.b, y0 + self.h), (x0, y0 + self.h)
        ])

        # Stirrup
        doc.draw_stirrup(x0, y0, self.b, self.h, self.cover, self.db_stirrup)

        # Top bars
        d_top = self.cover + self.db_stirrup
        n_top = sum(n for _, n in self.bars_top)
        db_t  = max(db for db, _ in self.bars_top)
        self._draw_row(doc, x0, n_top, db_t, self.bars_top,
                       lambda db: y0 + self.h - d_top - db / 2)

        # Bottom bars
        n_bot = sum(n for _, n in self.bars_bot)
        db_b  = max(db for db, _ in self.bars_bot)
        self._draw_row(doc, x0, n_bot, db_b, self.bars_bot,
                       lambda db: y0 + self.cover + self.db_stirrup + db / 2)

        # Label
        doc.text((x0 + self.b / 2 - 20, y0 - 12), self.label, height=5)
        doc.text((x0, y0 - 20),
                 f"As,top={self.as_top():.0f} mm²  As,bot={self.as_bot():.0f} mm²",
                 height=3.5)
        doc.text((x0, y0 - 27),
                 f"Sup {bars_label(self.bars_top)}  Inf {bars_label(self.bars_bot)}",
                 height=3.5)
        doc.text((x0, y0 - 34),
                 f"Cercos Ø{self.db_stirrup:g} c/{self.s_critical:g} en {self.lc_critical:g} mm "
                 f"de cada extremo, c/{self.s_central:g} en el resto",
                 height=3.5)

        doc.save()
        return doc

    def summary(self) -> dict:
        return {
            "label": self.label,
            "b_mm": self.b,
            "h_mm": self.h,
            "cover_mm": self.cover,
            "bars_top": self.bars_top,
            "bars_bot": self.bars_bot,
            "As_top_mm2": round(self.as_top(), 1),
            "As_bot_mm2": round(self.as_bot(), 1),
            "s_critical_mm": self.s_critical,
            "s_central_mm": self.s_central,
            "fc_MPa": self.fc,
            "Fy_MPa": self.Fy,
        }
