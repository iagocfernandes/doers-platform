#!/usr/bin/env python3
"""Build-time managed WhatsApp boundary for the reviewed native Hermes layout.

No opt-in is set here. An incompatible upstream layout aborts before any write.
"""
from __future__ import annotations

import argparse
import ast
from pathlib import Path

HERE = Path(__file__).resolve().parent
ADAPTER_BEFORE = '''        try:
            if not self._should_process_message(data):'''
ADAPTER_AFTER = '''        # Doers managed ingress: never construct a Hermes event, even on RPC failure.
        if __import__("os").environ.get("DOERS_WHATSAPP_ACCESS_MANAGED") == "1":
            try:
                from gateway.doers_whatsapp_access import submit_bridge_event
                await submit_bridge_event(data)
            except Exception:
                pass
            return None
        try:
            if not self._should_process_message(data):'''
ADMIT_BEFORE = '''        source = event.source
        # getattr(self, ...) throughout: bare test runners build GatewayRunner via object.__new__.'''
ADMIT_AFTER = '''        source = event.source
        # Doers: also reject legacy queued/internal WhatsApp before any bypass or context.
        if __import__("os").environ.get("DOERS_WHATSAPP_ACCESS_MANAGED") == "1":
            _doers_platform = getattr(source, "platform", None)
            if str(getattr(_doers_platform, "value", _doers_platform)).lower() == "whatsapp":
                return None
        # getattr(self, ...) throughout: bare test runners build GatewayRunner via object.__new__.'''
COMMON_BEFORE = '''    import shutil
    from hermes_constants import get_hermes_home
    install_bridge = Path(__file__).resolve().parents[2] / "scripts" / "whatsapp-bridge"
'''
COMMON_AFTER = '''    # Doers managed: every CLI/adapter consumer uses the immutable image tree.
    # Never probe/copy/update HERMES_HOME or adopt a stale writable bridge.
    if __import__("os").environ.get("DOERS_WHATSAPP_ACCESS_MANAGED") == "1":
        image_bridge = Path("/opt/hermes/scripts/whatsapp-bridge")
        if image_bridge.is_symlink() or not image_bridge.is_dir() or not (image_bridge / "bridge.js").is_file():
            raise RuntimeError("managed_whatsapp_bridge_missing")
        return image_bridge
''' + COMMON_BEFORE
SCRIPT_BEFORE = '''        self._bridge_script: str = extra.get("bridge_script", str(self._DEFAULT_BRIDGE_DIR / "bridge.js"))'''
SCRIPT_AFTER = '''        # The managed bridge is an image boundary; config/cache may not override it.
        self._bridge_script: str = ("/opt/hermes/scripts/whatsapp-bridge/bridge.js"
            if __import__("os").environ.get("DOERS_WHATSAPP_ACCESS_MANAGED") == "1"
            else extra.get("bridge_script", str(self._DEFAULT_BRIDGE_DIR / "bridge.js")))'''
JS_IMPORT = "import { AsyncLocalStorage } from 'node:async_hooks';\nimport { createConnection as doersConnect } from 'node:net';\nimport { downloadContentFromMessage } from '@whiskeysockets/baileys';\n"
JS_HELPERS = r'''
// Doers managed boundary. No authority or destination comes from message text.
const doersManaged = () => process.env.DOERS_WHATSAPP_ACCESS_MANAGED === '1';
const doersRequest = new AsyncLocalStorage();
const doersVoiceNotes = () => process.env.DOERS_WHATSAPP_VOICE_NOTES === '1';
const doersVoiceCache = new Map();
const doersAttachmentCache = new Map();
const doersAttachmentLimit = 4 * 1024 * 1024;
const doersVoiceByteLimit = 1024 * 1024;
function doersRpc(request) {
  return new Promise((resolve, reject) => {
    let done = false, buffer = '';
    const socket = doersConnect('/tenant/sockets/access/gateway.sock');
    const finish = (error, result) => {
      if (done) return;
      done = true; socket.destroy();
      error ? reject(new Error('WhatsApp authorization denied')) : resolve(result);
    };
    socket.setTimeout(1500, () => finish(true));
    socket.on('error', () => finish(true));
    socket.on('end', () => finish(true));
    socket.on('connect', () => socket.write(JSON.stringify(request) + '\n'));
    socket.on('data', chunk => {
      buffer += chunk.toString('utf8');
      if (Buffer.byteLength(buffer) > 16384) return finish(true);
      const newline = buffer.indexOf('\n');
      if (newline < 0) return;
      try {
        const result = JSON.parse(buffer.slice(0, newline));
        finish(Boolean(result.error), result.data);
      } catch { finish(true); }
    });
  });
}
function doersReady() {
  if (doersManaged()) void doersRpc({operation:'whatsapp_runtime_ready',surface:'bridge',version:1}).catch(() => {});
}
const doersReadyTimer = setInterval(doersReady, 20000);
doersReadyTimer.unref();
doersReady();
async function doersAuthorize(chatId, kind) {
  if (!doersManaged()) return;
  const ticket = doersRequest.getStore()?.ticket;
  if (typeof ticket !== 'string' || !ticket || ticket.length > 512) throw new Error('WhatsApp authorization denied');
  const result = await doersRpc({operation:'whatsapp_send_authorize', ticket, chat_id:chatId, kind});
  if (result?.allowed !== true) throw new Error('WhatsApp authorization denied');
}
function doersManagedEvent({msg, chatId, senderId, botIds, isGroup}) {
  const sender = normalizeWhatsAppId(senderId);
  const remoteAlt = normalizeWhatsAppId(msg.key.remoteJidAlt || '');
  // In DMs Baileys can address the chat by LID and identify the same sender by phone.
  // The broker requires one identity for both authorization and reply routing.
  const usePhone = !isGroup && chatId.endsWith('@lid') && remoteAlt === sender && /^\d{4,40}@s\.whatsapp\.net$/.test(remoteAlt);
  const content = getMessageContent(msg);
  const route = usePhone ? remoteAlt : chatId;
  const voice = content.audioMessage;
  const voiceNote = voice?.ptt === true;
  if (doersVoiceNotes() && voiceNote && !isGroup && msg.key.fromMe !== true && route === sender &&
      typeof voice.directPath === 'string' && /^\/v\/t[^\s\\#]+$/.test(voice.directPath) && voice.mediaKey instanceof Uint8Array &&
      Number(voice.seconds) > 0 && Number(voice.seconds) <= 60 &&
      Number(voice.fileLength) > 0 && Number(voice.fileLength) <= doersVoiceByteLimit) {
    const now = Date.now();
    for (const [id, item] of doersVoiceCache) if (item.expires <= now) doersVoiceCache.delete(id);
    doersVoiceCache.set(JSON.stringify([route, msg.key.id]), {
      media:{directPath:voice.directPath,mediaKey:voice.mediaKey}, expires:now + 120000,
    });
    if (doersVoiceCache.size > 32) doersVoiceCache.delete(doersVoiceCache.keys().next().value);
  }
  const attachment = content.imageMessage || content.documentMessage;
  const mime = attachment?.mimetype?.split(';')[0];
  const attachmentKind = ['image/jpeg','image/png','image/webp'].includes(mime) ?
    (content.imageMessage ? 'image' : 'document') :
    (content.documentMessage && ['text/plain','text/csv'].includes(mime) ? 'document' : null);
  const acceptedAttachment = attachmentKind && !isGroup && msg.key.fromMe !== true && route === sender &&
    typeof attachment.directPath === 'string' && /^\/v\/t[^\s\\#]+$/.test(attachment.directPath) &&
    attachment.mediaKey instanceof Uint8Array && Number(attachment.fileLength) > 0 &&
    Number(attachment.fileLength) <= doersAttachmentLimit;
  if (acceptedAttachment) {
    const now = Date.now();
    for (const [id, item] of doersAttachmentCache) if (item.expires <= now) doersAttachmentCache.delete(id);
    doersAttachmentCache.set(JSON.stringify([route, msg.key.id]), {
      media:{directPath:attachment.directPath,mediaKey:attachment.mediaKey},
      kind:attachmentKind, mime, expires:now + 120000,
    });
    if (doersAttachmentCache.size > 32) doersAttachmentCache.delete(doersAttachmentCache.keys().next().value);
  }
  const context = getContextInfo(content);
  const body = content.conversation || content.extendedTextMessage?.text || attachment?.caption || '';
  const media = ['imageMessage', 'videoMessage', 'audioMessage', 'documentMessage', 'stickerMessage'].some(key => Boolean(content[key]));
  return {
    messageId:msg.key.id, chatId:route, senderId:sender, voiceNote, attachment: Boolean(acceptedAttachment),
    isGroup, body:typeof body === 'string' ? body.slice(0, 16000) : '',
    hasMedia:media, mentionedIds:Array.isArray(context.mentionedJid) ? context.mentionedJid.map(normalizeWhatsAppId).slice(0,32) : [],
    botIds, hasQuotedMessage:Boolean(context.quotedMessage),
    quotedParticipant:normalizeWhatsAppId(context.participant || ''),
    fromMe:msg.key.fromMe === true, chatName:'',
  };
}
'''
JS_INGRESS_BEFORE = '''      const senderNumber = resolvedSenderId.replace(/@.*/, '');'''
JS_INGRESS_AFTER = JS_INGRESS_BEFORE + '''
      // Doers: before native allowlists, media extraction/cache, poll aggregation or reactions.
      if (doersManaged()) {
        if (chatId.endsWith('@g.us') || chatId.endsWith('@s.whatsapp.net') || chatId.endsWith('@lid')) {
          if (!recentlySentIds.has(msg.key.id)) {
            messageQueue.push(doersManagedEvent({msg, chatId, senderId:resolvedSenderId, botIds, isGroup}));
            if (messageQueue.length > MAX_QUEUE_SIZE) messageQueue.shift();
          }
        }
        continue;
      }'''
JS_MIDDLEWARE = '''
// Preserve ticket only in this HTTP request's async chain, never in Baileys payloads.
app.use((req, res, next) => {
  if (doersManaged() && ['/edit','/send-media','/send-poll','/send-location'].includes(req.path)) return res.status(403).json({error:'unsupported_managed_operation'});
  return doersRequest.run({ticket:req.body?.doersTicket}, next);
});
app.post('/doers/reaction', async (req, res) => {
  try {
    if (!doersManaged() || !sock || connectionState !== 'connected') return res.status(503).json({error:'unavailable'});
    const {chatId, messageId, emoji} = req.body || {};
    if (typeof chatId !== 'string' || typeof messageId !== 'string' || typeof emoji !== 'string' || !messageId || emoji.length > 16) return res.status(400).json({error:'invalid_reaction'});
    const sent = await sendWithTimeout(chatId, {react:{text:emoji,key:{remoteJid:chatId,id:messageId,fromMe:false}}});
    trackSentMessageId(sent);
    return res.json({success:true});
  } catch { return res.status(403).json({error:'denied'}); }
});

app.post('/doers/voice', async (req, res) => {
  if (!doersManaged() || !doersVoiceNotes() || !sock || connectionState !== 'connected') {
    return res.status(503).json({error:'unavailable'});
  }
  const {chatId, messageId, doersTicket} = req.body || {};
  if (![chatId, messageId, doersTicket].every(value => typeof value === 'string' && value.length > 0 && value.length <= 200)) {
    return res.status(400).json({error:'invalid_voice_request'});
  }
  const key = JSON.stringify([chatId, messageId]);
  let stream;
  try {
    const access = await doersRpc({operation:'whatsapp_voice_authorize', ticket:doersTicket, chat_id:chatId, message_id:messageId});
    if (access?.allowed !== true) return res.status(403).json({error:'denied'});
    const item = doersVoiceCache.get(key);
    doersVoiceCache.delete(key);
    if (!item || item.expires <= Date.now()) return res.status(404).json({error:'voice_unavailable'});
    stream = await downloadContentFromMessage(item.media, 'audio', {
      host:'mmg.whatsapp.net', options:{signal:AbortSignal.timeout(6500), redirect:'error'},
    });
    const chunks = [];
    let size = 0;
    for await (const chunk of stream) {
      size += chunk.length;
      if (size > doersVoiceByteLimit) return res.status(413).json({error:'voice_too_large'});
      chunks.push(chunk);
    }
    return res.type('application/octet-stream').send(Buffer.concat(chunks, size));
  } catch { return res.status(502).json({error:'voice_unavailable'}); }
  finally { stream?.destroy(); }
});
app.post('/doers/attachment', async (req, res) => {
  if (!doersManaged() || !sock || connectionState !== 'connected') {
    return res.status(503).json({error:'unavailable'});
  }
  const {chatId, messageId, doersTicket} = req.body || {};
  if (![chatId, messageId, doersTicket].every(value => typeof value === 'string' && value.length > 0 && value.length <= 200)) {
    return res.status(400).json({error:'invalid_attachment_request'});
  }
  const key = JSON.stringify([chatId, messageId]);
  let stream;
  try {
    const access = await doersRpc({operation:'whatsapp_attachment_authorize', ticket:doersTicket, chat_id:chatId, message_id:messageId});
    if (access?.allowed !== true) return res.status(403).json({error:'denied'});
    const item = doersAttachmentCache.get(key);
    doersAttachmentCache.delete(key);
    if (!item || item.expires <= Date.now()) return res.status(404).json({error:'attachment_unavailable'});
    stream = await downloadContentFromMessage(item.media, item.kind, {
      host:'mmg.whatsapp.net', options:{signal:AbortSignal.timeout(6500), redirect:'error'},
    });
    const chunks = [];
    let size = 0;
    for await (const chunk of stream) {
      size += chunk.length;
      if (size > doersAttachmentLimit) return res.status(413).json({error:'attachment_too_large'});
      chunks.push(chunk);
    }
    return res.set('X-Doers-Media-Type', item.mime).type('application/octet-stream').send(Buffer.concat(chunks, size));
  } catch { return res.status(502).json({error:'attachment_unavailable'}); }
  finally { stream?.destroy(); }
});

// Authenticated group metadata only; no chat/message bodies, URLs or avatar fetches.
app.get('/doers/groups', async (req, res) => {
  try {
    if (!doersManaged() || !sock || connectionState !== 'connected') return res.status(503).json({error:'unavailable'});
    const ticket = req.headers['x-doers-ticket'];
    if (typeof ticket !== 'string' || !ticket || ticket.length > 512) return res.status(403).json({error:'denied'});
    const authorized = await doersRpc({operation:'whatsapp_groups_authorize',ticket});
    if (authorized?.allowed !== true) return res.status(403).json({error:'denied'});
    const groups = await sock.groupFetchAllParticipating();
    const items = Object.values(groups).slice(0, 250).map(group => ({
      id:normalizeWhatsAppId(group.id), name:String(group.subject || '').slice(0,120),
      participant_count:Array.isArray(group.participants) ? group.participants.length : 0,
    })).filter(group => group.id.endsWith('@g.us'));
    return res.json({groups:items});
  } catch { return res.status(403).json({error:'denied'}); }
});
'''


def replace_once(text, before, after, label):
    if text.count(after) == 1:
        return text
    if text.count(before) != 1:
        raise ValueError(f"whatsapp_access_incompatible_{label}")
    return text.replace(before, after, 1)


def patch_bridge(text):
    text = replace_once(text, "import express from 'express';", JS_IMPORT + "import express from 'express';", "imports")
    text = replace_once(text, "  getMessageContent,", "  getMessageContent,\n  getContextInfo,", "context_import")
    text = replace_once(text, "let _sendQueue = Promise.resolve();", JS_HELPERS + "\nlet _sendQueue = Promise.resolve();", "helpers")
    text = replace_once(text, "  return enqueueSend(() => {\n    // Start the timer", "  return enqueueSend(async () => {\n    await doersAuthorize(chatId, payload?.react ? 'reaction' : 'message');\n    // Start the timer", "send_guard")
    text = replace_once(text, JS_INGRESS_BEFORE, JS_INGRESS_AFTER, "managed_ingress")
    text = replace_once(text, "      void maybeReactToAddressedInbound({ msg, event, type });", "      if (!doersManaged()) void maybeReactToAddressedInbound({ msg, event, type });", "reaction")
    text = replace_once(text, "// Poll for new messages (long-poll style)", JS_MIDDLEWARE + "\n// Poll for new messages (long-poll style)", "middleware")
    text = replace_once(text, "    await sock.sendPresenceUpdate('composing', chatId);", "    await doersAuthorize(chatId, 'typing');\n    await sock.sendPresenceUpdate('composing', chatId);", "typing")
    text = replace_once(text, "    await sock.readMessages(receiptKeys);", "    await doersAuthorize(receiptKeys[0].remoteJid, 'read');\n    await sock.readMessages(receiptKeys);", "read")
    return text


def install(root: Path):
    root = root.resolve(strict=True)
    paths = [root / "plugins/platforms/whatsapp/adapter.py", root / "gateway/run_inbound.py", root / "scripts/whatsapp-bridge/bridge.js", root / "gateway/platforms/whatsapp_common.py"]
    for path in paths:
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            raise ValueError("whatsapp_access_requires_regular_image_sources")
    adapter, inbound, bridge, common = (path.read_text() for path in paths)
    adapter = replace_once(adapter, "import asyncio\n", "import asyncio\nfrom gateway import doers_whatsapp_access as _doers_whatsapp_access  # installed boundary heartbeat\n", "adapter_heartbeat")
    adapter = replace_once(adapter, SCRIPT_BEFORE, SCRIPT_AFTER, "immutable_bridge_script")
    updated = [replace_once(adapter, ADAPTER_BEFORE, ADAPTER_AFTER, "adapter"),
               replace_once(inbound, ADMIT_BEFORE, ADMIT_AFTER, "admit"), patch_bridge(bridge),
               replace_once(common, COMMON_BEFORE, COMMON_AFTER, "immutable_bridge_resolver")]
    for source in (updated[0], updated[1], updated[3]):
        ast.parse(source)
    client_path = root / "gateway/doers_whatsapp_access.py"
    if client_path.is_symlink():
        raise ValueError("whatsapp_access_requires_regular_client")
    updated.append((HERE / "whatsapp_access_client.py").read_text())
    for path, source in zip(paths + [client_path], updated):
        if not path.exists() or path.read_text() != source:
            path.write_text(source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hermes-root", type=Path, default=Path("/opt/hermes"))
    install(parser.parse_args().hermes_root)
    print("whatsapp_access_overlay_applied")
