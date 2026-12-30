import { api, closeSheet, fmt, h, holdable, icon, menu, menuButton, segmented, sheet, theme, toast, tone, tonePct } from './ui.js';
import { benchmarkPct, closedPct, dayPct, exitDetails, exitLine, explain, metricDetails, monthDetails, okiDetails, p2, positionCalculation, profitPct, tappable, yearDetails } from './explain.js';
import { columnChart, legend, lineChart, tableButton } from './charts.js';

const RANGES = [['1M', '1 mies.'], ['3M', '3 mies.'], ['YTD', 'Ten rok'], ['1R', '1 rok'], ['3L', '3 lata'], ['MAX', 'Całość']];
export const PHONE = '(max-width: 639.98px)', TABLE = '(min-width: 1000px)', LIST_DETAIL = '(min-width: 1280px)';
const TYPES = { ike: 'IKE', ikze: 'IKZE', oki: 'OKI', zwykly: 'Rachunek zwykły' };
const colored = (value, text, tag = 'span') => h(`${tag}.num${tone(value) && `.${tone(value)}`}`, text);
const coloredPct = (value, tag = 'span') => h(`${tag}.num${tonePct(value) && `.${tonePct(value)}`}`, fmt.dpct(value));
const rangePicker = (app) => segmented('Okres', RANGES, app.range, app.setRange);
const act = (work) => async (...args) => { try { await work(...args); } catch (error) { toast(error.message); } };
const today = () => new Date().toLocaleDateString('sv-SE');

// Pulpit

export function pulpit(app) {
  const { summary: s, series, metrics, positions } = app.data;
  if (!positions.length && !series.value.some((v) => Math.abs(v) >= 1))
    return h('section.panel', h('h2', 'Ten rachunek jest pusty'),
      h('p', 'Pieniądze tylko przez niego przechodzą, np. w drodze na IKE. Wyniki znajdziesz pod „Wszystko” albo na rachunku, na którym inwestujesz.'),
      h('button.btn', { type: 'button', style: { justifySelf: 'start' }, onclick: () => app.go('operacje') }, 'Pokaż operacje'));
  const lines = [
    { name: 'Wartość', color: '--series-1', values: series.value, area: true },
    { name: 'Wpłacone', color: '--series-muted', values: series.deposits, dashed: true },
  ];
  const period = RANGES.find((r) => r[0] === app.range)[1].toLowerCase();
  const day = s.last_day === app.data.today ? 'Dziś' : s.last_day ? fmt.day(s.last_day).replace(/ \d{4}$/, '') : '';
  return [
    ...problems(app),
    h('section.hero', { 'aria-label': 'Wartość portfela' },
      h('div.value', fmt.num(s.value, 0), h('small', ' zł')),
      h('p', 'Zysk ', colored(s.profit, fmt.dzl(s.profit), 'b'), s.profit_pct !== null && h('span.num', ' (', tappable(coloredPct(s.profit_pct), 'Zysk w procentach', () => profitPct(s)), ')'),
        s.day_change !== null && [`. ${day} `, colored(s.day_change, fmt.dzl(s.day_change), 'b'), s.day_pct !== null && h('span.num', ' (', tappable(coloredPct(s.day_pct), 'Zmiana na ostatniej sesji', () => dayPct(s)), ')')]),
      app.data.exit && h('p.small', tappable(h('span', exitLine(app.data.exit)), 'Podatek przy wypłacie teraz', () => exitDetails(app.data.exit)))),
    h('div.group', rangePicker(app), h('div.cols.two',
      h('section.panel',
        h('header', h('h2', 'Wartość i wpłaty'), tableButton('Wartość i wpłaty', series.days, lines, fmt.zl)),
        legend(lines),
        lineChart({
          label: 'Wartość portfela i suma wpłat', days: series.days, series: lines, format: fmt.zl, axis: fmt.short, height: 300,
          zero: app.range === 'MAX',
          extra: (i) => [[null, fmt.dzl(series.value[i] - series.deposits[i]), 'Zysk']],
        }),
        app.range !== 'MAX' && h('p.muted', `Wynik za okres „${period}”: `, colored(metrics.profit, fmt.dzl(metrics.profit), 'b'))),
      breakdown(s))),
    h('div.cols.even', topPositions(app, positions), allocation(app)),
  ];
}

function breakdown(s) {
  const row = (name, value, always) => (always || Math.abs(value) >= 0.005) && h('div', h('dt', name), h('dd.num', always ? fmt.zl2(value) : fmt.dzl2(value)));
  return h('section.panel', h('h2', 'Z czego składa się wartość'),
    h('dl.sum',
      row('Wpłacone', s.net_deposits, true),
      row('Zysk na otwartych pozycjach', s.unrealised),
      row('Zysk na sprzedanych', s.realised),
      row('Dywidendy', s.dividends),
      row('Odsetki', s.interest),
      row('Podatki', s.taxes),
      row('Opłaty', s.fees),
      row('Inne', s.other),
      row('Różnice kursowe od gotówki', s.fx),
      h('div.total', h('dt', 'Wartość'), h('dd.num', fmt.zl2(s.value)))),
    h('p.muted.small', `W tym gotówka: ${fmt.zl2(s.cash)}`));
}

function topPositions(app, positions) {
  return h('section.panel',
    h('header', h('h2', 'Największe pozycje'), h('button.btn.ghost', { type: 'button', onclick: () => app.go('pozycje') }, 'Wszystkie')),
    positions.length ? positionRows(app, positions.slice(0, 5)) : h('p.muted', 'Na rachunku jest sama gotówka.'));
}

let splitBy = 'Pozycja';
function allocation(app) {
  const box = h('section.panel');
  const draw = () => {
    let rows = app.data.allocation[splitBy];
    if (rows.length > 8) {
      const rest = rows.slice(7);
      rows = [...rows.slice(0, 7), { label: `Pozostałe (${rest.length})`, value: rest.reduce((a, r) => a + r.value, 0), share: rest.reduce((a, r) => a + r.share, 0) }];
    }
    const widest = Math.max(...rows.map((r) => r.share));
    box.replaceChildren(h('h2', 'Skład portfela'),
      segmented('Podział', Object.keys(app.data.allocation).map((k) => [k, k]), splitBy, (k) => { splitBy = k; draw(); }),
      h('ul.bars', rows.map((r) => h('li', { title: fmt.zl2(r.value) },
        h('span', r.label), h('span.num', fmt.pct(r.share), h('span.muted', `  ${fmt.zl(r.value)}`)),
        h('i', { style: { width: `${(Math.max(r.share, 0) / widest) * 100}%` } })))));
  };
  draw();
  return box;
}

function problems(app) {
  const list = [];
  const { positions, oversold } = app.data;
  const missing = positions.filter((p) => !p.quoted);
  const { quotes } = app.state;
  if (oversold.length)
    list.push([`Sprzedano więcej, niż wynika z historii: ${oversold.map((o) => `${o.symbol} (${fmt.qty(o.qty)} szt.)`).join(', ')}. Wczytaj eksport od założenia rachunku.`, 'Dane', () => app.go('dane')]);
  if (missing.length && !quotes.running)
    list.push([`Bez aktualnego kursu: ${missing.map((p) => p.symbol).join(', ')}. Liczę je po cenie ostatniej transakcji.`, 'Sprawdź', () => app.go('dane')]);
  return list.map(([text, label, onclick]) => h('div.notice', h('p', text), h('button.btn', { type: 'button', onclick }, label)));
}

// Pozycje

const positionMenu = (app, p) => (x, y) => menu(x, y, p.name, [
  ['swap', 'Pokaż operacje', () => { opsFilter.q = p.symbol; app.go('operacje'); }],
  ['plus', 'Dodaj operację', () => opForm(app, { symbol: p.symbol })],
  ['pen', 'Wpisz kurs ręcznie', () => priceForm(app, p.symbol, p.currency)],
  ['tag', 'Zmień źródło kursu', () => instrumentForm(app, p.symbol)],
]);

function positionRows(app, positions) {
  return h('ul.rows', positions.map((p) => {
    const open = positionMenu(app, p);
    return holdable(h('li',
      h('button.main', { type: 'button', onclick: () => positionSheet(app, p) }, h('b', p.name), h('small', `${p.symbol}, ${fmt.pct(p.share)} portfela`)),
      h('div.end', h('b.num', fmt.zl(p.value)), h('small', coloredPct(p.gain_pct))),
      menuButton(`Działania: ${p.name}`, open)), open);
  }));
}

let sorting = ['value', -1], chosen = null;
export function pozycje(app) {
  const { positions, closed } = app.data;
  const wide = matchMedia(TABLE).matches;
  // Na szerokim ekranie szczegóły stoją obok listy, na węższym otwierają się w panelu.
  const beside = matchMedia(LIST_DETAIL).matches && positions.length > 0;
  const aside = beside && h('section.panel.aside', { 'aria-live': 'polite' });
  const pick = (p) => {
    if (!beside) return positionSheet(app, p);
    chosen = p.symbol;
    aside.replaceChildren(h('h2', p.name), ...positionDetails(app, p).filter(Boolean), opsButton(app, p));
    for (const line of list.querySelectorAll('tr[data-symbol]')) {
      line.toggleAttribute('data-chosen', line.dataset.symbol === chosen);
      line.querySelector('.main').setAttribute('aria-pressed', line.dataset.symbol === chosen);
    }
  };
  const list = h('section.panel',
      h('header', h('h2', `Otwarte pozycje: ${positions.length}`),
        h('button.btn', { type: 'button', onclick: () => opForm(app, {}) }, icon('plus'), 'Operacja')),
      !positions.length ? h('p.muted', 'Nie masz teraz żadnych akcji ani ETF-ów na tym rachunku.') : wide ? positionTable(app, positions, pick, beside) : positionRows(app, positions));
  if (beside) pick(positions.find((p) => p.symbol === chosen) || positions[0]);
  return [
    ...problems(app),
    beside ? h('div.cols.two', list, aside) : list,
    closed.length > 0 && h('section.panel',
      h('h2', 'Sprzedane'),
      h('ul.rows', closed.map((c) => h('li',
        h('button.main', { type: 'button', onclick: () => explain(c.name, closedPct(c)) }, h('b', c.name), h('small', `${fmt.dayShort(c.closed)}, ${fmt.qty(c.qty)} szt.`)),
        h('div'),
        h('div.end', colored(c.gain, fmt.dzl2(c.gain), 'b'), h('small', coloredPct(c.gain_pct))))))),
  ];
}

function positionTable(app, positions, pick, beside) {
  const columns = [
    ['name', 'Instrument'], ['value', 'Wartość'], ['share', 'Udział'], ['gain', 'Zysk'], ['day_pct', 'Ostatnia sesja'], ...(beside ? [] : [['price', 'Kurs'], ['qty', 'Sztuki']]),
  ];
  const box = h('div.scroll');
  const draw = () => {
    const [key, way] = sorting;
    const rows = [...positions].sort((a, b) => way * (key === 'name' ? a.name.localeCompare(b.name, 'pl') : (a[key] ?? -Infinity) - (b[key] ?? -Infinity)));
    box.replaceChildren(h('table',
      h('thead', h('tr', columns.map(([k, name]) =>
        h('th', { 'aria-sort': k === key && (way > 0 ? 'ascending' : 'descending') },
          h('button.sort', { type: 'button', onclick: () => { sorting = [k, k === key ? -way : k === 'name' ? 1 : -1]; draw(); } }, name, k === key && (way > 0 ? ' ↑' : ' ↓')))), h('th'))),
      h('tbody', rows.map((p) => {
        const open = positionMenu(app, p);
        return holdable(h('tr', { 'data-symbol': p.symbol, 'data-chosen': beside && p.symbol === chosen },
          h('td.wide', h('button.main', { type: 'button', 'aria-pressed': beside && String(p.symbol === chosen), onclick: () => pick(p) }, h('b', p.name), h('small.muted', p.symbol))),
          h('td', h('b', fmt.zl(p.value))),
          h('td', fmt.pct(p.share)),
          h('td', colored(p.gain, fmt.dzl(p.gain)), h('small', coloredPct(p.gain_pct))),
          h('td', p.day_pct === null ? '–' : coloredPct(p.day_pct)),
          !beside && h('td', p.quoted ? `${fmt.num(p.price)} ${p.currency}` : h('span.tag.warn', 'brak kursu')),
          !beside && h('td', fmt.qty(p.qty)),
          h('td', menuButton(`Działania: ${p.name}`, open))), open);
      }))));
  };
  draw();
  return box;
}

function positionDetails(app, p) {
  const row = (name, value) => h('div', h('dt', name), h('dd.num', value));
  return [
    h('div', h('div.big.num', fmt.zl2(p.value)), h('p', 'Zysk ', colored(p.gain, fmt.dzl2(p.gain), 'b'), ' (', coloredPct(p.gain_pct), ')')),
    !p.quoted && h('p.notice', p.error ? `Nie mam kursu. ${p.error}.` : 'Nie mam jeszcze kursu, liczę po cenie ostatniej transakcji.'),
    h('dl.sum',
      row('Sztuki', fmt.qty(p.qty)),
      row('Kurs', p.quoted ? `${fmt.num(p.price)} ${p.currency}` : '–'),
      p.quoted && row('Kurs z dnia', fmt.dayShort(p.price_day)),
      row('Średni koszt sztuki', fmt.zl2(p.avg_price_pln)),
      row('Koszt zakupu', fmt.zl2(p.cost)),
      row('Udział w portfelu', fmt.pct(p.share)),
      p.day_change !== null && row('Ostatnia sesja', colored(p.day_change, `${fmt.dzl2(p.day_change)} (${fmt.dpct(p.day_pct)})`)),
      p.dividends !== 0 && row('Dywidendy po podatku', fmt.dzl2(p.dividends)),
      p.realised !== 0 && row('Zysk ze sprzedanych sztuk', fmt.dzl2(p.realised)),
      app.scope === 'all' && p.accounts.length > 0 && row('Rachunki', p.accounts.map((a) => (p.accounts.length > 1 ? `${a.name}: ${fmt.qty(a.qty)}` : a.name)).join(', '))),
    positionCalculation(p, app.data.summary.value),
  ];
}

const opsButton = (app, p) =>
  h('button.btn', { type: 'button', onclick: () => { closeSheet(); opsFilter.q = p.symbol; app.go('operacje'); } }, 'Pokaż operacje');
const positionSheet = (app, p) => sheet(p.name, positionDetails(app, p), [opsButton(app, p)]);

// Wyniki

export function wyniki(app) {
  const { metrics: m, series, benchmark: b, periods } = app.data;
  const lines = [{ name: 'Portfel', color: '--series-1', values: series.twr }];
  if (series.benchmark) lines.push({ name: b.name, color: '--series-2', values: series.benchmark });
  const same = app.range === 'MAX' && b.same_flows_value ? app.data.summary.value - b.same_flows_value : null;
  const stat = (name, value, key) =>
    h('button', { type: 'button', 'aria-haspopup': 'dialog', onclick: () => explain(name, metricDetails[key](m)) }, h('span', name), h('b', value));
  return [
    h('div.group', rangePicker(app), h('section.stats', { 'aria-label': 'Wskaźniki' },
      stat('Stopa zwrotu', coloredPct(m.twr), 'twr'),
      stat('Rocznie od wpłat', m.xirr === null ? '–' : coloredPct(m.xirr), 'xirr'),
      stat('Zysk', colored(m.profit, fmt.dzl(m.profit)), 'profit'),
      stat('Największy spadek', fmt.pct(m.max_drawdown), 'drawdown'),
      stat('Zmienność', m.volatility === null ? '–' : fmt.pct(m.volatility), 'volatility'),
      stat('Wskaźnik Sharpe’a', m.sharpe === null ? '–' : fmt.num(m.sharpe), 'sharpe')),
      h('p.muted.small', 'Naciśnij wskaźnik, rok lub miesiąc, żeby zobaczyć wzór i wyliczenie.')),
    h('section.panel',
      h('header', h('h2', 'Portfel na tle rynku'), tableButton('Portfel na tle rynku', series.days, lines, fmt.dpct)),
      lines.length > 1 && legend(lines),
      lineChart({ label: 'Stopa zwrotu portfela i benchmarku', days: series.days, series: lines, format: fmt.dpct, axis: (v) => `${fmt.num(v * 100, 0)}%`, height: 280, zero: true }),
      !series.benchmark ? h('p.muted', `Brak notowań dla porównania (${b.symbol}).`)
        : same !== null && h('p', 'Te same wpłaty ulokowane w ', h('b', b.symbol), ' byłyby dziś warte ', h('b.num', fmt.zl(b.same_flows_value)), ', czyli o ', h('b.num', fmt.zl(Math.abs(same))), same >= 0 ? ' mniej niż portfel.' : ' więcej niż portfel.'),
      series.benchmark && h('p', `${b.symbol} w tym okresie: `, tappable(coloredPct(b.twr), `Stopa zwrotu ${b.symbol}`, () => benchmarkPct(b, m.explain)))),
    h('div.cols.even',
      h('section.panel',
        h('header', h('h2', 'Spadek od szczytu'), tableButton('Spadek od szczytu', series.days, [{ name: 'Spadek', values: series.drawdown }], fmt.pct)),
        lineChart({ label: 'Spadek od ostatniego szczytu', days: series.days, series: [{ name: 'Poniżej szczytu', color: '--down', values: series.drawdown, area: true }], format: fmt.pct, axis: (v) => `${fmt.num(v * 100, 0)}%`, height: 200, zero: true })),
      yearly(periods)),
    monthly(app, periods),
  ];
}

function yearly(periods) {
  const rows = Object.entries(periods.years).reverse();
  return h('section.panel', h('h2', 'Rok po roku'),
    h('dl.sum', rows.map(([year, value]) => h('div', h('dt', year), h('dd', h('button.tap', { type: 'button', 'aria-label': `${year}: ${fmt.dpct(value)}. Pokaż wyliczenie`, onclick: () => yearDetails(year, periods) }, coloredPct(value)))))));
}

function monthly(app, periods) {
  const { months, years } = periods;
  const names = ['sty', 'lut', 'mar', 'kwi', 'maj', 'cze', 'lip', 'sie', 'wrz', 'paź', 'lis', 'gru'];
  const strongest = Math.max(0.02, ...Object.values(months).map(Math.abs));
  const shade = (value) => (Math.abs(value) < 0.0005
    ? { background: 'var(--raised)', color: 'var(--text-3)' }
    : { background: `rgba(var(${value > 0 ? '--heat-up-rgb' : '--heat-down-rgb'}), ${(0.06 + (Math.abs(value) / strongest) * 0.24).toFixed(2)})`, color: `var(${value > 0 ? '--up' : '--down'})` });
  const button = (value, key, props, ...before) =>
    h('button', { type: 'button', 'aria-label': `${fmt.month(key)}: ${fmt.dpct(value)}. Pokaż wyliczenie`, onclick: () => monthDetails(app, key, value), ...props }, ...before, fmt.dpct(value).replace(/\s?%/, ''));
  const cell = (value, key) => (value === undefined ? h('td', '') : h('td', { style: shade(value) }, button(value, key)));
  const keys = (year) => names.map((_, i) => `${year}-${String(i + 1).padStart(2, '0')}`);
  if (matchMedia(PHONE).matches)
    return h('section.panel', h('h2', 'Miesiąc po miesiącu, w procentach'),
      Object.keys(years).reverse().map((year) => h('section.calc',
        h('div.year-head', h('span', year), h('button.tap', { type: 'button', 'aria-label': `${year}: ${fmt.dpct(years[year])}. Pokaż wyliczenie`, onclick: () => yearDetails(year, periods) }, coloredPct(years[year]))),
        h('div.year-grid', keys(year).map((key, i) => months[key] !== undefined && button(months[key], key, { style: shade(months[key]) }, h('small', names[i])))))));
  return h('section.panel', h('h2', 'Miesiąc po miesiącu, w procentach'),
    h('div.scroll', h('table.heat',
      h('thead', h('tr', h('th', 'Rok'), names.map((n) => h('th', n)), h('th', 'Cały rok'))),
      h('tbody', Object.keys(years).reverse().map((year) => h('tr', h('th', year),
        keys(year).map((key) => cell(months[key], key)),
        h('td.year', h('button', { type: 'button', onclick: () => yearDetails(year, periods) }, coloredPct(years[year])))))))));
}

// Dywidendy

export function dywidendy(app) {
  const { months, symbols } = app.data.dividends;
  const keys = Object.keys(months);
  if (!keys.length) return h('section.panel', h('h2', 'Dywidendy'), h('p.muted', 'Na tym rachunku nie było jeszcze dywidend. Pojawią się tu po wczytaniu eksportu, w którym są.'));
  const perYear = {};
  for (const [month, value] of Object.entries(months)) perYear[month.slice(0, 4)] = (perYear[month.slice(0, 4)] || 0) + value;
  const first = +keys[0].slice(0, 4), last = +app.data.today.slice(0, 4);
  const years = Array.from({ length: last - first + 1 }, (_, i) => String(first + i));
  const monthly = years.length <= 3;
  const now = app.data.today.slice(0, 7);
  const bars = monthly
    ? years.flatMap((y) => Array.from({ length: 12 }, (_, i) => `${y}-${String(i + 1).padStart(2, '0')}`)).filter((m) => m >= keys[0] && m <= now)
      .map((m) => ({ label: m.endsWith('-01') ? m.slice(0, 4) : new Date(`${m}-15`).toLocaleDateString('pl-PL', { month: 'short' }), title: fmt.month(m), value: months[m] || 0 }))
    : years.map((y) => ({ label: y, title: y, value: perYear[y] || 0 }));
  const cutoff = `${+now.slice(0, 4) - 1}${now.slice(4)}`;
  const recent = Object.entries(months).filter(([m]) => m > cutoff).reduce((a, [, v]) => a + v, 0);
  const total = Object.values(months).reduce((a, v) => a + v, 0);
  return [
    h('section.hero', h('div.value', fmt.num(recent, 0), h('small', ' zł')), h('p', 'Dywidendy po podatku z ostatnich 12 miesięcy. Od początku: ', h('b.num', fmt.zl(total)))),
    h('section.panel',
      h('header', h('h2', monthly ? 'Wypłaty miesiąc po miesiącu' : 'Wypłaty rok po roku'),
        h('button.btn.icon.ghost', { type: 'button', 'aria-label': 'Wypłaty: pokaż tabelę', title: 'Pokaż tabelę', onclick: () => sheet('Dywidendy po podatku', h('dl.sum', [...keys].reverse().map((m) => h('div', h('dt', fmt.month(m)), h('dd.num', fmt.zl2(months[m])))))) }, icon('table'))),
      columnChart({ label: 'Dywidendy po podatku', bars, format: fmt.zl2 })),
    h('div.cols.even',
      h('section.panel', h('h2', 'Według spółek'),
        h('ul.rows', symbols.map((r) => h('li',
          h('div.main', h('b', r.name), h('small', `Wypłaty: ${r.count}${r.last ? `, ostatnia ${fmt.dayShort(r.last)}` : ''}`)), h('div'),
          h('div.end', h('b.num', fmt.zl2(r.gross + r.tax)), r.tax ? h('small.muted', `podatek ${fmt.zl2(-r.tax)}`) : null))))),
      h('section.panel', h('h2', 'Rok po roku'),
        h('dl.sum', [...years].reverse().map((y) => h('div', h('dt', y), h('dd.num', fmt.zl2(perYear[y] || 0))))))),
  ];
}

// Limity i podatki

export async function limity(app) {
  const data = await api('limits');
  const { year, days_left: left } = data;
  const card = (kind) => {
    const { accounts, years, next_limit: next } = data.kinds[kind];
    const name = TYPES[kind], now = years.find((y) => y.year === year);
    if (!accounts.length) return h('section.panel', h('h2', name), h('p.muted', `Nie masz tu rachunku ${name}. Jeśli eksport trafił na rachunek zwykły, zmień jego rodzaj w zakładce Dane.`),
      h('button.btn', { type: 'button', style: { justifySelf: 'start' }, onclick: () => app.go('dane') }, 'Otwórz Dane'));
    const free = now.limit === null ? null : Math.max(0, now.limit - now.paid);
    const over = now.limit !== null && now.paid > now.limit + 0.005;
    return h('section.panel',
      h('h2', `${name} w ${year} roku`),
      free === null ? h('p', `Wpłacono ${fmt.zl2(now.paid)}. Nie znam limitu na ${year} rok.`) : [
        h('div', h('div.big.num', free ? fmt.zl2(free) : 'Limit wykorzystany'),
          h('p.muted', over ? `Wpłaty przekraczają limit o ${fmt.zl2(now.paid - now.limit)}.` : free ? `możesz jeszcze wpłacić. ${left === 0 ? 'Dziś ostatni dzień roku.' : `Do końca roku: ${left} dni.`}` : `Nowy limit od 1 stycznia ${year + 1}.`)),
        meter(`Wykorzystanie limitu ${name}`, now.paid, now.limit),
        h('dl.sum',
          h('div', h('dt', 'Wpłacono'), h('dd.num', fmt.zl2(now.paid))),
          h('div', h('dt', `Limit na ${year}`), h('dd.num', fmt.zl2(now.limit))),
          next !== null && h('div', h('dt', `Limit na ${year + 1}`), h('dd.num', fmt.zl2(next))),
          kind === 'ikze' && h('div', h('dt', `Ulga w PIT za ${year} (stawka ${fmt.num(data.tax_rate, 0)}%)`), h('dd.num', `ok. ${fmt.zl(Math.min(now.paid, now.limit) * data.tax_rate / 100)}`)))],
      data.exits.filter((x) => x.kind === kind).map((x) => exitPanel(x, accounts.length > 1)),
      years.length > 1 && h('details', h('summary', 'Poprzednie lata'),
        h('dl.sum', years.filter((y) => y.year !== year).map((y) => h('div', h('dt', y.year), h('dd.num', `${fmt.zl(y.paid)} z ${fmt.zl(y.limit)}`))))));
  };
  return [
    h('div.cols.even', card('ike'), card('ikze')),
    okiCard(app, data.oki),
    h('p.muted.small', 'Podatki to szacunki na podstawie wczytanych operacji i dzisiejszych kursów, nie porada podatkowa. Do limitów liczę wpłaty i przelewy przychodzące. Przeniesienie środków z innej instytucji nie zużywa limitu: oznacz je w Operacjach jako „Przeniesienie z innej instytucji”.'),
  ];
}

const meter = (label, value, limit, done = true) =>
  h(`div.meter${done && value >= limit ? '.full' : ''}`, { role: 'meter', 'aria-label': label, 'aria-valuemin': 0, 'aria-valuemax': limit, 'aria-valuenow': Math.min(value, limit) },
    h('i', { style: { width: `${Math.min(100, (value / limit) * 100)}%` } }));

function exitPanel(x, named) {
  const line = (name, value, strong) => h(strong ? 'div.total' : 'div', h('dt', name), h('dd.num', value));
  return h('section.calc',
    h('h3', `Gdyby wypłacić wszystko dziś${named ? `: ${x.name}` : ''}`),
    h('dl.sum', line('Wartość konta', fmt.zl2(x.value)), line('Podatek', h('span.down', x.tax ? `−${fmt.zl2(x.tax)}` : fmt.zl2(0))), line('Zostaje na rękę', fmt.zl2(x.net), true)),
    h('p.muted.small', x.kind === 'ike' ? 'Dotyczy zwrotu przed 60. rokiem życia. Później wypłata jest bez podatku.' : `Dotyczy zwrotu przed 65. rokiem życia. Później 10%, dziś byłoby to ${fmt.zl(x.retirement_tax)}.`),
    h('button.btn', { type: 'button', style: { justifySelf: 'start' }, onclick: () => explain('Podatek przy wypłacie teraz', exitDetails(x)) }, 'Pokaż wyliczenie'));
}

function okiCard(app, o) {
  const rules = h('details', h('summary', 'Zasady OKI'),
    h('ul.plain',
      h('li', 'Bez podatku od zysków i dywidend, bez limitu wpłat i bez warunku wieku przy wypłacie.'),
      h('li', 'Zamiast tego podatek od średniej wartości aktywów w roku. Do 100 tys. zł polskich aktywów jest bez podatku, w tym do 25 tys. zł oszczędności (lokaty, obligacje detaliczne).'),
      h('li', 'Aktywa zagraniczne, np. akcje z USA i ETF na cały świat, nie mają zwolnienia: podatek liczy się od pierwszej złotówki.'),
      h('li', 'Stawka na 2027 rok to 0,85%. Od 2028 roku będzie to 19% stopy referencyjnej NBP z 31 października poprzedniego roku.'),
      h('li', 'Podatek za 2027 rok rozliczasz i płacisz samodzielnie do 31 maja 2028.')));
  if (!o.accounts.length)
    return h('section.panel', h('h2', 'OKI'),
      h('p', o.has_account ? `Rachunek OKI jest gotowy, ale nie ma jeszcze operacji z ${o.year} roku.`
        : o.started ? 'Nie masz tu rachunku OKI. Pojawi się po wczytaniu jego eksportu. Jeśli trafi na inny rodzaj konta, zmień go w zakładce Dane.'
        : 'Osobiste Konta Inwestycyjne ruszają 1 stycznia 2027. Gdy założysz OKI w XTB, wczytaj eksport tak jak dla IKE, a podatek policzy się sam.'),
      okiCalculator(o), rules);
  return h('section.panel', h('h2', `OKI w ${o.year} roku`),
    h('div', h('div.big.num', o.tax === null ? 'Brak stawki' : fmt.zl2(o.tax)),
      h('p.muted', o.tax === null ? `Nie znam jeszcze stawki na ${o.year} rok.` : `szacowany podatek za ${o.year}, jeśli średnia się utrzyma.`)),
    meter('Wykorzystanie zwolnienia OKI', o.average_exempt, o.exemption, false),
    h('dl.sum',
      h('div', h('dt', 'Średnia w zwolnieniu (limit 100 tys. zł)'), h('dd.num', fmt.zl2(o.average_exempt))),
      h('div', h('dt', 'Średnia poza zwolnieniem'), h('dd.num', fmt.zl2(o.average_taxed)))),
    h('button.btn', { type: 'button', style: { justifySelf: 'start' }, onclick: () => explain('Podatek od OKI', okiDetails(o)) }, 'Pokaż wyliczenie'),
    o.symbols.length > 0 && h('details', h('summary', 'Które aktywa są w zwolnieniu'),
      h('p.muted.small', 'To moja wstępna ocena według rynku notowań. Spółka z GPW z kapitałem w obcej walucie nie ma zwolnienia, więc porównaj z informacją od XTB i popraw, jeśli trzeba.'),
      o.symbols.map((i) => h('label.check',
        h('input', { type: 'checkbox', checked: i.exempt, onchange: act(async (e) => { await api(`instruments/${encodeURIComponent(i.symbol)}/oki`, { method: 'PUT', body: { exempt: e.target.checked } }); toast('Zapisano.'); app.render(); }) }),
        h('span', `${i.name} (${i.symbol})`)))),
    rules);
}

function okiCalculator(o) {
  const rate = o.rate ?? 0.0085;
  const polish = h('input', { inputmode: 'decimal', placeholder: 'Np. 120000' }), foreign = h('input', { inputmode: 'decimal', placeholder: 'Np. 30000' });
  const out = h('p', { role: 'status' }, 'Wpisz kwoty, a policzę roczny podatek.');
  const read = (input) => Number(input.value.replace(/\s/g, '').replace(',', '.'));
  const draw = () => {
    const a = read(polish), b = read(foreign);
    if (!(a >= 0 && b >= 0)) return out.replaceChildren('Kwoty wpisz cyframi, np. 120000.');
    const base = Math.max(0, a - o.exemption) + b;
    out.replaceChildren(`(max(0; ${fmt.zl(a)} − ${fmt.zl(o.exemption)}) + ${fmt.zl(b)}) × ${p2(rate)} = `, h('b.num', `${fmt.zl(Math.round(base * rate))} rocznie`));
  };
  polish.addEventListener('input', draw);
  foreign.addEventListener('input', draw);
  return h('div.form', h('h3', 'Ile wyniósłby podatek'),
    h('div.pair', h('label', 'Polskie aktywa, zł', polish), h('label', 'Zagraniczne aktywa, zł', foreign)), out);
}

// Operacje

export const opsFilter = { q: '', kind: '', shown: 100 };
export async function operacje(app) {
  const { kinds } = app.state;
  if (!app.state.accounts.length) return welcome(app);
  const list = h('section.panel');
  const load = act(async () => {
    const query = new URLSearchParams({ scope: app.scope, q: opsFilter.q, kind: opsFilter.kind, limit: opsFilter.shown });
    const { total, rows } = await api(`ops?${query}`);
    list.replaceChildren(
      h('header', h('h2', `Operacje: ${total}`), h('button.btn.primary', { type: 'button', onclick: () => opForm(app, {}) }, icon('plus'), 'Dodaj')),
      total ? h('ul.rows', rows.map((o) => opRow(app, o, load))) : h('p.muted', opsFilter.q || opsFilter.kind ? 'Żadna operacja nie pasuje do filtrów.' : 'Nie ma jeszcze operacji.'),
      ...(total > rows.length ? [h('button.btn', { type: 'button', onclick: () => { opsFilter.shown += 200; load(); } }, `Pokaż więcej (zostało ${total - rows.length})`)] : []));
  });
  let wait;
  await load();
  return [
    h('div.filter',
      h('input', { type: 'search', placeholder: 'Szukaj spółki lub komentarza', 'aria-label': 'Szukaj', value: opsFilter.q, oninput: (e) => { opsFilter.q = e.target.value.trim(); clearTimeout(wait); wait = setTimeout(load, 200); } }),
      h('select', { 'aria-label': 'Rodzaj operacji', value: opsFilter.kind, onchange: (e) => { opsFilter.kind = e.target.value; load(); } },
        h('option', { value: '' }, 'Wszystkie'), Object.entries(kinds).map(([k, name]) => h('option', { value: k, selected: k === opsFilter.kind }, name)))),
    list,
  ];
}

function opRow(app, o, reload) {
  const title = o.name || o.symbol || o.comment || o.raw_type;
  const kind = app.state.kinds[o.kind];
  const money = (v) => `${fmt.num(v)} ${o.currency === 'PLN' ? 'zł' : o.currency}`;
  const open = (x, y) => menu(x, y, `${kind}, ${fmt.dayShort(o.ts)}`, [
    ['tag', 'Zmień rodzaj', () => kindForm(app, o)],
    o.source === 'reczna' && ['trash', 'Usuń', act(async () => { await api(`ops/${o.id}`, { method: 'DELETE' }); toast('Usunięto operację.'); reload(); })],
  ]);
  const detail = [kind, fmt.dayShort(o.ts), o.qty && `${fmt.qty(o.qty)} szt.`].filter(Boolean).join(', ');
  return holdable(h('li',
    h('button.main', { type: 'button', onclick: () => sheet(title, h('dl.sum',
      [['Rodzaj', kind], ['Nazwa w XTB', o.raw_type], ['Data', o.ts.slice(0, 16)], ['Rachunek', o.account], ['Symbol', o.symbol], ['Sztuki', o.qty && fmt.qty(o.qty)], ['Cena', o.price && fmt.num(o.price)], ['Kwota', money(o.amount)], ['Komentarz', o.comment]]
        .filter(([, v]) => v).map(([k, v]) => h('div', h('dt', k), h('dd', v)))),
      [h('button.btn', { type: 'button', onclick: () => kindForm(app, o) }, 'Zmień rodzaj')]) },
    h('b', title), h('small', detail)),
    h('div.end', h('b.num', money(o.amount)), o.kind === 'other' && h('small', h('span.tag.warn', 'nieznana'))),
    menuButton(`Działania: ${detail}`, open)), open);
}

function kindForm(app, o) {
  const select = h('select', Object.entries(app.state.kinds).map(([k, name]) => h('option', { value: k, selected: k === o.kind }, name)));
  const all = h('input', { type: 'checkbox' });
  const save = act(async () => {
    const { changed } = await api(`ops/${o.id}/kind`, { method: 'PUT', body: { kind: select.value, whole_type: all.checked } });
    closeSheet(); toast(changed > 1 ? `Zmieniono operacje: ${changed}.` : 'Zmieniono rodzaj operacji.'); app.reload();
  });
  sheet('Zmień rodzaj', [h('label', 'Rodzaj operacji', select),
    o.source === 'xtb' && h('label.check', all, h('span', `Wszystkie operacje, które XTB nazywa „${o.raw_type}”, także w przyszłych plikach`))],
  [h('button.btn.primary', { type: 'button', onclick: save }, 'Zmień rodzaj')]);
}

function opForm(app, preset) {
  const { accounts, kinds } = app.state;
  if (!accounts.length) return accountForm(app, null);
  const f = {
    account_id: h('select', accounts.map((a) => h('option', { value: a.id, selected: String(a.id) === app.scope }, a.name))),
    kind: h('select', Object.entries(kinds).map(([k, name]) => h('option', { value: k, selected: k === 'buy' }, name))),
    day: h('input', { type: 'date', value: today(), max: today() }),
    symbol: h('input', { value: preset.symbol || '', placeholder: 'Np. CDR.PL', autocapitalize: 'characters', autocomplete: 'off' }),
    qty: h('input', { inputmode: 'decimal', placeholder: '0' }),
    amount: h('input', { inputmode: 'decimal', placeholder: '0,00' }),
    comment: h('input', { maxlength: 300 }),
  };
  const symbolField = h('label', 'Symbol', f.symbol), qtyField = h('label', 'Liczba sztuk', f.qty);
  const adapt = () => {
    qtyField.hidden = !['buy', 'sell', 'shares'].includes(f.kind.value);
    symbolField.hidden = qtyField.hidden && !['dividend', 'tax', 'result'].includes(f.kind.value);
  };
  f.kind.addEventListener('change', adapt);
  adapt();
  const read = (input) => { const v = input.value.replace(/\s/g, '').replace(',', '.'); return v === '' ? null : Number(v); };
  const save = act(async () => {
    const qty = qtyField.hidden ? null : read(f.qty), amount = read(f.amount) ?? 0;
    if (Number.isNaN(qty) || Number.isNaN(amount)) throw new Error('Liczby wpisz cyframi, np. 1234,56.');
    await api('ops', { method: 'POST', body: { account_id: +f.account_id.value, kind: f.kind.value, day: f.day.value, symbol: symbolField.hidden ? null : f.symbol.value || null, qty, amount, comment: f.comment.value } });
    closeSheet(); toast('Dodano operację.'); app.reload();
  });
  sheet('Dodaj operację', h('div.form',
    h('div.pair', h('label', 'Rodzaj', f.kind), h('label', 'Data', f.day)),
    h('label', 'Rachunek', f.account_id), symbolField, qtyField,
    h('label', 'Kwota w walucie rachunku', f.amount, h('small', 'Z prowizją. Znak ustawiam sam; minus wpisz tylko przy przelewie wychodzącym i korektach.')),
    h('label', 'Komentarz', f.comment)),
  [h('button.btn.primary', { type: 'button', onclick: save }, 'Dodaj operację')]);
}

// Dane

/** Kod QR rysowany jako SVG. Kolory są stałe w obu motywach, bo aparat potrzebuje ciemnego na jasnym. */
function qrCode({ size, path }) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg'), dots = document.createElementNS(ns, 'path');
  svg.setAttribute('viewBox', `0 0 ${size} ${size}`);
  svg.setAttribute('class', 'qr');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', 'Kod QR z adresem i kodem dostępu');
  svg.setAttribute('shape-rendering', 'crispEdges');
  dots.setAttribute('d', path);
  svg.append(dots);
  return svg;
}

export async function telefon(app) {
  if (app.state.remote) return h('section.panel', h('h2', 'Telefon jest połączony'), h('p', 'Kod i dostęp zmienisz na komputerze, na którym działa program.'));
  const info = await api('phone');
  if (!info.on && info.background) return h('section.panel', h('h2', 'Tracker na telefonie'),
    h('p', 'Dostęp dla telefonu jest wyłączony. Włączysz go w zakładce Dane, w sekcji „Działanie w tle”.'),
    h('button.btn', { type: 'button', style: { justifySelf: 'start' }, onclick: () => app.go('dane') }, 'Otwórz Dane'));
  if (info.on && !info.url) return h('section.panel', h('h2', 'Czekam na domową sieć'),
    h('p', 'Połącz komputer z tym samym Wi-Fi co telefon. Kod QR pojawi się tu po odświeżeniu.'),
    h('button.btn', { type: 'button', style: { justifySelf: 'start' }, onclick: app.render }, 'Odśwież'));
  if (!info.on) return h('section.panel', h('h2', 'Tracker na telefonie'),
    h('ol.steps',
      h('li', h('span', 'Zamknij czarne okno programu.')),
      h('li', h('span', 'Uruchom ', h('code', 'start-telefon.bat'), ' (jednorazowo) albo ', h('code', 'start-w-tle.bat'), ' (na stałe) z tego samego folderu. Mac i Linux: ', h('code', './start.sh --telefon'), '.')),
      h('li', h('span', 'Zeskanuj telefonem kod QR, który pokaże się na tej stronie.'))),
    h('p.muted.small', 'Telefon musi być w tym samym Wi-Fi, a komputer włączony. Zwykły start.bat wpuszcza tylko ten komputer.'));
  const reset = () => sheet('Zmienić kod dostępu?', h('p', 'Wszystkie połączone telefony stracą dostęp i będą musiały zeskanować nowy kod.'), [
    h('button.btn', { type: 'button', onclick: closeSheet }, 'Zostaw'),
    h('button.btn.primary', { type: 'button', onclick: act(async () => { await api('phone/reset', { method: 'POST' }); closeSheet(); toast('Zmieniono kod.'); app.render(); }) }, 'Zmień kod')]);
  return h('div.cols.even',
    h('section.panel', h('h2', 'Zeskanuj telefonem'),
      qrCode(info.qr),
      h('dl.sum', h('div', h('dt', 'Adres'), h('dd', h('code', info.url))), h('div', h('dt', 'Kod dostępu'), h('dd', h('code', info.code)))),
      h('p.muted.small', 'Nie pokazuj tego ekranu innym: kod QR otwiera Twój portfel.')),
    h('div.cols',
      h('section.panel', h('h2', 'Krok po kroku'),
        h('ol.steps',
          h('li', h('span', 'Połącz telefon z tym samym Wi-Fi co komputer.')),
          h('li', h('span', 'Skieruj aparat na kod QR i otwórz znaleziony adres.')),
          h('li', h('span', 'Żeby mieć ikonę: w Safari wybierz Udostępnij, potem „Do ekranu początkowego”. Przy pierwszym otwarciu z ikony wpisz kod dostępu.')))),
      h('section.panel', h('h2', 'Gdy telefon się nie łączy'),
        h('ul.plain',
          h('li', 'Zapora Windows: gdy zapyta o Pythona, zezwól dla sieci prywatnych.'),
          h('li', 'W ustawieniach Wi-Fi na komputerze profil sieci powinien być „Prywatny”.'),
          h('li', 'Sieć dla gości zwykle nie pozwala urządzeniom łączyć się ze sobą.'),
          h('li', 'Adres komputera może się zmienić. Wtedy zeskanuj kod jeszcze raz.')),
        h('p.muted.small', 'Połączenie nie jest szyfrowane, więc używaj go tylko we własnym, zaufanym Wi-Fi.'),
        h('button.btn', { type: 'button', style: { justifySelf: 'start' }, onclick: reset }, 'Zmień kod dostępu'))));
}

/** Autostart, dostęp dla telefonu i wyłączanie programu, który nie ma okna. */
async function backgroundPanel(app) {
  const state = await api('background');
  if (!state.supported && !state.running) return null;
  const change = (key) => act(async (event) => {
    try {
      await api('background', { method: 'PUT', body: { [key]: event.target.checked } });
      toast('Zapisano ustawienie.');
    } catch (error) {
      event.target.checked = !event.target.checked;
      throw error;
    }
  });
  const toggle = (key, text, hint) => h('label.check', h('input', { type: 'checkbox', checked: state[key], onchange: change(key) }), h('span', text, hint && [h('br'), h('small', hint)]));
  if (!state.running) return h('section.panel', h('h2', 'Działanie w tle'),
    h('p', 'Tracker może działać bez czarnego okna i uruchamiać się razem z Windows. Zamknij to okno programu i uruchom ', h('code', 'start-w-tle.bat'), ' z tego samego folderu.'),
    state.autostart && toggle('autostart', 'Uruchamiaj razem z Windows'));
  const stop = () => sheet('Wyłączyć tracker?', h('p', 'Strona i telefon przestaną działać do następnego uruchomienia. Dane zostają bez zmian.'), [
    h('button.btn', { type: 'button', onclick: closeSheet }, 'Zostaw'),
    h('button.btn.primary', { type: 'button', onclick: act(async () => { await api('quit', { method: 'POST' }); closeSheet(); app.stopped(); }) }, 'Wyłącz tracker')]);
  return h('section.panel', h('h2', 'Działanie w tle'),
    h('p', 'Tracker działa bez okna, dopóki komputer jest włączony i nie śpi.'),
    h('div', toggle('autostart', 'Uruchamiaj razem z Windows'),
      toggle('phone', 'Wpuszczaj telefon z domowego Wi-Fi', 'Zawsze po podaniu kodu. Na laptopie wyłącz to przed połączeniem z obcą siecią.')),
    h('button.btn', { type: 'button', style: { justifySelf: 'start' }, onclick: stop }, 'Wyłącz tracker'));
}

export const stopped = () => h('section.panel', { style: { maxWidth: '640px' } }, h('h2', 'Tracker jest wyłączony'),
  h('p', 'Uruchomi się przy następnym starcie Windows, jeśli autostart jest włączony, albo po kliknięciu ', h('code', 'start-w-tle.bat'), '.'));

export function login(submit, message) {
  const input = h('input', { autocomplete: 'off', autocapitalize: 'characters', spellcheck: 'false', maxlength: 12, placeholder: 'XXXX-XXXX', 'aria-describedby': 'login-help' });
  const send = (event) => { event.preventDefault(); if (input.value.trim()) submit(encodeURIComponent(input.value)); else input.focus(); };
  return h('form.panel.login', { onsubmit: send },
    h('h2', 'Podaj kod dostępu'),
    h('p', { id: 'login-help' }, 'Znajdziesz go na komputerze: w czarnym oknie programu i w zakładce Dane, pod przyciskiem „Połącz telefon”. Możesz też zeskanować kod QR.'),
    message && h('p.down', { role: 'alert' }, message),
    h('label', 'Kod', input),
    h('button.btn.primary', { type: 'submit' }, 'Otwórz portfel'));
}

export async function dane(app) {
  const { state } = app;
  const [instruments, background] = await Promise.all([api('instruments'), state.remote ? null : backgroundPanel(app)]);
  const broken = instruments.filter((i) => i.error || !i.last_day);
  const otherErrors = state.quotes.errors.filter((e) => !broken.some((i) => e.startsWith(`${i.symbol}:`)));
  return [
    h('div.cols.even',
      h('section.panel', h('h2', 'Wczytaj eksport z XTB'), dropZone(app), exportSteps(), h('p.muted.small', 'Możesz wczytywać pliki z nakładającymi się okresami. Powtórzone operacje pomijam.')),
      !state.remote && h('section.panel', h('h2', 'Folder, który sam się wczytuje'),
        h('p', 'Zapisz eksport w tym folderze, a nowe operacje pojawią się tu w ciągu pół minuty:'),
        h('p', h('code', state.watch_dir)),
        h('button.btn', { type: 'button', style: { justifySelf: 'start' }, onclick: () => folderForm(app) }, 'Zmień folder'))),
    background,
    !state.remote && h('section.panel',
      h('header', h('h2', 'Telefon'), h('button.btn', { type: 'button', onclick: () => app.go('telefon') }, icon('phone'), 'Połącz telefon')),
      h('p', 'Otwórz tracker na telefonie w domowym Wi-Fi, po podaniu kodu dostępu.')),
    h('section.panel',
      h('header', h('h2', 'Rachunki'), h('button.btn', { type: 'button', onclick: () => accountForm(app, null) }, icon('plus'), 'Rachunek')),
      state.accounts.length ? h('ul.rows', state.accounts.map((a) => h('li',
        h('button.main', { type: 'button', onclick: () => accountForm(app, a) }, h('b', a.name), h('small', [a.name !== TYPES[a.type] && TYPES[a.type], a.number, a.currency].filter(Boolean).join(', '))),
        h('div.end', h('b.num', a.ops), h('small.muted', a.last ? `do ${fmt.dayShort(a.last)}` : 'operacji')),
        h('button.btn.icon.ghost', { type: 'button', 'aria-label': `Edytuj rachunek ${a.name}`, onclick: () => accountForm(app, a) }, icon('pen')))))
        : h('p.muted', 'Rachunek powstanie sam po wczytaniu pierwszego pliku.')),
    broken.length > 0 && h('section.panel', h('h2', 'Instrumenty bez kursu'),
      h('ul.rows', broken.map((i) => h('li',
        h('button.main', { type: 'button', onclick: () => instrumentForm(app, i.symbol) }, h('b', i.symbol), h('small', i.error || (state.quotes.running ? 'Pobieram…' : 'Jeszcze nie pobrano'))), h('div'),
        h('button.btn', { type: 'button', onclick: () => instrumentForm(app, i.symbol) }, 'Popraw'))))),
    otherErrors.length > 0 && h('section.panel', h('h2', 'Ostatnie pobieranie kursów'), h('ul.warns', otherErrors.map((e) => h('li', e)))),
    settingsPanel(app),
    state.imports.length > 0 && h('section.panel', h('h2', 'Wczytane pliki'), state.imports.map((i) => importRow(i))),
    h('p.muted.small', `Portfel ${state.program.version}.${state.program.data ? ` Dane: ${state.program.data}` : ''}`),
  ];
}

function importRow(entry) {
  const { report: r } = entry;
  const label = { ok: `nowe: ${r.added}`, pominiety: 'pominięty', rachunek: 'wskaż rachunek' }[entry.status];
  const summary = [h('span', entry.file_name), h(`span.tag${r.warnings?.length ? '.warn' : ''}`, label)];
  return h('details', h('summary', summary),
    h('p.muted.small', [`Wczytano ${fmt.day(entry.imported_at)}`, r.account && `rachunek ${r.account}`, r.skipped > 0 && `powtórzone operacje: ${r.skipped}`, r.from && `operacje od ${fmt.dayShort(r.from)} do ${fmt.dayShort(r.to)}`].filter(Boolean).join(', ')),
    r.warnings?.length > 0 && h('ul.warns', r.warnings.map((w) => h('li', w))));
}

const exportSteps = () => h('ol.steps',
  h('li', h('span', 'Zaloguj się w przeglądarce na xstation5.xtb.com.')),
  h('li', h('span', 'Otwórz Historię nad wykresem i ustaw daty od założenia rachunku.')),
  h('li', h('span', 'Wyeksportuj raport do Excela. Plik ZIP może zawierać od razu wszystkie rachunki; nie musisz go rozpakowywać.')));

function dropZone(app) {
  const input = h('input', { type: 'file', accept: '.zip,.xlsx,.csv', multiple: true, hidden: true, onchange: () => upload(app, [...input.files]) });
  const zone = h('div.drop',
    h('p', 'Przeciągnij tu plik ZIP lub Excel z XTB albo wybierz go z dysku.'),
    h('button.btn.primary', { type: 'button', onclick: () => input.click() }, 'Wybierz pliki'), input);
  zone.addEventListener('dragover', (e) => { e.preventDefault(); zone.classList.add('over'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('over'));
  zone.addEventListener('drop', (e) => { e.preventDefault(); zone.classList.remove('over'); upload(app, [...e.dataTransfer.files]); });
  return zone;
}

async function upload(app, files, accountId) {
  const reports = [], failures = [];
  for (const file of files) {
    const body = new FormData();
    body.append('file', file);
    if (accountId) body.append('account_id', accountId);
    try {
      const result = await api('import', { method: 'POST', body });
      reports.push(...result.reports);
      failures.push(...result.failures);
    } catch (error) {
      if (error.status === 409 && !accountId) { await app.reload(); return chooseAccount(app, file, error.message); }
      failures.push(`${file.name}: ${error.message}`);
    }
  }
  await app.reload();
  const warnings = reports.flatMap((r) => r.warnings);
  if (!warnings.length && !failures.length) {
    const added = reports.reduce((sum, r) => sum + r.added, 0);
    return toast(added ? `Wczytano nowe operacje: ${added}.` : 'Wszystkie operacje z pliku już tu są.');
  }
  sheet('Wynik wczytywania', [
    ...reports.map((r) => h('div', h('h3', r.file), h('p', `${r.account}: nowe operacje ${r.added}, powtórzone ${r.skipped}.`), r.warnings.length > 0 && h('ul.warns', r.warnings.map((w) => h('li', w))))),
    failures.length > 0 && h('div', h('h3', 'Nie wczytano'), h('ul.warns', failures.map((f) => h('li', f)))),
  ]);
}

function chooseAccount(app, file, message) {
  const { accounts } = app.state;
  sheet('Z którego rachunku jest ten plik?', [h('p', `${file.name}. ${message}`),
    h('div.form', accounts.map((a) => h('button.btn', { type: 'button', onclick: () => { closeSheet(); upload(app, [file], a.id); } }, a.name))),
    h('button.btn', { type: 'button', onclick: () => accountForm(app, null, (id) => upload(app, [file], id)) }, icon('plus'), 'Nowy rachunek')]);
}

function accountForm(app, account, then) {
  const name = h('input', { value: account?.name || '', placeholder: 'Np. Moje IKE', maxlength: 60 });
  const type = h('select', Object.entries(TYPES).map(([k, text]) => h('option', { value: k, selected: k === (account?.type || 'zwykly') }, text)));
  const number = h('input', { value: account?.number || '', inputmode: 'numeric', disabled: !!account });
  const currency = h('select', { disabled: !!account }, ['PLN', 'EUR', 'USD', 'GBP'].map((c) => h('option', { value: c, selected: c === (account?.currency || 'PLN') }, c)));
  const save = act(async () => {
    const body = { name: name.value.trim() || TYPES[type.value], type: type.value, number: number.value.trim() || null, currency: currency.value };
    const result = await api(account ? `accounts/${account.id}` : 'accounts', { method: account ? 'PUT' : 'POST', body });
    closeSheet();
    if (then) return then(result.id);
    toast(account ? 'Zapisano rachunek.' : 'Dodano rachunek.');
    app.reload();
  });
  const remove = () => sheet(`Usunąć rachunek ${account.name}?`, h('p', `Zniknie rachunek i jego operacje (${account.ops}). Możesz je odzyskać, wczytując ponownie eksport z XTB; operacje dodane ręcznie przepadną.`), [
    h('button.btn', { type: 'button', onclick: closeSheet }, 'Zostaw'),
    h('button.btn.danger', { type: 'button', onclick: act(async () => { await api(`accounts/${account.id}`, { method: 'DELETE' }); closeSheet(); toast('Usunięto rachunek.'); app.reload(); }) }, 'Usuń rachunek'),
  ]);
  sheet(account ? 'Rachunek' : 'Nowy rachunek', h('div.form', h('label', 'Nazwa', name), h('label', 'Rodzaj', type),
    h('div.pair', h('label', 'Numer w XTB', number), h('label', 'Waluta', currency))),
  [account && h('button.btn', { type: 'button', onclick: remove }, 'Usuń…'), h('button.btn.primary', { type: 'button', onclick: save }, account ? 'Zapisz rachunek' : 'Dodaj rachunek')].filter(Boolean));
}

function instrumentForm(app, symbol) {
  const quote = h('input', { placeholder: 'Np. CDR.WA', autocapitalize: 'characters', autocomplete: 'off' });
  const hint = h('small', '');
  api('instruments').then((all) => {
    const i = all.find((x) => x.symbol === symbol);
    quote.value = i?.quote_symbol || '';
    hint.textContent = `Puste pole oznacza domyślny symbol ${i?.default_quote}. Właściwy znajdziesz w wyszukiwarce finance.yahoo.com.`;
  });
  sheet(symbol, [h('label', 'Symbol na Yahoo Finance', quote, hint),
    h('button.btn', { type: 'button', onclick: () => priceForm(app, symbol) }, 'Wpisz kurs ręcznie')],
  [h('button.btn.primary', { type: 'button', onclick: act(async () => {
    await api(`instruments/${encodeURIComponent(symbol)}`, { method: 'PUT', body: { quote_symbol: quote.value.trim() || null } });
    closeSheet(); toast('Zapisano. Pobieram kursy.'); app.reload();
  }) }, 'Zapisz symbol')]);
}

function priceForm(app, symbol, currency) {
  const day = h('input', { type: 'date', value: today(), max: today() }), close = h('input', { inputmode: 'decimal', placeholder: '0,00' });
  sheet(`Kurs ${symbol}`, h('div.form', h('div.pair', h('label', 'Dzień', day), h('label', `Kurs${currency ? ` w ${currency}` : ' w walucie notowań'}`, close))),
    [h('button.btn.primary', { type: 'button', onclick: act(async () => {
      const value = Number(close.value.replace(/\s/g, '').replace(',', '.'));
      if (!(value > 0)) throw new Error('Kurs musi być liczbą większą od zera.');
      await api(`instruments/${encodeURIComponent(symbol)}/price`, { method: 'POST', body: { day: day.value, close: value } });
      closeSheet(); toast('Zapisano kurs.'); app.reload();
    }) }, 'Zapisz kurs')]);
}

function folderForm(app) {
  const input = h('input', { value: app.state.settings.watch_dir, placeholder: 'Np. C:\\Users\\Ja\\Downloads' });
  sheet('Folder z eksportami', h('label', 'Pełna ścieżka na tym komputerze', input, h('small', 'Może to być folder Pobrane. Inne pliki Excela pomijam. Puste pole przywraca folder domyślny.')),
    [h('button.btn.primary', { type: 'button', onclick: act(async () => { await api('settings', { method: 'PUT', body: { watch_dir: input.value.trim() } }); closeSheet(); toast('Zapisano folder.'); app.reload(); }) }, 'Zapisz folder')]);
}

function settingsPanel(app) {
  const { settings: s, benchmarks } = app.state;
  const save = (key) => act(async (event) => {
    const value = event.target.type === 'checkbox' ? (event.target.checked ? '1' : '0') : event.target.value;
    await api('settings', { method: 'PUT', body: { [key]: value } });
    s[key] = value;
    toast('Zapisano ustawienie.');
  });
  const known = s.benchmark in benchmarks;
  const options = Object.entries(known ? benchmarks : { ...benchmarks, [s.benchmark]: s.benchmark });
  return h('section.panel', h('h2', 'Ustawienia'),
    h('div.field', 'Wygląd',
      segmented('Wygląd', [['auto', 'System'], ['light', 'Jasny (Alabaster)'], ['dark', 'Ciemny (Ciepły grafit)']], theme.get(), (value) => {
        theme.set(value);
        app.drawTop();
        app.render();
      })),
    h('div.cols.even',
      h('div.form',
        h('label', 'Porównuj portfel z', h('select', { onchange: save('benchmark') }, options.map(([k, name]) => h('option', { value: k, selected: k === s.benchmark }, name)))),
        h('label', 'Stopa wolna od ryzyka, %', h('input', { inputmode: 'decimal', value: s.risk_free.replace('.', ','), onchange: save('risk_free') }), h('small', 'Do wskaźnika Sharpe’a. Wpisz np. oprocentowanie lokaty.'))),
      h('div.form',
        h('label', 'Twoja stawka PIT', h('select', { onchange: save('ikze_tax_rate') }, [['12', '12%'], ['19', '19% (podatek liniowy)'], ['32', '32%']].map(([k, name]) => h('option', { value: k, selected: +k === +s.ikze_tax_rate }, name)))),
        h('label', 'Roczny dochód na skali, zł', h('input', { inputmode: 'decimal', value: s.scale_income.replace('.', ','), placeholder: 'Nieobowiązkowe', onchange: save('scale_income') }), h('small', 'Po odliczeniach. Potrzebny tylko do dokładnego podatku przy zwrocie z IKZE.')),
        h('label.check', h('input', { type: 'checkbox', checked: s.ikze_self_employed === '1', onchange: save('ikze_self_employed') }), h('span', 'Prowadzę działalność (wyższy limit IKZE)')))),
    !app.state.remote && h('a.btn', { href: '/api/backup', download: true, style: { justifySelf: 'start' } }, icon('save'), 'Pobierz kopię danych'));
}

// Pierwsze uruchomienie

export function welcome(app) {
  return h('section.panel', { style: { maxWidth: '640px' } },
    h('h2', 'Zacznij od wczytania historii z XTB'),
    exportSteps(), dropZone(app),
    h('p.muted.small', 'Dane zostają na tym komputerze. Do internetu trafiają tylko pytania o kursy instrumentów i walut.'),
    h('button.btn', { type: 'button', style: { justifySelf: 'start' }, onclick: () => accountForm(app, null) }, 'Wolę wpisać operacje ręcznie'));
}
