"""Keep managed WhatsApp policy while dispatching authorized DMs to native Hermes."""

import argparse
from pathlib import Path

from whatsapp_access_overlay import JS_INGRESS_AFTER, ADAPTER_AFTER, ADMIT_AFTER, replace_once

BRIDGE_PRIVATE = JS_INGRESS_AFTER.split('      // Doers:', 1)[0] + '''
      let doersPrivateRoute = null;
      if (doersManaged()) {
        if (!chatId.endsWith('@g.us') && !chatId.endsWith('@s.whatsapp.net') && !chatId.endsWith('@lid')) continue;
        if (recentlySentIds.has(msg.key.id)) continue;
        const input = doersManagedEvent({msg, chatId, senderId:resolvedSenderId, botIds, isGroup});
        if (process.env.DOERS_WHATSAPP_NATIVE_PRIVATE === '1' && type === 'notify' && !isGroup && !input.fromMe) {
          try {
            const native = await doersRpc({operation:'whatsapp_native_ingress',
              chat_id:input.chatId, sender_id:input.senderId, text:input.body});
            if (native?.allowed === true) doersPrivateRoute = input.chatId;
          } catch {}
        }
        if (!doersPrivateRoute) {
          messageQueue.push(input);
          if (messageQueue.length > MAX_QUEUE_SIZE) messageQueue.shift();
          continue;
        }
      }'''

ADAPTER_PRIVATE = '''        if __import__("os").environ.get("DOERS_WHATSAPP_ACCESS_MANAGED") == "1":
            from gateway.doers_whatsapp_access import submit_bridge_event
            from backend.whatsapp_native_private import enabled, request
            if not enabled() or data.get("doersNativePrivate") is not True:
                await submit_bridge_event(data)
                return None
            if data.get("isGroup") or data.get("fromMe") or data.get("fromOwner"):
                return None
            permission = await asyncio.to_thread(request, "route", data.get("chatId"), data.get("senderId"))
            if permission.get("allowed") is not True:
                return None
            data = dict(data, senderName=permission.get("first_name") or "")
        try:
            if not self._should_process_message(data):'''

INBOUND_PRIVATE = '''        source = event.source
        if __import__("os").environ.get("DOERS_WHATSAPP_ACCESS_MANAGED") == "1":
            _doers_platform = getattr(source, "platform", None)
            if str(getattr(_doers_platform, "value", _doers_platform)).lower() == "whatsapp":
                import asyncio
                from backend.whatsapp_native_private import enabled, request
                raw = getattr(event, "raw_message", None)
                if (not enabled() or not isinstance(raw, dict) or raw.get("doersNativePrivate") is not True
                        or source.chat_type != "dm" or source.profile not in (None, "", "default")
                        or source.chat_id != raw.get("chatId") or source.user_id != raw.get("senderId")):
                    return None
                permission = await asyncio.to_thread(request, "route", source.chat_id, source.user_id)
                if permission.get("allowed") is not True:
                    return None
        # getattr(self, ...) throughout: bare test runners build GatewayRunner via object.__new__.'''

TOOL_ANCHOR = '        runner._reasoning_config = reasoning_config\n'
TOOL_PRIVATE = '''        if platform_key == "whatsapp":
            from backend.whatsapp_native_private import CONNECTOR_PROMPT, enabled, toolsets
            if enabled():
                from hermes_constants import parse_reasoning_effort
                effort = __import__("os").environ.get("DOERS_WHATSAPP_CODEX_REASONING_EFFORT")
                if effort in ("low", "medium", "high"):
                    reasoning_config = parse_reasoning_effort(effort)
                from datetime import datetime
                from zoneinfo import ZoneInfo
                native_tools = ctx.enabled_toolsets
                if native_tools is None:
                    from hermes_cli.tools_config import _get_platform_tools
                    native_tools = _get_platform_tools(ctx.user_config or {}, "whatsapp")
                ctx.enabled_toolsets = list(dict.fromkeys([*native_tools, *toolsets(ctx.source, ctx.message)]))
                _local_now = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(timespec="minutes")
                combined_ephemeral = "\\n\\n".join(p for p in (combined_ephemeral, CONNECTOR_PROMPT, f"Agora em São Paulo: {_local_now}.") if p)
''' + TOOL_ANCHOR


def install(root):
    changes = {
        'scripts/whatsapp-bridge/bridge.js': (
            (JS_INGRESS_AFTER, BRIDGE_PRIVATE),
            ('      messageStore.remember(msg);',
             '''      if (doersPrivateRoute) {
        event.doersNativePrivate = true;
        event.chatId = doersPrivateRoute;
        event.senderId = doersPrivateRoute;
      }
      messageStore.remember(msg);'''),
            ("  if (doersManaged() && ['/edit','/send-media','/send-poll','/send-location'].includes(req.path))",
             "  if (doersManaged() && (['/send-media','/send-poll','/send-location'].includes(req.path)"
             " || req.path === '/edit' && (process.env.DOERS_WHATSAPP_NATIVE_PRIVATE !== '1'"
             " || !/^[0-9]{4,40}@(s\\.whatsapp\\.net|lid)$/.test(req.body?.chatId || ''))))"),
        ),
        'plugins/platforms/whatsapp/adapter.py': (
            (ADAPTER_AFTER, ADAPTER_PRIVATE),
            ('        import aiohttp\n        return getattr(self._http_session, method)',
             '''        from backend.whatsapp_native_private import bridge_post, enabled
        if enabled() and method == "post" and path in ("send", "edit", "typing", "read"):
            return bridge_post(self, path, timeout, **kwargs)
        import aiohttp
        return getattr(self._http_session, method)'''),
            ('async with self._http_session.post(self._bridge_url("typing"), json={"chatId": to_whatsapp_jid(chat_id)}, timeout=aiohttp.ClientTimeout(total=5)):',
             'async with self._bridge_req("post", "typing", 5, json={"chatId": to_whatsapp_jid(chat_id)}):'),
            ('    async def _build_message_event(self, data: dict[str, Any]) -> Optional[MessageEvent]:',
             '''    async def _process_message_background(self, event: MessageEvent, session_key: str) -> None:
        from backend.whatsapp_native_private import delivery_route
        with delivery_route(event.raw_message):
            await super()._process_message_background(event, session_key)

    async def _build_message_event(self, data: dict[str, Any]) -> Optional[MessageEvent]:'''),
            ('            async with self._bridge_req("post", "read", 5, json={"key": key}) as resp:\n'
             '                if resp.status != 200:\n'
             '                    logger.warning("[%s] WhatsApp read receipt failed with HTTP %s", self.name, resp.status)',
             '''            from backend.whatsapp_native_private import delivery_route
            with delivery_route(data):
                async with self._bridge_req("post", "read", 5, json={"key": key}) as resp:
                    if resp.status != 200:
                        logger.warning("[%s] WhatsApp read receipt failed with HTTP %s", self.name, resp.status)'''),
        ),
        'gateway/run_inbound.py': ((ADMIT_AFTER, INBOUND_PRIVATE),),
        'gateway/run_turn_runner.py': ((TOOL_ANCHOR, TOOL_PRIVATE),),
    }
    root = root.resolve(strict=True)
    updated = {}
    for rel, replacements in changes.items():
        path = root / rel
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            raise ValueError('native_whatsapp_overlay_requires_regular_sources')
        content = path.read_text()
        for index, (before, after) in enumerate(replacements):
            content = replace_once(content, before, after, f'native_private_{path.name}_{index}')
        if path.suffix == '.py':
            compile(content, str(path), 'exec')
        updated[path] = content
    for path, content in updated.items():
        if path.read_text() != content:
            path.write_text(content)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hermes-root', type=Path, default=Path('/opt/hermes'))
    install(parser.parse_args().hermes_root)
