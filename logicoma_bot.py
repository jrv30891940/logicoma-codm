import os
import re
import json
import requests

# Variables de Entorno desde GitHub Secrets
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")
DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN")

# ID de TU canal personal (#🔧-bot-logs)
DISCORD_CHANNEL_ID = "1363273637091606568"

HISTORIAL_FILE = "historial.json"

def enviar_telegram(texto):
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
        print("No se encontró DISCORD_BOT_TOKEN en los Secrets.")
        return

    url = f"https://discord.com/api/v10/channels/{DISCORD_CHANNEL_ID}/messages?limit=5"
    headers = {
        "Authorization": f"Bot {DISCORD_BOT_TOKEN}"
    }

    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            mensajes = res.json()
            # Procesar mensajes del más viejo al más nuevo
            for msg in reversed(mensajes):
                msg_id = msg.get("id")
                contenido = msg.get("content", "")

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
                    else:
                        if contenido.strip():
                            resumen = contenido[:500] + ("..." if len(contenido) > 500 else "")
                            text_msg = (
                                f"📰 *[Logicoma: CODM Leaks & Intel]*\n\n"
                                f"{resumen}\n\n"
                                f"📡 *Fuente: Leakers on Duty (#🔧-bot-logs)*"
                            )
                            enviar_telegram(text_msg)
        else:
            print(f"Error Discord API ({res.status_code}): {res.text}")
    except Exception as e:
        print(f"Error conectando a Discord: {e}")

def rastrear_reddit(historial):
    try:
        url_reddit = "https://www.reddit.com/r/CallOfDutyMobile/new.json?limit=10"
        headers = {'User-Agent': 'Mozilla/5.0 (Android; Mobile)'}
        res = requests.get(url_reddit, headers=headers, timeout=10)
        if res.status_code == 200:
            for item in res.json().get("data", {}).get("children", []):
                post_id = item.get("data", {}).get("id")
                texto = item.get("data", {}).get("selftext", "") + " " + item.get("data", {}).get("title", "")
                
                if post_id and post_id not in historial:
                    codigos = extraer_codigos(texto)
                    if codigos:
                        historial.append(post_id)
                        for codigo in codigos:
                            if codigo not in historial:
                                historial.append(codigo)
                                msg = (
                                    f"🤖 *[Logicoma: Unidades de Apoyo]*\n\n"
                                    f"🔥 ¡Nuevo código detectado en Reddit!\n\n"
                                    f"Código: `{codigo}`\n\n"
                                    f"🔗 [Ir al Centro de Canje Oficial](https://www.callofduty.com/redemption)"
                                )
                                enviar_telegram(msg)
    except Exception as e:
        print(f"Error en Reddit: {e}")

def ejecutar_rastreo():
    historial = cargar_historial()
    rastrear_discord(historial)
    rastrear_reddit(historial)
    guardar_historial(historial)

if __name__ == "__main__":
    ejecutar_rastreo()
