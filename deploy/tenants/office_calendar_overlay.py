"""Install the Doers Office calendar tool selection in the tenant image."""
from pathlib import Path


NATIVE = '        # Reasoning resolves against the model that actually runs (per-model overrides), so only'
OVERLAY = (
    '        if room_dispatch is None:\n'
    '            from backend.office_calendar_tool import add_calendar_toolset\n'
    '            enabled_toolsets = add_calendar_toolset(enabled_toolsets, session_id)\n'
)


def install(source):
    path = source / 'gateway/platforms/api_server.py'
    original = path.read_text()
    if original.count(NATIVE) != 1:
        raise ValueError('office_calendar_overlay_incompatible')
    if original.count(OVERLAY + NATIVE) == 1:
        return
    if OVERLAY in original:
        raise ValueError('office_calendar_overlay_incompatible')
    updated = original.replace(NATIVE, OVERLAY + NATIVE, 1)
    compile(updated, str(path), 'exec')
    path.write_text(updated)


if __name__ == '__main__':
    install(Path('/opt/hermes'))
