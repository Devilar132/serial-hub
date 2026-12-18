import re


def normalize_version(raw: str) -> str:
    """Guarda só o número da versão (ex.: '1.2', '2')."""
    value = raw.strip()
    if not value:
        return "1.0"
    value = re.sub(r"^[Vv]ers[aã]o\s*", "", value, flags=re.IGNORECASE)
    value = value.lstrip("Vv").strip()
    return value or "1.0"


def split_legacy_name(full: str) -> tuple[str, str]:
    """CPU_V1.2 / XB_V3_2 / XB V2_9 → ('CPU', '1.2') / ('XB', '3.2') / ('XB', '2.9')."""
    text = full.strip()
    match = re.match(r"^(.+?)[\s_]*[Vv](\d+(?:[._]\d+)*)$", text)
    if match:
        base = match.group(1).rstrip(" _")
        return base, match.group(2).replace("_", ".")
    return text, "1.0"


def format_version_label(version: str) -> str:
    return f"Versão {normalize_version(version)}"
