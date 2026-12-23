"""Gera o catálogo do plugin da Doers a partir das consultas do painel.

    python scripts/build-doers-plugin-catalog.py
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.office_connected_tools import descriptors  # noqa: E402

catalog = {name: {'descricao': description, 'parametros': parameters}
           for name, (_, _, description, parameters) in descriptors().items()}
(ROOT / 'deploy/hermes_plugin/doers-painel/catalogo.json').write_text(
    json.dumps(catalog, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
