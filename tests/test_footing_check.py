"""Comprobacion resistente de zapatas contra ejemplos publicados y cuentas a mano.

Fuentes (valores leidos en la publicacion, no calculados con este paquete):
- ACI-EJ: concrete.org, 318-Example-1_RF_R1.pdf (zapata 12x12 ft, h = 30 in).
- SP: structurepoint.org, Square Spread Footing ACI 318-14 (11,17 ft, h = 32 in).
- DL: dlubal.com, knowledge base 002062, ACI 318-19 (6x6 ft).
- SKY: skyciv.com, EurocodePadFootingDesignReport_Sample.pdf (1,2x1,2 m, C25, B500).
- STV: structville.com, longitudes de anclaje EC2.
"""
import math

import ezdxf
import pytest

from rebardxf import FootingData, FoundationPlan
from rebardxf._common.audit_status import CalculationStatus as CS
from rebardxf.footing_check import (
    aci_development_length, aci_moment_capacity, aci_one_way_vc, aci_two_way_vc,
    check_footing, ec2_basic_anchorage, ec2_moment_capacity, ec2_punching_at, ec2_vrdc,
)
from rebardxf.foundation_plan import evaluate_footing
from rebardxf.services.footing_drawings import FootingPlanInput, draw_footing_plan

IN, FT, KIP, PSI = 25.4, 304.8, 4448.222, 0.00689476
KIPFT = KIP * FT


class TestACIPublicado:
    def test_punzonamiento_aci_ej(self):
        vc = aci_two_way_vc(24 * IN, 24 * IN, 25.5 * IN, 4000 * PSI)
        assert 0.75 * vc * 198 * IN * 25.5 * IN / KIP == pytest.approx(958, rel=0.01)

    def test_punzonamiento_sp(self):
        vc = aci_two_way_vc(18 * IN, 18 * IN, 28 * IN, 3000 * PSI)
        assert 0.75 * vc / PSI == pytest.approx(164, rel=0.01)

    def test_cortante_318_19_dl(self):
        # Publicado con rho = 0,23 %, As = 3,16 in2, b = 72 in, d = 18,881 in
        vc = aci_one_way_vc(3.16 * IN ** 2, 72 * IN, 18.881 * IN, 4000 * PSI)
        assert vc / KIP == pytest.approx(91.093, rel=0.01)

    def test_flexion_sp(self):
        # As,req = 7,76 in2 para Mu = 954 kip-ft
        m = aci_moment_capacity(7.76 * IN ** 2, 134 * IN, 28 * IN, 3000 * PSI, 60000 * PSI)
        assert m / KIPFT == pytest.approx(954, rel=0.01)

    def test_anclaje_aci_ej(self):
        # No. 8, f'c 4000, fy 60: ld = 28,5 in
        ld = aci_development_length(IN, 4000 * PSI, 60000 * PSI, 3 * IN, 11 * IN)
        assert ld / IN == pytest.approx(28.5, rel=0.01)


class TestEC2Publicado:
    DM, RHO = 342.0, 0.00184
    Q = 210e3 / 1200 ** 2

    @pytest.mark.parametrize("a_d, v_ed, v_rd", [
        (1.00, 72.85, 820.51), (0.75, 126.71, 1094.01),
        (0.50, 197.41, 1641.01), (0.25, 300.55, 3282.02)])
    def test_perimetros_sky(self, a_d, v_ed, v_rd):
        ed, rd = ec2_punching_at(a_d * self.DM, 210e3, self.Q, 300, 300, self.DM, self.RHO, 25)
        assert ed * 1000 == pytest.approx(v_ed, rel=0.002)
        assert rd * 1000 == pytest.approx(v_rd, rel=0.002)

    def test_cara_del_pilar_sky(self):
        # La fuente usa 0,5·nu·fcd = 4,5 MPa; aqui 0,4 (EN 1992-1-1/A1), del lado seguro
        ed, rd = ec2_punching_at(0.0, 210e3, self.Q, 300, 300, self.DM, self.RHO, 25)
        assert ed * 1000 == pytest.approx(479.71, rel=0.002)
        assert rd == pytest.approx(4.5 * 0.4 / 0.5, rel=1e-6)

    def test_cortante_sky(self):
        assert ec2_vrdc(0.00182, 346, 25) * 1200 * 346 / 1e3 == pytest.approx(169.70, rel=0.002)

    def test_flexion_sky(self):
        assert ec2_moment_capacity(754, 1200, 346, 25, 500) / 1e6 == pytest.approx(107.75, rel=0.002)

    def test_anclaje_stv(self):
        # T16, C25, sigma_sd = 0,87·460: lb,rqd = 592,8 mm
        assert ec2_basic_anchorage(16, 25, 0.87 * 460) == pytest.approx(592.8, rel=0.005)


def _por_nombre(**kw):
    return {c.name: c for c in check_footing(**kw)}


class TestZapataCompletaAMano:
    AB = math.pi * 64  # Ø16

    def test_aci(self):
        # 2,5x2,5x0,6; pilar 400; N=1500 kN; c=75; 16Ø16; f'c 28; fy 420
        # q = 0,24 MPa; vuelo 1050; dx = 517, dy = 501, dm = 509
        r = _por_nombre(B=2500, L=2500, h=600, cx=400, cy=400, N_u_kN=1500,
                        As_x_mm2=16 * self.AB, As_y_mm2=16 * self.AB, s_x=156.7, s_y=156.7,
                        db=16, cover=75, fc=28, fy=420)
        # M = 0,24·2500·1050²/2 = 330,75 kN·m
        assert r["Flexion X"].demand == pytest.approx(330.75)
        # As = 3217; a = 22,71; 0,9·3217·420·(517-11,35) = 614,9 kN·m
        assert r["Flexion X"].capacity == pytest.approx(614.9, rel=1e-3)
        assert r["Flexion Y"].capacity < r["Flexion X"].capacity
        # V = 0,24·2500·(1050-517) = 319,8 kN
        assert r["Cortante X"].demand == pytest.approx(319.8)
        # rho = 0,002489; 0,75·0,66·0,1355·5,292·2500·517 = 458,8 kN
        assert r["Cortante X"].capacity == pytest.approx(458.8, rel=2e-3)
        # (1500000 - 0,24·909²)/(4·909·509) = 0,7033 MPa; 0,75·0,33·5,292 = 1,3097
        assert r["Punzonamiento"].demand == pytest.approx(0.7033, rel=1e-3)
        assert r["Punzonamiento"].capacity == pytest.approx(1.3097, rel=1e-3)
        # cb/db = min(83; 78,3)/16 -> 2,5; 420/(1,1·5,292)·0,8/2,5·16 = 369,4 mm; hay 975
        assert r["Anclaje X"].demand == pytest.approx(369.4, rel=1e-3)
        assert r["Anclaje X"].capacity == 975
        assert all(c.status is CS.CALCULADO_CUMPLE for c in r.values())

    def test_ec2(self):
        # Misma zapata, C25/B500, c=50: dx = 542, dy = 526
        r = _por_nombre(B=2500, L=2500, h=600, cx=400, cy=400, N_u_kN=1500,
                        As_x_mm2=16 * self.AB, As_y_mm2=16 * self.AB, s_x=160, s_y=160,
                        db=16, cover=50, fc=25, fy=500, design_code="EC2")
        assert r["Flexion X"].demand == pytest.approx(330.75)
        # vuelo-d-c = 458 < lbd+d: sin rho; k = 1,6075; vmin = 0,3567; ·2500·542 = 483,3
        assert r["Cortante X"].capacity == pytest.approx(483.3, rel=2e-3)
        # x = 300; ze = 1100-140 = 960; Fs = 0,24·2500·300·960/(0,9·542) = 354,2 kN
        # sigma = 110,1; fbd = 2,693; lb = 4·110,1/2,693 = 163,5; min(10Ø) = 160; hay 250
        assert r["Anclaje X"].demand == pytest.approx(163.5, rel=3e-3)
        assert r["Anclaje X"].capacity == 250

    def test_banda_central_aci(self):
        # 2x3 m: barras cortas (X) en ancho 3 m; beta = 1,5 -> 2·1,5/2,5 = 1,2
        r = _por_nombre(B=2000, L=3000, h=600, cx=400, cy=400, N_u_kN=1200,
                        As_x_mm2=4000, As_y_mm2=4000, s_x=150, s_y=150,
                        db=16, cover=75, fc=28, fy=420)
        assert r["Flexion X"].demand == pytest.approx(1.2 * 0.2 * 3000 * 800 ** 2 / 2 / 1e6)
        assert r["Flexion Y"].demand == pytest.approx(0.2 * 2000 * 1300 ** 2 / 2 / 1e6)

    @pytest.mark.parametrize("code", ["ACI318-19", "EC2"])
    def test_giro_de_90_grados(self, code):
        # Intercambiar X e Y solo cambia que capa es la exterior
        kw = dict(h=600, N_u_kN=1200, As_x_mm2=4000, As_y_mm2=4000, s_x=150, s_y=150,
                  db=1e-3, cover=75, fc=28, fy=420, design_code=code)
        a = _por_nombre(B=2000, L=3000, cx=300, cy=500, **kw)
        b = _por_nombre(B=3000, L=2000, cx=500, cy=300, **kw)
        for n in ("Flexion", "Cortante"):
            assert a[f"{n} X"].ratio == pytest.approx(b[f"{n} Y"].ratio, rel=1e-4)
        assert a["Punzonamiento"].ratio == pytest.approx(b["Punzonamiento"].ratio, rel=1e-4)


def _z(**kw):
    base = dict(label="Z", x=0, y=0, B=2500, L=2500, d=600, As_x=1200, As_y=1200, db=16,
                fc=28, Fy=420, N_u_kN=1500, M_u_kNm=0, col_x_mm=400, col_y_mm=400)
    return FootingData(**{**base, **kw})


class TestEstadoDelPlano:
    def test_cumple(self):
        ev = evaluate_footing(_z())
        assert ev.status is CS.CALCULADO_CUMPLE and len(ev.checks) == 7

    @pytest.mark.parametrize("campo", ["N_u_kN", "M_u_kNm", "col_x_mm", "col_y_mm", "fc", "Fy"])
    def test_sin_un_dato_no_hay_cumple(self, campo):
        ev = evaluate_footing(_z(**{campo: None}))
        assert ev.status is CS.NO_CALCULADO and campo in ev.notes
        assert ev.layout_x is not None   # la parrilla se sigue dibujando

    @pytest.mark.parametrize("kw, falla", [
        (dict(N_u_kN=4000), "Punzonamiento"),
        (dict(B=1200, L=1200, N_u_kN=300), "Anclaje"),
        (dict(B=5000, L=5000, N_u_kN=4000), "Flexion"),
    ])
    def test_falla(self, kw, falla):
        ev = evaluate_footing(_z(**kw))
        assert ev.status is CS.CALCULADO_FALLA and falla in ev.notes

    @pytest.mark.parametrize("kw", [
        dict(M_u_kNm=50), dict(M_u_kNm=-50), dict(M_u_kNm=math.nan), dict(N_u_kN=-100),
        dict(N_u_kN=0), dict(N_u_kN=math.nan), dict(col_x_mm=2500), dict(Fy=800),
        dict(design_code="EHE-08")])
    def test_fuera_de_alcance(self, kw):
        assert evaluate_footing(_z(**kw)).status is CS.REQUIERE_REVISION

    def test_plano_y_cuadro(self, tmp_path):
        p = tmp_path / "z.dxf"
        plan = FoundationPlan([_z(), _z(label="Z2", x=6000, N_u_kN=4000)])
        plan.draw(str(p))
        t = [e.dxf.text for e in ezdxf.readfile(str(p)).modelspace().query("TEXT")]
        assert any(x.startswith("CUMPLE") for x in t)
        assert any(x.startswith("NO CUMPLE") and "Punzonamiento" in x for x in t)
        assert [r["status"] for r in plan.schedule_table()] == ["CALCULADO_CUMPLE", "CALCULADO_FALLA"]

    def test_servicio(self, tmp_path):
        z = dict(label="Z", x=0, y=0, B=2500, L=2500, d=600, As_x=1200, As_y=1200, db=16, fc=28,
                 Fy=420, N_u_kN=1500, M_u_kNm=0, col_x_mm=400, col_y_mm=400)
        fila = draw_footing_plan(FootingPlanInput([z]), tmp_path / "s.dxf")["schedule"][0]
        assert fila["status"] == "CALCULADO_CUMPLE"
        assert {c["name"] for c in fila["checks"]} >= {"Flexion X", "Anclaje Y", "Punzonamiento"}
