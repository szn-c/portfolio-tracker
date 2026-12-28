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
    menu(box.left + box.width / 2, box.top, 'Więcej', PAGES.filter((p) => p[3]).map(([page, name, glyph]) => [glyph, name, () => go(page)]));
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
}

let ticket = 0;
async function render() {
  const mine = ++ticket;
  app.page = PAGES.some((p) => p[0] === location.hash.slice(1)) ? location.hash.slice(1) : 'pulpit';
  drawNav();
  $('view').classList.add('loading');
  try {
    if (!app.state) app.state = await api('state');
    drawTop();
    const needsData = !['operacje', 'limity', 'dane'].includes(app.page);
    if (needsData) app.data = await api(`portfolio?scope=${app.scope}&range=${app.range}`);
    const content = needsData && app.data.empty ? views.welcome(app) : await views[app.page](app);
    if (mine !== ticket) return;
    $('view').replaceChildren(...[app.state.demo && demoNotice(), content].flat().filter(Boolean));
    document.title = `${PAGES.find((p) => p[0] === app.page)[1]} – Portfel`;
  } catch (error) {
    if (mine === ticket) $('view').replaceChildren(h('div.panel', h('h2', 'Nie udało się wczytać danych'), h('p', error.message), h('button.btn', { type: 'button', onclick: reload }, 'Spróbuj ponownie')));
  } finally {
    if (mine === ticket) $('view').classList.remove('loading');
  }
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
  } catch { /* program zamknięty; kolejna próba za chwilę */ }
  timer = setTimeout(poll, app.state?.quotes.running ? 1500 : 10000);
}

theme.apply();
theme.onSystemChange(() => { if (app.state) drawTop(); });
for (const query of [views.TABLE, views.LIST_DETAIL]) matchMedia(query).addEventListener('change', () => app.page === 'pozycje' && render());
addEventListener('hashchange', () => { render().then(() => { scrollTo(0, 0); $('view').focus({ preventScroll: true }); }); });
render().then(poll);
