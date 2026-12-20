"""Pruebas de la vista de edificio, la prevención (clima, materiales, subcontratos) y la voz. Ejecuta: python prueba_prevencion.py"""
import copy
import datetime as dt
import io
import math
import struct
import tempfile
import wave
from pathlib import Path

import almacen

almacen.CARPETA = Path(tempfile.mkdtemp())
almacen.PROYECTOS = almacen.CARPETA / "proyectos"
almacen.crear_demo()

import audio  # noqa: E402
import motor  # noqa: E402
import prevencion as pv  # noqa: E402

p = almacen.cargar("edificio-los-aromos")
pv.migrar(p)

# --- Edificio
e = motor.edificio(p)
assert len(e["piezas"]) == len(p["frentes"]) * len(p["sectores"]) and e["hoy"] == p["dia_actual"]
assert all(z["tipo"] in ("espera", "detenido") for z in e["pausas"])
assert len({f["codigo"] for f in e["frentes"]}) == len(e["frentes"]), "los códigos de frente no deben repetirse"
for f in p["frentes"]:                      # cada frente entra a un piso después de que el anterior lo liberó
    pass
for s in p["sectores"]:
    prev = None
    for f in p["frentes"]:
        pz = next(x for x in e["piezas"] if x["frente"] == f["id"] and x["sector"] == s)
        if prev:
            assert pz["ini"] > prev["fin"], "dependencia entre frentes rota"
        prev = pz
print("✔ Edificio: piezas, pausas y dependencias entre frentes")

# --- Clima: pronóstico simulado, caché semanal, sin conexión
hoy_real = dt.datetime(2027, 3, 23, 9, 0)
llamadas = []
def falso(url):
    llamadas.append(url)
    f0 = dt.date(2027, 3, 23)
    t = [(f0 + dt.timedelta(days=i)).isoformat() for i in range(14)]
    return {"daily": {"time": t, "precipitation_sum": [0, 0, 0, 12] + [0] * 10, "precipitation_probability_max": [5, 5, 5, 90] + [5] * 10,
                      "wind_gusts_10m_max": [20] * 14, "temperature_2m_min": [10] * 14, "temperature_2m_max": [22] * 14}}
c1 = pv.clima(p, get=falso, ahora=hoy_real)
assert c1["estado"] == "vigente" and len(c1["dias"]) == 14 and len(llamadas) == 1
c2 = pv.clima(p, get=falso, ahora=hoy_real + dt.timedelta(days=3))
assert len(llamadas) == 1, "dentro de la semana usa la caché"
c3 = pv.clima(p, get=falso, ahora=hoy_real + dt.timedelta(days=8))
assert len(llamadas) == 2, "pasada la semana renueva"
def sin_red(url):
    raise OSError("sin conexión")
c4 = pv.clima(p, get=sin_red, ahora=hoy_real + dt.timedelta(days=20))
assert c4["estado"] == "desactualizado" and c4["dias"]
al = pv.alertas_clima(p, pronostico=c1)
assert al and al[0]["eje"] == "clima" and "lluvia" in al[0]["titulo"].lower() and al[0]["frente"] == "F1"
assert all(a["dias_entrega"] >= 0 for a in al)
almacen._escribir(pv.CACHE_CLIMA, {})
q = copy.deepcopy(p)
vacio = pv.alertas_clima(q, pronostico={"dias": [], "estado": "sin_datos"})
assert vacio == []
print("✔ Clima: caché semanal, renovación, sin conexión y alertas con efecto calculado:", al[0]["titulo"])

# --- Suministros
sa = pv.alertas_suministros(p)
assert any("llegaría" in a["titulo"] and a["dias_entrega"] > 0 for a in sa), "material que llega tarde"
assert any(a["titulo"].startswith("Revisar subcontrato") for a in sa)
q = copy.deepcopy(p)
for s in q["suministros"]:
    s["estado"] = "entregado"
q["abastecimiento"] = []
assert pv.alertas_suministros(q) == []
q = copy.deepcopy(p)   # sin confirmar y para pronto
q["abastecimiento"] = []
d = pv.fecha_de(q, q["dia_actual"])
q["suministros"] = [{"id": "X", "tipo": "material", "nombre": "Cemento", "proveedor": "Melón", "frente": "F1", "sector": None,
                     "fecha_necesaria": (d + dt.timedelta(days=4)).isoformat(), "fecha_entrega": (d + dt.timedelta(days=3)).isoformat(),
                     "estado": "pendiente", "responsable": "Luis"}]
assert pv.alertas_suministros(q)[0]["titulo"].startswith("Confirmar entrega")
print("✔ Materiales y subcontratos: atraso, confirmación y revisión")

# --- Voz: clasificación y transcripción simulada
cl = pv.clasificar("Jefe, está lloviendo fuerte en el piso 3, vamos a perder dos días", p["sectores"])
assert cl == {"eje": "clima", "tipo": "clima", "dias": 2, "sector": "Piso 3"}, cl
cl = pv.clasificar("No llegaron las cañerías del proveedor, faltan materiales para el piso 2")
assert cl["eje"] == "suministros" and cl["sector"] == "Piso 2"
assert pv.clasificar("La grúa se quebró, 3 días")["tipo"] == "equipo_detenido"
assert pv.clasificar("Hola, buen día")["eje"] == "otro"

class Seg:
    text = "Hay lluvia en el piso 3"
class Modelo:
    def transcribe(self, *a, **k):
        return [Seg()], None
audio._MODELO["small"] = Modelo()
b = io.BytesIO()
w = wave.open(b, "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
w.writeframes(struct.pack("<" + "h" * 9600, *[int(3000 * math.sin(i / 7)) for i in range(9600)])); w.close()
r = audio.transcribir(b.getvalue())
assert r["ok"] and "lluvia" in r["texto"], r
assert not audio.transcribir(b"")["ok"]
print("✔ Voz: clasificación de eje/tipo/días/sector y transcripción (WAV estéreo 48 kHz → mono 16 kHz)")

# --- Chuzo: avisa una sola vez, y no cambia la programación
import chuzo  # noqa: E402
fin0 = motor.proyectar(p, motor.estado_actual(p))["fin_obra"]
n1 = chuzo.avisar_prevencion(p)
n2 = chuzo.avisar_prevencion(p)
assert n1 > 0 and n2 == 0, (n1, n2)
assert motor.proyectar(p, motor.estado_actual(p))["fin_obra"] == fin0, "avisar no debe mover la programación"
j = almacen.usuarios()["u-jefe"]
a0 = chuzo.alertas_prevencion(p)[0]
u = almacen.usuarios()["u-carla"]
try:
    chuzo.resolver_prevencion(p, u, a0["id"], "registrar")
    raise AssertionError("un capataz no puede registrar")
except PermissionError:
    pass
chuzo.resolver_prevencion(p, j, a0["id"], "enterado")
assert all(a["id"] != a0["id"] for a in chuzo.alertas_prevencion(p))
print("✔ Chuzo: avisa una sola vez, solo propone, y el capataz no puede registrar imprevistos preventivos")
print("\nTODO OK")
