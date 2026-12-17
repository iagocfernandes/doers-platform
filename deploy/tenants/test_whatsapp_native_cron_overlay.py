import unittest

import whatsapp_native_cron_overlay as overlay


class NativeCronOverlayTests(unittest.TestCase):
    def test_native_hook_preserves_tools_without_doers_behavior_overrides(self):
        changed = overlay.replace_once(
            overlay.TOOL_PRIVATE, overlay.TOOL_PRIVATE, overlay.TOOL_NATIVE, 'fixture_tool_hook')
        self.assertIn('toolsets(ctx.source, ctx.message, native_tools)', changed)
        for removed in ('DOERS_WHATSAPP_CODEX_REASONING_EFFORT', 'CONNECTOR_PROMPT',
                        'Agora em São Paulo', 'parse_reasoning_effort'):
            self.assertNotIn(removed, changed)
        compile('async def fixture(ctx, runner, platform_key, reasoning_config):\n' + changed,
                '<native-tool-hook>', 'exec')

    def test_scheduled_delivery_is_scoped_around_live_and_fallback_lanes(self):
        changed = overlay.replace_once(
            overlay.CRON_DELIVERY_BEFORE, overlay.CRON_DELIVERY_BEFORE,
            overlay.CRON_DELIVERY_AFTER, 'fixture_cron_delivery')
        self.assertIn('with cron_delivery_route(job, t.platform_name, t.chat_id):', changed)
        scope = changed.index('with cron_delivery_route')
        self.assertGreater(changed.index('_deliver_via_live_adapter', scope), scope)
        self.assertGreater(changed.index('_deliver_standalone', scope), scope)
        compile('def fixture(job, t, cleaned_delivery_content, media_files, delivery_errors, '
                'unverified_targets):\n' + changed + '\n        return delivered',
                '<native-cron-delivery>', 'exec')

    def test_cron_worker_binds_owner_origin_and_connected_reads_without_session_globals(self):
        self.assertIn('enter_cron_job(self._doers_cron_job)', overlay.SCOPE_ENTER_AFTER)
        self.assertIn('exit_cron_job(self._doers_cron_token)', overlay.SCOPE_EXIT_AFTER)
        self.assertIn('cron_toolsets(job, _resolve_cron_enabled_toolsets(job, _cfg))',
                      overlay.AGENT_TOOLS_AFTER)
        combined = overlay.SCOPE_ENTER_AFTER + overlay.SCOPE_EXIT_AFTER + overlay.AGENT_TOOLS_AFTER
        self.assertNotIn('HERMES_SESSION_', combined)

    def test_native_cron_handler_applies_owner_and_origin_guard(self):
        self.assertIn('args = cron_arguments(args)', overlay.CRON_HANDLER_AFTER)
        self.assertNotIn('cron_arguments', overlay.CRON_HANDLER_BEFORE)
        self.assertIn('filter_cron_jobs(list_jobs(', overlay.CRON_LIST_AFTER)


if __name__ == '__main__':
    unittest.main()
