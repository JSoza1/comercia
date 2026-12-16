"""Script CLI para subir archivos Markdown de conocimiento a la API de ComercIA.

Permite mantener tu carpeta real `knowledge/` fuera de Git (en `.gitignore`) y
sincronizarla tanto contra tu entorno local como contra tu despliegue en Dokploy
en un solo comando, usando el endpoint protegido `POST /admin/knowledge`.

Ejemplo de uso:
    python scripts/push_knowledge.py --dir knowledge --url https://tu-api.com --api-key TU_KEY
"""

import argparse
import os
import sys
from pathlib import Path

import httpx

# Permite ejecutar el script directamente desde la raíz del repositorio
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.rag.ingestion import load_markdown_directory  # noqa: E402


def parse_args() -> argparse.Namespace:
    """Define y valida los argumentos de línea de comandos."""
    parser = argparse.ArgumentParser(
        description="Sube archivos .md a la colección `business_knowledge` vía API."
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=Path("knowledge"),
        help="Directorio con archivos .md (por defecto: ./knowledge).",
    )
    parser.add_argument(
        "--url",
        type=str,
        default="http://localhost:8000",
        help="URL base de tu API ComercIA (local o Dokploy).",
    )
    parser.add_argument(
        "--api-key",
        type=str,
        default=os.getenv("ADMIN_API_KEY"),
        help=(
            "Valor de ADMIN_API_KEY (recomendado: pasar por variable de entorno "
            "ADMIN_API_KEY para no dejarlo en el historial de la terminal)."
        ),
    )
    parser.add_argument(
        "--category",
        type=str,
        default="services",
        help="Categoría asignada a los documentos subidos.",
    )
    return parser.parse_args()


def main() -> int:
    """Lee el directorio Markdown y ejecuta un upsert por cada archivo."""
    args = parse_args()
    if not args.api_key:
        print("Error: definí la variable de entorno ADMIN_API_KEY o pasá --api-key.")
        return 1

    files = load_markdown_directory(args.dir)
    if not files:
        print(f"No se encontraron archivos .md válidos en '{args.dir}'.")
        return 1

    base_url = args.url.rstrip("/")
    headers = {"X-API-Key": args.api_key}

    with httpx.Client(base_url=base_url, headers=headers, timeout=30.0) as client:
        for item in files:
            payload = {
                "doc_id": item.doc_id,
                "title": item.title,
                "content": item.content,
                "category": args.category,
            }
            response = client.post("/admin/knowledge", json=payload)
            if response.status_code >= 400:
                print(
                    f"[ERROR] {item.doc_id}: HTTP {response.status_code} -> {response.text}"
                )
                return 1
            print(f"[OK] Indexado '{item.doc_id}' ({item.title})")

    print(f"\nListo: {len(files)} documento(s) sincronizados en {base_url}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
