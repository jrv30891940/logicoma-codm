import os
import requests

DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN")
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")
DISCORD_CHANNEL_ID = "1363273637091606568"

HISTORIAL_FILE = "mensajes_enviados.txt"
EXTENSIONES_VIDEO = (".mp4", ".mov", ".webm", ".mkv", ".avi")
EXTENSIONES_IMAGEN = (".png", ".jpg", ".jpeg", ".webp")


def cargar_historial():
    if os.path.exists(HISTORIAL_FILE):
        with open(HISTORIAL_FILE, "r") as f:
            return set(f.read().splitlines())
    return set()


def guardar_historial(ids):
    with open(HISTORIAL_FILE, "w") as f:
        for msg_id in ids:
            f.write(f"{msg_id}\n")


def enviar_texto(texto):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    data = {
        "chat_id": CHAT_ID,
        "text": texto,
        "parse_mode": "HTML"
    }
    resp = requests.post(url, json=data)
    print(f"Status Code Telegram (texto): {resp.status_code}")
    if resp.status_code != 200:
        print(resp.text)


def enviar_media_unico(texto, imagen_url=None, video_url=None):
    if video_url:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendVideo"
        data = {
            "chat_id": CHAT_ID,
            "video": video_url,
            "caption": texto[:1024],
            "parse_mode": "HTML"
        }
    else:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendPhoto"
        data = {
            "chat_id": CHAT_ID,
            "photo": imagen_url,
            "caption": texto[:1024],
            "parse_mode": "HTML"
        }

    resp = requests.post(url, json=data)
    print(f"Status Code Telegram (media unico): {resp.status_code}")
    if resp.status_code != 200:
        print(resp.text)


def enviar_media_group(texto, medios):
    # medios: lista de tuplas (tipo, url) donde tipo es "photo" o "video"
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMediaGroup"

    media_payload = []
    for i, (tipo, media_url) in enumerate(medios[:10]):
        item = {"type": tipo, "media": media_url}
        if i == 0:
            item["caption"] = texto[:1024]
            item["parse_mode"] = "HTML"
        media_payload.append(item)

    data = {
        "chat_id": CHAT_ID,
        "media": media_payload
    }
    resp = requests.post(url, json=data)
    print(f"Status Code Telegram (media group): {resp.status_code}")
    if resp.status_code != 200:
        print(resp.text)


def obtener_mensajes_discord():
    headers = {
        "Authorization": f"Bot {DISCORD_BOT_TOKEN}"
    }
    url = f"https://discord.com/api/v10/channels/{DISCORD_CHANNEL_ID}/messages?limit=10"
    res = requests.get(url, headers=headers)

    if res.status_code != 200:
        print(f"Error al leer Discord: {res.status_code}")
        return []

    return res.json()


def extraer_medios(msg):
    """Devuelve una lista de tuplas (tipo, url) con todas las imágenes/videos del mensaje."""
    medios = []

    # 1. Embeds (títulos, descripciones, imágenes, videos)
    embeds = msg.get("embeds", [])
    for emb in embeds:
        if "image" in emb and "url" in emb["image"]:
            medios.append(("photo", emb["image"]["url"]))
        elif "thumbnail" in emb and "url" in emb["thumbnail"]:
            medios.append(("photo", emb["thumbnail"]["url"]))

        if "video" in emb and "url" in emb["video"]:
            medios.append(("video", emb["video"]["url"]))

    # 2. Attachments directos
    attachments = msg.get("attachments", [])
    for att in attachments:
        content_type = att.get("content_type", "") or ""
        url_att = att.get("url", "")

        if "video" in content_type or url_att.lower().endswith(EXTENSIONES_VIDEO):
            medios.append(("video", url_att))
        elif "image" in content_type or url_att.lower().endswith(EXTENSIONES_IMAGEN):
            medios.append(("photo", url_att))

    return medios


def construir_texto_embed(msg):
    contenido = msg.get("content", "")
    for emb in msg.get("embeds", []):
        titulo = emb.get("title", "")
        descripcion = emb.get("description", "")
        if titulo:
            contenido += f"\n<b>{titulo}</b>"
        if descripcion:
            contenido += f"\n{descripcion}"
    return contenido.strip()


def procesar():
    historial = cargar_historial()
    mensajes = obtener_mensajes_discord()

    for msg in reversed(mensajes):
        msg_id = msg.get("id")
        if msg_id in historial:
            continue

        contenido = construir_texto_embed(msg)
        medios = extraer_medios(msg)

        if not contenido and not medios:
            continue

        if len(medios) >= 2:
            enviar_media_group(contenido, medios)
        elif len(medios) == 1:
            tipo, media_url = medios[0]
            if tipo == "video":
                enviar_media_unico(contenido, video_url=media_url)
            else:
                enviar_media_unico(contenido, imagen_url=media_url)
        else:
            enviar_texto(contenido)

        historial.add(msg_id)

    guardar_historial(historial)


if __name__ == "__main__":
    procesar()
