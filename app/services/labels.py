"""Exportação para o BarTender: mesmo CSV que o SNGenerator gerava."""

import csv
import io
import re
import unicodedata

from app.formatting import format_dt
from app.models import Component

BARTENDER_COLUMNS = ["id", "nome", "serialNumber", "ncm", "codigo", "status", "dateTime", "operacao"]


def legacy_version(version: str) -> str:
    return version.strip().replace(".", "_")


def legacy_name(component: Component) -> str:
    return f"{component.name}_V{legacy_version(component.version)}"


def bartender_csv(components: list[Component]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(BARTENDER_COLUMNS)
    for c in components:
        writer.writerow(
            [
                c.id,
                legacy_name(c),
                c.serial_number,
                c.ncm,
                c.product_code,
                c.status.value,
                format_dt(c.created_at, "%d/%m/%Y") if c.created_at else "",
                "",
            ]
        )
    # O arquivo de referência do BarTender não termina com quebra de linha.
    return buffer.getvalue().rstrip("\n")


def _ascii_filename_part(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9 ._-]+", "", ascii_text).strip() or "etiquetas"


def bartender_filename(components: list[Component]) -> str:
    products = {(c.name, c.version) for c in components}
    if len(products) == 1:
        name, version = products.pop()
        label = f"{name} V{legacy_version(version)}"
    else:
        label = "etiquetas"
    return f"TMDev {_ascii_filename_part(label)} gerado.csv"


def parse_id_list(raw: str) -> list[int]:
    ids: list[int] = []
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if part.isdigit():
            ids.append(int(part))
    return ids
