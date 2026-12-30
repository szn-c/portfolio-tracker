// Wspólne klocki: tworzenie elementów, formaty, zapytania, panel, menu i przytrzymanie.

export const $ = (id) => document.getElementById(id);

const ICONS = {
  home: 'M4 19h16M6 15l4-5 4 3 5-7',
  list: 'M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01',
  chart: 'M5 20V10M12 20V4M19 20v-7',
  coins: 'M12 3v18M16.5 7.500C16 6 14.300 5.500 12 5.500c-2.500 0-4.500 1-4.500 3S9.500 11.500 12 12s4.700 1.200 4.700 3.300-2.200 3.200-4.700 3.200-4.500-.9-5-2.500',
  shield: 'M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z',
  swap: 'M4 8h14M14 4l4 4-4 4M20 16H6M10 12l-4 4 4 4',
  data: 'M12 16V4M7 9l5-5 5 5M4 16v4h16v-4',
  more: 'M5 12h.01M12 12h.01M19 12h.01',
  plus: 'M12 5v14M5 12h14',
  refresh: 'M20 11a8 8 0 1 0-2 6M20 5v6h-6',
  x: 'M6 6l12 12M18 6 6 18',
  pen: 'm4 20 1-5L16 4l4 4L9 19z',
  trash: 'M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13',
  table: 'M4 5h16v14H4zM4 10h16M10 10v9',
  tag: 'M4 12V4h8l8 8-8 8zM8 8h.01',
  check: 'm5 13 4 4L19 7',
  save: 'M12 4v12M7 11l5 5 5-5M4 20h16',
  phone: 'M8 3h8a1.500 1.500 0 0 1 1.500 1.500v15A1.500 1.500 0 0 1 16 21H8a1.500 1.500 0 0 1-1.500-1.500v-15A1.500 1.500 0 0 1 8 3M11 18h2',
  sun: 'M12 4v2M12 18v2M4 12h2M18 12h2M6.34 6.34l1.42 1.42M16.24 16.24l1.42 1.42M6.34 17.66l1.42-1.42M16.24 7.76l1.42-1.42M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0',
  moon: 'M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5',
};

const darkQuery = matchMedia('(prefers-color-scheme: dark)');
export const theme = {
  get: () => localStorage.getItem('motyw') || 'auto',
  resolved: () => {
    const pref = theme.get();
    return pref === 'dark' || (pref !== 'light' && darkQuery.matches) ? 'dark' : 'light';
  },
  apply() {
    const active = theme.resolved();
    document.documentElement.dataset.theme = active;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = active === 'dark' ? '#111110' : '#F7F6F2';
    return active;
  },
  set(value) {
    if (value === 'auto') localStorage.removeItem('motyw');
    else localStorage.setItem('motyw', value);
    return theme.apply();
  },
  toggle: () => theme.set(theme.resolved() === 'dark' ? 'light' : 'dark'),
  onSystemChange: (fn) => darkQuery.addEventListener('change', () => { if (theme.get() === 'auto') { theme.apply(); fn(); } }),
};

export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('class', 'i');
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(svg.namespaceURI, 'path');
  path.setAttribute('d', ICONS[name]);
  if (name === 'more') path.setAttribute('stroke-width', '4');
  svg.append(path);
  return svg;
}

/** h('div.klasa', {atrybuty}, ...dzieci). Tekst zawsze trafia jako tekst, nigdy jako HTML. */
export function h(spec, props, ...children) {
  if (props === null || typeof props !== 'object' || props instanceof Node || Array.isArray(props)) {
    children.unshift(props);
    props = {};
  }
  const [tag, ...classes] = spec.split('.');
  const element = document.createElement(tag || 'div');
  if (classes.length) element.className = classes.join(' ');
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith('on')) element.addEventListener(key.slice(2), value);
    else if (key === 'style') Object.assign(element.style, value);
    else if (key === 'value') element.value = value;
    else element.setAttribute(key, value === true ? '' : value);
  }
  element.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return element;
}

const number = (digits, extra = {}) =>
  new Intl.NumberFormat('pl-PL', { minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: 'always', ...extra });
const whole = number(0), cents = number(2), upTo = new Intl.NumberFormat('pl-PL', { maximumFractionDigits: 6 });
const signed = { signDisplay: 'exceptZero' };
const wholeSigned = number(0, signed), centsSigned = number(2, signed);
const percent = number(1, { style: 'percent' }), percentSigned = number(1, { style: 'percent', ...signed });
const minus = (text) => text.replace('-', '−');

export const fmt = {
  zl: (v) => (v == null ? '–' : `${minus(whole.format(v))} zł`),
  zl2: (v) => (v == null ? '–' : `${minus(cents.format(v))} zł`),
  dzl: (v) => (v == null ? '–' : `${minus(wholeSigned.format(v))} zł`),
  dzl2: (v) => (v == null ? '–' : `${minus(centsSigned.format(v))} zł`),
  num: (v, digits = 2) => (v == null ? '–' : minus(number(digits).format(v))),
  qty: (v) => (v == null ? '–' : minus(upTo.format(v))),
  pct: (v) => (v == null ? '–' : minus(percent.format(v))),
  dpct: (v) => (v == null ? '–' : minus(percentSigned.format(v))),
  short: (v) => {
    const size = Math.abs(v);
    if (size >= 1e6) return `${minus(upTo.format(+(v / 1e6).toFixed(2)))} mln`;
    if (size >= 1e4) return `${minus(upTo.format(+(v / 1e3).toFixed(1)))} tys.`;
    return minus(whole.format(v));
  },
  day: (iso) => new Date(`${iso.slice(0, 10)}T12:00`).toLocaleDateString('pl-PL', { day: 'numeric', month: 'long', year: 'numeric' }),
  dayShort: (iso) => new Date(`${iso.slice(0, 10)}T12:00`).toLocaleDateString('pl-PL', { day: 'numeric', month: 'short', year: 'numeric' }),
  month: (iso) => new Date(`${iso.slice(0, 7)}-15T12:00`).toLocaleDateString('pl-PL', { month: 'long', year: 'numeric' }),
};
export const tone = (v) => (v > 0.004 ? 'up' : v < -0.004 ? 'down' : '');
export const tonePct = (v) => (v > 0.0004 ? 'up' : v < -0.0004 ? 'down' : '');

export async function api(path, { method = 'GET', body } = {}) {
  const options = { method };
  if (body instanceof FormData) options.body = body;
  else if (body) {
    options.body = JSON.stringify(body);
    options.headers = { 'Content-Type': 'application/json' };
  }
  let response;
  try {
    response = await fetch(`/api/${path}`, options);
  } catch {
    throw new Error('Program nie odpowiada. Sprawdź, czy okno z uruchomionym programem jest otwarte.');
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? 'Sprawdź, czy wszystkie pola są poprawnie wypełnione.' : data.detail;
    const error = new Error(detail || `Błąd ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return data;
}

let toastTimer;
export function toast(message) {
  clearTimeout(toastTimer);
  $('toast').textContent = message;
  $('toast').hidden = false;
  toastTimer = setTimeout(() => ($('toast').hidden = true), 4500);
}

export function segmented(label, options, current, onpick) {
  const box = h('div.seg', { role: 'group', 'aria-label': label },
    options.map(([value, text]) =>
      h('button', { type: 'button', 'aria-pressed': String(value === current), onclick: () => onpick(value) }, text)));
  requestAnimationFrame(() => {
    const chosen = box.querySelector('[aria-pressed="true"]');
    if (chosen && box.scrollWidth > box.clientWidth) box.scrollLeft = chosen.offsetLeft - box.offsetLeft - (box.clientWidth - chosen.offsetWidth) / 2;
  });
  return box;
}

// Panel

let returnFocus = null;
const dim = () => ($('dim').hidden = $('menu').hidden && $('sheet').hidden);

export function sheet(title, body, footer = []) {
  if ($('sheet').hidden) returnFocus = document.activeElement;
  $('toast').hidden = true;
  closeMenu();
  const heading = h('h2', { id: 'sheet-title', tabindex: '-1' }, title);
  $('sheet').replaceChildren(
    h('header', heading, h('button.btn.icon.ghost', { type: 'button', 'aria-label': 'Zamknij', onclick: closeSheet }, icon('x'))),
    h('div.body', body),
    // Na telefonie krzyżyk jest poza zasięgiem kciuka, więc panel bez własnych przycisków dostaje „Zamknij” na dole.
    footer.length ? h('footer', footer) : h('footer.close', h('button.btn', { type: 'button', onclick: closeSheet }, 'Zamknij')));
  $('sheet').hidden = false;
  dim();
  heading.focus({ preventScroll: true });
}

export function closeSheet() {
  $('sheet').hidden = true;
  dim();
  if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
}

// Menu: otwiera je przycisk z kropkami, przytrzymanie palcem albo prawy przycisk myszy

export function menu(x, y, title, items) {
  const box = $('menu');
  box.replaceChildren(
    h('p', title),
    ...items.filter(Boolean).map(([name, text, action]) =>
      h('button', { type: 'button', role: 'menuitem', onclick: () => { closeMenu(); action(); } }, icon(name), text)));
  box.hidden = false;
  dim();
  const { offsetWidth: w, offsetHeight: tall } = box;
  const top = y + tall + 12 > innerHeight ? y - tall - 12 : y + 12;
  box.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, x - w / 2))}px`;
  box.style.top = `${Math.max(8, Math.min(innerHeight - tall - 8, top))}px`;
  if (!holding) box.querySelector('button')?.focus({ preventScroll: true });
}

export function closeMenu() {
  $('menu').hidden = true;
  dim();
}

export const menuButton = (label, open) =>
  h('button.btn.icon.ghost', {
    type: 'button', 'aria-label': label, 'aria-haspopup': 'menu',
    onclick: (event) => {
      event.stopPropagation();
      const box = event.currentTarget.getBoundingClientRect();
      open(box.left + box.width / 2, box.bottom - 12);
    },
  }, icon('more'));

let holding = false, muteUntil = 0;

/** Przytrzymanie 450 ms. Palec można przesunąć na wybraną opcję i puścić. */
export function holdable(element, open) {
  let timer, start;
  const cancel = () => { clearTimeout(timer); element.classList.remove('press'); };
  element.dataset.hold = '';
  element.addEventListener('pointerdown', (event) => {
    if (event.button || event.target.closest('.btn')) return;
    start = [event.clientX, event.clientY];
    element.classList.add('press');
    timer = setTimeout(() => {
      cancel();
      holding = true;
      navigator.vibrate?.(12);
      open(...start);
    }, 450);
  });
  element.addEventListener('pointermove', (event) => {
    if (start && Math.hypot(event.clientX - start[0], event.clientY - start[1]) > 9) cancel();
  });
  for (const name of ['pointerup', 'pointercancel', 'pointerleave']) element.addEventListener(name, cancel);
  element.addEventListener('contextmenu', (event) => {
    event.preventDefault();
    cancel();
    if (!holding) open(event.clientX, event.clientY);
  });
  return element;
}

const underFinger = (event) => document.elementFromPoint(event.clientX, event.clientY)?.closest('#menu button');
addEventListener('pointermove', (event) => {
  if (!holding) return;
  for (const button of $('menu').querySelectorAll('button')) button.classList.toggle('hot', button === underFinger(event));
});
addEventListener('pointerup', (event) => {
  if (!holding) return;
  holding = false;
  muteUntil = performance.now() + 150;
  const chosen = underFinger(event);
  if (chosen) chosen.dispatchEvent(new MouseEvent('click', { bubbles: true }));
}, true);
addEventListener('pointercancel', () => (holding = false), true);
addEventListener('click', (event) => {
  if (event.isTrusted && event.detail && performance.now() < muteUntil) { event.stopPropagation(); event.preventDefault(); }
}, true);
document.addEventListener('touchmove', (event) => { if (holding) event.preventDefault(); }, { passive: false });

$('dim').addEventListener('click', () => ($('menu').hidden ? closeSheet() : closeMenu()));
addEventListener('keydown', (event) => {
  const menuOpen = !$('menu').hidden, sheetOpen = !$('sheet').hidden;
  if (event.key === 'Escape') return menuOpen ? closeMenu() : sheetOpen ? closeSheet() : undefined;
  if (!menuOpen && !sheetOpen) return;
  const box = menuOpen ? $('menu') : $('sheet');
  const items = [...box.querySelectorAll('button, input, select, textarea, summary, [tabindex="0"]')].filter((e) => e.offsetParent);
  const at = items.indexOf(document.activeElement);
  if (menuOpen && /^Arrow(Up|Down)$/.test(event.key)) {
    event.preventDefault();
    items[(at + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length].focus();
  } else if (event.key === 'Tab' && items.length && (event.shiftKey ? at <= 0 : at === items.length - 1)) {
    event.preventDefault();
    items.at(event.shiftKey ? -1 : 0).focus();
  }
});
