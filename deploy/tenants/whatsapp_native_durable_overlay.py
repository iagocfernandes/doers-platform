"""Preserve the native private admission marker through the Hermes durable queue."""

import argparse
from pathlib import Path

from whatsapp_access_overlay import replace_once


def install(root):
    root = root.resolve(strict=True)
    changes = {
        'plugins/platforms/whatsapp/adapter.py': (
            ('            # ``fromOwner`` = owner-typed inbound fromMe',
             '''            if data.get("doersNativePrivate") is True:
                metadata["doers_native_private"] = True
            # ``fromOwner`` = owner-typed inbound fromMe'''),
        ),
        'gateway/session_envelope.py': (
            ("{'whatsapp_native_type', 'whatsapp_native', 'whatsapp_from_owner'}",
             "{'whatsapp_native_type', 'whatsapp_native', 'whatsapp_from_owner', 'doers_native_private'}"),
            ("            or metadata.get('whatsapp_from_owner') not in (None, True)",
             '''            or metadata.get('whatsapp_from_owner') not in (None, True)
            or ('doers_native_private' in metadata and metadata['doers_native_private'] is not True)'''),
            ("for key in ('whatsapp_native_type', 'whatsapp_from_owner') if key in metadata",
             "for key in ('whatsapp_native_type', 'whatsapp_from_owner', 'doers_native_private') if key in metadata"),
        ),
        'gateway/run_inbound.py': (
            ('''                from backend.whatsapp_native_private import enabled, request
                raw = getattr(event, "raw_message", None)''',
             '''                from backend.whatsapp_native_private import enabled, request, restored_private_data
                from gateway.session_ingress import executing_admission
                raw = (restored_private_data(event) if executing_admission.get()
                       else getattr(event, "raw_message", None))'''),
        ),
        'gateway/session_ingress.py': (
            ('''            response = await authority.runner._handle_message(event)
            result = captured.get''',
             '''            from backend.whatsapp_native_private import delivery_route, restored_private_data
            with delivery_route(restored_private_data(event)):
                response = await authority.runner._handle_message(event)
            result = captured.get'''),
            ('''async def deliver_response(adapter, event, session_key, response):
    """Send a turn's reply; whether it was delivered''',
             '''async def deliver_response(adapter, event, session_key, response):
    from backend.whatsapp_native_private import delivery_route, restored_private_data
    with delivery_route(restored_private_data(event) or getattr(event, 'raw_message', None)):
        return await _deliver_native_response(adapter, event, session_key, response)


async def _deliver_native_response(adapter, event, session_key, response):
    """Send a turn's reply; whether it was delivered'''),
        ),
    }
    updated = {}
    for rel, replacements in changes.items():
        path = root / rel
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            raise ValueError('durable_whatsapp_requires_regular_sources')
        content = path.read_text()
        for index, (before, after) in enumerate(replacements):
            content = replace_once(content, before, after, f'native_durable_{path.name}_{index}')
        compile(content, str(path), 'exec')
        updated[path] = content
    for path, content in updated.items():
        if path.read_text() != content:
            path.write_text(content)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hermes-root', type=Path, default=Path('/opt/hermes'))
    install(parser.parse_args().hermes_root)
