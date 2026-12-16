"""Configuración de logging estructurado para entorno local y Dokploy.

Emite logs claros y legibles en stdout (el estándar para contenedores Docker),
evitando ruido excesivo de librerías HTTP o SQLAlchemy en nivel INFO.
"""

import logging
import sys


def setup_logging(level: str = "INFO") -> None:
    """Inicializa el logger raíz con formato uniforme hacia stdout."""
    log_format = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format=log_format,
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
        force=True,
    )

    # Reducimos verbosidad de librerías de red para mantener los logs limpios
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
