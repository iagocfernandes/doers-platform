"""Add a tenant-only logout route; no changes to the shared/live Hermes source."""
from pathlib import Path
path=Path('/opt/hermes/scripts/whatsapp-bridge/bridge.js')
text=path.read_text()
start=text.find('// Tenant-only owner disconnect;')
end=text.find('// Health check',start)
assert start>=0 and end>start
text=text[:start]+'''// Tenant-only owner disconnect; loopback inside the tenant network namespace.
app.post('/doers/disconnect', async (_req, res) => {
  try {
    if (sock && sock.authState?.creds?.registered) await sock.logout();
    else if (sock) sock.end();
    connectionState = 'disconnected';
    res.json({status:'disconnected',authenticated:false});
    setTimeout(() => process.exit(0), 100);
  } catch { res.status(503).json({error:'disconnect_failed'}); }
});
'''+text[end:]
path.write_text(text)
