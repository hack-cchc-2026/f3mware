/* FaenApp — carta Gantt tipo EDIFICIO (Big Room).
   La obra se dibuja como un edificio que crece piso a piso: cada fila es un piso/sector, cada carril un frente de trabajo
   y cada pieza «frente en sector» ocupa los días en que se trabaja. Los datos vienen de motor.edificio() (P.edificio),
   así que respeta el calendario y las dependencias del programa base (un frente entra al sector cuando el anterior lo liberó). */
"use strict";

const ED = { px: 14, lh: 22, modo: "comp", deps: false, lab: 222, cab: 58, sl: null, st: 0, hoyVisto: false };
const ED_COLORES = ["#e8590c", "#2f5d9a", "#1f7a4d", "#7c3aed", "#0e7490", "#a16207"];
const ED_FUENTE = 'font-family="system-ui,-apple-system,Segoe UI,Roboto,sans-serif"';
const edClamp = (v, a, b) => Math.max(a, Math.min(b, v));

function edificioHTML() {
  const E = P.edificio;
  const ley = E.frentes.map((f, i) => `<span title="${esc(f.nombre)} · capataz ${esc(f.capataz)}"><i style="background:${ED_COLORES[i % 6]}"></i><b>${esc(f.codigo)}</b></span>`).join("")
    + `<span title="Imprevisto: el frente está detenido"><i class="ed-i-rojo"></i>!</span>`
    + `<span title="Pausa: el frente espera a que el anterior libere el sector"><i class="ed-i-pausa"></i>P</span>`
    + `<span title="Programa base (lo planificado originalmente)"><i class="ed-i-base"></i></span>`
    + `<span title="Riesgo de problema (clima, materiales, subcontratos) con su probabilidad"><i class="ed-i-riesgo"></i>⚠️</span>`
    + `<button type="button" class="ed-ayuda-btn" id="btn-leyenda" title="Explicación de cada símbolo">❓ ¿Qué significa cada símbolo?</button>`;
  return `<div class="ed-barra">
      <button id="ed-mas" title="Agrandar" aria-label="Agrandar">＋</button><button id="ed-menos" title="Achicar" aria-label="Achicar">－</button>
      <button id="ed-todo">Ver todo el proyecto</button><button id="ed-hoy">Ir a HOY</button><button id="ed-full">Pantalla completa</button>
      <span class="ed-sep"></span>
      <label><input type="radio" name="ed-modo" value="comp" ${ED.modo === "comp" ? "checked" : ""}> Ajustado vs. base</label>
      <label><input type="radio" name="ed-modo" value="aj" ${ED.modo === "aj" ? "checked" : ""}> Ajustado</label>
      <label><input type="radio" name="ed-modo" value="or" ${ED.modo === "or" ? "checked" : ""}> Base</label>
      <label><input type="checkbox" id="ed-deps" ${ED.deps ? "checked" : ""}> Dependencias</label>
    </div>
    <div class="ed-ley">${ley}</div>
    <div class="ed-caja" id="ed-caja"><div class="ed-cab"><div class="ed-esq">${esc(edNombreVista())}</div><div id="ed-svcab"></div></div>
      <div class="ed-fil"><div id="ed-eti"></div><div id="ed-cuerpo"></div></div></div>
    <p class="chico ed-ayuda">Arrastra para moverte · Ctrl/⌘ + rueda o los botones ＋ － para acercar · pasa el mouse por una pieza para ver capataz, fechas y avance.</p>`;
}

const edEsEdificio = () => P.edificio.sectores.every(s => /^(piso|nivel|torre|planta)/i.test(s));
const edNombreVista = () => edEsEdificio() ? "Edificio" : P.edificio.sectores.every(s => /^casa/i.test(s)) ? "Casas" : "Tramos";

function edFecha(d) { return d == null ? "—" : fechaDia(d); }

function edDibujar() {
  const E = P.edificio, S = [...E.sectores].reverse();            // arriba = último piso
  const NF = E.frentes.length, edif = edEsEdificio();
  const px = ED.px, lh = ED.lh, RH = NF * lh + 14, TECHO = 52;
  const dias = Math.max(E.fin_obra, E.fin_base) + 3, W = dias * px + 120;
  const H = TECHO + S.length * RH;
  const fIdx = Object.fromEntries(E.frentes.map((f, i) => [f.id, i]));
  const fnom = Object.fromEntries(E.frentes.map(f => [f.id, f]));
  const sIdx = Object.fromEntries(S.map((s, i) => [s, i]));
  const x = d => (d - 1) * px;
  const paso = px >= 28 ? 1 : px >= 14 ? 2 : px >= 8 ? 5 : 10;
  const base0 = new Date(P.fecha_inicio + "T12:00:00");
  const MES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
  const fechaDe = d => { const t = new Date(base0); t.setDate(t.getDate() + d - 1); return t; };

  // ---- riesgos (palitos |— alerta —|): se reparten en carriles para que no se pisen
  const CAB0 = 58, R = (E.riesgos || []).filter(r => r.fin >= 1);
  const COL = { alto: ["#d9534f", "#fbe3e1"], medio: ["#e08a00", "#fdf0d5"], bajo: ["#4f9d3a", "#e6f3de"] };
  const ICO = { material: "📦", clima: "🌧️", subcontrato: "📋" };
  const etq = r => `${ICO[r.tipo] || "⚠️"} ${r.prob}%`;
  const carriles = [];
  R.forEach(r => {
    r.x1 = x(r.ini), r.x2 = x(r.fin + 1);
    r.xf = Math.max(r.x2, r.x1 + etq(r).length * 7 + 10);
    let k = carriles.findIndex(u => u + 6 < r.x1);
    if (k < 0) { k = carriles.length; carriles.push(0); }
    carriles[k] = r.xf; r.k = k;
  });
  ED.cab = CAB0 + (R.length ? 12 + carriles.length * 20 : 0);

  // ---- cabecera: meses y días
  let c = `<svg width="${W}" height="${ED.cab}" ${ED_FUENTE}>`, m0 = 1, mk0 = null;
  for (let d = 1; d <= dias + 1; d++) {
    const t = fechaDe(d), mk = t.getFullYear() * 12 + t.getMonth();
    if (mk !== mk0 || d === dias + 1) {
      if (mk0 !== null) { const t0 = fechaDe(m0); c += `<rect x="${x(m0)}" y="0" width="${(d - m0) * px - 1}" height="21" fill="${mk0 % 2 ? "#e6e1d7" : "#efebe3"}"/><text x="${x(m0) + 8}" y="14.5" font-size="12" font-weight="700" fill="#3b4350">${MES[t0.getMonth()]} ${t0.getFullYear()}</text>`; }
      m0 = d; mk0 = mk;
    }
  }
  for (let d = 1; d <= dias; d++) { const w = fechaDe(d).getDay(); if (w === 0 || w === 6) c += `<rect x="${x(d)}" y="22" width="${px}" height="${CAB0 - 22}" fill="#f1eee8"/>`; }
  for (let d = 1; d <= dias; d++) if ((d - 1) % paso === 0)
    c += `<line x1="${x(d)}" x2="${x(d)}" y1="24" y2="${CAB0}" stroke="#d9d3c7"/><text x="${x(d) + 4}" y="37" font-size="11" font-weight="600" fill="#5f6875">d${d}</text>${px * paso >= 34 ? `<text x="${x(d) + 4}" y="50" font-size="10" fill="#8a919c">${edFecha(d)}</text>` : ""}`;
  const dif = E.fin_obra !== E.fin_base;
  c += `<line x1="${x(E.fin_base + 1)}" x2="${x(E.fin_base + 1)}" y1="22" y2="${CAB0}" stroke="#5f6875" stroke-width="1.5"/><text x="${x(E.fin_base + 1) - 4}" y="${CAB0 - 4}" font-size="10" font-weight="700" text-anchor="end" fill="#5f6875" paint-order="stroke" stroke="#fff" stroke-width="3">Fin base</text>`;
  if (dif) c += `<line x1="${x(E.fin_obra + 1)}" x2="${x(E.fin_obra + 1)}" y1="22" y2="${CAB0}" stroke="#b3261e" stroke-width="1.5"/><text x="${x(E.fin_obra + 1) + 4}" y="${CAB0 - 4}" font-size="10" font-weight="700" fill="#b3261e" paint-order="stroke" stroke="#fff" stroke-width="3">Fin proyectado</text>`;
  c += `<rect x="${x(E.hoy)}" y="22" width="${px}" height="${CAB0 - 22}" fill="#e8590c" opacity=".25"/><rect x="${x(E.hoy)}" y="22" width="3" height="${CAB0 - 22}" fill="#1f2630"/><rect x="${x(E.hoy) - 17}" y="22" width="40" height="15" rx="7" fill="#1f2630"/><text x="${x(E.hoy) + 3}" y="33" font-size="10" font-weight="700" text-anchor="middle" fill="#fff">HOY</text>`;
  if (R.length) {
    const riesgoDia = d => Math.max(0, ...R.filter(r => d >= r.ini && d <= r.fin).map(r => r.prob));
    for (let d = 1; d <= dias; d++) { const v = riesgoDia(d); c += `<rect x="${x(d)}" y="${CAB0 + 2}" width="${px}" height="6" fill="${v >= 70 ? COL.alto[0] : v >= 40 ? COL.medio[0] : v > 0 ? COL.bajo[0] : "#e3efe0"}"/>`; }
    R.forEach(r => {
      const y = CAB0 + 12 + r.k * 20, col = COL[r.nivel] || COL.medio, w = Math.max(6, r.x2 - r.x1);
      c += `<g><title>${esc(`${r.etiqueta}\nProbabilidad de problema: ${r.prob} % (${r.nivel})\n${r.detalle}\nDía ${r.ini}${r.fin !== r.ini ? " al " + r.fin : ""}`)}</title>`
        + `<line x1="${r.x1}" x2="${r.x1 + w}" y1="${y + 8}" y2="${y + 8}" stroke="${col[0]}" stroke-width="2"/>`
        + `<line x1="${r.x1 + 1}" x2="${r.x1 + 1}" y1="${y}" y2="${y + 16}" stroke="${col[0]}" stroke-width="3"/>`
        + `<line x1="${r.x1 + w - 1}" x2="${r.x1 + w - 1}" y1="${y}" y2="${y + 16}" stroke="${col[0]}" stroke-width="3"/>`
        + `<text x="${r.x1 + w + 5}" y="${y + 12}" font-size="11" font-weight="700" fill="${col[0]}">${esc(etq(r))}</text></g>`;
    });
    c += `<rect x="${x(E.hoy)}" y="${CAB0}" width="3" height="${ED.cab - CAB0}" fill="#1f2630"/>`;
  }
  c += "</svg>";
  $("#ed-svcab").innerHTML = c;
  $(".ed-esq").style.width = ED.lab + "px";

  // ---- avance por piso
  const pct = s => { const L = E.frentes.map(f => (E.piezas.find(p => p.frente === f.id && p.sector === s) || { avance: 0 }).avance); return Math.round(100 * L.reduce((a, b) => a + b, 0) / L.length); };
  const activo = s => E.piezas.some(p => p.sector === s && p.estado === "en_curso");

  // ---- columna izquierda: el edificio
  let e = `<svg width="${ED.lab}" height="${H}" ${ED_FUENTE}>`;
  {
    const fin = fechaDe(E.fin_obra).toLocaleDateString("es-CL", { day: "2-digit", month: "2-digit" });
    e += `<path d="M10,${TECHO - 2} L${ED.lab / 2},6 L${ED.lab - 10},${TECHO - 2} Z" fill="#8a919c" stroke="#5f6875"/><text x="${ED.lab / 2}" y="${TECHO - 10}" font-size="11.5" font-weight="700" text-anchor="middle" fill="#fff">Entrega ${fin}</text>`;
  }
  S.forEach((s, i) => {
    const y = TECHO + i * RH, p = pct(s), luz = p >= 100 ? "#86efac" : activo(s) ? "#fde68a" : "#aab2bd";
    e += `<rect x="12" y="${y + 1}" width="${ED.lab - 24}" height="${RH - 2}" fill="${edif ? "#e6edf5" : "#f3efe7"}" stroke="#5f6875" stroke-width="1.2" ${edif ? "" : 'rx="10"'}/>`;
    if (edif && ED.lab > 180) for (let k = 0; k < 4; k++) e += `<rect x="${ED.lab - 24 - 4 * 18 + k * 18}" y="${y + RH / 2 - 9}" width="12" height="18" rx="2" fill="${luz}" stroke="#475569" stroke-width=".8"/>`;
    e += `<text x="22" y="${y + RH / 2 - 3}" font-size="13.5" font-weight="800" fill="#1f2630">${edif ? "" : /^casa/i.test(s) ? "🏠 " : "📍 "}${esc(s)}</text><text x="22" y="${y + RH / 2 + 12}" font-size="11" fill="#5f6875">${p} % terminado</text>`;
    e += `<rect x="22" y="${y + RH - 10}" width="${ED.lab - 44}" height="4" rx="2" fill="#d6d3cc"/><rect x="22" y="${y + RH - 10}" width="${(ED.lab - 44) * p / 100}" height="4" rx="2" fill="#1f7a4d"/>`;
  });
  e += `<rect x="0" y="${H - 3}" width="${ED.lab}" height="4" fill="#65a30d"/></svg>`;
  $("#ed-eti").innerHTML = e;

  // ---- cuerpo: piezas
  let b = `<svg width="${W}" height="${H}" ${ED_FUENTE}><defs>
    <pattern id="ed-pausa" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="#f1eee8"/><rect width="2.4" height="6" fill="#9aa3af"/></pattern>
    <pattern id="ed-roja" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="#fbe3e1"/><rect width="2.6" height="6" fill="#d9534f"/></pattern></defs>`;
  S.forEach((s, i) => { b += `<rect x="0" y="${TECHO + i * RH}" width="${W}" height="${RH}" fill="${i % 2 ? "#faf8f4" : "#fff"}"/><line x1="0" x2="${W}" y1="${TECHO + (i + 1) * RH}" y2="${TECHO + (i + 1) * RH}" stroke="#d9d3c7"/>`; });
  for (let d = 1; d <= dias; d++) { const w = fechaDe(d).getDay(); if (w === 0 || w === 6) b += `<rect x="${x(d)}" y="0" width="${px}" height="${H}" fill="#f1eee8" opacity=".7"/>`; }
  for (let d = 1; d <= dias; d += paso) b += `<line x1="${x(d)}" x2="${x(d)}" y1="0" y2="${H}" stroke="#eeeae1"/>`;
  R.filter(r => r.nivel === "alto").forEach(r => { b += `<rect x="${r.x1}" y="0" width="${Math.max(4, r.x2 - r.x1)}" height="${H}" fill="#d9534f" opacity=".07"/>`; });
  b += `<rect x="${x(E.hoy)}" y="0" width="${px}" height="${H}" fill="#e8590c" opacity=".10"/><rect x="${x(E.hoy)}" y="0" width="2.5" height="${H}" fill="#1f2630" opacity=".85"/>`;
  b += `<rect x="0" y="${H - 3}" width="${W}" height="4" fill="#65a30d" opacity=".8"/>`;

  const yP = (s, f) => TECHO + sIdx[s] * RH + 7 + fIdx[f] * lh;
  const tr = p => ED.modo === "or" ? [p.ini_base ?? p.ini, p.fin_base ?? p.fin] : [p.ini, p.fin];
  const detenido = (f, s) => E.pausas.find(z => z.tipo === "detenido" && z.frente === f && z.sector === s);
  const pos = {};
  E.piezas.forEach(p => { const [a, z] = tr(p); pos[p.frente + "|" + p.sector] = { x1: x(a), x2: x(z + 1), y: yP(p.sector, p.frente) + (lh - 3) / 2 }; });

  if (ED.deps) E.frentes.forEach((f, i) => { if (!i) return; S.forEach(s => {
    const A = pos[E.frentes[i - 1].id + "|" + s], B = pos[f.id + "|" + s]; if (!A || !B) return;
    b += `<path d="M${A.x2},${A.y} H${Math.min(A.x2 + 6, B.x1 - 4)} V${B.y} H${B.x1 - 2}" fill="none" stroke="#9aa3af" stroke-width="1.1"/><path d="M${B.x1 - 6},${B.y - 3} L${B.x1},${B.y} L${B.x1 - 6},${B.y + 3} Z" fill="#9aa3af"/>`; }); });

  E.pausas.forEach(z => {
    if (sIdx[z.sector] === undefined || ED.modo === "or") return;
    const y0 = yP(z.sector, z.frente), h = lh - 3, rojo = z.tipo === "detenido";
    const tip = `${fnom[z.frente].nombre} · ${z.sector}\n${rojo ? "Detenido por imprevisto" : "Pausa: espera a que el frente anterior libere el sector"}\n${edFecha(z.desde)} → ${edFecha(z.hasta)} (${z.hasta - z.desde + 1} día(s))`;
    b += `<g><title>${esc(tip)}</title><rect x="${x(z.desde)}" y="${y0}" width="${(z.hasta - z.desde + 1) * px}" height="${h}" rx="4" fill="url(#ed-${rojo ? "roja" : "pausa"})" stroke="${rojo ? "#d9534f" : "#9aa3af"}" stroke-width=".7"/>`;
    if ((z.hasta - z.desde + 1) * px >= 16) b += `<text x="${x(z.desde) + 4}" y="${y0 + h / 2 + 4}" font-size="11" font-weight="800" fill="${rojo ? "#b3261e" : "#5f6875"}">${rojo ? "!" : "P"}</text>`;
    b += `</g>`;
  });

  E.piezas.forEach(p => {
    const [a, z] = tr(p), y0 = yP(p.sector, p.frente), h = lh - 3, w = Math.max(5, (z - a + 1) * px), xa = x(a);
    const col = ED_COLORES[fIdx[p.frente] % 6], rojo = !!detenido(p.frente, p.sector) && ED.modo !== "or", rx = Math.min(5, h / 2);
    const fuerte = rojo ? "#d9534f" : col, claro = rojo ? "#fbe3e1" : col + "33";
    const hecho = ED.modo === "or" ? 0 : p.estado === "hecha" ? w : w * (p.avance || 0);
    if (ED.modo === "comp" && p.ini_base != null && (p.ini_base !== p.ini || p.fin_base !== p.fin))
      b += `<rect x="${x(p.ini_base)}" y="${y0 - 1.5}" width="${Math.max(3, (p.fin_base - p.ini_base + 1) * px)}" height="${h + 3}" rx="${rx + 1}" fill="none" stroke="#9aa3af" stroke-dasharray="3 3"/>`;
    const f = fnom[p.frente];
    const tip = `${f.nombre} · ${p.sector}\nCapataz: ${f.capataz}\nEstado: ${{ hecha: "terminado", en_curso: "en curso", pendiente: "por empezar" }[p.estado]} (${Math.round((p.avance || 0) * 100)} %)\nPronóstico: ${edFecha(p.ini)} → ${edFecha(p.fin)}\nPrograma base: ${edFecha(p.ini_base)} → ${edFecha(p.fin_base)}`
      + (p.fin > p.fin_base ? `\nAtraso respecto del base: ${p.fin - p.fin_base} día(s)` : "") + (rojo ? "\nHay un imprevisto en este frente" : "");
    b += `<g><title>${esc(tip)}</title><rect x="${xa}" y="${y0}" width="${w}" height="${h}" rx="${rx}" fill="${claro}"/>`;
    if (hecho > 0) b += `<rect x="${xa}" y="${y0}" width="${hecho}" height="${h}" rx="${rx}" fill="${fuerte}"/>`;
    b += `<rect x="${xa}" y="${y0}" width="${w}" height="${h}" rx="${rx}" fill="none" stroke="${fuerte}" stroke-opacity=".75"/>`;
    if (w >= 18) b += `<text x="${xa + 5}" y="${y0 + h / 2 + 4}" font-size="${Math.min(11, h - 3)}" font-weight="800" fill="${hecho >= Math.min(w, 20) ? "#fff" : "#1f2630"}">${esc(f.codigo)}</text>`;
    if (w >= 74) b += `<text x="${xa + w - 5}" y="${y0 + h / 2 + 4}" font-size="${Math.min(10, h - 4)}" font-weight="700" text-anchor="end" fill="${hecho >= w - 14 ? "#fff" : "#1f2630"}">${Math.round((p.avance || 0) * 100)} %</text>`;
    if (rojo) b += `<circle cx="${xa + w}" cy="${y0}" r="7" fill="#d9534f" stroke="#fff" stroke-width="1.5"/><text x="${xa + w}" y="${y0 + 3.5}" font-size="10" font-weight="800" text-anchor="middle" fill="#fff">!</text>`;
    b += `</g>`;
  });
  b += `</svg>`;
  $("#ed-cuerpo").innerHTML = b;
}

function edZoom(fx, fy, cx, cy) {
  const caja = $("#ed-caja"), RH = ED.lh * P.edificio.frentes.length + 14;
  const dx = (caja.scrollLeft + cx - ED.lab) / ED.px, dy = (caja.scrollTop + cy - ED.cab) / RH;
  ED.px = edClamp(ED.px * fx, 4, 80); ED.lh = edClamp(ED.lh * fy, 14, 44);
  edDibujar();
  const RH2 = ED.lh * P.edificio.frentes.length + 14;
  caja.scrollLeft = dx * ED.px + ED.lab - cx; caja.scrollTop = dy * RH2 + ED.cab - cy;
}
function edVerTodo() {
  const caja = $("#ed-caja"), E = P.edificio, dias = Math.max(E.fin_obra, E.fin_base) + 3;
  ED.px = edClamp((caja.clientWidth - ED.lab - 130) / dias, 4, 80);
  const filas = E.sectores.length + 0.6;
  ED.lh = edClamp(((caja.clientHeight - ED.cab - 8) / filas - 14) / E.frentes.length, 14, 30);
  edDibujar(); caja.scrollLeft = 0; caja.scrollTop = 0;
}
function edIrHoy() { const c = $("#ed-caja"); c.scrollLeft = Math.max(0, (P.edificio.hoy - 1) * ED.px - (c.clientWidth - ED.lab) / 2); }

function conectarEdificio() {
  const caja = $("#ed-caja"); if (!caja) return;
  ED.lab = window.innerWidth < 700 ? 150 : 222;   // en el celular la columna del edificio ocupa menos
  edDibujar();
  if (!ED.listo) { ED.listo = true; edVerTodo(); if ((P.edificio.hoy - 1) * ED.px > caja.clientWidth) edIrHoy(); }
  else { caja.scrollLeft = ED.sl; caja.scrollTop = ED.st; }
  caja.addEventListener("scroll", () => { ED.sl = caja.scrollLeft; ED.st = caja.scrollTop; });
  const mid = () => [caja.clientWidth / 2, caja.clientHeight / 2];
  $("#ed-mas").onclick = () => edZoom(1.25, 1.1, ...mid());
  $("#ed-menos").onclick = () => edZoom(0.8, 0.9, ...mid());
  $("#ed-todo").onclick = edVerTodo; $("#ed-hoy").onclick = edIrHoy;
  $("#ed-full").onclick = () => { document.fullscreenElement ? document.exitFullscreen() : caja.requestFullscreen && caja.requestFullscreen(); };
  document.querySelectorAll("input[name=ed-modo]").forEach(r => r.onchange = () => { ED.modo = r.value; edDibujar(); });
  $("#ed-deps").onchange = ev => { ED.deps = ev.target.checked; edDibujar(); };
  caja.addEventListener("wheel", ev => {
    if (!(ev.ctrlKey || ev.metaKey)) return;
    ev.preventDefault(); const r = caja.getBoundingClientRect(), f = Math.exp(-ev.deltaY * (ev.ctrlKey ? 0.01 : 0.0015));
    edZoom(f, Math.sqrt(f), ev.clientX - r.left, ev.clientY - r.top);
  }, { passive: false });
  caja.addEventListener("mousedown", ev => { if (ev.button !== 0 || ev.offsetX > caja.clientWidth) return; ED.dr = { x: ev.clientX, y: ev.clientY, l: caja.scrollLeft, t: caja.scrollTop }; caja.classList.add("arr"); });
  if (!ED.ventana) {   // los eventos de la ventana se instalan una sola vez (la vista se repinta cada vez que hay cambios)
    ED.ventana = true;
    window.addEventListener("mousemove", ev => { const c = $("#ed-caja"); if (!ED.dr || !c) return; c.scrollLeft = ED.dr.l - (ev.clientX - ED.dr.x); c.scrollTop = ED.dr.t - (ev.clientY - ED.dr.y); });
    window.addEventListener("mouseup", () => { ED.dr = null; const c = $("#ed-caja"); if (c) c.classList.remove("arr"); });
    document.addEventListener("fullscreenchange", () => setTimeout(() => { if ($("#ed-caja")) edVerTodo(); }, 150));
  }
}
