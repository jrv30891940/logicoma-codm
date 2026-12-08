import os
import re
import html
import time
import requests
from deep_translator import GoogleTranslator

DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN")
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")
DISCORD_CHANNEL_ID = os.environ.get("DISCORD_CHANNEL_ID", "1363273637091606568")

HISTORIAL_FILE = "mensajes_enviados.txt"
MAX_HISTORIAL = 200          # cuántos IDs recordar
MENSAJES_A_LEER = 50         # cuántos mensajes pedir a Discord
TIMEOUT = 20                 # segundos máximos por petición
LIMITE_CAPTION = 1024        # límite de Telegram para pie de foto
MAX_TEXTO = 1800             # recorte del texto original y de la traducción

EXTENSIONES_VIDEO = (".mp4", ".mov", ".webm", ".mkv", ".avi")
EXTENSIONES_IMAGEN = (".png", ".jpg", ".jpeg", ".webp")


# ---------- Historial ----------

def cargar_historial():
    if not os.path.exists(HISTORIAL_FILE):
        return set()
    with open(HISTORIAL_FILE, "r") as f:
        return {linea.strip() for linea in f if linea.strip()}


def guardar_historial(ids):
    # Los IDs de Discord crecen con el tiempo: nos quedamos con los más recientes
    recientes = sorted(ids, key=int)[-MAX_HISTORIAL:]
    with open(HISTORIAL_FILE, "w") as f:
        for msg_id in recientes:
            f.write(f"{msg_id}\n")


# ---------- Texto y traducción ----------

def limpiar_discord(texto):
    """Quita cosas de Discord que no se entienden fuera: emojis custom y menciones."""
    texto = re.sub(r"<a?:(\w+):\d+>", r":\1:", texto)
    texto = re.sub(r"<@&\d+>", "@rol", texto)
    texto = re.sub(r"<@!?\d+>", "@usuario", texto)
    texto = re.sub(r"<#\d+>", "#canal", texto)
    return texto


def recortar(texto, limite):
    return texto if len(texto) <= limite else texto[:limite - 1] + "…"


def traducir(texto):
    if not texto.strip():
        return None
    try:
        traduccion = GoogleTranslator(source="auto", target="es").translate(texto[:4500])
    except Exception as e:
        print(f"Error al traducir: {type(e).__name__}")
        return None
    if not traduccion or traduccion.strip().lower() == texto.strip().lower():
        return None
    return traduccion


def extraer_textos(msg):
    """Devuelve (texto_plano, texto_html). El plano se traduce, el html se envía."""
    plano, con_html = [], []

    contenido = limpiar_discord(msg.get("content", "")).strip()
    if contenido:
        plano.append(contenido)
        con_html.append(html.escape(contenido))

    for emb in msg.get("embeds", []):
        titulo = limpiar_discord(emb.get("title", "")).strip()
        descripcion = limpiar_discord(emb.get("description", "")).strip()
        if titulo:
            plano.append(titulo)
            con_html.append(f"<b>{html.escape(titulo)}</b>")
        if descripcion:
            plano.append(descripcion)
            con_html.append(html.escape(descripcion))

    texto_plano = recortar("\n".join(plano), MAX_TEXTO)
    texto_html = "\n".join(con_html)
    # Si se recortó, usamos el plano escapado para no romper etiquetas
    if len(texto_html) > MAX_TEXTO * 2 or len("\n".join(plano)) > MAX_TEXTO:
        texto_html = html.escape(texto_plano)
    return texto_plano, texto_html


def construir_texto_final(texto_plano, texto_html):
    if not texto_plano:
        return ""
    traduccion = traducir(texto_plano)
    if traduccion:
        traduccion = html.escape(recortar(traduccion, MAX_TEXTO))
        return f"{texto_html}\n\n🈳 <b>Traducción:</b>\n{traduccion}"
    return texto_html


# ---------- Medios ----------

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


# ---------- Telegram ----------

def telegram(metodo, data):
    """Llama a la API de Telegram. Devuelve True si salió bien."""
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{metodo}"
    for _ in range(3):
        try:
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

        print(f"Telegram {metodo} falló: {resp.status_code} {resp.text[:300]}")
        return False
    return False


def enviar_texto(texto):
    return telegram("sendMessage", {
        "chat_id": CHAT_ID,
        "text": texto,
        "parse_mode": "HTML",
    })


def enviar_medios(texto, medios):
    cabe = len(texto) <= LIMITE_CAPTION
    caption = texto if cabe else ""

    if len(medios) == 1:
        tipo, url = medios[0]
        data = {"chat_id": CHAT_ID, tipo: url}
        if caption:
            data["caption"] = caption
            data["parse_mode"] = "HTML"
        ok = telegram("sendVideo" if tipo == "video" else "sendPhoto", data)
    else:
        payload = []
        for i, (tipo, url) in enumerate(medios[:10]):
            item = {"type": tipo, "media": url}
            if i == 0 and caption:
                item["caption"] = caption
                item["parse_mode"] = "HTML"
            payload.append(item)
        ok = telegram("sendMediaGroup", {"chat_id": CHAT_ID, "media": payload})

    if not ok:
        # Plan B: texto + enlaces de los medios
        enlaces = "\n".join(html.escape(url) for _, url in medios)
        return enviar_texto(f"{texto}\n\n{enlaces}".strip())

    if texto and not cabe:
        if not enviar_texto(texto):
            print("Aviso: el media se envió pero el texto largo falló")
    return True


# ---------- Discord ----------

def obtener_mensajes_discord():
    headers = {"Authorization": f"Bot {DISCORD_BOT_TOKEN}"}
    url = (f"https://discord.com/api/v10/channels/{DISCORD_CHANNEL_ID}"
           f"/messages?limit={MENSAJES_A_LEER}")
    try:
        res = requests.get(url, headers=headers, timeout=TIMEOUT)
    except requests.RequestException as e:
        print(f"Error de red al leer Discord: {type(e).__name__}")
        return []

    if res.status_code != 200:
        print(f"Error al leer Discord: {res.status_code}")
        return []
    return res.json()


# ---------- Principal ----------

def procesar():
    if not all([DISCORD_BOT_TOKEN, TELEGRAM_TOKEN, CHAT_ID]):
        raise SystemExit("Faltan variables de entorno (DISCORD_BOT_TOKEN, TELEGRAM_TOKEN, CHAT_ID)")

    historial = cargar_historial()
    mensajes = obtener_mensajes_discord()

    # Primera ejecución sin historial: no inundar el chat con 50 mensajes viejos
    if not historial:
        mensajes = mensajes[:10]

    try:
        for msg in reversed(mensajes):  # de más viejo a más nuevo
            msg_id = msg.get("id")
            if msg_id in historial:
                continue

            texto_plano, texto_html = extraer_textos(msg)
            medios = extraer_medios(msg)

            if not texto_plano and not medios:
                historial.add(msg_id)  # mensaje vacío, no volver a mirarlo
                continue

            texto_final = construir_texto_final(texto_plano, texto_html)

            if medios:
                ok = enviar_medios(texto_final, medios)
            else:
                ok = enviar_texto(texto_final)

            # Solo se marca como enviado si Telegram lo aceptó
            if ok:
                historial.add(msg_id)
            time.sleep(1)  # respirar entre mensajes
    finally:
        guardar_historial(historial)


if __name__ == "__main__":
    procesar()
