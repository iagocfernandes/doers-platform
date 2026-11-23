"""Install the Doers Office calendar tool selection in the tenant image."""
from pathlib import Path


API_NATIVE = '        # Reasoning resolves against the model that actually runs (per-model overrides), so only'
API_OVERLAY = (
    '        if room_dispatch is None:\n'
    '            from backend.office_calendar_tool import add_calendar_toolset\n'
    '            enabled_toolsets = add_calendar_toolset(enabled_toolsets, session_id)\n'
)
RUNNER_NATIVE = (
    '        api = api_execution.get()\n'
    '        if api is not None:\n'
    '            from gateway.platforms.api_server import _request_reasoning_config, _request_service_tier, _REQUEST_OPTION_MISSING\n'
)
RUNNER_OVERLAY = (
    '        api = api_execution.get()\n'
    '        if api is not None and room is None:\n'
    '            from backend.office_calendar_tool import add_calendar_toolset\n'
    '            ctx.enabled_toolsets = add_calendar_toolset(ctx.enabled_toolsets, ctx.session_id)\n'
    '        if api is not None:\n'
    '            from gateway.platforms.api_server import _request_reasoning_config, _request_service_tier, _REQUEST_OPTION_MISSING\n'
)


def patch_source(path, before, after):
    original = path.read_text()
    if original.count(after) == 1:
        return
    if original.count(before) != 1 or after in original:
        raise ValueError('office_calendar_overlay_incompatible_' + path.name)
    updated = original.replace(before, after, 1)
    compile(updated, str(path), 'exec')
    path.write_text(updated)


def install(source):
    patch_source(source / 'gateway/platforms/api_server.py', API_NATIVE, API_OVERLAY + API_NATIVE)
    patch_source(source / 'gateway/run_turn_runner.py', RUNNER_NATIVE, RUNNER_OVERLAY)


if __name__ == '__main__':
    install(Path('/opt/hermes'))
