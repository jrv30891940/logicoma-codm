import os
import re
import json
import requests

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")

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
        requests.post(url, json=payload)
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
            json.dump(historial[-100:], f)  # Guardar los últimos 100 registros
    except Exception as e:
        print(f"Error guardando historial: {e}")

def extraer_codigos(texto):
    patron = r'\b[A-Z0-9]{10,12}\b'
    posibles = re.findall(patron, texto)
    palabras_descarte = {"CALLOFDUTY", "CODMOBILE", "PROMOCODE", "ACTIVISION", "REDEMPTION"}
    return [c for c in posibles if c not in palabras_descarte]

def ejecutar_rastreo():
    historial = cargar_historial()

    # 1. FUENTE: Reddit CODM
    try:
        url_reddit = "https://www.reddit.com/r/CallOfDutyMobile/new.json?limit=15"
        headers = {'User-Agent': 'Mozilla/5.0 (Android; Mobile)'}
        res = requests.get(url_reddit, headers=headers)
        if res.status_code == 200:
            for item in res.json().get("data", {}).get("children", []):
                texto = item.get("data", {}).get("selftext", "") + " " + item.get("data", {}).get("title", "")
                codigos = extraer_codigos(texto)
                for codigo in codigos:
                    if codigo not in historial:
                        historial.append(codigo)
                        msg = (
                            f"🤖 *[Logicoma: Unidades de Apoyo]*\n\n"
                            f"🔥 ¡Nuevo código detectado para CODM!\n\n"
                            f"Código: `{codigo}`\n\n"
                            f"🔗 [Ir al Centro de Canje Oficial](https://www.callofduty.com/redemption)"
                        )
                        enviar_telegram(msg)
    except Exception as e:
        print(f"Error en Reddit: {e}")

    # 2. FUENTE: Leakers on Duty (Puente RSS/JSON)
    try:
        channel_id = "666276040976629761"
        url_discord_bridge = f"https://discord-rss.proxy.workers.dev/channel/{channel_id}"
        res_discord = requests.get(url_discord_bridge, timeout=10)
        
        if res_discord.status_code == 200:
            items = res_discord.json().get("items", [])
            for item in items[:5]:
                msg_id = item.get("id")
                contenido = item.get("content", "")
                
                if msg_id and msg_id not in historial:
                    codigos = extraer_codigos(contenido)
                    if codigos:
                        for codigo in codigos:
                            if codigo not in historial:
                                historial.append(codigo)
                                msg = (
                                    f"🤖 *[Logicoma: Unidades de Apoyo]*\n\n"
                                    f"🔥 ¡Código detectado en Discord!\n\n"
                                    f"Código: `{codigo}`\n\n"
                                    f"🔗 [Ir al Centro de Canje Oficial](https://www.callofduty.com/redemption)"
                                )
                                enviar_telegram(msg)
                    else:
                        # Si no hay código, es una noticia o leak
                        historial.append(msg_id)
                        resumen = contenido[:500] + ("..." if len(contenido) > 500 else "")
                        msg = (
                            f"📰 *[Logicoma: CODM Leaks & Intel]*\n\n"
                            f"{resumen}\n\n"
                            f"📡 *Fuente: Leakers on Duty*"
                        )
                        enviar_telegram(msg)
    except Exception as e:
        print(f"Error en puente Discord: {e}")

    guardar_historial(historial)

if __name__ == "__main__":
    ejecutar_rastreo()
