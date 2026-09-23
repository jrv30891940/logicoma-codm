import os
import requests
import urllib.parse

DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN")
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")
DISCORD_CHANNEL_ID = "1363273637091606568"

HISTORIAL_FILE = "mensajes_enviados.txt"

def traducir_a_espanol(texto):
    if not texto.strip():
        return texto
    try:
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=es&dt=t&q={urllib.parse.quote(texto)}"
        res = requests.get(url)
        if res.status_code == 200:
            data = res.json()
            # Reconstruye el texto traducido por bloques
            texto_traducido = "".join([bloque[0] for bloque[0] in data[0] if bloque[0]])
            return texto_traducido
    except Exception as e:
        print(f"Error al traducir: {e}")
    return texto  # Si falla la traducción, retorna el texto original

def cargar_historial():
    if os.path.exists(HISTORIAL_FILE):
        with open(HISTORIAL_FILE, "r") as f:
            return set(f.read().splitlines())
    return set()

def guardar_historial(ids):
    with open(HISTORIAL_FILE, "w") as f:
        for msg_id in ids:
            f.write(f"{msg_id}\n")

def enviar_a_telegram(texto, imagen_url=None):
    if imagen_url:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendPhoto"
        data = {
            "chat_id": CHAT_ID,
            "photo": imagen_url,
            "caption": texto[:1024],
            "parse_mode": "HTML"
        }
    else:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        data = {
            "chat_id": CHAT_ID,
            "text": texto,
            "parse_mode": "HTML"
        }
    
    resp = requests.post(url, json=data)
    print(f"Status Code Telegram: {resp.status_code}")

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

def procesar():
    historial = cargar_historial()
    mensajes = obtener_mensajes_discord()
    
    for msg in reversed(mensajes):
        msg_id = msg.get("id")
        if msg_id in historial:
            continue

        contenido = msg.get("content", "")
        imagen_url = None

        # 1. Buscar en Embeds
        embeds = msg.get("embeds", [])
        if embeds:
            for emb in embeds:
                titulo = emb.get("title", "")
                descripcion = emb.get("description", "")
                if titulo:
                    contenido += f"\n<b>{titulo}</b>"
                if descripcion:
                    contenido += f"\n{descripcion}"
                
                if "image" in emb and "url" in emb["image"]:
                    imagen_url = emb["image"]["url"]
                elif "thumbnail" in emb and "url" in emb["thumbnail"]:
                    imagen_url = emb["thumbnail"]["url"]

        # 2. Buscar en Adjuntos directos
        attachments = msg.get("attachments", [])
        if attachments and not imagen_url:
            for att in attachments:
                content_type = att.get("content_type", "")
                if "image" in content_type or att.get("url", "").endswith((".png", ".jpg", ".jpeg", ".webp")):
                    imagen_url = att.get("url")
                    break

        if contenido.strip() or imagen_url:
            # Traducir el contenido extraído al español
            contenido_espanol = traducir_a_espanol(contenido.strip())
            texto_final = f"{contenido_espanol}\n\n📡 <b>Fuente: Leakers on Duty</b>"

            enviar_a_telegram(texto_final, imagen_url)
            historial.add(msg_id)

    guardar_historial(historial)

if __name__ == "__main__":
    procesar()
