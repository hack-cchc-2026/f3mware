"""Audio → texto, gratis y local (faster-whisper). Para que los trabajadores graben en vez de escribir.
La primera vez descarga el modelo (con internet); después funciona sin conexión."""
import os
import tempfile

_MODELO = {}
PISTA = ("Reporte de obra de construcción en Chile: hormigón, fundación, excavación, radier, moldaje, enfierradura, "
         "grúa, subcontrato, proveedor, cuadrilla, frente de trabajo.")


def disponible():
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def _wav_a_array(datos):
    """Lee un WAV PCM con la librería estándar y lo deja mono a 16 kHz (float32). Si no es WAV, devuelve None.
    Así no dependemos del decodificador de audio (av) para lo que graba el navegador."""
    import io
    import wave

    import numpy as np
    try:
        with wave.open(io.BytesIO(datos)) as w:
            n, ch, sw, fr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
            crudo = w.readframes(n)
        tipo = {1: np.uint8, 2: np.int16, 4: np.int32}.get(sw)
        if tipo is None:
            return None
        x = np.frombuffer(crudo, dtype=tipo).astype(np.float32)
        x = (x - 128) / 128 if sw == 1 else x / float(2 ** (8 * sw - 1))
        if ch > 1:
            x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
        if fr != 16000 and len(x):
            x = np.interp(np.linspace(0, len(x) - 1, int(len(x) * 16000 / fr)), np.arange(len(x)), x).astype(np.float32)
        return x
    except (wave.Error, EOFError):
        return None


def transcribir(datos, modelo=None, idioma="es", cargar=None):
    """datos: bytes de un audio (wav/mp3/m4a). Devuelve {"ok", "texto", "error"}. Nunca lanza excepción."""
    modelo = modelo or os.getenv("WHISPER_MODEL", "small")
    if not datos:
        return {"ok": False, "texto": "", "error": "No llegó audio."}
    ruta = None
    try:
        if cargar is None:
            if not disponible():
                return {"ok": False, "texto": "", "error": "Falta instalar faster-whisper (pip install faster-whisper)."}
            from faster_whisper import WhisperModel
            cargar = lambda m: WhisperModel(m, device="cpu", compute_type="int8")
        if modelo not in _MODELO:
            _MODELO[modelo] = cargar(modelo)
        entrada = _wav_a_array(datos)
        if entrada is None:                      # mp3/m4a u otro formato: se usa el decodificador de faster-whisper
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                f.write(datos)
                ruta = entrada = f.name
        segs, _ = _MODELO[modelo].transcribe(entrada, language=idioma, initial_prompt=PISTA, vad_filter=True, beam_size=5)
        texto = " ".join(s.text.strip() for s in segs).strip()
        if not texto:
            return {"ok": False, "texto": "", "error": "No se entendió nada en el audio. Intenta grabar más cerca y de nuevo."}
        return {"ok": True, "texto": texto, "error": None}
    except Exception as e:
        ayuda = " Prueba: pip install -U av faster-whisper" if "metadata_errors" in str(e) else ""
        return {"ok": False, "texto": "", "error": f"No se pudo transcribir ({type(e).__name__}: {e}).{ayuda}"}
    finally:
        if ruta and os.path.exists(ruta):
            os.remove(ruta)
