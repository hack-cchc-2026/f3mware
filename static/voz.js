/* FaenApp — voz a texto. Graba con el micrófono, lo deja en WAV mono 16 kHz (así el servidor no necesita ffmpeg)
   y lo manda al servidor, donde Whisper corre local. El micrófono necesita https o localhost. */
"use strict";

const VOZ = { rec: null, flujo: null, trozos: [] };

function wavDesdePCM(pcm, fs) {
  const buf = new ArrayBuffer(44 + pcm.length * 2), v = new DataView(buf);
  const t = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  t(0, "RIFF"); v.setUint32(4, 36 + pcm.length * 2, true); t(8, "WAVEfmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true);
  v.setUint16(22, 1, true); v.setUint32(24, fs, true); v.setUint32(28, fs * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  t(36, "data"); v.setUint32(40, pcm.length * 2, true);
  pcm.forEach((x, i) => v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, x)) * 32767, true));
  return new Blob([buf], { type: "audio/wav" });
}

async function aWav16k(blob) {
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const audio = await ctx.decodeAudioData(await blob.arrayBuffer());
  ctx.close();
  const off = new OfflineAudioContext(1, Math.max(1, Math.ceil(audio.duration * 16000)), 16000);
  const src = off.createBufferSource(); src.buffer = audio; src.connect(off.destination); src.start();
  return wavDesdePCM((await off.startRendering()).getChannelData(0), 16000);
}

/** Graba hasta que se vuelva a llamar a vozDetener(). Devuelve el WAV. */
async function vozIniciar() {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("Este navegador no permite grabar (necesita https o localhost).");
  VOZ.flujo = await navigator.mediaDevices.getUserMedia({ audio: true });
  VOZ.trozos = [];
  VOZ.rec = new MediaRecorder(VOZ.flujo);
  VOZ.rec.ondataavailable = e => e.data.size && VOZ.trozos.push(e.data);
  VOZ.rec.start();
}
function vozDetener() {
  return new Promise((ok, mal) => {
    if (!VOZ.rec) return mal(new Error("No hay una grabación en curso."));
    VOZ.rec.onstop = async () => {
      VOZ.flujo.getTracks().forEach(t => t.stop());
      try { ok(await aWav16k(new Blob(VOZ.trozos, { type: VOZ.rec.mimeType }))); } catch (e) { mal(e); }
      VOZ.rec = null;
    };
    VOZ.rec.stop();
  });
}

async function apiAudio(ruta, wav) {
  const r = await fetch(ruta, { method: "POST", headers: { "Content-Type": "audio/wav", Authorization: "Bearer " + TOKEN }, body: wav });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || "No se pudo transcribir");
  return d;
}

/** Conecta un botón 🎤 a un destino: al soltar (segundo clic) transcribe y llama a alTexto(respuesta). */
function conectarMic(boton, ruta, alTexto) {
  let grabando = false;
  boton.onclick = async () => {
    try {
      if (!grabando) { await vozIniciar(); grabando = true; boton.classList.add("grabando"); boton.title = "Grabando… toca para enviar"; toast("🎤 Grabando… toca otra vez para terminar", 2500); return; }
      grabando = false; boton.classList.remove("grabando"); boton.disabled = true; toast("Transcribiendo…", 60000);
      const wav = await vozDetener();
      const r = await apiAudio(ruta, wav);
      toast("Listo ✅", 1500); await alTexto(r);
    } catch (e) { grabando = false; boton.classList.remove("grabando"); toast(e.message, 6000); }
    finally { boton.disabled = false; }
  };
}
