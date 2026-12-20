# FaenApp — plataforma con Chuzo

Página responsiva con tres perfiles y Chuzo, el agente de coordinación de obra, en la página y en WhatsApp.

| Perfil | Qué puede hacer |
|---|---|
| **Administrador de Obra** (mayores permisos) | Ve todos sus proyectos y su estado. Revisa el estado del proyecto con Chuzo y decide las alertas en el chat (alternativas como botones, alternativa propia y confirmación antes de cambiar la Gantt). Genera el reporte y lo envía por correo. Invita a jefes de terreno y obreros, y ve el equipo y la bitácora. |
| **Jefe de Terreno** (tareas específicas) | Ve los proyectos a los que está asignado y la Gantt por semana. Cierra el día de su frente con la lista de tareas e informa imprevistos. Verifica los mensajes de los obreros: los acepta (tipo, días y comentario) o los rechaza con un motivo. |
| **Obrero** (mínimo privilegio) | Ve sus proyectos y el tablero (solo lectura). Se comunica con Chuzo por WhatsApp para enviar alertas a su jefe de terreno. |

## Cómo correrlo

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app:app --reload
```

Abre http://localhost:8000. La primera vez se crean dos proyectos de demostración, **Edificio Los Aromos** y **Casas Altos del Valle**, con sus usuarios.

**Cuentas de demo** (contraseña `faenapp2027`; también hay botones en la pantalla de inicio de sesión):

| Perfil | Persona | Correo |
|---|---|---|
| Administrador de Obra | Paula Andrade | jefe@faenapp.cl |
| Jefe de Terreno (Instalaciones) | Carla Vega | carla@faenapp.cl |
| Obrero (Instalaciones) | Pedro Soto | pedro@faenapp.cl |

Hay más capataces: luis@, jorge@ y ana@faenapp.cl. También otra obrera: marta@faenapp.cl.

## Novedades: vista de edificio y alertas preventivas de Chuzo

**Big Room · vista de edificio.** En el proyecto, la pestaña **🏢 Edificio** dibuja la obra como un edificio que crece piso a piso:
cada fila es un piso, cada carril un frente y cada pieza «frente en sector» ocupa los días en que se trabaja (con su avance).
Muestra el programa base como sombra punteada, las pausas (espera al frente anterior) rayadas con una **P**, los imprevistos en rojo
y, con «Dependencias», la flecha de cada frente al siguiente. Se arrastra con el mouse y se acerca con ＋ － o Ctrl/⌘ + rueda.
Los datos salen de `motor.edificio()`, así que se actualiza solo con el avance que cierran los jefes de terreno. Código: `static/edificio.js`.

**Chuzo previene en 3 ejes** (`prevencion.py`). Solo propone: el Administrador de Obra aprueba.

| Eje | Qué vigila | Cómo |
|---|---|---|
| 🌧️ Clima | lluvia, viento, helada y calor sobre los días en que cada frente trabaja | Open-Meteo (gratis, sin clave), pronóstico renovado **cada semana**; el motor calcula cuánto movería la entrega |
| 📦 Materiales y subcontratos | entregas que llegan después de cuando el frente las necesita, entregas sin confirmar y revisiones de subcontrato vencidas | `p["suministros"]` en el JSON del proyecto, o `POST /api/proyectos/{pid}/suministros` |
| 🎤 Voz a texto | audios de WhatsApp o del micrófono de la página | Whisper local (`audio.py`); el texto se clasifica en clima / materiales / otro, con días y piso, y llega al jefe de terreno ya sugerido |

Chuzo revisa cada 6 horas (`FAENAPP_VIGILANCIA_MIN`) y también al cerrar el día; avisa **una sola vez** por alerta, por WhatsApp, al Jefe
de Proyecto y al jefe de terreno del frente. En la página aparecen en el chat de Chuzo con sus consecuencias; ahí el jefe puede «Registrar como
imprevisto» (se recalcula y pasa por las alternativas de siempre), marcar «Enterado» o «Recordármelo después».

- Ciudad del clima: `FAENAPP_CIUDAD` en `.env` (el proyecto de demostración usa un pronóstico de ejemplo porque sus fechas son de 2027).
- Voz: `pip install -r requirements.txt` instala `faster-whisper`; la primera vez baja el modelo (unos 460 MB para `small`) y después funciona sin internet.
  Audios de WhatsApp real (OGG) necesitan `pip install -U av`. El micrófono de la página necesita `localhost` o https.
- Pruebas: `python prueba_prevencion.py`.

## Qué está simulado (y cómo hacerlo real)

- **WhatsApp:** la página trae un teléfono simulado donde cada usuario conversa con Chuzo desde su número. El webhook real ya existe: `POST /api/whatsapp/webhook`, en formato Twilio. Para usar WhatsApp real:
  1. Crea una cuenta en Twilio y activa el *WhatsApp Sandbox*.
  2. Pon `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` y `TWILIO_WHATSAPP_FROM` en `.env`.
  3. Publica tu servidor (por ejemplo `ngrok http 8000`) y en Twilio configura "When a message comes in" → `https://<tu-url>/api/whatsapp/webhook`.
  4. Cada persona debe unirse al sandbox desde su teléfono. Los teléfonos de los usuarios deben coincidir con los de su cuenta.
- **Audios:** en el simulador, 🎤 envía el texto como si fuera un audio ya transcrito, y 🎙️ graba un audio real que se transcribe con Whisper local. Con WhatsApp real, el webhook baja el audio de Twilio y lo transcribe igual.
- **Correos** (invitaciones y reportes): quedan registrados en `datos/correos.json` y la invitación muestra el enlace en pantalla. Enviarlos de verdad requiere un servidor SMTP.
- **Fotos de evidencia:** quedan para la siguiente versión.

## Abastecimiento × carta Gantt
Botón "📦 Abastecimiento": el jefe sube un plan (xlsx/pdf: Material, Unidad, Frente, Cantidad total, Stock actual, Fecha de entrega, Cantidad entrega; plantilla descargable). Chuzo calcula el consumo por frente desde la carta Gantt, simula el stock día a día y avisa por WhatsApp (una vez por alerta) antes de que se acabe. Ejemplos en `ejemplos/`; prueba: `python prueba_abastecimiento.py`. Las fechas del plan son absolutas: el proyecto debe tener la misma fecha de inicio que la carta.
