"""
foundation_plan.py — Isolated footing plan DXF detail.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import math
from .core import DXFDocument, Layer
from rebardxf._common.audit_status import CalculationStatus
from .footing_check import FootingCheck, check_footing, summarize


@dataclass
class FootingData:
    """Single footing data for plan drawing.

    Parameters
    ----------
    label : str
        Footing label (e.g. 'Z-1').
    x, y : float
        Footing center coordinates in plan [mm].
    B, L, d : float
        Footing width (X), length (Y), and total depth [mm].
    As_x : float | None
        Required steel per unit width of the bars parallel to X, spread along L [mm²/m]. None -> NO_CALCULADO.
    As_y : float | None
        Required steel per unit width of the bars parallel to Y, spread along B [mm²/m]. None -> NO_CALCULADO.
    db : float | None
        Bar diameter [mm]. None -> As reported but diameter undefined.
    fc : float | None
        Concrete compressive strength [MPa].
    Fy : float | None
        Steel yield strength [MPa].
    status : CalculationStatus
        Status of reinforcement calculation.
    design_code : str
        Standard for spacing limits: 'ACI318-19' (default) or 'EC2'.
    cover_mm : float
        Clear concrete cover [mm]. Default 75.0 mm per ACI 318-19 Table 20.5.1.3.1
        (cast against and permanently exposed to earth).
    d_agg_mm : float | None
        Nominal maximum aggregate size [mm]. None -> limitation declared,
        s_min uses bar-only clearance.
    s_max_override_mm : float | None
        Manual override for maximum bar spacing [mm].
    s_min_override_mm : float | None
        Manual override for minimum bar spacing [mm].
    s_commercial_step_mm : float
        Commercial spacing rounding step [mm]. Default 25.0 mm.
    notes : str
        Diagnostic notes or reasons for revision.
    N_u_kN : float | None
        Factored column axial load, without footing self-weight [kN]. None -> NO_CALCULADO.
    M_u_kNm : float | None
        Largest factored column moment [kN·m]. It must be declared: 0 for a centred load;
        any other value -> REQUIERE_REVISION, since eccentricity is not implemented.
    col_x_mm, col_y_mm : float | None
        Column size along X and Y [mm]. None -> NO_CALCULADO (the plan's drawing
        default is not used for the checks).
    """
    label: str
    x: float
    y: float
    B: float
    L: float
    d: float
    As_x: float | None = None
    As_y: float | None = None
    db: float | None = None
    fc: float | None = None
    Fy: float | None = None
    #: SIN default favorable a proposito. Tenerlo en `CALCULADO_CUMPLE` era la
    #: misma "omision = cumplimiento" que la Proof Obligation prohibe, escrita
    #: como default de dataclass: `FootingData` no se construye en produccion --es
    #: API PUBLICA de dibujo-- asi que cualquier consumidor que la instanciara con
    #: su armado obtenia un veredicto favorable sin haber auditado nada. Un objeto
    #: de dibujo describe QUE se dibuja; no acredita que el calculo se hiciera.
    #: `draw_foundation_plan` declara el estado explicitamente tras comprobar.
    status: CalculationStatus = CalculationStatus.NO_CALCULADO
    design_code: str = "ACI318-19"
    cover_mm: float = 75.0
    d_agg_mm: float | None = None
    s_max_override_mm: float | None = None
    s_min_override_mm: float | None = None
    s_commercial_step_mm: float = 25.0
    snap_to_commercial_step: bool = False
    notes: str = ""
    N_u_kN: float | None = None
    M_u_kNm: float | None = None
    col_x_mm: float | None = None
    col_y_mm: float | None = None

    def __post_init__(self) -> None:
        if self.As_x is None or self.As_y is None:
            self.status = CalculationStatus.NO_CALCULADO
            self.notes = "NO CALCULADO — ARMADO NO DEFINIDO"
        elif self.db is None:
            self.status = CalculationStatus.REQUIERE_REVISION
            self.notes = f"As={self.As_x:.0f}/{self.As_y:.0f} mm2/m — Ø NO DEFINIDO"


def minimum_steel_mm2_m(depth_mm: float, db_mm: float, cover_mm: float,
                        design_code: str = "ACI318-19",
                        fc_MPa: float | None = None,
                        Fy_MPa: float | None = None) -> float | None:
    """Armadura minima de flexion [mm²/m], o None si faltan materiales.

    ACI 318-19 §8.6.1.1: 0,0018·Ag, sea cual sea fy (sin el caso de punzonamiento
    de §8.6.1.2). EN 1992-1-1 §9.2.1.1(1): max(0,26·fctm/fyk; 0,0013)·b·d, con
    fctm = 0,30·fck^(2/3), valido hasta C50.
    """
    if design_code != "EC2":
        return 0.0018 * depth_mm * 1000.0
    if not fc_MPa or not Fy_MPa or fc_MPa > 50.0:
        return None
    fctm = 0.30 * fc_MPa ** (2.0 / 3.0)
    d = depth_mm - cover_mm - db_mm / 2.0
    return max(0.26 * fctm / Fy_MPa, 0.0013) * d * 1000.0


def layout_rebar_direction(
    dim_mm: float,
    depth_mm: float,
    As_mm2_m: float,
    db_mm: float,
    cover_mm: float,
    design_code: str = "ACI318-19",
    d_agg_mm: float | None = None,
    s_max_override_mm: float | None = None,
    s_min_override_mm: float | None = None,
    s_commercial_step_mm: float = 25.0,
    snap_to_commercial_step: bool = False,
    fc_MPa: float | None = None,
    Fy_MPa: float | None = None,
) -> tuple[CalculationStatus, int, float, float, str]:
    """Calcula el despiece coordinado para una dirección de zapata.

    `dim_mm` es el ancho en que se reparten las barras, no su longitud.
    CALCULADO_CUMPLE cubre aqui separaciones y armadura minima; la resistencia la
    comprueba `evaluate_footing`.

    Retorna: (status, n_bars, s_dibujada_mm, s_rotulo_mm, reason)
    """
    if As_mm2_m <= 0 or db_mm <= 0:
        return CalculationStatus.NO_CALCULADO, 0, 0.0, 0.0, "Área o diámetro nulo"

    Ab = math.pi * (db_mm ** 2) / 4.0
    s_req = (Ab / As_mm2_m) * 1000.0

    # 1. Separación máxima (Decisión 1)
    if s_max_override_mm is not None:
        s_max = float(s_max_override_mm)
    elif design_code == "EC2":
        # EN 1992-1-1:2004 §9.3.1.1(3)
        s_max = min(3.0 * depth_mm, 400.0)
    else:
        # ACI 318-19 §13.3.2.1 / §7.7.2.3 / §8.7.2.2
        s_max = min(3.0 * depth_mm, 450.0)

    # 2. Separación mínima (Decisión 2)
    if s_min_override_mm is not None:
        s_min = float(s_min_override_mm)
    elif design_code == "EC2":
        # EN 1992-1-1:2004 §8.2: paso libre >= max(db, 20 mm, dg + 5 mm)
        clear_min = max(db_mm, 20.0)
        if d_agg_mm is not None:
            clear_min = max(clear_min, d_agg_mm + 5.0)
        s_min = db_mm + clear_min
    else:
        # ACI 318-19 §25.2.1: paso libre >= max(db, 25 mm, 4/3 d_agg)
        clear_min = max(db_mm, 25.0)
        if d_agg_mm is not None:
            clear_min = max(clear_min, (4.0 / 3.0) * d_agg_mm)
        s_min = db_mm + clear_min

    # Detección de imposibilidad (La trampa: no clampar con min/max)
    if s_req > s_max:
        return (
            CalculationStatus.REQUIERE_REVISION,
            0,
            s_req,
            s_max,
            f"s_req ({s_req:.0f}mm) > s_max ({s_max:.0f}mm) — aumentar db",
        )
    if s_req < s_min:
        return (
            CalculationStatus.REQUIERE_REVISION,
            0,
            s_req,
            s_min,
            f"s_req ({s_req:.0f}mm) < s_min ({s_min:.0f}mm) — congestión de armadura",
        )

    w_eff = dim_mm - 2.0 * cover_mm
    if w_eff <= 0:
        return (
            CalculationStatus.REQUIERE_REVISION,
            0,
            0.0,
            0.0,
            f"ancho útil <= 0 ({dim_mm}mm <= 2*{cover_mm}mm)",
        )

    # Número de espacios para que s_actual <= s_req (o al múltiplo comercial inferior si se activa)
    s_target = (
        math.floor(s_req / s_commercial_step_mm) * s_commercial_step_mm
        if (snap_to_commercial_step and s_commercial_step_mm > 0)
        else s_req
    )
    if s_target <= 0:
        s_target = s_req
    n_spaces = max(1, math.ceil(w_eff / s_target))
    n_bars = n_spaces + 1
    s_dib = w_eff / n_spaces
    s_rot = (
        float(math.floor(s_dib / s_commercial_step_mm) * s_commercial_step_mm)
        if (snap_to_commercial_step and s_commercial_step_mm > 0)
        else round(s_dib)
    )

    if s_dib < s_min:
        return (
            CalculationStatus.REQUIERE_REVISION,
            0,
            s_dib,
            s_min,
            f"s_dibujada ({s_dib:.0f}mm) < s_min ({s_min:.0f}mm)",
        )

    # 3. Armadura minima, con el acero realmente dispuesto en el ancho total
    As_min = minimum_steel_mm2_m(depth_mm, db_mm, cover_mm, design_code, fc_MPa, Fy_MPa)
    if As_min is None:
        return (CalculationStatus.REQUIERE_REVISION, 0, s_dib, 0.0,
                "As,min EC2 sin comprobar: hace falta fck (<= 50 MPa) y fyk")
    As_disp = n_bars * Ab / dim_mm * 1000.0
    if As_disp < As_min:
        return (CalculationStatus.REQUIERE_REVISION, 0, s_dib, 0.0,
                f"As dispuesta ({As_disp:.0f}mm2/m) < As,min ({As_min:.0f}mm2/m)")

    return CalculationStatus.CALCULADO_CUMPLE, n_bars, s_dib, float(s_rot), ""


@dataclass
class FootingEvaluation:
    """Resultado de una zapata: despiece (si cabe) y comprobaciones resistentes."""
    status: CalculationStatus
    notes: str
    #: (n_barras, separacion_dibujada, separacion_rotulo) por direccion, o None
    layout_x: tuple[int, float, float] | None = None
    layout_y: tuple[int, float, float] | None = None
    checks: list[FootingCheck] = field(default_factory=list)


def evaluate_footing(f: FootingData) -> FootingEvaluation:
    """Despiece y comprobacion resistente. CUMPLE exige ambos; sin carga no hay CUMPLE."""
    CS = CalculationStatus
    # Decide el dato, no f.status: el estado nace siempre en NO_CALCULADO.
    if f.As_x is None or f.As_y is None:
        return FootingEvaluation(CS.NO_CALCULADO, "NO CALCULADO — ARMADO NO DEFINIDO")
    if f.db is None:
        return FootingEvaluation(
            CS.REQUIERE_REVISION, f"As={f.As_x:.0f}/{f.As_y:.0f} mm2/m — Ø NO DEFINIDO")

    res = [layout_rebar_direction(
        dim, f.d, As, f.db, f.cover_mm, f.design_code,
        f.d_agg_mm, f.s_max_override_mm, f.s_min_override_mm,
        f.s_commercial_step_mm, f.snap_to_commercial_step, f.fc, f.Fy,
    ) for dim, As in ((f.L, f.As_x), (f.B, f.As_y))]
    bad = [r for r in res if r[0] != CS.CALCULADO_CUMPLE]
    if bad:
        st = (CS.REQUIERE_REVISION if any(r[0] == CS.REQUIERE_REVISION for r in bad)
              else CS.NO_CALCULADO)
        return FootingEvaluation(st, "; ".join(r[4] for r in bad))

    ev = FootingEvaluation(CS.NO_CALCULADO, "", res[0][1:4], res[1][1:4])
    missing = [name for name, v in (
        ("N_u_kN", f.N_u_kN), ("M_u_kNm", f.M_u_kNm), ("col_x_mm", f.col_x_mm),
        ("col_y_mm", f.col_y_mm), ("fc", f.fc), ("Fy", f.Fy)) if v is None]
    if missing:
        ev.notes = "Resistencia sin comprobar: falta " + ", ".join(missing)
        return ev
    if f.M_u_kNm != 0:
        ev.status = CS.REQUIERE_REVISION
        ev.notes = "Resistencia sin comprobar: carga con momento, no implementada"
        return ev
    Ab = math.pi * f.db ** 2 / 4.0
    try:
        ev.checks = check_footing(
            B=f.B, L=f.L, h=f.d, cx=f.col_x_mm, cy=f.col_y_mm, N_u_kN=f.N_u_kN,
            As_x_mm2=ev.layout_x[0] * Ab, As_y_mm2=ev.layout_y[0] * Ab,
            s_x=ev.layout_x[1], s_y=ev.layout_y[1], db=f.db, cover=f.cover_mm,
            fc=f.fc, fy=f.Fy, design_code=f.design_code)
    except ValueError as exc:
        ev.status, ev.notes = CS.REQUIERE_REVISION, f"Resistencia sin comprobar: {exc}"
        return ev
    ev.status, ev.notes = summarize(ev.checks)
    return ev


@dataclass
class FoundationPlan:
    """
    Foundation plan DXF drawing with multiple isolated footings.

    Parameters
    ----------
    footings : list[FootingData]
    column_size : float  square column size [mm] (shown at centroid)
    draw_rebar : bool  draw rebar pattern inside footings
    """
    footings: list[FootingData]
    column_size: float = 400.0
    draw_rebar: bool = True

    def draw(self, output_path: str = "foundation_plan.dxf") -> DXFDocument:
        """Generate the foundation plan DXF."""
        doc = DXFDocument(output_path)

        for f in self.footings:
            # Footing outline
            x0 = f.x - f.B / 2
            y0 = f.y - f.L / 2
            doc.rectangle(x0, y0, f.B, f.L, layer=Layer.CONCRETE, lineweight=0.50)
            doc.hatch_concrete([
                (x0, y0), (x0 + f.B, y0),
                (x0 + f.B, y0 + f.L), (x0, y0 + f.L)
            ])

            # Column stub (at centroid)
            col_x = f.col_x_mm or self.column_size
            col_y = f.col_y_mm or self.column_size
            doc.rectangle(f.x - col_x / 2, f.y - col_y / 2, col_x, col_y,
                          layer=Layer.CONCRETE, lineweight=0.70)

            # Axis lines (cross at centroid)
            ax_len = max(f.B, f.L) * 0.6
            doc.line((f.x - ax_len, f.y), (f.x + ax_len, f.y),
                     layer=Layer.AXIS, lineweight=0.09)
            doc.line((f.x, f.y - ax_len), (f.x, f.y + ax_len),
                     layer=Layer.AXIS, lineweight=0.09)

            # Label
            doc.text((x0 + 30, y0 + f.L + 20), f.label, height=40)
            doc.text((x0, y0 + f.L + 60),
                     f"{f.B/1000:.2f}×{f.L/1000:.2f}×{f.d/1000:.2f}m",
                     height=30)

            # Rebar evaluation and drawing
            ev = evaluate_footing(f)
            f.status, f.notes = ev.status, ev.notes
            prefix = {CalculationStatus.REQUIERE_REVISION: "REQUIERE REVISION — ",
                      CalculationStatus.CALCULADO_FALLA: "NO CUMPLE — ",
                      CalculationStatus.CALCULADO_CUMPLE: "CUMPLE — "}.get(ev.status, "")
            if ev.layout_x is None or ev.layout_y is None:
                doc.text((x0, y0 + f.L + 90), f"{prefix}{ev.notes}", height=25)
            else:
                nx, sx_dib, sx_rot = ev.layout_x
                ny, sy_dib, sy_rot = ev.layout_y
                if self.draw_rebar:
                    # Barras paralelas a X, repartidas a lo largo de L
                    for i in range(nx):
                        yt = y0 + f.cover_mm + i * sx_dib
                        doc.line((x0 + f.cover_mm, yt), (x0 + f.B - f.cover_mm, yt),
                                 layer=Layer.REBAR, lineweight=0.15)
                    # Barras paralelas a Y, repartidas a lo largo de B
                    for j in range(ny):
                        xt = x0 + f.cover_mm + j * sy_dib
                        doc.line((xt, y0 + f.cover_mm), (xt, y0 + f.L - f.cover_mm),
                                 layer=Layer.REBAR, lineweight=0.15)
                doc.text((x0, y0 + f.L + 90),
                         f"Ø{f.db:g} c/{int(sx_rot)} (X) + Ø{f.db:g} c/{int(sy_rot)} (Y)",
                         height=25)
                doc.text((x0, y0 + f.L + 125), f"{prefix}{ev.notes}", height=25)

            # Dimension lines
            doc.dimension_linear((x0, y0 - 80), (x0 + f.B, y0 - 80),
                                  dim_line_offset=0)

        doc.save()
        return doc

    def schedule_table(self) -> list[dict]:
        """Return footing schedule table data."""
        rows = []
        for f in self.footings:
            ev = evaluate_footing(f)
            rows.append({
                "label": f.label,
                "B_m": round(f.B / 1000, 2),
                "L_m": round(f.L / 1000, 2),
                "d_m": round(f.d / 1000, 2),
                "As_x_mm2_m": round(f.As_x, 1) if f.As_x is not None else None,
                "As_y_mm2_m": round(f.As_y, 1) if f.As_y is not None else None,
                "db_mm": f.db if f.db is not None else None,
                "status": ev.status.value,
                "notes": ev.notes,
                "checks": [c.as_dict() for c in ev.checks],
            })
        return rows
