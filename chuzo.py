"""
Chuzo: el agente de FaenApp.

- En la página: burbuja y chat para Jefe de Proyecto y Capataz (resumen de la semana,
  alertas numeradas, alternativas como botones, confirmación antes de cambiar la Gantt).
- En WhatsApp: recibe mensajes de los obreros (texto o audio transcrito), les pide
  confirmar, y avisa al capataz; envía alertas de revisión al Jefe de Proyecto y Capataz.

El envío real por WhatsApp usa Twilio si hay credenciales en .env; si no, queda
registrado como "simulado" y se ve en la pantalla de WhatsApp de la página.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import urllib.parse
import urllib.request

import agente
import almacen
from motor import (JORNADA_HORAS, choques, cronograma, estado_actual, estado_proyecto, fecha,
                   proyectar)

LINK_APP = os.getenv("FAENAPP_URL", "http://localhost:8000")


# ---------------------------------------------------------------------------
# Semanas
# ---------------------------------------------------------------------------

def semana_de(dia: int) -> int:
    return (dia - 1) // 7 + 1


def rango_semana(semana: int) -> tuple[int, int]:
    return (semana - 1) * 7 + 1, semana * 7


# ---------------------------------------------------------------------------
# Envío de WhatsApp y correo
# ---------------------------------------------------------------------------

def enviar_whatsapp(telefono: str, texto: str) -> str:
    """Envía un WhatsApp con Twilio si está configurado; si no, lo deja como simulado."""
    sid, token, desde = (os.getenv("TWILIO_ACCOUNT_SID"), os.getenv("TWILIO_AUTH_TOKEN"),
                         os.getenv("TWILIO_WHATSAPP_FROM"))
    estado = "simulado"
    if sid and token and desde and telefono:
        try:
            datos = urllib.parse.urlencode({"From": desde, "To": f"whatsapp:{telefono}", "Body": texto}).encode()
            req = urllib.request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                                         data=datos)
            req.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode())
            urllib.request.urlopen(req, timeout=15).read()
            estado = "enviado"
        except Exception as e:  # noqa: BLE001
            estado = f"error: {type(e).__name__}"
    almacen.wa_registrar(telefono, "saliente", texto, estado=estado)
    return estado


def avisar_usuario(uid_o_usuario, texto: str) -> None:
    u = uid_o_usuario if isinstance(uid_o_usuario, dict) else almacen.usuarios().get(uid_o_usuario)
    if u and u.get("telefono"):
        enviar_whatsapp(u["telefono"], texto)


def jefes(p: dict) -> list[dict]:
    us = almacen.usuarios()
    return [us[m["usuario"]] for m in p.get("equipo", []) if m["rol"] == "jefe" and m["usuario"] in us]


def capataz_de_frente(p: dict, fid: str) -> dict | None:
    us = almacen.usuarios()
    m = next((m for m in p.get("equipo", []) if m["rol"] == "capataz" and m["frente"] == fid), None)
    return us.get(m["usuario"]) if m else None


# ---------------------------------------------------------------------------
# Resumen semanal y alertas por perfil
# ---------------------------------------------------------------------------

def nombre_frente(p: dict, fid: str) -> str:
    return next((f["nombre"] for f in p["frentes"] if f["id"] == fid), fid)


def resumen_semana(p: dict, semana: int | None = None) -> list[str]:
    semana = semana or semana_de(p["dia_actual"])
    d0, d1 = rango_semana(semana)
    e = estado_proyecto(p)
    tareas = {t["id"]: t["nombre"] for f in p["frentes"] for t in f["tareas"]}
    regs = [r for r in p["registros"] if d0 <= r["dia"] <= min(d1, p["dia_actual"]) and r["tareas"]]
    lineas = [f"Semana {semana} ({fecha(p, d0)[:5]} al {fecha(p, d1)[:5]}) en {p['nombre']}:",
              f"• Avance general {round(e['avance'] * 100)}% (el programa base esperaba {round(e['avance_plan'] * 100)}%).",
              f"• Entrega proyectada {e['fecha_entrega']}; programa base {e['fecha_base']} "
              f"({'en plazo' if e['desviacion'] <= 0 else '+' + str(e['desviacion']) + ' días'})."]
    if regs:
        por_frente: dict[str, int] = {}
        for r in regs:
            por_frente[nombre_frente(p, r["frente"])] = por_frente.get(nombre_frente(p, r["frente"]), 0) + len(r["tareas"])
        lineas.append("• Tareas terminadas: " + ", ".join(f"{k} {v}" for k, v in por_frente.items()) + ".")
    imps = [i for i in p.get("imprevistos", []) if d0 <= i["dia"] <= d1]
    for i in imps:
        lineas.append(f"• Imprevisto en {nombre_frente(p, i['frente'])}: "
                      f"{agente.TIPOS_IMPREVISTO.get(i['tipo'], ('Otro',))[0].lower()}, {i['dias']} día(s).")
    proy = proyectar(p, estado_actual(p))
    chs = [c for c in choques(p, proy) if c["desde"] >= p["dia_actual"]]
    if chs:
        c = chs[0]
        lineas.append(f"• Próximo choque: {c['frente_nombre']} esperaría a {c['frente_previo_nombre']} en "
                      f"{c['sector']} desde el {fecha(p, c['desde'])} ({c['dias']} días).")
    return lineas


def alertas_jefe(p: dict) -> list[dict]:
    salida = []
    for pr in p["propuestas"]:
        if pr["estado"] != "pendiente":
            continue
        c = pr["choque"]
        imp = (pr.get("informe") or {}).get("imprevisto")
        motivo = None
        if imp:
            motivo = (f"{nombre_frente(p, imp['frente'])}: {agente.TIPOS_IMPREVISTO.get(imp['tipo'], ('Otro',))[0]}, "
                      f"{imp['dias']} día(s)." + (f" «{imp['texto']}»" if imp.get("texto") else ""))
        salida.append({"tipo": "propuesta", "id": pr["id"],
                       "titulo": f"{c['frente_nombre']} quedaría {c['dias']} días parada en {c['sector']}",
                       "motivo": motivo, "verificado_por": (imp or {}).get("verificado_por"),
                       "fecha": fecha(p, pr["creada_dia"])})
    return salida


def alertas_capataz(p: dict, u: dict) -> list[dict]:
    m = almacen.miembro(p, u["id"])
    fid = m["frente"] if m else None
    return [{"tipo": "mensaje", "id": x["id"], "titulo": f"Mensaje de {x['de_nombre']} ({nombre_frente(p, x['frente'])})",
             "motivo": x["texto"], "audio": x.get("audio", False), "fecha": fecha(p, x["dia"])}
            for x in p.get("mensajes", []) if x["estado"] == "por_verificar" and x["frente"] == fid]


def alertas_para(p: dict, u: dict) -> list[dict]:
    m = almacen.miembro(p, u["id"])
    if not m:
        return []
    if m["rol"] == "jefe":
        return alertas_jefe(p)
    if m["rol"] == "capataz":
        return alertas_capataz(p, u)
    return []


# ---------------------------------------------------------------------------
# Acciones del agente
# ---------------------------------------------------------------------------

def avisar_propuesta(p: dict, prop: dict | None) -> None:
    """Chuzo levanta una alerta pendiente de revisión: también la manda por WhatsApp a los jefes."""
    if not prop:
        return
    c = prop["choque"]
    texto = (f"Chuzo · {p['nombre']}: alerta pendiente de revisión. {c['frente_nombre']} quedaría "
             f"{c['dias']} días parada en {c['sector']} desde el {fecha(p, c['desde'])}. "
             f"Revisa las alternativas en FaenApp: {LINK_APP}")
    for j in jefes(p):
        avisar_usuario(j, texto)


def aprobar(p: dict, prop_id: str, alternativa: str, comentario: str, por: dict) -> dict:
    """El jefe confirma una alternativa: se aplica en la Gantt y se avisa a los capataces."""
    accion = "propia" if alternativa == "propia" else "aprobar"
    prop = agente.decidir(p, prop_id, accion, None if accion == "propia" else alternativa, comentario,
                          por["nombre"])
    if accion == "propia":
        for fid in {prop["choque"]["frente"], prop["choque"]["frente_previo"]}:
            cap = capataz_de_frente(p, fid)
            if cap:
                avisar_usuario(cap, f"Chuzo · {p['nombre']}: {por['nombre']} definió un cambio para "
                                    f"{prop['choque']['sector']}: «{comentario}». Revisa FaenApp.")
        return prop
    for m in prop["mensajes"].get(prop["decision"]["alternativa"], []):
        nombre = m["para"].split(" (")[0]
        u = almacen.usuario_por_nombre(nombre)
        if u:
            avisar_usuario(u, f"Chuzo · {p['nombre']}: {m['texto']}")
    return prop


def verificar_mensaje(p: dict, mid: str, capataz: dict, aceptar: bool, tipo: str, dias: int,
                      motivo: str) -> dict:
    """El capataz acepta (pasa a alerta para el jefe) o rechaza (con motivo) un mensaje de obrero."""
    msg = next((x for x in p.get("mensajes", []) if x["id"] == mid), None)
    if not msg:
        raise ValueError("Mensaje no encontrado")
    if msg["estado"] != "por_verificar":
        raise ValueError("Ese mensaje ya fue revisado")
    m = almacen.miembro(p, capataz["id"])
    if not m or m["rol"] != "capataz" or m["frente"] != msg["frente"]:
        raise PermissionError("Solo el capataz de ese frente puede verificarlo")
    obrero = almacen.usuarios().get(msg["de"])
    if not aceptar:
        if not motivo.strip():
            raise ValueError("Indica el motivo del rechazo")
        msg["estado"] = "rechazado"
        msg["verificacion"] = {"por": capataz["nombre"], "dia": p["dia_actual"], "motivo": motivo.strip()}
        almacen.bitacora(p, capataz["nombre"], f"Rechazó el mensaje de {msg['de_nombre']}: {motivo.strip()}",
                         "correccion")
        if obrero:
            avisar_usuario(obrero, f"Chuzo: {capataz['nombre']} revisó tu mensaje y no lo envió al jefe. "
                                   f"Motivo: {motivo.strip()}")
        return {"mensaje": msg, "propuesta": None}

    tipo = tipo if tipo in agente.TIPOS_IMPREVISTO else "otro"
    dias = max(1, min(30, int(dias or 1)))
    msg["estado"] = "aceptado"
    msg["verificacion"] = {"por": capataz["nombre"], "dia": p["dia_actual"], "motivo": motivo.strip(),
                           "tipo": tipo, "dias": dias}
    p.setdefault("imprevistos", []).append({
        "dia": p["dia_actual"], "frente": msg["frente"], "tipo": tipo, "dias": dias,
        "texto": msg["texto"] + (f" — {motivo.strip()}" if motivo.strip() else ""),
        "autor": msg["de_nombre"], "verificado_por": capataz["nombre"],
    })
    almacen.bitacora(p, capataz["nombre"],
                     f"Verificó el mensaje de {msg['de_nombre']} y lo levantó como alerta: "
                     f"{agente.TIPOS_IMPREVISTO[tipo][0].lower()}, {dias} día(s).", "imprevisto")
    prop = agente.revisar(p, nuevo_imprevisto=True)
    if prop:
        avisar_propuesta(p, prop)
    else:
        for j in jefes(p):
            avisar_usuario(j, f"Chuzo · {p['nombre']}: {capataz['nombre']} verificó un imprevisto en "
                              f"{nombre_frente(p, msg['frente'])} ({dias} día(s)). No genera choques entre frentes.")
    if obrero:
        avisar_usuario(obrero, f"Chuzo: {capataz['nombre']} verificó tu mensaje y lo envió al jefe de proyecto. ¡Gracias!")
    return {"mensaje": msg, "propuesta": prop}


# ---------------------------------------------------------------------------
# Reporte
# ---------------------------------------------------------------------------

def reporte(p: dict) -> dict:
    """Reporte de Chuzo: alertas, resumen, tareas, capacidad improductiva y alternativas comparadas."""
    pend = [x for x in p["propuestas"] if x["estado"] == "pendiente"]
    prop = pend[-1] if pend else None
    if prop is None:
        proy = proyectar(p, estado_actual(p))
        chs = [c for c in choques(p, proy) if c["desde"] >= p["dia_actual"]]
        if chs:
            c = chs[0]
            alts = agente.alternativas(p, c)
            rec = min(alts, key=lambda a: a["evaluacion"]["costo_total"])
            inf = agente._informe(p, proy, c)
            textos = agente._plantilla(p, c, alts, rec["id"], {f["id"]: f for f in p["frentes"]}, inf)
            prop = {"choque": c, "alternativas": alts, "recomendada": rec["id"], "informe": inf,
                    "explicacion": textos["explicacion"], "consejos": textos["consejos"],
                    "fuente_texto": "plantilla (reporte)"}
    semana = semana_de(p["dia_actual"])
    d0, _ = rango_semana(semana)
    nombres = {t["id"]: t["nombre"] for f in p["frentes"] for t in f["tareas"]}
    tareas = [{"fecha": fecha(p, r["dia"]), "frente": nombre_frente(p, r["frente"]), "sector": r["sector"],
               "tareas": [nombres.get(t, t) for t in r["tareas"]], "autor": r["autor"]}
              for r in p["registros"] if r["dia"] >= d0 and r["tareas"]]
    return {"proyecto": p["nombre"], "fecha": fecha(p, p["dia_actual"]), "semana": semana,
            "estado": estado_proyecto(p), "resumen": resumen_semana(p), "alertas": alertas_jefe(p),
            "tareas": tareas, "propuesta": prop}


def reporte_texto(r: dict) -> str:
    lineas = [f"Reporte de Chuzo — {r['proyecto']} — {r['fecha']}", ""] + r["resumen"] + [""]
    if r["alertas"]:
        lineas.append("Alertas pendientes:")
        lineas += [f"{i}. {a['titulo']}" for i, a in enumerate(r["alertas"], 1)]
    prop = r.get("propuesta")
    if prop:
        lineas += ["", "Alternativas comparadas:"]
        for a in prop["alternativas"]:
            e = a["evaluacion"]
            lineas.append(f"- {a['nombre']}: entrega {e['fecha_entrega']}, costo total ${e['costo_total']:,}".replace(",", "."))
    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# Chat libre con Chuzo (Ollama) para Jefe de Proyecto y Capataz
# ---------------------------------------------------------------------------

INSTRUCCIONES_CHAT = """Eres Chuzo, el agente de coordinación de obra de FaenApp, en Chile.
Respondes al {rol} {nombre} sobre el proyecto, usando SOLO los datos entregados.
Sé breve (máximo 90 palabras), concreto y en español de Chile. Si te piden algo que los datos
no incluyen (por ejemplo el clima de mañana o una ley), dilo con honestidad y sugiere a quién
consultar. No inventes cifras. No das instrucciones de seguridad: deriva al prevencionista."""


def _contexto(p: dict, u: dict) -> dict:
    e = estado_proyecto(p)
    return {"proyecto": p["nombre"], "hoy": fecha(p, p["dia_actual"]), "estado": e,
            "resumen_semana": resumen_semana(p), "alertas_pendientes": [a["titulo"] for a in alertas_para(p, u)],
            "frentes": [{"nombre": f["nombre"], "capataz": f["capataz"], "dotacion": f["dotacion"]} for f in p["frentes"]],
            "imprevistos_vigentes": [i for i in p.get("imprevistos", []) if i["dia"] + i["dias"] >= p["dia_actual"]]}


def preguntar(p: dict, u: dict, texto: str) -> dict:
    texto = (texto or "").strip()[:600]
    m = almacen.miembro(p, u["id"])
    rol = almacen.ROLES[m["rol"]] if m else "usuario"
    proveedor = os.getenv("IA_PROVEEDOR", "ollama").lower()
    if proveedor == "ollama":
        try:
            cuerpo = json.dumps({
                "model": os.getenv("OLLAMA_MODEL", "llama3.1:8b"), "stream": False,
                "options": {"temperature": 0.3},
                "messages": [
                    {"role": "system", "content": INSTRUCCIONES_CHAT.format(rol=rol, nombre=u["nombre"])},
                    {"role": "user", "content": "Datos del proyecto:\n" + json.dumps(_contexto(p, u), ensure_ascii=False)
                     + "\n\nPregunta: " + texto},
                ],
            }).encode()
            url = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/") + "/api/chat"
            req = urllib.request.Request(url, data=cuerpo, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=float(os.getenv("OLLAMA_TIMEOUT", "120"))) as r:
                respuesta = json.loads(r.read())["message"]["content"].strip()
            if respuesta:
                return {"texto": respuesta, "fuente": os.getenv("OLLAMA_MODEL", "llama3.1:8b")}
        except Exception:  # noqa: BLE001
            pass
    return {"texto": _respuesta_reglas(p, u, texto), "fuente": "reglas"}


def _respuesta_reglas(p: dict, u: dict, texto: str) -> str:
    t = texto.lower()
    e = estado_proyecto(p)
    if any(k in t for k in ("resumen", "semana", "cómo va", "como va", "estado")):
        return "\n".join(resumen_semana(p))
    if any(k in t for k in ("entrega", "plazo", "termina", "atraso")):
        return (f"La entrega proyectada es el {e['fecha_entrega']} y el programa base dice {e['fecha_base']} "
                f"({'en plazo' if e['desviacion'] <= 0 else '+' + str(e['desviacion']) + ' días'}).")
    if "alerta" in t:
        al = alertas_para(p, u)
        return ("No tienes alertas pendientes." if not al else
                "Tienes estas alertas:\n" + "\n".join(f"{i}. {a['titulo']}" for i, a in enumerate(al, 1))
                + "\nEscribe el número para revisarla.")
    if any(k in t for k in ("clima", "lluvia", "tiempo")):
        return ("Todavía no estoy conectado a un servicio del clima. Si llueve y se detiene un frente, "
                "pídele al capataz que lo informe como imprevisto y recalculo el programa.")
    if any(k in t for k in ("ley", "norma", "decreto")):
        return "No reviso normativa: consúltalo con el prevencionista o el ITO de la obra."
    return ("Puedo darte el resumen de la semana, la fecha de entrega o tus alertas pendientes. "
            "Escribe por ejemplo «resumen» o el número de una alerta.")


# ---------------------------------------------------------------------------
# WhatsApp: conversación con los obreros
# ---------------------------------------------------------------------------

def _es_si(t: str) -> bool:
    return t.strip().lower() in ("1", "si", "sí", "s", "ok", "dale", "ya", "enviar")


def _es_no(t: str) -> bool:
    return t.strip().lower() in ("2", "no", "n", "corregir")


def whatsapp_entrante(telefono: str, texto: str, audio: bool = False) -> list[str]:
    """
    Procesa un mensaje entrante de WhatsApp y devuelve las respuestas de Chuzo.
    Sirve para el webhook real (Twilio) y para el simulador de la página.
    """
    telefono = almacen.normalizar_telefono(telefono)
    texto = (texto or "").strip()
    almacen.wa_registrar(telefono, "entrante", texto, audio=audio)
    respuestas = _procesar(telefono, texto, audio)
    for r in respuestas:
        almacen.wa_registrar(telefono, "saliente", r, estado="respuesta")
    return respuestas


def _procesar(telefono: str, texto: str, audio: bool) -> list[str]:
    u = almacen.usuario_por_telefono(telefono)
    if not u:
        return ["Hola, soy Chuzo de FaenApp 👷. Tu número no está registrado en ningún proyecto. "
                "Pídele a tu jefe de proyecto que te envíe la invitación."]
    if u["rol"] != "obrero":
        return [f"Hola {u['nombre'].split()[0]}, por WhatsApp te aviso de las alertas por revisar. "
                f"Para revisarlas y decidir, entra a FaenApp: {LINK_APP}"]

    ses = almacen.wa_sesion(telefono)
    estado = ses.get("estado", "inicio")
    proyectos = [p for p in almacen.proyectos_de(u)]
    if texto.lower() in ("hola", "menu", "menú", "inicio", "cancelar"):
        estado = "inicio"

    def preguntar_alerta(p):
        m = almacen.miembro(p, u["id"])
        cap = capataz_de_frente(p, m["frente"]) if m else None
        almacen.wa_guardar_sesion(telefono, {"estado": "preguntar_alerta", "proyecto": p["id"]})
        return (f"Proyecto {p['nombre']} ✅. ¿Quieres enviar una alerta a tu capataz"
                f"{' ' + cap['nombre'] if cap else ''}?\n1. Sí\n2. No")

    if estado == "inicio":
        if not proyectos:
            return [f"Hola {u['nombre'].split()[0]}, aún no estás asignado a un proyecto."]
        saludo = f"Hola {u['nombre'].split()[0]}, soy Chuzo 👷 de FaenApp."
        if len(proyectos) == 1:
            return [saludo, preguntar_alerta(proyectos[0])]
        almacen.wa_guardar_sesion(telefono, {"estado": "elegir_proyecto", "opciones": [p["id"] for p in proyectos]})
        return [saludo + " ¿De qué proyecto me escribes? Responde con el número:\n"
                + "\n".join(f"{i}. {p['nombre']}" for i, p in enumerate(proyectos, 1))]

    if estado == "elegir_proyecto":
        ops = ses.get("opciones", [])
        if texto.isdigit() and 1 <= int(texto) <= len(ops):
            return [preguntar_alerta(almacen.cargar(ops[int(texto) - 1]))]
        return ["Responde solo con el número del proyecto, por ejemplo 1."]

    if estado == "preguntar_alerta":
        if _es_si(texto):
            almacen.wa_guardar_sesion(telefono, {"estado": "escribir", "proyecto": ses["proyecto"]})
            return ["Cuéntame qué pasó. Puedes escribirlo o mandar un audio 🎤."]
        if _es_no(texto):
            almacen.wa_guardar_sesion(telefono, {"estado": "inicio"})
            return ["Listo. Cuando necesites avisar algo, escríbeme «hola»."]
        return ["Responde 1 para enviar una alerta o 2 para salir."]

    if estado == "escribir":
        if len(texto) < 4:
            return ["Cuéntame un poco más de lo que pasó, por favor."]
        almacen.wa_guardar_sesion(telefono, {"estado": "confirmar", "proyecto": ses["proyecto"],
                                             "borrador": texto, "audio": audio})
        if audio:
            return [f"Transcribí tu audio:\n«{texto}»\n¿Está correcto?\n1. Sí, enviar al capataz\n2. No, corregir"]
        return [f"Tu mensaje:\n«{texto}»\n¿Lo envío al capataz?\n1. Sí, enviar\n2. No, corregir"]

    if estado == "confirmar":
        if _es_si(texto):
            with almacen.BLOQUEO:
                p = almacen.cargar(ses["proyecto"])
                m = almacen.miembro(p, u["id"])
                msg = {"id": secrets.token_hex(4), "dia": p["dia_actual"], "de": u["id"], "de_nombre": u["nombre"],
                       "frente": m["frente"] if m else None, "texto": ses["borrador"],
                       "audio": ses.get("audio", False), "estado": "por_verificar"}
                p.setdefault("mensajes", []).append(msg)
                almacen.bitacora(p, u["nombre"], f"Envió un mensaje por WhatsApp para revisar: «{msg['texto']}»",
                                 "mensaje")
                almacen.guardar(p)
                cap = capataz_de_frente(p, msg["frente"]) if msg["frente"] else None
            almacen.wa_guardar_sesion(telefono, {"estado": "inicio"})
            if cap:
                avisar_usuario(cap, f"Chuzo · {p['nombre']}: tienes un mensaje de {u['nombre']} por revisar y aprobar. "
                                    f"Revísalo en FaenApp: {LINK_APP}")
            return [f"Enviado ✅{' a ' + cap['nombre'] if cap else ''}. Te aviso cuando lo revise."]
        if _es_no(texto):
            almacen.wa_guardar_sesion(telefono, {"estado": "escribir", "proyecto": ses["proyecto"]})
            return ["Ok, escríbelo de nuevo o manda otro audio."]
        return ["Responde 1 para enviarlo o 2 para corregirlo."]

    almacen.wa_guardar_sesion(telefono, {"estado": "inicio"})
    return ["Escríbeme «hola» para empezar."]


# ---------------------------------------------------------------------------
# Vista de proyecto según perfil
# ---------------------------------------------------------------------------

def vista_proyecto(p: dict, u: dict) -> dict:
    from motor import resumen_tablero

    m = almacen.miembro(p, u["id"])
    rol = m["rol"]
    us = almacen.usuarios()
    hoy = {r["frente"] for r in p["registros"] if r["dia"] == p["dia_actual"]}
    vista = {
        "id": p["id"], "nombre": p["nombre"], "rol": rol, "rol_nombre": almacen.ROLES[rol],
        "mi_frente": m["frente"], "dia_actual": p["dia_actual"], "fecha_actual": fecha(p, p["dia_actual"]),
        "fecha_inicio": p.get("fecha_inicio", "2027-03-01"), "semana_actual": semana_de(p["dia_actual"]),
        "sectores": p["sectores"], "estado": estado_proyecto(p), "cronograma": cronograma(p),
        "frentes": [{"id": f["id"], "nombre": f["nombre"], "capataz": f["capataz"], "dotacion": f["dotacion"],
                     "tareas": f["tareas"] if rol != "obrero" else [], "registro_hoy": f["id"] in hoy}
                    for f in p["frentes"]],
        "tablero": resumen_tablero(p),
        "imprevistos": [{**i, "frente_nombre": nombre_frente(p, i["frente"]), "hasta_fecha": fecha(p, i["dia"] + i["dias"])}
                        for i in p.get("imprevistos", []) if i["dia"] + i["dias"] >= p["dia_actual"]],
        "tipos_imprevisto": {k: v[0] for k, v in agente.TIPOS_IMPREVISTO.items()},
        "agente_activo": p.get("agente_activo", True),
    }
    if rol in ("jefe", "capataz"):
        vista["alertas"] = alertas_para(p, u)
        vista["resumen"] = resumen_semana(p)
        vista["mensajes"] = [x for x in p.get("mensajes", []) if rol == "jefe" or x["frente"] == m["frente"]][-30:]
    if rol == "jefe":
        vista["propuestas"] = list(reversed(p["propuestas"]))
        vista["bitacora"] = list(reversed(p["bitacora"][-60:]))
        vista["equipo"] = [{"nombre": us[x["usuario"]]["nombre"], "rol": almacen.ROLES[x["rol"]],
                            "frente": nombre_frente(p, x["frente"]) if x["frente"] else "—",
                            "telefono": us[x["usuario"]]["telefono"], "email": us[x["usuario"]]["email"]}
                           for x in p.get("equipo", []) if x["usuario"] in us]
        vista["invitaciones"] = [{k: i[k] for k in ("nombre", "email", "rol", "usada", "token")}
                                 for i in almacen.invitaciones_de(p["id"])]
    return vista
