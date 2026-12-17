"""Add managed binary uploads to an already-enrolled Hermes image."""
import argparse
from pathlib import Path

from whatsapp_access_overlay import replace_once


SEND_GUARD = "    await doersAuthorize(chatId, payload?.react ? 'reaction' : 'message');"
MEDIA_GUARD = """    const hasMedia = ['document', 'image', 'audio', 'video'].some(key => Buffer.isBuffer(payload?.[key]));
    await doersAuthorize(chatId, hasMedia ? 'media' : payload?.react ? 'reaction' : 'message');"""
FILE_PATH_ROUTE = "app.post('/send-media', async (req, res) => {"
CLOSE_FILE_PATH_ROUTE = FILE_PATH_ROUTE + """
  if (doersManaged()) return res.status(403).json({error:'unsupported_managed_operation'});"""
REACTION_ROUTE = "app.post('/doers/reaction', async (req, res) => {"
MEDIA_ROUTE = r"""
// Binary data only. Never open a client-provided path or fetch a media URL here.
app.post('/doers/media', (req, res, next) => {
  if (!doersManaged() || !sock || connectionState !== 'connected') return res.status(503).json({error:'unavailable'});
  if (!req.is('application/octet-stream') || !/^[A-Za-z0-9_-]{32,128}$/.test(req.get('X-Doers-Ticket') || '')) {
    return res.status(403).json({error:'denied'});
  }
  next();
}, express.raw({type:'application/octet-stream', limit:20 * 1024 * 1024, inflate:false}), async (req, res) => {
  const chat = req.get('X-Doers-Chat');
  const mime = req.get('X-Doers-Mime');
  const kind = req.get('X-Doers-Media-Kind');
  if (!Buffer.isBuffer(req.body) || !req.body.length || !chat ||
      !/^(?:document|image|video|audio)$/.test(kind || '') ||
      !/^[a-z0-9.+-]+\/[a-z0-9.+-]+$/i.test(mime || '')) return res.status(400).json({error:'invalid_media'});
  try {
    const name = decodeURIComponent(req.get('X-Doers-Filename') || '');
    const caption = decodeURIComponent(req.get('X-Doers-Caption') || '');
    if (!name.trim() || [...name].length > 180 || /[\/\\\p{C}]/u.test(name) || name === '.' || name === '..'
        || Buffer.byteLength(caption) > 1024) return res.status(400).json({error:'invalid_media'});
    const inline = {image:['image/jpeg','image/png','image/webp'], video:['video/mp4'],
      audio:['audio/ogg','audio/opus','audio/mpeg','audio/mp4','audio/x-m4a','audio/aac']};
    const mediaType = inline[kind]?.includes(mime) ? kind : 'document';
    const payload = {[mediaType]:req.body, mimetype:mime};
    if (mediaType === 'document') payload.fileName = name;
    if (mediaType === 'audio') payload.ptt = ['audio/ogg','audio/opus'].includes(mime);
    if (caption && mediaType !== 'audio') payload.caption = caption;
    const sent = await doersRequest.run({ticket:req.get('X-Doers-Ticket')}, () => sendWithTimeout(chat, payload));
    if (!sent?.key?.id) return res.status(502).json({error:'delivery_unconfirmed'});
    trackSentMessageId(sent);
    return res.json({success:true, messageId:sent.key.id});
  } catch { return res.status(502).json({error:'delivery_unconfirmed'}); }
});
""" + REACTION_ROUTE

TOOL_ASSIGNMENT = '                ctx.enabled_toolsets = toolsets(ctx.source, ctx.message, native_tools)'
MEDIA_GUIDANCE = TOOL_ASSIGNMENT + '''
                from backend.whatsapp_native_private import media_guidance
                if doers_file_guidance := media_guidance(ctx.source):
                    combined_ephemeral = "\\n\\n".join(p for p in (combined_ephemeral, doers_file_guidance) if p)'''


def install(root):
    root = root.resolve(strict=True)
    changes = {
        'scripts/whatsapp-bridge/bridge.js': [(SEND_GUARD, MEDIA_GUARD), (REACTION_ROUTE, MEDIA_ROUTE),
                                              (FILE_PATH_ROUTE, CLOSE_FILE_PATH_ROUTE)],
        'plugins/platforms/whatsapp/adapter.py': [
            # Outgoing paths belong to a mutable outbox. The quote cache otherwise
            # reopens that path at a later turn, after the file may have changed.
            ('        if result.success and result.message_id:\n            # A later quote of this attachment',
             '        if result.success and result.message_id and os.environ.get("DOERS_WHATSAPP_ACCESS_MANAGED") != "1":\n'
             '            # A later quote of this attachment'),
            ('method == "post" and path in ("send", "edit", "typing", "read")',
             'method == "post" and path in ("send", "edit", "typing", "read", "send-media")'),
        ],
        'gateway/run_turn_runner.py': [(TOOL_ASSIGNMENT, MEDIA_GUIDANCE)],
    }
    updated = {}
    for rel, replacements in changes.items():
        path = root / rel
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            raise ValueError('whatsapp_media_requires_regular_sources')
        content = path.read_text()
        for index, (before, after) in enumerate(replacements):
            content = replace_once(content, before, after, f'media_{path.name}_{index}')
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
