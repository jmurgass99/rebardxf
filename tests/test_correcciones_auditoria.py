"""Correcciones de la auditoria de diciembre de 2026.

Los valores esperados se derivan a mano o salen de la norma citada, nunca de la
funcion que se prueba. Se comprueba el DXF releido, no el estado interno.
"""
from __future__ import annotations

import math
from collections import Counter
from pathlib import Path

import ezdxf
import pytest

from rebardxf import (
    BeamDetail, ColumnDetail, ColumnRebarBar, ColumnRebarDetail,
    ColumnScheduleDrawer, ColumnStorySpec, FootingData, FootingRebarDetail,
    FoundationPlan, FrameElevationDetail, WallDetail,
    render_column_rebar_detail, render_footing_rebar_detail,
)
from rebardxf._common.audit_status import CalculationStatus as CS
from rebardxf.foundation_plan import layout_rebar_direction
from rebardxf.integration.fastsap_bridge import (
    build_rectangular_section_design, draw_section_dxf,
)
from rebardxf.rebar_cut_length import cut_length_from_outside
from rebardxf.rebar_shapes import hook_135

MM = 4  # codigo DXF de $INSUNITS para milimetros


def _msp(path):
    return ezdxf.readfile(str(path)).modelspace()


def _textos(path):
    return [t.dxf.text for t in _msp(path).query("TEXT")]


def _barras_v_h(path):
    """(verticales, horizontales) de la capa ARMADURA."""
    ls = [e for e in _msp(path).query("LINE") if e.dxf.layer == "ARMADURA"]
    v = [e for e in ls if abs(e.dxf.start.x - e.dxf.end.x) < 1e-6]
    h = [e for e in ls if abs(e.dxf.start.y - e.dxf.end.y) < 1e-6]
    return v, h


class TestRepartoEnPilar:
    """Pilar cuadrado con 4k barras: k+1 por cara y la misma inercia en X e Y."""

    @pytest.mark.parametrize("total,por_cara", [(4, 2), (8, 3), (12, 4), (16, 5), (20, 6)])
    def test_cuadrado(self, tmp_path, total, por_cara):
        p = tmp_path / "c.dxf"
        ColumnDetail(b=450, h=450, cover=40, bars=[(20, total)], db_stirrup=10).draw(str(p))
        c = [(e.dxf.center.x, e.dxf.center.y) for e in _msp(p).query("CIRCLE")]
        # eje de barra a 40 + 10 + 20/2 = 60 mm del borde
        assert sum(abs(y - 60) < 1e-6 for _, y in c) == por_cara
        assert sum(abs(x - 60) < 1e-6 for x, _ in c) == por_cara
        assert sum((x - 225) ** 2 for x, _ in c) == pytest.approx(
            sum((y - 225) ** 2 for _, y in c))

    @pytest.mark.parametrize("b,h,n,abajo,lado", [(300, 600, 10, 3, 4), (600, 400, 10, 4, 3)])
    def test_rectangular_mas_barras_en_la_cara_larga(self, b, h, n, abajo, lado):
        pts = ColumnDetail(b=b, h=h, bars=[(20, n)])._bar_positions
        assert sum(abs(y - 60) < 1e-6 for _, y in pts) == abajo
        assert sum(abs(x - 60) < 1e-6 for x, _ in pts) == lado

    @pytest.mark.parametrize("b,h,n", [(450, 450, 8), (450, 450, 12), (600, 400, 10)])
    def test_el_cuadro_dibuja_el_mismo_pilar_que_la_seccion(self, tmp_path, b, h, n):
        spec = ColumnStorySpec("P", "1", b, h, n, 20)
        p = tmp_path / "g.dxf"
        ColumnScheduleDrawer(["P"], ["1"], {("1", "P"): spec}).render_to_file(p)
        c = [(e.dxf.center.x, e.dxf.center.y) for e in _msp(p).query("CIRCLE")]
        x0, y0 = min(x for x, _ in c), min(y for _, y in c)
        s = 1000 * 0.45 / max(b, h)     # la seccion ocupa 0,45 de la celda de 1000
        cuadro = sorted((round((x - x0) / s, 3), round((y - y0) / s, 3)) for x, y in c)
        pts = ColumnDetail(b=b, h=h, bars=[(20, n)])._bar_positions
        assert cuadro == sorted((round(x - 60, 3), round(y - 60, 3)) for x, y in pts)


class TestDiametrosMezclados:
    def test_pilar(self, tmp_path):
        p = tmp_path / "m.dxf"
        ColumnDetail(b=500, h=500, bars=[(16, 4), (25, 4)], db_stirrup=10).draw(str(p))
        c = list(_msp(p).query("CIRCLE"))
        assert Counter(round(e.dxf.radius, 2) for e in c) == {12.5: 4, 8.0: 4}
        assert sum(math.pi * e.dxf.radius ** 2 for e in c) == pytest.approx(2767.74, abs=0.01)
        # las gruesas en las esquinas, a 40 + 10 + 12,5; las finas pegadas al cerco
        d = 62.5
        assert {(e.dxf.center.x, e.dxf.center.y) for e in c if e.dxf.radius > 10} == {
            (d, d), (500 - d, d), (d, 500 - d), (500 - d, 500 - d)}
        for e in c:
            x, y = e.dxf.center.x, e.dxf.center.y
            assert min(x, y, 500 - x, 500 - y) - e.dxf.radius == pytest.approx(50)
        rotulo = " ".join(_textos(p))
        assert "4Ø25+4Ø16" in rotulo and "8Ø" not in rotulo

    def test_viga(self, tmp_path):
        p = tmp_path / "v.dxf"
        BeamDetail(b=300, h=500, bars_top=[(16, 2)], bars_bot=[(16, 1), (20, 2)],
                   db_stirrup=8, s_critical=100, s_central=200).draw_section(str(p))
        inf = sorted((e.dxf.center.x, e.dxf.radius) for e in _msp(p).query("CIRCLE")
                     if e.dxf.center.y < 250)
        assert [r for _, r in inf] == [10, 8, 10]
        assert [x for x, _ in inf] == pytest.approx([48, 150, 252])
        rotulo = " ".join(_textos(p))
        for trozo in ("2Ø16", "2Ø20+1Ø16", "Ø8 c/100", "c/200"):
            assert trozo in rotulo

    def test_despiece(self, tmp_path):
        p = tmp_path / "d.dxf"
        render_column_rebar_detail(ColumnRebarDetail(
            "C", 500, 500, 3000,
            longitudinal=[ColumnRebarBar("A", 25, 3.0, 4), ColumnRebarBar("B", 16, 3.0, 4)],
            stirrups=[ColumnRebarBar("E", 10, 1.8, 20)]), p)
        assert Counter(e.dxf.radius for e in _msp(p).query("CIRCLE")) == {12.5: 12, 8.0: 12}


class TestCercoDelPilar:
    def test_con_separacion(self, tmp_path):
        p = tmp_path / "c.dxf"
        ColumnDetail(b=450, h=450, bars=[(20, 8)], db_stirrup=10, s_stirrup=150).draw(str(p))
        assert any("Ø10 c/150" in t for t in _textos(p))

    def test_sin_separacion_lo_declara(self, tmp_path):
        p = tmp_path / "c.dxf"
        ColumnDetail(b=450, h=450, bars=[(20, 8)], db_stirrup=10).draw(str(p))
        assert any("Ø10" in t and "SIN DEFINIR" in t for t in _textos(p))


class TestCuantiaMinimaZapata:
    """ACI 318-19 §8.6.1.1: 0,0018·Ag. EN 1992-1-1 §9.2.1.1(1): max(0,26 fctm/fyk; 0,0013)·b·d."""

    def test_aci_por_debajo(self):
        # h = 1000 -> 1800 mm2/m exigidos; 8Ø10 en 3 m = 209 mm2/m
        st, n, *_, motivo = layout_rebar_direction(3000, 1000, 176, 10, 75)
        assert st is CS.REQUIERE_REVISION and n == 0
        assert "1800" in motivo

    def test_aci_por_encima(self):
        # 1850 mm2/m con Ø20: s = 169,8; 2850/169,8 -> 17 huecos, 18 barras
        # 18·314,16/3 = 1885 mm2/m > 1800
        st, n, *_ = layout_rebar_direction(3000, 1000, 1850, 20, 75)
        assert st is CS.CALCULADO_CUMPLE and n == 18

    def test_ec2(self):
        # C30, B500, h=600, c=50, Ø16: d=542; fctm=0,30·30^(2/3)=2,896
        # 0,26·2,896/500 = 0,001506 -> 816 mm2/m
        kw = dict(design_code="EC2", fc_MPa=30, Fy_MPa=500)
        st, *_, motivo = layout_rebar_direction(3000, 600, 700, 16, 50, **kw)
        assert st is CS.REQUIERE_REVISION and "816" in motivo
        assert layout_rebar_direction(3000, 600, 900, 16, 50, **kw)[0] is CS.CALCULADO_CUMPLE

    def test_ec2_suelo_0013(self):
        # C16, B500: fctm=1,905; 0,26·1,905/500 = 0,00099 < 0,0013 -> 0,0013·542 = 705
        st, *_, motivo = layout_rebar_direction(
            3000, 600, 600, 16, 50, design_code="EC2", fc_MPa=16, Fy_MPa=500)
        assert st is CS.REQUIERE_REVISION and "705" in motivo

    def test_ec2_sin_materiales_no_aprueba(self):
        st, *_, motivo = layout_rebar_direction(3000, 600, 1500, 16, 50, design_code="EC2")
        assert st is CS.REQUIERE_REVISION and "fck" in motivo

    def test_el_plano_no_dibuja_barras_insuficientes(self, tmp_path):
        p = tmp_path / "z.dxf"
        plan = FoundationPlan([FootingData("Z", 0, 0, 3000, 3000, 1000, 176, 176, 10)])
        plan.draw(str(p))
        assert _barras_v_h(p) == ([], [])
        assert plan.schedule_table()[0]["status"] == "REQUIERE_REVISION"


class TestDireccionDeLaParrilla:
    """Una barra 'X' es paralela a X y se reparte a lo largo de Y."""

    def test_planta(self, tmp_path):
        # B=2 (X), L=4 (Y), c=75, Ø16 (201,06 mm2)
        # As_x=2000: s=100,5; 3850/100,5 -> 39 huecos, 40 barras paralelas a X
        # As_y= 950: s=211,6; 1850/211,6 ->  9 huecos, 10 barras paralelas a Y
        p = tmp_path / "z.dxf"
        FoundationPlan([FootingData("Z", 0, 0, 2000, 4000, 500, 2000, 950, 16)]).draw(str(p))
        v, h = _barras_v_h(p)
        assert (len(h), len(v)) == (40, 10)
        assert all(e.dxf.start.distance(e.dxf.end) == pytest.approx(1850) for e in h)
        assert all(e.dxf.start.distance(e.dxf.end) == pytest.approx(3850) for e in v)
        assert any("Ø16 c/99 (X)" in t and "Ø16 c/206 (Y)" in t for t in _textos(p))

    def test_despiece(self, tmp_path):
        p = tmp_path / "f.dxf"
        render_footing_rebar_detail(FootingRebarDetail(
            "Z", 2000, 4000, 500, 75,
            bottom_x=ColumnRebarBar("X", 16, 1.85, 20),
            bottom_y=ColumnRebarBar("Y", 16, 3.85, 10)), p)
        planta = [e for e in _msp(p).query("LINE")
                  if e.dxf.layer == "ARMADURA" and max(e.dxf.start.x, e.dxf.end.x) <= 2000]
        largos = Counter(round(e.dxf.start.distance(e.dxf.end)) for e in planta)
        assert largos == {1850: 20, 3850: 10}   # coincide con las longitudes de la planilla
        # el corte paralelo a X atraviesa las barras Y
        assert len(_msp(p).query("CIRCLE")) == 10


class TestLongitudesDePlanilla:
    def test_pilar_corto_avisa(self, tmp_path):
        p = tmp_path / "c.dxf"
        render_column_rebar_detail(ColumnRebarDetail(
            "C", 500, 500, 3000, longitudinal=[ColumnRebarBar("A", 25, 0.10, 8)]), p)
        assert any("REVISAR" in t and "0.10" in t for t in _textos(p))

    def test_zapata_corta_avisa(self, tmp_path):
        p = tmp_path / "z.dxf"
        render_footing_rebar_detail(FootingRebarDetail(
            "Z", 2000, 4000, 500, 75, bottom_y=ColumnRebarBar("Y", 16, 1.85, 10)), p)
        assert any("REVISAR" in t for t in _textos(p))

    def test_longitud_suficiente_no_avisa(self, tmp_path):
        p = tmp_path / "c.dxf"
        render_column_rebar_detail(ColumnRebarDetail(
            "C", 500, 500, 3000, longitudinal=[ColumnRebarBar("A", 25, 3.0, 8)]), p)
        assert not any("REVISAR" in t for t in _textos(p))


class TestUnidades:
    def test_todos_los_dibujos_declaran_milimetros(self, tmp_path):
        ColumnDetail(b=450, h=450).draw(str(tmp_path / "a.dxf"))
        FrameElevationDetail().draw_elevation(str(tmp_path / "b.dxf"))
        ColumnScheduleDrawer(["P"], ["1"], {}).render_to_file(tmp_path / "c.dxf")
        d = build_rectangular_section_design("S", 300, 500, 40, 2, 2, 20, 8, 150)
        draw_section_dxf(d, str(tmp_path / "d.dxf"))
        for f in sorted(tmp_path.glob("*.dxf")):
            assert ezdxf.readfile(str(f)).header["$INSUNITS"] == MM, f.name

    def test_cota_vertical_mide_el_espesor(self, tmp_path):
        p = tmp_path / "w.dxf"
        WallDetail(Lw=4000, tw=250).draw(str(p))
        medidas = sorted(round(e.get_measurement()) for e in _msp(p).query("DIMENSION"))
        assert medidas == [250, 4000]


class TestApiNoEscapaDelTemporal:
    @pytest.mark.parametrize("ruta", ["column", "beam", "wall"])
    @pytest.mark.parametrize("relativa", [False, True])
    def test_label_con_ruta(self, tmp_path, monkeypatch, ruta, relativa):
        pytest.importorskip("fastapi")
        from fastapi.testclient import TestClient
        from rebardxf.api import app as modulo

        base = tmp_path / "tmp"
        base.mkdir()
        monkeypatch.setattr(modulo.tempfile, "mkdtemp", lambda: str(base))
        label = "../ESCAPE" if relativa else str(tmp_path / "ESCAPE")
        r = TestClient(modulo.app).post(f"/api/drawings/{ruta}", json={"label": label})
        assert r.status_code == 200
        assert not (tmp_path / "ESCAPE.dxf").exists()
        assert Path(r.json()["path"]).parent == base.resolve()
        assert r.json()["label"] == label


class TestAnclajeEnNudo:
    def test_barras_de_viga_entran_en_los_pilares(self, tmp_path):
        p = tmp_path / "f.dxf"
        FrameElevationDetail(bays=[5000, 6000], stories=[3500], col_width=400, cover=40,
                             beam_height=500).draw_elevation(str(p))
        _, h = _barras_v_h(p)
        tramos = sorted({tuple(sorted((e.dxf.start.x, e.dxf.end.x))) for e in h})
        # extremos: cara exterior del pilar menos recubrimiento; nudo interior: continuas
        assert tramos == [(-160, 5000), (5000, 11160)]


class TestDoblado:
    def test_180_no_da_longitud_absurda(self):
        with pytest.raises(ValueError, match="180"):
            cut_length_from_outside([1000, 200], [180], 64, 16)

    def test_cola_a_135_es_tangente_al_arco(self):
        # la barra avanza a 0 grados y dobla 135: la cola sale a 135 grados
        a, b = hook_135(500, 16, bar=16)[-2:]
        assert math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) == pytest.approx(135)
        assert math.dist(a, b) == pytest.approx(96)   # 6db
