// The person's theme, applied before the page paints (Phase 7.2). The server writes data-theme
// and data-density on <html> from the person's saved look, and the class is-dark when the theme
// is dark; for "system" this script follows the device, now and when it changes. Loaded in <head>
// without defer, on purpose: the page must not paint in the wrong theme first.
'use strict';
(() => {
  const html = document.documentElement;
  const media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  const apply = () => {
    const t = html.dataset.theme;
    html.classList.toggle('is-dark', t === 'dark' || (t === 'system' && !!media && media.matches));
  };
  apply();
  if (media && media.addEventListener) media.addEventListener('change', apply);
  // pages that lay out differently when compact (the records list) listen for this
  const changed = () => document.dispatchEvent(new CustomEvent('pc:look'));
  // phones always get the comfortable layout (look.css does the same for the styles)
  const narrow = window.matchMedia ? window.matchMedia('(max-width: 760px)') : null;
  if (narrow && narrow.addEventListener) narrow.addEventListener('change', changed);
  // the account menu changes the look without reloading the page
  window.PCLook = {
    set(look) {
      if (look.density) html.dataset.density = look.density;
      if (look.theme) html.dataset.theme = look.theme;
      apply();
      changed();
    },
    compact: () => html.dataset.density === 'compact' && !(narrow && narrow.matches),
  };
})();
