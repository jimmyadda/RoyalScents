(() => {
  const trigger = document.querySelector('.accessibility-trigger');
  const panel = document.querySelector('.accessibility-panel');
  if (!trigger || !panel) return;

  const key = 'ori-accessibility';
  const defaults = { font: 0, contrast: false, grayscale: false, links: false, readable: false };
  let settings = defaults;
  try { settings = { ...defaults, ...JSON.parse(localStorage.getItem(key) || '{}') }; } catch (_) {}

  const apply = () => {
    const root = document.documentElement;
    root.dataset.accessibilityFont = String(settings.font);
    for (const name of ['contrast', 'grayscale', 'links', 'readable']) {
      root.toggleAttribute(`data-accessibility-${name}`, Boolean(settings[name]));
      panel.querySelector(`[data-accessibility="${name}"]`)?.setAttribute('aria-pressed', String(Boolean(settings[name])));
    }
    panel.querySelector('[data-accessibility="font"]')?.setAttribute('aria-pressed', String(settings.font > 0));
    localStorage.setItem(key, JSON.stringify(settings));
  };

  const setOpen = (open) => {
    panel.hidden = !open;
    trigger.setAttribute('aria-expanded', String(open));
    if (open) panel.querySelector('button')?.focus();
    else trigger.focus();
  };

  trigger.addEventListener('click', () => setOpen(panel.hidden));
  panel.querySelector('.accessibility-close').addEventListener('click', () => setOpen(false));
  panel.addEventListener('click', (event) => {
    const action = event.target.closest('[data-accessibility]')?.dataset.accessibility;
    if (!action) return;
    if (action === 'reset') settings = { ...defaults };
    else if (action === 'font') settings.font = (settings.font + 1) % 4;
    else settings[action] = !settings[action];
    apply();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !panel.hidden) setOpen(false);
  });
  apply();
})();
