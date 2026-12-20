"""
Motor de FaenApp: frentes de trabajo que avanzan sector por sector.

Cada frente (obra gruesa, instalaciones, tabiquería, terminaciones…) recorre los
sectores en orden (piso 1, piso 2…). Un frente solo puede entrar a un sector
cuando el frente anterior lo terminó, más una holgura de seguridad.

El avance se registra con una lista de tareas por sector: el jefe de terreno marca las
que terminó en el día. Con eso el motor:

  1. calcula el ritmo real de cada frente,
  2. proyecta cuándo termina cada frente cada sector,
  3. detecta cuándo un frente va a alcanzar al anterior y quedar esperando,
  4. evalúa alternativas para evitarlo, con su costo y su efecto en el plazo.
"""

from __future__ import annotations

import re

import copy
from typing import Any

import datetime as _dt

HORIZONTE_DIAS = 400
JORNADA_HORAS = 8


def fecha(p: dict, dia: int | None) -> str:
    """Día de obra -> fecha dd-mm-aaaa (días corridos desde fecha_inicio = día 1)."""
    if dia is None:
        return "—"
    base = _dt.date.fromisoformat(p.get("fecha_inicio", "2027-03-01"))
    return (base + _dt.timedelta(days=dia - 1)).strftime("%d-%m-%Y")


def bloqueado(p: dict, fid: str, dia: int) -> dict | None:
    """Imprevisto que detiene al frente ese día (registrado el día d, detiene d+1 … d+días)."""
    for im in p.get("imprevistos", []):
        if im["frente"] == fid and im["dia"] < dia <= im["dia"] + im["dias"]:
            return im
    return None


# ---------------------------------------------------------------------------
# Estado actual a partir de los registros
# ---------------------------------------------------------------------------

def estado_actual(p: dict) -> dict:
    """Avance (0 a 1) de cada frente en cada sector, y días de inicio y término."""
    sectores = p["sectores"]
    frentes = p["frentes"]
    avance = {f["id"]: {s: 0.0 for s in sectores} for f in frentes}
    hechas = {f["id"]: {s: set() for s in sectores} for f in frentes}
    inicio = {f["id"]: {} for f in frentes}
    fin = {f["id"]: {} for f in frentes}
    pesos = {f["id"]: {t["id"]: t["peso"] for t in f["tareas"]} for f in frentes}
    avance_dia = {f["id"]: {} for f in frentes}  # día trabajado -> sectores avanzados
    total = {f["id"]: sum(t["peso"] for t in f["tareas"]) for f in frentes}

    for r in sorted(p["registros"], key=lambda r: r["dia"]):
        fid, s = r["frente"], r["sector"]
        nuevas = [t for t in r["tareas"] if t not in hechas[fid][s]]
        if r.get("imprevisto") and not nuevas:
            continue  # día detenido por un imprevisto: no cuenta como día trabajado
        avance_dia[fid].setdefault(r["dia"], 0.0)
        avance_dia[fid][r["dia"]] += sum(pesos[fid][t] for t in nuevas) / total[fid]
        if not nuevas:
            continue
        inicio[fid].setdefault(s, r["dia"])
        hechas[fid][s].update(nuevas)
        avance[fid][s] = sum(pesos[fid][t] for t in hechas[fid][s]) / total[fid]
        if avance[fid][s] >= 0.999:
            avance[fid][s] = 1.0
            fin[fid][s] = r["dia"]

    sector_actual = {}
    for f in frentes:
        pendientes = [s for s in sectores if avance[f["id"]][s] < 1.0]
        sector_actual[f["id"]] = pendientes[0] if pendientes else None

    return {
        "avance": avance,
        "hechas": {fid: {s: sorted(v) for s, v in d.items()} for fid, d in hechas.items()},
        "inicio": inicio,
        "fin": fin,
        "sector_actual": sector_actual,
        "avance_dia": avance_dia,
    }


def ritmo(p: dict, est: dict, frente: dict) -> float:
    """
    Sectores por día que el frente está logrando.

    Promedia el avance de los días en que el jefe de terreno cerró su jornada (días
    trabajados): los días en que el frente estuvo parado no bajan su ritmo.
    Si se aprobó un cambio para el frente (por ejemplo un refuerzo), se mide
    desde ese día; mientras haya menos de 3 días medidos, se usa el ritmo
    anterior multiplicado por el efecto esperado del cambio.
    Sin historial suficiente se usa el ritmo planificado.
    """
    fid = frente["id"]
    plan = 1.0 / frente["dias_plan_por_sector"]
    por_dia = est["avance_dia"][fid]

    def promedio(dias):
        hecho = sum(por_dia[d] for d in dias)
        return hecho / len(dias) if len(dias) >= 3 and hecho > 0 else None

    desde = frente.get("cambio_desde")
    antes = promedio([d for d in por_dia if desde is None or d <= desde]) or plan
    r = antes
    if desde is not None:
        despues = promedio([d for d in por_dia if d > desde])
        r = despues if despues is not None else antes * frente.get("mult_ritmo", 1.0)
    if frente.get("ritmo_max"):
        r = min(r, frente["ritmo_max"])
    return r


# ---------------------------------------------------------------------------
# Proyección hacia adelante
# ---------------------------------------------------------------------------

def proyectar(p: dict, est: dict | None = None, ritmos: dict | None = None) -> dict:
    """
    Simula día a día desde mañana. Devuelve término proyectado de cada frente en
    cada sector, los días de espera y el fin de obra.
    """
    est = est or estado_actual(p)
    sectores = p["sectores"]
    frentes = p["frentes"]
    ritmos = ritmos or {f["id"]: ritmo(p, est, f) for f in frentes}

    avance = copy.deepcopy(est["avance"])
    fin = copy.deepcopy(est["fin"])
    inicio = copy.deepcopy(est["inicio"])
    espera = {f["id"]: [] for f in frentes}  # [{"sector", "desde", "hasta"}]

    def permitido(i: int, s: str, dia: int) -> bool:
        if i == 0:
            return True
        previo = frentes[i - 1]["id"]
        f_prev = fin[previo].get(s)
        return f_prev is not None and f_prev + p["holgura_dias"] < dia

    dia = p["dia_actual"]
    while dia < p["dia_actual"] + HORIZONTE_DIAS:
        dia += 1
        todos_listos = True
        for i, f in enumerate(frentes):
            fid = f["id"]
            capacidad = ritmos[fid]
            if bloqueado(p, fid, dia):
                if any(avance[fid][x] < 1.0 for x in sectores):
                    todos_listos = False
                continue
            for s in sectores:
                if avance[fid][s] >= 1.0:
                    continue
                todos_listos = False
                if capacidad <= 1e-9:
                    break
                if not permitido(i, s, dia):
                    # Solo es espera si el frente ya está en obra (empezó algún
                    # sector) y queda parado; si aún no entra, no hay costo.
                    if not inicio[fid]:
                        break
                    tramo = espera[fid][-1] if espera[fid] else None
                    if tramo and tramo["sector"] == s and tramo["hasta"] == dia - 1:
                        tramo["hasta"] = dia
                    else:
                        espera[fid].append({"sector": s, "desde": dia, "hasta": dia})
                    break
                inicio[fid].setdefault(s, dia)
                usar = min(capacidad, 1.0 - avance[fid][s])
                avance[fid][s] += usar
                capacidad -= usar
                if avance[fid][s] >= 0.999:
                    avance[fid][s] = 1.0
                    fin[fid][s] = dia
                else:
                    break
        if todos_listos:
            break

    fin_obra = max(
        (fin[f["id"]].get(s, dia) for f in frentes for s in sectores), default=dia
    )
    return {
        "ritmos": ritmos,
        "inicio": inicio,
        "fin": fin,
        "espera": espera,
        "fin_obra": fin_obra,
        "dias_espera": {fid: sum(t["hasta"] - t["desde"] + 1 for t in tramos)
                        for fid, tramos in espera.items()},
    }


def programa_base(p: dict) -> dict:
    """Plan original: todos los frentes a su ritmo planificado, sin imprevistos ni registros."""
    base = copy.deepcopy(p)
    base.update(registros=[], imprevistos=[], dia_actual=0)
    for f in base["frentes"]:
        for k in ("mult_ritmo", "ritmo_max", "cambio_desde"):
            f.pop(k, None)
    ritmos = {f["id"]: 1.0 / f["dias_plan_por_sector"] for f in base["frentes"]}
    proy = proyectar(base, estado_actual(base), ritmos)
    return {"fin_obra": proy["fin_obra"], "fin": proy["fin"]}


def fin_base(p: dict) -> int:
    if "base" not in p:
        p["base"] = programa_base(p)
    return p["base"]["fin_obra"]


def avance_general(p: dict, est: dict) -> float:
    """Avance de la obra ponderado por la duración planificada de cada frente en cada sector."""
    num = den = 0.0
    for f in p["frentes"]:
        for s in p["sectores"]:
            num += est["avance"][f["id"]][s] * f["dias_plan_por_sector"]
            den += f["dias_plan_por_sector"]
    return num / den if den else 0.0


def capacidad_improductiva(p: dict, proy: dict) -> list[dict]:
    """Cuadrillas paradas proyectadas: horas-persona sin trabajo útil y su costo."""
    frentes = {f["id"]: f for f in p["frentes"]}
    filas = []
    for fid, tramos in proy["espera"].items():
        f = frentes[fid]
        for t in tramos:
            dias = t["hasta"] - t["desde"] + 1
            filas.append({
                "frente": f["nombre"], "capataz": f["capataz"], "sector": t["sector"],
                "desde": t["desde"], "desde_fecha": fecha(p, t["desde"]), "dias": dias,
                "personas": f["dotacion"], "horas_persona": dias * f["dotacion"] * JORNADA_HORAS,
                "costo": dias * f["costo_diario"],
            })
    return sorted(filas, key=lambda x: x["desde"])


def choques(p: dict, proy: dict) -> list[dict]:
    """Esperas futuras: un frente alcanza al anterior y queda parado."""
    nombres = {f["id"]: f["nombre"] for f in p["frentes"]}
    ids = [f["id"] for f in p["frentes"]]
    lista = []
    for fid, tramos in proy["espera"].items():
        for t in tramos:
            previo = ids[ids.index(fid) - 1]
            lista.append({
                "frente": fid,
                "frente_nombre": nombres[fid],
                "frente_previo": previo,
                "frente_previo_nombre": nombres[previo],
                "sector": t["sector"],
                "desde": t["desde"],
                "dias": t["hasta"] - t["desde"] + 1,
                "en_dias": t["desde"] - p["dia_actual"],
            })
    return sorted(lista, key=lambda c: c["desde"])


# ---------------------------------------------------------------------------
# Alternativas frente a un choque
# ---------------------------------------------------------------------------

def _evaluar(p: dict, proy: dict, costo_extra: float, detalle_extra: str = "") -> dict:
    costo_espera = sum(
        proy["dias_espera"][f["id"]] * f["costo_diario"] for f in p["frentes"]
    )
    dias_restantes = proy["fin_obra"] - p["dia_actual"]
    gg = dias_restantes * p["gastos_generales_diarios"]
    desviacion = proy["fin_obra"] - fin_base(p)
    atraso = max(0, desviacion) * p.get("multa_diaria", 0)
    dot = {f["id"]: f["dotacion"] for f in p["frentes"]}
    return {
        "fin_obra": proy["fin_obra"],
        "fecha_entrega": fecha(p, proy["fin_obra"]),
        "desviacion": desviacion,
        "dias_espera_total": sum(proy["dias_espera"].values()),
        "horas_persona_espera": sum(d * dot[fid] * JORNADA_HORAS for fid, d in proy["dias_espera"].items()),
        "costo_espera": round(costo_espera),
        "costo_extra": round(costo_extra),
        "detalle_extra": detalle_extra,
        "gastos_generales": round(gg),
        "costo_atraso": round(atraso),
        "costo_total": round(costo_espera + costo_extra + gg + atraso),
    }


def _clp(n: float) -> str:
    return "$" + f"{round(n):,}".replace(",", ".")


def alternativas(p: dict, choque: dict) -> list[dict]:
    est = estado_actual(p)
    base_ritmos = {f["id"]: ritmo(p, est, f) for f in p["frentes"]}
    frentes = {f["id"]: f for f in p["frentes"]}
    rapido = frentes[choque["frente"]]
    lento = frentes[choque["frente_previo"]]
    ref = lento["refuerzo"]
    mult = 1 + ref["aumento_ritmo_pct"] / 100
    salida = []

    sup_refuerzo = [
        f"Se puede sumar {ref['descripcion']} a {lento['nombre']} desde mañana, con +{ref['aumento_ritmo_pct']}% "
        f"de ritmo y un costo de {_clp(ref['costo_diario'])} por día (confirmar con el jefe de terreno {lento['capataz']}).",
        f"Hay espacio y frente de trabajo en {lento['nombre']} para el refuerzo sin interferir con otras cuadrillas.",
    ]

    def sup_reasignar(personas):
        return [
            f"Las {personas} personas reasignadas de {rapido['nombre']} rinden lo mismo en el frente de destino.",
            "El sector de destino está liberado (accesos y condiciones de seguridad confirmados por terreno).",
        ]

    # A. No hacer nada: el frente rápido llega y espera.
    salida.append({
        "id": "esperar",
        "nombre": "Mantener el programa",
        "accion": f"No se cambia nada. {rapido['nombre']} llegará a {choque['sector']} y quedará esperando.",
        "evaluacion": _evaluar(p, proyectar(p, est, base_ritmos), 0),
        "cambios": {},
        "supuestos": [],
    })

    # B. Reforzar el frente lento desde mañana.
    ritmos_b = dict(base_ritmos)
    ritmos_b[lento["id"]] = base_ritmos[lento["id"]] * mult
    proy_b = proyectar(p, est, ritmos_b)
    dias_ref = max(0, max(proy_b["fin"][lento["id"]].values()) - p["dia_actual"])
    salida.append({
        "id": "reforzar",
        "nombre": f"Reforzar {lento['nombre']}",
        "accion": (f"Sumar {ref['descripcion']} a {lento['nombre']} desde mañana "
                   f"(+{ref['aumento_ritmo_pct']}% de ritmo) por {dias_ref} días."),
        "evaluacion": _evaluar(p, proy_b, dias_ref * ref["costo_diario"], f"Refuerzo: {dias_ref} días"),
        "cambios": {lento["id"]: {"mult_ritmo": round(mult, 3)}},
        "supuestos": sup_refuerzo,
    })

    # C. Ajustar el ritmo del frente rápido al del lento y reasignar al resto.
    ritmos_c = dict(base_ritmos)
    ritmos_c[rapido["id"]] = min(base_ritmos[rapido["id"]], base_ritmos[lento["id"]])
    personas_c = round(rapido["dotacion"] * (1 - ritmos_c[rapido["id"]] / base_ritmos[rapido["id"]]))
    salida.append({
        "id": "ajustar",
        "nombre": f"Ajustar el ritmo de {rapido['nombre']}",
        "accion": (f"{rapido['nombre']} baja su ritmo al de {lento['nombre']}: unas {personas_c} de sus "
                   f"{rapido['dotacion']} personas pasan a tareas pendientes de otros sectores en vez de quedar paradas."),
        "evaluacion": _evaluar(p, proyectar(p, est, ritmos_c), 0, f"{personas_c} personas reasignadas"),
        "cambios": {rapido["id"]: {"ritmo_max": round(ritmos_c[rapido["id"]], 4)}},
        "personas_reasignadas": personas_c,
        "supuestos": sup_reasignar(personas_c),
    })

    # D. Combinar: reforzar el lento y ajustar el rápido al nuevo ritmo del lento.
    ritmos_d = dict(ritmos_b)
    ritmos_d[rapido["id"]] = min(base_ritmos[rapido["id"]], ritmos_b[lento["id"]])
    proy_d = proyectar(p, est, ritmos_d)
    dias_ref_d = max(0, max(proy_d["fin"][lento["id"]].values()) - p["dia_actual"])
    personas_d = round(rapido["dotacion"] * (1 - ritmos_d[rapido["id"]] / base_ritmos[rapido["id"]]))
    cambios_d = {lento["id"]: {"mult_ritmo": round(mult, 3)}}
    if personas_d > 0:
        cambios_d[rapido["id"]] = {"ritmo_max": round(ritmos_d[rapido["id"]], 4)}
    salida.append({
        "id": "combinada",
        "nombre": f"Reforzar {lento['nombre']} + reasignar",
        "accion": (f"Sumar {ref['descripcion']} a {lento['nombre']} y, en {rapido['nombre']}, pasar "
                   f"{personas_d} personas a tareas de otros sectores para no llegar antes de tiempo."),
        "evaluacion": _evaluar(p, proy_d, dias_ref_d * ref["costo_diario"],
                               f"Refuerzo: {dias_ref_d} días; {personas_d} personas reasignadas"),
        "cambios": cambios_d,
        "personas_reasignadas": personas_d,
        "supuestos": sup_refuerzo + (sup_reasignar(personas_d) if personas_d else []),
    })
    return salida


def supuestos_generales(p: dict) -> list[str]:
    return [
        f"Jornada de {JORNADA_HORAS} horas; días corridos desde el {fecha(p, 1)} (sin feriados).",
        f"Costo total = cuadrillas paradas + costo extra + gastos generales ({_clp(p['gastos_generales_diarios'])}/día) "
        f"+ atraso ({_clp(p.get('multa_diaria', 0))} por día sobre la entrega del programa base).",
        "El ritmo de cada frente es el promedio de sus últimos días trabajados, según la lista de tareas del jefe de terreno.",
        f"Un frente entra a un sector cuando el anterior lo terminó, más {p['holgura_dias']} día(s) de holgura.",
        "Los imprevistos detienen al frente los días informados por el jefe de terreno.",
    ]


def resumen_tablero(p: dict) -> dict[str, Any]:
    """Todo lo que la página necesita para dibujar el tablero."""
    est = estado_actual(p)
    proy = proyectar(p, est)
    lista_choques = choques(p, proy)
    filas = []
    for f in p["frentes"]:
        fid = f["id"]
        celdas = []
        for s in p["sectores"]:
            esp = [c for c in lista_choques if c["frente"] == fid and c["sector"] == s]
            celdas.append({
                "sector": s,
                "avance": round(est["avance"][fid][s], 3),
                "inicio_real": est["inicio"][fid].get(s),
                "fin_real": est["fin"][fid].get(s),
                "inicio_proy": proy["inicio"][fid].get(s),
                "fin_proy": proy["fin"][fid].get(s),
                "espera": esp[0] if esp else None,
            })
        filas.append({
            "id": fid,
            "nombre": f["nombre"],
            "capataz": f["capataz"],
            "ritmo_dias_por_sector": round(1 / proy["ritmos"][fid], 1) if proy["ritmos"][fid] else None,
            "dias_plan_por_sector": f["dias_plan_por_sector"],
            "sector_actual": est["sector_actual"][fid],
            "celdas": celdas,
        })
    fb = fin_base(p)
    return {"filas": filas, "choques": lista_choques, "fin_obra": proy["fin_obra"],
            "fecha_entrega": fecha(p, proy["fin_obra"]), "fin_base": fb, "fecha_base": fecha(p, fb),
            "desviacion": proy["fin_obra"] - fb, "avance_general": round(avance_general(p, est), 3),
            "hechas": est["hechas"], "sector_actual": est["sector_actual"]}


# ---------------------------------------------------------------------------
# Cronograma día a día (Gantt vertical por semana) y estado del proyecto
# ---------------------------------------------------------------------------

def avance_plan(p: dict, dia: int) -> float:
    """Avance que la obra debería tener al final del día según el programa base."""
    fin_b = p["base"]["fin"] if "base" in p else programa_base(p)["fin"]
    num = den = 0.0
    for f in p["frentes"]:
        dur = f["dias_plan_por_sector"]
        for s in p["sectores"]:
            fin = fin_b[f["id"]].get(s)
            if fin is None:
                continue
            ini = fin - dur + 1
            num += dur * min(1.0, max(0.0, (dia - ini + 1) / dur))
            den += dur
    return num / den if den else 0.0


def estado_proyecto(p: dict) -> dict:
    """Resumen corto para la lista de proyectos: color según desviación y avance."""
    est = estado_actual(p)
    proy = proyectar(p, est)
    real = avance_general(p, est)
    plan = avance_plan(p, p["dia_actual"] - 1)
    desv = proy["fin_obra"] - fin_base(p)
    if desv <= 0:
        color, texto = "verde", "En plazo"
    elif desv <= 7:
        color, texto = "amarillo", "Atención"
    else:
        color, texto = "rojo", "Atrasado"
    return {"avance": round(real, 3), "avance_plan": round(plan, 3), "desviacion": desv,
            "color": color, "texto": texto, "fecha_entrega": fecha(p, proy["fin_obra"]),
            "fecha_base": fecha(p, fin_base(p)), "fin_obra": proy["fin_obra"]}


def cronograma(p: dict) -> dict:
    """
    Para cada frente y cada día de obra: en qué sector trabaja, si es real o proyectado,
    si espera, si está detenido por un imprevisto, y los hitos (sector terminado).
    """
    est = estado_actual(p)
    proy = proyectar(p, est)
    hoy = p["dia_actual"]
    salida = {}
    for f in p["frentes"]:
        fid = f["id"]
        dias: dict[int, dict] = {}
        for s in p["sectores"]:
            ini = est["inicio"][fid].get(s) or proy["inicio"][fid].get(s)
            fin = est["fin"][fid].get(s) or proy["fin"][fid].get(s)
            if ini is None or fin is None:
                continue
            for d in range(ini, fin + 1):
                dias[d] = {"sector": s, "tipo": "real" if d < hoy or (d == hoy and est["fin"][fid].get(s)) else "proy"}
            dias[fin]["hito"] = True
        for t in proy["espera"][fid]:
            for d in range(t["desde"], t["hasta"] + 1):
                dias[d] = {"sector": t["sector"], "tipo": "espera"}
        inicios = [d for d in est["inicio"][fid].values() if d]
        if inicios:  # días pasados sin avance entre sectores: la cuadrilla estuvo parada
            fin_hecho = max([d for d in est["fin"][fid].values() if d] or [hoy])
            for d in range(min(inicios), hoy):
                if d not in dias and (d <= fin_hecho or any(v is None for v in est["fin"][fid].values())):
                    dias[d] = {"sector": "", "tipo": "parado"}
        for d in range(1, proy["fin_obra"] + 1):
            im = bloqueado(p, fid, d)
            if im:
                dias[d] = {"sector": (dias.get(d) or {}).get("sector", ""), "tipo": "detenido",
                           "motivo": im.get("tipo", "")}
        salida[fid] = {str(d): v for d, v in sorted(dias.items())}
    return {"dias": salida, "fin_obra": proy["fin_obra"], "fin_base": fin_base(p)}


# ---------------------------------------------------------------------------
# Vista de edificio (Big Room): la obra como un edificio que crece piso a piso
# ---------------------------------------------------------------------------

def edificio(p: dict) -> dict:
    """
    Datos para la carta Gantt tipo edificio. Filas = sectores (pisos), carriles = frentes,
    columnas = días de obra. Cada pieza es un frente en un sector: real (lo que ya pasó) o
    proyectada, con su avance, y el programa base como sombra para comparar.
    Pausas = el frente espera al anterior; detenciones = imprevisto.
    """
    est = estado_actual(p)
    proy = proyectar(p, est)
    fin_b = p["base"]["fin"] if "base" in p else programa_base(p)["fin"]
    crono = cronograma(p)["dias"]
    piezas, pausas = [], []
    for f in p["frentes"]:
        fid, dur = f["id"], f["dias_plan_por_sector"]
        for s in p["sectores"]:
            ini = est["inicio"][fid].get(s) or proy["inicio"][fid].get(s)
            fin = est["fin"][fid].get(s) or proy["fin"][fid].get(s)
            if ini is None or fin is None:
                continue
            fb = fin_b[fid].get(s)
            av = est["avance"][fid][s]
            piezas.append({"frente": fid, "sector": s, "ini": ini, "fin": fin,
                           "ini_base": int(round(fb - dur + 1)) if fb else None, "fin_base": fb,
                           "avance": round(av, 3),
                           "estado": "hecha" if est["fin"][fid].get(s) else "en_curso" if est["inicio"][fid].get(s) else "pendiente"})
        dias = crono[fid]
        grupo = None
        for d in sorted(int(x) for x in dias):
            c = dias[str(d)]
            clave = (c["tipo"], c["sector"]) if c["tipo"] in ("espera", "detenido") and c["sector"] else None
            if grupo and clave == grupo["clave"] and d == grupo["hasta"] + 1:
                grupo["hasta"] = d
                continue
            if grupo:
                pausas.append(grupo)
            grupo = {"clave": clave, "frente": fid, "tipo": c["tipo"], "sector": c["sector"], "desde": d, "hasta": d,
                     "motivo": c.get("motivo", "")} if clave else None
        if grupo:
            pausas.append(grupo)
    for x in pausas:
        x.pop("clave", None)
    cods: dict[str, str] = {}
    usados: set[str] = set()
    for f in p["frentes"]:
        letras = lambda t: "".join(ch for ch in t.upper() if ch.isalpha())  # noqa: E731
        pal = [w for w in re.split(r"\W+", f["nombre"]) if len(w) > 2 and w.lower() not in ("con", "del", "los", "las", "por", "tipo")]
        cand = [letras(f["nombre"])[:2], "".join(letras(w)[:1] for w in pal[:2]), "".join(letras(w)[:1] for w in pal[:3]),
                letras(f["nombre"])[:3], letras(f["nombre"])[:4]]
        cod = next((c for c in cand if len(c) >= 2 and c not in usados), None)
        n = 1
        while cod is None:
            c = (cand[0] + str(n)); n += 1
            cod = c if c not in usados else None
        usados.add(cod)
        cods[f["id"]] = cod
    return {"sectores": list(p["sectores"]),
            "frentes": [{"id": f["id"], "nombre": f["nombre"], "capataz": f["capataz"], "codigo": cods[f["id"]]}
                        for f in p["frentes"]],
            "piezas": piezas, "pausas": pausas, "hoy": p["dia_actual"], "fin_obra": proy["fin_obra"],
            "fin_base": fin_base(p), "fecha_inicio": p.get("fecha_inicio", "2027-03-01"),
            "holgura": p.get("holgura_dias", 1)}
