"""
FaenApp — servidor de la plataforma.

Ejecuta:  uvicorn app:app --reload
Abre:     http://localhost:8000
"""

from __future__ import annotations

import base64
import io
import os
import threading
import time
import urllib.parse
import urllib.request
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import agente
import almacen
import audio
import chuzo
import abastecimiento
import importar_gantt
import prevencion
from motor import estado_actual, estado_proyecto, fecha

BASE = Path(__file__).parent
INTERVALO_VIGILANCIA = int(os.getenv("FAENAPP_VIGILANCIA_MIN", "360")) * 60  # Chuzo revisa clima y suministros cada 6 h


def _vigilar() -> None:
    """Chuzo revisa los 3 ejes por su cuenta y avisa las alertas nuevas (una sola vez cada una)."""
    time.sleep(8)
    while True:
        try:
            with almacen.BLOQUEO:
                for pid in almacen.ids_proyectos():
                    p = almacen.cargar(pid)
                    if chuzo.avisar_prevencion(p):
                        almacen.guardar(p)
        except Exception as e:  # noqa: BLE001 — la vigilancia nunca debe tumbar el servidor
            print("vigilancia:", type(e).__name__, e)
        time.sleep(INTERVALO_VIGILANCIA)


@asynccontextmanager
async def _vida(_app):
    threading.Thread(target=_vigilar, daemon=True).start()
    yield


app = FastAPI(title="FaenApp", lifespan=_vida)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
almacen.iniciar()
DEMO = os.getenv("FAENAPP_DEMO", "1") != "0"


@app.get("/")
def inicio():
    return FileResponse(BASE / "static" / "index.html")


# ---------------------------------------------------------------------------
# Sesión y permisos
# ---------------------------------------------------------------------------

def _token(request: Request) -> str:
    h = request.headers.get("authorization", "")
    return h[7:] if h.lower().startswith("bearer ") else ""


def actual(request: Request) -> dict:
    u = almacen.usuario_de_sesion(_token(request))
    if not u:
        raise HTTPException(401, "Inicia sesión para continuar")
    return u


def proyecto_de(request: Request, pid: str, roles: tuple[str, ...] = ("jefe", "capataz", "obrero")):
    u = actual(request)
    try:
        p = almacen.cargar(pid)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "Proyecto no encontrado")
    m = almacen.miembro(p, u["id"])
    if not m:
        raise HTTPException(403, "No estás asignado a este proyecto")
    if m["rol"] not in roles:
        raise HTTPException(403, "Tu perfil no tiene permiso para esta acción")
    return u, p, m


class Login(BaseModel):
    email: str
    clave: str


@app.post("/api/login")
def login(d: Login):
    u = almacen.usuario_por_email(d.email)
    if not u or not almacen.clave_correcta(u, d.clave):
        raise HTTPException(401, "Correo o contraseña incorrectos")
    with almacen.BLOQUEO:
        token = almacen.crear_sesion(u["id"])
    return {"token": token, "usuario": almacen.publico(u)}


@app.post("/api/logout")
def logout(request: Request):
    with almacen.BLOQUEO:
        almacen.cerrar_sesion(_token(request))
    return {"ok": True}


@app.get("/api/demo/cuentas")
def cuentas_demo():
    if not DEMO:
        return {"cuentas": []}
    us = almacen.usuarios()
    elegir = ["u-jefe", "u-carla", "u-pedro"]
    return {"clave": almacen.CLAVE_DEMO,
            "cuentas": [{"email": us[i]["email"], "nombre": us[i]["nombre"], "rol": almacen.ROLES[us[i]["rol"]]}
                        for i in elegir if i in us]}


@app.post("/api/demo/reiniciar")
def reiniciar_demo(request: Request):
    u = actual(request)
    if not DEMO or u["rol"] != "jefe":
        raise HTTPException(403, "Solo el administrador de obra puede reiniciar la demo")
    almacen.crear_demo()
    with almacen.BLOQUEO:
        token = almacen.crear_sesion("u-jefe")
    return {"token": token}


@app.get("/api/yo")
def yo(request: Request):
    u = actual(request)
    proyectos = []
    for p in almacen.proyectos_de(u):
        m = almacen.miembro(p, u["id"])
        proyectos.append({"id": p["id"], "nombre": p["nombre"], "rol": almacen.ROLES[m["rol"]],
                          "frente": chuzo.nombre_frente(p, m["frente"]) if m["frente"] else None,
                          "estado": estado_proyecto(p), "fecha_actual": fecha(p, p["dia_actual"]),
                          "alertas": chuzo.alertas_para(p, u)})
    return {"usuario": almacen.publico(u), "proyectos": proyectos, "demo": DEMO}


# ---------------------------------------------------------------------------
# Invitaciones y registro
# ---------------------------------------------------------------------------

class Invitacion(BaseModel):
    nombre: str
    email: str
    telefono: str = ""
    rol: str
    frente: str | None = None


@app.post("/api/proyectos/{pid}/invitaciones")
def invitar(pid: str, d: Invitacion, request: Request):
    with almacen.BLOQUEO:
        u, p, _ = proyecto_de(request, pid, ("jefe",))
        if d.rol not in ("capataz", "obrero"):
            raise HTTPException(400, "Solo se invita a jefes de terreno y obreros")
        if not d.nombre.strip() or "@" not in d.email:
            raise HTTPException(400, "Indica nombre y un correo válido")
        if d.frente and d.frente not in {f["id"] for f in p["frentes"]}:
            raise HTTPException(400, "Frente desconocido")
        inv = almacen.crear_invitacion(p, d.nombre, d.email, d.telefono, d.rol, d.frente, u)
        link = f"{chuzo.LINK_APP}/#/registro/{inv['token']}"
        almacen.correo_registrar(
            inv["email"], f"Invitación a {p['nombre']} en FaenApp",
            f"Hola {inv['nombre']}: {u['nombre']} te invitó como {almacen.ROLES[d.rol]} al proyecto "
            f"{p['nombre']}. Crea tu cuenta aquí: {link}")
        almacen.bitacora(p, u["nombre"], f"Invitó a {inv['nombre']} como {almacen.ROLES[d.rol]}.")
        almacen.guardar(p)
    return {"link": link, "correo": "simulado", "token": inv["token"]}


@app.get("/api/invitaciones/{token}")
def ver_invitacion(token: str):
    inv = almacen.invitacion(token)
    if not inv or inv["usada"]:
        raise HTTPException(404, "La invitación no existe o ya fue usada")
    return {k: inv[k] for k in ("nombre", "email", "telefono", "rol", "proyecto_nombre", "por")} | {
        "rol_nombre": almacen.ROLES[inv["rol"]]}


class Registro(BaseModel):
    token: str
    nombre: str
    telefono: str
    clave: str


@app.post("/api/registro")
def registrar_cuenta(d: Registro):
    with almacen.BLOQUEO:
        inv = almacen.invitacion(d.token)
        if not inv or inv["usada"]:
            raise HTTPException(404, "La invitación no existe o ya fue usada")
        if len(d.clave) < 8:
            raise HTTPException(400, "La contraseña debe tener al menos 8 caracteres")
        u = almacen.usuario_por_email(inv["email"])
        if u is None:
            try:
                u = almacen.crear_usuario(d.nombre or inv["nombre"], inv["email"], d.telefono or inv["telefono"],
                                          inv["rol"], d.clave)
            except ValueError as e:
                raise HTTPException(400, str(e))
        p = almacen.cargar(inv["proyecto"])
        if not almacen.miembro(p, u["id"]):
            p["equipo"].append({"usuario": u["id"], "rol": inv["rol"], "frente": inv["frente"]})
            almacen.bitacora(p, u["nombre"], f"Se unió al proyecto como {almacen.ROLES[inv['rol']]}.")
            almacen.guardar(p)
        almacen.marcar_invitacion_usada(d.token)
        token = almacen.crear_sesion(u["id"])
    return {"token": token, "usuario": almacen.publico(u)}


# ---------------------------------------------------------------------------
# Proyecto
# ---------------------------------------------------------------------------

@app.get("/api/proyectos/{pid}")
def ver_proyecto(pid: str, request: Request):
    u, p, _ = proyecto_de(request, pid)
    return chuzo.vista_proyecto(p, u)


class Imprevisto(BaseModel):
    tipo: str = "otro"
    dias: int = 1
    texto: str = ""


class CierreDia(BaseModel):
    tareas: list[str]
    nota: str = ""
    imprevisto: Imprevisto | None = None


@app.post("/api/proyectos/{pid}/registro")
def cerrar_dia(pid: str, d: CierreDia, request: Request):
    with almacen.BLOQUEO:
        u, p, m = proyecto_de(request, pid, ("capataz",))
        fid = m["frente"]
        frente = next(f for f in p["frentes"] if f["id"] == fid)
        if any(r["frente"] == fid and r["dia"] == p["dia_actual"] for r in p["registros"]):
            raise HTTPException(400, "Tu frente ya cerró el día. Corrige el registro si hace falta.")
        est = estado_actual(p)
        sector = est["sector_actual"][fid]
        if sector is None:
            raise HTTPException(400, "Tu frente ya terminó todos los sectores")
        validas = {t["id"] for t in frente["tareas"]}
        nuevas = [t for t in d.tareas if t in validas and t not in est["hechas"][fid][sector]]
        p["registros"].append({"dia": p["dia_actual"], "frente": fid, "sector": sector, "tareas": nuevas,
                               "autor": u["nombre"], "nota": d.nota, "imprevisto": d.imprevisto is not None})
        nombres = [t["nombre"] for t in frente["tareas"] if t["id"] in nuevas]
        almacen.bitacora(p, u["nombre"], f"Cerró el día en {sector} ({frente['nombre']}): "
                         + (", ".join(nombres) if nombres else "sin tareas terminadas")
                         + (f". Nota: {d.nota}" if d.nota else "."), "registro")
        nuevo = False
        if d.imprevisto is not None:
            im = d.imprevisto
            tipo = im.tipo if im.tipo in agente.TIPOS_IMPREVISTO else "otro"
            dias = max(1, min(30, int(im.dias)))
            p.setdefault("imprevistos", []).append({"dia": p["dia_actual"], "frente": fid, "tipo": tipo, "dias": dias,
                                                    "texto": im.texto.strip()[:300], "autor": u["nombre"],
                                                    "verificado_por": u["nombre"]})
            almacen.bitacora(p, u["nombre"], f"Informó un imprevisto: {agente.TIPOS_IMPREVISTO[tipo][0].lower()}, "
                             f"{dias} día(s)" + (f". «{im.texto.strip()}»" if im.texto.strip() else "."), "imprevisto")
            nuevo = True
        est2 = estado_actual(p)
        acum = p.setdefault("demo_acum", {}).setdefault(fid, {})
        acum[sector] = max(acum.get(sector, 0.0), est2["avance"][fid][sector])
        chuzo.avisar_propuesta(p, agente.revisar(p, nuevo_imprevisto=nuevo))
        chuzo.avisar_prevencion(p)
        almacen.guardar(p)
        return chuzo.vista_proyecto(p, u)


@app.delete("/api/proyectos/{pid}")
def eliminar_proyecto(pid: str, request: Request):
    """Solo el Administrador de Obra de ese proyecto. Queda una copia en datos/papelera/."""
    u, p, m = proyecto_de(request, pid, ("jefe",))
    with almacen.BLOQUEO:
        almacen.eliminar(pid)
    return {"ok": True, "nombre": p["nombre"]}


@app.delete("/api/proyectos/{pid}/registro")
def corregir_dia(pid: str, request: Request):
    with almacen.BLOQUEO:
        u, p, m = proyecto_de(request, pid, ("capataz",))
        fid = m["frente"]
        antes = len(p["registros"])
        p["registros"] = [r for r in p["registros"] if not (r["frente"] == fid and r["dia"] == p["dia_actual"])]
        if len(p["registros"]) == antes:
            raise HTTPException(400, "No hay registro de hoy para corregir")
        p["imprevistos"] = [i for i in p.get("imprevistos", [])
                            if not (i["frente"] == fid and i["dia"] == p["dia_actual"] and i.get("autor") == u["nombre"])]
        est = estado_actual(p)
        for s in list(p.get("demo_acum", {}).get(fid, {})):
            p["demo_acum"][fid][s] = est["avance"][fid][s]
        almacen.bitacora(p, u["nombre"], "Anuló el registro de hoy para corregirlo.", "correccion")
        almacen.guardar(p)
        return chuzo.vista_proyecto(p, u)


@app.post("/api/proyectos/{pid}/revisar")
def revisar_estado(pid: str, request: Request):
    """Botón «Revisar estado del proyecto»: Chuzo revisa la obra ahora."""
    with almacen.BLOQUEO:
        u, p, _ = proyecto_de(request, pid, ("jefe",))
        prop = agente.revisar(p)
        chuzo.avisar_propuesta(p, prop)
        chuzo.avisar_prevencion(p)
        almacen.guardar(p)
        return chuzo.vista_proyecto(p, u) | {"nueva_propuesta": prop["id"] if prop else None}


class Decision(BaseModel):
    alternativa: str = ""       # id de alternativa, "propia" o vacío
    accion: str = "aprobar"     # aprobar o rechazar
    comentario: str = ""


@app.post("/api/proyectos/{pid}/propuestas/{prop_id}")
def decidir(pid: str, prop_id: str, d: Decision, request: Request):
    with almacen.BLOQUEO:
        u, p, _ = proyecto_de(request, pid, ("jefe",))
        try:
            if d.accion == "rechazar":
                agente.decidir(p, prop_id, "rechazar", None, d.comentario, u["nombre"])
            else:
                chuzo.aprobar(p, prop_id, d.alternativa, d.comentario, u)
        except ValueError as e:
            raise HTTPException(400, str(e))
        chuzo.avisar_propuesta(p, agente.revisar(p))
        almacen.guardar(p)
        return chuzo.vista_proyecto(p, u)


class Verificacion(BaseModel):
    aceptar: bool
    tipo: str = "otro"
    dias: int = 1
    motivo: str = ""


@app.post("/api/proyectos/{pid}/mensajes/{mid}/verificar")
def verificar(pid: str, mid: str, d: Verificacion, request: Request):
    with almacen.BLOQUEO:
        u, p, _ = proyecto_de(request, pid, ("capataz",))
        try:
            r = chuzo.verificar_mensaje(p, mid, u, d.aceptar, d.tipo, d.dias, d.motivo)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except PermissionError as e:
            raise HTTPException(403, str(e))
        almacen.guardar(p)
        return chuzo.vista_proyecto(p, u) | {"propuesta_creada": bool(r["propuesta"])}


class Pregunta(BaseModel):
    texto: str


@app.post("/api/proyectos/{pid}/chuzo")
def preguntar(pid: str, d: Pregunta, request: Request):
    u, p, _ = proyecto_de(request, pid, ("jefe", "capataz"))
    return chuzo.preguntar(p, u, d.texto)


@app.get("/api/proyectos/{pid}/reporte")
def reporte(pid: str, request: Request):
    _, p, _ = proyecto_de(request, pid, ("jefe",))
    return chuzo.reporte(p)


class EnvioReporte(BaseModel):
    para: str = ""


@app.post("/api/proyectos/{pid}/reporte/enviar")
def enviar_reporte(pid: str, d: EnvioReporte, request: Request):
    u, p, _ = proyecto_de(request, pid, ("jefe",))
    para = (d.para or u["email"]).strip()
    if "@" not in para:
        raise HTTPException(400, "Correo inválido")
    r = chuzo.reporte(p)
    with almacen.BLOQUEO:
        almacen.correo_registrar(para, f"Reporte de Chuzo — {p['nombre']} — {r['fecha']}", chuzo.reporte_texto(r))
    return {"para": para, "estado": "simulado"}


class Interruptor(BaseModel):
    activo: bool


@app.post("/api/proyectos/{pid}/agente")
def interruptor(pid: str, d: Interruptor, request: Request):
    with almacen.BLOQUEO:
        u, p, _ = proyecto_de(request, pid, ("jefe",))
        p["agente_activo"] = d.activo
        almacen.bitacora(p, u["nombre"], "Activó a Chuzo." if d.activo else "Pausó a Chuzo.", "correccion")
        almacen.guardar(p)
        return chuzo.vista_proyecto(p, u)


@app.post("/api/proyectos/{pid}/siguiente-dia")
def siguiente_dia(pid: str, request: Request):
    """Solo demo: simula el cierre de los frentes que no registraron y avanza un día."""
    with almacen.BLOQUEO:
        u, p, _ = proyecto_de(request, pid, ("jefe",))
        if not DEMO:
            raise HTTPException(403, "Disponible solo en modo demo")
        sim = almacen.simular_dia(p, solo_faltantes=True)
        if sim:
            almacen.bitacora(p, "Sistema", "Demo: se simuló el cierre de " + ", ".join(sim) + ".")
        p["dia_actual"] += 1
        chuzo.avisar_propuesta(p, agente.revisar(p))
        chuzo.avisar_prevencion(p)
        almacen.guardar(p)
        return chuzo.vista_proyecto(p, u)


# ---------------------------------------------------------------------------
# Nuevo proyecto desde una carta Gantt en Excel
# ---------------------------------------------------------------------------

MAX_EXCEL = 5 * 1024 * 1024


def _resumen_abastecimiento(p: dict) -> dict:
    return {"materiales": abastecimiento.estado(p), "hay_plan": bool(p.get("abastecimiento")),
            "frentes": [{"id": f["id"], "nombre": f["nombre"]} for f in p["frentes"]]}


@app.get("/api/proyectos/{pid}/abastecimiento")
def ver_abastecimiento(pid: str, request: Request):
    _, p, _ = proyecto_de(request, pid, ("jefe", "capataz"))
    return _resumen_abastecimiento(p)


@app.post("/api/proyectos/{pid}/abastecimiento/importar")
async def importar_abastecimiento(pid: str, request: Request):
    """Sube el plan de abastecimiento (.xlsx o .pdf, cuerpo crudo). Reemplaza el plan anterior. Solo el Administrador de Obra."""
    u, p, _ = proyecto_de(request, pid, ("jefe",))
    datos = await request.body()
    if not datos or len(datos) > 5_000_000:
        raise HTTPException(400, "Sube un archivo .xlsx o .pdf de hasta 5 MB")
    try:
        avisos = await run_in_threadpool(abastecimiento.importar, p, io.BytesIO(datos))
    except ValueError as e:
        raise HTTPException(400, f"No pude leer el plan de abastecimiento: {e}")
    with almacen.BLOQUEO:
        p2 = almacen.cargar(pid)
        p2["abastecimiento"] = p["abastecimiento"]
        almacen.bitacora(p2, u["nombre"], f"Cargó el plan de abastecimiento ({len(p2['abastecimiento'])} materiales).", "info")
        chuzo.avisar_prevencion(p2)
        almacen.guardar(p2)
    return {"avisos": avisos, **_resumen_abastecimiento(p2)}


class Stock(BaseModel):
    stock: float


@app.post("/api/proyectos/{pid}/abastecimiento/{aid}/stock")
def stock_abastecimiento(pid: str, aid: str, d: Stock, request: Request):
    """Conteo de bodega de hoy. Lo puede hacer el jefe o el jefe de terreno del frente del material."""
    with almacen.BLOQUEO:
        u, p, m = proyecto_de(request, pid, ("jefe", "capataz"))
        it = next((x for x in p.get("abastecimiento", []) if x["id"] == aid), None)
        if not it:
            raise HTTPException(404, "Material no encontrado")
        if m["rol"] == "capataz" and m.get("frente") != it["frente"]:
            raise HTTPException(403, "Solo puedes actualizar los materiales de tu frente")
        if d.stock < 0:
            raise HTTPException(400, "El stock no puede ser negativo")
        abastecimiento.actualizar_stock(p, aid, d.stock)
        almacen.bitacora(p, u["nombre"], f"Actualizó el stock de {it['material']}: {d.stock:g} {it['unidad']}.", "info")
        chuzo.avisar_prevencion(p)
        almacen.guardar(p)
        return _resumen_abastecimiento(p)


@app.get("/api/plantilla-abastecimiento")
def plantilla_abastecimiento():
    import tempfile
    ruta = Path(tempfile.mkdtemp()) / "plantilla_abastecimiento.xlsx"
    abastecimiento.plantilla(str(ruta))
    return FileResponse(ruta, filename="plantilla_abastecimiento.xlsx",
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.get("/api/plantilla-gantt")
def plantilla_gantt():
    """Plantilla de Excel con el formato que entiende el importador."""
    import tempfile
    ruta = Path(tempfile.mkdtemp()) / "plantilla_carta_gantt.xlsx"
    importar_gantt.plantilla(str(ruta))
    return FileResponse(ruta, filename="plantilla_carta_gantt.xlsx",
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/api/proyectos/importar")
async def importar_proyecto(request: Request, nombre: str, inicio: str, dia: int = 1):
    """El cuerpo es el archivo .xlsx. Crea el proyecto y deja a quien lo sube como su Administrador de Obra."""
    import io
    u = actual(request)
    if u["rol"] != "jefe":
        raise HTTPException(403, "Solo un Administrador de Obra puede crear proyectos")
    nombre = nombre.strip()[:80]
    if len(nombre) < 3:
        raise HTTPException(400, "Escribe el nombre del proyecto")
    try:
        date.fromisoformat(inicio)
    except ValueError:
        raise HTTPException(400, "La fecha de inicio debe ser AAAA-MM-DD")
    datos = await request.body()
    if not datos or len(datos) > MAX_EXCEL:
        raise HTTPException(400, "Sube una carta Gantt (.xlsx o .pdf) de hasta 5 MB")
    try:
        filas, av1 = importar_gantt.leer_filas(io.BytesIO(datos))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"No pude leer la carta Gantt: {e}")
    with almacen.BLOQUEO:
        p, av2 = importar_gantt.construir(filas, nombre, inicio, max(1, min(150, dia)), u["email"])
        base, n = p["id"], 2
        while (almacen.PROYECTOS / f"{p['id']}.json").exists():
            p["id"] = f"{base}-{n}"
            n += 1
        almacen.bitacora(p, u["nombre"], f"Importó la carta Gantt desde archivo ({len(filas)} tareas).", "info")
        almacen.guardar(p)
    return {"id": p["id"], "avisos": av1 + av2, "pisos": len(p["sectores"]), "frentes": len(p["frentes"])}


# ---------------------------------------------------------------------------
# Prevención: clima, materiales y subcontratos
# ---------------------------------------------------------------------------

class AccionPrevencion(BaseModel):
    id: str
    accion: str          # enterado | posponer | confirmado | registrar
    comentario: str = ""


@app.get("/api/proyectos/{pid}/prevencion")
def ver_prevencion(pid: str, request: Request):
    u, p, m = proyecto_de(request, pid, ("jefe", "capataz"))
    frente = m["frente"] if m["rol"] == "capataz" else None
    return {"vigilancia": prevencion.estado_vigilancia(p), "alertas": chuzo.alertas_prevencion(p, frente),
            "suministros": p.get("suministros", []) if m["rol"] == "jefe" else [],
            "clima": prevencion.panel_clima(p)}


@app.post("/api/proyectos/{pid}/prevencion/accion")
def accion_prevencion(pid: str, d: AccionPrevencion, request: Request):
    with almacen.BLOQUEO:
        u, p, _ = proyecto_de(request, pid, ("jefe", "capataz"))
        try:
            r = chuzo.resolver_prevencion(p, u, d.id, d.accion, d.comentario.strip()[:300])
        except ValueError as e:
            raise HTTPException(400, str(e))
        except PermissionError as e:
            raise HTTPException(403, str(e))
        almacen.guardar(p)
        return chuzo.vista_proyecto(p, u) | {"propuesta_creada": bool(r["propuesta"])}


@app.post("/api/proyectos/{pid}/prevencion/clima/actualizar")
def actualizar_clima(pid: str, request: Request):
    """Fuerza la descarga del pronóstico (normalmente se renueva solo cada 7 días)."""
    with almacen.BLOQUEO:
        u, p, _ = proyecto_de(request, pid, ("jefe",))
        c = prevencion.clima(p, forzar=True)
        chuzo.avisar_prevencion(p)
        almacen.guardar(p)
        return {"estado": c["estado"], "obtenido": c["obtenido"]} | {"vista": chuzo.vista_proyecto(p, u)}


class Suministro(BaseModel):
    tipo: str = "material"            # material | subcontrato
    nombre: str
    proveedor: str = ""
    frente: str | None = None
    sector: str | None = None
    fecha_entrega: str | None = None   # AAAA-MM-DD
    fecha_necesaria: str | None = None
    estado: str = "pendiente"          # pendiente | confirmado | entregado
    responsable: str = ""
    revisar_cada_dias: int = 14


@app.post("/api/proyectos/{pid}/suministros")
def agregar_suministro(pid: str, d: Suministro, request: Request):
    with almacen.BLOQUEO:
        u, p, _ = proyecto_de(request, pid, ("jefe",))
        if d.tipo not in ("material", "subcontrato"):
            raise HTTPException(400, "El tipo debe ser material o subcontrato")
        for f in (d.fecha_entrega, d.fecha_necesaria):
            if f:
                try:
                    prevencion.dt.date.fromisoformat(f)
                except ValueError:
                    raise HTTPException(400, "Las fechas van como AAAA-MM-DD")
        sid = f"S{len(p.setdefault('suministros', [])) + 1}"
        item = d.model_dump() | {"id": sid}
        p["suministros"].append(item)
        almacen.bitacora(p, u["nombre"], f"Registró {d.tipo}: {d.nombre} ({d.proveedor or 'sin proveedor'}).", "info")
        chuzo.avisar_prevencion(p)
        almacen.guardar(p)
        return chuzo.vista_proyecto(p, u)


class EstadoSuministro(BaseModel):
    estado: str | None = None
    fecha_entrega: str | None = None


@app.post("/api/proyectos/{pid}/suministros/{sid}")
def actualizar_suministro(pid: str, sid: str, d: EstadoSuministro, request: Request):
    with almacen.BLOQUEO:
        u, p, _ = proyecto_de(request, pid, ("jefe", "capataz"))
        s = next((x for x in p.get("suministros", []) if x["id"] == sid), None)
        if not s:
            raise HTTPException(404, "Suministro no encontrado")
        if d.estado in ("pendiente", "confirmado", "entregado"):
            s["estado"] = d.estado
        if d.fecha_entrega:
            try:
                prevencion.dt.date.fromisoformat(d.fecha_entrega)
            except ValueError:
                raise HTTPException(400, "La fecha va como AAAA-MM-DD")
            s["fecha_entrega"] = d.fecha_entrega
        almacen.bitacora(p, u["nombre"], f"Actualizó {s['nombre']}: {s['estado']}"
                         + (f", entrega {s['fecha_entrega']}" if s.get("fecha_entrega") else "") + ".", "info")
        chuzo.avisar_prevencion(p)
        almacen.guardar(p)
        return chuzo.vista_proyecto(p, u)


# ---------------------------------------------------------------------------
# Voz a texto
# ---------------------------------------------------------------------------

MAX_AUDIO = 15 * 1024 * 1024


@app.post("/api/transcribir")
async def transcribir(request: Request):
    """Recibe el audio (WAV) grabado en la página y devuelve el texto. Whisper corre local: gratis y sin enviar datos afuera."""
    actual(request)
    datos = await request.body()
    if len(datos) > MAX_AUDIO:
        raise HTTPException(413, "El audio es muy largo")
    r = await run_in_threadpool(audio.transcribir, datos)
    if not r["ok"]:
        raise HTTPException(422, r["error"])
    return {"texto": r["texto"], "clasificacion": prevencion.clasificar(r["texto"])}


@app.post("/api/whatsapp/simular-audio")
async def simular_audio(request: Request):
    """Simulador de WhatsApp con audio real: se transcribe y se procesa igual que un audio de WhatsApp."""
    u = actual(request)
    datos = await request.body()
    r = await run_in_threadpool(audio.transcribir, datos)
    if not r["ok"]:
        raise HTTPException(422, r["error"])
    with almacen.BLOQUEO:
        chuzo.whatsapp_entrante(u["telefono"], r["texto"][:600], audio=True)
    return {"telefono": u["telefono"], "mensajes": _conversacion(u)}


def _bajar_audio_twilio(url: str) -> bytes:
    sid, token = os.getenv("TWILIO_ACCOUNT_SID", ""), os.getenv("TWILIO_AUTH_TOKEN", "")
    req = urllib.request.Request(url)
    if sid and token:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode())
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(MAX_AUDIO + 1)


# ---------------------------------------------------------------------------
# WhatsApp
# ---------------------------------------------------------------------------

class MensajeWA(BaseModel):
    texto: str
    audio: bool = False


def _conversacion(u: dict) -> list[dict]:
    return [{"dir": m["dir"], "texto": m["texto"], "audio": m.get("audio", False), "estado": m.get("estado", ""),
             "ts": m["ts"]} for m in almacen.wa_conversacion(u["telefono"])]


@app.get("/api/whatsapp/conversacion")
def conversacion(request: Request):
    u = actual(request)
    return {"telefono": u["telefono"], "mensajes": _conversacion(u),
            "twilio": bool(os.getenv("TWILIO_ACCOUNT_SID"))}


@app.post("/api/whatsapp/simular")
def simular_whatsapp(d: MensajeWA, request: Request):
    """Simulador de WhatsApp de la página: el usuario conversa con Chuzo desde su propio número."""
    u = actual(request)
    if not d.texto.strip():
        raise HTTPException(400, "Mensaje vacío")
    with almacen.BLOQUEO:
        chuzo.whatsapp_entrante(u["telefono"], d.texto[:600], audio=d.audio)
    return {"telefono": u["telefono"], "mensajes": _conversacion(u)}


@app.post("/api/whatsapp/webhook")
async def webhook_whatsapp(request: Request):
    """
    Webhook para WhatsApp real (formato Twilio). Configura en Twilio:
    "When a message comes in" → https://<tu-servidor>/api/whatsapp/webhook (POST).
    Los audios se transcriben con Whisper local (audio.py).
    """
    datos = urllib.parse.parse_qs((await request.body()).decode())
    tel = (datos.get("From", [""])[0]).replace("whatsapp:", "")
    texto = datos.get("Body", [""])[0]
    es_audio = datos.get("NumMedia", ["0"])[0] != "0" and not texto
    if es_audio:
        # Audio de WhatsApp (OGG/Opus): se baja de Twilio y se transcribe con Whisper local.
        try:
            r = await run_in_threadpool(lambda: audio.transcribir(_bajar_audio_twilio(datos["MediaUrl0"][0])))
        except Exception as e:  # noqa: BLE001
            r = {"ok": False, "error": f"No pude bajar el audio ({type(e).__name__})"}
        if r["ok"]:
            with almacen.BLOQUEO:
                respuestas = chuzo.whatsapp_entrante(tel, r["texto"][:600], audio=True)
        else:
            respuestas = ["Recibí tu audio, pero no pude transcribirlo. ¿Me lo escribes, por favor?"]
            almacen.wa_registrar(almacen.normalizar_telefono(tel), "entrante", "[audio sin transcribir]", audio=True)
    else:
        with almacen.BLOQUEO:
            respuestas = chuzo.whatsapp_entrante(tel, texto)
    xml = "<?xml version='1.0' encoding='UTF-8'?><Response>" + "".join(
        f"<Message>{escape(r)}</Message>" for r in respuestas) + "</Response>"
    return Response(content=xml, media_type="application/xml")
