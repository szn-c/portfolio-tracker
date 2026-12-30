# Portfel

Lokalny tracker portfela giełdowego dla rachunków XTB: IKE, IKZE i zwykłego.
Działa na Twoim komputerze i otwiera się w przeglądarce. Nie ma konta ani chmury.

## Uruchomienie

Potrzebny jest [Python 3.11 lub nowszy](https://www.python.org/downloads/).

| System | Co zrobić |
|---|---|
| Windows | kliknij dwukrotnie `start.bat` |
| macOS, Linux | `./start.sh` |

Pierwszy start trwa zwykle 1–3 minuty, bo instaluje biblioteki. Potem strona otwiera się sama
pod adresem <http://127.0.0.1:8420>. Okno programu musi zostać otwarte.

Żeby najpierw obejrzeć program na zmyślonych danych: `start.bat --demo` lub `./start.sh --demo`.

## Tracker na telefonie

1. Zamknij zwykłe okno programu i uruchom `start-telefon.bat` (Mac i Linux: `./start.sh --telefon`).
2. Gdy Windows zapyta o zaporę, zezwól dla sieci prywatnych.
3. Zeskanuj telefonem kod QR ze strony. Telefon musi być w tym samym Wi-Fi co komputer.
4. Żeby mieć ikonę, wybierz w Safari Udostępnij, potem „Do ekranu początkowego”.

Komputer musi być włączony, a program uruchomiony. Bez kodu dostępu telefon nie zobaczy danych.
Połączenie nie jest szyfrowane, więc używaj go tylko we własnym Wi-Fi i nie przekierowuj portu
w routerze. Kod zmienisz w zakładce Dane, „Połącz telefon”; stare połączenia wtedy wygasną.

## Działanie w tle (Windows)

Uruchom raz `start-w-tle.bat`. Tracker działa odtąd bez czarnego okna, startuje razem z Windows
i wpuszcza telefon z domowego Wi-Fi po podaniu kodu. Strona jest jak zawsze pod adresem
<http://127.0.0.1:8420>. Gdy Windows zapyta o zaporę, zezwól dla sieci prywatnych.

Autostart, dostęp dla telefonu i wyłączenie programu są w zakładce Dane, w sekcji „Działanie w tle”.
Komputer nie może spać: telefon połączy się dopiero po jego wybudzeniu. Komunikaty programu
zapisuje plik `dane/program.log`.

Przed usunięciem lub przeniesieniem folderu wyłącz autostart. Przy aktualizacji wystarczy uruchomić
`start-w-tle.bat` z nowego folderu: zamknie starą wersję i przejmie autostart.

## Skąd biorą się dane

XTB [wyłączyło swoje API 14 marca 2025](https://www.xtb.com/int/help-center/our-platforms-1/do-you-offer-api-1),
więc program nie łączy się z rachunkiem bezpośrednio. Czyta eksporty z xStation:

1. Zaloguj się w przeglądarce na <https://xstation5.xtb.com>.
2. Otwórz **Historia** nad wykresem i ustaw daty od założenia rachunku.
3. Wyeksportuj raport do Excela. XTB może spakować wszystkie rachunki w jeden ZIP; nie musisz go
   rozpakowywać. Nie zmieniaj nazw plików, bo zawierają numer i rodzaj rachunku.
4. Zapisz plik w folderze `dane/import` albo przeciągnij go do okna programu.

Folder jest sprawdzany co 15 sekund. W zakładce Dane możesz wskazać inny, np. Pobrane.
Okresy w plikach mogą się nakładać: powtórzone operacje są pomijane.

| Dane | Źródło |
|---|---|
| Operacje | eksporty XTB, ewentualnie wpisy ręczne |
| Kursy akcji i ETF-ów | Yahoo Finance, a gdy nie zna symbolu, kurs wpisany ręcznie |
| Kursy walut | średnie kursy NBP |

Do internetu trafiają tylko symbole instrumentów, kody walut i zakres dat.

## Co pokazuje

- **Pulpit:** wartość na tle wpłat, zysk i jego składniki, skład portfela.
- **Pozycje:** wartość, zysk i kurs każdej spółki oraz sprzedane pozycje, rozliczone
  tak jak w XTB: z tą pozycją, którą zamykasz, a bez jej numeru metodą FIFO.
- **Wyniki:** stopa zwrotu (TWR), stopa roczna od wpłat (XIRR), zmienność, wskaźnik Sharpe'a,
  największy spadek, porównanie z rynkiem, wyniki miesiąc po miesiącu.
- **Operacje:** pełna historia z wyszukiwaniem, zmianą rodzaju i dodawaniem ręcznym.
- **Dywidendy** oraz **Limity i podatki:** limity wpłat na IKE i IKZE, podatek, gdyby wypłacić środki
  dziś, i roczny podatek od aktywów na OKI (konta dostępne od 1 stycznia 2027).

Wskaźniki procentowe można nacisnąć: pokażą wzór, dane i wyliczenie.

Pozycję lub operację można przytrzymać palcem albo kliknąć prawym przyciskiem, żeby zobaczyć działania.

## Ograniczenia

- Wycena używa kursów zamknięcia i średnich kursów NBP, więc może się nieco różnić od xStation.
- Otwarte pozycje CFD nie są wyceniane. Ich zamknięte wyniki wpływają na gotówkę i zysk.
- To nie jest rozliczenie podatkowe: zysk nie jest liczony po kursach NBP z dnia poprzedzającego.
- Podatki to szacunki, nie porada podatkowa. Zakładają zwrot przed 60. (IKE) lub 65. (IKZE) rokiem życia.
- Stawkę OKI na 2028 rok i kolejne trzeba dopisać w `portfel/taxes.py`. O tym, które aktywa mają
  zwolnienie, program orzeka wstępnie po rynku notowań; można to poprawić przy każdej spółce.
- Limity IKE i IKZE są wpisane w `portfel/limits.py` do 2027 roku; kolejne lata trzeba dopisać.

## Aktualizacja

Zamknij okno programu, pobierz nową wersję i skopiuj do niej folder `dane` ze starej. Numer wersji
widać w oknie programu i na dole zakładki Dane. Po zmianach w odczycie plików wczytaj ostatni
eksport jeszcze raz: brakujące szczegóły się uzupełnią, a operacje nie zdublują.

## Kopia danych

Wszystko jest w folderze `dane`, którego Git nie wysyła. Kopię bazy pobierzesz w zakładce
Dane, w sekcji Ustawienia.

## Dla programisty

```sh
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
```

| Plik | Rola |
|---|---|
| `portfel/xtb.py` | odczyt eksportów XTB |
| `portfel/importer.py` | zapis do bazy, obserwowanie folderu |
| `portfel/quotes.py` | kursy i waluty |
| `portfel/engine.py` | pozycje, historia wartości, wskaźniki |
| `portfel/taxes.py` | podatek z IKE, IKZE i OKI |
| `portfel/phone.py` | tryb na telefon i kod dostępu |
| `portfel/background.py` | działanie w tle i autostart Windows |
| `portfel/app.py` | lokalne API |
| `portfel/static/` | interfejs bez kroku budowania |
