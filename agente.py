"""
Agente de coordinación de FaenApp.

Qué hace solo (sin pedir permiso):
  - Revisa la obra cada vez que un jefe de terreno cierra su día y al cambiar de día.
  - Detecta el próximo choque entre frentes dentro de la ventana de anticipación.
  - Evalúa alternativas (motor.py) y elige una recomendada por costo total.
  - Redacta la explicación para el jefe de obra y los avisos para cada jefe de terreno.

Qué necesita aprobación humana:
  - Aplicar cualquier cambio de programa (reforzar o ajustar un frente).
  - Enviar los avisos a las cuadrillas.

Todo queda en la bitácora del proyecto: qué detectó, qué propuso, quién aprobó
o rechazó y con qué comentario.
"""

from __future__ import annotations

import json
import os
import uuid

from pathlib import Path

from almacen import bitacora
from motor import (alternativas, avance_general, capacidad_improductiva, choques, estado_actual,
                   fecha, fin_base, proyectar, supuestos_generales)

ALTERNATIVAS = ("esperar", "reforzar", "ajustar", "combinada")
TIPOS_IMPREVISTO = {
    "retraso_proveedor": ("Retraso de proveedor", ["proveedor", "logistica", "materiales"]),
    "falta_material": ("Falta de material", ["materiales", "logistica", "proveedor"]),
    "falta_personal": ("Falta de personal", ["mano_de_obra"]),
    "equipo_detenido": ("Equipo o maquinaria detenida", ["logistica", "equipamiento"]),
    "clima": ("Clima", ["coordinacion"]),
    "error_diseno": ("Error o cambio de diseño", ["diseno", "coordinacion"]),
    "otro": ("Otro", ["coordinacion"]),
}

VENTANA_ANTICIPACION = 10  # días hacia adelante que revisa el agente
MIN_DIAS_ESPERA = 2        # esperas más cortas no ameritan molestar al jefe de obra
MODELO = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")


def _clp(n: float) -> str:
    return "$" + f"{round(n):,}".replace(",", ".")


def _casos(etiquetas: list[str], maximo: int = 3) -> list[dict]:
    """Casos chilenos de referencia (casos.json) que comparten etiquetas con la situación."""
    try:
        casos = json.loads((Path(__file__).parent / "casos.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    puntaje = [(len(set(c.get("etiquetas", [])) & set(etiquetas)), c) for c in casos]
    return [c for n, c in sorted(puntaje, key=lambda x: -x[0]) if n > 0][:maximo]


def _imprevisto_relevante(p: dict, choque: dict) -> dict | None:
    """El imprevisto vigente más reciente de los frentes del choque (o de la obra)."""
    vigentes = [im for im in p.get("imprevistos", []) if im["dia"] + im["dias"] >= p["dia_actual"]]
    propios = [im for im in vigentes if im["frente"] in (choque["frente"], choque["frente_previo"])]
    lista = propios or vigentes
    return dict(lista[-1]) if lista else None


def _informe(p: dict, proy: dict, choque: dict) -> dict:
    """Foto de la obra al momento de la alerta: lo que va al reporte y a la ventana de consejos."""
    imp = _imprevisto_relevante(p, choque)
    etiquetas = TIPOS_IMPREVISTO.get(imp["tipo"], TIPOS_IMPREVISTO["otro"])[1] if imp else ["coordinacion"]
    cap = capacidad_improductiva(p, proy)
    fb = fin_base(p)
    return {
        "dia": p["dia_actual"],
        "fecha": fecha(p, p["dia_actual"]),
        "fin_base": fb, "fecha_base": fecha(p, fb),
        "fin_proyectado": proy["fin_obra"], "fecha_proyectada": fecha(p, proy["fin_obra"]),
        "desviacion": proy["fin_obra"] - fb,
        "avance_general": round(avance_general(p, estado_actual(p)), 3),
        "imprevisto": imp,
        "capacidad": cap[:6],
        "capacidad_total": {"horas_persona": sum(c["horas_persona"] for c in cap),
                            "costo": sum(c["costo"] for c in cap), "tramos": len(cap)},
        "casos": _casos(etiquetas),
        "supuestos": supuestos_generales(p),
        "fecha_choque": fecha(p, choque["desde"]),
    }


def revisar(p: dict, nuevo_imprevisto: bool = False) -> dict | None:
    """
    Crea una propuesta si hay un choque nuevo dentro de la ventana. Devuelve la propuesta o None.
    Con un imprevisto nuevo se vuelve a evaluar todo: las propuestas pendientes quedan reemplazadas.
    """
    if not p.get("agente_activo", True):
        return None
    proy = proyectar(p, estado_actual(p))
    todos = choques(p, proy)
    vigentes = {(c["frente"], c["sector"]) for c in todos}
    for pr in p["propuestas"]:
        if pr["estado"] != "pendiente":
            continue
        if nuevo_imprevisto:
            pr["estado"] = "reemplazada"
            pr["decision"] = {"por": "Chuzo", "dia": p["dia_actual"],
                              "comentario": "Se registró un imprevisto: la propuesta se recalculó."}
        elif (pr["choque"]["frente"], pr["choque"]["sector"]) not in vigentes:
            pr["estado"] = "resuelta"
            pr["decision"] = {"por": "Chuzo", "dia": p["dia_actual"],
                              "comentario": "El choque ya no aparece en la proyección."}
            bitacora(p, "Chuzo", f"Cerró la propuesta sobre {pr['choque']['frente_nombre']} en "
                     f"{pr['choque']['sector']}: con el avance real ya no se prevé espera.", "info")
    lista = [c for c in todos
             if 0 <= c["en_dias"] <= VENTANA_ANTICIPACION and c["dias"] >= MIN_DIAS_ESPERA]
    tratados = set() if nuevo_imprevisto else {
        (pr["choque"]["frente"], pr["choque"]["sector"])
        for pr in p["propuestas"]
        if pr["estado"] in ("pendiente", "aprobada", "rechazada", "resuelta")
    }
    nuevos = [c for c in lista if (c["frente"], c["sector"]) not in tratados]
    if not nuevos:
        return None
    choque = nuevos[0]
    alts = alternativas(p, choque)
    recomendada = min(alts, key=lambda a: a["evaluacion"]["costo_total"])
    frentes = {f["id"]: f for f in p["frentes"]}
    informe = _informe(p, proy, choque)
    textos, fuente = redactar(p, choque, alts, recomendada["id"], frentes, informe)

    propuesta = {
        "id": uuid.uuid4().hex[:8],
        "creada_dia": p["dia_actual"],
        "choque": choque,
        "alternativas": alts,
        "recomendada": recomendada["id"],
        "explicacion": textos["explicacion"],
        "mensajes": textos["mensajes"],
        "consejos": textos["consejos"],
        "informe": informe,
        "fuente_texto": fuente,
        "estado": "pendiente",
        "decision": None,
    }
    p["propuestas"].append(propuesta)
    bitacora(
        p, "Chuzo",
        f"Detectó que {choque['frente_nombre']} alcanzará a {choque['frente_previo_nombre']} "
        f"en {choque['sector']} el {informe['fecha_choque']} y quedaría {choque['dias']} día(s) "
        f"parada. Propuso: {recomendada['nombre']}. Espera aprobación del jefe de obra.",
        "alerta",
    )
    return propuesta


def decidir(p: dict, pid: str, accion: str, alternativa: str | None,
            comentario: str, por: str) -> dict:
    prop = next((x for x in p["propuestas"] if x["id"] == pid), None)
    if prop is None:
        raise ValueError("Propuesta no encontrada")
    if prop["estado"] != "pendiente":
        raise ValueError("La propuesta ya fue resuelta")

    if accion == "propia":
        texto = (comentario or "").strip()
        if not texto:
            raise ValueError("Escribe la alternativa que quieres aplicar")
        prop["estado"] = "aprobada"
        prop["decision"] = {"por": por, "dia": p["dia_actual"], "comentario": texto, "alternativa": "propia"}
        bitacora(p, por, f"Definió una alternativa propia: {texto}", "decision")
        return prop

    if accion == "rechazar":
        prop["estado"] = "rechazada"
        prop["decision"] = {"por": por, "dia": p["dia_actual"], "comentario": comentario}
        bitacora(p, por, f"Rechazó la propuesta de Chuzo. Motivo: {comentario or 'sin comentario'}.", "decision")
        return prop

    if accion != "aprobar":
        raise ValueError("Acción desconocida")
    alt = next((a for a in prop["alternativas"] if a["id"] == (alternativa or prop["recomendada"])), None)
    if alt is None:
        raise ValueError("Alternativa desconocida")

    frentes = {f["id"]: f for f in p["frentes"]}
    for fid, cambios in alt["cambios"].items():
        f = frentes[fid]
        if "mult_ritmo" in cambios:  # refuerzos sucesivos se acumulan
            f["mult_ritmo"] = round(f.get("mult_ritmo", 1.0) * cambios["mult_ritmo"], 3)
        if "ritmo_max" in cambios:
            f["ritmo_max"] = cambios["ritmo_max"]
        f["cambio_desde"] = p["dia_actual"]

    prop["estado"] = "aprobada"
    prop["decision"] = {"por": por, "dia": p["dia_actual"], "comentario": comentario,
                        "alternativa": alt["id"]}
    bitacora(p, por, f"Aprobó: {alt['nombre']}. {comentario}".strip(), "decision")
    for m in prop["mensajes"].get(alt["id"], []):
        bitacora(p, "Chuzo", f"Aviso enviado a {m['para']}: «{m['texto']}»", "mensaje")
    return prop


# ---------------------------------------------------------------------------
# Redacción: modelo generativo o plantilla
# ---------------------------------------------------------------------------

INSTRUCCIONES = """Eres Chuzo, el agente de coordinación de FaenApp, en una obra de construcción en Chile.
El motor ya calculó un choque entre dos frentes de trabajo y cuatro alternativas con sus costos,
el estado del programa y, si lo hay, un imprevisto informado por un jefe de terreno.
Responde SOLO con un objeto JSON válido, sin texto antes ni después, con esta forma exacta:
{"explicacion": "...", "consejos": ["...", "..."],
 "mensajes": {"esperar": [...], "reforzar": [...], "ajustar": [...], "combinada": [...]}}

- "explicacion": para el jefe de obra, en Markdown, máximo 110 palabras: qué va a pasar,
  por qué recomiendas la alternativa marcada y el principal riesgo de aplicarla.
- "consejos": de 3 a 4 consejos prácticos y concretos para el jefe de obra antes de decidir,
  de máximo 30 palabras cada uno (qué confirmar en terreno, con quién, qué riesgo vigilar).
  Si hay imprevisto, el primero es confirmarlo con el jefe de terreno. No des instrucciones de
  seguridad ni cites leyes.
- "mensajes": para cada alternativa, la lista de avisos que se enviarían si se aprueba,
  como {"para": "<nombre del jefe de terreno> (<frente>)", "texto": "<aviso>"}. Un aviso por jefe de terreno
  afectado, máximo 45 palabras, en español de Chile, directo y respetuoso, como un mensaje
  de WhatsApp de la oficina de obra. Di qué cambia desde mañana y en qué sector.
  Para "esperar", avisa al frente que quedará parado para que planifique tareas alternativas.

Reglas: usa solo las cifras entregadas, montos en pesos con punto de miles, no inventes
nombres ni fechas. Usa las fechas en formato dd-mm-aaaa que vienen en los datos.
Escribe siempre en español."""


def _proveedor() -> str:
    """ollama, anthropic o plantilla. Por defecto: ollama."""
    return os.getenv("IA_PROVEEDOR", "ollama").strip().lower()


def _datos_para_modelo(p, choque, alts, recomendada, informe) -> str:
    datos = {
        "proyecto": p["nombre"],
        "fecha_hoy": informe["fecha"],
        "choque": {**choque, "fecha": informe["fecha_choque"]},
        "programa": {"entrega_programa_base": informe["fecha_base"],
                     "entrega_proyectada": informe["fecha_proyectada"],
                     "desviacion_dias": informe["desviacion"],
                     "avance_general_pct": round(informe["avance_general"] * 100)},
        "imprevisto": informe["imprevisto"],
        "capataces": {f["nombre"]: f["capataz"] for f in p["frentes"]},
        "alternativas": [
            {"id": a["id"], "nombre": a["nombre"], "accion": a["accion"],
             "entrega": a["evaluacion"]["fecha_entrega"],
             "desviacion_dias": a["evaluacion"]["desviacion"],
             "horas_persona_paradas": a["evaluacion"]["horas_persona_espera"],
             "costo_extra": _clp(a["evaluacion"]["costo_extra"]),
             "costo_atraso": _clp(a["evaluacion"]["costo_atraso"]),
             "costo_total": _clp(a["evaluacion"]["costo_total"]),
             "supuestos": a["supuestos"]}
            for a in alts
        ],
        "recomendada": recomendada,
    }
    return json.dumps(datos, ensure_ascii=False)


def _llamar_ollama(datos: str) -> str:
    """Llama al servidor de Ollama (local o en el Mac de una compañera) sin librerías extra."""
    import urllib.request

    url = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/") + "/api/chat"
    cuerpo = json.dumps({
        "model": os.getenv("OLLAMA_MODEL", "llama3.1:8b"),
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.3},
        "messages": [{"role": "system", "content": INSTRUCCIONES},
                     {"role": "user", "content": datos}],
    }).encode()
    req = urllib.request.Request(url, data=cuerpo, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=float(os.getenv("OLLAMA_TIMEOUT", "120"))) as r:
        return json.loads(r.read())["message"]["content"]


def _llamar_anthropic(datos: str) -> str:
    import anthropic

    r = anthropic.Anthropic().messages.create(
        model=MODELO, max_tokens=1400, system=INSTRUCCIONES,
        messages=[{"role": "user", "content": datos}],
    )
    return "".join(b.text for b in r.content if b.type == "text")


def _mezclar(texto: str, plantilla: dict) -> tuple[dict, int]:
    """
    Toma del modelo solo lo que viene bien formado y completa el resto con la plantilla.
    Un modelo pequeño puede equivocarse en el formato: así la propuesta nunca queda rota.
    Devuelve el resultado y cuántas partes vinieron del modelo.
    """
    texto = texto.strip()
    salida = json.loads(texto[texto.find("{"): texto.rfind("}") + 1])
    res = {"explicacion": plantilla["explicacion"], "mensajes": dict(plantilla["mensajes"]),
           "consejos": list(plantilla["consejos"])}
    usadas = 0
    if isinstance(salida.get("explicacion"), str) and len(salida["explicacion"].strip()) > 20:
        res["explicacion"] = salida["explicacion"].strip()
        usadas += 1
    mensajes = salida.get("mensajes") if isinstance(salida.get("mensajes"), dict) else {}
    consejos = salida.get("consejos")
    if isinstance(consejos, list):
        limpios = [c.strip() for c in consejos if isinstance(c, str) and len(c.strip()) > 10][:5]
        if len(limpios) >= 2:
            res["consejos"] = limpios
            usadas += 1
    for alt in ALTERNATIVAS:
        lista = mensajes.get(alt)
        if (isinstance(lista, list) and lista
                and all(isinstance(m, dict) and isinstance(m.get("para"), str)
                        and isinstance(m.get("texto"), str) and m["texto"].strip() for m in lista)):
            res["mensajes"][alt] = [{"para": m["para"].strip(), "texto": m["texto"].strip()} for m in lista]
            usadas += 1
    return res, usadas


def redactar(p, choque, alts, recomendada, frentes, informe) -> tuple[dict, str]:
    plantilla = _plantilla(p, choque, alts, recomendada, frentes, informe)
    proveedor = _proveedor()
    if proveedor == "anthropic" and not os.getenv("ANTHROPIC_API_KEY"):
        return plantilla, "plantilla (falta ANTHROPIC_API_KEY)"
    if proveedor not in ("ollama", "anthropic"):
        return plantilla, "plantilla"
    nombre = (os.getenv("OLLAMA_MODEL", "llama3.1:8b") if proveedor == "ollama" else MODELO)
    try:
        datos = _datos_para_modelo(p, choque, alts, recomendada, informe)
        texto = _llamar_ollama(datos) if proveedor == "ollama" else _llamar_anthropic(datos)
        res, usadas = _mezclar(texto, plantilla)
        if usadas == 0:
            return plantilla, f"plantilla ({nombre} respondió en un formato no válido)"
        if usadas < 6:
            return res, f"{nombre}, completado con plantilla"
        return res, f"{nombre}"
    except Exception as e:  # noqa: BLE001  sin conexión, modelo no descargado, tiempo agotado…
        return plantilla, f"plantilla (no se pudo usar {nombre}: {type(e).__name__})"


def _plantilla(p, choque, alts, recomendada, frentes, informe) -> dict:
    rap = frentes[choque["frente"]]
    len_ = frentes[choque["frente_previo"]]
    por_id = {a["id"]: a for a in alts}
    rec = por_id[recomendada]
    base = por_id["esperar"]["evaluacion"]
    ahorro = base["costo_total"] - rec["evaluacion"]["costo_total"]
    dias = base["fin_obra"] - rec["evaluacion"]["fin_obra"]
    imp = informe.get("imprevisto")
    explicacion = (
        f"**{rap['nombre']}** llegará a **{choque['sector']}** el {informe['fecha_choque']} "
        f"y quedaría **{choque['dias']} días parada** esperando a {len_['nombre']}. "
        f"La entrega proyectada es el {informe['fecha_proyectada']}, "
        f"{informe['desviacion']} día(s) después del programa base ({informe['fecha_base']}).\n\n"
        f"Recomiendo **{rec['nombre']}**: {rec['accion']} "
    )
    if rec["id"] != "esperar":
        explicacion += (
            f"Frente a no hacer nada, el costo total baja en {_clp(ahorro)}"
            + (f" y la entrega se adelanta {dias} días." if dias > 0 else ".")
        )
    explicacion += " Es una propuesta: decide el jefe de obra."

    consejos = []
    if imp:
        consejos.append(f"Confirma con el jefe de terreno el imprevisto de {frentes[imp['frente']]['nombre']} "
                        f"({TIPOS_IMPREVISTO.get(imp['tipo'], ('Otro',))[0].lower()}, {imp['dias']} días) antes de decidir.")
    if rec["id"] in ("reforzar", "combinada"):
        consejos.append(f"Confirma con {len_['capataz']} que hay espacio y frente de trabajo para "
                        f"{len_['refuerzo']['descripcion']} sin interferir con otras cuadrillas.")
    if rec["id"] in ("ajustar", "combinada"):
        consejos.append("Antes de reasignar, verifica que el sector de destino esté liberado: accesos y "
                        "condiciones de seguridad confirmados por terreno.")
    hh = base["horas_persona_espera"]
    if hh:
        consejos.append(f"Sin intervenir hay {hh:,} horas-persona paradas proyectadas. ".replace(",", ".")
                        + "No es ahorro de nómina: si se reasignan a trabajo útil, mejora el aprovechamiento.")
    if rec["evaluacion"]["costo_extra"] > 0:
        consejos.append("El refuerzo tiene impacto económico: valida el costo y el contrato con el administrador de obra.")
    if len(consejos) < 3:
        consejos.append(f"Revisa mañana el cierre de {len_['nombre']}: si su ritmo no mejora, Chuzo "
                        "volverá a alertar con datos nuevos.")

    sector = choque["sector"]
    nom = lambda f: f["capataz"].split()[0]
    aviso_refuerzo = {"para": f"{len_['capataz']} ({len_['nombre']})",
                      "texto": f"Hola {nom(len_)}: desde mañana se suma {len_['refuerzo']['descripcion']} a tu frente "
                               f"para liberar {sector} antes. Coordinemos hoy dónde parten."}
    personas = por_id.get("ajustar", {}).get("personas_reasignadas", 0)
    mensajes = {
        "esperar": [
            {"para": f"{rap['capataz']} ({rap['nombre']})",
             "texto": f"Hola {nom(rap)}: {sector} no estará liberado el {informe['fecha_choque']}. "
                      f"Se estiman {choque['dias']} días de espera. Por favor planifica tareas pendientes en pisos ya liberados."},
        ],
        "reforzar": [
            aviso_refuerzo,
            {"para": f"{rap['capataz']} ({rap['nombre']})",
             "texto": f"Hola {nom(rap)}: reforzamos {len_['nombre']} para que {sector} se libere antes. "
                      f"Sigue con tu programa; te avisamos si cambia la fecha."},
        ],
        "ajustar": [
            {"para": f"{rap['capataz']} ({rap['nombre']})",
             "texto": f"Hola {nom(rap)}: desde mañana ajustamos tu ritmo al de {len_['nombre']} para no llegar a "
                      f"{sector} antes de que esté libre. Unas {personas} personas pasan a tareas pendientes de otros pisos."},
        ],
        "combinada": [
            aviso_refuerzo,
            {"para": f"{rap['capataz']} ({rap['nombre']})",
             "texto": f"Hola {nom(rap)}: reforzamos {len_['nombre']} y, para no llegar antes a {sector}, "
                      f"{por_id.get('combinada', {}).get('personas_reasignadas', 0)} personas de tu cuadrilla pasan a tareas pendientes de otros pisos desde mañana."},
        ],
    }
    return {"explicacion": explicacion, "mensajes": mensajes, "consejos": consejos[:5]}
