#!/usr/bin/env python3
"""Predicciones reproducibles, sin dependencias externas ni datos privados en el código.

Los insumos permanecen en insumos_privados/ y nunca se copian a la entrega.
"""

from __future__ import annotations

import csv
import datetime as dt
import math
import random
import re
import statistics
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / "insumos_privados"
OUTPUT = ROOT / "predicciones"
SN = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
FIRST_DATE = dt.date(2026, 8, 31)
LAST_OBSERVED = dt.date(2026, 11, 1)
FINAL_CUT = LAST_OBSERVED
VALID_CUT = dt.date(2026, 10, 11)


@dataclass(frozen=True)
class Quota:
    client: str
    unit: str
    number: int
    due: dt.date
    first_payment: dt.date | None
    completed: dt.date | None
    comment: str


def xlsx_rows(path: Path):
    """Lee la primera hoja de un xlsx de Excel sin importar sus datos privados."""
    with zipfile.ZipFile(path) as book:
        strings = []
        if "xl/sharedStrings.xml" in book.namelist():
            root = ET.fromstring(book.read("xl/sharedStrings.xml"))
            strings = [
                "".join(t.text or "" for t in entry.findall(".//x:t", SN))
                for entry in root.findall("x:si", SN)
            ]
        sheet = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
        for row in sheet.findall(".//x:sheetData/x:row", SN):
            values = {}
            for cell in row.findall("x:c", SN):
                column = re.match(r"[A-Z]+", cell.attrib["r"]).group()
                value = cell.find("x:v", SN)
                inline = cell.find("x:is", SN)
                if value is not None:
                    text = (
                        strings[int(value.text)]
                        if cell.attrib.get("t") == "s"
                        else value.text or ""
                    )
                elif inline is not None:
                    text = "".join(t.text or "" for t in inline.findall(".//x:t", SN))
                else:
                    text = ""
                values[column] = text.strip()
            yield values


def excel_date(value: str) -> dt.date | None:
    if not value or not re.fullmatch(r"\d+(?:\.\d+)?", value):
        return None  # "No completada al 1 nov" o "Sin pagos al 1 nov"
    return dt.date(1899, 12, 30) + dt.timedelta(days=float(value))


def load_data() -> dict[str, list[Quota]]:
    rows = iter(xlsx_rows(PRIVATE / "millennium-cuotas-y-pagos-1nov.xlsx"))
    header = next(rows)
    expected = {
        "A": "Código de cliente",
        "B": "Código de unidad (API)",
        "C": "N° de cuota",
        "D": "Fecha esperada de pago",
        "F": "Fecha del primer pago",
        "G": "Fecha en que se completó",
        "I": "Días de atraso (hasta completar)",
        "J": "Comentario",
    }
    if any(header.get(column) != name for column, name in expected.items()):
        raise ValueError("Cambió el formato de la hoja de cuotas; revisar columnas.")
    by_client = defaultdict(list)
    seen = set()
    for row in rows:
        due = excel_date(row.get("D", ""))
        if due is None:
            continue
        quota = Quota(
            client=row["A"],
            unit=row["B"],
            number=int(row["C"]),
            due=due,
            first_payment=excel_date(row.get("F", "")),
            completed=excel_date(row.get("G", "")),
            comment=row.get("J", ""),
        )
        key = (quota.client, quota.number, quota.due)
        if key in seen:
            raise ValueError("Cuota duplicada en el Excel.")
        seen.add(key)
        if quota.completed and quota.completed > LAST_OBSERVED:
            raise ValueError("El Excel contiene pagos posteriores al corte declarado.")
        if quota.first_payment and quota.first_payment > LAST_OBSERVED:
            raise ValueError("El Excel contiene primeros pagos futuros.")
        by_client[quota.client].append(quota)
    for quotas in by_client.values():
        quotas.sort(key=lambda q: (q.due, q.number))
    print(f"Excel: {sum(map(len, by_client.values()))} cuotas; {len(by_client)} contratos.")
    return dict(by_client)


FEATURES = (
    "cuotas_vencidas_conocidas",
    "cuotas_completadas_conocidas",
    "primeros_pagos_conocidos",
    "pagos_parciales_observables",
    "completadas_puntuales",
    "completadas_7_o_mas_tarde",
    "atraso_promedio_completadas",
    "atraso_maximo_completadas",
    "atraso_ultima_completada",
    "dias_desde_ultima_completada",
    "completadas_ultimos_14_dias",
    "primeros_pagos_ultimos_14_dias",
    "antiguedad_dias",
    "numero_cuota",
    "dias_hasta_vencimiento",
    "cuota_objetivo_anticipo_parcial",
    "cuota_objetivo_anticipada_completa",
    "cuotas_proximas_anticipadas_completas",
)
QUOTA_EXTRA_FEATURES = (
    "cuotas_completadas_ultimos_28_dias",
    "atrasos_7_o_mas_ultimos_28_dias",
    "atraso_promedio_ultimos_28_dias",
    "atraso_maximo_ultimos_28_dias",
)


def features(quotas: list[Quota], as_of: dt.date, target: Quota | None = None):
    """Solo fechas de pago/completado observadas hasta as_of y anteriores al vencimiento."""
    if target is not None and as_of >= target.due:
        raise ValueError("Una cuota debe predecirse antes de su vencimiento.")
    due = [
        q for q in quotas
        if q.due <= as_of and (target is None or q.due < target.due)
    ]
    completed = [q for q in due if q.completed is not None and q.completed <= as_of]
    first = [q for q in due if q.first_payment is not None and q.first_payment <= as_of]
    # El Excel da el número final de pagos, no cuántos existían en cortes previos.
    # No se usa esa columna, el comentario ni el atraso final como predictor.
    partial = [q for q in first if q.completed is None or q.completed > as_of]
    delays = [(q.completed - q.due).days for q in completed]
    last = max(completed, key=lambda q: q.completed) if completed else None
    last_complete = last.completed if last else None
    maximum = max(delays, default=0)
    if maximum > (as_of - FIRST_DATE).days:
        raise AssertionError("Fuga temporal: atraso imposible a la fecha.")
    next_due = target.due if target else as_of
    upcoming = [
        q for q in quotas
        if as_of < q.due <= as_of + dt.timedelta(days=14)
        and q.completed is not None and q.completed <= as_of
    ] if target is None else []
    values = (
        len(due),
        len(completed),
        len(first),
        len(partial),
        sum(delay < 7 for delay in delays),
        sum(delay >= 7 for delay in delays),
        statistics.mean(delays) if delays else 0,
        maximum,
        (last.completed - last.due).days if last else 0,
        min((as_of - last_complete).days, 90) if last_complete else 90,
        sum((as_of - q.completed).days < 14 for q in completed),
        sum((as_of - q.first_payment).days < 14 for q in first),
        min(max((as_of - FIRST_DATE).days, 0), 90),
        target.number if target else (max((q.number for q in due), default=0) + 1),
        (next_due - as_of).days if target else 0,
        int(
            target is not None
            and target.first_payment is not None
            and target.first_payment <= as_of
            and (target.completed is None or target.completed > as_of)
        ),
        int(target is not None and target.completed is not None and target.completed <= as_of),
        len(upcoming),
    )
    return [float(value) for value in values]


def quota_features(quotas: list[Quota], as_of: dt.date, target: Quota):
    """Señales recientes observadas; para contratos se conserva el modelo anterior."""
    result = features(quotas, as_of, target)
    recent = [
        (q.completed - q.due).days
        for q in quotas
        if q.due <= as_of
        and q.due < target.due
        and q.completed is not None
        and q.completed <= as_of
        and (as_of - q.completed).days < 28
    ]
    return result + [
        float(len(recent)),
        float(sum(delay >= 7 for delay in recent)),
        float(statistics.mean(recent) if recent else 0),
        float(max(recent, default=0)),
    ]


def quota_label(quota: Quota, observed_until: dt.date) -> int | None:
    """Resultado conocido; refinanciadas no se interpretan como impagas."""
    if quota.comment == "Refinanciada":
        return None
    if quota.completed and quota.completed <= observed_until:
        return int((quota.completed - quota.due).days >= 7)
    if quota.due + dt.timedelta(days=7) <= observed_until:
        # Ya no puede completarse con menos de siete días de atraso.
        return 1
    return None


def contract_label(quotas: list[Quota], cutoff: dt.date) -> int | None:
    future = [q for q in quotas if cutoff < q.due <= cutoff + dt.timedelta(days=14)]
    if not future:
        return None
    observed_until = cutoff + dt.timedelta(days=21)
    if observed_until > LAST_OBSERVED:
        return None
    labels = [quota_label(q, observed_until) for q in future]
    if 1 in labels:
        return 1
    if None in labels:
        return None
    return 0


def eligible_at(quotas: list[Quota], cutoff: dt.date) -> bool:
    """Regla del entregable 2: incluye refinanciadas históricas sin completar."""
    old_due = cutoff - dt.timedelta(days=7)
    return not any(
        q.due <= old_due and (q.completed is None or q.completed > cutoff)
        for q in quotas
    )


class Logistic:
    """Regresión logística L2 con normalización aprendida solo de entrenamiento."""

    def fit(self, rows: list[list[float]], targets: list[int]):
        if len(rows) != len(targets) or not rows or len(set(targets)) < 2:
            raise ValueError("Entrenamiento sin ejemplos positivos y negativos.")
        columns = list(zip(*rows))
        self.means = [statistics.mean(c) for c in columns]
        self.stds = [max(statistics.pstdev(c), 1.0) for c in columns]
        vectors = [self._scaled(row) for row in rows]
        self.weights = [0.0] * len(self.means)
        rate = sum(targets) / len(targets)
        self.bias = math.log(rate / (1 - rate))
        order = list(range(len(rows)))
        rng = random.Random(2026)
        for epoch in range(115):
            rng.shuffle(order)
            speed = 0.045 / (1 + epoch / 25)
            for index in order:
                vector = vectors[index]
                prediction = self._sigmoid(
                    self.bias + sum(a * b for a, b in zip(self.weights, vector))
                )
                error = prediction - targets[index]
                self.bias -= speed * error
                for j, value in enumerate(vector):
                    self.weights[j] -= speed * (error * value + 0.0005 * self.weights[j])
        return self

    def _scaled(self, row):
        return [
            max(-8.0, min(8.0, (v - mean) / sd))
            for v, mean, sd in zip(row, self.means, self.stds)
        ]

    @staticmethod
    def _sigmoid(score):
        score = max(-35.0, min(35.0, score))
        return 1.0 / (1.0 + math.exp(-score))

    def predict(self, row):
        return self._sigmoid(
            self.bias + sum(w * x for w, x in zip(self.weights, self._scaled(row)))
        )


def recall_at_20(targets, probabilities) -> float:
    if len(targets) != len(probabilities) or not targets or not sum(targets):
        raise ValueError("No se puede calcular Recall@20 % sin positivos.")
    top = math.ceil(0.20 * len(targets))
    indices = sorted(range(len(targets)), key=lambda i: (-probabilities[i], i))[:top]
    return sum(targets[i] for i in indices) / sum(targets)


def read_template(name: str):
    with (PRIVATE / name).open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return list(reader.fieldnames), list(reader)


def persist_training(name, rows, targets, column_names, cutoffs=None):
    """Guarda y vuelve a leer el CSV que alimenta el modelo final, solo localmente."""
    if len(rows) != len(targets) or not rows:
        raise ValueError("Base de entrenamiento incompleta.")
    if cutoffs is not None and len(cutoffs) != len(rows):
        raise ValueError("Cortes desalineados.")
    if any(len(row) != len(column_names) for row in rows):
        raise ValueError("El diccionario de variables no coincide con los datos.")
    path = PRIVATE / name
    headers = (["fecha_corte"] if cutoffs is not None else []) + ["target"] + list(column_names)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        for index, (vector, label) in enumerate(zip(rows, targets)):
            writer.writerow(
                ([cutoffs[index].isoformat()] if cutoffs is not None else [])
                + [label] + vector
            )
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        loaded = list(reader)
    if len(loaded) != len(rows):
        raise ValueError("El CSV de entrenamiento no conservó todas las filas.")
    loaded_rows = [[float(record[field]) for field in column_names] for record in loaded]
    loaded_targets = [int(record["target"]) for record in loaded]
    if any(not math.isfinite(value) for row in loaded_rows for value in row):
        raise ValueError("Hay variables no finitas en el entrenamiento.")
    if loaded_targets != targets:
        raise ValueError("Las etiquetas cambiaron al guardar el entrenamiento.")
    print(f"Entrenamiento privado verificado: {name} ({len(loaded)} ejemplos).")
    return loaded_rows, loaded_targets


def produce_contracts(by_client):
    template_headers, template = read_template("plantilla_predicciones.csv")
    if template_headers != ["codigo_cliente", "fecha_corte", "probabilidad"]:
        raise ValueError("Cambió la plantilla de contratos.")
    dates = [FIRST_DATE + dt.timedelta(days=6 + 7 * week) for week in range(6)]
    train = [
        (features(quotas, cut), label, cut)
        for cut in dates
        for quotas in by_client.values()
        if (label := contract_label(quotas, cut)) is not None
    ]
    fit_rows = [(x, y) for x, y, cut in train if cut <= dt.date(2026, 9, 20)]
    test_rows = [(x, y) for x, y, cut in train if cut == VALID_CUT]
    if not fit_rows or not test_rows:
        raise ValueError("Sin grupos suficientes para validación temporal por contrato.")
    candidate = Logistic().fit([x for x, _ in fit_rows], [y for _, y in fit_rows])
    ys = [y for _, y in test_rows]
    preds = [candidate.predict(x) for x, _ in test_rows]
    print(
        f"Contrato: validación {len(test_rows)} filas; {sum(ys)} positivos; "
        f"Recall@20%={recall_at_20(ys, preds):.3f} "
        "(entrenamiento hasta 20/09, evaluación 11/10; sin GPS)."
    )
    full_rows, full_targets = persist_training(
        "entrenamiento_contrato_temporal.csv",
        [x for x, _, _ in train],
        [y for _, y, _ in train],
        FEATURES,
        [cut for _, _, cut in train],
    )
    model = Logistic().fit(full_rows, full_targets)
    result = []
    for row in template:
        client = row["codigo_cliente"]
        if client not in by_client or row["fecha_corte"] != FINAL_CUT.isoformat():
            raise ValueError("Contrato o fecha de la plantilla no encontrado.")
        result.append({
            **row,
            "probabilidad": f"{model.predict(features(by_client[client], FINAL_CUT)):.8f}",
        })
    return template_headers, template, result


def historical_quotas(by_client, last_due, observed_until):
    rows, targets = [], []
    for quotas in by_client.values():
        for quota in quotas:
            if not dt.date(2026, 9, 14) <= quota.due <= last_due:
                continue
            label = quota_label(quota, observed_until)
            if label is None:
                continue
            for lead_days in (1, 7, 14):
                cutoff = quota.due - dt.timedelta(days=lead_days)
                if cutoff < FIRST_DATE or not eligible_at(quotas, cutoff):
                    continue
                rows.append(quota_features(quotas, cutoff, quota))
                targets.append(label)
    return rows, targets


def produce_quotas(by_client):
    template_headers, template = read_template("plantilla_predicciones_cuota.csv")
    if template_headers != ["codigo_cliente", "n_cuota", "fecha_esperada", "probabilidad"]:
        raise ValueError("Cambió la plantilla por cuota.")
    fit_rows, fit_targets = historical_quotas(
        by_client, dt.date(2026, 10, 4), VALID_CUT
    )
    test_rows, test_targets = [], []
    for quotas in by_client.values():
        if not eligible_at(quotas, VALID_CUT):
            continue
        for quota in quotas:
            if VALID_CUT < quota.due <= VALID_CUT + dt.timedelta(days=14):
                label = quota_label(quota, LAST_OBSERVED)
                if label is not None:
                    test_rows.append(quota_features(quotas, VALID_CUT, quota))
                    test_targets.append(label)
    if not test_rows:
        raise ValueError("Sin cuotas evaluables en validación temporal.")
    candidate = Logistic().fit(fit_rows, fit_targets)
    preds = [candidate.predict(row) for row in test_rows]
    print(
        f"Cuota: validación {len(test_rows)} cuotas; {sum(test_targets)} positivos; "
        f"Recall@20%={recall_at_20(test_targets, preds):.3f} "
        "(entrenamiento con vencimientos hasta 04/10, evaluación 12–25/10; sin GPS)."
    )
    full_rows, full_targets = historical_quotas(
        by_client, dt.date(2026, 10, 25), LAST_OBSERVED
    )
    full_rows, full_targets = persist_training(
        "entrenamiento_cuota_temporal.csv",
        full_rows,
        full_targets,
        FEATURES + QUOTA_EXTRA_FEATURES,
    )
    model = Logistic().fit(full_rows, full_targets)
    index = {
        (q.client, str(q.number), q.due.isoformat()): q
        for quotas in by_client.values() for q in quotas
    }
    result = []
    for row in template:
        key = (row["codigo_cliente"], row["n_cuota"], row["fecha_esperada"])
        quota = index.get(key)
        if quota is None:
            raise ValueError("Cuota de la plantilla no encontrada en el Excel.")
        if not FINAL_CUT < quota.due <= FINAL_CUT + dt.timedelta(days=14):
            raise ValueError("Vencimiento fuera del horizonte de predicción.")
        result.append({
            **row,
            "probabilidad": f"{model.predict(quota_features(by_client[quota.client], FINAL_CUT, quota)):.8f}",
        })
    return template_headers, template, result


def verify(headers, template, rows, expected_count):
    if len(rows) != expected_count or len(template) != expected_count:
        raise ValueError("Cantidad de filas distinta a la plantilla.")
    key_columns = [h for h in headers if h != "probabilidad"]
    keys = [tuple(row[h] for h in key_columns) for row in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("Claves duplicadas en las predicciones.")
    for original, predicted in zip(template, rows):
        if [original[h] for h in key_columns] != [predicted[h] for h in key_columns]:
            raise ValueError("Claves u orden distintos a la plantilla.")
        value = float(predicted["probabilidad"])
        if not math.isfinite(value) or not 0.0 <= value <= 1.0:
            raise ValueError("Probabilidad inválida.")


def write_verified(path, headers, template, rows, count):
    verify(headers, template, rows, count)
    OUTPUT.mkdir(exist_ok=True)
    with (OUTPUT / path).open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)
    saved_headers, saved_rows = read_output(OUTPUT / path)
    if saved_headers != headers:
        raise ValueError("El CSV guardado cambió los encabezados.")
    verify(headers, template, saved_rows, count)
    print(f"VERIFICADO: {path} ({count} filas, plantilla/orden/probabilidades correctos).")


def read_output(path):
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        return reader.fieldnames, list(reader)


def main():
    by_client = load_data()
    contract = produce_contracts(by_client)
    quota = produce_quotas(by_client)
    write_verified("predicciones_contrato.csv", *contract, 492)
    write_verified("predicciones_cuota.csv", *quota, 702)
    print("Ambos entregables listos; los insumos privados no se copiaron.")


if __name__ == "__main__":
    main()
