#!/usr/bin/env python3
"""Apply the private WhatsApp ClickUp routing to the pinned Hermes source."""

import argparse
from pathlib import Path

from whatsapp_access_overlay import replace_once
from whatsapp_native_cron_overlay import TOOL_NATIVE


_TOOL_ASSIGNMENT = '                ctx.enabled_toolsets = toolsets(ctx.source, ctx.message, native_tools)\n'
TURN_GUIDANCE = TOOL_NATIVE.replace(
    _TOOL_ASSIGNMENT,
    _TOOL_ASSIGNMENT + '''                from backend.whatsapp_clickup_routing import integration_guidance
                clickup_guidance = integration_guidance()
                if clickup_guidance:
                    combined_ephemeral = "\\n\\n".join(p for p in (combined_ephemeral, clickup_guidance) if p)
''',
)

DISPATCH_BEFORE = '''        if not entry:
            return tool_error(f"Unknown tool: {name}")
        try:
            # Plugin contract'''

DISPATCH_AFTER = '''        if not entry:
            return tool_error(f"Unknown tool: {name}")
        try:
            if entry.toolset in ("browser", "browser-use", "browser-cdp", "computer_use"):
                from backend.whatsapp_clickup_routing import browser_block
                doers_clickup_block = browser_block(args)
                if doers_clickup_block:
                    return tool_error(doers_clickup_block)
            # Plugin contract'''


def install(root):
    root = root.resolve(strict=True)
    changes = {
        'gateway/run_turn_runner.py': (TOOL_NATIVE, TURN_GUIDANCE),
        'tools/registry.py': (DISPATCH_BEFORE, DISPATCH_AFTER),
    }
    updated = {}
    for name, (before, after) in changes.items():
        path = root / name
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            raise ValueError('whatsapp_clickup_routing_requires_regular_sources')
        content = replace_once(path.read_text(), before, after, f'clickup_routing_{path.name}')
        compile(content, str(path), 'exec')
        updated[path] = content
    for path, content in updated.items():
        if path.read_text() != content:
            path.write_text(content)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hermes-root', type=Path, default=Path('/opt/hermes'))
    install(parser.parse_args().hermes_root)
