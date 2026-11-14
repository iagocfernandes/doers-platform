"""Start the configured SaaS panel on loopback; never falls back to local mode."""
import json
import os
from pathlib import Path
import runpy
import sys

root = Path(__file__).resolve().parents[1]
config_path = root / '.local' / 'platform.json'
try:
    config = json.loads(config_path.read_text())
    if not isinstance(config, dict) or config.get('DOERS_MODE') != 'supabase':
        raise ValueError('Expected supabase mode')
    permitted = {'DOERS_MODE', 'DOERS_PANEL_PORT', 'DOERS_SUPABASE_URL',
                 'DOERS_SUPABASE_PUBLISHABLE_KEY', 'DOERS_AGENT_BINDINGS_FILE', 'DOERS_ALLOWED_HOSTS'}
    if set(config) - permitted or any(not isinstance(v, str) for v in config.values()):
        raise ValueError('Unsupported configuration')
except (OSError, ValueError):
    sys.exit('Configure .local/platform.json antes de iniciar a plataforma. Nenhum modo local foi ativado.')
os.environ.update(config)
sys.path.insert(0, str(root))
runpy.run_module('backend.run', run_name='__main__')
