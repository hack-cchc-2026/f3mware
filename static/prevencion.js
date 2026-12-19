/* FaenApp — alertas preventivas de Chuzo en el chat: clima, materiales y subcontratos.
   Chuzo solo propone: «Registrar como imprevisto» recalcula y pasa por la aprobación del Jefe de Proyecto. */
"use strict";

const EJE = { clima: ["🌧️", "Clima"], suministros: ["📦", "Materiales y subcontratos"] };

function verPrevencion(a) {
  const [ico, nom] = EJE[a.eje] || ["⚠️", "Prevención"];
  decir(`${ico} Alerta preventiva · ${nom}${a.nivel === "alto" ? " · prioridad alta" : ""}\n${a.titulo}`,
    `<span class="cita">${esc(a.detalle)}<br><br><b>Posible consecuencia:</b> ${esc(a.consecuencia)}<br><br>${esc(a.sugerencia)}${a.fuente === "demo" ? `<br><small>Pronóstico de demostración.</small>` : a.fuente === "desactualizado" ? `<br><small>Pronóstico desactualizado: sin conexión.</small>` : ""}</span>`);
  const esJefe = P.rol === "jefe", esSub = a.titulo.startsWith("Revisar subcontrato"), esConf = a.titulo.startsWith("Confirmar entrega");
  const ops = [];
  if (a.eje === "suministros" && (esSub || esConf)) ops.push({ texto: esSub ? "✅ Ya lo revisé" : "✅ Proveedor confirmó", fn: () => accionPrevencion(a, "confirmado") });
  if (esJefe && a.dias > 0) ops.push({ texto: `📝 Registrar como imprevisto (${a.dias} día${a.dias > 1 ? "s" : ""}) y ver alternativas`, fn: () => { decir("Se agrega a la programación y recalculo. Las alternativas te las muestro para que tú decidas. ¿Confirmas?"); opciones([{ texto: "Sí, registrar", eco: "Sí", fn: () => accionPrevencion(a, "registrar") }, { texto: "Cancelar", fn: () => listarAlertas() }], true); } });
  ops.push({ texto: "👀 Enterado", fn: () => accionPrevencion(a, "enterado") });
  ops.push({ texto: "⏰ Recordármelo después", fn: () => accionPrevencion(a, "posponer") });
  opciones(ops);
}

async function accionPrevencion(a, accion) {
  const p = pensando();
  try {
    const r = await api("POST", `/api/proyectos/${P.id}/prevencion/accion`, { id: a.id, accion });
    P = r; p.remove(); pintarProyecto(); actualizarContador(P.alertas.length);
    sistema(accion === "registrar" ? (r.propuesta_creada ? "Registrado. Chuzo calculó alternativas: revisa la nueva alerta." : "Registrado en la programación.")
      : accion === "confirmado" ? "Anotado ✅" : accion === "posponer" ? "Te lo recordaré." : "Queda como enterado.");
    if (P.alertas.length) listarAlertas(); else decir("No quedan alertas pendientes. 🎉");
  } catch (e) { p.remove(); decir("No pude registrarlo: " + e.message); }
}

/** La barra de emojis se quitó: ahora solo hay un botón ❓ (en las acciones del proyecto) que abre la guía. */
function vigilanciaHTML() { return ""; }

/** Ventana con el clima día a día y el estado de cada alerta (¿ya se avisó por WhatsApp?). */
async function climaModal() {
  document.querySelector(".velo")?.remove();
  const velo = document.createElement("div"); velo.className = "velo";
  velo.innerHTML = `<div class="ventana"><button class="cerrar" aria-label="Cerrar">✕</button><p class="suave">Cargando…</p></div>`;
  document.body.appendChild(velo);
  const cerrar = () => velo.remove();
  velo.onclick = ev => { if (ev.target === velo) cerrar(); };
  velo.querySelector(".cerrar").onclick = cerrar;
  try {
    const r = await api("GET", `/api/proyectos/${P.id}/prevencion`), c = r.clima;
    const est = { vigente: "al día", demo: "demostración", desactualizado: "desactualizado", sin_datos: "sin datos" }[c.estado];
    const dias = c.dias.map(d => `<div class="cd ${d.riesgos.length ? "riesgo" : ""}" title="${esc(`${d.fecha_txt} · día de obra ${d.dia_obra}\nLluvia ${d.lluvia_mm} mm (${d.prob} %) · racha ${d.racha} km/h · ${d.tmin}° / ${d.tmax}°${d.riesgos.length ? "\nRiesgo: " + d.riesgos.join(", ") : ""}`)}">
        <small>${esc(d.fecha_txt)}</small><span>${d.icono}</span><b>${Math.round(d.tmax)}°</b><small>${Math.round(d.prob)}%</small></div>`).join("");
    const nivel = { alto: "🔴", medio: "🟠" };
    const al = c.alertas.map(a => `<li><span title="${a.enviada ? "Ya se avisó por WhatsApp" : "Todavía no se avisa por WhatsApp"}">${a.enviada ? "✅📲" : "⏳📲"}</span>
        <span title="${a.eje === "clima" ? "Clima" : "Materiales y subcontratos"}">${a.eje === "clima" ? "🌧️" : "📦"}</span> ${nivel[a.nivel] || "🟡"} ${esc(a.titulo)}${a.revision ? ` <small>(${esc(a.revision)})</small>` : ""}</li>`).join("");
    velo.querySelector(".ventana").innerHTML = `<button class="cerrar" aria-label="Cerrar">✕</button>
      <h2>🌦️ Clima de la planificación</h2>
      <p class="suave">${esc(c.ciudad)} · pronóstico ${est}${c.obtenido ? " · " + new Date(c.obtenido).toLocaleDateString("es-CL", { day: "2-digit", month: "2-digit" }) : ""}</p>
      ${c.dias.length ? `<div class="clima-fila">${dias}</div>` : `<p class="suave">Sin pronóstico por ahora (sin internet y sin datos guardados).</p>`}
      <h3>⚠️ Riesgos marcados en la carta Gantt</h3>
      ${(P.edificio.riesgos || []).length ? `<ul class="avisos">${P.edificio.riesgos.map(k => `<li><span title="${k.tipo}">${{ material: "📦", clima: "🌧️", subcontrato: "📋" }[k.tipo] || "⚠️"}</span> ${{ alto: "🔴", medio: "🟠", bajo: "🟢" }[k.nivel]} <b>${k.prob}%</b> · ${esc(k.etiqueta)}<br><small>${esc(k.detalle)} · ${fechaDia(k.ini)}${k.fin !== k.ini ? " → " + fechaDia(k.fin) : ""}</small></li>`).join("")}</ul>` : `<p class="suave">Sin riesgos marcados.</p>`}
      <h3>📲 Avisos de Chuzo por WhatsApp</h3>
      ${c.agente_activo ? "" : `<p class="suave">Chuzo está en pausa: no envía avisos nuevos.</p>`}
      ${al ? `<ul class="avisos">${al}</ul>` : `<p class="suave">No hay alertas preventivas por ahora. 🎉</p>`}
      <p class="chico">✅📲 ya avisado · ⏳📲 aún no · 🔴 prioridad alta · 🟠 media</p>
      ${P.rol === "jefe" ? `<button class="btn claro" id="clima-act">🔄 Actualizar pronóstico</button>` : ""}`;
    velo.querySelector(".cerrar").onclick = cerrar;
    const act = velo.querySelector("#clima-act");
    if (act) act.onclick = async () => { act.disabled = true; try { P = await api("POST", `/api/proyectos/${P.id}/prevencion/clima/actualizar`); pintarProyecto(); } catch (e) { toast(e.message); } climaModal(); };
  } catch (e) { velo.querySelector(".ventana").innerHTML += `<p>No pude cargar: ${esc(e.message)}</p>`; }
}
document.addEventListener("click", ev => { if (ev.target.closest("#btn-clima, #btn-clima2")) climaModal(); });

/** Guía con la explicación de cada emoji y símbolo de la pantalla. */
function leyendaModal() {
  document.querySelector(".velo")?.remove();
  const frentes = (P.edificio?.frentes || []).map((f, i) => [`<i class="chip" style="background:${ED_COLORES[i % 6]}"></i> <b>${esc(f.codigo)}</b>`, `${esc(f.nombre)} · capataz ${esc(f.capataz)}. Cada barra de ese color es este frente trabajando en un piso.`]);
  const G = [
    ["🏢 Carta Gantt", [
      ...frentes,
      ["<i class=\"chip ed-i-rojo\"></i> <b>!</b>", "Imprevisto: el frente está detenido en ese piso."],
      ["<i class=\"chip ed-i-pausa\"></i> <b>P</b>", "Pausa: el frente espera a que el frente anterior termine el piso."],
      ["<i class=\"chip ed-i-base\"></i>", "Recuadro punteado: dónde estaba planificado en el programa base."],
      ["<b>HOY</b>", "El día actual de la obra (línea oscura)."],
      ["<b>Fin base / Fin proyectado</b>", "Fecha de entrega planificada y fecha de entrega que calcula Chuzo con los atrasos actuales."]]],
    ["⚠️ Palitos de riesgo  |— 📦 90% —|", [
      ["<i class=\"chip ed-i-riesgo\"></i> <b>|— —|</b>", "Período en que puede haber un problema. El % es la probabilidad estimada (una guía, no una predicción exacta)."],
      ["🔴 / 🟠 / 🟢", "Probabilidad alta (70% o más) / media (40% a 69%) / baja."],
      ["📦", "Materiales: llegan tarde, sin confirmar o se acaban."],
      ["📋", "Subcontrato: revisión atrasada."],
      ["🌧️", "Clima: lluvia, viento, helada o calor que afecta tareas sensibles."],
      ["Franja de colores", "Resumen del riesgo de cada día: verde sin riesgo, naranja medio, rojo alto."]]],
    ["🦫 Chuzo", [
      ["🦫", "Chuzo, el agente: revisa clima, materiales y subcontratos y avisa. Solo propone: el Jefe de Proyecto decide."],
      ["🎙️", "Botón para grabar un audio (en el chat de Chuzo y en WhatsApp). Toca para empezar y de nuevo para terminar: se transcribe y puedes corregir el texto antes de enviarlo."],
      ["📲", "Aviso enviado por WhatsApp."]]],
    ["🌦️ Clima y avisos", [
      ["☀️ ⛅", "Día despejado / con algo de nubes o probabilidad de lluvia."],
      ["🌧️ 💨 🥶 🥵", "Día con riesgo de lluvia / viento fuerte / helada / calor extremo (tarjeta naranja)."],
      ["✅📲", "Esta alerta ya se avisó por WhatsApp."],
      ["⏳📲", "Todavía no se avisa por WhatsApp."]]],
  ];
  const velo = document.createElement("div"); velo.className = "velo";
  velo.innerHTML = `<div class="ventana"><button class="cerrar" aria-label="Cerrar">✕</button><h2>❓ Guía de símbolos</h2>`
    + G.map(([t, filas]) => `<h3>${t}</h3><table class="guia">${filas.map(([a, b]) => `<tr><td>${a}</td><td>${b}</td></tr>`).join("")}</table>`).join("") + `</div>`;
  document.body.appendChild(velo);
  velo.onclick = ev => { if (ev.target === velo) velo.remove(); };
  velo.querySelector(".cerrar").onclick = () => velo.remove();
}
document.addEventListener("click", ev => { if (ev.target.closest("#btn-leyenda")) leyendaModal(); });
