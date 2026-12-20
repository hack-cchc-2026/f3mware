"""Genera los dos planes de abastecimiento de ejemplo (inventados) para probar a Chuzo.
   · plan_abastecimiento_edificio.xlsx  → va con la carta de plantilla_carta_gantt.xlsx (inicio 01-03-2027)
   · plan_abastecimiento_colector.xlsx  → va con carta_gantt_colector.pdf (inicio 06-06-2022)
Uso:  python ejemplos/crear_planes_ejemplo.py
"""
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

CAB = ["Material", "Unidad", "Frente", "Cantidad total", "Stock actual", "Fecha de entrega", "Cantidad entrega", "Proveedor",
       "Plazo de reposición (días)", "Responsable"]

# (material, unidad, frente, total, stock, plazo, responsable, proveedor, [(día de obra, cantidad), ...])
EDIFICIO = (date(2027, 3, 1), [
    ("Fierro A630", "kg", "Obra gruesa", 45000, 6000, 7, "Luis Morales", "Gerdau Aza", [(12, 18000), (26, 21000)]),
    ("Hormigón H25", "m3", "Obra gruesa", 300, 40, 3, "Luis Morales", "Melón Hormigones", [(5, 70), (12, 70), (19, 70), (26, 70)]),
    ("Cañería de cobre 1\"", "m", "Instalaciones", 750, 300, 10, "Carla Vega", "Sodimac Pro", [(24, 450)]),
    ("Plancha yeso-cartón ST 15 mm", "un", "Tabiquería", 1500, 900, 5, "Jorge Muñoz", "Volcán", [(25, 600)]),
    ("Cerámica piso 45x45", "m2", "Terminaciones", 900, 0, 6, "Ana Rojas", "Cerámicas Cordillera", [(20, 450), (40, 450)]),
])
COLECTOR = (date(2022, 6, 6), [
    ("Petróleo diésel", "L", "Excavación con equipo mecánico", 4000, 800, 2, "", "Copec Empresas", [(9, 1500), (22, 1700)]),
    ("Arena para sello", "m3", "Colocación sello de arena de 5 cm", 150, 40, 3, "", "Áridos del Maipo", [(15, 110)]),
    ("Tubería PVC Ø250 mm", "m", "Instalación tuberias de 10\"", 600, 120, 10, "", "Tigre Chile", [(19, 480)]),
    ("Cámara de inspección prefabricada", "un", "Instalación de cámara de inspección tipo B", 10, 2, 12, "", "Prefabricados Sur", [(22, 8)]),
    ("Material seleccionado", "m3", "Colocación material seleccionado", 1200, 300, 4, "", "Áridos del Maipo", [(24, 900)]),
    ("Base granular CBR 80", "m3", "Reposición de base granular", 800, 0, 5, "", "Áridos del Maipo", [(35, 800)]),
    ("Hormigón H30", "m3", "Reposición carpeta de rodado de hormigón", 500, 50, 3, "", "Melón Hormigones", [(40, 250), (43, 200)]),
])


def escribir(ruta: Path, inicio: date, filas):
    wb = Workbook(); ws = wb.active; ws.title = "Plan de abastecimiento"
    ws.append(CAB)
    for mat, un, fr, total, stock, plazo, resp, prov, ents in filas:
        for k, (dia, cant) in enumerate(ents):
            f = (inicio + timedelta(days=dia - 1)).strftime("%d-%m-%Y")
            if k == 0:
                ws.append([mat, un, fr, total, stock, f, cant, prov, plazo, resp])
            else:
                ws.append([None, None, None, None, None, f, cant, None, None, None])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F2630")
    for col, w in zip("ABCDEFGHIJ", (34, 9, 40, 14, 12, 16, 16, 22, 24, 16)):
        ws.column_dimensions[col].width = w
    wb.save(ruta)


if __name__ == "__main__":
    aqui = Path(__file__).parent
    escribir(aqui / "plan_abastecimiento_edificio.xlsx", *EDIFICIO)
    escribir(aqui / "plan_abastecimiento_colector.xlsx", *COLECTOR)
    print("Listo:", *(p.name for p in sorted(aqui.glob("plan_abastecimiento_*.xlsx"))))
