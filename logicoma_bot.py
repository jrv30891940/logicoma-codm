import os
import re
import json
import requests

# -------------------------------------------------------------
# CONFIGURACIÓN TÁCTICA
# -------------------------------------------------------------
TELEGRAM_TOKEN = "8665356883:AAEmLgT5lzD5bgkat2VTc7Dc5m5RxNVOouo"
CHAT_ID = "6792222202"
HISTORIAL_FILE = "codigos_vistos.json"

# -------------------------------------------------------------
# FUNCIONES AUXILIARES
# -------------------------------------------------------------
def cargar_historial():
    """Lee el registro de códigos para no duplicar alertas."""
    if os.path.exists(HISTORIAL_FILE):
        with open(HISTORIAL_FILE, "r") as f:
            return json.load(f)
    return []

def guardar_historial(historial):
    """Guarda los nuevos códigos en la memoria del bot."""
    with open(HISTORIAL_FILE, "w") as f:
        json.dump(historial, f)

def enviar_telegram(mensaje):
    """Envía la alerta al chat privado a través de Logicoma."""
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": mensaje,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    requests.post(url, json=payload)

def extraer_codigos(texto):
    """
    Filtra patrones alfanuméricos en mayúsculas típicos de CODM (10-12 caracteres).
    """
    patron = r'\b[A-Z0-9]{10,12}\b'
    posibles = re.findall(patron, texto)
    palabras_descarte = {"CALLOFDUTY", "CODMOBILE", "PROMOCODE", "ACTIVISION", "REDEMPTION"}
    return [c for c in posibles if c not in palabras_descarte]

# -------------------------------------------------------------
# RASTREO Y PROCESAMIENTO
# -------------------------------------------------------------
def ejecutar_rastreo():
    historial = cargar_historial()

        # Prueba temporal para verificar mensajes
    enviar_telegram("🤖 *[Logicoma]*\n\nPrueba de comunicación exitosa. El sistema está activo.")

    # Fuentes de monitoreo
    fuentes = [
        "https://www.reddit.com/r/CallOfDutyMobile/new.json?limit=15"
    ]
    
    headers = {'User-Agent': 'Mozilla/5.0 (Android; Mobile)'}
    
    for url in fuentes:
        try:
            res = requests.get(url, headers=headers)
            if res.status_code == 200:
                contenido = res.text
                codigos_hallados = extraer_codigos(contenido)
                
                for codigo in codigos_hallados:
                    if codigo not in historial:
                        historial.append(codigo)
                        mensaje = (
                            f"🤖 *[Logicoma: Unidades de Apoyo]*\n\n"
                            f"🔥 ¡Nuevo código detectado para CODM!\n\n"
                            f"Código: `{codigo}`\n\n"
                            f"🔗 [Ir al Centro de Canje Oficial](https://www.callofduty.com/redemption)"
                        )
                        enviar_telegram(mensaje)
                        
        except Exception as e:
            print(f"Error al analizar la fuente: {e}")
            
    guardar_historial(historial)

if __name__ == "__main__":
    ejecutar_rastreo()
