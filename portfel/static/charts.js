// Wykresy SVG bez zewnętrznych bibliotek. Wartości z podpowiedzi są też w widoku tabeli.
import { $, fmt, h, icon, sheet } from './ui.js';

const NS = 'http://www.w3.org/2000/svg';
function s(tag, attributes, ...children) {
  const element = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attributes || {})) element.setAttribute(key, value);
  element.append(...children);
  return element;
}

function niceTicks(low, high, count) {
  const span = high - low || 1;
  const raw = span / count, power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].find((m) => m * power >= raw) * power;
  const ticks = [];
  for (let v = Math.ceil(low / step - 1e-9) * step; v <= high + step * 1e-9; v += step) ticks.push(Math.abs(v) < step / 1e6 ? 0 : v);
  return ticks;
}

function dateTicks(days, width) {
  const wanted = Math.max(2, Math.floor(width / 64));
  const from = new Date(`${days[0]}T12:00`), to = new Date(`${days.at(-1)}T12:00`);
  const span = (to - from) / 864e5;
  if (span <= 62) {
    const step = Math.max(1, Math.ceil(days.length / wanted));
    return days.map((day, i) => [i, day]).filter(([i]) => i % step === 0 && i < days.length - step / 2)
      .map(([i, day]) => [i, new Date(`${day}T12:00`).toLocaleDateString('pl-PL', { day: 'numeric', month: 'short' })]);
  }
  const months = span / 30.44;
  const step = [1, 2, 3, 6, 12, 24, 60].find((m) => months / m <= wanted) || 120;
  const ticks = [];
  days.forEach((day, i) => {
    if (day.slice(8) !== '01') return;
    const [year, month] = day.split('-').map(Number);
    if ((year * 12 + month - 1) % step) return;
    ticks.push([i, month === 1 ? String(year) : new Date(`${day}T12:00`).toLocaleDateString('pl-PL', { month: 'short' })]);
  });
  return ticks;
}

// Podpowiedź należy do jednego wykresu i znika razem z nim. Samo `pointerleave` nie wystarcza:
// nie przychodzi, gdy wykres zostanie przerysowany, zniknie z widoku albo kursor opuści okno.
let tipOwner = null;

function showTip(owner, x, y, title, rows) {
  if (tipOwner && tipOwner.element !== owner.element) hideTip();
  tipOwner = owner;
  const tip = $('tip');
  tip.replaceChildren(h('span', title), ...rows.map(([color, value, name]) =>
    h('div', color && h('span.key', { style: { borderColor: color } }), h('b', value), h('span', name))));
  tip.hidden = false;
  const w = tip.offsetWidth, tall = tip.offsetHeight;
  tip.style.left = `${x + 16 + w > innerWidth - 8 ? Math.max(8, x - w - 16) : x + 16}px`;
  tip.style.top = `${Math.max(8, Math.min(innerHeight - tall - 8, y - tall / 2))}px`;
}
function hideTip() {
  const owner = tipOwner;
  tipOwner = null;
  $('tip').hidden = true;
  owner?.reset();
}

addEventListener('pointermove', (event) => {
  // Podpowiedź otwarta klawiaturą zostaje, dopóki wykres ma fokus.
  if (tipOwner && !tipOwner.keyboard && !tipOwner.element.contains(event.target)) hideTip();
}, { capture: true, passive: true });
addEventListener('scroll', () => tipOwner && hideTip(), { capture: true, passive: true });
addEventListener('blur', () => hideTip());
document.documentElement.addEventListener('pointerleave', () => hideTip());
new MutationObserver(() => { if (tipOwner && !tipOwner.element.isConnected) hideTip(); })
  .observe(document.body, { childList: true, subtree: true });

/** Rysuje od nowa przy każdej zmianie szerokości. */
function responsive(draw) {
  const box = h('div.chart');
  let last = 0;
  new ResizeObserver(() => {
    const width = Math.round(box.clientWidth);
    if (width && width !== last) { last = width; hideTip(); box.replaceChildren(draw(width)); }
  }).observe(box);
  return box;
}

const css = (name) => (name.startsWith('--') ? `var(${name})` : name);

/**
 * series: [{name, color, values, area?, width?}], format: opis wartości, axis: opis osi.
 * extra(i): dodatkowe wiersze podpowiedzi.
 */
export function lineChart({ label, days, series, format, axis = format, height = 260, zero = false, extra }) {
  return responsive((width) => {
    const all = series.flatMap((line) => line.values);
    let low = Math.min(...all), high = Math.max(...all);
    if (zero) { low = Math.min(low, 0); high = Math.max(high, 0); }
    const pad = (high - low || Math.abs(high) || 1) * 0.06;
    if (!(zero && low === 0)) low -= pad;
    if (!(zero && high === 0)) high += pad;
    if (high - low < 1e-9) high = low + 1; // same zera, np. rachunek używany tylko do przelewów
    const ticks = niceTicks(low, high, height > 200 ? 4 : 2);
    const left = 8 + Math.max(...ticks.map((t) => axis(t).length)) * 6.6, right = 8, top = 8, bottom = 24;
    const inner = width - left - right, tall = height - top - bottom;
    const X = (i) => left + (days.length > 1 ? (i / (days.length - 1)) * inner : inner / 2);
    const Y = (v) => top + (1 - (v - low) / (high - low)) * tall;
    const svg = s('svg', { viewBox: `0 0 ${width} ${height}`, height, role: 'img', tabindex: '0', 'aria-label': `${label}. Strzałki w lewo i w prawo odczytują kolejne dni.` });

    for (const t of ticks) {
      const y = Math.round(Y(t)) + 0.5;
      svg.append(s('line', { x1: left, x2: width - right, y1: y, y2: y, class: t === 0 && low < 0 ? 'axis' : 'grid' }),
        s('text', { x: left - 8, y: y + 4, 'text-anchor': 'end' }, axis(t)));
    }
    for (const [i, text] of dateTicks(days, inner)) {
      const x = X(i);
      if (x < left + 14 || x > width - 20) continue;
      svg.append(s('text', { x, y: height - 6, 'text-anchor': 'middle' }, text));
    }
    const defs = s('defs');
    svg.append(defs);
    for (const line of [...series].reverse()) {
      const path = line.values.map((v, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`).join('');
      if (line.area) {
        const floor = Y(Math.max(low, Math.min(high, 0)));
        const gid = `g${Math.random().toString(36).slice(2, 8)}`;
        const downArea = line.values.every((v) => v <= 0);
        defs.append(s('linearGradient', { id: gid, x1: '0', y1: downArea ? '1' : '0', x2: '0', y2: downArea ? '0' : '1' },
          s('stop', { offset: '0%', 'stop-color': css(line.color), 'stop-opacity': '0.15' }),
          s('stop', { offset: '100%', 'stop-color': css(line.color), 'stop-opacity': '0' })));
        svg.append(s('path', { d: `${path}L${X(days.length - 1)} ${floor}L${X(0)} ${floor}Z`, fill: `url(#${gid})` }));
      }
      svg.append(s('path', {
        d: path, fill: 'none', stroke: css(line.color),
        'stroke-width': line.dashed ? 1.5 : 1.9,
        ...(line.dashed ? { 'stroke-dasharray': '4 4' } : {}),
        'stroke-linejoin': 'round', 'stroke-linecap': 'round',
      }));
    }

    const cross = s('line', { y1: top, y2: top + tall, class: 'cross', visibility: 'hidden' });
    const dots = series.map((line) => s('circle', { r: 4.5, fill: css(line.color), stroke: 'var(--panel)', 'stroke-width': 2, visibility: 'hidden' }));
    svg.append(cross, ...dots);
    let at = days.length - 1;
    const reset = () => { for (const mark of [cross, ...dots]) mark.setAttribute('visibility', 'hidden'); };
    const read = (index, clientY) => {
      at = Math.max(0, Math.min(days.length - 1, index));
      const x = X(at), box = svg.getBoundingClientRect();
      cross.setAttribute('x1', x); cross.setAttribute('x2', x);
      dots.forEach((dot, k) => { dot.setAttribute('cx', x); dot.setAttribute('cy', Y(series[k].values[at])); });
      for (const mark of [cross, ...dots]) mark.setAttribute('visibility', 'visible');
      showTip({ element: svg, reset, keyboard: clientY === undefined }, box.left + x, clientY ?? box.top + tall / 2, fmt.day(days[at]),
        [...series.map((line) => [css(line.color), format(line.values[at]), line.name]), ...(extra ? extra(at) : [])]);
    };
    const track = (event) => {
      const box = svg.getBoundingClientRect();
      read(Math.round(((event.clientX - box.left - left) / inner) * (days.length - 1)), event.clientY);
    };
    svg.addEventListener('pointermove', track);
    svg.addEventListener('pointerdown', track);
    svg.addEventListener('pointerleave', hideTip);
    svg.addEventListener('pointercancel', hideTip);
    svg.addEventListener('blur', hideTip);
    svg.addEventListener('keydown', (event) => {
      const step = { ArrowLeft: -1, ArrowRight: 1, PageUp: -30, PageDown: 30 }[event.key];
      if (step) { event.preventDefault(); read(at + step); }
    });
    return svg;
  });
}

/** Słupki od jednej linii bazowej: [{label, title, value}]. */
export function columnChart({ label, bars, format, height = 220 }) {
  return responsive((width) => {
    const high = Math.max(...bars.map((b) => b.value), 0) * 1.12 || 1, low = Math.min(...bars.map((b) => b.value), 0);
    const ticks = niceTicks(low, high, 3);
    const left = 8 + Math.max(...ticks.map((t) => fmt.short(t).length)) * 6.6, top = 8, bottom = 24;
    const inner = width - left - 8, tall = height - top - bottom, slot = inner / bars.length;
    const Y = (v) => top + (1 - (v - low) / (high - low)) * tall;
    const svg = s('svg', { viewBox: `0 0 ${width} ${height}`, height, role: 'group', 'aria-label': label });
    for (const t of ticks) {
      const y = Math.round(Y(t)) + 0.5;
      svg.append(s('line', { x1: left, x2: width - 8, y1: y, y2: y, class: t === 0 ? 'axis' : 'grid' }),
        s('text', { x: left - 8, y: y + 4, 'text-anchor': 'end' }, fmt.short(t)));
    }
    const thick = Math.min(24, Math.max(3, slot - 2)), every = Math.ceil(44 / slot);
    bars.forEach((bar, i) => {
      const middle = left + slot * (i + 0.5), y = Y(Math.max(bar.value, 0)), size = Math.abs(Y(bar.value) - Y(0));
      const r = Math.min(4, size, thick / 2), x = middle - thick / 2;
      const mark = s('path', {
        fill: 'var(--series-1)',
        'fill-opacity': '0.82',
        d: bar.value >= 0
          ? `M${x} ${y + size}V${y + r}Q${x} ${y} ${x + r} ${y}H${x + thick - r}Q${x + thick} ${y} ${x + thick} ${y + r}V${y + size}Z`
          : `M${x} ${y}H${x + thick}V${y + size}H${x}Z`,
      });
      const hit = s('rect', { x: middle - slot / 2, y: top, width: slot, height: tall, fill: 'transparent', tabindex: bar.value ? '0' : '-1', role: 'img', 'aria-label': `${bar.title}: ${format(bar.value)}` });
      const reset = () => mark.setAttribute('fill-opacity', '0.82');
      const show = (event) => { const box = hit.getBoundingClientRect(); showTip({ element: hit, reset, keyboard: event.type === 'focus' }, box.left + box.width / 2, box.top + 24, bar.title, [[null, format(bar.value), '']]); mark.setAttribute('fill-opacity', '1'); };
      hit.addEventListener('pointerenter', show); hit.addEventListener('focus', show);
      hit.addEventListener('pointerleave', hideTip); hit.addEventListener('blur', hideTip);
      svg.append(mark, hit);
      if (i % every === 0) svg.append(s('text', { x: middle, y: height - 6, 'text-anchor': 'middle' }, bar.label));
    });
    return svg;
  });
}

export const legend = (series) =>
  h('div.legend', series.map((line) => h('span', h(`span.key${line.dashed ? '.dashed' : ''}`, { style: { borderColor: css(line.color) } }), line.name)));

export const tableButton = (title, days, series, format) =>
  h('button.btn.icon.ghost', { type: 'button', 'aria-label': `${title}: pokaż tabelę`, title: 'Pokaż tabelę', onclick: () => dataTable(title, days, series, format) }, icon('table'));

/** Ten sam wykres w postaci liczb: ostatni dzień każdego miesiąca, a w krótkich okresach każdy dzień. */
function dataTable(title, days, series, format) {
  const daily = days.length <= 92;
  const picked = days.map((_, i) => i).filter((i) => daily || i === days.length - 1 || days[i].slice(0, 7) !== days[i + 1].slice(0, 7)).reverse();
  sheet(title, h('div.scroll', h('table',
    h('thead', h('tr', h('th', 'Dzień'), series.map((line) => h('th', line.name)))),
    h('tbody', picked.map((i) => h('tr', h('td', fmt.dayShort(days[i])), series.map((line) => h('td', format(line.values[i])))))))));
}
