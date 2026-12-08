# Parowanie przeglądarki z FanFilm TUI

Niektóre źródła wymagają aktywnej sesji przeglądarki lub ciasteczka Cloudflare
`cf_clearance`. FanFilm może odebrać je od userscriptu na tym samym komputerze.
Ciasteczko i User-Agent muszą pochodzić z tej samej sesji; samo ciasteczko nie
zapewnia dostępu, jeśli serwis blokuje region lub adres IP.

## Instalacja i parowanie

1. Uruchom FanFilm TUI (`./run_tui.sh` albo `fanfilm-tui`).
2. Zainstaluj Tampermonkey lub zgodny menedżer userscriptów.
3. Otwórz **http://127.0.0.1:8663/** i zainstaluj skrypt z linku na lokalnej stronie.
   Skrypt zawiera token bieżącego profilu. Surowy plik z repozytorium wymaga
   parowania i nie powinien zastępować wersji pobranej z uruchomionej aplikacji.
4. Jeżeli menedżer skryptów tego wymaga, zezwól temu skryptowi na odczyt
   ciasteczek i połączenia z `127.0.0.1`. W Tampermonkey ustawienia ciasteczek
   są dostępne w trybie zaawansowanym.
5. Otwórz obsługiwany serwis, zaloguj się lub przejdź jego wyzwanie Cloudflare
   i uruchom odtwarzacz. Panel userscriptu pokazuje wynik synchronizacji.
6. Wróć do TUI i ponów wyszukiwanie źródeł albo odtwarzanie.

Serwer odbiera ciasteczka i User-Agent, a dla obsługiwanych serwisów także dane
sesji/OTP. Netmirror odnawia token po otrzymaniu kodu i okresowo w aplikacji.
Po zmianie profilu albo usunięciu jego tokenu zainstaluj ponownie lokalny skrypt.
Nie udostępniaj sparowanego skryptu, ponieważ zawiera token do danych profilu.

## Ręczne wprowadzenie danych

Na lokalnej stronie **http://127.0.0.1:8663/** wybierz serwis i wprowadź dane
z własnej sesji przeglądarki. Formularz jest już sparowany z uruchomionym TUI;
wartości poświadczeń są ukryte do czasu ich odsłonięcia. Dla `cf_clearance`
przekaż również dokładny User-Agent tej przeglądarki.

## Gdy synchronizacja nie działa

- **Brak połączenia:** aplikacja musi działać na tym samym komputerze; port 8663
  może być zajęty. Sprawdź komunikat aplikacji i `fanfilm_tui.log` w profilu.
- **401:** skrypt ma token innego profilu. Zainstaluj go z bieżącej lokalnej strony.
- **403 serwisu:** odśwież sesję na właściwej domenie odtwarzacza, sprawdź zgodność
  User-Agent i adresu IP. Domeny odtwarzacza mogą różnić się od domeny katalogu.
- **Brak dostępu do ciasteczek:** sprawdź uprawnienia menedżera userscriptów oraz
  obsługę domeny w skrypcie. Nie każda przeglądarka udostępnia cookies HttpOnly.

Czas ważności sesji zależy od serwisu. Konta, ograniczenia geograficzne i dostępność
hostingów pozostają wymaganiami danego dostawcy.
