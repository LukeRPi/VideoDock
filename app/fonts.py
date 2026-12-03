"""Registro dei 5 font curati condivisi tra browser e rendering Pillow lato server."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FontSpec:
    id: str
    label: str
    description: str
    css_family: str
    filenames: tuple[str, ...]


FONT_SPECS: tuple[FontSpec, ...] = (
    FontSpec(
        id="moderno",
        label="Moderno",
        description="Pulito e moderno",
        css_family="VDModerno",
        filenames=("Lato-Bold.ttf", "DejaVuSans-Bold.ttf"),
    ),
    FontSpec(
        id="classico",
        label="Classico",
        description="Molto leggibile",
        css_family="VDClassico",
        filenames=("DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"),
    ),
    FontSpec(
        id="elegante",
        label="Elegante",
        description="Stile editoriale con grazie",
        css_family="VDElegante",
        filenames=("LiberationSerif-Bold.ttf", "DejaVuSerif-Bold.ttf"),
    ),
    FontSpec(
        id="macchina",
        label="Macchina da scrivere",
        description="Stile monospaziato",
        css_family="VDMacchina",
        filenames=("DejaVuSansMono-Bold.ttf", "LiberationMono-Bold.ttf"),
    ),
    FontSpec(
        id="amichevole",
        label="Amichevole",
        description="Morbido e informale",
        css_family="VDAmichevole",
        filenames=("ComicNeue-Bold.otf", "ComicNeue-Bold.ttf", "Lato-Bold.ttf", "DejaVuSans-Bold.ttf"),
    ),
)

SEARCH_ROOTS: tuple[Path, ...] = (
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
)

_font_index: dict[str, Path] | None = None


def _build_font_index() -> dict[str, Path]:
    index: dict[str, Path] = {}
    for root in SEARCH_ROOTS:
        if not root.exists():
            continue
        for dirpath, _, filenames in os.walk(root):
            for name in filenames:
                if name.lower().endswith((".ttf", ".otf")):
                    index.setdefault(name, Path(dirpath) / name)
    return index


def _get_font_index() -> dict[str, Path]:
    global _font_index
    if _font_index is None:
        _font_index = _build_font_index()
    return _font_index


def resolve_font_path(font_id: str) -> Path:
    """Restituisce il percorso assoluto del file TTF/OTF per il font richiesto."""
    index = _get_font_index()
    spec = next((f for f in FONT_SPECS if f.id == font_id), FONT_SPECS[0])
    for candidate in spec.filenames:
        if candidate in index:
            return index[candidate]
    # Ultimo fallback su qualunque font TTF disponibile nel sistema
    for fallback in ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        if fallback in index:
            return index[fallback]
    if index:
        return next(iter(index.values()))
    raise FileNotFoundError(
        f"Nessun font TTF/OTF trovato sul sistema per '{font_id}' in {SEARCH_ROOTS}"
    )


def list_fonts() -> list[dict[str, str]]:
    """Restituisce i metadati dei font per l'API frontend."""
    result: list[dict[str, str]] = []
    for spec in FONT_SPECS:
        path = resolve_font_path(spec.id)
        is_otf = path.suffix.lower() == ".otf"
        result.append(
            {
                "id": spec.id,
                "label": spec.label,
                "description": spec.description,
                "css_family": spec.css_family,
                "url": f"/api/fonts/{spec.id}.font",
                "format": "opentype" if is_otf else "truetype",
                "file": path.name,
            }
        )
    return result
