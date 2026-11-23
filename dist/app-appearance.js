(() => {
  const storageKey = 'doers-color-scheme';
  const modes = new Set(['light', 'dark', 'system']);
  const systemDark = matchMedia('(prefers-color-scheme: dark)');
  const themeColor = document.querySelector('meta[name="theme-color"]');
  let preference = 'system';

  try {
    const saved = localStorage.getItem(storageKey);
    if (modes.has(saved)) preference = saved;
  } catch {}

  function applyAppearance() {
    const dark = preference === 'system' ? systemDark.matches : preference === 'dark';
    document.documentElement.dataset.colorScheme = dark ? 'dark' : 'light';
    if (themeColor) themeColor.content = dark ? '#191919' : '#f7f7f5';
  }

  // Resolve the saved choice before the browser loads the app's stylesheets.
  applyAppearance();
  systemDark.addEventListener('change', () => {
    if (preference === 'system') applyAppearance();
  });

  document.addEventListener('DOMContentLoaded', () => {
    const options = document.querySelector('#account-appearance-options');
    if (!options) return;
    const radios = Array.from(options.querySelectorAll('input[type="radio"]'));
    const current = document.querySelector('#account-appearance-current');

    function showPreference(radio) {
      radio.checked = true;
      current.textContent = radio.labels[0].textContent.trim();
    }

    showPreference(radios.find(radio => radio.value === preference));
    options.addEventListener('change', event => {
      const radio = event.target;
      if (!radios.includes(radio) || !radio.checked) return;
      preference = radio.value;
      applyAppearance();
      showPreference(radio);
      try { localStorage.setItem(storageKey, preference); } catch {}
    });
  });
})();
