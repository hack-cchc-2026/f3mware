"""
Prevención de Chuzo: anticipa problemas en tres ejes y los convierte en alertas para revisar.

  1. CLIMA            pronóstico de Open-Meteo (gratis, sin clave), renovado cada semana. Cruza los días de riesgo
                      con lo que cada frente haría esos días y calcula con el motor cuánto movería la entrega.
  2. SUMINISTROS      materiales y subcontratos: entregas que llegan tarde, sin confirmar o sin revisar.
  3. VOZ              el texto transcrito de un audio se clasifica en clima / suministros / otro (ver `clasificar`).

Regla de oro: el código calcula (fechas, días, efecto en la entrega); Chuzo solo propone. Nada cambia la Gantt
sin que el Administrador de Obra lo apruebe.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request

import almacen
from motor import choques, cronograma, estado_actual, proyectar

CACHE_CLIMA = "clima_cache.json"
VIGENCIA_CLIMA_DIAS = 7        # el pronóstico se renueva cada semana
CIUDADES = {"santiago": (-33.4489, -70.6693), "valparaiso": (-33.0472, -71.6127), "concepcion": (-36.8201, -73.0444),
            "antofagasta": (-23.6509, -70.3975), "temuco": (-38.7359, -72.5904), "puerto montt": (-41.4693, -72.9424)}

# Umbrales de referencia (ajústalos con tu prevencionista): no son norma.
UMBRALES = {"lluvia_mm": 2.0, "prob_lluvia": 60, "racha_kmh": 50, "tmin": 3.0, "tmax": 32.0}

# Qué frentes son sensibles a cada riesgo (por palabras en el nombre del frente o de sus tareas).
SENSIBLE = {
    "lluvia": ("hormigon", "fundaci", "excavaci", "estructura", "obra gruesa", "techumbre", "losa", "muros", "enfierr"),
    "viento": ("grua", "grúa", "moldaje", "techumbre", "andamio", "obra gruesa", "estructura", "losa"),
    "helada": ("hormigon", "fundaci", "obra gruesa", "losa"),
    "calor": ("hormigon", "obra gruesa", "losa"),
}
CAUSA_TXT = {"lluvia": "lluvia", "viento": "viento fuerte", "helada": "helada", "calor": "calor extremo"}
CONSEJO = {
    "lluvia": "proteger el hormigón fresco o reprogramar la tarea al primer día sin lluvia",
    "viento": "revisar anclajes, grúas y andamios, y evitar izajes",
    "helada": "evitar hormigonar o proteger el hormigón fresco contra el frío",
    "calor": "programar el hormigonado temprano y curar el hormigón",
}


def _sin_tildes(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


# ---------------------------------------------------------------------------
# Fechas del proyecto
# ---------------------------------------------------------------------------

def fecha_de(p: dict, dia: int) -> dt.date:
    return dt.date.fromisoformat(p.get("fecha_inicio", "2027-03-01")) + dt.timedelta(days=dia - 1)


def dia_de(p: dict, f: dt.date) -> int:
    return (f - dt.date.fromisoformat(p.get("fecha_inicio", "2027-03-01"))).days + 1


def _dm(f: dt.date) -> str:
    return f.strftime("%d-%m")


# ---------------------------------------------------------------------------
# EJE 1 · CLIMA
# ---------------------------------------------------------------------------

def ubicacion(p: dict) -> dict:
    u = p.get("ubicacion") or {}
    ciudad = u.get("ciudad") or os.getenv("FAENAPP_CIUDAD", "Santiago")
    lat, lon = u.get("lat"), u.get("lon")
    if lat is None:
        lat, lon = CIUDADES.get(_sin_tildes(ciudad), CIUDADES["santiago"])
    return {"ciudad": ciudad, "lat": lat, "lon": lon}


def _bajar_pronostico(lat: float, lon: float, get=None) -> list[dict]:
    q = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 14,
        "daily": "precipitation_sum,precipitation_probability_max,wind_gusts_10m_max,temperature_2m_min,temperature_2m_max"})
    url = "https://api.open-meteo.com/v1/forecast?" + q
    if get:
        d = get(url)
    else:
        with urllib.request.urlopen(url, timeout=6) as r:
            d = json.loads(r.read())
    x = d["daily"]
    return [{"fecha": x["time"][i], "lluvia_mm": x["precipitation_sum"][i] or 0,
             "prob": x["precipitation_probability_max"][i] or 0, "racha": x["wind_gusts_10m_max"][i] or 0,
             "tmin": x["temperature_2m_min"][i], "tmax": x["temperature_2m_max"][i]} for i in range(len(x["time"]))]


def pronostico_demo(p: dict) -> list[dict]:
    """Solo demostración: el proyecto de ejemplo tiene fechas de 2027, donde no hay pronóstico real."""
    hoy = fecha_de(p, p["dia_actual"])
    out = []
    for i in range(14):
        f = hoy + dt.timedelta(days=i)
        d = {"fecha": f.isoformat(), "lluvia_mm": 0, "prob": 10, "racha": 20, "tmin": 9, "tmax": 22}
        if i in (3, 4):
            d.update(lluvia_mm=11 if i == 3 else 5, prob=85)
        if i == 8:
            d.update(racha=62)
        out.append(d)
    return out


def clima(p: dict, forzar: bool = False, get=None, ahora: dt.datetime | None = None) -> dict:
    """
    Pronóstico del proyecto: {"dias", "estado" (vigente|desactualizado|sin_datos|demo), "obtenido", "ciudad"}.
    Se guarda en datos/clima_cache.json y se renueva cada 7 días; si no hay internet usa el último guardado.
    """
    ub = ubicacion(p)
    hoy_real = (ahora or dt.datetime.now())
    # Proyecto de demostración con fechas lejanas a hoy: no existe pronóstico real para esos días.
    if abs((fecha_de(p, p["dia_actual"]) - hoy_real.date()).days) > 20 and get is None:
        return {"dias": pronostico_demo(p), "estado": "demo", "obtenido": hoy_real.isoformat(timespec="minutes"),
                "ciudad": ub["ciudad"]}
    cache = almacen._leer(CACHE_CLIMA, {})
    clave = f"{ub['lat']:.2f},{ub['lon']:.2f}"
    c = cache.get(clave)
    edad = None
    if c:
        edad = (hoy_real - dt.datetime.fromisoformat(c["obtenido"])).total_seconds() / 86400
    if c and edad is not None and edad < VIGENCIA_CLIMA_DIAS and not forzar:
        return {"dias": c["dias"], "estado": "vigente", "obtenido": c["obtenido"], "ciudad": ub["ciudad"]}
    fallo = cache.get("_fallo")  # si hace poco falló la conexión, no se vuelve a intentar en cada consulta
    if fallo and not forzar and (hoy_real - dt.datetime.fromisoformat(fallo)).total_seconds() < 3600 and get is None:
        if c:
            return {"dias": c["dias"], "estado": "desactualizado", "obtenido": c["obtenido"], "ciudad": ub["ciudad"]}
        return {"dias": [], "estado": "sin_datos", "obtenido": None, "ciudad": ub["ciudad"]}
    try:
        dias = _bajar_pronostico(ub["lat"], ub["lon"], get)
        cache.pop("_fallo", None)
        cache[clave] = {"obtenido": hoy_real.isoformat(timespec="minutes"), "dias": dias}
        almacen._escribir(CACHE_CLIMA, cache)
        return {"dias": dias, "estado": "vigente", "obtenido": cache[clave]["obtenido"], "ciudad": ub["ciudad"]}
    except Exception:  # noqa: BLE001 — sin internet: se usa lo último que hubo
        cache["_fallo"] = hoy_real.isoformat(timespec="minutes")
        almacen._escribir(CACHE_CLIMA, cache)
        if c:
            return {"dias": c["dias"], "estado": "desactualizado", "obtenido": c["obtenido"], "ciudad": ub["ciudad"]}
        return {"dias": [], "estado": "sin_datos", "obtenido": None, "ciudad": ub["ciudad"]}


def riesgos_del_dia(d: dict) -> list[str]:
    r = []
    if d["lluvia_mm"] >= UMBRALES["lluvia_mm"] or d["prob"] >= UMBRALES["prob_lluvia"]:
        r.append("lluvia")
    if d["racha"] >= UMBRALES["racha_kmh"]:
        r.append("viento")
    if d.get("tmin") is not None and d["tmin"] <= UMBRALES["tmin"]:
        r.append("helada")
    if d.get("tmax") is not None and d["tmax"] >= UMBRALES["tmax"]:
        r.append("calor")
    return r


def _detalle_dia(d: dict, causa: str) -> str:
    if causa == "lluvia":
        return f"{_dm(dt.date.fromisoformat(d['fecha']))}: {d['lluvia_mm']:.0f} mm ({d['prob']:.0f} %)"
    if causa == "viento":
        return f"{_dm(dt.date.fromisoformat(d['fecha']))}: rachas de {d['racha']:.0f} km/h"
    if causa == "helada":
        return f"{_dm(dt.date.fromisoformat(d['fecha']))}: mínima de {d['tmin']:.0f} °C"
    return f"{_dm(dt.date.fromisoformat(d['fecha']))}: máxima de {d['tmax']:.0f} °C"


def _efecto(p: dict, fid: str, dia_ini: int, dias: int, tipo: str) -> dict:
    """Simula un imprevisto de `dias` días en el frente y mide cuánto mueve la entrega (lo calcula el motor)."""
    base = proyectar(p, estado_actual(p))
    q = copy.deepcopy(p)
    q.setdefault("imprevistos", []).append({"dia": dia_ini - 1, "frente": fid, "tipo": tipo, "dias": dias,
                                            "texto": "simulación preventiva", "autor": "Chuzo"})
    pr = proyectar(q, estado_actual(q))
    nuevos = [c for c in choques(q, pr) if (c["frente"], c["sector"]) not in {(x["frente"], x["sector"]) for x in choques(p, base)}]
    return {"dias_entrega": pr["fin_obra"] - base["fin_obra"],
            "esperas_nuevas": [f"{c['frente_nombre']} en {c['sector']} ({c['dias']} d)" for c in nuevos[:3]]}


def _cons(ef: dict, dias: int, causa: str = "el frente se detiene") -> str:
    if ef["dias_entrega"] > 0:
        txt = f"Si {causa} {dias} día(s): la entrega se mueve {ef['dias_entrega']:+d} día(s)"
        if ef["esperas_nuevas"]:
            txt += f" y aparecerían esperas: {', '.join(ef['esperas_nuevas'])}"
        return txt + "."
    txt = f"Si {causa} {dias} día(s): no mueve la fecha de entrega (hay holgura en la programación)"
    if ef["esperas_nuevas"]:
        txt += f", pero aparecerían esperas: {', '.join(ef['esperas_nuevas'])}"
    return txt + "."


def alertas_clima(p: dict, pronostico: dict | None = None, horizonte: int = 10) -> list[dict]:
    pr = pronostico or clima(p)
    if not pr["dias"]:
        return []
    crono = cronograma(p)["dias"]
    frentes = {f["id"]: f for f in p["frentes"]}
    por_fecha = {d["fecha"]: d for d in pr["dias"]}
    hoy = p["dia_actual"]
    salida = []
    for fid, f in frentes.items():
        texto_f = _sin_tildes(f["nombre"] + " " + " ".join(t["nombre"] for t in f["tareas"]))
        for causa, claves in SENSIBLE.items():
            if not any(_sin_tildes(k) in texto_f for k in claves):
                continue
            # días en que el frente trabaja y hay riesgo
            dias_r = []
            for d in range(hoy, hoy + horizonte + 1):
                c = crono[fid].get(str(d))
                if not c or c["tipo"] not in ("proy", "real") or not c["sector"]:
                    continue
                meteo = por_fecha.get(fecha_de(p, d).isoformat())
                if meteo and causa in riesgos_del_dia(meteo):
                    dias_r.append((d, c["sector"], meteo))
            # agrupa días seguidos
            grupo: list = []
            for item in dias_r + [None]:
                if item and grupo and item[0] == grupo[-1][0] + 1:
                    grupo.append(item)
                    continue
                if grupo:
                    d1, d2 = grupo[0][0], grupo[-1][0]
                    sector = grupo[0][1]
                    tareas = [t["nombre"] for t in f["tareas"] if any(_sin_tildes(k) in _sin_tildes(t["nombre"]) for k in claves)]
                    ef = _efecto(p, fid, d1, len(grupo), "clima")
                    libre = fecha_de(p, d2 + 1)
                    cons = _cons(ef, len(grupo))
                    salida.append({
                        "eje": "clima", "id": f"clima:{fid}:{causa}:{fecha_de(p, d1).isoformat()}",
                        "nivel": "alto" if ef["dias_entrega"] > 0 else "medio",
                        "titulo": f"{CAUSA_TXT[causa].capitalize()} el {_dm(fecha_de(p, d1))}: {f['nombre']} trabajaría en {sector}",
                        "detalle": "Pronóstico " + "; ".join(_detalle_dia(g[2], causa) for g in grupo)
                                   + (f". Tareas sensibles: {', '.join(tareas[:3])}." if tareas else "."),
                        "consecuencia": cons,
                        "sugerencia": f"Sugerencia: {CONSEJO[causa]}. Primer día sin este riesgo: {_dm(libre)}.",
                        "frente": fid, "sector": sector, "dias": len(grupo), "dia_inicio": d1, "tipo_imprevisto": "clima",
                        "fuente": pr["estado"], "dias_entrega": ef["dias_entrega"]})
                grupo = [item] if item else []
    salida.sort(key=lambda a: a["dia_inicio"])
    return salida


# ---------------------------------------------------------------------------
# EJE 2 · SUMINISTROS (materiales y subcontratos)
# ---------------------------------------------------------------------------

def suministros_demo(p: dict) -> list[dict]:
    """Datos de ejemplo para el proyecto de demostración (el equipo los reemplaza con los reales)."""
    if p["id"] != "edificio-los-aromos":
        return []
    hoy = fecha_de(p, p["dia_actual"])
    iso = lambda n: (hoy + dt.timedelta(days=n)).isoformat()  # noqa: E731
    return [
        {"id": "S1", "tipo": "material", "nombre": "Cañerías de cobre Ø1\"", "proveedor": "Sodimac Pro", "frente": "F2",
         "sector": "Piso 3", "fecha_entrega": iso(30), "estado": "pendiente", "responsable": "Carla Vega"},
        {"id": "S2", "tipo": "material", "nombre": "Planchas de yeso cartón ST 15 mm", "proveedor": "Volcán", "frente": "F3",
         "sector": "Piso 3", "fecha_entrega": iso(2), "estado": "pendiente", "responsable": "Jorge Muñoz"},
        {"id": "S3", "tipo": "subcontrato", "nombre": "Subcontrato eléctrico (canalización)", "proveedor": "ElectroSur Ltda.",
         "frente": "F2", "sector": None, "fecha_entrega": None, "estado": "confirmado", "responsable": "Paula Andrade",
         "revisar_cada_dias": 14, "ultima_revision": iso(-20)},
    ]


def migrar(p: dict) -> bool:
    """Agrega los campos nuevos a proyectos creados antes de esta versión. Devuelve True si cambió algo."""
    cambio = False
    if "suministros" not in p:
        p["suministros"] = suministros_demo(p)
        cambio = True
    if any(x["id"] == "S4" and x.get("stock_dias") is not None for x in p["suministros"]):   # reemplazado por el plan de abastecimiento
        p["suministros"] = [x for x in p["suministros"] if x["id"] != "S4"]
        cambio = True
    if "abastecimiento" not in p:
        import abastecimiento
        p["abastecimiento"] = abastecimiento.demo(p)
        cambio = True
    for k, v in (("prevencion_estado", {}), ("avisos_enviados", [])):
        if k not in p:
            p[k] = v
            cambio = True
    return cambio


def _necesario_dia(p: dict, s: dict, proy: dict, est: dict) -> int | None:
    """Día de obra en que el material hace falta: cuando el frente entra al sector (se mueve con la programación)."""
    if s.get("frente") and s.get("sector"):
        d = est["inicio"].get(s["frente"], {}).get(s["sector"]) or proy["inicio"].get(s["frente"], {}).get(s["sector"])
        if d:
            return d
    if s.get("fecha_necesaria"):
        return dia_de(p, dt.date.fromisoformat(s["fecha_necesaria"]))
    return None


def alertas_suministros(p: dict) -> list[dict]:
    import abastecimiento  # evita el import circular
    salida = abastecimiento.alertas(p)
    est = estado_actual(p)
    proy = proyectar(p, est)
    hoy_d = fecha_de(p, p["dia_actual"])
    nombres = {f["id"]: f["nombre"] for f in p["frentes"]}
    for s in p.get("suministros", []):
        if s.get("estado") == "entregado":
            continue
        fid, sector = s.get("frente"), s.get("sector")
        donde = f"{nombres.get(fid, '')}{' en ' + sector if sector else ''}".strip()
        if s["tipo"] == "material" and s.get("stock_dias") is not None and not s.get("reposicion"):
            quedan = int(s["stock_dias"])
            if quedan <= 12:
                f_fin = hoy_d + dt.timedelta(days=quedan)
                dia_fin = dia_de(p, f_fin)
                ef = _efecto(p, fid, dia_fin, 2, "falta_material") if fid else {"dias_entrega": 0, "esperas_nuevas": []}
                salida.append({
                    "eje": "suministros", "id": f"stock:{s['id']}:{s['stock_dias']}", "nivel": "alto" if quedan <= 7 else "medio",
                    "titulo": f"Se acabaría {s['nombre']} en {quedan} día(s) ({donde})",
                    "detalle": f"El stock alcanza hasta el {_dm(f_fin)} y no hay reposición confirmada con {s['proveedor']}.",
                    "consecuencia": _cons(ef, 2, "se acaba el material y el frente se detiene"),
                    "sugerencia": "Sugerencia: pedir la reposición hoy y dejar la fecha de entrega registrada en FaenApp.",
                    "frente": fid, "sector": sector, "dias": 2, "dia_inicio": dia_fin, "tipo_imprevisto": "falta_material",
                    "responsable": s.get("responsable"), "suministro": s["id"], "dias_entrega": ef["dias_entrega"]})
            continue
        if s["tipo"] == "material":
            nec = _necesario_dia(p, s, proy, est)
            if nec is None or not s.get("fecha_entrega"):
                continue
            f_nec, f_ent = fecha_de(p, nec), dt.date.fromisoformat(s["fecha_entrega"])
            falta = (f_nec - hoy_d).days
            if f_ent > f_nec:
                atraso = (f_ent - f_nec).days
                ef = _efecto(p, fid, nec, atraso, "retraso_proveedor") if fid else {"dias_entrega": 0, "esperas_nuevas": []}
                salida.append({
                    "eje": "suministros", "id": f"mat:{s['id']}:{s['fecha_entrega']}:{nec}", "nivel": "alto",
                    "titulo": f"{s['nombre']} llegaría {atraso} día(s) tarde ({donde})",
                    "detalle": f"{s['proveedor']} promete entrega el {_dm(f_ent)}; {nombres.get(fid, 'el frente')} lo necesita el {_dm(f_nec)}.",
                    "consecuencia": _cons(ef, atraso, "el material llega tarde y el frente espera"),
                    "sugerencia": "Sugerencia: pedir adelantar el despacho, buscar otro proveedor o mover la cuadrilla a otro sector mientras tanto.",
                    "frente": fid, "sector": sector, "dias": atraso, "dia_inicio": nec, "tipo_imprevisto": "retraso_proveedor",
                    "responsable": s.get("responsable"), "suministro": s["id"], "dias_entrega": ef["dias_entrega"]})
            elif 0 <= falta <= 7 and s.get("estado") != "confirmado":
                salida.append({
                    "eje": "suministros", "id": f"conf:{s['id']}:{nec}", "nivel": "medio",
                    "titulo": f"Confirmar entrega de {s['nombre']} ({donde})",
                    "detalle": f"Se necesita el {_dm(f_nec)} (en {falta} día(s)) y {s['proveedor']} aún no confirma.",
                    "consecuencia": "Sin confirmación no se puede asegurar que el frente tenga material cuando entre al sector.",
                    "sugerencia": "Sugerencia: llamar al proveedor hoy y dejar la fecha confirmada en FaenApp.",
                    "frente": fid, "sector": sector, "dias": 0, "dia_inicio": nec, "tipo_imprevisto": "falta_material",
                    "responsable": s.get("responsable"), "suministro": s["id"], "dias_entrega": 0})
        else:  # subcontrato: recordatorio de revisión para quien lo supervisa
            cada = int(s.get("revisar_cada_dias") or 14)
            ult = dt.date.fromisoformat(s["ultima_revision"]) if s.get("ultima_revision") else None
            if ult is None or (hoy_d - ult).days >= cada:
                dias = (hoy_d - ult).days if ult else None
                salida.append({
                    "eje": "suministros", "id": f"sub:{s['id']}:{(ult or hoy_d).isoformat()}", "nivel": "medio",
                    "titulo": f"Revisar subcontrato: {s['nombre']} ({s['proveedor']})",
                    "detalle": (f"Última revisión hace {dias} día(s)" if dias is not None else "Sin revisión registrada")
                               + f"; corresponde cada {cada} días. Responsable: {s.get('responsable') or 'sin asignar'}.",
                    "consecuencia": "Un subcontrato sin revisar puede esconder documentos vencidos, avance atrasado o cuadrillas incompletas.",
                    "sugerencia": "Sugerencia: revisar estados de pago, documentación laboral y avance, y registrar la revisión.",
                    "frente": fid, "sector": sector, "dias": 0, "dia_inicio": p["dia_actual"], "tipo_imprevisto": "retraso_proveedor",
                    "responsable": s.get("responsable"), "suministro": s["id"], "dias_entrega": 0})
    return salida


def _corto(t: str, n: int = 26) -> str:
    t = re.sub(r"\s*\(.*?\)", "", t).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def riesgos_gantt(p: dict) -> list[dict]:
    """
    Marcas de riesgo para dibujar sobre la carta Gantt como «|— alerta materiales —|».
    Cada una: {id, tipo (material|subcontrato|clima), etiqueta, detalle, ini, fin (días de obra), prob (0-100), nivel}.
    Son solo avisos preventivos calculados por reglas: la probabilidad es una guía, no una predicción exacta.
    """
    out: list[dict] = []
    hoy = p["dia_actual"]
    hoy_d = fecha_de(p, hoy)
    est = estado_actual(p)
    proy = proyectar(p, est)
    nivel = lambda pr: "alto" if pr >= 70 else "medio" if pr >= 40 else "bajo"  # noqa: E731
    for s in p.get("suministros", []):
        if s.get("estado") == "entregado":
            continue
        nom = _corto(s["nombre"])
        if s["tipo"] == "material":
            if s.get("stock_dias") is not None and not s.get("reposicion"):
                fin = hoy + int(s["stock_dias"])
                pr = 85 if s["stock_dias"] <= 7 else 60
                out.append({"id": f"r-stock-{s['id']}", "tipo": "material", "etiqueta": f"se acaba {nom}", "ini": max(hoy, fin - 3),
                            "fin": fin, "prob": pr, "nivel": nivel(pr), "frente": s.get("frente"),
                            "detalle": f"El stock alcanza ~{s['stock_dias']} día(s) y no hay reposición confirmada."})
                continue
            nec = _necesario_dia(p, s, proy, est)
            if nec is None or not s.get("fecha_entrega"):
                continue
            ent = dia_de(p, dt.date.fromisoformat(s["fecha_entrega"]))
            if ent > nec:
                out.append({"id": f"r-tarde-{s['id']}", "tipo": "material", "etiqueta": f"{nom} llega tarde", "ini": nec, "fin": ent,
                            "prob": 90, "nivel": "alto", "frente": s.get("frente"),
                            "detalle": f"Se necesita el día {nec} y llegaría el día {ent}."})
            elif 0 <= nec - hoy <= 14 and s.get("estado") != "confirmado":
                out.append({"id": f"r-conf-{s['id']}", "tipo": "material", "etiqueta": f"confirmar {nom}", "ini": max(hoy, nec - 7),
                            "fin": nec, "prob": 55, "nivel": "medio", "frente": s.get("frente"),
                            "detalle": "El proveedor aún no confirma la entrega."})
        else:
            cada = int(s.get("revisar_cada_dias") or 14)
            ult = dt.date.fromisoformat(s["ultima_revision"]) if s.get("ultima_revision") else None
            if ult is None or (hoy_d - ult).days >= cada:
                out.append({"id": f"r-sub-{s['id']}", "tipo": "subcontrato", "etiqueta": f"revisar {nom}", "ini": hoy, "fin": hoy + 2,
                            "prob": 50, "nivel": "medio", "frente": s.get("frente"),
                            "detalle": "Revisión de subcontrato atrasada."})
    import abastecimiento
    out += abastecimiento.riesgos(p)
    try:
        dias = clima(p)["dias"]
    except Exception:  # noqa: BLE001
        dias = []
    grupo: list[tuple[int, dict, list[str]]] = []
    for d, m in [(dia_de(p, dt.date.fromisoformat(x["fecha"])), x) for x in dias] + [(None, None)]:
        r = riesgos_del_dia(m) if m else []
        if r and grupo and d == grupo[-1][0] + 1:
            grupo.append((d, m, r))
            continue
        if grupo:
            causas = sorted({c for _, _, rr in grupo for c in rr})
            pr = int(max(g[1]["prob"] for g in grupo))
            pr = max(pr, 55)
            out.append({"id": f"r-clima-{grupo[0][0]}", "tipo": "clima", "etiqueta": " y ".join(causas), "ini": grupo[0][0],
                        "fin": grupo[-1][0], "prob": pr, "nivel": nivel(pr), "frente": None,
                        "detalle": "Pronóstico: " + ", ".join(causas) + "."})
        grupo = [(d, m, r)] if r else []
    return sorted([x for x in out if x["fin"] >= hoy - 1], key=lambda x: x["ini"])


# ---------------------------------------------------------------------------
# EJE 3 · VOZ → clasificación del mensaje transcrito
# ---------------------------------------------------------------------------

PALABRAS = {
    "clima": ("lluvia", "llover", "llueve", "lloviendo", "llovio", "temporal", "viento", "helada", "escarcha", "tormenta",
              "mojado", "charco", "barro", "inundad", "granizo", "neblina"),
    "suministros": ("material", "materiales", "no llego", "no llegaron", "faltan", "falta ", "proveedor", "camion", "despacho",
                    "entrega", "cemento", "fierro", "ladrillo", "plancha", "cañeria", "caneria", "subcontrat", "contratista",
                    "empresa externa", "se acabo", "no hay "),
}
TIPOS_VOZ = [
    ("equipo_detenido", ("grua", "retroexcavadora", "betonera", "bomba", "maquina", "andamio"), ("falla", "quebr", "paro", "panne", "detenid", "malo", "no funciona")),
    ("falta_personal", ("no vino", "faltaron", "falto gente", "ausente", "sin gente", "licencia", "faltan trabajadores"), ()),
    ("error_diseno", ("choca", "interfiere", "plano", "no coincide", "diseno", "no cabe", "viga"), ()),
]
NUMEROS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "diez": 10}


def clasificar(texto: str, sectores: list[str] | None = None) -> dict:
    """
    Qué dice un mensaje (texto o audio transcrito): eje (clima | suministros | otro), tipo de imprevisto sugerido,
    días estimados y sector. Es solo una SUGERENCIA para que el jefe de terreno la confirme.
    """
    t = " " + _sin_tildes(texto) + " "
    tipo = None
    for nombre, claves, modif in TIPOS_VOZ:
        if any(k in t for k in claves) and (not modif or any(m in t for m in modif)):
            tipo = nombre
            break
    if tipo is None and any(k in t for k in PALABRAS["clima"]):
        tipo = "clima"
    if tipo is None and any(k in t for k in PALABRAS["suministros"]):
        tipo = "falta_material" if re.search(r"\b(falta|faltan|no hay|se acabo)\b", t) else "retraso_proveedor"
    eje = "clima" if tipo == "clima" else "suministros" if tipo in ("falta_material", "retraso_proveedor") else "otro"
    dias = None
    m = re.search(r"\b(\d+|" + "|".join(NUMEROS) + r")\s+d[ií]as?\b", t)
    if m:
        dias = int(m.group(1)) if m.group(1).isdigit() else NUMEROS[m.group(1)]
    sector = None
    m = re.search(r"\b(piso|casa|nivel|torre)\s*(?:n[°º]?\s*)?(\d+)\b", t)
    if m:
        cand = f"{m.group(1).capitalize()} {m.group(2)}"
        if not sectores or cand in sectores:
            sector = cand
    return {"eje": eje, "tipo": tipo or "otro", "dias": dias, "sector": sector}


# ---------------------------------------------------------------------------
# Todas las alertas preventivas del proyecto
# ---------------------------------------------------------------------------

def alertas(p: dict, incluir_revisadas: bool = False) -> list[dict]:
    todas = alertas_clima(p) + alertas_suministros(p)
    est = p.get("prevencion_estado", {})
    for a in todas:
        a["revision"] = est.get(a["id"])
    if not incluir_revisadas:
        todas = [a for a in todas if not a["revision"]]
    orden = {"alto": 0, "medio": 1}
    return sorted(todas, key=lambda a: (orden.get(a["nivel"], 2), a["dia_inicio"]))


def estado_vigilancia(p: dict) -> dict:
    """Resumen para mostrar: de cuándo es el pronóstico, cuántas alertas hay por eje."""
    c = clima(p)
    al = alertas(p)
    env = set(p.get("avisos_enviados", []))
    todas = alertas(p, incluir_revisadas=True)
    return {"clima": {"estado": c["estado"], "obtenido": c["obtenido"], "ciudad": c["ciudad"]},
            "alertas_clima": sum(a["eje"] == "clima" for a in al),
            "alertas_suministros": sum(a["eje"] == "suministros" for a in al),
            "avisadas": sum(a["id"] in env for a in todas), "total_alertas": len(todas)}


def panel_clima(p: dict) -> dict:
    """Pronóstico día a día durante la planificación + estado de cada alerta (¿ya se avisó por WhatsApp?)."""
    c = clima(p)
    env = set(p.get("avisos_enviados", []))
    dias = []
    for d in c["dias"]:
        r = riesgos_del_dia(d)
        ico = "🌧️" if "lluvia" in r else "💨" if "viento" in r else "🥶" if "helada" in r else "🥵" if "calor" in r else "⛅" if d["prob"] >= 30 else "☀️"
        dias.append({**d, "riesgos": r, "icono": ico, "dia_obra": dia_de(p, dt.date.fromisoformat(d["fecha"])),
                     "fecha_txt": _dm(dt.date.fromisoformat(d["fecha"]))})
    al = [{"id": a["id"], "eje": a["eje"], "titulo": a["titulo"], "nivel": a["nivel"], "dia_inicio": a["dia_inicio"],
           "revision": a["revision"], "enviada": a["id"] in env} for a in alertas(p, incluir_revisadas=True)]
    return {"estado": c["estado"], "ciudad": c["ciudad"], "obtenido": c["obtenido"], "dias": dias, "alertas": al,
            "agente_activo": p.get("agente_activo", True)}
