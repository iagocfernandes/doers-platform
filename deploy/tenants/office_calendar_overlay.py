"""Install the Doers Office connected-tool selector in a staged Hermes release."""
import argparse
from pathlib import Path


API_NATIVE = '        # Reasoning resolves against the model that actually runs (per-model overrides), so only'
API_CALENDAR = (
    '        if room_dispatch is None:\n'
    '            from backend.office_calendar_tool import add_calendar_toolset\n'
    '            enabled_toolsets = add_calendar_toolset(enabled_toolsets, session_id)\n'
)
RUNNER_NATIVE = (
    '        api = api_execution.get()\n'
    '        if api is not None:\n'
    '            from gateway.platforms.api_server import _request_reasoning_config, _request_service_tier, _REQUEST_OPTION_MISSING\n'
)
RUNNER_CALENDAR = (
    '        api = api_execution.get()\n'
    '        if api is not None and room is None:\n'
    '            from backend.office_calendar_tool import add_calendar_toolset\n'
    '            ctx.enabled_toolsets = add_calendar_toolset(ctx.enabled_toolsets, ctx.session_id)\n'
    '        if api is not None:\n'
    '            from gateway.platforms.api_server import _request_reasoning_config, _request_service_tier, _REQUEST_OPTION_MISSING\n'
)
API_OVERLAY = API_CALENDAR.replace('office_calendar_tool', 'office_connected_tools').replace(
    'add_calendar_toolset', 'add_connected_toolsets')
RUNNER_OVERLAY = RUNNER_CALENDAR.replace('office_calendar_tool', 'office_connected_tools').replace(
    'add_calendar_toolset', 'add_connected_toolsets')


def source_update(path, before, previous, after):
    original = path.read_text()
    if original.count(after) == 1:
        return original
    anchor = previous if previous in original else before
    if original.count(anchor) != 1 or after in original:
        raise ValueError('office_connected_tools_overlay_incompatible_' + path.name)
    updated = original.replace(anchor, after, 1)
    compile(updated, str(path), 'exec')
    return updated


def install(source):
    api = source / 'gateway/platforms/api_server.py'
    runner = source / 'gateway/run_turn_runner.py'
    updates = {
        api: source_update(api, API_NATIVE, API_CALENDAR + API_NATIVE, API_OVERLAY + API_NATIVE),
        runner: source_update(runner, RUNNER_NATIVE, RUNNER_CALENDAR, RUNNER_OVERLAY),
    }
    for path, source_text in updates.items():
        if path.read_text() != source_text:
            path.write_text(source_text)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path('/opt/hermes'))
    install(parser.parse_args().source)
