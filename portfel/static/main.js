import { $, api, h, icon, menu, segmented, theme, toast } from './ui.js';
import * as views from './views.js';

const PAGES = [
  ['pulpit', 'Pulpit', 'home'],
  ['pozycje', 'Pozycje', 'list'],
  ['wyniki', 'Wyniki', 'chart'],
  ['operacje', 'Operacje', 'swap'],
  ['dywidendy', 'Dywidendy', 'coins', true],
  ['limity', 'Limity i podatki', 'shield', true],
  ['dane', 'Dane', 'data', true],
];
const HIDDEN = [['telefon', 'Telefon']]; // wejście z zakładki Dane albo ze start-telefon.bat
const ALL = [...PAGES, ...HIDDEN];

export const app = {
  state: null,
  page: 'pulpit',
  scope: localStorage.getItem('zakres') || 'all',
  range: localStorage.getItem('okres') || 'MAX',
  data: null,
  render,
  reload,
  go,
  drawTop,
};

function go(page) {
  if (location.hash === `#${page}`) render();
  else location.hash = page;
}

function setScope(scope) {
  app.scope = scope;
  localStorage.setItem('zakres', scope);
  render();
}

app.setRange = (range) => {
  app.range = range;
  localStorage.setItem('okres', range);
  render();
};

function drawNav() {
  const extra = PAGES.filter((p) => p[3]).map((p) => p[0]);
  const link = ([page, name, glyph, secondary]) =>
    h(`button${secondary ? '.extra' : ''}`, { type: 'button', 'aria-current': app.page === page && 'page', onclick: () => go(page) }, icon(glyph), name);
  const more = h('button.more', { type: 'button', 'aria-haspopup': 'menu', 'aria-current': extra.includes(app.page) && 'page' }, icon('more'), 'Więcej');
  more.addEventListener('click', () => {
    const box = more.getBoundingClientRect();
    const accounts = app.state?.accounts || [];
    const scopes = accounts.length > 1 ? [['all', 'Wszystkie rachunki'], ...accounts.map((a) => [String(a.id), a.name])] : [];
    menu(box.left + box.width / 2, box.top, 'Więcej', [
      ...PAGES.filter((p) => p[3]).map(([page, name, glyph]) => [glyph, name, () => go(page)]),
      ...scopes.map(([id, name]) => [id === app.scope ? 'check' : 'list', name, () => setScope(id)]),
    ]);
  });
  $('nav').replaceChildren(h('div.brand', h('img', { src: 'icon.svg', alt: '' }), 'Portfel'), ...PAGES.map(link), more);
}

function quoteState() {
  const { quotes, demo } = app.state;
  if (demo) return '';
  if (quotes.running) return 'Pobieram kursy…';
  if (!quotes.finished_at) return '';
  return `Kursy z ${quotes.finished_at.slice(11, 16)}`;
}

function drawTop() {
  const { accounts, demo, quotes } = app.state;
  if (app.scope !== 'all' && !accounts.some((a) => String(a.id) === app.scope)) app.scope = 'all';
  const options = [['all', 'Wszystko'], ...accounts.map((a) => [String(a.id), a.name])];
  const dark = theme.resolved() === 'dark';
  const themeLabel = dark ? 'Przełącz na styl jasny (Alabaster)' : 'Przełącz na styl ciemny (Ciepły grafit)';
  $('top').replaceChildren(...[
    accounts.length > 1 ? segmented('Rachunek', options, app.scope, setScope) : h('strong', accounts[0]?.name || 'Portfel'),
    h('div.space'),
    h('span.state', quoteState()),
    h('button.btn.icon', {
      type: 'button', 'aria-label': themeLabel, title: themeLabel,
      onclick: () => { theme.toggle(); drawTop(); if (app.page === 'dane') render(); },
    }, icon(dark ? 'sun' : 'moon')),
    !demo && accounts.length > 0 && h('button.btn.icon', {
      type: 'button', 'aria-label': 'Odśwież kursy', title: 'Odśwież kursy', disabled: quotes.running,
      onclick: async () => { app.state.quotes = await api('quotes/refresh', { method: 'POST' }); drawTop(); poll(); },
    }, icon('refresh')),
  ].filter(Boolean));
  // Zakładki, które się nie mieszczą, zastępuje lista, żeby nie trzeba było ich przesuwać w bok.
  const tabs = $('top').querySelector('.seg');
  if (tabs && tabs.scrollWidth > tabs.clientWidth + 1)
    tabs.replaceWith(h('span.account', h('select', { 'aria-label': 'Rachunek', onchange: (e) => { e.target.blur(); setScope(e.target.value); } },
      options.map(([value, name]) => h('option', { value, selected: value === app.scope }, name)))));
}

let ticket = 0;
/** Program wyłączony ze strony: nie ma już kogo pytać o dane. */
app.stopped = () => {
  ticket++;
  clearTimeout(timer);
  app.state = null;
  document.body.classList.add('locked');
  $('view').replaceChildren(views.stopped());
};

async function render() {
  const mine = ++ticket;
  if (location.hash.startsWith('#kod=')) return signIn(location.hash.slice(5));
  app.page = ALL.some((p) => p[0] === location.hash.slice(1)) ? location.hash.slice(1) : 'pulpit';
  drawNav();
  $('view').classList.add('loading');
  try {
    if (!app.state) app.state = await api('state');
    drawTop();
    const needsData = !['operacje', 'limity', 'dane', 'telefon'].includes(app.page);
    if (needsData) app.data = await api(`portfolio?scope=${app.scope}&range=${app.range}`);
    const content = needsData && app.data.empty ? views.welcome(app) : await views[app.page](app);
    if (mine !== ticket) return;
    $('view').replaceChildren(...[app.state.demo && demoNotice(), content].flat().filter(Boolean));
    document.title = `${ALL.find((p) => p[0] === app.page)[1]} – Portfel`;
  } catch (error) {
    if (error.status === 401) return askForCode();
    if (mine === ticket) $('view').replaceChildren(h('div.panel', h('h2', 'Nie udało się wczytać danych'), h('p', error.message), h('button.btn', { type: 'button', onclick: reload }, 'Spróbuj ponownie')));
  } finally {
    if (mine === ticket) $('view').classList.remove('loading');
  }
}

/** Telefon bez ważnego kodu widzi tylko to pole. */
function askForCode(message) {
  ticket++;
  app.state = null;
  document.body.classList.add('locked');
  $('top').replaceChildren();
  $('view').replaceChildren(views.login(signIn, message));
  $('view').classList.remove('loading');
  document.title = 'Portfel';
}

async function signIn(code) {
  // Kod nie może zostać w historii przeglądarki ani w zakładce.
  if (location.hash.startsWith('#kod=')) history.replaceState(null, '', '#pulpit');
  try {
    await api('login', { method: 'POST', body: { code: decodeURIComponent(code) } });
  } catch (error) {
    // Na komputerze kod jest zbędny, więc jego odrzucenie niczego nie zmienia.
    if (error.status !== 404) return askForCode(error.message);
  }
  document.body.classList.remove('locked');
  return render();
}

const demoNotice = () => h('p.notice.info', 'Portfel przykładowy. Operacje i kursy są zmyślone.');

async function reload() {
  app.state = await api('state').catch(() => null);
  return render();
}

/** Gdy trwa pobieranie kursów albo folder dostał nowy plik, odświeża widok bez przeładowania strony. */
let timer;
async function poll() {
  clearTimeout(timer);
  try {
    const before = app.state?.version;
    const next = await api('state');
    const busy = $('sheet').hidden === false || $('menu').hidden === false || /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName);
    if (before && next.version !== before && !busy) {
      const file = next.imports[0];
      if (file?.status === 'ok' && file.imported_at !== app.state.imports[0]?.imported_at && file.report.added)
        toast(`Wczytano ${file.file_name}: nowych operacji ${file.report.added}.`);
      app.state = next;
      await render();
    } else if (app.state && !busy) {
      app.state.quotes = next.quotes;
      drawTop();
    }
  } catch (error) {
    if (error.status === 401 && app.state) askForCode();
    /* program zamknięty; kolejna próba za chwilę */ }
  timer = setTimeout(poll, app.state?.quotes.running ? 1500 : 10000);
}

theme.apply();
theme.onSystemChange(() => { if (app.state) drawTop(); });
for (const query of [views.TABLE, views.LIST_DETAIL]) matchMedia(query).addEventListener('change', () => app.page === 'pozycje' && render());
matchMedia(views.PHONE).addEventListener('change', () => app.state && render());
let lastWidth = innerWidth;
addEventListener('resize', () => { if (innerWidth !== lastWidth && app.state) { lastWidth = innerWidth; drawTop(); } });
addEventListener('hashchange', () => { render().then(() => { scrollTo(0, 0); $('view').focus({ preventScroll: true }); }); });
render().then(poll);
