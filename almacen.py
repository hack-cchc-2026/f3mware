"""
Datos de FaenApp: proyectos, usuarios, sesiones, invitaciones, WhatsApp y correos.

Todo se guarda en archivos JSON dentro de `datos/` (suficiente para un piloto).
Las funciones que modifican datos deben llamarse con BLOQUEO tomado (ver app.py).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

CARPETA = Path(__file__).parent / "datos"
PROYECTOS = CARPETA / "proyectos"
BLOQUEO = threading.RLock()

ROLES = {"jefe": "Administrador de Obra", "capataz": "Jefe de Terreno", "obrero": "Obrero"}
CLAVE_DEMO = "faenapp2027"


def _asegurar_carpetas() -> None:
    PROYECTOS.mkdir(parents=True, exist_ok=True)


def _leer(nombre: str, defecto):
    ruta = CARPETA / nombre
    if not ruta.exists():
        return defecto
    return json.loads(ruta.read_text(encoding="utf-8"))


def _escribir(nombre: str, datos) -> None:
    _asegurar_carpetas()
    tmp = CARPETA / (nombre + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(CARPETA / nombre)


# ---------------------------------------------------------------------------
# Proyectos
# ---------------------------------------------------------------------------

def _ruta(pid: str) -> Path:
    if not re.fullmatch(r"[a-z0-9-]{1,60}", pid or ""):
        raise ValueError("Identificador de proyecto inválido")
    return PROYECTOS / f"{pid}.json"


def ids_proyectos() -> list[str]:
    _asegurar_carpetas()
    return sorted(f.stem for f in PROYECTOS.glob("*.json"))


def eliminar(pid: str) -> Path:
    """Saca el proyecto de la lista. No lo borra del disco: lo guarda en datos/papelera/ por si hay que recuperarlo."""
    ruta = _ruta(pid)
    if not ruta.exists():
        raise FileNotFoundError(pid)
    destino = CARPETA / "papelera"
    destino.mkdir(parents=True, exist_ok=True)
    final = destino / f"{pid}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    ruta.replace(final)
    return final


def cargar(pid: str) -> dict:
    ruta = _ruta(pid)
    if not ruta.exists():
        raise FileNotFoundError(pid)
    return json.loads(ruta.read_text(encoding="utf-8"))


def guardar(p: dict) -> None:
    _asegurar_carpetas()
    ruta = _ruta(p["id"])
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ruta)


def bitacora(p: dict, autor: str, texto: str, tipo: str = "info") -> None:
    p["bitacora"].append({"dia": p["dia_actual"], "autor": autor, "tipo": tipo, "texto": texto})


# ---------------------------------------------------------------------------
# Usuarios y sesiones
# ---------------------------------------------------------------------------

def _hash(clave: str, sal: str | None = None) -> str:
    sal = sal or secrets.token_hex(8)
    h = hashlib.pbkdf2_hmac("sha256", clave.encode(), sal.encode(), 120_000).hex()
    return f"{sal}${h}"


def clave_correcta(usuario: dict, clave: str) -> bool:
    sal, _ = usuario["clave"].split("$", 1)
    return hmac.compare_digest(_hash(clave, sal), usuario["clave"])


def usuarios() -> dict:
    return _leer("usuarios.json", {})


def guardar_usuarios(us: dict) -> None:
    _escribir("usuarios.json", us)


def usuario_por_email(email: str) -> dict | None:
    email = (email or "").strip().lower()
    return next((u for u in usuarios().values() if u["email"] == email), None)


def normalizar_telefono(tel: str) -> str:
    dig = re.sub(r"\D", "", tel or "")
    if len(dig) == 9 and dig.startswith("9"):
        dig = "56" + dig
    return "+" + dig if dig else ""


def usuario_por_telefono(tel: str) -> dict | None:
    tel = normalizar_telefono(tel)
    return next((u for u in usuarios().values() if u["telefono"] == tel), None)


def usuario_por_nombre(nombre: str) -> dict | None:
    return next((u for u in usuarios().values() if u["nombre"] == nombre), None)


def crear_usuario(nombre: str, email: str, telefono: str, rol: str, clave: str) -> dict:
    us = usuarios()
    email = email.strip().lower()
    if any(u["email"] == email for u in us.values()):
        raise ValueError("Ya existe una cuenta con ese correo")
    uid = "u-" + secrets.token_hex(4)
    us[uid] = {"id": uid, "nombre": nombre.strip(), "email": email,
               "telefono": normalizar_telefono(telefono), "rol": rol, "clave": _hash(clave)}
    guardar_usuarios(us)
    return us[uid]


SESION_HORAS = 72


def crear_sesion(uid: str) -> str:
    ses = _leer("sesiones.json", {})
    ahora = time.time()
    ses = {t: s for t, s in ses.items() if s["expira"] > ahora}
    token = secrets.token_urlsafe(24)
    ses[token] = {"usuario": uid, "expira": ahora + SESION_HORAS * 3600}
    _escribir("sesiones.json", ses)
    return token


def usuario_de_sesion(token: str) -> dict | None:
    if not token:
        return None
    s = _leer("sesiones.json", {}).get(token)
    if not s or s["expira"] < time.time():
        return None
    return usuarios().get(s["usuario"])


def cerrar_sesion(token: str) -> None:
    ses = _leer("sesiones.json", {})
    ses.pop(token, None)
    _escribir("sesiones.json", ses)


def publico(u: dict) -> dict:
    return {k: u[k] for k in ("id", "nombre", "email", "telefono", "rol")} | {"rol_nombre": ROLES[u["rol"]]}


# ---------------------------------------------------------------------------
# Equipo del proyecto e invitaciones
# ---------------------------------------------------------------------------

def miembro(p: dict, uid: str) -> dict | None:
    return next((m for m in p.get("equipo", []) if m["usuario"] == uid), None)


def proyectos_de(u: dict) -> list[dict]:
    salida = []
    for pid in ids_proyectos():
        p = cargar(pid)
        if miembro(p, u["id"]):
            salida.append(p)
    return salida


def crear_invitacion(p: dict, nombre: str, email: str, telefono: str, rol: str, frente: str | None,
                     por: dict) -> dict:
    invs = _leer("invitaciones.json", {})
    token = secrets.token_urlsafe(12)
    inv = {"token": token, "proyecto": p["id"], "proyecto_nombre": p["nombre"], "nombre": nombre.strip(),
           "email": email.strip().lower(), "telefono": normalizar_telefono(telefono), "rol": rol,
           "frente": frente, "por": por["nombre"], "creada": time.time(), "usada": False}
    invs[token] = inv
    _escribir("invitaciones.json", invs)
    return inv


def invitacion(token: str) -> dict | None:
    return _leer("invitaciones.json", {}).get(token)


def marcar_invitacion_usada(token: str) -> None:
    invs = _leer("invitaciones.json", {})
    if token in invs:
        invs[token]["usada"] = True
        _escribir("invitaciones.json", invs)


def invitaciones_de(pid: str) -> list[dict]:
    return [i for i in _leer("invitaciones.json", {}).values() if i["proyecto"] == pid]


# ---------------------------------------------------------------------------
# WhatsApp y correo (registro de mensajes; el envío real lo hace chuzo.py)
# ---------------------------------------------------------------------------

def wa_registrar(telefono: str, direccion: str, texto: str, audio: bool = False, estado: str = "") -> None:
    log = _leer("whatsapp.json", {"mensajes": [], "sesiones": {}})
    log["mensajes"].append({"tel": telefono, "dir": direccion, "texto": texto, "audio": audio,
                            "estado": estado, "ts": time.time()})
    log["mensajes"] = log["mensajes"][-2000:]
    _escribir("whatsapp.json", log)


def wa_conversacion(telefono: str, limite: int = 80) -> list[dict]:
    log = _leer("whatsapp.json", {"mensajes": [], "sesiones": {}})
    return [m for m in log["mensajes"] if m["tel"] == telefono][-limite:]


def wa_sesion(telefono: str) -> dict:
    return _leer("whatsapp.json", {"mensajes": [], "sesiones": {}})["sesiones"].get(telefono, {"estado": "inicio"})


def wa_guardar_sesion(telefono: str, sesion: dict) -> None:
    log = _leer("whatsapp.json", {"mensajes": [], "sesiones": {}})
    log["sesiones"][telefono] = sesion
    _escribir("whatsapp.json", log)


def correo_registrar(para: str, asunto: str, cuerpo: str) -> dict:
    cs = _leer("correos.json", [])
    c = {"para": para, "asunto": asunto, "cuerpo": cuerpo, "ts": time.time(), "estado": "simulado"}
    cs.append(c)
    _escribir("correos.json", cs[-500:])
    return c


# ---------------------------------------------------------------------------
# Datos de demostración
# ---------------------------------------------------------------------------

def _frente(fid, nombre, capataz, plan, real, dotacion, costo, tareas, refuerzo):
    return {
        "id": fid, "nombre": nombre, "capataz": capataz,
        "dias_plan_por_sector": plan, "dotacion": dotacion, "costo_diario": costo,
        "tareas": [{"id": f"{fid}-{i}", "nombre": n, "peso": w} for i, (n, w) in enumerate(tareas, 1)],
        "refuerzo": refuerzo,
        # Solo para la demo: ritmo "real" con que avanzan las cuadrillas simuladas.
        "ritmo_real_demo": 1 / real,
    }


def _proyecto(pid, nombre, sectores, frentes, fecha_inicio, dia_inicial, gg, multa, equipo):
    p = {
        "id": pid, "nombre": nombre, "sectores": sectores, "holgura_dias": 1,
        "gastos_generales_diarios": gg, "multa_diaria": multa, "fecha_inicio": fecha_inicio,
        "dia_actual": 0, "agente_activo": True, "frentes": frentes, "equipo": equipo,
        "registros": [], "imprevistos": [], "propuestas": [], "mensajes": [], "bitacora": [], "demo_acum": {},
    }
    from motor import programa_base  # evitar import circular
    p["base"] = programa_base(p)
    bitacora(p, "Sistema", "Proyecto creado.")
    for _ in range(dia_inicial - 1):
        p["dia_actual"] += 1
        simular_dia(p, solo_faltantes=False)
    p["dia_actual"] += 1  # el día de hoy queda abierto para que los jefes de terreno lo cierren
    bitacora(p, "Sistema", f"Historial simulado hasta ayer. Hoy es el día {p['dia_actual']} de obra.")
    return p


def crear_demo() -> dict:
    """Borra los datos y crea usuarios y dos proyectos de ejemplo. Devuelve los usuarios."""
    with BLOQUEO:
        _asegurar_carpetas()
        for f in PROYECTOS.glob("*.json"):
            f.unlink()
        for nombre in ("usuarios.json", "sesiones.json", "invitaciones.json", "whatsapp.json", "correos.json"):
            (CARPETA / nombre).unlink(missing_ok=True)

        gente = [
            ("u-jefe", "Paula Andrade", "jefe@faenapp.cl", "+56911110000", "jefe"),
            ("u-luis", "Luis Morales", "luis@faenapp.cl", "+56911110001", "capataz"),
            ("u-carla", "Carla Vega", "carla@faenapp.cl", "+56911110002", "capataz"),
            ("u-jorge", "Jorge Muñoz", "jorge@faenapp.cl", "+56911110003", "capataz"),
            ("u-ana", "Ana Rojas", "ana@faenapp.cl", "+56911110004", "capataz"),
            ("u-pedro", "Pedro Soto", "pedro@faenapp.cl", "+56911110005", "obrero"),
            ("u-marta", "Marta Díaz", "marta@faenapp.cl", "+56911110006", "obrero"),
        ]
        clave = _hash(CLAVE_DEMO)
        guardar_usuarios({uid: {"id": uid, "nombre": n, "email": e, "telefono": t, "rol": r, "clave": clave}
                          for uid, n, e, t, r in gente})

        aromos = _proyecto(
            "edificio-los-aromos", "Edificio Los Aromos", [f"Piso {i}" for i in range(1, 6)],
            [
                _frente("F1", "Obra gruesa", "Luis Morales", 8, 8, 10, 2_400_000,
                        [("Enfierradura", 30), ("Moldaje", 25), ("Hormigonado", 30), ("Descimbre", 15)],
                        {"descripcion": "una cuadrilla de 4 jornales", "costo_diario": 700_000, "aumento_ritmo_pct": 30}),
                _frente("F2", "Instalaciones", "Carla Vega", 6, 9, 6, 1_300_000,
                        [("Trazado", 15), ("Canalización eléctrica", 30), ("Red de agua y alcantarillado", 35), ("Pruebas de presión", 20)],
                        {"descripcion": "una cuadrilla de 3 instaladores", "costo_diario": 650_000, "aumento_ritmo_pct": 45}),
                _frente("F3", "Tabiquería", "Jorge Muñoz", 6, 4, 8, 1_500_000,
                        [("Estructura metálica", 35), ("Planchas cara 1", 25), ("Aislación", 15), ("Planchas cara 2", 25)],
                        {"descripcion": "una cuadrilla de 3 tabiqueros", "costo_diario": 600_000, "aumento_ritmo_pct": 35}),
                _frente("F4", "Terminaciones", "Ana Rojas", 7, 7, 8, 1_700_000,
                        [("Pasta y lijado", 25), ("Pintura", 25), ("Cerámicas", 30), ("Puertas y artefactos", 20)],
                        {"descripcion": "una cuadrilla de 3 maestros", "costo_diario": 650_000, "aumento_ritmo_pct": 30}),
            ],
            "2027-03-01", 23, 1_800_000, 2_000_000,
            [{"usuario": "u-jefe", "rol": "jefe", "frente": None},
             {"usuario": "u-luis", "rol": "capataz", "frente": "F1"},
             {"usuario": "u-carla", "rol": "capataz", "frente": "F2"},
             {"usuario": "u-jorge", "rol": "capataz", "frente": "F3"},
             {"usuario": "u-ana", "rol": "capataz", "frente": "F4"},
             {"usuario": "u-pedro", "rol": "obrero", "frente": "F2"},
             {"usuario": "u-marta", "rol": "obrero", "frente": "F3"}],
        )
        guardar(aromos)

        valle = _proyecto(
            "casas-altos-del-valle", "Casas Altos del Valle", [f"Casa {i}" for i in range(1, 5)],
            [
                _frente("F1", "Fundaciones", "Luis Morales", 5, 5, 6, 1_100_000,
                        [("Excavación", 30), ("Enfierradura", 30), ("Hormigonado", 40)],
                        {"descripcion": "una cuadrilla de 3 jornales", "costo_diario": 450_000, "aumento_ritmo_pct": 30}),
                _frente("F2", "Estructura", "Jorge Muñoz", 6, 6, 7, 1_250_000,
                        [("Muros", 40), ("Losa", 35), ("Techumbre", 25)],
                        {"descripcion": "una cuadrilla de 3 carpinteros", "costo_diario": 500_000, "aumento_ritmo_pct": 30}),
                _frente("F3", "Terminaciones", "Ana Rojas", 7, 6.5, 6, 1_100_000,
                        [("Revestimientos", 35), ("Pintura", 30), ("Artefactos", 35)],
                        {"descripcion": "una cuadrilla de 2 maestros", "costo_diario": 400_000, "aumento_ritmo_pct": 30}),
            ],
            "2027-03-08", 12, 900_000, 1_000_000,
            [{"usuario": "u-jefe", "rol": "jefe", "frente": None},
             {"usuario": "u-luis", "rol": "capataz", "frente": "F1"},
             {"usuario": "u-jorge", "rol": "capataz", "frente": "F2"},
             {"usuario": "u-ana", "rol": "capataz", "frente": "F3"},
             {"usuario": "u-pedro", "rol": "obrero", "frente": "F2"}],
        )
        guardar(valle)
        return usuarios()


def simular_dia(p: dict, solo_faltantes: bool = True) -> list[str]:
    """
    Solo para la demo: registra el avance del día de las cuadrillas que no lo
    hicieron, avanzando a su ritmo "real". Devuelve los frentes simulados.
    """
    from motor import estado_actual  # evitar import circular

    dia = p["dia_actual"]
    ya = {r["frente"] for r in p["registros"] if r["dia"] == dia}
    est = estado_actual(p)
    simulados = []
    ids = [f["id"] for f in p["frentes"]]
    for i, f in enumerate(p["frentes"]):
        fid = f["id"]
        if solo_faltantes and fid in ya:
            continue
        if any(im["frente"] == fid and im["dia"] < dia <= im["dia"] + im["dias"]
               for im in p.get("imprevistos", [])):
            continue  # detenido por un imprevisto
        s = est["sector_actual"][fid]
        if s is None:
            continue
        if i > 0:
            fin_prev = est["fin"][ids[i - 1]].get(s)
            if fin_prev is None or fin_prev + p["holgura_dias"] >= dia:
                continue  # el sector aún no está liberado: la cuadrilla espera
        r = f["ritmo_real_demo"]
        if f.get("mult_ritmo"):
            r *= f["mult_ritmo"]
        if f.get("ritmo_max"):
            r = min(r, f["ritmo_max"])
        acum = p["demo_acum"].setdefault(fid, {}).get(s, 0.0)
        acum = min(1.0, acum + r)
        p["demo_acum"][fid][s] = acum
        total = sum(t["peso"] for t in f["tareas"])
        umbral, hechas = 0.0, []
        for t in f["tareas"]:
            umbral += t["peso"] / total
            if acum >= umbral - 1e-6:
                hechas.append(t["id"])
        nuevas = [t for t in hechas if t not in est["hechas"][fid][s]]
        p["registros"].append({"dia": dia, "frente": fid, "sector": s, "tareas": nuevas,
                               "autor": f["capataz"] + " (simulado)", "nota": ""})
        simulados.append(f["nombre"])
    return simulados


def iniciar() -> None:
    """Crea la demo la primera vez que se levanta el servidor."""
    if not (CARPETA / "usuarios.json").exists() or os.getenv("FAENAPP_REINICIAR_DEMO") == "1":
        crear_demo()
    import prevencion  # evitar import circular
    with BLOQUEO:
        for pid in ids_proyectos():  # proyectos creados antes de la prevención reciben sus campos nuevos
            p = cargar(pid)
            if prevencion.migrar(p):
                guardar(p)
