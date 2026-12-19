# FaenApp — plataforma con Chuzo

Página responsiva con tres perfiles y Chuzo, el agente de coordinación de obra, en la página y en WhatsApp.

| Perfil | Qué puede hacer |
|---|---|
| **Jefe de Proyecto** (mayores permisos) | Ve todos sus proyectos y su estado. Revisa el estado del proyecto con Chuzo y decide las alertas en el chat (alternativas como botones, alternativa propia y confirmación antes de cambiar la Gantt). Genera el reporte y lo envía por correo. Invita a capataces y obreros, y ve el equipo y la bitácora. |
| **Capataz** (tareas específicas) | Ve los proyectos a los que está asignado y la Gantt por semana. Cierra el día de su frente con la lista de tareas e informa imprevistos. Verifica los mensajes de los obreros: los acepta (tipo, días y comentario) o los rechaza con un motivo. |
| **Obrero** (mínimo privilegio) | Ve sus proyectos y el tablero (solo lectura). Se comunica con Chuzo por WhatsApp para enviar alertas a su capataz. |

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
| Jefe de Proyecto | Paula Andrade | jefe@faenapp.cl |
| Capataz (Instalaciones) | Carla Vega | carla@faenapp.cl |
| Obrero (Instalaciones) | Pedro Soto | pedro@faenapp.cl |

Hay más capataces: luis@, jorge@ y ana@faenapp.cl. También otra obrera: marta@faenapp.cl.

## Qué está simulado (y cómo hacerlo real)

- **WhatsApp:** la página trae un teléfono simulado donde cada usuario conversa con Chuzo desde su número. El webhook real ya existe: `POST /api/whatsapp/webhook`, en formato Twilio. Para usar WhatsApp real:
  1. Crea una cuenta en Twilio y activa el *WhatsApp Sandbox*.
  2. Pon `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` y `TWILIO_WHATSAPP_FROM` en `.env`.
  3. Publica tu servidor (por ejemplo `ngrok http 8000`) y en Twilio configura "When a message comes in" → `https://<tu-url>/api/whatsapp/webhook`.
  4. Cada persona debe unirse al sandbox desde su teléfono. Los teléfonos de los usuarios deben coincidir con los de su cuenta.
- **Audios:** en el simulador, 🎤 envía el texto como si fuera un audio ya transcrito. Con WhatsApp real, transcribir audios requiere un servicio extra (por ejemplo, Whisper local). Mientras tanto, Chuzo pide escribir el mensaje.
- **Correos** (invitaciones y reportes): quedan registrados en `datos/correos.json` y la invitación muestra el enlace en pantalla. Enviarlos de verdad requiere un servidor SMTP.
- **Fotos de evidencia:** quedan para la siguiente versión.
