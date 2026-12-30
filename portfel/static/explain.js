// Objaśnienia wskaźników: opis, wzór, dane i wyliczenie na prawdziwych liczbach.
import { api, fmt, h, sheet, toast } from './ui.js';

export const p2 = (v) => (v == null ? '–' : `${fmt.num(v * 100, 2)}%`);
const signed = (v) => (v > 0 ? `+${p2(v)}` : p2(v));
const index = (v) => fmt.num(v, 4);
const minus = (v) => (v < 0 ? `(${fmt.zl2(v)})` : fmt.zl2(v));

const list = (rows) => h('dl.sum', rows.filter(Boolean).map(([name, value]) => h('div', h('dt', name), h('dd.num', value))));
/** Od czterech kolumn w górę tabela na telefonie zamienia się w listę (.stack), a zera znikają. */
const table = (head, rows) => h('div.scroll', h(head.length > 3 ? 'table.stack' : 'table',
  h('thead', h('tr', head.map((c) => h('th', c)))),
  h('tbody', rows.map((r) => h('tr', r.map((c, i) => h('td', { 'data-label': head[i], 'data-zero': c === '0,00' }, c)))))));

/** Bloki objaśnienia. `steps` to kolejne linie rachunku, ostatnia jest wynikiem. */
export function calculation({ text, formula, data, steps, more, note }) {
  return [
    text && h('p', text),
    formula && h('section.calc', h('h3', 'Wzór'), h('div.formula', [formula].flat().map((line) => h('p', line)))),
    data && h('section.calc', h('h3', 'Dane'), list(data)),
    steps && h('section.calc', h('h3', 'Wyliczenie'), h('div.formula', steps.map((line, i) => h(i === steps.length - 1 ? 'p.result' : 'p', line)))),
    more,
    note && h('p.muted.small', note),
  ].filter(Boolean);
}
export const explain = (title, content) => sheet(title, calculation(content));

/** Liczba, którą można nacisnąć, żeby zobaczyć wyliczenie. */
export const tappable = (content, title, build) =>
  h('button.tap', { type: 'button', 'aria-label': `${typeof content === 'string' ? content : content.textContent}. Pokaż wyliczenie`, onclick: () => explain(title, build()) }, content);

const range = (e) => `${fmt.dayShort(e.from)} – ${fmt.dayShort(e.to)}`;

export const metricDetails = {
  twr: (m) => {
    const e = m.explain;
    return {
      text: 'Wynik samych inwestycji, bez wpływu tego, kiedy i ile wpłacasz (TWR). Tę liczbę porównuj z indeksami i funduszami.',
      formula: ['stopa dnia = (wartość na koniec dnia + wypłaty) ÷ (wartość z poprzedniego dnia + wpłaty) − 1', 'TWR = (1 + r₁) × (1 + r₂) × … × (1 + rₙ) − 1'],
      data: [['Okres', range(e)], ['Liczba dni', String(m.days)]],
      steps: [e.chain.length <= 12 ? `${e.chain.map(([, r]) => index(1 + r)).join(' × ')} − 1` : `iloczyn ${e.chain.length} miesięcy z tabeli − 1`, `= ${signed(m.twr)}`],
      more: h('section.calc', h('h3', 'Miesiące w tym okresie'), table(['Miesiąc', 'Stopa', '1 + r'], [...e.chain].reverse().map(([month, r]) => [fmt.month(month), signed(r), index(1 + r)]))),
      note: 'Każdy miesiąc to iloczyn jego dni. Dni zobaczysz po naciśnięciu miesiąca w tabeli „Miesiąc po miesiącu”. Mnożniki są zaokrąglone, więc wynik z kalkulatora może się różnić na ostatnim miejscu.',
    };
  },
  xirr: (m) => ({
    text: `Średnia roczna stopa, jaką zarobiły Twoje pieniądze, z uwzględnieniem dat i kwot wpłat (XIRR).${m.days < 365 ? ' Okres jest krótszy niż rok, więc wynik przeliczony na rok może być mylący.' : ''}`,
    formula: ['szukamy takiej stopy r, dla której suma ze wszystkich przepływów wynosi 0:', 'Σ kwota ÷ (1 + r)^lata = 0'],
    ...(m.xirr === null ? { note: 'Wskaźnik pojawi się po 30 dniach historii.' } : {
      data: [['Znaleziona stopa r', signed(m.xirr)], ['Liczba przepływów', String(m.explain.flows.length)]],
      steps: [`suma ostatniej kolumny: ${fmt.zl2(Math.abs(m.explain.flows.reduce((a, f) => a + f.present, 0)) < 0.01 ? 0 : m.explain.flows.reduce((a, f) => a + f.present, 0))}`, `r = ${signed(m.xirr)} rocznie`],
      more: h('section.calc', h('h3', 'Przepływy'), table(['Dzień', 'Kwota', 'Lata', 'Kwota ÷ (1 + r)^lata'], [...m.explain.flows].reverse().map((f) => [fmt.dayShort(f.day), fmt.dzl2(f.amount), fmt.num(f.years, 3), fmt.dzl2(f.present)]))),
      note: 'Wpłaty mają minus, bo wychodzą z Twojej kieszeni. Ostatni przepływ to dzisiejsza wartość portfela. Programu Excel użyjesz do sprawdzenia funkcją XIRR; różnica w ostatniej cyfrze wynika z długości roku (365,25 zamiast 365 dni).',
    }),
  }),
  profit: (m) => {
    const e = m.explain;
    return {
      text: 'Zmiana wartości w wybranym okresie po odjęciu wpłat i dodaniu wypłat.',
      formula: 'zysk = wartość na koniec − wartość na początku − wpłaty + wypłaty',
      data: [['Okres', range(e)], ['Wartość na początku', fmt.zl2(e.opening)], ['Wartość na koniec', fmt.zl2(e.closing)], ['Wpłaty', fmt.zl2(e.inflow)], ['Wypłaty', fmt.zl2(e.outflow)]],
      steps: [`${fmt.zl2(e.closing)} − ${fmt.zl2(e.opening)} − ${fmt.zl2(e.inflow)} + ${fmt.zl2(e.outflow)}`, `= ${fmt.dzl2(m.profit)}`],
    };
  },
  drawdown: (m) => {
    const e = m.explain;
    return {
      text: 'Najgłębszy spadek od szczytu do dołka w wybranym okresie. Liczony z indeksu wyników (TWR), więc wypłata pieniędzy nie udaje spadku.',
      formula: 'spadek = indeks w dołku ÷ indeks na szczycie − 1',
      ...(m.max_drawdown_to ? {
        data: [['Szczyt', fmt.day(m.max_drawdown_from)], ['Indeks na szczycie', index(e.peak_index)], ['Dołek', fmt.day(m.max_drawdown_to)], ['Indeks w dołku', index(e.trough_index)], ['Teraz poniżej ostatniego szczytu', p2(m.current_drawdown)]],
        steps: [`${index(e.trough_index)} ÷ ${index(e.peak_index)} − 1`, `= ${p2(m.max_drawdown)}`],
        note: 'Indeks startuje od 1,0000 na początku okresu i rośnie lub spada o stopę każdego dnia.',
      } : { note: 'W tym okresie portfel nie spadł poniżej punktu startu.' }),
    };
  },
  volatility: (m) => {
    const e = m.explain;
    return {
      text: 'Jak mocno wahają się dzienne wyniki, w skali roku. Szerokie indeksy akcji mają zwykle kilkanaście procent.',
      formula: ['s = √( Σ (stopa dnia − średnia)² ÷ (n − 1) )', 'zmienność = s × √252'],
      ...(m.volatility === null ? { note: `Potrzeba co najmniej 60 sesji, a w tym okresie jest ${e.sessions}.` } : {
        data: [['Liczba dni roboczych n', String(e.sessions)], ['Średnia stopa dnia', `${fmt.num(e.mean * 100, 4)}%`], ['Odchylenie dzienne s', `${fmt.num(e.deviation * 100, 4)}%`], ['Sesji w roku', '252']],
        steps: [`${fmt.num(e.deviation * 100, 4)}% × √252 = ${fmt.num(e.deviation * 100, 4)}% × ${fmt.num(Math.sqrt(252), 4)}`, `= ${p2(m.volatility)}`],
      }),
    };
  },
  sharpe: (m) => {
    const e = m.explain;
    return {
      text: 'Ile zysku ponad bezpieczną lokatę przypada na jednostkę ryzyka. Im wyżej, tym lepiej; poniżej zera lokata dałaby więcej.',
      formula: 'Sharpe = (średnia stopa dnia × 252 − stopa wolna od ryzyka) ÷ zmienność',
      ...(m.sharpe === null ? { note: `Potrzeba co najmniej 60 sesji, a w tym okresie jest ${e.sessions}.` } : {
        data: [['Średnia stopa dnia', `${fmt.num(e.mean * 100, 4)}%`], ['W skali roku (× 252)', p2(e.mean * 252)], ['Stopa wolna od ryzyka', p2(e.risk_free)], ['Zmienność', p2(m.volatility)]],
        steps: [`(${p2(e.mean * 252)} − ${p2(e.risk_free)}) ÷ ${p2(m.volatility)}`, `= ${fmt.num(m.sharpe)}`],
        note: 'Stopę wolną od ryzyka zmienisz w zakładce Dane.',
      }),
    };
  },
};

export const profitPct = (s) => ({
  text: 'Cały zysk w stosunku do pieniędzy, które wpłacono i nie wypłacono.',
  formula: 'zysk % = wartość ÷ wpłaty netto − 1',
  data: [['Wartość', fmt.zl2(s.value)], ['Wpłaty minus wypłaty', fmt.zl2(s.net_deposits)], ['Zysk', fmt.dzl2(s.profit)]],
  steps: [`${fmt.zl2(s.value)} ÷ ${fmt.zl2(s.net_deposits)} − 1`, `= ${signed(s.profit_pct)}`],
  note: 'To prosty procent od wpłat. Do porównań z rynkiem lepsza jest Stopa zwrotu w zakładce Wyniki.',
});

export const dayPct = (s) => ({
  text: `Zmiana wartości portfela na ostatniej sesji, ${fmt.day(s.last_day)}, bez wpłat i wypłat.`,
  formula: 'zmiana % = (wartość teraz − wartość przed sesją − wpłaty netto) ÷ wartość przed sesją',
  data: [['Wartość teraz', fmt.zl2(s.value)], ['Wartość przed sesją', fmt.zl2(s.day_before)], ['Wpłaty netto od tego czasu', fmt.zl2(s.day_flows)]],
  steps: [`(${fmt.zl2(s.value)} − ${fmt.zl2(s.day_before)} − ${minus(s.day_flows)}) ÷ ${fmt.zl2(s.day_before)}`, `= ${fmt.dzl2(s.day_change)} ÷ ${fmt.zl2(s.day_before)}`, `= ${signed(s.day_pct)}`],
});

/** Wszystkie procenty jednej pozycji. */
export function positionCalculation(p, total) {
  const block = (name, content) => [h('h3', name), h('div.formula', content.map((line, i) => h(i === content.length - 1 ? 'p.result' : 'p', line)))];
  return h('details', h('summary', 'Jak policzono procenty'), h('div.calc',
    p.gain_pct !== null && block('Zysk', ['wartość ÷ koszt zakupu − 1', `${fmt.zl2(p.value)} ÷ ${fmt.zl2(p.cost)} − 1`, `= ${signed(p.gain_pct)}`]),
    block('Udział w portfelu', ['wartość pozycji ÷ wartość portfela', `${fmt.zl2(p.value)} ÷ ${fmt.zl2(total)}`, `= ${p2(p.share)}`]),
    p.day_pct !== null && block('Ostatnia sesja', ['kurs w zł teraz ÷ kurs w zł przed sesją − 1', `${fmt.num(p.day_price_now, 4)} zł ÷ ${fmt.num(p.day_price_before, 4)} zł − 1`, `= ${signed(p.day_pct)}`]),
    p.currency !== 'PLN' && h('p.muted.small', 'Kurs w złotych uwzględnia zmianę kursu waluty według NBP.')));
}

export const closedPct = (c) => ({
  formula: 'zysk % = kwota ze sprzedaży ÷ koszt zakupu − 1',
  data: [['Kupno od', fmt.dayShort(c.opened)], ['Sprzedaż', fmt.dayShort(c.closed)], ['Sztuki', fmt.qty(c.qty)], ['Koszt zakupu', fmt.zl2(c.cost)], ['Kwota ze sprzedaży', fmt.zl2(c.proceeds)]],
  steps: c.gain_pct === null ? [`${fmt.zl2(c.proceeds)} − ${fmt.zl2(c.cost)}`, `= ${fmt.dzl2(c.gain)}`] : [`${fmt.zl2(c.proceeds)} ÷ ${fmt.zl2(c.cost)} − 1`, `= ${signed(c.gain_pct)}`],
  note: c.gain_pct === null ? 'Akcje otrzymane bez zapłaty nie mają kosztu, więc procentu nie da się policzyć.' : 'Dywidendy z tej spółki nie są tu doliczone.',
});

export const benchmarkPct = (b, e) => ({
  text: `Zmiana kursu ${b.symbol} w złotych w tym samym okresie.`,
  formula: 'stopa = kurs na koniec ÷ kurs na początku − 1',
  data: [['Okres', range(e)], ['Kurs na początku', `${fmt.num(b.first, 4)} zł`], ['Kurs na koniec', `${fmt.num(b.last, 4)} zł`]],
  steps: [`${fmt.num(b.last, 4)} ÷ ${fmt.num(b.first, 4)} − 1`, `= ${signed(b.twr)}`],
  note: '„Te same wpłaty” oznaczają, że za każdą Twoją wpłatę kupujemy ten ETF po kursie z tego dnia, a za wypłatę sprzedajemy.',
});

const chainSteps = (values, result) => [values.length <= 12 ? `${values.map((r) => index(1 + r)).join(' × ')} − 1` : `iloczyn ${values.length} pozycji z tabeli − 1`, `= ${signed(result)}`];

export function yearDetails(year, periods) {
  const months = Object.entries(periods.months).filter(([m]) => m.startsWith(year));
  explain(`Stopa zwrotu za ${year}`, {
    formula: 'rok = (1 + r₁) × (1 + r₂) × … − 1, gdzie r to stopy miesięcy',
    steps: chainSteps(months.map(([, r]) => r), periods.years[year]),
    more: h('section.calc', h('h3', 'Miesiące'), table(['Miesiąc', 'Stopa', '1 + r'], months.map(([m, r]) => [fmt.month(m), signed(r), index(1 + r)]))),
  });
}

export async function monthDetails(app, key, result) {
  try {
    const days = await api(`month?key=${key}&scope=${app.scope}`);
    // Weekendy i święta bez zmian niczego nie wnoszą do iloczynu.
    const moved = days.filter((d) => Math.abs(d.return) > 1e-9 || d.inflow || d.outflow);
    explain(`Stopa zwrotu: ${fmt.month(key)}`, {
      formula: ['stopa dnia = (wartość + wypłaty) ÷ (poprzednia wartość + wpłaty) − 1', 'miesiąc = iloczyn (1 + stopa dnia) − 1'],
      steps: [`iloczyn (1 + stopa) z ${moved.length} dni w tabeli − 1`, `= ${signed(result)}`],
      more: h('section.calc', h('h3', 'Dni ze zmianą'), table(['Dzień', 'Poprzednio', 'Wpłaty', 'Wypłaty', 'Wartość', 'Stopa'],
        moved.map((d) => [fmt.dayShort(d.day), fmt.num(d.before), fmt.num(d.inflow), fmt.num(d.outflow), fmt.num(d.value), signed(d.return)]))),
    });
  } catch (error) { toast(error.message); }
}

// Podatki

const NAMES = { ike: 'IKE', ikze: 'IKZE' };
export function exitDetails(x) {
  const common = { data: [['Wartość konta', fmt.zl2(x.value)], ['Wpłaty przypadające na te środki', fmt.zl2(x.paid)]] };
  if (x.kind === 'ike') return {
    text: 'Zwrot z IKE przed 60. rokiem życia: 19% podatku tylko od zysku. Pobiera go XTB, a na konto dostajesz kwotę po podatku.',
    formula: ['zysk = wartość konta − wpłaty (nie mniej niż 0)', 'podatek = zysk × 19%'],
    ...common,
    steps: [`(${fmt.zl2(x.value)} − ${fmt.zl2(x.paid)}) × 19%`, `= ${fmt.zl2(x.base)} × 19%`, `= ${fmt.zl2(x.tax)}`],
    note: `Przy zwrocie części środków podatek płacisz od takiej samej części zysku. Po ukończeniu 60 lat i spełnieniu warunku wpłat wypłata jest bez podatku.${x.transferred ? ' Uwaga: na konto przeniesiono środki z innej instytucji. Liczę całą tę kwotę jako wpłatę, więc podatek może być wyższy.' : ''}`,
  };
  const scale = x.method === 'skala';
  return {
    text: 'Zwrot z IKZE przed 65. rokiem życia: cała kwota, wpłaty i zysk, dolicza się do dochodu w PIT. XTB nie pobiera tego podatku, tylko wysyła PIT-11, a Ty dopłacasz w zeznaniu rocznym. IKZE można zwrócić tylko w całości.',
    formula: scale ? 'podatek = PIT od (dochód + wartość konta) − PIT od samego dochodu' : 'podatek = wartość konta × Twoja stawka PIT',
    data: [...common.data, scale ? ['Inny dochód na skali w tym roku', fmt.zl2(x.income)] : ['Twoja stawka PIT', p2(x.rate)]],
    steps: scale ? [`PIT od ${fmt.zl2(x.income + x.value)} = ${fmt.zl2(x.scale_after)}`, `PIT od ${fmt.zl2(x.income)} = ${fmt.zl2(x.scale_before)}`, `różnica = ${fmt.zl2(x.tax)}`] : [`${fmt.zl2(x.value)} × ${p2(x.rate)}`, `= ${fmt.zl2(x.tax)}`],
    note: `${scale ? 'Skala: 12% do 120 tys. zł, 32% powyżej, kwota zmniejszająca podatek 3600 zł.' : 'Duży zwrot może wejść w próg 32%. Wpisz swój roczny dochód w zakładce Dane, a policzę to dokładnie.'} Po ukończeniu 65 lat i spełnieniu warunku wpłat podatek to 10% całości, dziś ${fmt.zl(x.retirement_tax)}.`,
  };
}

export const exitLine = (x) => [
  `Gdybyś teraz zamknął ${NAMES[x.kind]}: podatek ok. `, h('b.num', fmt.zl(x.tax)), ', na rękę ', h('b.num', fmt.zl(x.net)),
];

export function okiDetails(o) {
  return {
    text: 'Na OKI nie ma podatku od zysku ani przy wypłacie. Płacisz raz w roku od średniej wartości aktywów, także wtedy, gdy portfel stracił.',
    formula: ['średnia = (suma wartości z każdego dnia + wpłaty z dni, w których była też wypłata, do jej wysokości) ÷ liczba dni z kontem', 'podstawa = (średnia aktywów w zwolnieniu − 100 000 zł, nie mniej niż 0) + średnia aktywów poza zwolnieniem', 'podatek = podstawa × stawka'],
    data: [
      ...o.accounts.flatMap((a) => [[`${a.name}: liczba dni`, String(a.days)], [`${a.name}: suma wycen w zwolnieniu`, fmt.zl2(a.sum_exempt)], [`${a.name}: suma wycen poza zwolnieniem`, fmt.zl2(a.sum_taxed)], a.matched > 0 && [`${a.name}: doliczone wpłaty`, fmt.zl2(a.matched)]].filter(Boolean)),
      ['Średnia w zwolnieniu', fmt.zl2(o.average_exempt)], ['Średnia poza zwolnieniem', fmt.zl2(o.average_taxed)],
      ['Stawka', o.rate === null ? 'jeszcze nieznana' : p2(o.rate)],
    ],
    steps: [`podstawa: max(0; ${fmt.zl2(o.average_exempt)} − ${fmt.zl2(o.exemption)}) + ${fmt.zl2(o.average_taxed)} = ${fmt.zl2(o.base)}`,
      o.rate === null ? 'podatek: brak stawki' : `podatek: ${fmt.zl2(o.base)} × ${p2(o.rate)} = ${fmt.zl2(o.tax)}`],
    note: 'Szacunek zakłada, że średnia z dotychczasowych dni utrzyma się do końca roku. Limit 100 tys. zł jest wspólny dla wszystkich Twoich OKI, także w innych instytucjach. Przy koncie założonym w trakcie roku część komentatorów dzieli przez 365 dni, wtedy podatek wychodzi niższy.',
  };
}
