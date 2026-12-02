#!/usr/bin/env python3
"""Authorize owner-scoped native cron tools, connected reads and WhatsApp delivery."""

import argparse
from pathlib import Path

from whatsapp_access_overlay import replace_once
from whatsapp_native_private_overlay import TOOL_PRIVATE


TOOL_NATIVE = '''        if platform_key == "whatsapp":
            from backend.whatsapp_native_private import enabled, toolsets
            if enabled():
                native_tools = ctx.enabled_toolsets
                if native_tools is None:
                    from hermes_cli.tools_config import _get_platform_tools
                    native_tools = _get_platform_tools(ctx.user_config or {}, "whatsapp")
                ctx.enabled_toolsets = toolsets(ctx.source, ctx.message, native_tools)
        runner._reasoning_config = reasoning_config
'''

CRON_DELIVERY_BEFORE = '''        target_errors: list = []
        delivered = t.live_adapter_ready and _deliver_via_live_adapter(
            t, cleaned_delivery_content, media_files,
            target_errors=target_errors, delivery_errors=delivery_errors,
            unverified_targets=unverified_targets,
        )
        if not delivered:
            _deliver_standalone(
                t, cleaned_delivery_content, media_files, target_errors, delivery_errors)'''

CRON_DELIVERY_AFTER = '''        target_errors: list = []
        from backend.whatsapp_native_private import cron_delivery_route
        with cron_delivery_route(job, t.platform_name, t.chat_id):
            delivered = t.live_adapter_ready and _deliver_via_live_adapter(
                t, cleaned_delivery_content, media_files,
                target_errors=target_errors, delivery_errors=delivery_errors,
                unverified_targets=unverified_targets,
            )
            if not delivered:
                _deliver_standalone(
                    t, cleaned_delivery_content, media_files, target_errors, delivery_errors)'''

SCOPE_INIT_BEFORE = '''        self._spend_token = None'''
SCOPE_INIT_AFTER = '''        self._spend_token = None
        self._doers_cron_job = job
        self._doers_cron_token = None'''

SCOPE_ENTER_BEFORE = '''        from tools.mcp_tool_costs import bind_run
        self._spend_token = bind_run(self.task_id)'''
SCOPE_ENTER_AFTER = '''        from tools.mcp_tool_costs import bind_run
        self._spend_token = bind_run(self.task_id)
        from backend.whatsapp_native_private import enter_cron_job
        self._doers_cron_token = enter_cron_job(self._doers_cron_job)'''

SCOPE_EXIT_BEFORE = '''        if self._spend_token is not None:
            from tools.mcp_tool_costs import unbind_run
            unbind_run(self._spend_token)'''
SCOPE_EXIT_AFTER = '''        if self._spend_token is not None:
            from tools.mcp_tool_costs import unbind_run
            unbind_run(self._spend_token)
        if self._doers_cron_token is not None:
            from backend.whatsapp_native_private import exit_cron_job
            exit_cron_job(self._doers_cron_token)'''

AGENT_SETUP_BEFORE = '''    runtime = setup.runtime
    pr = _cfg.get("provider_routing") or {}
    return AIAgent('''
AGENT_SETUP_AFTER = '''    runtime = setup.runtime
    pr = _cfg.get("provider_routing") or {}
    from backend.whatsapp_native_private import cron_toolsets
    return AIAgent('''

AGENT_TOOLS_BEFORE = '''        enabled_toolsets=_resolve_cron_enabled_toolsets(job, _cfg),'''
AGENT_TOOLS_AFTER = '''        enabled_toolsets=cron_toolsets(job, _resolve_cron_enabled_toolsets(job, _cfg)),'''

CRON_HANDLER_BEFORE = '''    _mon_script, _mon_url = _split_monitor_arg(args.get("monitor"), args.get("monitor_script"), args.get("monitor_url"))'''
CRON_HANDLER_AFTER = '''    from backend.whatsapp_native_private import cron_arguments
    args = cron_arguments(args)
    _mon_script, _mon_url = _split_monitor_arg(args.get("monitor"), args.get("monitor_script"), args.get("monitor_url"))'''

CRON_LIST_BEFORE = '''    jobs = [_format_job(job) for job in list_jobs(include_disabled=a["include_disabled"])]'''
CRON_LIST_AFTER = '''    from backend.whatsapp_native_private import filter_cron_jobs
    visible = filter_cron_jobs(list_jobs(include_disabled=a["include_disabled"]))
    jobs = [_format_job(job) for job in visible]'''


def install(root):
    changes = {
        'gateway/run_turn_runner.py': ((TOOL_PRIVATE, TOOL_NATIVE),),
        'cron/scheduler_delivery.py': ((CRON_DELIVERY_BEFORE, CRON_DELIVERY_AFTER),),
        'cron/scheduler.py': (
            (SCOPE_INIT_BEFORE, SCOPE_INIT_AFTER),
            (SCOPE_ENTER_BEFORE, SCOPE_ENTER_AFTER),
            (SCOPE_EXIT_BEFORE, SCOPE_EXIT_AFTER),
            (AGENT_SETUP_BEFORE, AGENT_SETUP_AFTER),
            (AGENT_TOOLS_BEFORE, AGENT_TOOLS_AFTER),
        ),
        'tools/cronjob_tools.py': ((CRON_HANDLER_BEFORE, CRON_HANDLER_AFTER), (CRON_LIST_BEFORE, CRON_LIST_AFTER)),
    }
    root = root.resolve(strict=True)
    updated = {}
    for rel, replacements in changes.items():
        path = root / rel
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            raise ValueError('native_whatsapp_cron_requires_regular_sources')
        content = path.read_text()
        for index, (before, after) in enumerate(replacements):
            content = replace_once(content, before, after, f'native_cron_{path.name}_{index}')
        compile(content, str(path), 'exec')
        updated[path] = content
    for path, content in updated.items():
        if path.read_text() != content:
            path.write_text(content)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hermes-root', type=Path, default=Path('/opt/hermes'))
    install(parser.parse_args().hermes_root)
