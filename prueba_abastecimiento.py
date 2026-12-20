"""
Prueba del plan de abastecimiento × carta Gantt con los dos ejemplos (edificio y colector).
Usa una carpeta de datos temporal: no toca tu demo.   Uso:  python prueba_abastecimiento.py
"""
import io
import pathlib
import sys
import tempfile
import urllib.request

AQUI = pathlib.Path(__file__).parent
sys.path.insert(0, str(AQUI))
import almacen  # noqa: E402

almacen.CARPETA = pathlib.Path(tempfile.mkdtemp())
almacen.PROYECTOS = almacen.CARPETA / "proyectos"

import prevencion  # noqa: E402

prevencion._DESCARGAR = None  # sin internet: el clima usa el pronóstico de demostración
_orig = urllib.request.urlopen
urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(OSError("sin red en la prueba"))

from fastapi.testclient import TestClient  # noqa: E402

import app as servidor  # noqa: E402

servidor.DEMO = True
c = TestClient(servidor.app)
EJ = AQUI / "ejemplos"


def entrar(mail):
    t = c.post("/api/login", json={"email": mail, "clave": "faenapp2027"}).json()["token"]
    return {"Authorization": "Bearer " + t}


def whatsapp(h):
    return [m["texto"] for m in c.get("/api/whatsapp/conversacion", headers=h).json()["mensajes"] if m["dir"] == "saliente"]


def caso(nombre, carta, plan, inicio, dias, esperado_inicial):
    J = entrar("jefe@faenapp.cl")
    r = c.post(f"/api/proyectos/importar?nombre={nombre}&inicio={inicio}&dia=1", content=carta.read_bytes(), headers=J)
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    antes = len(whatsapp(J))
    r = c.post(f"/api/proyectos/{pid}/abastecimiento/importar", content=plan.read_bytes(), headers=J)
    assert r.status_code == 200, r.text
    mats = {m["material"]: m for m in r.json()["materiales"]}
    print(f"\n=== {nombre}: {len(mats)} materiales cruzados con la carta Gantt")
    for m in mats.values():
        txt = f"se acaba el día {m['quiebre_dia']} ({m.get('sector')}), faltan {m['falta']:.0f} {m['unidad']}" if m["estado"] == "quiebre" else "alcanza"
        print(f"  · {m['material']}: {txt}")
    nuevos = whatsapp(J)[antes:]
    print(f"  Chuzo avisó por WhatsApp al jefe: {len(nuevos)} alerta(s) de material")
    for t in nuevos:
        print("    →", t[:150].replace("\n", " "))
    quiebres = {n for n, m in mats.items() if m["estado"] == "quiebre"}
    for n in esperado_inicial:
        assert n in quiebres, f"{n} debería ir a quiebre"
        assert any(n in t for t in nuevos), f"Chuzo no avisó por {n}"
    # Pasan los días: aparecen nuevas alertas, y cada una se avisa UNA sola vez.
    vistos = set(nuevos)
    for _ in range(dias):
        r = c.post(f"/api/proyectos/{pid}/siguiente-dia", headers=J)
        assert r.status_code == 200, r.text
    todos = whatsapp(J)
    mate = [t for t in todos[antes:] if "Se acabaría" in t]
    assert len(mate) == len(set(mate)), "se repitió un aviso"
    print(f"  Tras {dias} días de obra: {len(mate)} avisos de material en total (ninguno repetido)")
    for t in mate[len(nuevos):]:
        print("    + nuevo →", t[:110].replace("\n", " "))
    # El capataz del frente afectado también recibe el aviso, y solo puede actualizar su frente.
    return pid, J


# 1) Edificio (carta de plantilla, 5 pisos × 4 frentes)
pid, J = caso("Edificio ejemplo", EJ / "carta_gantt_edificio.xlsx", EJ / "plan_abastecimiento_edificio.xlsx", "2027-03-01", 14,
              ["Fierro A630", "Cañería de cobre 1\""])
L = entrar("luis@faenapp.cl")
est = c.get(f"/api/proyectos/{pid}/abastecimiento", headers=J).json()["materiales"]
fierro = next(m for m in est if m["material"] == "Fierro A630")
r = c.post(f"/api/proyectos/{pid}/abastecimiento/{fierro['id']}/stock", json={"stock": 50000}, headers=J)
assert r.status_code == 200
assert next(m for m in r.json()["materiales"] if m["material"] == "Fierro A630")["estado"] == "ok", "con más stock ya no debería acabarse"
print("\n  Conteo de bodega (50.000 kg de fierro): Chuzo recalcula y el material pasa a «alcanza» ✔")
ceramica = next(m for m in est if m["material"].startswith("Cerámica"))
assert c.post(f"/api/proyectos/{pid}/abastecimiento/{ceramica['id']}/stock", json={"stock": 10}, headers=L).status_code == 403
print("  Un capataz no puede tocar materiales de otro frente ✔")
assert c.post(f"/api/proyectos/{pid}/abastecimiento/importar", content=b"x", headers=L).status_code == 403
assert c.post(f"/api/proyectos/{pid}/abastecimiento/importar", content=b"no es un excel", headers=J).status_code == 400
print("  Solo el jefe sube el plan; un archivo inválido da error claro ✔")

# 2) Colector (carta de Project en PDF, 12 frentes × 10 tramos)
caso("Colector ejemplo", EJ / "carta_gantt_colector.pdf", EJ / "plan_abastecimiento_colector.xlsx", "2022-06-06", 12,
     ["Arena para sello", "Petróleo diésel"])
print("\nTODO OK")
