"""
Plan de abastecimiento × carta Gantt: predice cuándo se acaba cada material.

Cada material del plan se asocia a un frente. Con la programación actual (la misma que usa el motor, que se mueve
cuando hay atrasos o imprevistos) se calcula cuánto consume el frente cada día de trabajo y, junto con el stock de hoy
y las entregas programadas, se simula el stock día a día. Si en algún momento el stock queda bajo cero, Chuzo avisa:
qué material, cuándo, en qué sector, cuánto falta y hasta cuándo habría que hacer el pedido.

Archivo del plan (Excel o PDF), una fila por entrega:
    Material | Unidad | Frente | Cantidad total | Stock actual | Fecha de entrega | Cantidad entrega | Proveedor |
    Plazo de reposición (días) | Responsable
  · Cantidad total   lo que el frente necesita de ese material en TODA la obra.
  · Stock actual     lo que hay en bodega hoy (se puede actualizar después desde la pantalla).
  · Cantidad total, Stock actual, Proveedor, Plazo y Responsable van en la primera fila de cada material.

Chuzo solo avisa y propone: no hace pedidos ni cambia la programación.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import unicodedata

import prevencion
from motor import cronograma

ALIAS = {
    "material": ("material", "insumo", "producto", "descripcion", "item", "articulo"),
    "unidad": ("unidad", "un", "u m", "um", "unid"),
    "frente": ("frente", "actividad", "partida", "oficio", "frente de trabajo", "fase", "uso"),
    "total": ("cantidad total", "total", "cantidad requerida", "cantidad", "requerido", "cantidad obra"),
    "stock": ("stock actual", "stock", "stock en bodega", "bodega", "existencia", "stock inicial"),
    "fecha": ("fecha de entrega", "fecha entrega", "entrega", "fecha de llegada", "llegada", "fecha"),
    "cant_entrega": ("cantidad entrega", "cantidad de entrega", "cantidad a entregar", "cant entrega", "entrega cantidad"),
    "proveedor": ("proveedor", "vendedor", "empresa"),
    "plazo": ("plazo de reposicion", "plazo reposicion", "plazo de reposicion dias", "plazo de reposicion (dias)", "lead time",
              "plazo de entrega", "plazo"),
    "responsable": ("responsable", "encargado", "comprador"),
}
HORIZONTE = 21          # solo se avisa si el material se acaba dentro de estos días
PLAZO_DEFECTO = 5       # días que demora una reposición si el plan no lo dice


def _n(t) -> str:
    t = unicodedata.normalize("NFD", str(t or "").strip().lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def _num(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    t = re.sub(r"[^\d.,-]", "", str(v))
    if not t:
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    elif "," in t:
        t = t.replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def _fecha(v):
    from importar_gantt import _fecha as f
    return f(v)


def _f(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".") if abs(x) >= 100 else f"{x:.1f}".rstrip("0").rstrip(".").replace(".", ",")


# ---------------------------------------------------------------------------
# Lectura del plan (Excel o PDF)
# ---------------------------------------------------------------------------

def _tablas(ruta) -> list[list[list]]:
    es_pdf = False
    if hasattr(ruta, "read"):
        datos = ruta.read(); es_pdf = datos[:5] == b"%PDF-"; ruta = io.BytesIO(datos)
    else:
        es_pdf = str(ruta).lower().endswith(".pdf")
    if es_pdf:
        import pdfplumber
        out = []
        with pdfplumber.open(ruta) as pdf:
            for pg in pdf.pages:
                for t in pg.extract_tables() or []:
                    out.append([[(c or "").replace("\n", " ").strip() for c in fila] for fila in t])
        if len(out) > 1:
            out.append([fila for t in out for fila in t])
        return out
    from openpyxl import load_workbook
    wb = load_workbook(ruta, data_only=True)
    return [[list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets]


def _cabecera(filas):
    mejor = None
    for i, f in enumerate(filas[:25]):
        mapa: dict[str, int] = {}
        for j, v in enumerate(f):
            nv = _n(v)
            for k, al in ALIAS.items():
                if nv in al and k not in mapa and j not in mapa.values():
                    mapa[k] = j
        if "material" in mapa and ("total" in mapa or "stock" in mapa or "fecha" in mapa) and (mejor is None or len(mapa) > len(mejor[1])):
            mejor = (i, mapa)
    return mejor


def leer(ruta) -> tuple[list[dict], list[str]]:
    """Devuelve (materiales, avisos). Un material por (Material, Frente); las filas siguientes suman entregas."""
    try:
        tablas = _tablas(ruta)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"No pude abrir el archivo: {e}") from None
    mejor = None
    for filas in tablas:
        cab = _cabecera(filas)
        if cab:
            n = sum(1 for r in filas[cab[0] + 1:] if any(c not in (None, "") for c in r))
            if mejor is None or n > mejor[0]:
                mejor = (n, filas, cab)
    if not mejor:
        raise ValueError("No encontré la tabla del plan. Necesito columnas como: Material, Frente, Cantidad total, Stock actual, "
                         "Fecha de entrega, Cantidad entrega.")
    _, filas, (i0, mapa) = mejor
    avisos: list[str] = []
    items: dict[tuple, dict] = {}
    ultimo = None
    for n, r in enumerate(filas[i0 + 1:], i0 + 2):
        g = lambda k: r[mapa[k]] if k in mapa and mapa[k] < len(r) else None  # noqa: E731
        mat = str(g("material") or "").strip()
        if not mat and not ultimo:
            continue
        frente = str(g("frente") or "").strip()
        clave = (_n(mat or ultimo["material"]), _n(frente or ultimo["frente_texto"]))
        if mat or frente:
            it = items.get(clave)
            if not it:
                it = {"material": mat or ultimo["material"], "frente_texto": frente or (ultimo or {}).get("frente_texto", ""),
                      "unidad": str(g("unidad") or "").strip(), "total": None, "stock_actual": None, "proveedor": "",
                      "plazo_reposicion": None, "responsable": "", "entregas": []}
                items[clave] = it
            ultimo = it
        it = ultimo
        for k, campo in (("unidad", "unidad"), ("proveedor", "proveedor"), ("responsable", "responsable")):
            if not it[campo] and g(k):
                it[campo] = str(g(k)).strip()
        for k, campo in (("total", "total"), ("stock", "stock_actual"), ("plazo", "plazo_reposicion")):
            v = _num(g(k))
            if it[campo] is None and v is not None:
                it[campo] = v
        f, c = _fecha(g("fecha")), _num(g("cant_entrega"))
        if g("fecha") not in (None, ""):
            if f is None:
                avisos.append(f"Fila {n}: no entendí la fecha «{g('fecha')}» de {it['material']}; esa entrega se ignoró.")
            elif c is None or c <= 0:
                avisos.append(f"Fila {n}: falta la cantidad de la entrega del {f:%d-%m-%Y} de {it['material']}; se ignoró.")
            else:
                it["entregas"].append({"fecha": f.isoformat(), "cantidad": c, "estado": "programada"})
    out = []
    for it in items.values():
        if it["total"] is None or it["total"] <= 0:
            avisos.append(f"«{it['material']}» no trae «Cantidad total»: sin eso no se puede calcular el consumo; se ignoró.")
            continue
        out.append(it)
    if not out:
        raise ValueError("El plan no tiene materiales con cantidad total.")
    return out, avisos


def vincular(p: dict, items: list[dict]) -> tuple[list[dict], list[str]]:
    """Asocia cada material con un frente del proyecto (por nombre) y arma los registros definitivos."""
    avisos: list[str] = []
    frentes = [(f["id"], _n(f["nombre"])) for f in p["frentes"]]
    out = []
    for k, it in enumerate(items, 1):
        t = _n(it["frente_texto"])
        fid = next((i for i, nom in frentes if t and (t == nom)), None) or next(
            (i for i, nom in frentes if t and (t in nom or nom in t)), None)
        if not fid and t:
            pal = {w for w in re.split(r"\W+", t) if len(w) > 3}
            cand = [(len(pal & {w for w in re.split(r"\W+", nom) if len(w) > 3}), i) for i, nom in frentes]
            cand = [c for c in cand if c[0] > 0]
            fid = max(cand)[1] if cand else None
        if not fid:
            avisos.append(f"«{it['material']}»: no encontré el frente «{it['frente_texto']}» en la carta Gantt; no se puede cruzar y quedó fuera.")
            continue
        out.append({"id": f"A{k}", "material": it["material"], "unidad": it["unidad"] or "un", "frente": fid,
                    "cantidad_total": it["total"], "stock_actual": it["stock_actual"] if it["stock_actual"] is not None else 0.0,
                    "proveedor": it["proveedor"], "responsable": it["responsable"],
                    "plazo_reposicion": int(it["plazo_reposicion"] or PLAZO_DEFECTO), "entregas": it["entregas"],
                    "stock_fecha": prevencion.fecha_de(p, p["dia_actual"]).isoformat()})
        if it["stock_actual"] is None:
            avisos.append(f"«{it['material']}» no trae stock actual: asumí 0. Actualízalo en la pantalla de abastecimiento.")
    return out, avisos


def importar(p: dict, ruta) -> list[str]:
    items, av1 = leer(ruta)
    reg, av2 = vincular(p, items)
    if not reg:
        raise ValueError("Ningún material se pudo asociar a un frente de la carta Gantt. Revisa que la columna Frente use los mismos "
                         "nombres que la carta (" + ", ".join(f["nombre"] for f in p["frentes"]) + ").")
    p["abastecimiento"] = reg
    return av1 + av2


def plantilla(ruta: str = "plantilla_abastecimiento.xlsx", p: dict | None = None) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook(); ws = wb.active; ws.title = "Plan de abastecimiento"
    ws.append(["Material", "Unidad", "Frente", "Cantidad total", "Stock actual", "Fecha de entrega", "Cantidad entrega", "Proveedor",
               "Plazo de reposición (días)", "Responsable"])
    hoy = dt.date.today()
    d = lambda n: (hoy + dt.timedelta(days=n)).strftime("%d-%m-%Y")  # noqa: E731
    fr = [f["nombre"] for f in (p or {}).get("frentes", [])] or ["Obra gruesa", "Instalaciones", "Tabiquería", "Terminaciones"]
    f0, f1, f2 = fr[0], fr[min(1, len(fr) - 1)], fr[min(2, len(fr) - 1)]
    ws.append(["Fierro A630", "kg", f0, 60000, 9500, d(12), 15000, "Gerdau Aza", 7, "Luis Morales"])
    ws.append([None, None, None, None, None, d(25), 20000, None, None, None])
    ws.append(["Hormigón H25", "m3", f0, 450, 0, d(3), 60, "Melón Hormigones", 3, "Luis Morales"])
    ws.append(["Cañería de cobre 1\"", "m", f1, 900, 300, d(30), 600, "Sodimac Pro", 10, "Carla Vega"])
    ws.append(["Plancha yeso-cartón ST 15 mm", "un", f2, 1800, 600, d(10), 400, "Volcán", 5, "Jorge Muñoz"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F2630")
    for col, w in zip("ABCDEFGHIJ", (30, 9, 18, 14, 12, 16, 16, 20, 24, 16)):
        ws.column_dimensions[col].width = w
    ws2 = wb.create_sheet("Instrucciones")
    for l in ["Una fila por entrega. Si un material llega en varias entregas, deja las filas siguientes con solo la fecha y la cantidad.",
              "Frente: el nombre del frente de la carta Gantt donde se usa el material (por ejemplo «Obra gruesa»).",
              "Cantidad total: lo que ese frente necesita en toda la obra. Chuzo la reparte según los días de trabajo de la programación.",
              "Stock actual: lo que hay hoy en bodega. Se puede actualizar después en la pantalla «Abastecimiento».",
              "Plazo de reposición: cuántos días demora un pedido nuevo (sirve para decir «pide antes del …»).",
              "Chuzo cruza este plan con la carta Gantt y avisa cuándo se acabaría cada material. Solo avisa: no hace pedidos."]:
        ws2.append([l])
    ws2.column_dimensions["A"].width = 130
    wb.save(ruta)
    return ruta


# ---------------------------------------------------------------------------
# Predicción
# ---------------------------------------------------------------------------

def simular(p: dict, it: dict, crono: dict | None = None) -> dict:
    """Stock día a día con la programación vigente. Parte del último conteo de bodega (stock_fecha) y llega hasta el fin de obra."""
    crono = crono or cronograma(p)["dias"]
    fid = it["frente"]
    f = next(x for x in p["frentes"] if x["id"] == fid)
    hoy = p["dia_actual"]
    hoy_d = prevencion.fecha_de(p, hoy)
    d0 = max(1, min(hoy, prevencion.dia_de(p, dt.date.fromisoformat(it.get("stock_fecha") or hoy_d.isoformat()))))
    dias_trabajo_total = max(1, len(p["sectores"]) * int(f["dias_plan_por_sector"]))
    tasa = it["cantidad_total"] / dias_trabajo_total
    ent: dict[int, float] = {}
    por_confirmar = []
    for e in it.get("entregas", []):
        if e.get("estado") == "recibida":
            continue
        d = prevencion.dia_de(p, dt.date.fromisoformat(e["fecha"]))
        if d < d0:
            continue
        if d < hoy:
            por_confirmar.append(e)       # ya pasó la fecha y nadie confirmó la recepción: se supone que llegó
        ent[d] = ent.get(d, 0) + float(e["cantidad"])
    ultimo = max((int(k) for k in crono[fid]), default=hoy)
    stock = float(it.get("stock_actual") or 0)
    serie: list[tuple[int, float]] = []
    stock_hoy = stock
    quiebre = sector_q = None
    min_stock = None
    for d in range(d0, ultimo + 1):
        stock += ent.get(d, 0)
        c = crono[fid].get(str(d))
        if c and c["tipo"] in ("real", "proy") and c["sector"]:
            stock -= tasa
        if d == hoy:
            stock_hoy = stock
        if d >= hoy:
            min_stock = stock if min_stock is None else min(min_stock, stock)
            if stock < -1e-6 and quiebre is None:
                quiebre, sector_q = d, (c or {}).get("sector")
        serie.append((d, stock))
    falta = -min_stock if (min_stock is not None and min_stock < 0) else 0.0
    retorno = None
    if quiebre:
        retorno = next((d for d, s_ in serie if d > quiebre and s_ >= 0), None)
    prox = next(({"dia": d, "fecha": prevencion.fecha_de(p, d).isoformat(), "cantidad": ent[d]} for d in sorted(ent) if d >= hoy), None)
    plazo = int(it.get("plazo_reposicion") or PLAZO_DEFECTO)
    res = {"id": it["id"], "material": it["material"], "unidad": it["unidad"], "frente": fid, "frente_nombre": f["nombre"],
           "stock_actual": max(0.0, stock_hoy), "stock_contado": float(it.get("stock_actual") or 0), "tasa_dia": tasa,
           "cobertura_dias": (max(0.0, stock_hoy) / tasa) if tasa > 0 else None, "cantidad_total": it["cantidad_total"],
           "proxima_entrega": prox, "por_confirmar": por_confirmar, "plazo_reposicion": plazo, "responsable": it.get("responsable"),
           "proveedor": it.get("proveedor"), "estado": "ok", "quiebre_dia": None, "falta": round(falta, 1)}
    if quiebre:
        qd = prevencion.fecha_de(p, quiebre)
        res.update(estado="quiebre", quiebre_dia=quiebre, quiebre_fecha=qd.isoformat(), sector=sector_q,
                   dias_sin_material=(retorno - quiebre) if retorno else plazo, retorno_dia=retorno,
                   pedir_antes=(qd - dt.timedelta(days=plazo)).isoformat(),
                   urgente=(qd - dt.timedelta(days=plazo)) <= hoy_d, en_dias=quiebre - hoy)
    res["serie"] = [(d, round(v, 1)) for d, v in serie if d >= hoy]
    return res


def actualizar_stock(p: dict, aid: str, stock: float) -> dict:
    """Conteo físico de bodega hecho hoy: reinicia la base de la predicción."""
    it = next((x for x in p.get("abastecimiento", []) if x["id"] == aid), None)
    if not it:
        raise KeyError(aid)
    hoy_d = prevencion.fecha_de(p, p["dia_actual"])
    it["stock_actual"] = max(0.0, float(stock))
    it["stock_fecha"] = hoy_d.isoformat()
    for e in it.get("entregas", []):
        if dt.date.fromisoformat(e["fecha"]) < hoy_d and e.get("estado") != "recibida":
            e["estado"] = "recibida"
    return it


def estado(p: dict) -> list[dict]:
    items = p.get("abastecimiento", [])
    if not items:
        return []
    crono = cronograma(p)["dias"]
    out = []
    for it in items:
        if it["frente"] in crono:
            out.append(simular(p, it, crono))
    return sorted(out, key=lambda r: (r["estado"] != "quiebre", r.get("quiebre_dia") or 10**6))


def alertas(p: dict) -> list[dict]:
    """Alertas del eje «materiales» por material que se acabaría en los próximos días."""
    out = []
    items = {x["id"]: x for x in p.get("abastecimiento", [])}
    for r in estado(p):
        if r["estado"] != "quiebre" or r["en_dias"] > HORIZONTE:
            continue
        # «ciclo»: cuántas entregas llegan antes del quiebre. Mientras sea el mismo ciclo, la alerta es la misma aunque la
        # programación se mueva (así no se repite el aviso); un nuevo quiebre tras otra entrega sí es una alerta nueva.
        ciclo = sum(1 for e in items[r["id"]].get("entregas", []) if prevencion.dia_de(p, dt.date.fromisoformat(e["fecha"])) < r["quiebre_dia"])
        fq = prevencion.fecha_de(p, r["quiebre_dia"])
        dias = max(1, int(r["dias_sin_material"] or 1))
        ef = prevencion._efecto(p, r["frente"], r["quiebre_dia"], dias, "falta_material")
        pedir = dt.date.fromisoformat(r["pedir_antes"])
        if r["urgente"]:
            sug = (f"Sugerencia: pedir hoy mismo, la reposición demora {r['plazo_reposicion']} día(s) y ya no llega antes del quiebre. "
                   "Evaluar un proveedor más rápido o reprogramar el frente a otro sector mientras tanto.")
        else:
            sug = f"Sugerencia: hacer el pedido a más tardar el {prevencion._dm(pedir)} (la reposición demora {r['plazo_reposicion']} día(s))."
        det = (f"Hay {_f(r['stock_actual'])} {r['unidad']} y {r['frente_nombre']} consume ~{_f(r['tasa_dia'])} {r['unidad']} por día de trabajo. "
               f"Se acabaría el {prevencion._dm(fq)}{' en ' + r['sector'] if r.get('sector') else ''} y faltarían {_f(r['falta'])} {r['unidad']}.")
        if r["proxima_entrega"]:
            pe = r["proxima_entrega"]
            det += f" La próxima entrega ({_f(pe['cantidad'])} {r['unidad']}) llega el {prevencion._dm(dt.date.fromisoformat(pe['fecha']))}."
        else:
            det += " No hay entregas programadas."
        out.append({
            "eje": "suministros", "id": f"abast:{r['id']}:{ciclo}",
            "nivel": "alto" if (r["en_dias"] <= 7 or r["urgente"]) else "medio",
            "titulo": f"Se acabaría {r['material']} el {prevencion._dm(fq)} ({r['frente_nombre']}{', ' + r['sector'] if r.get('sector') else ''})",
            "detalle": det, "consecuencia": prevencion._cons(ef, dias, "falta el material y el frente se detiene"),
            "sugerencia": sug, "frente": r["frente"], "sector": r.get("sector"), "dias": dias, "dia_inicio": r["quiebre_dia"],
            "tipo_imprevisto": "falta_material", "responsable": r.get("responsable"), "suministro": None,
            "dias_entrega": ef["dias_entrega"]})
    return out


def riesgos(p: dict) -> list[dict]:
    """Palitos para la carta Gantt: desde el quiebre hasta que vuelve el material."""
    out = []
    for r in estado(p):
        if r["estado"] != "quiebre" or r["en_dias"] > 45:
            continue
        fin = r["retorno_dia"] or (r["quiebre_dia"] + int(r["dias_sin_material"] or 1))
        pr = 90 if (r["urgente"] or not r["proxima_entrega"]) else 70
        out.append({"id": f"r-abast-{r['id']}", "tipo": "material", "etiqueta": f"se acaba {r['material']}", "ini": r["quiebre_dia"],
                    "fin": fin, "prob": pr, "nivel": "alto" if pr >= 70 else "medio", "frente": r["frente"],
                    "detalle": f"Faltarían {_f(r['falta'])} {r['unidad']} de {r['material']} en {r['frente_nombre']}. "
                               f"Pedir antes del {prevencion._dm(dt.date.fromisoformat(r['pedir_antes']))}."})
    return out


def demo(p: dict) -> list[dict]:
    """Plan de ejemplo para el proyecto de demostración."""
    if p["id"] != "edificio-los-aromos":
        return []
    hoy = prevencion.fecha_de(p, p["dia_actual"])
    iso = lambda n: (hoy + dt.timedelta(days=n)).isoformat()  # noqa: E731
    f = {x["nombre"]: x["id"] for x in p["frentes"]}
    g = lambda n: next((v for k, v in f.items() if n in k.lower()), p["frentes"][0]["id"])  # noqa: E731
    return [
        {"id": "A1", "material": "Fierro A630", "unidad": "kg", "frente": g("obra gruesa"), "cantidad_total": 60000, "stock_actual": 9500,
         "proveedor": "Gerdau Aza", "responsable": "Luis Morales", "plazo_reposicion": 7, "stock_fecha": hoy.isoformat(),
         "entregas": [{"fecha": iso(12), "cantidad": 15000, "estado": "programada"}, {"fecha": iso(25), "cantidad": 20000, "estado": "programada"}]},
        {"id": "A2", "material": "Hormigón H25", "unidad": "m3", "frente": g("obra gruesa"), "cantidad_total": 450, "stock_actual": 60,
         "proveedor": "Melón Hormigones", "responsable": "Luis Morales", "plazo_reposicion": 3, "stock_fecha": hoy.isoformat(),
         "entregas": [{"fecha": iso(5), "cantidad": 120, "estado": "programada"}, {"fecha": iso(12), "cantidad": 120, "estado": "programada"},
                      {"fecha": iso(19), "cantidad": 150, "estado": "programada"}]},
        {"id": "A3", "material": "Planchas yeso-cartón ST 15 mm", "unidad": "un", "frente": g("tabiquer"), "cantidad_total": 1800,
         "stock_actual": 900, "proveedor": "Volcán", "responsable": "Jorge Muñoz", "plazo_reposicion": 5, "stock_fecha": hoy.isoformat(),
         "entregas": [{"fecha": iso(14), "cantidad": 900, "estado": "programada"}]},
    ]
