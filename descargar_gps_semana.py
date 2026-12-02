#!/usr/bin/env python3
"""Descarga local y privada SOLO de GPS del 2 al 8 de noviembre de 2026.

El token se introduce sin eco en el terminal, no se guarda ni aparece en URLs.
La descarga nunca altera las predicciones oficiales.
"""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import gzip
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from generar_predicciones import PRIVATE, load_data, read_template


OUT = PRIVATE / "gps_semana_2_8_noviembre"
BASE_URL = "https://millenniumtracker.com/api/integrations/v1/code/"
DATES = {
    "from": "2026-11-02T00:00:00-05:00",
    "to": "2026-11-08T23:59:59-05:00",
}


def download(unit: str, token: str) -> dict:
    if not re.fullmatch(r"[A-Za-z]{6}\d{4}", unit):
        raise ValueError("El código de unidad del Excel tiene formato inesperado.")
    url = BASE_URL + urllib.parse.quote(unit, safe="") + "?" + urllib.parse.urlencode(DATES)
    request = urllib.request.Request(url, headers={"X-API-Key": token, "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                value = json.load(response)
            if not isinstance(value, dict) or value.get("ok") is not True:
                raise ValueError("La API devolvió una respuesta sin ok=true.")
            if value.get("code") != unit:
                raise ValueError("La API devolvió una unidad distinta.")
            try:
                start = dt.datetime.fromisoformat(value["desde"].replace("Z", "+00:00"))
                end = dt.datetime.fromisoformat(value["hasta"].replace("Z", "+00:00"))
                asked_start = dt.datetime.fromisoformat(DATES["from"])
                asked_end = dt.datetime.fromisoformat(DATES["to"])
                if start > asked_start + dt.timedelta(minutes=1) or end < asked_end - dt.timedelta(minutes=1):
                    raise ValueError("La clave recortó la semana solicitada.")
            except (KeyError, TypeError, ValueError) as error:
                raise RuntimeError(
                    "La API no confirmó el rango completo del 2 al 8 de noviembre: "
                    f"{error}. No se guardó esa respuesta."
                ) from None
            return value
        except urllib.error.HTTPError as error:
            if error.code in (401, 403, 422):
                raise RuntimeError(
                    f"HTTP {error.code}: clave, permiso o rango rechazado. "
                    "Detente y consulta el canal privado del track; no envíes el token."
                ) from None
            if error.code == 429:
                retry = error.headers.get("Retry-After", "20")
                wait = max(5, min(120, int(retry) if retry.isdigit() else 20))
                print(f"Límite compartido; esperar {wait} s.", flush=True)
                time.sleep(wait)
                continue
            if error.code not in (500, 503) or attempt == 2:
                raise RuntimeError(f"Error HTTP {error.code} al consultar la API.") from None
        except (TimeoutError, urllib.error.URLError) as error:
            if attempt == 2:
                raise RuntimeError(f"Sin respuesta de la API: {type(error).__name__}") from None
        time.sleep(4 * (attempt + 1))
    raise RuntimeError("La API siguió limitando la descarga.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--limit", type=int, default=5, help="Máximo de unidades (5 por defecto).")
    group.add_argument("--all", action="store_true", help="Las 351 unidades elegibles de la plantilla por cuota.")
    args = parser.parse_args()
    os.umask(0o077)
    by_client = load_data()
    _, template = read_template("plantilla_predicciones_cuota.csv")
    clients = list(dict.fromkeys(row["codigo_cliente"] for row in template))
    units = list(dict.fromkeys(by_client[client][0].unit for client in clients))
    if len(clients) != 351 or len(units) != 351:
        raise ValueError("La plantilla o el mapeo cliente-unidad cambió.")
    if args.limit is not None and args.limit < 1:
        raise ValueError("--limit debe ser positivo.")
    chosen = units if args.all else units[:args.limit]
    OUT.mkdir(mode=0o700, parents=True, exist_ok=True)
    pending = [(unit, OUT / (unit + ".json.gz")) for unit in chosen]
    pending = [(unit, path) for unit, path in pending if not path.exists()]
    print(f"Consultar solo 02–08/11: {len(pending)} nuevas de {len(chosen)} unidades elegidas.")
    if not pending:
        print("Todas estas respuestas ya están guardadas localmente; sin peticiones nuevas.")
        return
    token = getpass.getpass("Pega el X-API-Key en esta terminal (no se mostrará): ").strip()
    if not token:
        raise ValueError("No se introdujo una clave.")
    for index, (unit, path) in enumerate(pending, 1):
        try:
            data = download(unit, token)
        except RuntimeError as error:
            print(f"Descarga interrumpida tras {index - 1} respuestas: {error}")
            return
        temporary = path.with_name(path.name + ".part")
        with gzip.open(temporary, "wt", encoding="utf-8", compresslevel=6) as file:
            json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
        temporary.replace(path)
        print(f"Respuesta {index}/{len(pending)} guardada en carpeta privada.", flush=True)
        # Margen frente al límite de 240/min compartido por el equipo.
        time.sleep(0.7)
    print("Listo. No subas ni compartas la carpeta privada.")


if __name__ == "__main__":
    main()
