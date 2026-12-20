/* FaenApp — página por perfil (Administrador de Obra, Jefe de Terreno, Obrero) con Chuzo. */
"use strict";

const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const clp = n => "$" + Math.round(n || 0).toLocaleString("es-CL");
const pct = x => Math.round((x || 0) * 100) + "%";
const desvTxt = d => d > 0 ? `+${d} días` : d < 0 ? `${d} días` : "en plazo";
const DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];

let TOKEN = localStorage.getItem("faenapp_token") || "";
let YO = null;          // usuario + proyectos
let P = null;           // vista del proyecto abierto
let semanaVista = null;
let estiloSemana = "calendario"; // calendario (días × frentes) o barras (tipo Project) // semana que muestra la Gantt
let sondeo = null;

function toast(t, ms = 3500) {
  const el = $("#toast"); el.textContent = t; el.style.display = "block";
  clearTimeout(toast.t); toast.t = setTimeout(() => el.style.display = "none", ms);
}

async function api(metodo, ruta, cuerpo) {
  const r = await fetch(ruta, {
    method: metodo,
    headers: { "Content-Type": "application/json", ...(TOKEN ? { Authorization: "Bearer " + TOKEN } : {}) },
    body: cuerpo ? JSON.stringify(cuerpo) : undefined,
  });
  const d = await r.json().catch(() => ({}));
  if (r.status === 401 && TOKEN) { salir(false); throw new Error(d.detail || "Sesión vencida"); }
  if (!r.ok) throw new Error(d.detail || "Error del servidor");
  return d;
}

function salir(avisar = true) {
  if (TOKEN && avisar) api("POST", "/api/logout").catch(() => {});
  TOKEN = ""; YO = null; P = null; localStorage.removeItem("faenapp_token");
  location.hash = "#/login";
}

function iniciales(n) { return n.split(" ").map(x => x[0]).slice(0, 2).join("").toUpperCase(); }

function barra() {
  if (!YO) return "";
  const u = YO.usuario;
  return `<header class="barra">
    <a class="logo" href="#/perfil"><img src="/static/chuzo.png" alt="" width="32" height="32"><span class="marca">Faen<em>App</em></span></a>
    <div class="yo">${esc(u.nombre)}<small>${esc(u.rol_nombre)}</small></div>
    <button class="salir" id="btn-salir">Salir</button>
  </header>`;
}
function conectarBarra() { const b = $("#btn-salir"); if (b) b.onclick = () => salir(); }

const CIUDAD = `<svg class="ciudad" viewBox="0 0 1200 400" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
  <g fill="#3a4555">
    <rect x="40" y="170" width="120" height="230"/><rect x="180" y="110" width="90" height="290"/><rect x="290" y="210" width="140" height="190"/>
    <rect x="450" y="70" width="110" height="330"/><rect x="580" y="160" width="130" height="240"/><rect x="730" y="120" width="100" height="280"/>
    <rect x="850" y="200" width="150" height="200"/><rect x="1020" y="140" width="140" height="260"/>
  </g>
  <g stroke="#f5b700" stroke-width="5" fill="none">
    <path d="M500 70V10h330"/><path d="M820 10v70"/><path d="M500 10l60 60M560 10l-60 60"/><path d="M820 80l-12 20h24z"/>
  </g>
  <g fill="#4d596b">${Array.from({ length: 40 }, (_, i) => `<rect x="${60 + (i % 10) * 110}" y="${200 + Math.floor(i / 10) * 45}" width="18" height="22"/>`).join("")}</g>
</svg>`;

// ---------------------------------------------------------------- rutas
async function router() {
  clearInterval(sondeo);
  const partes = location.hash.replace(/^#\/?/, "").split("/");
  const ruta = partes[0] || "";
  if (ruta === "registro") return vistaRegistro(partes[1]);
  if (ruta === "login") return vistaLogin();
  if (!TOKEN) return ruta === "" ? vistaHero() : (location.hash = "#/login");
  try { YO = await api("GET", "/api/yo"); } catch (e) { return; }
  if (ruta === "" ) return vistaHero();
  if (ruta === "perfil") return vistaPerfil();
  if (ruta === "whatsapp") return vistaWhatsApp();
  if (ruta === "p" && partes[1]) {
    if (partes[2] === "reporte") return vistaReporte(partes[1]);
    return vistaProyecto(partes[1]);
  }
  location.hash = "#/perfil";
}
window.addEventListener("hashchange", router);

// ---------------------------------------------------------------- portada
function vistaHero() {
  ocultarChuzo();
  $("#app").innerHTML = `<section class="hero">${CIUDAD}
    <div class="contenido">
      <h1>Faen<span>App</span></h1>
      <div class="acciones">
        ${TOKEN ? `<a class="btn primario" href="#/perfil">Ir a mis proyectos</a>` : `<a class="btn primario" href="#/login">Iniciar sesión</a>`}
      </div>
      <div class="rasgos"><span>Administrador de Obra</span><span>Jefe de Terreno</span><span>Obrero</span></div>
    </div>
    <div class="mascota">
      <img src="/static/chuzo.png" alt="Chuzo, el agente de FaenApp"></div>
  </section>`;
}

// ---------------------------------------------------------------- login
async function vistaLogin() {
  ocultarChuzo();
  $("#app").innerHTML = `<section class="acceso">
    <div class="formulario">
      <a class="logo" href="#/" style="color:var(--texto)"><img src="/static/chuzo.png" alt="" width="36"><span class="marca">Faen<em style="color:var(--naranjo)">App</em></span></a>
      <h1 style="margin-top:24px">Inicio de sesión</h1>
      <form id="f-login">
        <label class="campo" for="l-email">Correo</label><input id="l-email" type="email" autocomplete="username" required>
        <label class="campo" for="l-clave">Contraseña</label><input id="l-clave" type="password" autocomplete="current-password" required>
        <div id="l-error"></div>
        <button class="btn primario ancho" style="margin-top:16px">Entrar</button>
      </form>
      <p class="chico">¿Jefe de Terreno u obrero? Tu administrador de obra te envía una invitación por correo para crear tu cuenta.</p>
      <div class="demo-cuentas" id="demo-cuentas"></div>
    </div>
    <div class="panel">${CIUDAD}<div class="mensaje"><img src="/static/chuzo.png" alt=""><p>Coordina tus frentes de trabajo con Chuzo.</p></div></div>
  </section>`;
  $("#f-login").onsubmit = async e => {
    e.preventDefault();
    try {
      const r = await api("POST", "/api/login", { email: $("#l-email").value, clave: $("#l-clave").value });
      TOKEN = r.token; localStorage.setItem("faenapp_token", TOKEN); location.hash = "#/perfil";
    } catch (err) { $("#l-error").innerHTML = `<div class="error">${esc(err.message)}</div>`; }
  };
  try {
    const d = await api("GET", "/api/demo/cuentas");
    if (d.cuentas.length) {
      $("#demo-cuentas").innerHTML = `<b>Cuentas de demostración</b> <span class="chico">(contraseña ${esc(d.clave)})</span>
        <div class="lista">${d.cuentas.map(c => `<button data-email="${esc(c.email)}"><b>${esc(c.rol)}</b>${esc(c.nombre)} · ${esc(c.email)}</button>`).join("")}</div>`;
      document.querySelectorAll("#demo-cuentas button").forEach(b => b.onclick = () => {
        $("#l-email").value = b.dataset.email; $("#l-clave").value = d.clave; $("#f-login").requestSubmit();
      });
    }
  } catch (e) { /* sin demo */ }
}

// ---------------------------------------------------------------- registro por invitación
async function vistaRegistro(token) {
  ocultarChuzo();
  let inv;
  try { inv = await api("GET", "/api/invitaciones/" + encodeURIComponent(token || "")); }
  catch (e) { $("#app").innerHTML = `<main><div class="tarjeta"><h1>Invitación no válida</h1><p>${esc(e.message)}</p><a class="btn primario" href="#/login">Ir al inicio de sesión</a></div></main>`; return; }
  $("#app").innerHTML = `<section class="acceso">
    <div class="formulario">
      <a class="logo" href="#/" style="color:var(--texto)"><img src="/static/chuzo.png" alt="" width="36"><span class="marca">Faen<em style="color:var(--naranjo)">App</em></span></a>
      <h1 style="margin-top:24px">Registro</h1>
      <p class="suave">${esc(inv.por)} te invitó como <b>${esc(inv.rol_nombre)}</b> al proyecto <b>${esc(inv.proyecto_nombre)}</b>.</p>
      <form id="f-reg">
        <label class="campo">Nombre</label><input id="r-nombre" value="${esc(inv.nombre)}" required>
        <label class="campo">Correo</label><input value="${esc(inv.email)}" disabled>
        <label class="campo">Teléfono (WhatsApp)</label><input id="r-tel" value="${esc(inv.telefono)}" placeholder="+569…" required>
        <label class="campo">Contraseña (mínimo 8 caracteres)</label><input id="r-clave" type="password" minlength="8" autocomplete="new-password" required>
        <div id="r-error"></div>
        <button class="btn primario ancho" style="margin-top:16px">Crear cuenta y entrar</button>
      </form>
      <p class="chico">Con tu teléfono podrás escribirle a Chuzo por WhatsApp.</p>
    </div>
    <div class="panel">${CIUDAD}<div class="mensaje"><img src="/static/chuzo.png" alt=""><p>Bienvenido al equipo de ${esc(inv.proyecto_nombre)}.</p></div></div>
  </section>`;
  $("#f-reg").onsubmit = async e => {
    e.preventDefault();
    try {
      const r = await api("POST", "/api/registro", { token, nombre: $("#r-nombre").value, telefono: $("#r-tel").value, clave: $("#r-clave").value });
      TOKEN = r.token; localStorage.setItem("faenapp_token", TOKEN); location.hash = "#/perfil";
    } catch (err) { $("#r-error").innerHTML = `<div class="error">${esc(err.message)}</div>`; }
  };
}

// ---------------------------------------------------------------- perfil
// ---------------------------------------------------------------- Nuevo proyecto desde una carta Gantt (Excel)
function formularioImportar() {
  const hoy = new Date().toISOString().slice(0, 10);
  return `<div class="tarjeta" id="imp"><h2>➕ Nuevo proyecto desde una carta Gantt</h2>
    <p class="suave">Sube tu carta Gantt en el formato estándar de Microsoft Project (Id, EDT, Nombre de tarea, Duración, Comienzo, Fin, Predecesoras), en Excel o PDF. Chuzo arma el edificio, la ruta de frentes y la vigilancia.
      <a href="#" id="imp-plantilla">Descargar plantilla estándar (Excel)</a></p>
    <label class="campo">Nombre del proyecto</label><input id="imp-nombre" placeholder="Ej.: Edificio Central" maxlength="80">
    <label class="campo">Fecha de inicio de la obra</label><input id="imp-inicio" type="date" value="${hoy}">
    <label class="campo">Carta Gantt (.xlsx o .pdf)</label><input id="imp-archivo" type="file" accept=".xlsx,.pdf">
    <label class="campo">Plan de abastecimiento (opcional, .xlsx o .pdf)</label><input id="imp-plan" type="file" accept=".xlsx,.pdf">
    <p class="chico">Materiales, entregas y stock. Chuzo los cruza con la carta Gantt y avisa antes de que se acaben. También lo puedes subir después en «📦 Abastecimiento». <a href="#" id="imp-plantilla-ab">Descargar plantilla</a></p>
    <label class="campo" style="font-weight:400"><input type="checkbox" id="imp-sim" style="width:auto"> Solo para pruebas: simular avance hasta el día
      <input id="imp-dia" type="number" min="2" max="150" value="20" style="width:90px;display:inline-block;padding:6px"></label>
    <button class="btn primario ancho" id="imp-enviar" style="margin-top:12px">Crear proyecto</button>
    <div id="imp-aviso"></div></div>`;
}
function conectarImportar() {
  $("#imp-plantilla").onclick = async ev => {
    ev.preventDefault();
    const r = await fetch("/api/plantilla-gantt"), a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob()); a.download = "plantilla_carta_gantt.xlsx"; a.click();
  };
  $("#imp-plantilla-ab").onclick = async ev => {
    ev.preventDefault();
    const r = await fetch("/api/plantilla-abastecimiento"), a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob()); a.download = "plantilla_plan_abastecimiento.xlsx"; a.click();
  };
  $("#imp-enviar").onclick = async () => {
    const f = $("#imp-archivo").files[0], nombre = $("#imp-nombre").value.trim(), box = $("#imp-aviso");
    if (!nombre || !f) { box.innerHTML = `<div class="aviso amarillo">Escribe un nombre y elige el Excel.</div>`; return; }
    const dia = $("#imp-sim").checked ? parseInt($("#imp-dia").value, 10) || 1 : 1;
    $("#imp-enviar").disabled = true; box.innerHTML = `<p class="suave">Creando proyecto…</p>`;
    try {
      const r = await fetch(`/api/proyectos/importar?nombre=${encodeURIComponent(nombre)}&inicio=${$("#imp-inicio").value}&dia=${dia}`,
        { method: "POST", headers: { Authorization: "Bearer " + TOKEN }, body: await f.arrayBuffer() });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || "No se pudo crear el proyecto");
      const plan = $("#imp-plan").files[0];
      if (plan) {
        const r2 = await fetch(`/api/proyectos/${encodeURIComponent(d.id)}/abastecimiento/importar`,
          { method: "POST", headers: { Authorization: "Bearer " + TOKEN }, body: await plan.arrayBuffer() });
        const d2 = await r2.json().catch(() => ({}));
        if (!r2.ok) d.avisos.push("El proyecto se creó, pero el plan de abastecimiento no se pudo leer: " + (d2.detail || "revisa el archivo") + ". Puedes subirlo en «📦 Abastecimiento».");
        else (d2.avisos || []).forEach(a => d.avisos.push("Abastecimiento: " + a));
      }
      if (d.avisos.length) { box.innerHTML = d.avisos.map(a => `<div class="aviso amarillo">⚠ ${esc(a)}</div>`).join("") + `<a class="btn oscuro" href="#/p/${esc(d.id)}">Abrir el proyecto</a>`; }
      else location.hash = "#/p/" + d.id;
    } catch (e) { box.innerHTML = `<div class="aviso rojo">${esc(e.message)}</div>`; }
    $("#imp-enviar").disabled = false;
  };
}

function vistaPerfil() {
  const u = YO.usuario;
  const filas = YO.proyectos.map(p => {
    const e = p.estado;
    return `<tr class="clic" data-p="${esc(p.id)}">
      <td><b>${esc(p.nombre)}</b><div class="chico">${esc(p.rol)}${p.frente ? " · " + esc(p.frente) : ""}</div></td>
      <td><span class="estado ${e.color}">${esc(e.texto)}</span>${p.alertas.length ? ` <span class="alerta-chip">${p.alertas.length} alerta${p.alertas.length > 1 ? "s" : ""}</span>` : ""}
        <div class="barra-avance" title="Avance real ${pct(e.avance)}; programa ${pct(e.avance_plan)}"><div class="${e.color}-bg" style="width:${e.avance * 100}%"></div><span class="plan" style="left:${e.avance_plan * 100}%"></span></div>
        <div class="chico">Avance ${pct(e.avance)} (plan ${pct(e.avance_plan)}) · entrega ${esc(e.fecha_entrega)}</div></td>
    </tr>`;
  }).join("");
  $("#app").innerHTML = barra() + `<main>
    <div class="tarjeta perfil">
      <div class="avatar">${esc(iniciales(u.nombre))}</div>
      <div><h1>${esc(u.nombre)} <span class="etiqueta-rol">${esc(u.rol_nombre)}</span></h1>
        <div class="datos">${esc(u.email)} · ${esc(u.telefono)}</div></div>
    </div>
    <div class="tarjeta">
      <h2>Tus proyectos</h2>
      ${YO.proyectos.length ? `<table class="lista"><tr><th>Nombre</th><th>Estado</th></tr>${filas}</table>
        <p class="chico">El color depende de la carta Gantt y del avance: azul al día, amarillo (alerta) hasta 7 días de atraso proyectado, rojo (retraso) con más. La rayita negra marca el avance que pedía el programa.</p>`
        : `<p class="suave">Aún no estás asignado a un proyecto.</p>`}
    </div>
    ${u.rol === "jefe" ? formularioImportar() : ""}
    <div class="tarjeta"><h2>WhatsApp de Chuzo</h2>
      <p class="suave">${u.rol === "obrero" ? "Escríbele a Chuzo para enviar una alerta a tu jefe de terreno." : "Chuzo te avisa por WhatsApp cuando hay alertas por revisar."}</p>
      <a class="btn oscuro" href="#/whatsapp">💬 Abrir WhatsApp de Chuzo (simulado)</a></div>
  </main>`;
  conectarBarra();
  if (u.rol === "jefe") conectarImportar();
  document.querySelectorAll("tr[data-p]").forEach(tr => tr.onclick = () => location.hash = "#/p/" + tr.dataset.p);
  // Chuzo en el perfil: burbuja si algún proyecto tiene alertas
  if (u.rol === "obrero") return ocultarChuzo();
  const conAlertas = YO.proyectos.filter(p => p.alertas.length);
  mostrarChuzo(conAlertas.reduce((a, p) => a + p.alertas.length, 0));
  CHAT.modo = "perfil";
  if (conAlertas.length) {
    burbuja(`Tienes <b>${conAlertas.reduce((a, p) => a + p.alertas.length, 0)} alerta(s)</b> por revisar en ${conAlertas.map(p => esc(p.nombre)).join(", ")}.`,
      () => abrirChat());
  }
}

// ---------------------------------------------------------------- proyecto
async function cargarProyecto(pid) { P = await api("GET", "/api/proyectos/" + pid); return P; }

function fechaDia(d) {
  const b = new Date(P.fecha_inicio + "T12:00:00"); b.setDate(b.getDate() + d - 1);
  return String(b.getDate()).padStart(2, "0") + "-" + String(b.getMonth() + 1).padStart(2, "0");
}

async function vistaProyecto(pid) {
  $("#app").innerHTML = barra() + `<main><div class="cargando">Cargando proyecto…</div></main>`; conectarBarra();
  try { await cargarProyecto(pid); } catch (e) { $("#app main").innerHTML = `<div class="tarjeta"><h2>No se pudo abrir</h2><p>${esc(e.message)}</p><a href="#/perfil">Volver</a></div>`; return; }
  if (semanaVista === null || semanaVista.pid !== pid) semanaVista = { pid, n: P.semana_actual };
  pintarProyecto();
  if (P.rol !== "obrero") {
    mostrarChuzo(P.alertas.length);
    CHAT.modo = "proyecto";
    if (CHAT.pid !== pid) { CHAT.pid = pid; CHAT.mensajes = []; }
    if (P.alertas.length) burbuja(`Hola ${esc(YO.usuario.nombre.split(" ")[0])}, tienes <b>${P.alertas.length} ${P.rol === "jefe" ? "alerta(s)" : "mensaje(s) de obra"}</b> por revisar.`, () => abrirChat());
    if (sessionStorage.getItem("abrir_chat") === pid) { sessionStorage.removeItem("abrir_chat"); abrirChat(); }
  } else ocultarChuzo();
  // Se actualiza para todos los integrantes: consulta cambios cada 15 s
  sondeo = setInterval(async () => {
    if (document.hidden || $("#chat-input") === document.activeElement) return;
    try {
      const antes = JSON.stringify([P.dia_actual, P.alertas?.length, P.estado.fin_obra, P.imprevistos.length]);
      await cargarProyecto(pid);
      if (antes !== JSON.stringify([P.dia_actual, P.alertas?.length, P.estado.fin_obra, P.imprevistos.length])) {
        pintarProyecto(); if (P.rol !== "obrero") actualizarContador(P.alertas.length);
      }
    } catch (e) { /* sin conexión */ }
  }, 15000);
}

function pintarProyecto() {
  const e = P.estado;
  const esJefe = P.rol === "jefe", esCap = P.rol === "capataz";
  $("#app").innerHTML = barra() + `<main>
    <div class="migas"><a href="#/perfil">← Tus proyectos</a></div>
    <div class="cabecera"><h1>${esc(P.nombre)}</h1><span class="estado ${e.color}">${esc(e.texto)}</span>
      <span class="chico">Hoy ${esc(P.fecha_actual)} · ${esc(P.rol_nombre)}${P.mi_frente ? " · " + esc(P.frentes.find(f => f.id === P.mi_frente)?.nombre || "") : ""}</span></div>
    <div class="kpis">
      <div class="kpi"><span>Avance real / programa</span><b>${pct(e.avance)} / ${pct(e.avance_plan)}</b></div>
      <div class="kpi"><span>Entrega proyectada</span><b style="color:var(--${e.desviacion > 0 ? "rojo" : "verde"})">${esc(e.fecha_entrega)}</b></div>
      <div class="kpi"><span>Programa base</span><b>${esc(e.fecha_base)}</b></div>
      <div class="kpi"><span>Desviación</span><b>${desvTxt(e.desviacion)}</b></div>
    </div>
    ${esJefe ? `<div class="acciones-proyecto">
      <button class="btn primario" id="btn-revisar">🔎 Revisar estado del proyecto</button>
      <a class="btn oscuro" href="#/p/${esc(P.id)}/reporte">📄 Generar reporte de Chuzo</a>
      <a class="btn claro" href="#/whatsapp">💬 WhatsApp</a>
      <button class="btn claro" id="btn-clima" title="Clima de la planificación y estado de las alertas por WhatsApp">🌦️ Clima y avisos</button><button class="btn claro" id="btn-abast" title="Plan de abastecimiento cruzado con la carta Gantt: cuándo se acaba cada material">📦 Abastecimiento</button></div>` : ""}
    ${!esJefe ? `<div class="acciones-proyecto"><a class="btn claro" href="#/whatsapp">💬 WhatsApp de Chuzo</a>${P.rol === "capataz" ? `<button class="btn claro" id="btn-clima" title="Clima de la planificación y estado de las alertas por WhatsApp">🌦️ Clima y avisos</button><button class="btn claro" id="btn-abast" title="Plan de abastecimiento cruzado con la carta Gantt: cuándo se acaba cada material">📦 Abastecimiento</button>` : ""}</div>` : ""}
    ${P.rol !== "obrero" ? vigilanciaHTML() : ""}
    <div class="columnas">
      <div>
        <div class="tarjeta">${tarjetaGantt()}</div>
        ${P.imprevistos.length ? `<div class="tarjeta"><h2>Imprevistos vigentes</h2>${P.imprevistos.map(i => `<div class="aviso amarillo">⚠ <b>${esc(i.frente_nombre)}</b>: ${esc(P.tipos_imprevisto[i.tipo] || i.tipo)}, detenido hasta el ${esc(i.hasta_fecha)}${i.texto ? ` — «${esc(i.texto)}»` : ""}${i.verificado_por ? ` <span class="chico">(verificado por ${esc(i.verificado_por)})</span>` : ""}</div>`).join("")}</div>` : ""}
      </div>
      <div class="lateral ${esCap ? "primero" : ""}">
        ${esCap ? `<div class="tarjeta" id="mi-frente"></div>` : ""}
        ${esJefe ? panelJefe() : ""}
        ${P.rol === "obrero" ? `<div class="tarjeta"><h2>Tu acceso</h2><p class="suave">Puedes ver el tablero y sus actualizaciones. Para avisar un problema en terreno, escríbele a Chuzo por WhatsApp: él se lo hace llegar a tu jefe de terreno.</p><a class="btn oscuro ancho" href="#/whatsapp">💬 Escribir a Chuzo</a></div>` : ""}
      </div>
    </div>
  </main>`;
  conectarBarra();
  conectarGantt();
  if (esCap) pintarMiFrente();
  if (esJefe) conectarJefe();
}

// ---------------------------------------------------------------- Gantt vertical semanal (basada en hitos)
function ganttCalendario() {
  const n = semanaVista.n, d0 = (n - 1) * 7 + 1;
  const maxSemana = Math.ceil(P.cronograma.fin_obra / 7);
  const frentes = P.frentes;
  let filas = "";
  for (let i = 0; i < 7; i++) {
    const d = d0 + i;
    filas += `<tr class="${d === P.dia_actual ? "hoy" : ""}"><td class="dia">${DIAS[i]} <span style="white-space:nowrap">${fechaDia(d)}</span><small>día ${d}${d === P.dia_actual ? " · hoy" : ""}</small></td>`;
    for (const [fi, f] of frentes.entries()) {
      const col = ED_COLORES[fi % ED_COLORES.length];
      const c = P.cronograma.dias[f.id][String(d)];
      if (!c) { filas += `<td></td>`; continue; }
      const corto = s => s.replace(/^(piso|tramo|casa|nivel|torre|planta|sector|etapa)\s*(\d+)$/i, (_, w, k) => w[0].toUpperCase() + k);
      const etiqueta = { real: corto(c.sector), proy: corto(c.sector), espera: "Espera " + corto(c.sector),
        detenido: "Detenido", parado: "Parado" }[c.tipo];
      const estilo = c.tipo === "proy" ? ` style="background:${col}26;border-color:${col}88;color:${col};font-weight:700"` : c.tipo === "real" ? ` style="border-color:${col}"` : "";
      filas += `<td class="${c.tipo}"${estilo} title="${esc(f.nombre)} · ${esc(c.sector)} · ${c.tipo}${c.hito ? " · sector terminado" : ""}">${esc(etiqueta)}${c.hito ? `<span class="hito" title="Sector terminado">◆</span>` : ""}</td>`;
    }
    filas += "</tr>";
  }
  return `<div class="semana-nav">
      <button id="sem-ant" ${n <= 1 ? "disabled" : ""} aria-label="Semana anterior">‹</button>
      <div class="titulo">Semana ${n}<small>${fechaDia(d0)} al ${fechaDia(d0 + 6)}${n === P.semana_actual ? " · semana actual" : ""}</small></div>
      <button id="sem-sig" ${n >= maxSemana ? "disabled" : ""} aria-label="Semana siguiente">›</button>
    </div>
    <div class="gantt-wrap"><table class="gantt" style="min-width:${70 + frentes.length * 96}px">
      <tr><th class="dia"></th>${frentes.map((f, fi) => `<th style="border-bottom:4px solid ${ED_COLORES[fi % ED_COLORES.length]}" title="${esc(f.nombre)}${f.capataz && f.capataz !== "Sin capataz" ? " · " + esc(f.capataz) : ""}"><b>${esc(f.nombre)}</b>${f.capataz && f.capataz !== "Sin capataz" ? `<span class="cap">${esc(f.capataz)}</span>` : ""}</th>`).join("")}</tr>
      ${filas}
    </table></div>
    <div class="leyenda"><span style="--c:var(--verde-c)">Realizado</span><span style="--c:var(--azul-c)">Programado (el color de cada frente)</span>
      <span style="--c:var(--rojo-c)">Espera prevista</span><span style="--c:var(--amarillo-c)">Detenido por imprevisto</span>
      <span style="--c:var(--gris-c)">Parado</span><span style="--c:var(--amarillo)">◆ Sector terminado</span></div>`;
}
function ganttBarras() {
  const n = semanaVista.n, d0 = (n - 1) * 7 + 1;
  const maxSemana = Math.ceil(P.cronograma.fin_obra / 7);
  const corto = s => s.replace(/^(piso|tramo|casa|nivel|torre|planta|sector|etapa)\s*(\d+)$/i, (_, w, k) => w[0].toUpperCase() + k);
  const ROT = { real: "Realizado", proy: "Programado", espera: "Espera prevista", detenido: "Detenido por imprevisto", parado: "Parado" };
  const cap = f => f.capataz && f.capataz !== "Sin capataz" ? f.capataz : "";
  let id = 0, filas = "";
  for (const f of P.frentes) {
    // tramos continuos de la semana: mismo sector y mismo estado
    const seg = [];
    for (let i = 0; i < 7; i++) {
      const c = P.cronograma.dias[f.id][String(d0 + i)];
      if (!c) continue;
      const u = seg[seg.length - 1];
      if (u && u.fin === i - 1 && u.sector === c.sector && u.tipo === c.tipo) { u.fin = i; u.hito = u.hito || !!c.hito; }
      else seg.push({ sector: c.sector, tipo: c.tipo, ini: i, fin: i, hito: !!c.hito });
    }
    if (!seg.length) continue;
    const i0 = seg[0].ini, i1 = seg[seg.length - 1].fin;
    const celdasFondo = (desde, hasta) => { let h = ""; for (let i = desde; i < hasta; i++) h += `<td class="${(i >= 5 ? "fin " : "") + (d0 + i === P.dia_actual ? "hoyc" : "")}"></td>`; return h; };
    const resumen = `<tr class="g-res"><td class="g-id">${++id}</td><td class="g-nom" title="${esc(f.nombre)}"><b>${esc(f.nombre)}</b>${cap(f) ? `<small>${esc(cap(f))}</small>` : ""}</td>
      <td class="g-num">${i1 - i0 + 1} d</td><td class="g-num">${fechaDia(d0 + i0)}</td><td class="g-num">${fechaDia(d0 + i1)}</td>
      ${celdasFondo(0, i0)}<td colspan="${i1 - i0 + 1}" class="g-cel"><div class="barra-res"></div></td>${celdasFondo(i1 + 1, 7)}</tr>`;
    let hijos = "";
    for (const g of seg) {
      const tip = `${f.nombre} · ${g.sector} · ${ROT[g.tipo]}${g.hito ? " · sector terminado" : ""} (${fechaDia(d0 + g.ini)} al ${fechaDia(d0 + g.fin)})`;
      const lbl = g.tipo === "espera" ? "Espera " + corto(g.sector) : g.tipo === "detenido" ? "Detenido" : g.tipo === "parado" ? "Parado" : g.sector;
      hijos += `<tr class="g-tar"><td class="g-id">${++id}</td><td class="g-nom sub" title="${esc(tip)}">${esc(lbl)}</td>
        <td class="g-num">${g.fin - g.ini + 1} d</td><td class="g-num">${fechaDia(d0 + g.ini)}</td><td class="g-num">${fechaDia(d0 + g.fin)}</td>
        ${celdasFondo(0, g.ini)}<td colspan="${g.fin - g.ini + 1}" class="g-cel" title="${esc(tip)}"><div class="gbarra ${g.tipo}"><span>${esc(corto(g.sector))}</span></div>${g.hito ? `<span class="hito-g" title="Sector terminado">◆</span>` : ""}</td>${celdasFondo(g.fin + 1, 7)}</tr>`;
    }
    filas += resumen + hijos;
  }
  if (!filas) filas = `<tr><td colspan="12" class="suave" style="padding:18px;text-align:center">Sin tareas programadas esta semana.</td></tr>`;
  let cab = "";
  for (let i = 0; i < 7; i++) cab += `<th class="g-dia ${i >= 5 ? "fin" : ""} ${d0 + i === P.dia_actual ? "hoy" : ""}"><span>${DIAS[i].slice(0, 3)}</span><b>${fechaDia(d0 + i).slice(0, 2)}</b></th>`;
  return `<div class="semana-nav">
      <button id="sem-ant" ${n <= 1 ? "disabled" : ""} aria-label="Semana anterior">‹</button>
      <div class="titulo">Semana ${n}<small>${fechaDia(d0)} al ${fechaDia(d0 + 6)}${n === P.semana_actual ? " · semana actual" : ""}</small></div>
      <button id="sem-sig" ${n >= maxSemana ? "disabled" : ""} aria-label="Semana siguiente">›</button>
    </div>
    <div class="gantt-wrap"><table class="gantt2">
      <tr><th class="g-id">Id</th><th class="g-nom">Nombre de tarea</th><th class="g-num">Dur.</th><th class="g-num">Inicio</th><th class="g-num">Fin</th>${cab}</tr>
      ${filas}
    </table></div>
    <div class="leyenda"><span style="--c:var(--verde-c)">Realizado</span><span style="--c:var(--azul-c)">Programado</span>
      <span style="--c:var(--rojo-c)">Espera prevista</span><span style="--c:var(--amarillo-c)">Detenido por imprevisto</span>
      <span style="--c:var(--gris-c)">Parado</span><span style="--c:var(--amarillo)">◆ Sector terminado</span><span style="--c:#00275E">▬ Resumen del frente</span></div>`;
}

function gantt() {
  const sel = `<div class="sel-estilo"><button data-estilo="calendario" class="${estiloSemana === "calendario" ? "act" : ""}">📅 Calendario</button><button data-estilo="barras" class="${estiloSemana === "barras" ? "act" : ""}">📊 Barras</button></div>`;
  return sel + (estiloSemana === "barras" ? ganttBarras() : ganttCalendario());
}

// Pestañas del tablero: vista de edificio (Big Room) y Gantt semanal
let vistaGantt = localStorage.getItem("faenapp_vista") || "edificio";
function tarjetaGantt() {
  if (vistaGantt === "edificio" && !P.edificio) vistaGantt = "semana";
  return `<div class="pestanas"><button data-vista="edificio" class="${vistaGantt === "edificio" ? "act" : ""}">🏢 Edificio</button>
    <button data-vista="semana" class="${vistaGantt === "semana" ? "act" : ""}">📅 Semana</button></div>`
    + (vistaGantt === "edificio" ? edificioHTML() : gantt());
}
function conectarGantt() {
  document.querySelectorAll(".pestanas button").forEach(b => b.onclick = () => { vistaGantt = b.dataset.vista; localStorage.setItem("faenapp_vista", vistaGantt); pintarProyecto(); });
  if (vistaGantt === "edificio") conectarEdificio();
  const a = $("#sem-ant"), s = $("#sem-sig");
  document.querySelectorAll(".sel-estilo button").forEach(b => b.onclick = () => { estiloSemana = b.dataset.estilo; pintarProyecto(); });
  if (a) a.onclick = () => { semanaVista.n--; pintarProyecto(); };
  if (s) s.onclick = () => { semanaVista.n++; pintarProyecto(); };
}

// ---------------------------------------------------------------- Jefe de Terreno: mi frente hoy
function pintarMiFrente() {
  const box = $("#mi-frente");
  const f = P.frentes.find(x => x.id === P.mi_frente);
  const fila = P.tablero.filas.find(x => x.id === P.mi_frente);
  const sector = fila.sector_actual;
  if (!sector) { box.innerHTML = `<h2>${esc(f.nombre)}</h2><div class="aviso verde">Tu frente terminó todos los sectores. 🎉</div>`; return; }
  const celda = fila.celdas.find(c => c.sector === sector);
  const hechas = new Set((P.tablero.hechas?.[f.id]?.[sector]) || []);
  const bloqueado = celda.avance === 0 && celda.inicio_proy > P.dia_actual;
  box.innerHTML = `<h2>Mi frente hoy · ${esc(f.nombre)}</h2>
    <div class="suave">${esc(sector)} · avance ${pct(celda.avance)}</div>
    <div class="barra-avance"><div class="verde-bg" style="width:${celda.avance * 100}%"></div></div>
    ${bloqueado ? `<div class="aviso amarillo">${esc(sector)} aún no está liberado. Se espera para el ${fechaDia(celda.inicio_proy)}.</div>` : ""}
    ${f.registro_hoy ? `<div class="aviso verde">Día cerrado. ¡Gracias!</div><button class="btn peligro ancho" id="btn-corregir">Corregir el registro de hoy</button>`
      : `<p style="margin:12px 0 8px"><b>Marca las tareas terminadas hoy:</b></p>
      ${f.tareas.map(t => hechas.has(t.id) ? `<label class="check hecha"><input type="checkbox" checked disabled> ${esc(t.nombre)} <span class="peso">ya hecha</span></label>`
        : `<label class="check"><input type="checkbox" class="tarea" value="${esc(t.id)}" ${bloqueado ? "disabled" : ""}> ${esc(t.nombre)} <span class="peso">${t.peso}%</span></label>`).join("")}
      <div class="imprev"><label class="sw"><input type="checkbox" id="hay-imp"> Hubo un imprevisto que detiene al frente</label>
        <div id="campos-imp" hidden>
          <label class="campo">Tipo</label><select id="imp-tipo">${Object.entries(P.tipos_imprevisto).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select>
          <label class="campo">Días detenido</label><input type="number" id="imp-dias" min="1" max="30" value="2" inputmode="numeric">
          <label class="campo">Qué pasó</label><textarea id="imp-texto" rows="2"></textarea>
        </div></div>
      <button class="btn verde ancho" id="btn-cerrar">Cerrar el día</button>`}`;
  if (f.registro_hoy) $("#btn-corregir").onclick = () => accion(api("DELETE", `/api/proyectos/${P.id}/registro`), "Registro anulado: vuelve a marcar las tareas.");
  else {
    $("#hay-imp").onchange = ev => $("#campos-imp").hidden = !ev.target.checked;
    $("#btn-cerrar").onclick = () => {
      const cuerpo = { tareas: [...box.querySelectorAll("input.tarea:checked")].map(i => i.value), nota: "" };
      if ($("#hay-imp").checked) cuerpo.imprevisto = { tipo: $("#imp-tipo").value, dias: parseInt($("#imp-dias").value || "1", 10), texto: $("#imp-texto").value };
      accion(api("POST", `/api/proyectos/${P.id}/registro`, cuerpo), "Día cerrado. ¡Gracias!");
    };
  }
}

async function accion(promesa, msj) {
  try {
    const antes = P.alertas ? P.alertas.length : 0;
    P = await promesa; pintarProyecto();
    if (P.rol !== "obrero") actualizarContador(P.alertas.length);
    if (P.alertas && P.alertas.length > antes) { toast("⚠️ Chuzo levantó una alerta"); burbuja(`Tienes <b>${P.alertas.length} alerta(s)</b> por revisar.`, () => abrirChat()); }
    else toast(msj);
  } catch (e) { toast("No se pudo: " + e.message); }
}

// ---------------------------------------------------------------- Jefe: equipo, bitácora, demo
function panelJefe() {
  const opcionesFrente = P.frentes.map(f => `<option value="${f.id}">${esc(f.nombre)}</option>`).join("");
  return `<div class="tarjeta"><h2>Equipo</h2>
      <ul class="lista-simple">${P.equipo.map(m => `<li><b>${esc(m.nombre)}</b> · ${esc(m.rol)}${m.frente !== "—" ? " · " + esc(m.frente) : ""}<div class="chico">${esc(m.telefono)}</div></li>`).join("")}</ul>
      <details style="margin-top:10px"><summary><b>✉️ Invitar jefe de terreno u obrero</b></summary>
        <form id="f-inv">
          <label class="campo">Nombre</label><input id="i-nombre" required>
          <label class="campo">Correo</label><input id="i-email" type="email" required>
          <label class="campo">Teléfono (WhatsApp)</label><input id="i-tel" placeholder="+569…">
          <div class="form-fila"><div><label class="campo">Perfil</label><select id="i-rol"><option value="obrero">Obrero</option><option value="capataz">Jefe de Terreno</option></select></div>
          <div><label class="campo">Frente</label><select id="i-frente">${opcionesFrente}</select></div></div>
          <button class="btn primario ancho" style="margin-top:12px">Enviar invitación</button>
        </form><div id="i-res"></div></details>
    </div>
    <details class="tarjeta"><summary>Bitácora</summary>
      <div style="margin-top:10px">${P.bitacora.map(b => `<div class="evento ${esc(b.tipo)}"><small>${fechaDia(b.dia)} · ${esc(b.autor)}</small>${esc(b.texto)}</div>`).join("")}</div></details>
    <div class="tarjeta"><h2>Chuzo</h2>
      <p class="chico">${P.agente_activo ? "Activo: revisa la obra cada vez que un jefe de terreno cierra el día." : "En pausa: no levantará alertas nuevas."}</p>
      <button class="btn claro ancho" id="btn-agente">${P.agente_activo ? "Pausar a Chuzo" : "Activar a Chuzo"}</button>
      ${YO.demo ? `<h3>Demo</h3><button class="btn claro ancho" id="btn-dia">Pasar al día siguiente ›</button>
      <button class="btn claro ancho" id="btn-reset" style="margin-top:8px">Reiniciar demo</button>` : ""}
      <h3>Zona delicada</h3>
      <button class="btn peligro ancho" id="btn-eliminar">🗑️ Eliminar proyecto</button>
    </div>`;
}
function conectarJefe() {
  $("#btn-eliminar").onclick = () => {
    document.querySelector(".velo")?.remove();
    const velo = document.createElement("div"); velo.className = "velo";
    velo.innerHTML = `<div class="ventana"><h2>🗑️ Eliminar «${esc(P.nombre)}»</h2>
      <p>El proyecto desaparece para todo el equipo (jefe, jefes de terreno y obreros). Queda una copia en la carpeta <code>datos/papelera</code> por si hay que recuperarlo.</p>
      <label class="campo">Escribe el nombre del proyecto para confirmar</label><input id="del-nombre" autocomplete="off" placeholder="${esc(P.nombre)}">
      <div class="acciones-proyecto" style="margin-top:14px"><button class="btn peligro" id="del-ok" disabled>Eliminar</button><button class="btn claro" id="del-no">Cancelar</button></div>
      <div id="del-aviso"></div></div>`;
    document.body.appendChild(velo);
    velo.onclick = ev => { if (ev.target === velo) velo.remove(); };
    $("#del-no").onclick = () => velo.remove();
    $("#del-nombre").oninput = ev => { $("#del-ok").disabled = ev.target.value.trim().toLowerCase() !== P.nombre.trim().toLowerCase(); };
    $("#del-ok").onclick = async () => {
      $("#del-ok").disabled = true;
      try { await api("DELETE", `/api/proyectos/${P.id}`); velo.remove(); toast("Proyecto eliminado"); location.hash = "#/perfil"; }
      catch (e) { $("#del-aviso").innerHTML = `<div class="aviso rojo">${esc(e.message)}</div>`; $("#del-ok").disabled = false; }
    };
  };
  $("#btn-revisar").onclick = async () => {
    try {
      const r = await api("POST", `/api/proyectos/${P.id}/revisar`); P = r; pintarProyecto(); actualizarContador(P.alertas.length);
      abrirChat(r.nueva_propuesta ? "Revisé el proyecto y encontré algo nuevo." : "Revisé el proyecto.");
    } catch (e) { toast(e.message); }
  };
  $("#btn-agente").onclick = () => accion(api("POST", `/api/proyectos/${P.id}/agente`, { activo: !P.agente_activo }), P.agente_activo ? "Chuzo en pausa" : "Chuzo activo");
  const bd = $("#btn-dia"); if (bd) bd.onclick = () => accion(api("POST", `/api/proyectos/${P.id}/siguiente-dia`), "Nuevo día de obra");
  const br = $("#btn-reset"); if (br) br.onclick = async () => {
    if (!confirm("¿Reiniciar toda la demo? Se borran los cambios.")) return;
    const r = await api("POST", "/api/demo/reiniciar"); TOKEN = r.token; localStorage.setItem("faenapp_token", TOKEN);
    CHAT.mensajes = []; CHAT.pid = null; toast("Demo reiniciada"); router();
  };
  $("#i-rol").onchange = () => {};
  $("#f-inv").onsubmit = async ev => {
    ev.preventDefault();
    try {
      const r = await api("POST", `/api/proyectos/${P.id}/invitaciones`, { nombre: $("#i-nombre").value, email: $("#i-email").value,
        telefono: $("#i-tel").value, rol: $("#i-rol").value, frente: $("#i-frente").value });
      $("#i-res").innerHTML = `<div class="aviso verde">Invitación creada. Correo <b>simulado</b>: comparte este enlace:<br><a href="${esc(r.link)}">${esc(r.link)}</a></div>`;
      ev.target.reset();
    } catch (e) { $("#i-res").innerHTML = `<div class="error">${esc(e.message)}</div>`; }
  };
}

// ---------------------------------------------------------------- Chuzo: burbuja y chat
const CHAT = { modo: "perfil", pid: null, mensajes: [], paso: null };

function mostrarChuzo(n) { $("#chuzo").hidden = false; actualizarContador(n); }
function ocultarChuzo() { $("#chuzo").hidden = true; $("#chat").hidden = true; $("#chuzo-burbuja").hidden = true; }
function actualizarContador(n) { const c = $("#chuzo-contador"); c.hidden = !n; c.textContent = n; }
function burbuja(html, alClic) {
  const b = $("#chuzo-burbuja"); if (!$("#chat").hidden) return;
  b.innerHTML = html; b.hidden = false; b.onclick = () => { b.hidden = true; alClic && alClic(); };
  clearTimeout(burbuja.t); burbuja.t = setTimeout(() => b.hidden = true, 12000);
}
$("#chuzo-boton").onclick = () => $("#chat").hidden ? abrirChat() : cerrarChat();
$("#chat-cerrar").onclick = () => cerrarChat();
function cerrarChat() { $("#chat").hidden = true; }

function decir(texto, extra = "") {
  const div = document.createElement("div"); div.className = "msg chuzo";
  div.innerHTML = esc(texto) + extra; $("#chat-cuerpo").appendChild(div); bajar(); return div;
}
function yoDigo(texto) { const d = document.createElement("div"); d.className = "msg yo"; d.textContent = texto; $("#chat-cuerpo").appendChild(d); bajar(); }
function sistema(texto) { const d = document.createElement("div"); d.className = "msg sistema"; d.textContent = texto; $("#chat-cuerpo").appendChild(d); bajar(); }
function opciones(lista, fila = false) {
  const div = document.createElement("div"); div.className = "opciones-chat" + (fila ? " fila" : "");
  lista.forEach(o => {
    const b = document.createElement("button"); b.innerHTML = o.html || esc(o.texto); if (o.rec) b.className = "rec";
    b.onclick = () => { div.querySelectorAll("button").forEach(x => x.disabled = true); yoDigo(o.eco || o.texto); o.fn(); };
    div.appendChild(b);
  });
  $("#chat-cuerpo").appendChild(div); bajar();
}
function bajar() { const c = $("#chat-cuerpo"); c.scrollTop = c.scrollHeight; }
function pensando() { const d = document.createElement("div"); d.className = "escribiendo"; d.textContent = "Chuzo está escribiendo…"; $("#chat-cuerpo").appendChild(d); bajar(); return d; }

function abrirChat(intro) {
  $("#chuzo-burbuja").hidden = true; $("#chat").hidden = false;
  $("#chat-cuerpo").innerHTML = ""; CHAT.paso = null;
  if (CHAT.modo === "perfil") return chatPerfil();
  $("#chat-sub").textContent = P.nombre;
  if (intro) decir(intro);
  saludo();
  setTimeout(() => $("#chat-input").focus(), 50);
}

function chatPerfil() {
  $("#chat-sub").textContent = "Tus proyectos";
  const con = YO.proyectos.filter(p => p.alertas.length);
  if (!con.length) { decir(`Hola ${YO.usuario.nombre.split(" ")[0]} 👷. No tienes alertas pendientes. Entra a un proyecto para ver su resumen de la semana.`); return; }
  decir(`Hola ${YO.usuario.nombre.split(" ")[0]} 👷. Tienes alertas en:\n` + con.map((p, i) => `${i + 1}. ${p.nombre} (${p.alertas.length})`).join("\n") + "\nEscribe el número o elige el proyecto.");
  CHAT.paso = { tipo: "elegir_proyecto", lista: con };
  opciones(con.map((p, i) => ({ texto: `${i + 1}. ${p.nombre}`, fn: () => irAProyectoConChat(p.id) })));
}
function irAProyectoConChat(pid) { sessionStorage.setItem("abrir_chat", pid); cerrarChat(); location.hash = "#/p/" + pid; }

function saludo() {
  decir(P.resumen.join("\n"));
  listarAlertas();
}

function listarAlertas() {
  const al = P.alertas;
  if (!al.length) {
    decir(P.rol === "jefe" ? "No tienes alertas pendientes. Pregúntame lo que necesites o usa «Revisar estado del proyecto»."
      : "No tienes mensajes de obra por revisar. Te aviso aquí y por WhatsApp cuando llegue uno.");
    CHAT.paso = null; return;
  }
  const titulo = P.rol === "jefe" ? "Tienes estas alertas levantadas por los capataces:" : "Tienes mensajes de los trabajadores por revisar:";
  decir(titulo + "\n" + al.map((a, i) => `${i + 1}. ${a.tipo === "prevencion" ? (EJE[a.eje]?.[0] || "⚠️") + " " : ""}${a.titulo}`).join("\n") + (al.length > 1 ? "\nEscribe el número de la alerta a revisar." : ""));
  CHAT.paso = { tipo: "elegir_alerta" };
  opciones(al.map((a, i) => ({ texto: String(i + 1), eco: String(i + 1), fn: () => verAlerta(i) })), true);
}

function verAlerta(i) {
  const a = P.alertas[i];
  if (!a) return decir("No encuentro esa alerta. Escribe un número de la lista.");
  if (a.tipo === "propuesta") return verPropuesta(a);
  if (a.tipo === "prevencion") return verPrevencion(a);
  return verMensaje(a);
}

// --- Administrador de Obra: alerta → alternativas → confirmación → cambios en la Gantt
function verPropuesta(a) {
  const pr = P.propuestas.find(x => x.id === a.id);
  const c = pr.choque;
  decir(`Alerta: ${a.titulo} (desde el ${fechaDia(c.desde)}).`,
    a.motivo ? `<span class="cita">Motivo${a.verificado_por ? `, verificado por ${esc(a.verificado_por)}` : ""}:<br>${esc(a.motivo)}</span>` : "");
  if (pr.consejos?.length) decir("Antes de decidir te aconsejo:\n" + pr.consejos.slice(0, 3).map(t => "• " + t).join("\n"));
  decir("Estas son las alternativas. Elige una:");
  const alts = pr.alternativas.map(al => {
    const ev = al.evaluacion;
    return { html: `${al.id === pr.recomendada ? '<span class="tag">Recomendada</span><br>' : ""}<b>${esc(al.nombre)}</b>
      <small>Entrega ${esc(ev.fecha_entrega)} (${desvTxt(ev.desviacion)}) · costo extra ${clp(ev.costo_extra)} · total ${clp(ev.costo_total)}</small>`,
      eco: al.nombre, rec: al.id === pr.recomendada, fn: () => confirmarAlternativa(pr, al) };
  });
  alts.push({ html: "✍️ <b>Otra alternativa</b><small>Escribe tu propia idea</small>", eco: "Otra alternativa", fn: () => pedirPropia(pr) });
  alts.push({ html: "📄 Ver reporte completo", eco: "Ver reporte", fn: () => { location.hash = `#/p/${P.id}/reporte`; cerrarChat(); } });
  opciones(alts);
}

function confirmarAlternativa(pr, al) {
  const avisos = (pr.mensajes[al.id] || []).map(m => m.para).join(", ");
  decir(`Vas a aplicar «${al.nombre}»: ${al.accion}\nEntrega ${al.evaluacion.fecha_entrega}, costo extra ${clp(al.evaluacion.costo_extra)}.` +
    (al.supuestos?.length ? "\nSupuesto: " + al.supuestos[0] : "") + (avisos ? `\nAvisaré por WhatsApp a: ${avisos}.` : "") + "\n¿Estás de acuerdo con estos cambios?");
  opciones([
    { texto: "✅ Sí, aplicar", eco: "OK", fn: () => ejecutar(pr, al.id, "") },
    { texto: "Volver a las alternativas", fn: () => verPropuesta(P.alertas.find(x => x.id === pr.id)) },
  ], true);
  CHAT.paso = { tipo: "confirmar", pr, alt: al.id };
}

function pedirPropia(pr) {
  decir("Escribe la alternativa que quieres aplicar. La registro y aviso a los jefes de terreno involucrados (no cambio la Gantt automáticamente).");
  CHAT.paso = { tipo: "propia", pr };
  $("#chat-input").placeholder = "Escribe tu alternativa…"; $("#chat-input").focus();
}

async function ejecutar(pr, alt, comentario) {
  const p = pensando();
  try {
    P = await api("POST", `/api/proyectos/${P.id}/propuestas/${pr.id}`, { alternativa: alt, comentario });
    p.remove();
    sistema(alt === "propia" ? "Alternativa registrada en la bitácora y avisada a los jefes de terreno." : "Cambios aplicados en la carta Gantt para todo el equipo. Avisos enviados por WhatsApp.");
    pintarProyecto(); actualizarContador(P.alertas.length);
    CHAT.paso = null;
    if (P.alertas.length) listarAlertas(); else decir("No quedan alertas pendientes. 👍");
  } catch (e) { p.remove(); decir("No pude aplicar el cambio: " + e.message); }
}

// --- Jefe de Terreno: mensaje de obrero → aceptar (tipo, días) o rechazar (motivo)
function verMensaje(a) {
  decir(`${a.titulo} · ${a.fecha}${a.audio ? " · audio transcrito 🎤" : ""}`, `<span class="cita">${esc(a.motivo)}</span>`);
  const sug = a.eje && a.eje !== "otro" && a.tipo_sugerido ? a : null;
  if (sug) decir(`Chuzo entendió: ${P.tipos_imprevisto[a.tipo_sugerido] || a.tipo_sugerido}${a.sector ? " en " + a.sector : ""}${a.dias_sugeridos ? ", unos " + a.dias_sugeridos + " día(s)" : ""}. Puedes aceptarlo así o ajustarlo.`);
  decir("¿Es correcto? Si lo aceptas, se lo envío al administrador de obra para cambiar la planificación.");
  opciones([
    ...(sug ? [{ texto: `⚡ Aceptar como «${P.tipos_imprevisto[a.tipo_sugerido] || a.tipo_sugerido}»${a.dias_sugeridos ? ", " + a.dias_sugeridos + " día(s)" : ""}`, fn: () => pedirComentario(a, a.tipo_sugerido, a.dias_sugeridos || 1) }] : []),
    { texto: "✅ Aceptar y alertar al jefe", fn: () => elegirTipo(a) },
    { texto: "❌ Rechazar", fn: () => { decir("Escribe el motivo del rechazo (se lo aviso al trabajador)."); CHAT.paso = { tipo: "rechazo", a }; $("#chat-input").focus(); } },
  ]);
}
function elegirTipo(a) {
  decir("¿Qué tipo de imprevisto es?");
  opciones(Object.entries(P.tipos_imprevisto).map(([k, v]) => ({ texto: v, fn: () => elegirDias(a, k) })), true);
}
function elegirDias(a, tipo) {
  decir("¿Cuántos días detendrá a tu frente?");
  opciones([1, 2, 3, 4, 5, 7, 10].map(n => ({ texto: String(n), fn: () => pedirComentario(a, tipo, n) })), true);
}
function pedirComentario(a, tipo, dias) {
  decir("¿Quieres agregar un comentario para el jefe? Escríbelo, o elige «Enviar sin comentario».");
  CHAT.paso = { tipo: "comentario", a, tip: tipo, dias };
  opciones([{ texto: "Enviar sin comentario", fn: () => enviarVerificacion(a, true, tipo, dias, "") }], true);
}
async function enviarVerificacion(a, aceptar, tipo, dias, motivo) {
  CHAT.paso = null;
  const p = pensando();
  try {
    const r = await api("POST", `/api/proyectos/${P.id}/mensajes/${a.id}/verificar`, { aceptar, tipo: tipo || "otro", dias: dias || 1, motivo });
    P = r; p.remove(); pintarProyecto(); actualizarContador(P.alertas.length);
    sistema(aceptar ? (r.propuesta_creada ? "Enviado al administrador de obra: Chuzo calculó alternativas y le avisó por WhatsApp." : "Enviado al administrador de obra.") : "Mensaje rechazado. Avisé al trabajador.");
    if (P.alertas.length) listarAlertas();
  } catch (e) { p.remove(); decir("No pude registrarlo: " + e.message); }
}

// --- Entrada de texto del chat
$("#chat-form").onsubmit = async ev => {
  ev.preventDefault();
  const inp = $("#chat-input"), t = inp.value.trim(); if (!t) return;
  inp.value = ""; inp.placeholder = "Escribe un número o una pregunta…";
  document.querySelectorAll(".opciones-chat button").forEach(b => b.disabled = true);
  yoDigo(t);
  const paso = CHAT.paso;
  if (CHAT.modo === "perfil") {
    const n = parseInt(t, 10);
    if (paso?.tipo === "elegir_proyecto" && paso.lista[n - 1]) return irAProyectoConChat(paso.lista[n - 1].id);
    return decir("Entra a un proyecto para conversar sobre él, o escribe el número de la lista.");
  }
  if (paso?.tipo === "propia") { CHAT.paso = null; decir(`¿Confirmas registrar esta alternativa?\n«${t}»`); return opciones([{ texto: "✅ Sí, registrar", eco: "OK", fn: () => ejecutar(paso.pr, "propia", t) }, { texto: "Cancelar", fn: () => listarAlertas() }], true); }
  if (paso?.tipo === "confirmar" && /^(ok|si|sí|dale|de acuerdo)$/i.test(t)) return ejecutar(paso.pr, paso.alt, "");
  if (paso?.tipo === "rechazo") return enviarVerificacion(paso.a, false, "", 0, t);
  if (paso?.tipo === "comentario") return enviarVerificacion(paso.a, true, paso.tip, paso.dias, t);
  if (/^\d+$/.test(t) && P.alertas.length) {
    const i = parseInt(t, 10) - 1;
    if (P.alertas[i]) return verAlerta(i);
    return decir(`Esa alerta no existe. Escribe un número entre 1 y ${P.alertas.length}.`);
  }
  const p = pensando();
  try { const r = await api("POST", `/api/proyectos/${P.id}/chuzo`, { texto: t }); p.remove(); decir(r.texto); }
  catch (e) { p.remove(); decir("No pude responder: " + e.message); }
};

// ---------------------------------------------------------------- reporte
async function vistaReporte(pid) {
  ocultarChuzo();
  $("#app").innerHTML = barra() + `<main><div class="cargando">Chuzo está preparando el reporte…</div></main>`; conectarBarra();
  let r;
  try { if (!P || P.id !== pid) await cargarProyecto(pid); r = await api("GET", `/api/proyectos/${pid}/reporte`); }
  catch (e) { $("#app main").innerHTML = `<div class="tarjeta"><h2>No se pudo generar</h2><p>${esc(e.message)}</p><a href="#/p/${esc(pid)}">Volver</a></div>`; return; }
  const pr = r.propuesta, e = r.estado, inf = pr?.informe || {};
  const alts = pr ? pr.alternativas.map(a => { const v = a.evaluacion; return `<tr class="${a.id === pr.recomendada ? "rec" : ""}"><td>${esc(a.nombre)}${a.id === pr.recomendada ? " ★" : ""}</td>
      <td>${esc(v.fecha_entrega)}</td><td class="n">${desvTxt(v.desviacion)}</td><td class="n">${v.horas_persona_espera.toLocaleString("es-CL")}</td>
      <td class="n">${clp(v.costo_extra)}</td><td class="n">${clp(v.costo_atraso)}</td><td class="n">${clp(v.costo_total)}</td></tr>`; }).join("") : "";
  $("#app").innerHTML = barra() + `<main class="reporte">
    <div class="acciones-proyecto no-imprimir">
      <a class="btn claro" href="#/p/${esc(pid)}">← Volver a proyecto</a>
      <form id="f-envio" style="display:flex;gap:8px;flex:1;min-width:260px"><input id="env-para" type="email" value="${esc(YO.usuario.email)}" aria-label="Correo">
        <button class="btn primario">✉️ Enviar a correo</button></form>
      <button class="btn claro" onclick="window.print()">🖨 Imprimir</button>
    </div>
    <div class="tarjeta">
      <div class="cabecera"><img src="/static/chuzo.png" alt="" width="48"><div><h1>Reporte de Chuzo</h1><div class="suave">${esc(r.proyecto)} · ${esc(r.fecha)} · semana ${r.semana}</div></div>
        <span class="estado ${e.color}" style="margin-left:auto">${esc(e.texto)}</span></div>
      <p class="chico">Documento de apoyo: las decisiones las toma el equipo de obra; no reemplaza instrucciones de seguridad.</p>
      <h2>Resumen</h2><ul class="lista-simple">${r.resumen.map(l => `<li>${esc(l.replace(/^• /, ""))}</li>`).join("")}</ul>
      <h2>Alertas</h2>${r.alertas.length ? `<ol>${r.alertas.map(a => `<li><b>${esc(a.titulo)}</b>${a.motivo ? `<div class="chico">${esc(a.motivo)}</div>` : ""}</li>`).join("")}</ol>` : `<p class="suave">Sin alertas pendientes.</p>`}
      ${pr?.consejos?.length ? `<h2>Consejos de Chuzo</h2><ol class="consejos">${pr.consejos.map(c => `<li>${esc(c)}</li>`).join("")}</ol>` : ""}
      ${pr ? `<h2>Situación analizada</h2><p>${esc(pr.explicacion.replace(/\*\*/g, ""))}</p>` : ""}
      <h2>Tareas de la semana</h2>${r.tareas.length ? `<div class="scroll"><table class="tabla"><tr><th>Fecha</th><th>Frente</th><th>Sector</th><th>Tareas terminadas</th></tr>
        ${r.tareas.map(t => `<tr><td>${esc(t.fecha.slice(0, 5))}</td><td>${esc(t.frente)}</td><td>${esc(t.sector)}</td><td>${esc(t.tareas.join(", "))}</td></tr>`).join("")}</table></div>` : `<p class="suave">Aún no hay tareas cerradas esta semana.</p>`}
      ${inf.capacidad ? `<h2>Capacidad improductiva proyectada</h2><div class="scroll"><table class="tabla"><tr><th>Cuadrilla</th><th>Desde</th><th class="n">Días</th><th class="n">Personas</th><th class="n">Horas-persona</th><th class="n">Costo</th></tr>
        ${inf.capacidad.map(x => `<tr><td>${esc(x.frente)} (${esc(x.sector)})</td><td>${esc(x.desde_fecha.slice(0, 5))}</td><td class="n">${x.dias}</td><td class="n">${x.personas}</td><td class="n">${x.horas_persona.toLocaleString("es-CL")}</td><td class="n">${clp(x.costo)}</td></tr>`).join("")}</table></div>
        <p class="chico">Total ${(inf.capacidad_total?.horas_persona || 0).toLocaleString("es-CL")} horas-persona (${clp(inf.capacidad_total?.costo)}). No es ahorro de nómina: si se reasigna a trabajo útil, mejora el aprovechamiento.</p>` : ""}
      ${pr ? `<h2>Alternativas comparadas</h2><div class="scroll"><table class="tabla"><tr><th>Alternativa</th><th>Entrega</th><th class="n">Desv.</th><th class="n">HH parada</th><th class="n">Extra</th><th class="n">Atraso</th><th class="n">Total</th></tr>${alts}</table></div>
        ${pr.alternativas.filter(a => a.supuestos?.length).map(a => `<p class="chico"><b>${esc(a.nombre)}:</b> ${a.supuestos.map(esc).join(" ")}</p>`).join("")}` : ""}
      ${inf.casos?.length ? `<h2>Casos de referencia</h2>${inf.casos.map(k => `<div class="caso"><b>[${esc(k.id)}] ${esc(k.titulo)}</b> · ${esc(k.fuente)}${k.verificado ? "" : " · sin verificar"}<br>${esc(k.leccion)}</div>`).join("")}` : ""}
      ${inf.supuestos?.length ? `<h2>Supuestos y límites</h2><ul class="chico">${inf.supuestos.map(s => `<li>${esc(s)}</li>`).join("")}</ul>` : ""}
    </div></main>`;
  conectarBarra();
  $("#f-envio").onsubmit = async ev => {
    ev.preventDefault();
    try { const x = await api("POST", `/api/proyectos/${pid}/reporte/enviar`, { para: $("#env-para").value }); toast(`Reporte enviado a ${x.para} (correo simulado)`); }
    catch (er) { toast(er.message); }
  };
}

// ---------------------------------------------------------------- WhatsApp simulado
let audioActivo = false;
async function vistaWhatsApp() {
  ocultarChuzo();
  const u = YO.usuario;
  $("#app").innerHTML = barra() + `<main>
    <div class="migas"><a href="#/perfil">← Tus proyectos</a></div>
    <div class="telefono">
      <header><a class="atras" href="#/perfil" aria-label="Volver">←</a><img src="/static/chuzo.png" alt=""><div><b>Chuzo · FaenApp</b><small>WhatsApp de ${esc(u.nombre)} (${esc(u.telefono)})</small></div></header>
      <div class="wa-cuerpo" id="wa-cuerpo"></div>
      <form class="wa-entrada" id="wa-form">
        <button type="button" class="audio mic" id="wa-mic" title="Grabar un audio real (se transcribe con Whisper local)">🎙️</button>
        <input id="wa-input" autocomplete="off" placeholder="${u.rol === "obrero" ? "Escribe «hola» para empezar" : "Mensaje"}">
        <button aria-label="Enviar">➤</button>
      </form>
    </div>
    <p class="nota-sim" id="wa-nota">Simulado: así se verá en WhatsApp. ${u.rol === "obrero" ? "Toca 🎙️ para mandar un audio." : "Aquí llegan las alertas que Chuzo te envía."}</p>
  </main>`;
  conectarBarra();
  const pintar = msgs => {
    $("#wa-cuerpo").innerHTML = msgs.map(m => `<div class="wa ${m.dir === "entrante" ? "saliente" : "entrante"}">${m.audio ? "🎤 " : ""}${esc(m.texto)}<small>${new Date(m.ts * 1000).toLocaleTimeString("es-CL", { hour: "2-digit", minute: "2-digit" })}${m.estado === "simulado" ? " · simulado" : ""}</small></div>`).join("")
      || `<p class="nota-sim">Sin mensajes todavía.</p>`;
    $("#wa-cuerpo").scrollTop = 1e9;
  };
  const cargar = async () => { try { const r = await api("GET", "/api/whatsapp/conversacion"); pintar(r.mensajes); if (r.twilio) $("#wa-nota").textContent = "Conectado a WhatsApp real (Twilio)."; } catch (e) {} };
  await cargar();
  sondeo = setInterval(() => { if (!document.hidden) cargar(); }, 4000);
  conectarMic($("#wa-mic"), "/api/whatsapp/simular-audio", r => pintar(r.mensajes));
  $("#wa-form").onsubmit = async ev => {
    ev.preventDefault();
    const t = $("#wa-input").value.trim(); if (!t) return;
    $("#wa-input").value = "";
    try { const r = await api("POST", "/api/whatsapp/simular", { texto: t, audio: audioActivo }); pintar(r.mensajes); }
    catch (e) { toast(e.message); }
  };
}

// 🎤 del chat de Chuzo: graba, transcribe y deja el texto listo para enviar (el usuario puede corregirlo)
conectarMic($("#chat-mic"), "/api/transcribir", r => {
  const inp = $("#chat-input"); inp.value = r.texto; inp.focus();
  if (r.clasificacion?.eje && r.clasificacion.eje !== "otro") sistema(`Entendí un tema de ${r.clasificacion.eje === "clima" ? "clima" : "materiales o subcontratos"}. Revisa el texto y envíalo.`);
});

router();
