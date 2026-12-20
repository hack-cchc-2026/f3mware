# FaenApp · con Chuzo 🦫⛑️

**Sistema inteligente de prevención y replanificación semanal de obras de construcción.**
Que ningún frente de trabajo tenga que esperar a otro.

FaenApp conecta la planificación de la obra con lo que realmente pasa en terreno. **Chuzo**, su agente generativo (un cururo con casco), hace dos cosas:

- **Anticipa imprevistos:** clima, materiales, subcontratos y frentes que se van a topar.
- **Propone alternativas de replanificación:** con su costo y su plazo, para que el Administrador de Obra decida.

Si el administrador aprueba, la carta Gantt se actualiza para todo el equipo y los avisos salen por WhatsApp.

> Proyecto presentado en la **Hackathon 2026 de la Cámara Chilena de la Construcción (CChC)**.

---

## Índice

1. [El problema](#1-el-problema)
2. [La solución](#2-la-solución)
3. [Chuzo, un agente generativo](#3-chuzo-un-agente-generativo)
4. [Funcionalidades](#4-funcionalidades)
5. [Perfiles y permisos](#5-perfiles-y-permisos)
6. [Instalación y puesta en marcha](#6-instalación-y-puesta-en-marcha)
7. [Cómo usar la página web](#7-cómo-usar-la-página-web)
8. [FaenApp en terreno: la estación de monitoreo](#8-faenapp-en-terreno-la-estación-de-monitoreo)
9. [Configuración](#9-configuración-env)
10. [Estructura del repositorio](#10-estructura-del-repositorio)
11. [Qué está simulado, límites y trabajo futuro](#11-qué-está-simulado-límites-y-trabajo-futuro)
12. [Las cinco preguntas](#12-las-cinco-preguntas)
13. [Créditos y licencias de terceros](#13-créditos-y-licencias-de-terceros)

---

## 1. El problema

Una obra funciona como un sistema de actividades interrelacionadas: cuando una se atrasa, compromete a muchas otras. Ante un imprevisto, por ejemplo una lluvia el día de un hormigonado, los encargados tienen que hacer tres cosas:

1. evaluar las consecuencias,
2. reorganizar las actividades,
3. comunicar los cambios a cada cuadrilla.

Mientras eso ocurre, hay trabajadores esperando, maquinaria detenida y recursos que no generan valor.

**El problema no es solo que ocurran imprevistos, sino el tiempo que tarda una obra en adaptarse a ellos.** Según el último estudio de productividad de la CChC y la CDT, los proyectos analizados tienen una desviación promedio del **16 % en plazo** y del **5,6 % en presupuesto**.

## 2. La solución

FaenApp se basa en **Lean Construction**: busca reducir las pérdidas (esperas, retrabajos, movimientos innecesarios) y mantener la continuidad del flujo constructivo.

- **Carta Gantt vertical (Big Room digital):** la obra se dibuja como un edificio que crece piso a piso, siguiendo la secuencia constructiva. Todos ven la misma planificación actualizada.
- **Prevención:** Chuzo vigila el clima, los materiales y los subcontratos, y avisa antes de que afecten la planificación.
- **Reporte desde terreno:** cualquier trabajador puede avisar un problema por WhatsApp, escrito o en audio. El Jefe de Terreno lo verifica antes de que llegue al Administrador.
- **Replanificación:** Chuzo calcula qué actividades se ven afectadas y propone alternativas. El Administrador elige una y el cambio se aplica y se comunica solo.
- **Estación en terreno:** una caseta metálica con pantalla resistente, para que la planificación esté donde se trabaja (ver [sección 9](#9-faenapp-en-terreno-la-estación-de-monitoreo)).

## 3. Chuzo, un agente generativo

Chuzo es un **agente generativo híbrido**. Combina modelos de IA generativa, que entienden y redactan lenguaje natural, con herramientas de cálculo deterministas, que hacen las cuentas de la obra. Así las cifras siempre son verificables, y la IA se encarga de interpretar, explicar y comunicar.

### Qué parte es generativa

| Componente | Modelo | Qué genera |
|---|---|---|
| **Redacción de alertas** (`agente.py`) | **Llama 3.1 8B**, modelo de lenguaje abierto, ejecutado **localmente con Ollama** | La explicación de cada alerta para el Administrador, de 3 a 4 consejos prácticos antes de decidir, y los avisos de WhatsApp para cada capataz según la alternativa elegida. Responde en JSON con estructura fija. |
| **Chat con Chuzo** (`chuzo.py`) | Llama 3.1 8B (Ollama) | Respuestas en lenguaje natural a preguntas como "¿cuándo entregamos?" o "resumen de la semana", usando **solo** los datos del proyecto que se le entregan como contexto. |
| **Voz a texto** (`audio.py`) | **Whisper** (OpenAI), en su versión `faster-whisper`, local | La transcripción de los audios de los trabajadores, desde WhatsApp o desde el micrófono de la página. |

### Qué parte es cálculo (no generativa)

| Herramienta del agente | Qué calcula |
|---|---|
| `motor.py` | El ritmo real de cada frente (con la lista de tareas del día), la proyección día a día, los **choques entre frentes**, el programa base, la desviación, la capacidad improductiva (horas-persona) y el costo de cada alternativa. |
| `agente.py` | Las alternativas (mantener, reforzar, ajustar ritmo y combinada), cada una con sus supuestos. Recomienda la de **menor costo total**: cuadrillas paradas + costo extra + gastos generales + atraso. |
| `prevencion.py` | El pronóstico del clima (Open-Meteo) cruzado con los días en que cada frente trabaja. Las entregas atrasadas o sin confirmar, y las revisiones de subcontrato vencidas. También clasifica los mensajes de voz (clima / materiales / otro, con días y piso) por reglas. |
| `abastecimiento.py` | El consumo de cada material por frente según la carta Gantt y el stock simulado día a día, para saber cuándo se acabaría. |

### Cómo trabaja el agente

```mermaid
flowchart LR
  A[Reporte de terreno<br/>WhatsApp · voz · cierre del día] --> W[Whisper<br/>voz a texto]
  W --> V[Jefe de Terreno<br/>verifica]
  P[Vigilancia cada 6 h<br/>clima · materiales · subcontratos] --> M
  V --> M[Motor de cálculo<br/>proyección · choques · costos]
  M --> AL[Alternativas<br/>con supuestos]
  AL --> L[Llama 3.1 8B<br/>explica · aconseja · redacta avisos]
  L --> J{Administrador<br/>de Obra decide}
  J -- aprueba --> G[Gantt actualizada<br/>para todos]
  J -- aprueba --> WA[Avisos por WhatsApp]
  J -- rechaza / alternativa propia --> B[Bitácora]
```

### Límites del agente

- **No toma decisiones solo.** Cambiar la planificación o enviar avisos siempre requiere la aprobación del Administrador de Obra.
- **Si Ollama no está disponible,** Chuzo usa textos de plantilla y respuestas por reglas, así que la plataforma no se cae. Debajo de cada propuesta se indica de dónde salió el texto.
- **No inventa cifras:** el modelo solo redacta con los números que calculó el motor.
- **No revisa normativa** ni da instrucciones de seguridad: deriva al prevencionista o al ITO. La integración con normativa chilena está en el trabajo futuro.

## 4. Funcionalidades

### 🏢 Big Room: carta Gantt vertical del edificio
En el proyecto, la pestaña **Edificio** dibuja la obra piso a piso:

- cada fila es un piso, cada carril un frente y cada pieza ocupa los días en que ese frente trabaja en ese piso, con su avance;
- el programa base aparece como sombra punteada;
- las esperas al frente anterior van rayadas con una **P** y los imprevistos en rojo;
- con **Dependencias**, se ve la flecha de cada frente al siguiente.

Se puede arrastrar, acercar (＋ － o Ctrl/⌘ + rueda), ir a HOY o verla en pantalla completa.

### 📅 Semana
Es la vista por semana. Puede verse como calendario o como barras: cada columna es un frente, cada fila un día. Los colores indican realizado, programado, espera prevista, detenido por imprevisto y parado. Los hitos ◆ marcan los sectores terminados.

### 🔮 Prevención en tres ejes

| Eje | Qué vigila |
|---|---|
| 🌧️ Clima | Lluvia, viento, helada y calor sobre los días en que cada frente trabaja. El motor calcula cuánto movería la entrega. |
| 📦 Materiales y subcontratos | Entregas que llegan después de cuando el frente las necesita, entregas sin confirmar, revisiones de subcontrato vencidas y materiales que se acabarían según el plan de abastecimiento. |
| 🎤 Reportes de voz | Audios de WhatsApp o del micrófono de la página, transcritos y clasificados. Llegan al Jefe de Terreno con el tipo, los días y el piso ya sugeridos. |

Chuzo revisa cada 6 horas y también al cerrar el día. Avisa **una sola vez** por alerta, por WhatsApp y en la burbuja de la página.

### 🔁 Alternativas de replanificación
Para cada choque entre frentes, Chuzo compara hasta tres alternativas de acción contra **mantener el programa**:

- reforzar el frente lento,
- ajustar el ritmo del rápido (reasignando gente a otros sectores),
- una combinación de ambas.

Cada una muestra la entrega, la desviación, las horas-persona paradas, el costo extra, el costo de atraso, el costo total y sus supuestos. El Administrador también puede escribir una **alternativa propia**.

### 📄 Reporte de Chuzo
Incluye el resumen de la semana, las alertas, los consejos, las tareas cerradas, la capacidad improductiva, las alternativas comparadas, casos chilenos de referencia y los supuestos del cálculo. Se puede **enviar por correo** o imprimir.

### ➕ Nuevo proyecto desde una carta Gantt
Se sube la carta Gantt en Excel o PDF, en formato Microsoft Project (`Id · EDT · Nombre de tarea · Duración · Comienzo · Fin · Predecesoras · Recursos`). Chuzo arma el edificio, la ruta de frentes y la vigilancia. La plantilla se descarga desde la misma página, y hay ejemplos en `ejemplos/`.

### 📦 Abastecimiento
Se sube un plan de materiales (Material, Unidad, Frente, Cantidad total, Stock actual, Fecha de entrega, Cantidad entrega). Chuzo lo cruza con la carta Gantt y avisa antes de que algo se acabe.

### 💬 WhatsApp de Chuzo
- **Obreros:** envían alertas a su Jefe de Terreno, por texto o audio.
- **Jefes de Terreno y Administrador:** reciben alertas de revisión.

La página trae un teléfono simulado, y el webhook para WhatsApp real (Twilio) ya está implementado.

## 5. Perfiles y permisos

| Perfil | Permisos |
|---|---|
| **Administrador de Obra** (mayores permisos) | Ve todos sus proyectos y su estado. Revisa el proyecto con Chuzo, decide las alertas en el chat (alternativas como botones, alternativa propia y confirmación antes de cambiar la Gantt) y genera y envía el reporte. Crea proyectos desde una carta Gantt, sube el plan de abastecimiento, invita a jefes de terreno y obreros, y ve el equipo y la bitácora. |
| **Jefe de Terreno** (tareas específicas) | Ve sus proyectos, el Edificio y la Semana. Cierra el día de su frente con la lista de tareas e informa imprevistos. **Verifica los mensajes de los obreros:** los acepta (tipo, días y comentario), y así pasan como alerta al Administrador, o los rechaza con un motivo. |
| **Obrero** (mínimo privilegio) | Ve sus proyectos y el tablero en solo lectura. Se comunica con Chuzo por WhatsApp. |

Las contraseñas se guardan cifradas (PBKDF2). Cada acción de la API valida la sesión y el perfil.

## 6. Instalación y puesta en marcha

### Requisitos
- **Python 3.12.** Python 3.13 o más nuevo puede no tener todavía las librerías de voz (`faster-whisper`).
- **Git.**
- **Opcional:** [Ollama](https://ollama.com) con el modelo `llama3.1:8b`, para la redacción con IA. Sin Ollama, FaenApp funciona con plantillas.

### Pasos

```bash
git clone https://github.com/hack-cchc-2026/f3mware
cd f3mware
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app:app --reload
```

Abre **http://localhost:8000**. La primera vez se crean dos proyectos de demostración, **Edificio Los Aromos** y **Casas Altos del Valle**, con sus usuarios.

**Para las próximas veces:** `source .venv/bin/activate` y luego `uvicorn app:app --reload`.

### Cuentas de demostración
La contraseña de todas es `faenapp2027`. También hay botones en la pantalla de inicio de sesión.

| Perfil | Persona | Correo |
|---|---|---|
| Administrador de Obra | Paula Andrade | jefe@faenapp.cl |
| Jefe de Terreno (Instalaciones) | Carla Vega | carla@faenapp.cl |
| Obrero (Instalaciones) | Pedro Soto | pedro@faenapp.cl |

Otros jefes de terreno: luis@, jorge@ y ana@faenapp.cl. Otra obrera: marta@faenapp.cl.

### Ollama (IA generativa local)

```bash
ollama pull llama3.1:8b
# deja la app de Ollama abierta
```

**Si Ollama corre en otro computador de la misma red:**

1. En ese computador corre `launchctl setenv OLLAMA_HOST "0.0.0.0"` y reinicia Ollama.
2. En tu `.env`, pon `OLLAMA_URL=http://<IP-de-ese-equipo>:11434`.

### Voz (Whisper)
`pip install -r requirements.txt` instala `faster-whisper`. La primera transcripción descarga el modelo (unos 460 MB para `small`); desde ahí funciona sin internet. Háganla antes de una presentación. El micrófono de la página necesita `localhost` o https.

### Problemas frecuentes

| Mensaje | Solución |
|---|---|
| `[Errno 48] Address already in use` | Quedó otro servidor abierto. Ciérralo con `lsof -ti:8000 \| xargs kill`, o usa otro puerto: `uvicorn app:app --reload --port 8001`. Si cambias de puerto, actualiza también `FAENAPP_URL` en `.env`. |
| Falla la instalación de `faster-whisper` | El entorno no es Python 3.12. Bórralo (`rm -rf .venv`) y créalo con `python3.12 -m venv .venv`. |
| `ModuleNotFoundError` | No está activado el entorno: falta `source .venv/bin/activate`. |
| No se ven cambios de estilo | Recarga con Cmd/Ctrl + Shift + R, o abre una ventana de incógnito. |
| Volver a la demo desde cero | Desde el Administrador, usa **Reiniciar demo** dentro del proyecto. También puedes detener el servidor y borrar la carpeta `datos/`. |

**Pruebas automáticas:** `python prueba_prevencion.py` y `python prueba_abastecimiento.py`.

## 7. Cómo usar la página web

### Administrador de Obra
1. **Inicia sesión.** En **Tus proyectos** ves cada obra con su estado: 🔵 al día, 🟡 alerta (hasta 7 días de atraso proyectado) o 🔴 retraso. Cada una muestra su avance real contra el programa y su fecha de entrega.
2. **Entra a un proyecto.** Arriba ves el avance, la entrega proyectada, el programa base y la desviación. Al centro, el **Edificio** y la **Semana**.
3. **Chuzo** aparece como burbuja cuando hay alertas. Al abrirlo, muestra el resumen de la semana y las alertas numeradas. Para revisar una:
   - Escribe su número y lee el motivo, los consejos y las alternativas.
   - Elige una y confirma con **Sí, aplicar**. La Gantt cambia para todos y salen los avisos por WhatsApp.
   - Si prefieres otra solución, usa **Otra alternativa** y escríbela.
   - En las alertas preventivas (clima, materiales) puedes **Registrar como imprevisto**, marcar **Enterado** o pedir **Recordármelo después**.
4. **Botones del proyecto:**
   - **Revisar estado del proyecto:** Chuzo revisa la obra en ese momento.
   - **Generar reporte de Chuzo:** abre el reporte, que puedes **enviar a correo** o imprimir.
   - **Clima y avisos:** muestra la prevención.
   - **Abastecimiento:** para subir el plan de materiales.
   - **WhatsApp:** abre la conversación con Chuzo.
5. **Panel lateral:** desde **Equipo → Invitar** sumas jefes de terreno u obreros (se genera el enlace de registro). También está la **Bitácora**, con todo lo ocurrido, y el interruptor para pausar a Chuzo.
6. **Nuevo proyecto:** desde **Tus proyectos**, sube la carta Gantt en Excel o PDF y, si quieres, el plan de abastecimiento.

### Jefe de Terreno
1. **Entra a su proyecto.** La tarjeta **Mi frente hoy** muestra el piso actual. Marca las tareas terminadas y aprieta **Cerrar el día**. Si hubo un imprevisto, marca la casilla e indica el tipo, los días y qué pasó.
2. Cuando un obrero envía un mensaje, Chuzo avisa en la burbuja y por WhatsApp. En el chat:
   - **Aceptar y alertar al jefe:** eliges el tipo de imprevisto y los días, y puedes agregar un comentario.
   - **Rechazar:** escribes el motivo, y Chuzo se lo avisa al trabajador.
3. Si se equivocó al cerrar el día, puede usar **Corregir el registro de hoy**.

### Obrero
1. Ve el tablero de sus proyectos en modo de solo lectura.
2. Para avisar un problema: abre **WhatsApp de Chuzo**, escribe `hola`, elige el proyecto, responde `1` (enviar alerta) y cuenta qué pasó, escribiendo o con audio 🎙️. Chuzo le muestra la transcripción para confirmarla. Al responder `1`, el mensaje llega a su Jefe de Terreno.

## 8. FaenApp en terreno: la estación de monitoreo

El objetivo final es llevar FaenApp a la obra con una **estación de monitoreo física**: transformar el Big Room tradicional en un espacio inteligente, conectado y accesible para todos.

- **Caseta metálica** resistente a polvo, golpes e intemperie, ubicada en la obra.
- **Pantalla resistente** donde se ven la planificación del edificio, las actividades del día y las alertas de Chuzo, y donde los jefes de terreno pueden actualizar el avance.
- **Mouse tipo trackball, como el de los ecógrafos:** se usa con guantes de trabajo, no tiene piezas sueltas y se limpia fácil. Así la consulta no interrumpe la faena.
- Funciona con la misma página web: no requiere instalar nada distinto.

📐 **Modelo 3D de la caseta:** [carpeta del proyecto en Google Drive](hhttps://drive.google.com/drive/folders/1b4tlLCf__m7hcSOXcwYJ0GS8auUUkRcY?usp=sharing)

## 9. Configuración (`.env`)

| Variable | Para qué sirve | Valor por defecto |
|---|---|---|
| `FAENAPP_URL` | Dirección que Chuzo pone en sus mensajes | `http://localhost:8000` |
| `FAENAPP_DEMO` | `1` muestra las cuentas demo y los botones de simulación | `1` |
| `FAENAPP_REINICIAR_DEMO` | `1` recrea la demo cada vez que se levanta el servidor | `0` |
| `IA_PROVEEDOR` | `ollama`, `anthropic` o `plantilla` | `ollama` |
| `OLLAMA_URL` / `OLLAMA_MODEL` / `OLLAMA_TIMEOUT` | Servidor, modelo y tiempo máximo de la IA local | `http://localhost:11434` / `llama3.1:8b` / `120` |
| `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` / `TWILIO_WHATSAPP_FROM` | WhatsApp real (opcional) | vacío: simulado |
| `FAENAPP_CIUDAD` | Ciudad para el pronóstico del clima | `Santiago` |
| `FAENAPP_VIGILANCIA_MIN` | Cada cuántos minutos revisa Chuzo por su cuenta | `360` |
| `WHISPER_MODEL` | Modelo de voz: `tiny`, `base`, `small` o `medium` | `small` |

El archivo `.env` y la carpeta `datos/` **no se suben** al repositorio (están en `.gitignore`).

## 10. Estructura del repositorio

| Archivo | Qué hace |
|---|---|
| `app.py` | API (FastAPI): sesiones, permisos por perfil, proyectos, chat, reporte, prevención, abastecimiento, invitaciones y webhook de WhatsApp. |
| `chuzo.py` | El agente: resumen semanal, alertas por perfil, verificación del Jefe de Terreno, aplicación de alternativas, avisos por WhatsApp, reporte y chat con Ollama. |
| `agente.py` | Detección de choques, alternativas con costos y supuestos, y redacción con el modelo generativo. |
| `motor.py` | Ritmos reales, proyección, programa base, cronograma, vista de edificio y estado del proyecto. |
| `prevencion.py` | Clima (Open-Meteo), materiales, subcontratos y clasificación de reportes de voz. |
| `abastecimiento.py` | Plan de materiales cruzado con la carta Gantt. |
| `audio.py` | Voz a texto con Whisper local. |
| `importar_gantt.py` | Importación de cartas Gantt (Excel, PDF o formato MS Project) y plantilla. |
| `almacen.py` | Datos en JSON (`datos/`): proyectos, usuarios, sesiones, invitaciones, WhatsApp, correos y la demo. |
| `casos.json` | Casos chilenos de referencia para el reporte. |
| `static/` | La página: `index.html`, `estilos.css`, `app.js`, `edificio.js`, `prevencion.js`, `voz.js`, la imagen de Chuzo y los fondos. |
| `ejemplos/` | Cartas Gantt y planes de abastecimiento de ejemplo. |
| `prueba_*.py` | Pruebas automáticas. |

## 11. Qué está simulado, límites y trabajo futuro

**Simulado en la demo:**

- **WhatsApp:** usa un teléfono simulado dentro de la página. Para usar WhatsApp real:
  1. Crea una cuenta en Twilio y activa el *WhatsApp Sandbox*.
  2. Completa las variables `TWILIO_*` en `.env`.
  3. Publica el servidor (por ejemplo, `ngrok http 8000`).
  4. En Twilio, configura "When a message comes in" → `https://<tu-url>/api/whatsapp/webhook`.
- **Correos** (invitaciones y reportes): quedan en `datos/correos.json`. Enviarlos de verdad requiere un servidor SMTP.
- **Datos de la obra de demostración:** el avance de los días anteriores es simulado, y el clima usa un pronóstico de ejemplo porque las fechas de la demo son de 2027.

**Trabajo futuro:**

- Integrar la **normativa chilena** (por ejemplo, restricciones de seguridad y de trabajo con lluvia o viento) como restricción en las alternativas.
- Fotos como evidencia de avance y de imprevistos.
- Optimización matemática de toda la obra (por ejemplo, con OR-Tools CP-SAT), sumando maquinaria y materiales a los frentes.
- Base de datos y despliegue en la nube para varias obras.
- Construir y probar la estación de monitoreo en una obra piloto.

## 12. Las cinco preguntas

1. **¿Quién es su dueño?** El **Administrador de Obra**: decide cada alerta y aprueba cada cambio en la Gantt. El Jefe de Terreno verifica lo que llega de terreno y el obrero informa.
2. **¿Cuándo actúa?**
   - cuando un Jefe de Terreno cierra el día o acepta un mensaje,
   - cuando llega un WhatsApp,
   - cada 6 horas, en su vigilancia de clima, materiales y subcontratos,
   - cuando el Administrador aprieta **Revisar estado del proyecto**.
3. **¿Qué hace solo y qué necesita aprobación humana?**
   - **Solo:** transcribe, clasifica, proyecta, detecta choques, calcula alternativas, redacta consejos y avisos, y alerta.
   - **Con aprobación:** el Jefe de Terreno valida que un reporte es correcto, y el Administrador confirma ("¿estás de acuerdo con estos cambios?") antes de modificar la planificación o enviar avisos.
4. **¿Cómo se corrige?**
   - El obrero corrige su transcripción antes de enviarla.
   - El Jefe de Terreno rechaza con un motivo o anula su registro del día.
   - El Administrador elige otra alternativa, escribe una propia o pausa a Chuzo.
   - Todo queda en la bitácora.
   - Después de cada cambio, el ritmo se vuelve a medir con datos reales.
5. **¿Qué necesita para funcionar?**
   - un navegador (celular, PC o la estación en terreno),
   - WhatsApp,
   - la carta Gantt de la obra (Excel o PDF) y, si se quiere, el plan de abastecimiento,
   - el costo diario de cada cuadrilla,
   - Ollama en un equipo del proyecto, que es opcional.

**Por qué no es "otra pantalla más":**

- **No es un chatbot:** no se limita a responder; prevé, calcula y deja la solución lista.
- **No es un dashboard:** el centro es la decisión, y al aprobarla el sistema actúa (aplica el cambio y avisa).
- **No suma formularios:** el capataz marca tareas en segundos, el obrero manda un audio y la coordinación les llega escrita.

## 13. Créditos y licencias de terceros

- **Llama 3.1 8B** (Meta), ejecutado con **Ollama**. Su uso está sujeto a la licencia comunitaria de Llama 3.1.
- **Whisper** (OpenAI, licencia MIT), en su versión **faster-whisper** (SYSTRAN).
- **Open-Meteo:** datos del clima, gratis y sin clave.
- **FastAPI**, **Uvicorn**, **openpyxl** y **pdfplumber**.
- Estudio de productividad citado: CChC y CDT.
- Fundamentos . [Referencias](https://drive.google.com/drive/folders/1kYVd_iBRnu-gNvIn2HBTZeTOYdnVRqHp?usp=sharing)

---

**Somos FaenApp. Porque un imprevisto no tiene por qué detener toda una obra.**