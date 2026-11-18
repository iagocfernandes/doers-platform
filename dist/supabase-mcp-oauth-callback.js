const url = new URL(location.href);
const params = url.searchParams;
const feedback = document.querySelector('[data-callback-status]');
history.replaceState(null,'',url.pathname);
const state = params.get('state'), code = params.get('code'), iss = params.get('iss'), error = params.get('error');
const single = key => params.getAll(key).length <= 1;
const validState = typeof state === 'string' && /^[A-Za-z0-9_-]{32,128}$/.test(state);
const validCode = typeof code === 'string' && /^[\x21-\x7e]{1,2048}$/.test(code);
const validError = typeof error === 'string' && /^[a-z_]{1,80}$/.test(error);
const validIssuer = iss === null || iss === 'https://api.supabase.com';
const validReturn = validState && validIssuer && ['state','code','iss','error'].every(single) &&
  (validCode && error === null || validError && code === null);

if (validReturn && typeof BroadcastChannel === 'function') {
  const channel = new BroadcastChannel('doers-supabase-mcp');
  const message = {state};
  if (validError) message.error = error;
  else {message.code = code; if (iss) message.iss = iss;}
  channel.postMessage(message);
  channel.close();
  feedback.textContent = validError ? 'Autorização interrompida. Volte à Doers para tentar novamente.' : 'Volte à aba da Doers para acompanhar a confirmação.';
} else feedback.textContent = 'Não foi possível encaminhar a autorização. Volte à Doers e gere outro link.';
