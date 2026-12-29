#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Convierte el Excel de armas de CODM (armas_codm.xlsx) a web/armas.json.
Solo usa la librería estándar de Python (no requiere openpyxl).

Uso:
    python3 scripts/convertir_armas.py ruta/al/armas_codm.xlsx
"""

import json
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def leer_numero(val):
    val = (val or "").strip()
    if not val:
        return None
    try:
        num = float(val)
        return int(num) if num.is_integer() else num
    except ValueError:
        return val


def leer_celda(celda, shared):
    t = celda.attrib.get("t")
    if t == "inlineStr":
        return "".join(x.text or "" for x in celda.findall(".//m:t", NS))
    v = celda.find("m:v", NS)
    if v is None or v.text is None:
        return ""
    if t == "s":
        return shared[int(v.text)]
    return v.text


def convertir(xlsx_path, salida_path):
    categorias = []
    total_armas = 0
    total_accesorios = 0

    with zipfile.ZipFile(xlsx_path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            ss_xml = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in ss_xml.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.findall(".//m:t", NS)))

        wb_xml = ET.fromstring(z.read("xl/workbook.xml"))
        hojas = [s.attrib.get("name") for s in wb_xml.findall(".//m:sheet", NS)]
        archivos = sorted(
            n for n in z.namelist()
            if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
        )

        for nombre_cat, archivo_hoja in zip(hojas, archivos):
            ws_xml = ET.fromstring(z.read(archivo_hoja))
            filas = ws_xml.findall(".//m:sheetData/m:row", NS)
            armas = []
            arma_actual = None

            for fila in filas[1:]:
                celdas = fila.findall("m:c", NS)
                vals = [leer_celda(c, shared) for c in celdas]
                while len(vals) < 16:
                    vals.append("")

                nombre = vals[0].strip()
                ranura = vals[1].strip()
                if not nombre or not ranura:
                    continue

                if ranura.lower() == "arma base":
                    arma_actual = {
                        "nombre": nombre,
                        "categoria": nombre_cat,
                        "stats": {
                            "dano": leer_numero(vals[2]),
                            "cadencia": leer_numero(vals[3]),
                            "precision": leer_numero(vals[4]),
                            "movilidad": leer_numero(vals[5]),
                            "alcance": leer_numero(vals[6]),
                            "control": leer_numero(vals[7]),
                        },
                        "accesorios": [],
                    }
                    armas.append(arma_actual)
                    total_armas += 1
                elif arma_actual is not None:
                    ventajas = [v.strip() for v in vals[14].split(";") if v.strip()]
                    desventajas = [d.strip() for d in vals[15].split(";") if d.strip()]
                    acc = {
                        "nombre": nombre,
                        "ranura": ranura,
                        "cambios": {
                            "dano": leer_numero(vals[8]) or 0,
                            "cadencia": leer_numero(vals[9]) or 0,
                            "precision": leer_numero(vals[10]) or 0,
                            "movilidad": leer_numero(vals[11]) or 0,
                            "alcance": leer_numero(vals[12]) or 0,
                            "control": leer_numero(vals[13]) or 0,
                        },
                        "ventajas": ventajas,
                        "desventajas": desventajas,
                    }
                    arma_actual["accesorios"].append(acc)
                    total_accesorios += 1

            categorias.append({"nombre": nombre_cat, "armas": armas})

    datos = {
        "total_armas": total_armas,
        "total_accesorios": total_accesorios,
        "categorias": categorias,
    }

    salida_path.parent.mkdir(parents=True, exist_ok=True)
    salida_path.write_text(
        json.dumps(datos, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Generado {salida_path}: {total_armas} armas, {total_accesorios} accesorios en {len(categorias)} categorías.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python3 scripts/convertir_armas.py ruta/al/armas_codm.xlsx [salida.json]")
        sys.exit(1)
    entrada = Path(sys.argv[1])
    salida = Path(sys.argv[2]) if len(sys.argv) >= 3 else Path("web/armas.json")
    convertir(entrada, salida)
