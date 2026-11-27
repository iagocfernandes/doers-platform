"""Export only schemas from the matching, versioned C broker checkout."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from doers_chief_whatsapp import ACTION


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--broker-tree', type=Path, required=True)
    parser.add_argument('--broker-sha', required=True)
    args = parser.parse_args()
    tree = args.broker_tree.resolve(strict=True)
    git = ['git', '-C', str(tree)]
    head = subprocess.check_output([*git, 'rev-parse', 'HEAD'], text=True).strip()
    clean = not subprocess.check_output([*git, 'status', '--porcelain', '--', 'backend'])
    if args.broker_sha != head or not clean:
        parser.error('Use the exact committed broker revision with a clean backend tree')
    sys.path.insert(0, str(tree))
    from backend.whatsapp_connected_reads import ACTIONS
    from backend.whatsapp_integration_ingress import WHATSAPP_PRIVATE
    from doers_chief_whatsapp import CONTEXT

    if CONTEXT != WHATSAPP_PRIVATE:
        parser.error('The broker revision does not implement the private WhatsApp context')
    catalog = {name: {'description': action.description, 'parameters': action.parameters}
               for name, action in ACTIONS.items()}
    if not catalog or len(catalog) > 128 or not all(ACTION.fullmatch(name) for name in catalog):
        parser.error('The broker read catalog is incompatible with the gateway tool registry')
    print(json.dumps(catalog, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':')))


if __name__ == '__main__':
    main()
