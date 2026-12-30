# Przewodnik stylu graficznego — „Cichy Kapitał”

Specyfikacja wizualna aplikacji **Portfel**, przeznaczona dla osób rozwijających interfejs oraz narzędzi AI. Uzupełnia [DESIGN.md](DESIGN.md) (zasady UX, odstępy, responsywność) o konkretne tokeny, typografię, komponenty i reguły wizualne.

---

## 1. Założenia wizualne

- **Spokojny minimalizm finansowy:** interfejs ma wyciszać szum i kierować wzrok na liczby. Zamiast ciężkich ramek i krzykliwych akcentów hierarchię budują światło, proporcje typografii i subtelne różnice powierzchni.
- **Dwa równorzędne, ciepłe motywy:**
  - **Alabaster** (`light`, domyślny) — ciepły papier zamiast sterylnej bieli.
  - **Ciepły grafit** (`dark`) — głęboki, ciepły obsydian zamiast zimnego granatowego łupka.
- **Monochromatyczne sterowanie, kolor tylko dla znaczenia:** nawigacja, przyciski i aktywne filtry są w odcieniach atramentu lub kości słoniowej. Barwy pojawiają się wyłącznie tam, gdzie niosą informację (dane portfela, benchmark, zysk/strata, ostrzeżenia).
- **Zero zewnętrznych zależności:** brak zewnętrznych fontów CDN, brak frameworków CSS, pełna zgodność ze ścisłym nagłówkiem CSP (`default-src 'self'`).

---

## 2. Mechanizm motywów

- Tokeny obu motywów są zdefiniowane w `portfel/static/app.css`:
  - `:root` — wariant jasny (**Alabaster**),
  - `:root[data-theme="dark"]` — wariant ciemny (**Ciepły grafit**).
- Preferencja użytkownika zapisuje się w `localStorage` pod kluczem `motyw` (`'light'`, `'dark'` lub brak klucza = tryb `System`).
- `portfel/static/theme.js` ładuje się synchronicznie w `<head>` przed arkuszem CSS (jako osobny plik ze względu na CSP `default-src 'self'`), ustawiając `document.documentElement.dataset.theme` i `meta[name="theme-color"]` jeszcze przed pierwszym malowaniem strony.
- Logikę przełączania w aplikacji obsługuje obiekt `theme` w `portfel/static/ui.js` (`get`, `resolved`, `apply`, `set`, `toggle`, `onSystemChange`).
- **Zasada absolutna:** nigdy nie wpisuj kolorów na sztywno w JS ani w nowych regułach CSS — zawsze używaj zmiennych z `:root`. Jeśli potrzebujesz półprzezroczystej barwy (np. mapa ciepła), użyj tokenu RGB (`--heat-up-rgb`, `--heat-down-rgb`) albo `color-mix()`.

---

## 3. Paleta tokenów kolorystycznych

### Powierzchnie, krawędzie i cienie

| Token | Jasny — Alabaster | Ciemny — Ciepły grafit | Zastosowanie |
|---|---|---|---|
| `--night` | `#F7F6F2` | `#111110` | Główne tło strony i pól formularzy |
| `--nav-bg` | `#F2F0EA` | `#151513` | Boczna szyna nawigacji (od 640 px) |
| `--panel` | `#FFFFFF` | `#191917` | Karty (`.panel`), panel boczny (`#sheet`), menu (`#menu`), podpowiedź (`#tip`) |
| `--raised` | `#F2F0EB` | `#22211E` | Tło przycisków drugorzędnych, ścieżki `.seg`, paski postępu, tagi |
| `--hover` | `#FAF9F6` | `#20201D` | Subtelne podświetlenie wiersza po najechaniu |
| `--chosen` | `#EFECE5` | `#262522` | Aktywny (wybrany) wiersz w tabeli Pozycji, hover przycisków |
| `--line` | `rgba(24, 24, 21, 0.085)` | `rgba(244, 241, 234, 0.08)` | Delikatne obramowanie kart i kontrolek |
| `--line-strong` | `rgba(24, 24, 21, 0.16)` | `rgba(244, 241, 234, 0.16)` | Obramowanie pól formularzy, linia nad sumą, osie wykresu |
| `--divider` | `rgba(24, 24, 21, 0.065)` | `rgba(244, 241, 234, 0.06)` | Cienkie linie między wierszami list, tabel i siatką wykresu |
| `--shadow-card` | miękki cień `0 4px 16px` (2,5–3%) | głęboki cień `0 8px 24px` (18–28%) | Delikatne uniesienie kart `.panel` i siatki `.stats` |
| `--shadow-float` | `0 14px 36px` (12%) | `0 18px 44px` (50%) | Elementy pływające: `#sheet`, `#menu`, `#tip`, `#toast` |

### Typografia i akcje

| Token | Jasny — Alabaster | Ciemny — Ciepły grafit | Zastosowanie |
|---|---|---|---|
| `--text` | `#171714` | `#F2F0EB` | Tekst główny, nagłówki, wartości |
| `--text-2` | `#57554E` | `#A5A298` | Etykiety zestawień, opisy, nieaktywne pozycje nawigacji |
| `--text-3` | `#6E6A61` | `#8F8C83` | Opisy pomocnicze, daty, osie wykresów, placeholdery; kontrast min. 4,5:1 na każdej powierzchni |
| `--action` | `#1B1B18` | `#EFECE5` | Tło głównych przycisków (`.btn.primary`), aktywnej zakładki rachunku, `#toast` |
| `--action-fg` | `#FAF9F6` | `#141412` | Tekst na tle `--action` |
| `--action-hover` | `#30302B` | `#FFFFFF` | Stan hover dla `--action` |

### Kolory semantyczne i wykresy

| Token | Jasny — Alabaster | Ciemny — Ciepły grafit | Zastosowanie |
|---|---|---|---|
| `--series-1` | `#2A5C6B` | `#6CA2B3` | Główna seria danych portfela (petrol / stalowy błękit), paski alokacji, limit IKE/IKZE |
| `--series-2` | `#B87B48` | `#D49A68` | Seria porównawcza — benchmark rynkowy (ciepły bursztyn / piasek) |
| `--series-muted` | `#A39F95` | `#6C6960` | Seria pomocnicza (linia wpłat, przerywana) |
| `--link` / `--focus` | `#2A5C6B` | `#87B8C7` / `#6CA2B3` | Linki tekstowe oraz pierścień fokusu `:focus-visible` |
| `--up` / `--up-bg` | `#1D7552` / `9%` | `#52AB85` / `13%` | Zysk, wzrost, pełny limit (zawsze ze znakiem `+`) |
| `--down` / `--down-bg` | `#B54947` / `9%` | `#D97370` / `13%` | Strata, spadek od szczytu (zawsze ze znakiem `−`) |
| `--warn` / `--warn-bg` | `#8F5E16` / `#FAF3E5` | `#DFAC5C` / `#261F13` | Ostrzeżenia (`.notice`, `.tag.warn`, `.warns`) |
| `--info-bg` / `--info-fg` | `#EEF3F4` / `#214854` | `#182327` / `#C3DCE4` | Baner informacyjny (`.notice.info`), aktywny stan strefy upuszczania `.drop.over` |
| `--danger-bg` / `--danger-fg` | `#F9EAE9` / `#993432` | `#311919` / `#F2A8A6` | Przyciski destrukcyjne (`.btn.danger`) |
| `--heat-up-rgb` / `--heat-down-rgb` | `29, 117, 82` / `181, 73, 71` | `82, 171, 133` / `217, 115, 112` | Intensywność komórek mapy ciepła (`rgba(..., 0.06–0.30)`) |
| `--qr-ink` / `--qr-paper` | `#171714` / `#FFFFFF` | bez zmian | Kod QR (`.qr`): zawsze ciemny na białym, żeby aparat go odczytał |

---

## 4. Typografia i formatowanie liczb

- **Stos czcionek:**
  - Interfejs: `-apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display", "Inter", "Segoe UI", Roboto, sans-serif`
  - Kod / ścieżki: `ui-monospace, "SF Mono", Consolas, monospace`
- **Skala i wagi (unikamy ciężkiego `700+`):**
  - Kwota główna (`.hero .value`): `clamp(38px, 9vw, 54px)`, `font-weight: 520`, `line-height: 1.06`, `letter-spacing: -0.038em`; waluta w `<small>`: `0.44em`, waga `420`, kolor `--text-3`.
  - Duża liczba w szczegółach / limitach (`.big`): `28px`, waga `560`, `letter-spacing: -0.03em`.
  - Wartość kafelka wskaźnika (`.stats button > b`): `22px`, waga `550`, `letter-spacing: -0.025em`.
  - Tytuł panelu (`h2`): `16px`, waga `580`, `letter-spacing: -0.015em`.
  - Treść podstawowa (`body`): `15px`, `line-height: 1.5`, waga `400`.
  - Tabele i listy: `14px`, wyróżnienia waga `540`–`560`.
  - Etykiety pomocnicze (`.small`, `th`, osie wykresów): `12px`–`13px`, waga `450`–`500`, kolor `--text-3`.
- **Liczby:**
  - Każda wartość finansowa, procent i data w tabeli ma klasę `.num` (`font-variant-numeric: tabular-nums lining-nums; white-space: nowrap;`).
  - Formatowanie odbywa się wyłącznie przez `fmt` w `portfel/static/ui.js` (polskie separatory, prawdziwy znak minusa `−`, znak `+` przy zmianach).

---

## 5. Komponenty i wzorce

- **Otwarty nagłówek (`.hero`):** główna kwota portfela i dywidend stoi bezpośrednio na tle `--night`, bez zamykania w panelu.
- **Karty (`.panel`):** `border-radius: 16px`, `padding: 20px` (telefon) / `24px` (od 640 px), `border: 1px solid var(--line)`, `box-shadow: var(--shadow-card)`. Nie zagnieżdżaj kart wewnątrz kart.
- **Górny pasek (`#top`):** półprzezroczysty z `backdrop-filter: blur(12px)`. Przełącznik rachunków używa okrągłych zakładek (`border-radius: 999px`) z aktywnym stanem `--action` / `--action-fg`.
- **Nawigacja (`#nav`):**
  - Telefon (`< 640px`): dolny półprzezroczysty pasek z 4 głównymi widokami + `Więcej`.
  - Tablet (`640–1079px`): wąska szyna `84 px` z ikonami na tle `--nav-bg`.
  - Desktop (`>= 1080px`): szyna `220 px` z nazwami; aktywna zakładka ma tło `--panel` i delikatny cień.
  - Znak marki (`icon.svg`): w trybie ciemnym automatycznie odwracany (`filter: invert(0.93)`), aby zachować spójny monochromatyczny kontrast.
- **Przyciski (`.btn`):** minimalna wysokość `44 px`, `border-radius: 10px`, waga `540`.
  - `.btn.primary` — tylko jedna główna akcja w danej sekcji lub stopce formularza.
  - `.btn` — akcje drugorzędne (`--raised` + `--line`).
  - `.btn.ghost` / `.btn.icon` — akcje ciche w nagłówkach kart i w wierszach list.
  - `.btn.danger` — wyłącznie akcje nieodwracalne (np. usunięcie rachunku).
- **Przełączniki segmentowe (`.seg`):** tło `--raised`, aktywny przycisk podniesiony do `--panel`. Wewnątrz `.group` i `.field` mają `width: fit-content; max-width: 100%`, aby tor nie rozciągał się pusto na całą szerokość karty.
- **Listy i tabele (`.rows`, `table`):** rozdzielone wyłącznie włosowatą linią `--divider`, wiersze o wysokości min. `54–60 px`. Wybrany wiersz w Pozycjach (`tr[data-chosen]`) dostaje ciepłe tło `--chosen`.
- **Paski (`.bars`, `.meter`):**
  - Alokacja (`.bars i`): cienki pasek `4 px` z pełnym zaokrągleniem (`999px`) w kolorze `--series-1`.
  - Limit IKE/IKZE (`.meter`): tor `6 px` w kolorze `--raised`, wypełnienie `--series-1` (lub `--up` po osiągnięciu 100%).
- **Wskaźniki (`.stats`):** siatka kart rozdzielonych linią `1 px` w kolorze `--divider`, z miękkim hoverem `--hover`; każdy kafelek po kliknięciu otwiera wyjaśnienie w `#sheet`.
- **Wyliczenia (`portfel/static/explain.js`):** kolejność w `#sheet` jest stała: opis, Wzór, Dane, Wyliczenie, tabela, uwaga. Wzór i rachunek stoją w bloku `.formula` na tle `--night`, a wynik (`.result`) w kolorze `--text`. Liczba w tekście, którą można nacisnąć, ma klasę `.tap` (kropkowane podkreślenie `--line-strong`).

---

- **Telefon (`< 640px`):** przesuwanie wyłącznie w pionie.
  - Siatki mają `grid-template-columns: minmax(0, 1fr)`. Bez tego Safari poszerza stronę do najszerszego elementu, a Chrome nie, więc test w samym Chrome tego nie pokaże.
  - `.seg` dzieli szerokość po równo. Zakładki rachunków, które się nie mieszczą, zamieniają się w listę (`.account`).
  - Tabela od czterech kolumn ma klasę `.stack` i staje się listą podpisanych wartości, a mapa miesięcy siatką 4 × 3 (`.year-grid`).
  - Częste działania są u dołu: nawigacja, wybór rachunku w menu „Więcej” i przycisk „Zamknij” w panelach.

## 6. Wykresy i ikony

- **Wykresy (`portfel/static/charts.js`):**
  - Linia główna: `stroke-width: 1.9`, zaokrąglone łączenia (`round`).
  - Linia pomocnicza (np. wpłaty): `dashed: true` → `stroke-width: 1.5`, `stroke-dasharray: 4 4` oraz odpowiadająca przerywana kreska w legendzie (`.key.dashed`).
  - Pole pod krzywą (`area: true`): pionowy gradient SVG od `15%` do `0%` krycia w kolorze serii (odwrócony dla serii ujemnych, takich jak spadek od szczytu).
  - Siatka: `1 px` w kolorze `--divider`; linia zera w kolorze `--line-strong`; kursor (`.cross`) przerywany (`2 3`); punkty o promieniu `4.5 px` z obwódką `var(--panel)`.
  - Słupki (`columnChart`): wypełnienie `var(--series-1)` z `fill-opacity: 0.82`, po najechaniu lub fokusie `1.0`.
- **Ikony (`portfel/static/ui.js`):**
  - Jednolite SVG `24 × 24` (`19 × 19 px` w CSS), `fill: none`, `stroke: currentColor`, `stroke-width: 1.7`, `stroke-linecap: round`, `stroke-linejoin: round`.

---

## 7. Ruch i lista kontrolna dla nowych zmian

- **Krzywa przejść:** `--ease: cubic-bezier(0.22, 1, 0.36, 1)`, krótkie czasy (`140–200 ms`). Wszystkie animacje i przejścia są wyłączane przy `@media (prefers-reduced-motion: reduce)`.
- **Zanim zacommitujesz zmianę w UI, sprawdź:**
  1. Czy widok wygląda dobrze i ma czytelny kontrast w **obu motywach** (Alabaster i Ciepły grafit)? Tekst: min. **4,5:1** względem tła, na którym stoi, także `--raised` i `--chosen`.
  2. Czy nie wprowadzono sztywnych kolorów HEX/RGB poza blokami tokenów w `app.css`?
  3. Czy wszystkie klikalne elementy mają min. `44 × 44 px`, a pola formularzy `16 px`?
  4. Czy wszystkie liczby finansowe mają `.num` oraz poprawny znak `+` / `−`?
  5. Czy widok dobrze układa się na telefonie (`< 640 px`, od 320 px, także w Safari i bez przesuwania w bok) i szerokim ekranie (`>= 1280 px`)?
  6. Czy strona ładuje się bez błędów w konsoli i bez naruszeń CSP (`default-src 'self'`)?
