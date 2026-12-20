"""
Importa una carta Gantt en Excel como proyecto de FaenApp.

    python importar_gantt.py --plantilla                      # crea plantilla_carta_gantt.xlsx con un ejemplo
    python importar_gantt.py mi_gantt.xlsx "Edificio Central" --inicio 2027-03-01
    python importar_gantt.py mi_gantt.xlsx "Edificio Central" --inicio 2027-03-01 --dia 20   # simula 19 días de historial

Columnas del Excel (una fila por tarea; los nombres aceptan variantes):
    Piso | Frente | Tarea | Días | Personas | Jefe de Terreno | Costo diario
  · Piso     sector donde se hace la tarea (Piso 1, Piso 2… Casa 1…). El orden de aparición es el orden de la obra, de abajo hacia arriba.
  · Frente   oficio o cuadrilla (Obra gruesa, Instalaciones…). El orden de aparición es el orden en que entran a cada piso.
  · Personas, Jefe de Terreno y Costo diario se leen de la primera fila de cada frente (el resto puede ir vacío).
El jefe de terreno se asigna al frente solo si ya existe como usuario en FaenApp (mismo nombre).
"""
from __future__ import annotations

import argparse
import io
import re
import sys
import unicodedata
from collections import OrderedDict
from datetime import date

import almacen

ALIAS = {
    "piso": ("piso", "sector", "nivel", "ubicacion", "planta", "casa", "torre", "etapa"),
    "frente": ("frente", "oficio", "cuadrilla", "especialidad", "partida", "fase", "frente de trabajo", "area", "equipo", "equipo responsable"),
    "tarea": ("tarea", "actividad", "descripcion", "nombre", "nombre de tarea", "nombre de la tarea", "task"),
    "dias": ("dias", "duracion", "dur", "dias plan", "duracion dias", "duracion (dias)", "plazo"),
    "inicio": ("inicio", "fecha de inicio", "fecha inicio", "comienzo", "start", "desde"),
    "fin": ("fin", "fecha de finalizacion", "fecha fin", "fecha de termino", "termino", "finalizacion", "end", "hasta"),
    "personas": ("personas", "dotacion", "gente", "trabajadores"),
    "capataz": ("capataz", "jefe de terreno", "responsable", "encargado", "jefe de frente", "propietario"),
    "costo": ("costo diario", "costo", "costo dia", "costo por dia"),
}
DIAS_POR_DEFECTO = 2
SECTOR_UNICO = "Obra"


def _n(t) -> str:
    t = unicodedata.normalize("NFD", str(t or "").strip().lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def _fecha(v):
    from datetime import datetime
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    t = str(v or "").strip()[:10]
    for f in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d/%m/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(t, f).date()
        except ValueError:
            pass
    return None


def _num(v):
    try:
        return float(str(v).replace(",", ".").strip().split()[0])
    except (TypeError, ValueError, IndexError):
        return None


def _mapear(filas: list[list]) -> tuple[int, dict] | None:
    """Busca la fila de encabezados: la que reconoce más columnas (y tiene tarea + frente/piso/fase)."""
    mejor = None
    for i, f in enumerate(filas[:25]):
        mapa = {}
        for j, v in enumerate(f):
            nv = _n(v)
            for k, alias in ALIAS.items():
                if nv in alias and k not in mapa and j not in mapa.values():
                    mapa[k] = j
        if "tarea" in mapa and ("frente" in mapa or "piso" in mapa) and (mejor is None or len(mapa) > len(mejor[1])):
            mejor = (i, mapa)
    return mejor


def _filas_tabla(filas: list[list]) -> tuple[list[dict], list[str], dict] | None:
    cab = _mapear(filas)
    if not cab:
        return None
    i0, mapa = cab
    avisos: list[str] = []
    out = []
    sin_dur = 0
    for n, f in enumerate(filas[i0 + 1:], i0 + 2):
        g = lambda k: f[mapa[k]] if k in mapa and mapa[k] < len(f) else None  # noqa: E731
        tarea = str(g("tarea") or "").strip()
        if not tarea:
            continue
        frente = str(g("frente") or "").strip() or ("General" if "frente" not in mapa else "")
        if not frente:
            avisos.append(f"Fila {n}: «{tarea}» no tiene frente/fase; se ignoró.")
            continue
        piso = str(g("piso") or "").strip() if "piso" in mapa else SECTOR_UNICO
        if not piso:
            avisos.append(f"Fila {n}: «{tarea}» no tiene piso; se ignoró.")
            continue
        dias = _num(g("dias")) if "dias" in mapa else None
        if dias is None:
            ini, fin = _fecha(g("inicio")), _fecha(g("fin"))
            if ini and fin and fin >= ini:
                dias = (fin - ini).days + 1
        if dias is None:
            sin_dur += 1
            dias = DIAS_POR_DEFECTO
        out.append({"piso": piso, "frente": frente, "tarea": tarea, "dias": max(0.5, dias), "personas": g("personas"),
                    "capataz": str(g("capataz") or "").strip(), "costo": g("costo")})
    if sin_dur:
        avisos.append(f"{sin_dur} tarea(s) no traen duración (ni fechas de inicio y fin): asumí {DIAS_POR_DEFECTO} días cada una. Edita la columna «Días» si quieres precisión.")
    if "piso" not in mapa:
        avisos.append(f"El archivo no tiene columna de piso/sector: las tareas quedaron en un solo sector («{SECTOR_UNICO}») y los frentes (fases) corren uno tras otro.")
    if "frente" not in mapa:
        avisos.append("El archivo no tiene columna de frente/fase/oficio: todo quedó en un solo frente «General».")
    return out, avisos, mapa


def _tablas_excel(ruta) -> list[tuple[str, list[list]]]:
    from openpyxl import load_workbook
    wb = load_workbook(ruta, data_only=True)
    return [(ws.title, [list(r) for r in ws.iter_rows(values_only=True)]) for ws in wb.worksheets]


def _tablas_pdf(ruta) -> list[tuple[str, list[list]]]:
    import pdfplumber
    tablas: list[tuple[str, list[list]]] = []
    texto: list[str] = []
    with pdfplumber.open(ruta) as pdf:
        for k, pag in enumerate(pdf.pages, 1):
            for t in pag.extract_tables() or []:
                tablas.append((f"página {k}", [[(c or "").replace("\n", " ").strip() for c in fila] for fila in t]))
            texto.append(pag.extract_text() or "")
    # Si la misma tabla sigue en varias páginas (con encabezado solo en la primera), se pegan todas.
    if len(tablas) > 1:
        tablas.append(("todas las páginas", [fila for _, t in tablas for fila in t]))
    if not tablas:  # sin tablas: texto plano, «Actividad … 5 días» bajo títulos
        filas, frente = [["Frente", "Tarea", "Días"]], "General"
        for l in "\n".join(texto).splitlines():
            l = l.strip()
            m = re.match(r"^(.*?)[\s.:-]+(\d+(?:[.,]\d+)?)\s*(?:d[ií]as?|d)\b", l, re.I)
            if m and m.group(1).strip():
                filas.append([frente, m.group(1).strip(" -•·"), m.group(2)])
            elif l and len(l) < 60 and not re.search(r"\d{2,}", l):
                frente = l.strip(" :-")
        tablas.append(("texto del PDF", filas))
    return tablas


# ---------------------------------------------------------------------------
# Formato estándar «Microsoft Project»: Id · EDT · Nombre de tarea · Duración · Comienzo · Fin · Predecesoras · Recursos
# ---------------------------------------------------------------------------

COLUMNAS_PROJECT = ("Id", "EDT", "Nombre de tarea", "Duración", "Comienzo", "Fin", "Predecesoras", "Nombres de los recursos")
_FECHA_P = r"(?:\w{3}\.? )?(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})"
_LINEA_P = re.compile(rf"^(\d+)\s+(\S+)\s+(.*?)\s*(\d+(?:[.,]\d+)?)\s*(?:d[ií]as?|days?|d)\s+{_FECHA_P}\s+{_FECHA_P}\s*(.*)$", re.I)
_SECTOR = re.compile(r"^(.*?)[\s:-]*(?:(piso|nivel|tramo|casa|torre|sector|etapa|planta)\s*)?(\d+)\s*$", re.I)
_GRUPO = re.compile(r"\s*\(\s*(?:grupo|cuadrilla|equipo|frente)\s*\d*\s*\)|\s+(?:grupo|cuadrilla)\s*\d+\b", re.I)


def _num_dur(t) -> float | None:
    m = re.match(r"\s*(\d+(?:[.,]\d+)?)", str(t or ""))
    return float(m.group(1).replace(",", ".")) if m else None


def _tareas_project_pdf(ruta) -> list[dict]:
    import pdfplumber
    out: list[dict] = []
    with pdfplumber.open(ruta) as pdf:
        for pg in pdf.pages:
            for l in (pg.extract_text() or "").splitlines():
                l = l.strip()
                m = _LINEA_P.match(l)
                if m:
                    out.append({"id": int(m[1]), "edt": m[2], "nombre": m[3].strip(), "dias": _num_dur(m[4]), "ini": m[5], "fin": m[6],
                                "recursos": ""})
                elif out and re.match(r"^(\d{1,3})(?:\s+d[ií]as?[;\s].*)?$", l):
                    out[-1]["nombre"] += " " + re.match(r"^(\d{1,3})", l).group(1)   # número de tramo que bajó de línea
                elif out and re.fullmatch(r"[\wÁÉÍÓÚáéíóúñÑ()ºª. -]{1,30}", l) and not re.match(
                        r"^(Id|tarea|Tarea|solo|Proyecto|Fecha|P[aá]gina|Resumen|Hito|Divisi|[a-z]{3} '\d\d|\d{2}( \d{2})+$)", l):
                    out[-1]["nombre"] += " " + l          # el nombre seguía en la línea de abajo (p. ej. el número de tramo)
    return out


def _tareas_project_excel(tablas) -> list[dict]:
    for _, filas in tablas:
        for i, f in enumerate(filas[:25]):
            nf = [_n(c) for c in f]
            if "nombre de tarea" in nf and any(x in nf for x in ("duracion", "comienzo", "fin")):
                col = {k: nf.index(k) for k in ("id", "edt", "nombre de tarea", "duracion", "comienzo", "fin", "nombres de los recursos") if k in nf}
                out = []
                for r in filas[i + 1:]:
                    nombre = str(r[col["nombre de tarea"]] or "").strip() if col["nombre de tarea"] < len(r) else ""
                    if not nombre:
                        continue
                    g = lambda k: r[col[k]] if k in col and col[k] < len(r) else None  # noqa: E731
                    out.append({"id": g("id"), "edt": str(g("edt") or "").strip(), "nombre": nombre, "dias": _num_dur(g("duracion")),
                                "ini": g("comienzo"), "fin": g("fin"), "recursos": str(g("nombres de los recursos") or "").strip()})
                if out and any(t["edt"] for t in out):
                    return out
    return []


def _desde_project(tareas: list[dict]) -> tuple[list[dict], list[str]] | None:
    """Convierte las tareas de un Project (con EDT) en filas Piso/Frente/Tarea/Días.
    Cada resumen con subtareas numeradas («… Grupo1 3») es un frente; el número es el tramo/piso.
    Los hitos (0 días) y las actividades que no se repiten por tramo se dejan fuera y se avisan."""
    tareas = [t for t in tareas if t["edt"]]
    for t in tareas:
        if t["dias"] is None:
            t["dias"] = 0.0      # los resúmenes de Excel suelen venir sin duración
    if len(tareas) < 3:
        return None
    for t in tareas:
        t["nivel"] = t["edt"].count(".")
    for i, t in enumerate(tareas):
        t["hoja"] = not (i + 1 < len(tareas) and tareas[i + 1]["nivel"] > t["nivel"])
        k = i - 1
        while k >= 0 and tareas[k]["nivel"] >= t["nivel"]:
            k -= 1
        t["padre"] = tareas[k] if k >= 0 else None
    hojas = [t for t in tareas if t["hoja"] and t["dias"] > 0]
    numeradas = [t for t in hojas if _SECTOR.match(t["nombre"])]
    avisos: list[str] = []
    hitos = sum(1 for t in tareas if t["hoja"] and t["dias"] == 0)
    if hitos:
        avisos.append(f"Dejé fuera {hitos} hito(s) de 0 días (Comienzo/Fin de actividad).")
    filas: list[dict] = []
    fuera: list[str] = []
    ritmico = len(numeradas) >= max(3, len(hojas) // 2)
    for t in hojas:
        m = _SECTOR.match(t["nombre"])
        padre = t["padre"]
        base = (padre["nombre"] if padre and padre["nivel"] >= 1 else m.group(1) if m else t["nombre"])
        frente = re.sub(r"\s+", " ", _GRUPO.sub("", base)).strip(" -:") or "General"
        if ritmico:
            if not m or not padre or padre["nivel"] < 1:
                fuera.append(t["nombre"])
                continue
            sector = f"{(m.group(2) or 'Tramo').capitalize()} {int(m.group(3))}"
            tarea = frente
        else:
            sector, tarea = SECTOR_UNICO, t["nombre"]
        filas.append({"piso": sector, "frente": frente, "tarea": tarea, "dias": max(0.5, t["dias"]), "personas": None,
                      "capataz": t.get("recursos") or "", "costo": None})
    if fuera:
        avisos.append("No se repiten por tramo, así que quedaron fuera del edificio: " + ", ".join(dict.fromkeys(fuera))[:160] + ".")
    if not filas:
        return None
    if ritmico:   # los sectores en orden numérico; los frentes, en el orden en que aparecen en el archivo
        filas.sort(key=lambda f: int(re.search(r"(\d+)$", f["piso"]).group(1)))
        grupos = [t for t in tareas if re.search(r"\(\s*(grupo|cuadrilla)", t["nombre"], re.I) and not t["hoja"]]
        if grupos:
            avisos.append(f"Junté los grupos/cuadrillas de cada actividad en un solo frente ({len(grupos)} resúmenes con «Grupo»).")
    else:
        avisos.append(f"No encontré tramos numerados: todo quedó en un sector («{SECTOR_UNICO}») y cada resumen es un frente.")
    return filas, avisos


def leer_filas(ruta) -> tuple[list[dict], list[str]]:
    """Lee un .xlsx o un .pdf (ruta o BytesIO). Reconoce el formato estándar de Microsoft Project y también tablas simples
    (Piso, Frente, Tarea, Días). Prueba todas las hojas/tablas y se queda con la que da más tareas."""
    es_pdf = False
    if hasattr(ruta, "read"):
        datos = ruta.read(); es_pdf = datos[:5] == b"%PDF-"; ruta = io.BytesIO(datos)
    else:
        es_pdf = str(ruta).lower().endswith(".pdf")
    try:
        if es_pdf:
            tp = _tareas_project_pdf(ruta)
            if hasattr(ruta, "seek"):
                ruta.seek(0)
        else:
            tablas = _tablas_excel(ruta)
            tp = _tareas_project_excel(tablas)
    except Exception as e:  # archivo corrupto o formato no soportado
        raise ValueError(f"No pude abrir el archivo ({'PDF' if es_pdf else 'Excel'}): {e}") from None
    r = _desde_project(tp) if tp else None
    if r:
        return r[0], ["Formato Microsoft Project reconocido (" + str(len(tp)) + " filas)."] + r[1]
    try:
        tablas = _tablas_pdf(ruta) if es_pdf else tablas
    except Exception as e:
        raise ValueError(f"No pude abrir el archivo (PDF): {e}") from None
    mejor, vistos = None, []
    for nombre, filas in tablas:
        r = _filas_tabla(filas)
        if r and r[0] and (mejor is None or len(r[0]) > len(mejor[1][0])):
            mejor = (nombre, r)
        elif not r:
            for f in filas[:25]:
                vistos += [str(c).strip() for c in f if c not in (None, "")][:8]
                if vistos:
                    break
    if not mejor:
        det = f" Encabezados que vi: {', '.join(dict.fromkeys(vistos))[:200]}." if vistos else ""
        raise ValueError("No encontré una tabla de tareas. Necesito al menos una columna «Tarea» (o Actividad) y una de Frente, Fase u Oficio "
                         "(idealmente también Piso y Días, o fechas de inicio y fin)." + det)
    nombre, (out, avisos, mapa) = mejor
    if len(tablas) > 1:
        avisos.insert(0, f"Usé «{nombre}» ({len(out)} tareas).")
    return out, avisos


def construir(filas: list[dict], nombre: str, inicio: str, dia: int = 1, jefe_email: str = "jefe@faenapp.cl",
              gastos_generales: int = 1_000_000, multa: int = 1_500_000) -> tuple[dict, list[str]]:
    avisos: list[str] = []
    sectores = list(OrderedDict.fromkeys(f["piso"] for f in filas))
    frentes_ids = list(OrderedDict.fromkeys(f["frente"] for f in filas))
    frentes = []
    equipo = []
    jefe = almacen.usuario_por_email(jefe_email)
    if jefe:
        equipo.append({"usuario": jefe["id"], "rol": "jefe", "frente": None})
    else:
        avisos.append(f"No existe el usuario {jefe_email}: el proyecto quedó sin Administrador de Obra.")
    for k, fn in enumerate(frentes_ids, 1):
        fid = f"F{k}"
        fl = [f for f in filas if f["frente"] == fn]
        por_sector = {s: [f for f in fl if f["piso"] == s] for s in sectores}
        faltan = [s for s, l in por_sector.items() if not l]
        if faltan:
            avisos.append(f"El frente «{fn}» no tiene tareas en: {', '.join(faltan)}. FaenApp asume que cada frente pasa por todos los pisos.")
        tareas: OrderedDict[str, list[float]] = OrderedDict()
        for f in fl:
            tareas.setdefault(f["tarea"], []).append(f["dias"])
        medias = {t: sum(v) / len(v) for t, v in tareas.items()}
        plan = max(1, round(sum(sum(f["dias"] for f in l) for l in por_sector.values() if l) / max(1, len([l for l in por_sector.values() if l]))))
        total = sum(medias.values())
        pesos = [max(1, round(100 * m / total)) for m in medias.values()]
        pers = next((int(f["personas"]) for f in fl if f["personas"] not in (None, "")), 6)
        costo = next((int(f["costo"]) for f in fl if f["costo"] not in (None, "")), pers * 45_000)
        cap = next((f["capataz"] for f in fl if f["capataz"]), "Sin capataz")
        frentes.append({
            "id": fid, "nombre": fn, "capataz": cap, "dias_plan_por_sector": plan, "dotacion": pers, "costo_diario": costo,
            "tareas": [{"id": f"{fid}-{i}", "nombre": t, "peso": w} for i, (t, w) in enumerate(zip(tareas, pesos), 1)],
            "refuerzo": {"descripcion": f"una cuadrilla de refuerzo para {fn.lower()}", "costo_diario": round(costo * 0.3),
                         "aumento_ritmo_pct": 30},
            "ritmo_real_demo": 1 / plan,   # solo la demo («siguiente día»): avanza exactamente al ritmo del plan
        })
        u = almacen.usuario_por_nombre(cap) if cap != "Sin capataz" else None
        if u:
            equipo.append({"usuario": u["id"], "rol": "capataz", "frente": fid})
        elif cap != "Sin capataz":
            avisos.append(f"El jefe de terreno «{cap}» no existe como usuario: invítalo desde el proyecto para que pueda cerrar el día de «{fn}».")
    pid = re.sub(r"[^a-z0-9]+", "-", _n(nombre)).strip("-")[:60] or "proyecto"
    p = almacen._proyecto(pid, nombre, sectores, frentes, inicio, dia, gastos_generales, multa, equipo)
    import prevencion
    prevencion.migrar(p)
    return p, avisos


def plantilla(ruta: str = "plantilla_carta_gantt.xlsx") -> str:
    """Plantilla estándar con las columnas de Microsoft Project (Id, EDT, Nombre de tarea, Duración, Comienzo, Fin,
    Predecesoras, Nombres de los recursos). Cada resumen es un frente; cada subtarea «… Piso N» es un tramo."""
    from datetime import timedelta
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook(); ws = wb.active; ws.title = "Carta Gantt"
    ws.append(list(COLUMNAS_PROJECT))
    frentes = [("Obra gruesa", "Luis Morales", [6, 6, 6, 6, 6]), ("Instalaciones", "Carla Vega", [5, 5, 5, 5, 5]),
               ("Tabiquería", "Jorge Muñoz", [5, 5, 5, 5, 5]), ("Terminaciones", "Ana Rojas", [6, 6, 6, 6, 6])]
    f0 = date(2027, 3, 1)
    fin: dict = {}
    fila = 1; ws.append([1, "P", "Edificio de ejemplo", None, None, None, None, None]); raiz = 1
    for fi, (fn, cap, dur) in enumerate(frentes, 1):
        fila += 1; ws.append([fila, f"P.{fi}", fn, None, None, None, None, None]); id_res = fila
        for s_, d in enumerate(dur, 1):
            ini = max(fin.get((fi, s_ - 1), f0), fin.get((fi - 1, s_), f0)) + (timedelta(days=1) if (fi, s_ - 1) in fin or (fi - 1, s_) in fin else timedelta(0))
            fin[(fi, s_)] = ini + timedelta(days=d - 1)
            fila += 1
            ws.append([fila, f"P.{fi}.{s_}", f"{fn} Piso {s_}", f"{d} días", ini.strftime("%d-%m-%y"), fin[(fi, s_)].strftime("%d-%m-%y"), "", cap])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F2630")
    for r in ws.iter_rows(min_row=2):
        if r[3].value is None:
            for c in r:
                c.font = Font(bold=True)
    for col, w in zip("ABCDEFGH", (6, 10, 34, 12, 12, 12, 16, 22)):
        ws.column_dimensions[col].width = w
    ws2 = wb.create_sheet("Instrucciones")
    for l in ["Formato estándar: las mismas columnas que exporta Microsoft Project (Excel o PDF): Id, EDT, Nombre de tarea, Duración, Comienzo, Fin, Predecesoras.",
              "EDT arma la jerarquía: «P.1» es un resumen (un frente) y «P.1.3» una subtarea de ese frente.",
              "Cada subtarea termina en el número del piso o tramo: «Obra gruesa Piso 3», «Excavación Tramo 7». Ese número ordena el edificio.",
              "Si una actividad tiene Grupo1 y Grupo2, FaenApp las junta en un solo frente. Los hitos (0 días) se omiten.",
              "«Nombres de los recursos» (opcional) = jefe de terreno del frente; debe existir como usuario en FaenApp (mismo nombre).",
              "También se aceptan tablas simples con Piso, Frente, Tarea y Días."]:
        ws2.append([l])
    ws2.column_dimensions["A"].width = 120
    wb.save(ruta)
    return ruta


def main() -> None:
    ap = argparse.ArgumentParser(description="Importa una carta Gantt (Excel) como proyecto de FaenApp")
    ap.add_argument("excel", nargs="?"); ap.add_argument("nombre", nargs="?")
    ap.add_argument("--inicio", default=str(date.today())); ap.add_argument("--dia", type=int, default=1,
                    help="día de obra de hoy; con 20 se simulan 19 días de historial para probar")
    ap.add_argument("--jefe", default="jefe@faenapp.cl"); ap.add_argument("--plantilla", action="store_true")
    ap.add_argument("--gg", type=int, default=1_000_000, help="gastos generales diarios"); ap.add_argument("--multa", type=int, default=1_500_000)
    a = ap.parse_args()
    if a.plantilla:
        print("Plantilla creada:", plantilla()); return
    if not (a.excel and a.nombre):
        ap.error("Indica el Excel y el nombre del proyecto (o usa --plantilla).")
    almacen.iniciar()
    filas, av1 = leer_filas(a.excel)
    with almacen.BLOQUEO:
        p, av2 = construir(filas, a.nombre, a.inicio, a.dia, a.jefe, a.gg, a.multa)
        almacen.guardar(p)
    for x in av1 + av2:
        print("⚠", x)
    print(f"✔ Proyecto «{p['nombre']}» creado: {len(p['sectores'])} pisos × {len(p['frentes'])} frentes, id {p['id']}. Reinicia la página y ábrelo.")


if __name__ == "__main__":
    sys.exit(main())
