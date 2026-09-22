import os
import re
import json
import requests

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")
DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN")

DISCORD_CHANNEL_ID = "1363273637091606568"
HISTORIAL_FILE = "historial.json"

def enviar_telegram(texto, foto_url=None):
    if foto_url:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendPhoto"
        payload = {
            "chat_id": CHAT_ID,
            "photo": foto_url,
            "caption": texto[:1024],
            "parse_mode": "Markdown"
        }
    else:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = {
            "chat_id": CHAT_ID,
            "text": texto,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True
        }
    try:
        requests.post(url, json=payload, timeout=10)
    except Exception as e:
        print(f"Error enviando a Telegram: {e}")

def cargar_historial():
    if os.path.exists(HISTORIAL_FILE):
        try:
            with open(HISTORIAL_FILE, "r") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def guardar_historial(historial):
    try:
        with open(HISTORIAL_FILE, "w") as f:
            json.dump(historial[-100:], f)
    except Exception as e:
        print(f"Error guardando historial: {e}")

def extraer_codigos(texto):
    patron = r'\b[A-Z0-9]{10,12}\b'
    posibles = re.findall(patron, texto)
    palabras_descarte = {"CALLOFDUTY", "CODMOBILE", "PROMOCODE", "ACTIVISION", "REDEMPTION"}
    return [c for c in posibles if c not in palabras_descarte]

def rastrear_discord(historial):
    if not DISCORD_BOT_TOKEN:
        print("No se encontró DISCORD_BOT_TOKEN.")
        return

    url = f"https://discord.com/api/v10/channels/{DISCORD_CHANNEL_ID}/messages?limit=5"
    headers = {"Authorization": f"Bot {DISCORD_BOT_TOKEN}"}

    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            mensajes = res.json()
            for msg in reversed(mensajes):
                msg_id = msg.get("id")
                
                # Extraer texto normal
                contenido = msg.get("content", "")
                foto_url = None

                # Extraer texto e imágenes de Embeds (retransmisiones de otros canales)
                embeds = msg.get("embeds", [])
                for embed in embeds:
                    if "title" in embed:
                        contenido += f"\n*{embed['title']}*\n"
                    if "description" in embed:
                        contenido += f"\n{embed['description']}\n"
                    if "image" in embed and "url" in embed["image"]:
                        foto_url = embed["image"]["url"]

                contenido = contenido.strip()

                if msg_id and msg_id not in historial:
                    historial.append(msg_id)
                    codigos = extraer_codigos(contenido)

                    if codigos:
                        for codigo in codigos:
                            if codigo not in historial:
                                historial.append(codigo)
                                text_msg = (
                                    f"🤖 *[Logicoma: Unidades de Apoyo]*\n\n"
                                    f"🔥 ¡Código detectado en Discord!\n\n"
                                    f"Código: `{codigo}`\n\n"
                                    f"🔗 [Ir al Centro de Canje Oficial](https://www.callofduty.com/redemption)"
                                )
                                enviar_telegram(text_msg)
                    elif contenido:
                        resumen = contenido[:900] + ("..." if len(contenido) > 900 else "")
                        text_msg = (
                            f"📰 *[Logicoma: CODM Leaks & Intel]*\n\n"
                            f"{resumen}\n\n"
                            f"📡 *Fuente: Leakers on Duty*"
                        )
                        enviar_telegram(text_msg, foto_url=foto_url)
        else:
            print(f"Error Discord API ({res.status_code}): {res.text}")
    except Exception as e:
        print(f"Error conectando a Discord: {e}")

def ejecutar_rastreo():
    historial = cargar_historial()
    rastrear_discord(historial)
    guardar_historial(historial)

if __name__ == "__main__":
    ejecutar_rastreo()
