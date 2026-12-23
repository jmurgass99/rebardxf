# Changelog

## Sin publicar

Correcciones de la auditoría. **Cambian los planos generados**: vuelve a generar los anteriores.

- Pilares: un cuadrado con 8, 12, 16 o 20 barras lleva las mismas en cada cara (antes 8Ø20 salía 4+4, sin intermedias arriba ni abajo). El cuadro de pilares usa el mismo reparto (`bar_layout.py`).
- Diámetros mezclados en pilar y viga: cada barra con el suyo y rótulo «4Ø25+4Ø16» (antes «8Ø25»).
- Zapatas: `As_x` se dibuja paralela a X y se reparte a lo largo de L (antes, al revés), también en el despiece. Rótulo con dirección.
- Zapatas: sin armadura mínima el estado es `REQUIERE_REVISION`. Con EC2 hacen falta fck y fyk.
- Zapatas: nuevas comprobaciones de flexión, cortante, punzonamiento y anclaje recto (ACI 318-19 y EC2) en `footing_check.py`. **`CALCULADO_CUMPLE` las exige**: hay que dar `N_u_kN`, `M_u_kNm`, `col_x_mm`, `col_y_mm`, `fc` y `Fy`; sin ellos el estado pasa a `NO_CALCULADO`, aunque la parrilla se dibuja igual. El plano rotula el resultado y `schedule_table` añade `checks`.
- Los DXF declaran milímetros en `$INSUNITS` (antes metros). Las cotas verticales miden su longitud (antes 0).
- API: `label` ya no puede escribir fuera de la carpeta temporal.
- Alzado de pórtico: las barras de viga entran en los nudos.
- Rótulos del cerco del pilar (`s_stirrup`) y del armado de la viga; aviso si una barra de la planilla no cubre el tramo dibujado.
- `bend_deduction` rechaza dobleces de 180° o más; la cola de `hook_135` sale tangente al arco.

## 1.2.0 — 2026-11-01

Correcciones encontradas al ejecutar los casos de uso del README.

- `ColumnDetail`: el reparto perimetral de barras usaba n_h = (total − 4·(n_b − 2))//2, que solo cuadra cuando hay dos barras por cara horizontal; con 12, 14 o 16 barras faltaban 2–4 posiciones y se rellenaban repitiendo la última, de modo que el DXF dibujaba círculos superpuestos en una esquina (12Ø20 se veía como 10 barras) mientras el rótulo y A_s decían 12. Ahora 2·n_b + 2·(n_h − 2) = total; un total impar repite una posición y lo dice el docstring.
- `export.save_dxf`: el parámetro `dxfversion` se validaba y se ignoraba (el bloque de fijación era un `pass`): el fichero salía siempre con la versión del documento. Ahora se asigna `doc.dxfversion` antes de guardar y el fichero releído tiene la versión pedida (R2000…R2018).
- Versión única: `pyproject.toml` decía 1.0.0, `__version__` 1.1.0 y la API 1.2.0; ahora 1.2.0 en los tres sitios. Descripción y keywords del paquete.
- Se retira `C-1_section.dxf` de la raíz del repositorio (artefacto generado; `/*.dxf` ya estaba en `.gitignore`).
- Documentado, sin corregir: `FootingData.s_commercial_step_mm` se acepta pero el rótulo redondea al milímetro; `rebar_schedule_block.RebarItem` pesa con 0,00617·d² (0,07 % sobre π/4·7850); `column_rebar_detail` dibuja cuatro barras de esquina en las secciones y una línea por marca en el alzado; `BeamDetail` dibuja cada capa con el diámetro del primer grupo; `SheetTemplate` escribe «v1.0» en el cajetín.
- 25 casos de uso ejecutados en `examples/` (secciones y detalles; planta de cimentación y alzados; despiece, longitudes de corte y cuantías; cuadros, plantillas, capas y escalas; exportación, integraciones, API y estado de cálculo), con su salida en `examples/output/`; `tests/test_examples.py` los ejecuta en CI. README reescrito.

## 1.1.0

Versión publicada como repositorio independiente (origen: RebarDXF del monorepo Structural JM).
