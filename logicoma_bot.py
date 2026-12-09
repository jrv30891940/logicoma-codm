import io
import os
import re
import json
import html
import time
import requests
from deep_translator import GoogleTranslator

try:
    from PIL import Image  # para reducir imágenes demasiado pesadas
except ImportError:
    Image = None

DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN")
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")
DISCORD_CHANNEL_ID = os.environ.get("DISCORD_CHANNEL_ID", "1363273637091606568")

HISTORIAL_FILE = "mensajes_enviados.txt"
MAX_HISTORIAL = 200          # cuántos IDs recordar
MENSAJES_A_LEER = 50         # cuántos mensajes pedir a Discord
TIMEOUT = 20                 # segundos máximos por petición
TIMEOUT_ARCHIVOS = 120       # segundos máximos para descargar/subir archivos
LIMITE_CAPTION = 1024        # límite de Telegram para pie de foto
MAX_TEXTO = 1500             # máximo de caracteres del original y de la traducción
IDIOMA_ORIGEN = "auto"       # "auto" detecta solo; o pon "en" para forzar inglés
AVISAR_FALLO_TRADUCCION = True   # si todo falla, añade un aviso en el mensaje
LOG_TRADUCCION_OK = False        # True: muestra en el log cada traducción exitosa
SUBIR_PRIMERO = True             # True: el bot descarga y sube (más fiable)
                                 # False: intenta por enlace primero

MAX_ARCHIVO = 50 * 1024 * 1024   # límite de Telegram para subir archivos (50 MB)
LIMITE_FOTO = 9 * 1024 * 1024    # fotos más pesadas se reducen (Telegram admite 10 MB)
LADO_MAX_FOTO = 2560             # al reducir, el lado mayor queda en este tamaño

EXTENSIONES_VIDEO = (".mp4", ".mov", ".webm", ".mkv", ".avi")
EXTENSIONES_IMAGEN = (".png", ".jpg", ".jpeg", ".webp")

HEADERS_WEB = {
    "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
}


# ---------- Historial ----------

def cargar_historial():
    if not os.path.exists(HISTORIAL_FILE):
        return set()
    with open(HISTORIAL_FILE, "r") as f:
        return {linea.strip() for linea in f if linea.strip()}


def guardar_historial(ids):
    recientes = sorted(ids, key=int)[-MAX_HISTORIAL:]
    with open(HISTORIAL_FILE, "w") as f:
        for msg_id in recientes:
            f.write(f"{msg_id}\n")


# ---------- Formato de Discord ----------

def limpiar_discord(texto):
    """Quita cosas de Discord que no se entienden fuera: emojis custom y menciones."""
    texto = re.sub(r"<a?:(\w+):\d+>", r":\1:", texto)
    texto = re.sub(r"<@&\d+>", "@rol", texto)
    texto = re.sub(r"<@!?\d+>", "@usuario", texto)
    texto = re.sub(r"<#\d+>", "#canal", texto)
    return texto


def recortar(texto, limite):
    return texto if len(texto) <= limite else texto[:limite - 1] + "…"


def quitar_markdown(texto):
    """Texto limpio, sin símbolos de formato. Es el que se manda a traducir."""
    texto = re.sub(r"```(?:\w+\n)?(.*?)```", r"\1", texto, flags=re.S)
    texto = re.sub(r"`([^`\n]+)`", r"\1", texto)
    texto = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", r"\1", texto)
    texto = re.sub(r"\*\*\*(.+?)\*\*\*", r"\1", texto, flags=re.S)
    texto = re.sub(r"\*\*(.+?)\*\*", r"\1", texto, flags=re.S)
    texto = re.sub(r"__(.+?)__", r"\1", texto, flags=re.S)
    texto = re.sub(r"~~(.+?)~~", r"\1", texto, flags=re.S)
    texto = re.sub(r"\|\|(.+?)\|\|", r"\1", texto, flags=re.S)
    texto = re.sub(r"\*(?!\s)(.+?)(?<!\s)\*", r"\1", texto)
    texto = re.sub(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", r"\1", texto)
    texto = re.sub(r"^#{1,3}\s+", "", texto, flags=re.M)
    texto = re.sub(r"^>\s?", "", texto, flags=re.M)
    return texto


def markdown_a_html(texto):
    """Convierte el formato de Discord a las etiquetas HTML que entiende Telegram."""
    piezas = []  # trozos ya convertidos que no deben tocarse (código y enlaces)

    def guardar(contenido_html):
        piezas.append(contenido_html)
        return f"\x00{len(piezas) - 1}\x00"

    # 1) Bloques de código y código en línea
    texto = re.sub(
        r"```(?:\w+\n)?(.*?)```",
        lambda m: guardar("<pre>" + html.escape(m.group(1).strip("\n"), quote=False) + "</pre>"),
        texto, flags=re.S)
    texto = re.sub(
        r"`([^`\n]+)`",
        lambda m: guardar("<code>" + html.escape(m.group(1), quote=False) + "</code>"),
        texto)

    # 2) Enlaces [texto](url)
    def enlace(m):
        url = html.escape(m.group(2).replace('"', "%22"), quote=False)
        return guardar(f'<a href="{url}">{html.escape(m.group(1), quote=False)}</a>')
    texto = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", enlace, texto)

    # 3) Escapar el resto para que < > & no rompan Telegram
    texto = html.escape(texto, quote=False)

    # 4) Formato (de más específico a menos)
    texto = re.sub(r"\*\*\*(.+?)\*\*\*", r"<b><i>\1</i></b>", texto, flags=re.S)
    texto = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", texto, flags=re.S)
    texto = re.sub(r"__(.+?)__", r"<u>\1</u>", texto, flags=re.S)
    texto = re.sub(r"~~(.+?)~~", r"<s>\1</s>", texto, flags=re.S)
    texto = re.sub(r"\|\|(.+?)\|\|", r"<tg-spoiler>\1</tg-spoiler>", texto, flags=re.S)
    texto = re.sub(r"\*(?!\s)(.+?)(?<!\s)\*", r"<i>\1</i>", texto)
    texto = re.sub(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", r"<i>\1</i>", texto)
    texto = re.sub(r"^#{1,3}\s+(.+)$", r"<b>\1</b>", texto, flags=re.M)
    texto = re.sub(r"^&gt;\s?", "", texto, flags=re.M)

    # 5) Devolver el código y los enlaces guardados
    return re.sub(r"\x00(\d+)\x00", lambda m: piezas[int(m.group(1))], texto)


def quitar_html(texto):
    """Plan B: deja el texto sin etiquetas, por si Telegram rechaza el formato."""
    return html.unescape(re.sub(r"<[^>]+>", "", texto))


# ---------- Traducción (3 métodos en cadena) ----------

def dividir(texto, limite):
    """Parte el texto en trozos de máximo 'limite' caracteres, respetando líneas."""
    trozos, actual = [], ""
    for linea in texto.split("\n"):
        while len(linea) > limite:
            corte = linea.rfind(" ", 0, limite)
            if corte <= 0:
                corte = limite
            pieza, linea = linea[:corte], linea[corte:].lstrip()
            if actual:
                trozos.append(actual)
                actual = ""
            trozos.append(pieza)
        if actual and len(actual) + 1 + len(linea) > limite:
            trozos.append(actual)
            actual = linea
        else:
            actual = f"{actual}\n{linea}" if actual else linea
    if actual:
        trozos.append(actual)
    return trozos


def _traducir_google_directo(texto):
    """Método 1: endpoint público de Google. Devuelve (traducción, idioma_detectado)."""
    partes, idioma = [], None
    for trozo in dividir(texto, 1800):
        r = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": IDIOMA_ORIGEN, "tl": "es", "dt": "t", "q": trozo},
            headers=HEADERS_WEB, timeout=TIMEOUT)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        datos = r.json()
        partes.append("".join(seg[0] for seg in datos[0] if seg and seg[0]))
        if idioma is None and len(datos) > 2 and isinstance(datos[2], str):
            idioma = datos[2]
    return "\n".join(partes), idioma


def _traducir_deep_translator(texto):
    """Método 2: la librería deep-translator (la que usabas)."""
    partes = []
    for trozo in dividir(texto, 4000):
        res = GoogleTranslator(source=IDIOMA_ORIGEN, target="es").translate(trozo)
        if not res:
            raise RuntimeError("respuesta vacía")
        partes.append(res)
    return "\n".join(partes), None


def _traducir_mymemory(texto):
    """Método 3: API gratuita MyMemory (límite ~500 caracteres por petición)."""
    origen = "en" if IDIOMA_ORIGEN == "auto" else IDIOMA_ORIGEN
    partes = []
    for trozo in dividir(texto, 400):
        r = requests.get(
            "https://api.mymemory.translated.net/get",
            params={"q": trozo, "langpair": f"{origen}|es"},
            headers=HEADERS_WEB, timeout=TIMEOUT)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        datos = r.json()
        res = (datos.get("responseData") or {}).get("translatedText") or ""
        if str(datos.get("responseStatus")) != "200" or not res or "MYMEMORY WARNING" in res.upper():
            raise RuntimeError("MyMemory no devolvió traducción (¿cuota agotada?)")
        partes.append(html.unescape(res))
    return "\n".join(partes), None


METODOS_TRADUCCION = [
    ("Google directo", _traducir_google_directo),
    ("deep-translator", _traducir_deep_translator),
    ("MyMemory", _traducir_mymemory),
]


def traducir(texto):
    """
    Devuelve (traducción, estado). Estados:
      "ok"    -> se tradujo bien
      "igual" -> ya estaba en español (no hace falta traducir)
      "fallo" -> ningún método funcionó
    """
    if not texto.strip():
        return None, "igual"

    for nombre, funcion in METODOS_TRADUCCION:
        try:
            resultado, idioma = funcion(texto)
        except Exception as e:
            # No imprimimos el mensaje completo de requests: trae la URL con el texto
            detalle = str(e)[:150] if isinstance(e, RuntimeError) else ""
            print(f"Traducción [{nombre}] falló: {type(e).__name__} {detalle}".strip())
            continue

        if not resultado or not resultado.strip():
            print(f"Traducción [{nombre}] devolvió vacío")
            continue

        if (idioma and idioma.lower().startswith("es")) or \
                resultado.strip().lower() == texto.strip().lower():
            if LOG_TRADUCCION_OK:
                print(f"Traducción [{nombre}]: el texto ya estaba en español")
            return None, "igual"

        if LOG_TRADUCCION_OK:
            print(f"Traducción [{nombre}]: OK")
        return resultado, "ok"

    print("Traducción: fallaron todos los métodos")
    return None, "fallo"


def probar_traduccion():
    """Modo de prueba: prueba cada método por separado y muestra el resultado."""
    muestra = "Hello! The new season starts tomorrow. Get ready for new rewards."
    print(f"Texto de prueba: {muestra}\n")
    funcionaron = 0
    for nombre, funcion in METODOS_TRADUCCION:
        try:
            resultado, idioma = funcion(muestra)
            print(f"[{nombre}] OK (idioma detectado: {idioma}) -> {resultado}")
            funcionaron += 1
        except Exception as e:
            detalle = str(e)[:150] if isinstance(e, RuntimeError) else ""
            print(f"[{nombre}] FALLÓ: {type(e).__name__} {detalle}".strip())
    if funcionaron == 0:
        raise SystemExit("Ningún método de traducción funciona desde este servidor")
    print(f"\n{funcionaron} de {len(METODOS_TRADUCCION)} métodos funcionan")


# ---------- Textos del mensaje ----------

def extraer_textos(msg):
    """Devuelve (texto_plano, texto_html). El plano se traduce, el html se envía."""
    partes = []  # (texto_original_de_discord, es_titulo)

    contenido = limpiar_discord(msg.get("content", "")).strip()
    if contenido:
        partes.append((contenido, False))

    for emb in msg.get("embeds", []):
        titulo = limpiar_discord(emb.get("title", "") or "").strip()
        descripcion = limpiar_discord(emb.get("description", "") or "").strip()
        if titulo:
            partes.append((titulo, True))
        if descripcion:
            partes.append((descripcion, False))

    plano, con_html = [], []
    restante = MAX_TEXTO
    for original, es_titulo in partes:
        if restante <= 0:
            break
        original = recortar(original, restante)
        restante -= len(original)

        plano.append(quitar_markdown(original))
        convertido = markdown_a_html(original)
        con_html.append(f"<b>{convertido}</b>" if es_titulo else convertido)

    return "\n".join(plano), "\n".join(con_html)


def construir_texto_final(texto_plano, texto_html):
    if not texto_plano.strip():
        return texto_html

    traduccion, estado = traducir(texto_plano)
    if estado == "ok":
        traduccion = html.escape(recortar(traduccion, MAX_TEXTO), quote=False)
        return f"{texto_html}\n\n🈳 <b>Traducción:</b>\n{traduccion}"
    if estado == "fallo" and AVISAR_FALLO_TRADUCCION:
        return f"{texto_html}\n\n⚠️ <i>Traducción no disponible</i>"
    return texto_html


# ---------- Medios: detectar ----------

def extraer_medios(msg):
    medios = []
    vistos = set()

    def agregar(tipo, url):
        if url and url not in vistos:
            vistos.add(url)
            medios.append((tipo, url))

    for emb in msg.get("embeds", []):
        if "image" in emb and "url" in emb["image"]:
            agregar("photo", emb["image"]["url"])
        elif "thumbnail" in emb and "url" in emb["thumbnail"]:
            agregar("photo", emb["thumbnail"]["url"])

        # Solo videos que sean archivos reales (no YouTube, etc.)
        url_video = emb.get("video", {}).get("url", "")
        if url_video.lower().split("?")[0].endswith(EXTENSIONES_VIDEO):
            agregar("video", url_video)

    for att in msg.get("attachments", []):
        content_type = att.get("content_type", "") or ""
        url_att = att.get("url", "")
        url_limpia = url_att.lower().split("?")[0]

        if "video" in content_type or url_limpia.endswith(EXTENSIONES_VIDEO):
            agregar("video", url_att)
        elif "image" in content_type or url_limpia.endswith(EXTENSIONES_IMAGEN):
            agregar("photo", url_att)

    return medios


# ---------- Medios: descargar y preparar ----------

def descargar(url):
    """Descarga un archivo a memoria. Devuelve bytes o None si falla."""
    try:
        with requests.get(url, headers=HEADERS_WEB, timeout=TIMEOUT_ARCHIVOS, stream=True) as r:
            if r.status_code != 200:
                print(f"Descarga falló: HTTP {r.status_code}")
                return None
            if int(r.headers.get("Content-Length") or 0) > MAX_ARCHIVO:
                print("Descarga omitida: archivo mayor de 50 MB")
                return None
            datos = bytearray()
            for trozo in r.iter_content(65536):
                datos.extend(trozo)
                if len(datos) > MAX_ARCHIVO:
                    print("Descarga cortada: archivo mayor de 50 MB")
                    return None
            return bytes(datos)
    except requests.RequestException as e:
        print(f"Descarga falló: {type(e).__name__}")
        return None


def preparar_foto(datos):
    """Deja la imagen apta para Telegram. Devuelve (nombre, bytes) o None."""
    if Image is None:
        return ("foto.jpg", datos) if len(datos) <= LIMITE_FOTO else None
    try:
        img = Image.open(io.BytesIO(datos))
        formato = (img.format or "").upper()
        ancho, alto = img.size

        # Si ya cumple los límites de Telegram, se sube tal cual
        if formato in ("JPEG", "PNG", "WEBP") and len(datos) <= LIMITE_FOTO and ancho + alto <= 9000:
            return (f"foto.{formato.lower()}", datos)

        # Si no, se reduce y se convierte a JPG
        img.thumbnail((LADO_MAX_FOTO, LADO_MAX_FOTO))
        if img.mode != "RGB":
            img = img.convert("RGB")
        salida = io.BytesIO()
        img.save(salida, "JPEG", quality=88, optimize=True)
        print(f"Imagen reducida: {len(datos) // 1024} KB -> {len(salida.getvalue()) // 1024} KB")
        return ("foto.jpg", salida.getvalue())
    except Exception as e:
        print(f"No se pudo procesar la imagen: {type(e).__name__}")
        return None


def preparar_archivo(tipo, url, indice):
    """Descarga y prepara un medio. Devuelve (nombre, bytes) o None."""
    datos = descargar(url)
    if datos is None:
        return None
    if tipo == "photo":
        return preparar_foto(datos)
    return (f"video{indice}.mp4", datos)


# ---------- Telegram ----------

def _sin_formato(data):
    """Copia de los datos sin HTML (plan B si Telegram no entiende las etiquetas)."""
    nuevo = dict(data)
    nuevo.pop("parse_mode", None)
    for clave in ("text", "caption"):
        if clave in nuevo:
            nuevo[clave] = quitar_html(nuevo[clave])
    if isinstance(nuevo.get("media"), list):
        items = []
        for item in nuevo["media"]:
            item = {k: v for k, v in item.items() if k != "parse_mode"}
            if "caption" in item:
                item["caption"] = quitar_html(item["caption"])
            items.append(item)
        nuevo["media"] = items
    return nuevo


def telegram(metodo, data, archivos=None):
    """
    Llama a la API de Telegram. Devuelve True si salió bien.
    Si se pasan 'archivos', se suben directamente (en vez de usar enlaces).
    """
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{metodo}"
    for _ in range(4):
        try:
            if archivos:
                envio = dict(data)
                if isinstance(envio.get("media"), list):
                    envio["media"] = json.dumps(envio["media"])
                resp = requests.post(url, data=envio, files=archivos, timeout=TIMEOUT_ARCHIVOS)
            else:
                resp = requests.post(url, json=data, timeout=TIMEOUT)
        except requests.RequestException as e:
            # OJO: no imprimir 'e', trae la URL con el token
            print(f"Error de red en {metodo}: {type(e).__name__}")
            time.sleep(2)
            continue

        if resp.status_code == 200:
            return True
        if resp.status_code == 429:
            espera = resp.json().get("parameters", {}).get("retry_after", 5)
            print(f"Rate limit, esperando {espera}s")
            time.sleep(min(espera, 30))
            continue
        if resp.status_code == 400 and "parse entities" in resp.text:
            print("Formato HTML rechazado, reenviando sin formato")
            data = _sin_formato(data)
            continue

        print(f"Telegram {metodo} falló: {resp.status_code} {resp.text[:300]}")
        return False
    return False


def enviar_texto(texto):
    return telegram("sendMessage", {
        "chat_id": CHAT_ID,
        "text": texto,
        "parse_mode": "HTML",
    })


def enviar_por_url(caption, medios):
    """Telegram descarga los archivos desde el enlace (rápido, pero con límites)."""
    if len(medios) == 1:
        tipo, url = medios[0]
        data = {"chat_id": CHAT_ID, tipo: url}
        if caption:
            data["caption"] = caption
            data["parse_mode"] = "HTML"
        return telegram("sendVideo" if tipo == "video" else "sendPhoto", data)

    payload = []
    for i, (tipo, url) in enumerate(medios):
        item = {"type": tipo, "media": url}
        if i == 0 and caption:
            item["caption"] = caption
            item["parse_mode"] = "HTML"
        payload.append(item)
    return telegram("sendMediaGroup", {"chat_id": CHAT_ID, "media": payload})


def subir_medios(caption, medios):
    """El bot descarga los archivos y los sube él mismo a Telegram."""
    archivos = {}
    items = []
    for i, (tipo, url) in enumerate(medios):
        listo = preparar_archivo(tipo, url, i)
        if listo is None:
            return False
        clave = f"f{i}"
        archivos[clave] = listo
        item = {"type": tipo, "media": f"attach://{clave}"}
        if i == 0 and caption:
            item["caption"] = caption
            item["parse_mode"] = "HTML"
        items.append(item)

    if len(items) == 1:
        tipo = items[0]["type"]
        data = {"chat_id": CHAT_ID}
        if caption:
            data["caption"] = caption
            data["parse_mode"] = "HTML"
        return telegram("sendVideo" if tipo == "video" else "sendPhoto",
                        data, {tipo: archivos["f0"]})

    return telegram("sendMediaGroup", {"chat_id": CHAT_ID, "media": items}, archivos)


def enviar_medios(texto, medios):
    medios = medios[:10]
    cabe = len(texto) <= LIMITE_CAPTION
    caption = texto if cabe else ""

    if SUBIR_PRIMERO:
        # Intento 1: descargar y subir. Intento 2: por enlace (respaldo)
        ok = subir_medios(caption, medios)
        if ok:
            print("Subida directa: OK")
        else:
            print("Subida directa falló, probando por enlace")
            ok = enviar_por_url(caption, medios)
    else:
        ok = enviar_por_url(caption, medios)
        if not ok:
            print("Envío por enlace falló, descargando y subiendo los archivos")
            ok = subir_medios(caption, medios)
            if ok:
                print("Subida directa: OK")

    if ok:
        if texto and not cabe:
            if not enviar_texto(texto):
                print("Aviso: el media se envió pero el texto largo falló")
        return True

    # Intento 3 (varios archivos): uno por uno, para que uno malo no arrastre a los demás
    if len(medios) > 1:
        print("Probando archivo por archivo")
        texto_enviado = bool(texto) and enviar_texto(texto)
        fallidos = [m for m in medios if not subir_medios("", [m])]
        enlaces_enviados = True
        if fallidos:
            enlaces = "\n".join(html.escape(url, quote=False) for _, url in fallidos)
            enlaces_enviados = enviar_texto(f"⚠️ No se pudieron adjuntar:\n{enlaces}")
        return texto_enviado or len(fallidos) < len(medios) or enlaces_enviados

    # Último recurso (un solo archivo): texto + enlace
    enlaces = "\n".join(html.escape(url, quote=False) for _, url in medios)
    return enviar_texto(f"{texto}\n\n{enlaces}".strip())


# ---------- Discord ----------

def obtener_mensajes_discord():
    headers = {"Authorization": f"Bot {DISCORD_BOT_TOKEN}"}
    url = (f"https://discord.com/api/v10/channels/{DISCORD_CHANNEL_ID}"
           f"/messages?limit={MENSAJES_A_LEER}")
    try:
        res = requests.get(url, headers=headers, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise SystemExit(f"Error de red al leer Discord: {type(e).__name__}")

    if res.status_code != 200:
        # Sale en rojo en Actions y GitHub te avisa por correo
        raise SystemExit(f"Error al leer Discord: {res.status_code}")
    return res.json()


# ---------- Principal ----------

def procesar():
    if not all([DISCORD_BOT_TOKEN, TELEGRAM_TOKEN, CHAT_ID]):
        raise SystemExit("Faltan variables de entorno (DISCORD_BOT_TOKEN, TELEGRAM_TOKEN, CHAT_ID)")

    historial = cargar_historial()
    mensajes = obtener_mensajes_discord()

    # Primera ejecución sin historial: no inundar el chat con mensajes viejos
    if not historial:
        mensajes = mensajes[:10]

    try:
        for msg in reversed(mensajes):  # de más viejo a más nuevo
            msg_id = msg.get("id")
            if msg_id in historial:
                continue

            texto_plano, texto_html = extraer_textos(msg)
            medios = extraer_medios(msg)

            if not texto_plano.strip() and not medios:
                historial.add(msg_id)  # mensaje vacío, no volver a mirarlo
                continue

            texto_final = construir_texto_final(texto_plano, texto_html)

            if medios:
                ok = enviar_medios(texto_final, medios)
            else:
                ok = enviar_texto(texto_final)

            if ok:
                historial.add(msg_id)
            time.sleep(1)
    finally:
        guardar_historial(historial)


if __name__ == "__main__":
    if os.environ.get("TEST_TRADUCCION") == "true":
        probar_traduccion()
    else:
        procesar()
