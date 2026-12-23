"""footing_check.py — Flexion, cortante, punzonamiento y anclaje de zapatas aisladas.

Alcance: zapata rectangular, pilar rectangular centrado, carga axil sin momentos,
barras inferiores rectas y hormigon de peso normal, sin armadura de cortante. Fuera
de eso el resultado es REQUIERE_REVISION o NO_CALCULADO, nunca un cumple. No comprueba
el terreno, el aplastamiento bajo el pilar ni las esperas.

Unidades internas: N, mm, MPa. La presion de calculo es N_u/(B·L), sin el peso propio
de la zapata, que se equilibra directamente con el terreno.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from ._common.audit_status import (
    CalculationStatus, aggregate_calculation_statuses, resolve_status,
)

GAMMA_C = 1.5
GAMMA_S = 1.15


@dataclass(frozen=True)
class FootingCheck:
    """Una comprobacion: demanda y capacidad en `unit`, y su cociente."""
    name: str
    demand: float
    capacity: float
    unit: str
    ratio: float
    status: CalculationStatus
    reference: str
    detail: str = ""

    def as_dict(self) -> dict:
        return {**asdict(self), "status": self.status.value}


def _check(name: str, demand: float, capacity: float, unit: str,
           reference: str, detail: str = "") -> FootingCheck:
    ratio = demand / capacity if capacity > 0 else math.inf
    status = resolve_status(
        ratio, demand_present=True, capacity_present=capacity > 0,
        analysis_executed=True, geometry_present=True, material_present=True,
        reinforcement_present=True)
    return FootingCheck(name, demand, capacity, unit, ratio, status, reference, detail)


# --------------------------------------------------------------------------- ACI 318-19
def _sqrt_fc_aci(fc: float) -> float:
    # §22.5.3.1, §22.6.3.1 y §25.4.1.4: sqrt(f'c) <= 8,3 MPa
    return min(math.sqrt(fc), 8.3)


def aci_moment_capacity(As: float, b: float, d: float, fc: float, fy: float) -> float | None:
    """phi·Mn [N·mm] con phi = 0,90; None si la seccion no es controlada por traccion."""
    a = As * fy / (0.85 * fc * b)
    beta1 = min(0.85, max(0.65, 0.85 - 0.05 * (fc - 28.0) / 7.0))
    eps_t = 0.003 * (d - a / beta1) / (a / beta1)
    if eps_t < fy / 200000.0 + 0.003:   # Tabla 21.2.2
        return None
    return 0.90 * As * fy * (d - a / 2.0)


def aci_one_way_vc(As: float, b: float, d: float, fc: float) -> float:
    """Vc [N], Tabla 22.5.5.1 ec. (c), sin estribos ni axil.

    lambda_s = 1: §13.2.6.2 permite prescindir del efecto de tamaño en zapatas.
    """
    rho = As / (b * d)
    return min(0.66 * rho ** (1.0 / 3.0), 0.42) * _sqrt_fc_aci(fc) * b * d


def aci_two_way_vc(cx: float, cy: float, d: float, fc: float) -> float:
    """vc [MPa], Tabla 22.6.5.2, pilar interior y lambda_s = 1 (§13.2.6.2)."""
    bo = 2.0 * (cx + cy + 2.0 * d)
    beta = max(cx, cy) / min(cx, cy)
    return min(0.33, 0.17 * (1.0 + 2.0 / beta),
               0.083 * (2.0 + 40.0 * d / bo)) * _sqrt_fc_aci(fc)


def aci_development_length(db: float, fc: float, fy: float, cover: float, s: float) -> float:
    """ld [mm] de barra recta inferior sin recubrimiento epoxi, §25.4.2.4 con Ktr = 0."""
    psi_g = 1.0 if fy <= 420.0 else 1.15 if fy <= 550.0 else 1.3
    psi_s = 0.8 if db <= 19.0 else 1.0
    cb = min(cover + db / 2.0, s / 2.0)
    ld = fy / (1.1 * _sqrt_fc_aci(fc)) * psi_g * psi_s / min(cb / db, 2.5) * db
    return max(ld, 300.0)


# ------------------------------------------------------------------------ EN 1992-1-1
def ec2_moment_capacity(As: float, b: float, d: float, fck: float, fyk: float) -> float | None:
    """MRd [N·mm], bloque rectangular (fck <= 50) y z <= 0,95d; None si x/d > 0,45."""
    fyd = fyk / GAMMA_S
    a = As * fyd / (fck / GAMMA_C * b)
    if a / 0.8 > 0.45 * d:
        return None
    return As * fyd * min(d - a / 2.0, 0.95 * d)


def ec2_vrdc(rho: float, d: float, fck: float) -> float:
    """vRd,c [MPa], ec. (6.2)/(6.47) sin axil y con los valores recomendados."""
    k = min(1.0 + math.sqrt(200.0 / d), 2.0)
    vmin = 0.035 * k ** 1.5 * math.sqrt(fck)
    return max(0.18 / GAMMA_C * k * (100.0 * min(rho, 0.02) * fck) ** (1.0 / 3.0), vmin)


def ec2_punching_at(a: float, N: float, q: float, cx: float, cy: float, d: float,
                    rho: float, fck: float) -> tuple[float, float]:
    """(vEd, vRd) [MPa] en el perimetro a distancia a, ec. (6.48) a (6.50)."""
    area = cx * cy + 2.0 * a * (cx + cy) + math.pi * a * a
    u = 2.0 * (cx + cy) + 2.0 * math.pi * a
    v_ed = max(N - q * area, 0.0) / (u * d)
    if a == 0:
        # Cara del pilar: 0,4·nu·fcd (EN 1992-1-1/A1); la version de 2004 daba 0,5.
        return v_ed, 0.4 * 0.6 * (1.0 - fck / 250.0) * fck / GAMMA_C
    return v_ed, ec2_vrdc(rho, d, fck) * 2.0 * d / a


def ec2_basic_anchorage(db: float, fck: float, sigma_sd: float) -> float:
    """lb,rqd [mm], §8.4.2 y §8.4.3, buena adherencia. Con todos los alfa = 1 es lbd."""
    fctd = 0.7 * 0.30 * fck ** (2.0 / 3.0) / GAMMA_C
    eta2 = 1.0 if db <= 32.0 else (132.0 - db) / 100.0
    return db / 4.0 * sigma_sd / (2.25 * eta2 * fctd)


# ------------------------------------------------------------------------ zapata entera
def check_footing(
    *, B: float, L: float, h: float, cx: float, cy: float, N_u_kN: float,
    As_x_mm2: float, As_y_mm2: float, s_x: float, s_y: float, db: float,
    cover: float, fc: float, fy: float, design_code: str = "ACI318-19",
) -> list[FootingCheck]:
    """Comprueba la zapata. As_x (paralela a X) es el total repartido en L; As_y, en B.

    La capa X es la exterior, como en `footing_rebar_detail`.
    """
    ec2 = design_code == "EC2"
    if design_code not in ("EC2", "ACI318-19"):
        raise ValueError(f"norma no soportada: {design_code}")
    if not all(math.isfinite(v) and v > 0 for v in
               (B, L, h, cx, cy, N_u_kN, As_x_mm2, As_y_mm2, s_x, s_y, db, cover, fc, fy)):
        raise ValueError("carga, geometria y materiales deben ser positivos y finitos")
    if cx >= B or cy >= L:
        raise ValueError("el pilar no cabe en la zapata")
    if ec2 and not (12 <= fc <= 50 and 400 <= fy <= 600):
        raise ValueError("EC2: fuera de 12 <= fck <= 50 y 400 <= fyk <= 600 MPa")
    if not ec2 and not (17 <= fc and fy <= 690):
        raise ValueError("ACI: fuera de f'c >= 17 y fy <= 690 MPa")

    dx = h - cover - db / 2.0
    dy = dx - db
    if dy <= 0:
        raise ValueError("canto util nulo")
    dm = (dx + dy) / 2.0
    N = N_u_kN * 1000.0
    q = N / (B * L)
    out: list[FootingCheck] = []

    # (direccion, luz, ancho de reparto, pilar, d, As total, separacion)
    for ax, span, width, col, d, As, s in (
        ("X", B, L, cx, dx, As_x_mm2, s_x), ("Y", L, B, cy, dy, As_y_mm2, s_y),
    ):
        arm = (span - col) / 2.0

        # Flexion en la cara del pilar
        M = q * width * arm ** 2 / 2.0
        if ec2:
            cap, ref, detail = ec2_moment_capacity(As, width, d, fc, fy), "EN 1992-1-1 §6.1", ""
        else:
            cap, ref, detail = aci_moment_capacity(As, width, d, fc, fy), "ACI 318-19 §13.2.7.1, §22.3", ""
            if width > span:
                # §13.3.3.3: la banda central pide gamma_s = 2/(beta+1) del acero corto. El
                # plano reparte uniforme, asi que toda la parrilla lleva esa densidad.
                beta = width / span
                M *= 2.0 * beta / (beta + 1.0)
                detail = "incluye concentracion de banda §13.3.3.3"
        if cap is None:
            raise ValueError(f"flexion {ax}: seccion no controlada por traccion")
        out.append(_check(f"Flexion {ax}", M / 1e6, cap / 1e6, "kN·m", ref, detail))

        # Cortante como viga a d de la cara
        V = q * width * max(arm - d, 0.0)
        if ec2:
            lbd = ec2_basic_anchorage(db, fc, fy / GAMMA_S)
            # Fig. 6.3: Asl solo cuenta si pasa lbd + d de la seccion; si no, vmin
            rho = As / (width * d) if arm - d - cover >= lbd + d else 0.0
            Vr, ref = ec2_vrdc(rho, d, fc) * width * d, "EN 1992-1-1 §6.2.2"
        else:
            Vr, ref = 0.75 * aci_one_way_vc(As, width, d, fc), "ACI 318-19 §22.5.5.1"
        out.append(_check(f"Cortante {ax}", V / 1e3, Vr / 1e3, "kN", ref))

        # Anclaje recto
        if ec2:
            # §9.8.2.2: x = h/2 es la seccion mas exigente con barra recta, porque
            # Fs(x)/(x - c) decrece con x. e = 0,15b y zi = 0,9d.
            x = min(h / 2.0, arm)
            ze = (span - x) / 2.0 - 0.35 * col
            Fs = q * width * x * ze / (0.9 * d)
            need = max(ec2_basic_anchorage(db, fc, Fs / As), 10.0 * db, 100.0)
            avail, ref, detail = x - cover, "EN 1992-1-1 §8.4, §9.8.2.2", "barra recta"
        else:
            need = aci_development_length(db, fc, fy, cover, s)
            avail, ref, detail = arm - cover, "ACI 318-19 §13.2.8, §25.4.2", "barra recta, sin reducir por exceso de As"
        if avail <= 0:
            raise ValueError(f"anclaje {ax}: no queda longitud recta")
        out.append(_check(f"Anclaje {ax}", need, avail, "mm", ref, detail))

    if ec2:
        rho = math.sqrt(As_x_mm2 / (L * dx) * As_y_mm2 / (B * dy))
        v, r = ec2_punching_at(0.0, N, q, cx, cy, dm, rho, fc)
        out.append(_check("Punzonamiento en cara de pilar", v, r, "MPa", "EN 1992-1-1 §6.4.5(3)"))
        a_max = min(2.0 * dm, (B - cx) / 2.0, (L - cy) / 2.0)
        a, v, r = max(
            ((a, *ec2_punching_at(a, N, q, cx, cy, dm, rho, fc))
             for a in (a_max * i / 400.0 for i in range(1, 401))),
            key=lambda t: t[1] / t[2])
        out.append(_check("Punzonamiento", v, r, "MPa", "EN 1992-1-1 §6.4.4(2)",
                          f"perimetro critico a {a:.0f} mm"))
    elif cx + dm >= B or cy + dm >= L:
        out.append(FootingCheck("Punzonamiento", 0.0, 0.0, "MPa", 0.0,
                                CalculationStatus.NO_APLICA, "ACI 318-19 §22.6.4",
                                "el perimetro a d/2 sale de la zapata"))
    else:
        v = q * (B * L - (cx + dm) * (cy + dm)) / (2.0 * (cx + cy + 2.0 * dm) * dm)
        out.append(_check("Punzonamiento", v, 0.75 * aci_two_way_vc(cx, cy, dm, fc),
                          "MPa", "ACI 318-19 §22.6.5"))
    return out


def summarize(checks: list[FootingCheck]) -> tuple[CalculationStatus, str]:
    """Estado conjunto y frase: lo que falla, o la comprobacion mas ajustada."""
    status = aggregate_calculation_statuses([c.status for c in checks])
    bad = [c for c in checks if c.status not in
           (CalculationStatus.CALCULADO_CUMPLE, CalculationStatus.NO_APLICA)]
    if bad:
        return status, "; ".join(f"{c.name} {c.ratio:.2f}" for c in bad)
    worst = max(checks, key=lambda c: c.ratio)
    return status, f"max. {worst.name} {worst.ratio:.2f}"
