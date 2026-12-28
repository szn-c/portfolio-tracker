# Zasady wyglądu

Dla każdego, kto zmienia interfejs, także dla AI. Styl stawia na spokojny, redakcyjny minimalizm
w dwóch wariantach: jasny **Alabaster** i ciemny **Ciepły grafit**, z monochromatycznymi przyciskami,
dużymi celami dotykowymi i menu po przytrzymaniu.

## Zasady

1. **Minimum na wierzchu.** Lista pokazuje nazwę, wartość i zysk. Reszta jest w szczegółach.
2. **Odstępy ze skali 4 px:** 2, 4, 8, 12, 16, 20, 24, 32. Do 8 px wewnątrz elementu, 12–24 px
   w panelu i między panelami, 32 px między częściami strony. Wyjątek: wcięcia dopasowane do ikon.
3. **Grupuj odległością, nie kreską.** Linie zostają w tabelach, listach i nad sumą.
4. **Cele dotykowe co najmniej 44 × 44 px,** a pola formularzy mają tekst 16 px, żeby iPhone nie przybliżał strony.
5. **Kolor ma znaczenie.** Nawigacja i przyciski są monochromatyczne (atrament / kość słoniowa).
   Stonowany petrol oznacza dane portfela, ciepły bursztyn porównanie z rynkiem, a szałwiowa zieleń
   i terakota oznaczają zysk i stratę — zawsze razem ze znakiem + lub −.
6. **Działania** otwiera przycisk z kropkami, a przytrzymanie i prawy przycisk to skróty do tego samego menu.
7. **Każdy wykres** ma podpowiedź, obsługę klawiaturą i widok tabeli lub te same liczby obok.

## Układ według szerokości okna

| Szerokość | Nawigacja | Treść |
|---|---|---|
| do 639 px | pasek u dołu, reszta pod „Więcej” | jedna kolumna, szczegóły w panelu od dołu |
| 640–1079 px | wąska szyna z ikonami | jedna kolumna, szczegóły w panelu z boku |
| od 1080 px | szyna z nazwami | treść główna 2/3, pomocnicza 1/3 |
| od 1280 px | szyna z nazwami | w Pozycjach szczegóły stoją obok listy |

## Skąd to się wzięło

| Źródło | Co stąd bierzemy |
|---|---|
| [Material 3](https://m3.material.io/foundations/layout/canonical-examples/overview) | lista ze szczegółami, panel pomocniczy na 1/3, pasek i szyna nawigacji |
| [Fluent 2](https://fluent2.microsoft.design/layout) | skala co 4 px, cele 44 × 44, próg 640 px |
| [Carbon](https://www.carbondesignsystem.com/building-blocks/foundations/spacing/overview) | odstęp jako sygnał ważności, większe odstępy na większym ekranie |
| [Atlassian](https://atlassian.design/foundations/spacing) | które odstępy do czego: małe, średnie, duże |
| [Ant Design](https://ant.design/docs/spec/layout) | stała nawigacja z lewej i elastyczna treść |
| [Apple HIG](https://developer.apple.com/design/human-interface-guidelines/layout) | do sprawdzenia: strony nie udało się odczytać automatycznie |

Kolory i tokeny obu motywów są w `portfel/static/app.css` (`:root` i `:root[data-theme="dark"]`),
a pełną specyfikację wizualną opisuje [STYLE_GUIDE.md](STYLE_GUIDE.md).
