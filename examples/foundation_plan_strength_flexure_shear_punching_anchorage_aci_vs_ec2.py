"""Comprobación resistente de zapatas con carga centrada: flexión, cortante, punzonamiento y anclaje, con ACI 318-19 y EN 1992-1-1.

Cuatro zapatas: una que cumple con cada norma, una que falla a punzonamiento por poco canto y una
pequeña en la que la barra recta no tiene longitud para anclar. El plano rotula el veredicto y el
cuadro trae demanda, capacidad y cociente de cada comprobación.

Ejecutar:  python examples/foundation_plan_strength_flexure_shear_punching_anchorage_aci_vs_ec2.py
"""
import os
from pathlib import Path

from rebardxf import FootingData, FoundationPlan

OUT = Path(os.environ.get("JM_EXAMPLES_OUT_DIR", Path(__file__).resolve().parent / "out"))
OUT.mkdir(parents=True, exist_ok=True)


def main() -> None:
    comun = dict(db=16.0, fc=28.0, Fy=420.0, M_u_kNm=0.0, col_x_mm=400.0, col_y_mm=400.0)
    zapatas = [
        FootingData("Z-ACI", 0.0, 0.0, 2500.0, 2500.0, 600.0, 1200.0, 1200.0, N_u_kN=1500.0, **comun),
        FootingData("Z-EC2", 5000.0, 0.0, 2500.0, 2500.0, 600.0, 1200.0, 1200.0, N_u_kN=1500.0, design_code="EC2", **comun),
        FootingData("Z-FINA", 0.0, 4500.0, 2500.0, 2500.0, 400.0, 1500.0, 1500.0, N_u_kN=1800.0, **comun),
        FootingData("Z-CORTA", 5000.0, 4500.0, 1200.0, 1200.0, 500.0, 1200.0, 1200.0, N_u_kN=400.0, **comun),
    ]
    plan = FoundationPlan(zapatas)
    plan.draw(str(OUT / "planta_resistencia.dxf"))
    for fila in plan.schedule_table():
        print(f"\n{fila['label']}: {fila['status']} ({fila['notes']})")
        for c in fila["checks"]:
            print(f"  {c['name']:30} {c['demand']:8.2f} / {c['capacity']:8.2f} {c['unit']:4} = {c['ratio']:.2f}  {c['reference']} {c['detail']}")


if __name__ == "__main__":
    main()
