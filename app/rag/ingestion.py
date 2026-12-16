"""Utilidades para leer documentos Markdown de conocimiento desde disco.

Convención adoptada: 1 archivo `.md` corto y autocontenido por servicio o tema.
El nombre del archivo sin extensión se usa como `doc_id` estable para permitir
actualizaciones idempotentes sin generar duplicados ni cortar tablas de precios.
"""

from pathlib import Path

from pydantic import BaseModel


class MarkdownKnowledgeFile(BaseModel):
    """Representa un archivo Markdown listo para ser indexado en pgvector."""

    doc_id: str
    title: str
    content: str
    category: str = "general"


def load_markdown_directory(directory: Path) -> list[MarkdownKnowledgeFile]:
    """Lee todos los archivos `.md` de un directorio y extrae título y contenido."""
    if not directory.exists() or not directory.is_dir():
        raise FileNotFoundError(f"El directorio de conocimiento no existe: {directory}")

    loaded: list[MarkdownKnowledgeFile] = []
    for path in sorted(directory.glob("*.md")):
        raw_text = path.read_text(encoding="utf-8").strip()
        if not raw_text:
            continue

        # Si la primera línea es un encabezado Markdown (# Título), lo usamos como título
        first_line = raw_text.splitlines()[0].strip()
        title = (
            first_line.lstrip("#").strip()
            if first_line.startswith("#")
            else path.stem.replace("_", " ").title()
        )
        loaded.append(
            MarkdownKnowledgeFile(
                doc_id=path.stem.lower(),
                title=title,
                content=raw_text,
                category="knowledge",
            )
        )
    return loaded
