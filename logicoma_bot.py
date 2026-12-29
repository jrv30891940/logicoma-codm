#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Logicoma CODM
Lee un canal de Discord y reenvía cada mensaje nuevo a Telegram
(con formato, traducción al español, imágenes y videos).
Además publica las noticias en Cloudflare R2 para la web.
"""

import html
import io
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import boto3
import requests
from botocore.config import Config
from botocore.exceptions import ClientError
from PIL import Image, ImageOps

# ============================================================
#  AJUSTES (puedes tocar estos valores)
# ============================================================
DISCORD_CHANNEL_ID = os.environ.get("DISCORD_CHANNEL_ID", "").strip() or "1363273637091606568"
HISTORIAL_FILE = "mensajes_enviados.txt"
MAX_HISTORIAL = 200          # cuántos IDs recordar
MENSAJES_A_LEER = 50         # cuántos mensajes pedir a Discord cada vez
TIMEOUT = 20                 # segundos para peticiones normales
TIMEOUT_ARCHIVOS = 120       # segundos para subir/bajar archivos
LIMITE_CAPTION = 1024        # máximo de texto pegado a una foto/video
MAX_TEXTO = 1500             # máximo de caracteres por bloque de texto en Telegram
IDIOMA_ORIGEN = "auto"
AVISAR_FALLO_TRADUCCION = True
LOG_TRADUCCION_OK = False
SUBIR_PRIMERO = True         # el bot descarga y sube los archivos (no depende de enlaces)
MAX_ARCHIVO = 50 * 1024 * 1024   # tope de Telegram para bots
LIMITE_FOTO = 9 * 1024 * 1024
LADO_MAX_FOTO = 2560

# Web (Cloudflare R2)
MAX_NOTICIAS = 300
DIAS_VIDEO = 15
LADO_MAX_WEB = 1600
CALIDAD_WEBP = 80
CACHE_MEDIOS = "public, max-age=31536000, immutable"

# ============================================================
#  SECRETOS (vienen de GitHub Actions)
# ============================================================
DISCORD_TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.environ.get("CHAT_ID", "").strip()

R2_ACCOUNT_ID = os.environ.get("R2_ACCOUNT_ID", "").strip()
R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID", "").strip()
R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY", "").strip()
R2_BUCKET = os.environ.get("R2_BUCKET", "").strip()
WEB_ACTIVA = all([R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET])

_SECRETOS = [s for s in (DISCORD_TOKEN, TELEGRAM_TOKEN, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY) if s]


def log(*partes):
    """Imprime en el log tapando cualquier secreto por si se cuela."""
    texto = " ".join(str(p) for p in partes)
    for s in _SECRETOS:
        texto = texto.replace(s, "***")
    print(texto, flush=True)


# ============================================================
#  HISTORIAL
# ============================================================
def leer_historial():
    ids = set()
    if os.path.exists(HISTORIAL_FILE):
        with open(HISTORIAL_FILE, "r", encoding="utf-8") as f:
            for linea in f:
                linea = linea.strip()
                if linea.isdigit():
                    ids.add(int(linea))
    return ids


def guardar_historial(ids):
    ultimos = sorted(ids)[-MAX_HISTORIAL:]
    with open(HISTORIAL_FILE, "w", encoding="utf-8") as f:
        for i in ultimos:
            f.write(f"{i}\n")


# ============================================================
#  DISCORD
# ============================================================
def obtener_mensajes(limite):
    url = f"https://discord.com/api/v10/channels/{DISCORD_CHANNEL_ID}/messages"
    cabeceras = {"Authorization": f"Bot {DISCORD_TOKEN}"}
    for _ in range(3):
        try:
            r = requests.get(url, headers=cabeceras, params={"limit": limite}, timeout=TIMEOUT)
        except requests.RequestException as e:
            log(f"Discord: error de conexión ({type(e).__name__}), reintento")
            time.sleep(3)
            continue
        if r.status_code == 429:
            try:
                espera = float(r.json().get("retry_after", 5))
            except Exception:
                espera = 5
            time.sleep(min(espera, 30))
            continue
        if r.status_code == 200:
            return r.json()
        pistas = {
            401: "el token de Discord no es válido",
            403: "el bot no tiene permiso para ver ese canal (revisa Read Message History)",
            404: "no se encuentra el canal (revisa el ID)",
        }
        log(f"Discord: error HTTP {r.status_code}: {pistas.get(r.status_code, 'error desconocido')}")
        raise SystemExit(1)
    log("Discord: no se pudo obtener mensajes tras varios intentos")
    raise SystemExit(1)


# ============================================================
#  LIMPIEZA Y FORMATO DE TEXTO
# ============================================================
def _fecha_ts(m):
    try:
        d = datetime.fromtimestamp(int(m.group(1)), timezone.utc)
        return d.strftime("%d/%m/%Y %H:%M UTC")
    except Exception:
        return ""


def limpiar_discord(texto):
    """Quita emojis personalizados y menciones, y arregla marcas de Discord."""
    if not texto:
        return ""
    t = re.sub(r"<a?:\w+:\d+>", "", texto)
    t = re.sub(r"<@&\d+>|<@!?\d+>|<#\d+>", "", t)
    t = t.replace("@everyone", "").replace("@here", "")
    t = re.sub(r"<t:(\d+)(?::[a-zA-Z])?>", _fecha_ts, t)
    t = re.sub(r"<(https?://[^>\s]+)>", r"\1", t)
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def recortar(texto, limite):
    if len(texto) <= limite:
        return texto
    corte = texto[:limite]
    pos = max(corte.rfind("\n"), corte.rfind(" "))
    if pos > limite * 0.6:
        corte = corte[:pos]
    return corte.rstrip() + "…"


def markdown_a_html(texto):
    """Convierte el Markdown de Discord al HTML que entiende Telegram."""
    if not texto:
        return ""
    guardados = []

    def guardar(trozo):
        guardados.append(trozo)
        return f"\x00{len(guardados) - 1}\x00"

    t = re.sub(
        r"```(?:[a-zA-Z0-9_+-]*\n)?(.*?)```",
        lambda m: guardar("<pre>" + html.escape(m.group(1).strip("\n"), quote=False) + "</pre>"),
        texto, flags=re.S)
    t = re.sub(
        r"`([^`\n]+)`",
        lambda m: guardar("<code>" + html.escape(m.group(1), quote=False) + "</code>"), t)
    t = re.sub(
        r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)",
        lambda m: guardar('<a href="' + html.escape(m.group(2), quote=True) + '">'
                          + html.escape(m.group(1), quote=False) + "</a>"), t)
    t = re.sub(
        r"https?://[^\s<>\[\]]+",
        lambda m: guardar(html.escape(m.group(0), quote=False)), t)

    t = html.escape(t, quote=False)
    t = re.sub(r"^-#\s+", "", t, flags=re.M)
    t = re.sub(r"^#{1,3}\s+(.+)$", r"<b>\1</b>", t, flags=re.M)
    t = re.sub(r"^(?:&gt;&gt;&gt;|&gt;)\s?", "▎ ", t, flags=re.M)
    t = re.sub(r"^(\s*)[-*]\s+", r"\1• ", t, flags=re.M)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t, flags=re.S)
    t = re.sub(r"__(.+?)__", r"<u>\1</u>", t, flags=re.S)
    t = re.sub(r"~~(.+?)~~", r"<s>\1</s>", t, flags=re.S)
    t = re.sub(r"\|\|(.+?)\|\|", r"<tg-spoiler>\1</tg-spoiler>", t, flags=re.S)
    t = re.sub(r"(?<![\*\w])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\*\w])", r"<i>\1</i>", t)
    t = re.sub(r"(?<!\w)_(?!\s)([^_\n]+?)(?<!\s)_(?!\w)", r"<i>\1</i>", t)
    return re.sub(r"\x00(\d+)\x00", lambda m: guardados[int(m.group(1))], t)


def markdown_a_plano(texto):
    """Quita las marcas de Markdown (para la web)."""
    if not texto:
        return ""
    t = re.sub(r"```(?:[a-zA-Z0-9_+-]*\n)?(.*?)```", r"\1", texto, flags=re.S)
    t = re.sub(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)", r"\1: \2", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t, flags=re.S)
    t = re.sub(r"__(.+?)__", r"\1", t, flags=re.S)
    t = re.sub(r"~~(.+?)~~", r"\1", t, flags=re.S)
    t = re.sub(r"\|\|(.+?)\|\|", r"\1", t, flags=re.S)
    t = re.sub(r"`([^`\n]+)`", r"\1", t)
    t = re.sub(r"(?<![\*\w])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\*\w])", r"\1", t)
    t = re.sub(r"^-#\s+", "", t, flags=re.M)
    t = re.sub(r"^#{1,3}\s+", "", t, flags=re.M)
    return t.strip()


def html_a_plano(h):
    return html.unescape(re.sub(r"<[^>]+>", "", h))


# ============================================================
#  TRADUCCIÓN (3 métodos en cadena)
# ============================================================
def trocear(texto, limite):
    trozos, lineas, largo = [], [], 0
    for linea in texto.split("\n"):
        while len(linea) > limite:
            if lineas:
                trozos.append("\n".join(lineas))
                lineas, largo = [], 0
            trozos.append(linea[:limite])
            linea = linea[limite:]
        if lineas and largo + len(linea) + 1 > limite:
            trozos.append("\n".join(lineas))
            lineas, largo = [], 0
        lineas.append(linea)
        largo += len(linea) + 1
    if lineas:
        trozos.append("\n".join(lineas))
    return trozos


def _tr_google(texto):
    partes, idioma = [], ""
    for i, trozo in enumerate(trocear(texto, 1500)):
        r = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": IDIOMA_ORIGEN, "tl": "es", "dt": "t", "q": trozo},
            timeout=TIMEOUT)
        r.raise_for_status()
        j = r.json()
        partes.append("".join(seg[0] for seg in j[0] if seg and seg[0]))
        if i == 0 and len(j) > 2 and isinstance(j[2], str):
            idioma = j[2]
    return "\n".join(partes), idioma


def _tr_deep(texto):
    from deep_translator import GoogleTranslator
    tr = GoogleTranslator(source="auto", target="es")
    return "\n".join(tr.translate(t) or "" for t in trocear(texto, 4000)), ""


def _tr_mymemory(texto):
    origen = "en" if IDIOMA_ORIGEN == "auto" else IDIOMA_ORIGEN
    partes = []
    for trozo in trocear(texto, 450):
        r = requests.get("https://api.mymemory.translated.net/get",
                         params={"q": trozo, "langpair": f"{origen}|es"}, timeout=TIMEOUT)
        r.raise_for_status()
        res = r.json().get("responseData", {}).get("translatedText", "")
        if not res:
            raise ValueError("respuesta vacía")
        partes.append(res)
    return "\n".join(partes), ""


METODOS_TRADUCCION = [
    ("Google directo", _tr_google),
    ("deep-translator", _tr_deep),
    ("MyMemory", _tr_mymemory),
]


def traducir(texto):
    """Devuelve (texto_traducido, estado). Estado: ok, igual, fallo o vacio."""
    if not texto or not texto.strip():
        return "", "vacio"
    for nombre, funcion in METODOS_TRADUCCION:
        try:
            res, idioma = funcion(texto)
        except Exception as e:
            log(f"Traducción [{nombre}]: falló ({type(e).__name__})")
            continue
        if not res or not res.strip():
            log(f"Traducción [{nombre}]: respuesta vacía")
            continue
        if LOG_TRADUCCION_OK:
            log(f"Traducción [{nombre}]: OK")
        if idioma.lower().startswith("es") or res.strip() == texto.strip():
            return texto, "igual"
        return res, "ok"
    return "", "fallo"


def traducir_partes(partes):
    resultado, estados = [], []
    for p in partes:
        t, e1 = traducir(p["titulo"])
        x, e2 = traducir(p["texto"])
        resultado.append({"titulo": t, "texto": x})
        estados += [e1, e2]
    if "fallo" in estados:
        estado = "fallo"
    elif "ok" in estados:
        estado = "ok"
    else:
        estado = "igual"
    return resultado, estado


def probar_traduccion():
    log("=== Prueba de traducción ===")
    muestra = "Hello! This is a test of the translation system."
    for nombre, funcion in METODOS_TRADUCCION:
        try:
            res, _ = funcion(muestra)
            log(f"[{nombre}] OK -> {res}")
        except Exception as e:
            log(f"[{nombre}] FALLÓ ({type(e).__name__})")


# ============================================================
#  EXTRAER CONTENIDO DEL MENSAJE
# ============================================================
def extraer_partes(msg):
    """Divide el mensaje en partes: contenido + cada embed (título, texto, enlace)."""
    partes = []
    contenido = limpiar_discord(msg.get("content", ""))
    if contenido:
        partes.append({"titulo": "", "texto": contenido, "url": ""})
    for e in msg.get("embeds", []):
        titulo = limpiar_discord(e.get("title", "") or "")
        desc = limpiar_discord(e.get("description", "") or "")
        if titulo or desc:
            partes.append({"titulo": titulo, "texto": desc, "url": e.get("url", "") or ""})
    return partes


def listar_adjuntos(msg):
    items, vistos = [], set()

    def anadir(tipo, url, nombre, tam, mime):
        if url and url not in vistos:
            vistos.add(url)
            items.append({"tipo": tipo, "url": url, "nombre": nombre or "archivo",
                          "tam": tam or 0, "mime": mime or ""})

    for a in msg.get("attachments", []):
        ct = (a.get("content_type") or "").lower()
        if ct.startswith("image/"):
            tipo = "photo"
        elif ct.startswith("video/"):
            tipo = "video"
        else:
            tipo = "otro"
        anadir(tipo, a.get("url"), a.get("filename"), a.get("size"), ct)

    for e in msg.get("embeds", []):
        img = (e.get("image") or {}).get("url")
        if img:
            anadir("photo", img, img.split("?")[0].rsplit("/", 1)[-1], 0, "")
        elif e.get("type") == "image":
            mini = (e.get("thumbnail") or {}).get("url")
            if mini:
                anadir("photo", mini, mini.split("?")[0].rsplit("/", 1)[-1], 0, "")
    return items


def extension(nombre, defecto):
    if "." in nombre:
        e = nombre.rsplit(".", 1)[-1].lower()
        if e.isalnum() and len(e) <= 5:
            return e
    return defecto


# ============================================================
#  DESCARGA Y PREPARACIÓN DE MEDIOS
# ============================================================
class ArchivoGrande(Exception):
    pass


def descargar(url):
    ultimo = None
    for intento in range(1, 3):
        try:
            with requests.get(url, stream=True, timeout=TIMEOUT_ARCHIVOS) as r:
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}")
                total = int(r.headers.get("Content-Length") or 0)
                if total > MAX_ARCHIVO:
                    raise ArchivoGrande()
                buf = bytearray()
                for trozo in r.iter_content(262144):
                    buf.extend(trozo)
                    if len(buf) > MAX_ARCHIVO:
                        raise ArchivoGrande()
                return bytes(buf)
        except ArchivoGrande:
            raise
        except Exception as e:
            ultimo = e
            time.sleep(2)
    raise ultimo


def preparar_foto(datos, nombre):
    img = Image.open(io.BytesIO(datos))
    img.load()
    img = ImageOps.exif_transpose(img)

    # Versión para la web: WebP comprimido
    web = img.copy()
    web.thumbnail((LADO_MAX_WEB, LADO_MAX_WEB))
    web = web.convert("RGBA" if ("A" in web.mode or web.mode == "P") else "RGB")
    buf_web = io.BytesIO()
    web.save(buf_web, "WEBP", quality=CALIDAD_WEBP, method=4)

    # Versión para Telegram: original si vale, si no JPEG ajustado
    ext = extension(nombre, "jpg")
    w, h = img.size
    ratio = max(w, h) / max(1, min(w, h))
    valida = (ext in ("jpg", "jpeg", "png") and len(datos) <= LIMITE_FOTO
              and w + h <= 10000 and ratio <= 20 and max(w, h) <= LADO_MAX_FOTO)
    if valida:
        bytes_tg, nombre_tg = datos, f"foto.{ext}"
    else:
        if "A" in img.mode or img.mode == "P":
            rgba = img.convert("RGBA")
            base = Image.new("RGB", rgba.size, (255, 255, 255))
            base.paste(rgba, mask=rgba.split()[3])
        else:
            base = img.convert("RGB")
        base.thumbnail((LADO_MAX_FOTO, LADO_MAX_FOTO))
        bytes_tg = b""
        for _ in range(4):
            for calidad in (90, 80, 70):
                b = io.BytesIO()
                base.save(b, "JPEG", quality=calidad, optimize=True)
                bytes_tg = b.getvalue()
                if len(bytes_tg) <= LIMITE_FOTO:
                    break
            if len(bytes_tg) <= LIMITE_FOTO:
                break
            base = base.resize((int(base.width * 0.75), int(base.height * 0.75)))
        nombre_tg = "foto.jpg"

    return {"tipo": "photo", "bytes_tg": bytes_tg, "nombre_tg": nombre_tg,
            "bytes_web": buf_web.getvalue()}


def preparar_video(datos, item):
    ext = extension(item["nombre"], "mp4")
    mimes = {"mp4": "video/mp4", "mov": "video/quicktime", "webm": "video/webm"}
    mime = mimes.get(ext) or item["mime"] or "video/mp4"
    return {"tipo": "video", "bytes_tg": datos, "nombre_tg": f"video.{ext}",
            "ext": ext, "mime": mime}


def cargar_medios(items):
    """Descarga y prepara los archivos. Devuelve (medios_listos, items_fallidos)."""
    medios, fallos = [], []
    for it in items:
        if it["tipo"] == "otro":
            fallos.append(it)
            continue
        try:
            if it["tam"] and it["tam"] > MAX_ARCHIVO:
                raise ArchivoGrande()
            datos = descargar(it["url"])
            m = preparar_foto(datos, it["nombre"]) if it["tipo"] == "photo" else preparar_video(datos, it)
            m["url"], m["nombre"] = it["url"], it["nombre"]
            medios.append(m)
        except ArchivoGrande:
            log(f"Medios: {it['nombre']} pesa más de 50 MB, irá como enlace")
            fallos.append(it)
        except Exception as e:
            log(f"Medios: no se pudo preparar {it['nombre']} ({type(e).__name__}), irá como enlace")
            fallos.append(it)
    return medios, fallos


# ============================================================
#  TELEGRAM
# ============================================================
def tg(metodo, data=None, files=None):
    """Llama a Telegram. Devuelve (ok, descripcion_del_error)."""
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{metodo}"
    ultimo = "sin respuesta"
    for intento in range(1, 5):
        try:
            r = requests.post(url, data=data, files=files,
                              timeout=TIMEOUT_ARCHIVOS if files else TIMEOUT)
        except requests.RequestException as e:
            ultimo = f"error de conexión ({type(e).__name__})"
            log(f"Telegram {metodo}: {ultimo}, reintento {intento}/4")
            time.sleep(3 * intento)
            continue
        try:
            j = r.json()
        except ValueError:
            j = {}
        if r.status_code == 200 and j.get("ok"):
            return True, ""
        desc = j.get("description", f"HTTP {r.status_code}")
        if r.status_code == 429:
            espera = (j.get("parameters") or {}).get("retry_after", 5)
            log(f"Telegram: límite de velocidad, espero {espera}s")
            time.sleep(min(int(espera) + 1, 60))
            ultimo = desc
            continue
        if r.status_code >= 500:
            ultimo = desc
            time.sleep(3 * intento)
            continue
        log(f"Telegram {metodo}: {desc}")
        return False, desc
    return False, ultimo


def enviar_textos(mensajes):
    todo_ok = True
    for t in mensajes:
        data = {"chat_id": CHAT_ID, "text": t, "parse_mode": "HTML",
                "disable_web_page_preview": "true"}
        ok, desc = tg("sendMessage", data)
        if not ok and "parse entities" in desc.lower():
            log("Telegram: formato HTML rechazado, reenvío sin formato")
            data = {"chat_id": CHAT_ID, "text": html_a_plano(t)[:4096],
                    "disable_web_page_preview": "true"}
            ok, desc = tg("sendMessage", data)
        if not ok:
            todo_ok = False
        time.sleep(0.5)
    return todo_ok


def enviar_uno(m, caption):
    if m["tipo"] == "photo":
        metodo, campo = "sendPhoto", "photo"
    else:
        metodo, campo = "sendVideo", "video"
    data = {"chat_id": CHAT_ID}
    if m["tipo"] == "video":
        data["supports_streaming"] = "true"
    if caption:
        data["caption"] = caption
        data["parse_mode"] = "HTML"
    archivo = {campo: (m["nombre_tg"], m["bytes_tg"])}
    ok, desc = tg(metodo, data, archivo)
    if not ok and caption and "parse entities" in desc.lower():
        data.pop("parse_mode", None)
        data["caption"] = html_a_plano(caption)[:LIMITE_CAPTION]
        ok, desc = tg(metodo, data, archivo)
    if not ok and m["tipo"] == "photo":
        # Plan C: mandarla como documento (por si Telegram rechaza las medidas)
        data2 = {"chat_id": CHAT_ID}
        if caption:
            data2["caption"] = html_a_plano(caption)[:LIMITE_CAPTION]
        ok, desc = tg("sendDocument", data2, {"document": (m["nombre_tg"], m["bytes_tg"])})
    return ok


def enviar_grupo(grupo, caption):
    media, archivos = [], {}
    for i, m in enumerate(grupo):
        item = {"type": m["tipo"], "media": f"attach://f{i}"}
        if m["tipo"] == "video":
            item["supports_streaming"] = True
        if i == 0 and caption:
            item["caption"] = caption
            item["parse_mode"] = "HTML"
        media.append(item)
        archivos[f"f{i}"] = (m["nombre_tg"], m["bytes_tg"])
    data = {"chat_id": CHAT_ID, "media": json.dumps(media)}
    ok, desc = tg("sendMediaGroup", data, archivos)
    if not ok and caption and "parse entities" in desc.lower():
        media[0].pop("parse_mode", None)
        media[0]["caption"] = html_a_plano(caption)[:LIMITE_CAPTION]
        data = {"chat_id": CHAT_ID, "media": json.dumps(media)}
        ok, desc = tg("sendMediaGroup", data, archivos)
    return ok


def enviar_medios(medios, caption):
    """Devuelve (medios_que_fallaron, si_el_caption_llego)."""
    fallidos, caption_ok = [], False
    for i in range(0, len(medios), 10):
        grupo = medios[i:i + 10]
        cap = caption if i == 0 else ""
        if len(grupo) == 1:
            if enviar_uno(grupo[0], cap):
                caption_ok = caption_ok or bool(cap)
            else:
                fallidos.append(grupo[0])
        elif enviar_grupo(grupo, cap):
            caption_ok = caption_ok or bool(cap)
        else:
            log("Telegram: el álbum falló, envío los archivos uno a uno")
            for j, m in enumerate(grupo):
                c = cap if j == 0 else ""
                if enviar_uno(m, c):
                    caption_ok = caption_ok or bool(c)
                else:
                    fallidos.append(m)
        time.sleep(1)
    return fallidos, caption_ok


# ============================================================
#  CONSTRUIR EL TEXTO FINAL
# ============================================================
def bloque_html(titulo, texto, url=""):
    trozos = []
    if titulo:
        t = f"<b>{html.escape(titulo, quote=False)}</b>"
        if url:
            t = f'<a href="{html.escape(url, quote=True)}">{t}</a>'
        trozos.append(t)
    if texto:
        trozos.append(markdown_a_html(recortar(texto, MAX_TEXTO)))
    return "\n".join(trozos)


def bloque_no_adjuntos(items):
    lineas = []
    for it in items:
        nombre = html.escape(it["nombre"], quote=False)
        url = html.escape(it["url"], quote=True)
        lineas.append(f'📎 <a href="{url}">{nombre}</a>')
    return "⚠️ <b>No se pudieron adjuntar:</b>\n" + "\n".join(lineas)


def construir_bloques(partes, trad, estado, fallos):
    bloques = []
    for p in partes:
        b = bloque_html(p["titulo"], p["texto"], p["url"])
        if b:
            bloques.append(b)
    if estado == "ok":
        bloques.append("🈳 <b>Traducción:</b>")
        for p, t in zip(partes, trad):
            b = bloque_html(t["titulo"], t["texto"], p["url"])
            if b:
                bloques.append(b)
    elif estado == "fallo" and AVISAR_FALLO_TRADUCCION:
        bloques.append("⚠️ <i>No se pudo traducir este mensaje.</i>")
    if fallos:
        bloques.append(bloque_no_adjuntos(fallos))
    return bloques


def dividir_html(bloques, limite=4096):
    """Junta bloques completos en mensajes de hasta 4096 caracteres."""
    mensajes, actual = [], ""
    for b in bloques:
        if len(b) > limite:
            b = html.escape(html_a_plano(b)[:limite - 10], quote=False) + "…"
        if actual and len(actual) + 2 + len(b) > limite:
            mensajes.append(actual)
            actual = b
        else:
            actual = f"{actual}\n\n{b}" if actual else b
    if actual:
        mensajes.append(actual)
    return mensajes


# ============================================================
#  CLOUDFLARE R2 (la web)
# ============================================================
_s3 = None


def r2():
    global _s3
    if _s3 is None:
        _s3 = boto3.client(
            "s3",
            endpoint_url=f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
            aws_access_key_id=R2_ACCESS_KEY_ID,
            aws_secret_access_key=R2_SECRET_ACCESS_KEY,
            region_name="auto",
            config=Config(
                signature_version="s3v4",
                retries={"max_attempts": 3, "mode": "standard"},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )
    return _s3


def r2_subir(clave, cuerpo, tipo, cache):
    r2().put_object(Bucket=R2_BUCKET, Key=clave, Body=cuerpo,
                    ContentType=tipo, CacheControl=cache)


def r2_borrar(clave):
    r2().delete_object(Bucket=R2_BUCKET, Key=clave)


def cargar_web():
    """Lee noticias.json. Si no se puede leer (y no es que no exista), se detiene."""
    try:
        obj = r2().get_object(Bucket=R2_BUCKET, Key="noticias.json")
        datos = json.loads(obj["Body"].read().decode("utf-8"))
        if not isinstance(datos.get("noticias"), list):
            raise ValueError("formato inesperado")
        return datos
    except ClientError as e:
        codigo = e.response.get("Error", {}).get("Code", "")
        if codigo in ("NoSuchKey", "404", "NotFound"):
            log("Web: noticias.json todavía no existe, se creará")
            return {"actualizado": "", "dias_video": DIAS_VIDEO, "noticias": []}
        log(f"Web: no se pudo leer noticias.json (código {codigo}). "
            "Me detengo para no borrar nada. Revisa los secretos R2 y el nombre del bucket.")
        raise SystemExit(1)
    except Exception as e:
        log(f"Web: noticias.json no se pudo leer ({type(e).__name__}). Me detengo para no borrar nada.")
        raise SystemExit(1)


def mantener_web(datos):
    """Caduca videos viejos y recorta a MAX_NOTICIAS. Devuelve True si cambió algo."""
    cambio = False
    ahora = datetime.now(timezone.utc)

    for n in datos["noticias"]:
        for m in n.get("medios", []):
            if m.get("tipo") == "video" and m.get("archivo") and m.get("expira"):
                try:
                    exp = datetime.fromisoformat(m["expira"])
                except ValueError:
                    continue
                if exp.tzinfo is None:
                    exp = exp.replace(tzinfo=timezone.utc)
                if exp <= ahora:
                    try:
                        r2_borrar(m["archivo"])
                    except Exception as e:
                        log(f"Web: no se pudo borrar {m['archivo']} ({type(e).__name__})")
                        continue
                    m.pop("archivo", None)
                    m.pop("expira", None)
                    m["expirado"] = True
                    cambio = True
                    log("Web: video caducado y borrado")

    datos["noticias"].sort(key=lambda n: int(n["id"]), reverse=True)
    if len(datos["noticias"]) > MAX_NOTICIAS:
        for n in datos["noticias"][MAX_NOTICIAS:]:
            for m in n.get("medios", []):
                if m.get("archivo"):
                    try:
                        r2_borrar(m["archivo"])
                    except Exception as e:
                        log(f"Web: no se pudo borrar {m['archivo']} ({type(e).__name__})")
        datos["noticias"] = datos["noticias"][:MAX_NOTICIAS]
        cambio = True
    return cambio


def publicar_web(datos, registro=None):
    if registro is not None:
        datos["noticias"] = [n for n in datos["noticias"] if n["id"] != registro["id"]]
        datos["noticias"].append(registro)
    cambio = mantener_web(datos) or registro is not None
    if not cambio:
        return True
    datos["actualizado"] = datetime.now(timezone.utc).isoformat()
    datos["dias_video"] = DIAS_VIDEO
    try:
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        r2_subir("noticias.json", cuerpo, "application/json; charset=utf-8", "public, max-age=60")
        log(f"Web: noticias.json actualizado ({len(datos['noticias'])} noticias)")
        return True
    except Exception as e:
        log(f"Web: no se pudo subir noticias.json ({type(e).__name__})")
        return False


def componer(lista):
    """Junta título principal + textos de las partes. Devuelve (titulo, texto)."""
    titulo, idx = "", -1
    for i, p in enumerate(lista):
        if p["titulo"]:
            titulo, idx = p["titulo"], i
            break
    trozos = []
    for i, p in enumerate(lista):
        lineas = []
        if p["titulo"] and i != idx:
            lineas.append(p["titulo"])
        if p["texto"]:
            lineas.append(markdown_a_plano(p["texto"]))
        if lineas:
            trozos.append("\n".join(lineas))
    return titulo, "\n\n".join(trozos)


def detectar_fuente(enlace, titulo, texto):
    """Clasifica la fuente del mensaje para que la web pueda filtrarla."""
    todo = f"{enlace} {titulo} {texto}".lower()
    if any(k in todo for k in ("youtube.com", "youtu.be", "youtube")):
        return "youtube"
    if any(k in todo for k in ("bilibili.com", "b23.tv", "bilibili")):
        return "bilibili"
    if any(k in todo for k in ("x.com/", "twitter.com", "twttr", "vía x")):
        return "x"
    if any(k in todo for k in ("callofduty.com", "activision.com", "codm oficial", "official", "oficial")):
        return "oficial"
    return "discord"


def crear_registro_web(msg, partes, trad, estado, medios):
    id_msg = str(msg["id"])
    titulo, texto = componer(partes)
    titulo_es, texto_es = ("", "")
    if estado == "ok":
        titulo_es, texto_es = componer(trad)

    enlace = ""
    for e in msg.get("embeds", []):
        if e.get("url"):
            enlace = e["url"]
            break

    registro_medios = []
    caducidad = (datetime.now(timezone.utc) + timedelta(days=DIAS_VIDEO)).isoformat()
    for i, m in enumerate(medios):
        try:
            if m["tipo"] == "photo":
                clave = f"img/{id_msg}_{i}.webp"
                r2_subir(clave, m["bytes_web"], "image/webp", CACHE_MEDIOS)
                registro_medios.append({"tipo": "photo", "archivo": clave})
            else:
                clave = f"videos/{id_msg}_{i}.{m['ext']}"
                r2_subir(clave, m["bytes_tg"], m["mime"], CACHE_MEDIOS)
                registro_medios.append({"tipo": "video", "archivo": clave, "expira": caducidad})
        except Exception as e:
            log(f"Web: no se pudo subir un archivo ({type(e).__name__})")

    return {
        "id": id_msg,
        "fecha": msg.get("timestamp", ""),
        "fuente": detectar_fuente(enlace, f"{titulo} {titulo_es}", f"{texto} {texto_es}"),
        "titulo": titulo,
        "titulo_es": titulo_es,
        "texto": texto,
        "texto_es": texto_es,
        "enlace": enlace,
        "medios": registro_medios,
    }


# ============================================================
#  PROCESAR UN MENSAJE
# ============================================================
def procesar_mensaje(msg, web):
    """Devuelve True si el mensaje quedó atendido (enviado o nada que enviar)."""
    if msg.get("type", 0) not in (0, 19):
        return True  # mensajes de sistema: se ignoran

    partes = extraer_partes(msg)
    items = listar_adjuntos(msg)
    if not partes and not items:
        return True

    if partes:
        trad, estado = traducir_partes(partes)
    else:
        trad, estado = [], "igual"
    log(f"Mensaje {msg['id']}: traducción = {estado}")

    medios, fallos = cargar_medios(items)
    bloques = construir_bloques(partes, trad, estado, fallos)
    textos = dividir_html(bloques)

    caption = ""
    if medios and len(textos) == 1 and len(textos[0]) <= LIMITE_CAPTION:
        caption = textos[0]

    pendientes = list(textos)
    if medios:
        fallidos, caption_ok = enviar_medios(medios, caption)
        if caption and caption_ok:
            pendientes = []
        if fallidos:
            pendientes += dividir_html([bloque_no_adjuntos(fallidos)])

    if pendientes and not enviar_textos(pendientes):
        return False

    log(f"Mensaje {msg['id']}: enviado a Telegram")

    if web is not None:
        try:
            registro = crear_registro_web(msg, partes, trad, estado, medios)
            publicar_web(web, registro)
            web["_publicado"] = True
        except Exception as e:
            log(f"Web: error al publicar ({type(e).__name__})")
    return True


# ============================================================
#  PRINCIPAL
# ============================================================
def main():
    if os.environ.get("TEST_TRADUCCION", "").strip().lower() == "true":
        probar_traduccion()
        return

    faltan = [n for n, v in (("DISCORD_BOT_TOKEN", DISCORD_TOKEN),
                             ("TELEGRAM_TOKEN", TELEGRAM_TOKEN),
                             ("CHAT_ID", CHAT_ID)) if not v]
    if faltan:
        log("Faltan secretos en GitHub: " + ", ".join(faltan))
        raise SystemExit(1)

    log("Web activada (R2)" if WEB_ACTIVA else "Web desactivada (faltan variables R2): el bot funciona igual")

    historial = leer_historial()
    primera_vez = not historial
    web = cargar_web() if WEB_ACTIVA else None

    mensajes = obtener_mensajes(10 if primera_vez else MENSAJES_A_LEER)
    nuevos = sorted((m for m in mensajes if int(m["id"]) not in historial),
                    key=lambda m: int(m["id"]))
    log(f"Mensajes leídos: {len(mensajes)} | nuevos: {len(nuevos)}")

    for msg in nuevos:
        try:
            ok = procesar_mensaje(msg, web)
        except Exception as e:
            log(f"Mensaje {msg.get('id')}: error inesperado ({type(e).__name__})")
            ok = False
        if ok:
            historial.add(int(msg["id"]))
            guardar_historial(historial)

    # Si no se publicó nada nuevo, aprovechamos para caducar videos viejos
    if web is not None and not web.get("_publicado"):
        web.pop("_publicado", None)
        publicar_web(web)


if __name__ == "__main__":
    main()
