<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE TS>
<TS version="2.1" language="pl_PL">
<context>
    <name>App</name>
    <message>
        <location filename="../app.py" line="21"/>
        <source>Chata currently supports Windows and Linux only.</source>
        <translation>Chata obsługuje obecnie tylko Windows i Linuksa.</translation>
    </message>
    <message>
        <location filename="../app.py" line="23"/>
        <source>Chata runs models with Intel OpenVINO and needs an Intel processor.
Detected: %1</source>
        <translation>Chata uruchamia modele przez Intel OpenVINO i wymaga procesora Intel.
Wykryto: %1</translation>
    </message>
    <message>
        <location filename="../app.py" line="26"/>
        <source>This computer is too weak to run even a small language model.</source>
        <translation>Ten komputer jest za słaby, by uruchomić nawet mały model językowy.</translation>
    </message>
    <message>
        <location filename="../app.py" line="37"/>
        <source>Checking your hardware…</source>
        <translation>Sprawdzam sprzęt…</translation>
    </message>
    <message>
        <location filename="../app.py" line="83"/>
        <source>Open Chata</source>
        <translation>Otwórz Chatę</translation>
    </message>
    <message>
        <location filename="../app.py" line="84"/>
        <source>Open chat</source>
        <translation>Otwórz czat</translation>
    </message>
    <message>
        <location filename="../app.py" line="86"/>
        <source>Quit</source>
        <translation>Zakończ</translation>
    </message>
    <message>
        <location filename="../app.py" line="90"/>
        <source>Server: running</source>
        <translation>Serwer: działa</translation>
    </message>
    <message>
        <location filename="../app.py" line="91"/>
        <source>Server: starting…</source>
        <translation>Serwer: startuje…</translation>
    </message>
    <message>
        <location filename="../app.py" line="92"/>
        <source>Server: failed</source>
        <translation>Serwer: błąd</translation>
    </message>
    <message>
        <location filename="../app.py" line="93"/>
        <source>Server: stopped</source>
        <translation>Serwer: zatrzymany</translation>
    </message>
    <message>
        <location filename="../app.py" line="97"/>
        <source>Stop server</source>
        <translation>Zatrzymaj serwer</translation>
    </message>
    <message>
        <location filename="../app.py" line="97"/>
        <source>Start server</source>
        <translation>Uruchom serwer</translation>
    </message>
</context>
<context>
    <name>ChatPage</name>
    <message>
        <location filename="../ui/pages/chat.py" line="183"/>
        <location filename="../ui/pages/chat.py" line="320"/>
        <source>The server is not running.</source>
        <translation>Serwer nie działa.</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="184"/>
        <source>Start server</source>
        <translation>Uruchom serwer</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="194"/>
        <location filename="../ui/pages/chat.py" line="251"/>
        <source>New chat</source>
        <translation>Nowy czat</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="197"/>
        <source>Delete</source>
        <translation>Usuń</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="208"/>
        <location filename="../ui/pages/chat.py" line="370"/>
        <source>Search the web</source>
        <translation>Szukaj w internecie</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="210"/>
        <source>Lets the model search the web with the engine you pick here: it decides when, or, if it cannot call tools, every message is searched. What it searches for is sent to that engine.</source>
        <translation>Pozwala modelowi szukać w internecie w wybranej tutaj wyszukiwarce: sam decyduje kiedy, a jeśli nie umie wołać narzędzi, szukamy przy każdej wiadomości. To, czego szuka, jest wysyłane do tej wyszukiwarki.</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="214"/>
        <source>Message (Enter sends, Shift+Enter adds a line)</source>
        <translation>Wiadomość (Enter wysyła, Shift+Enter dodaje linię)</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="220"/>
        <source>Send</source>
        <translation>Wyślij</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="300"/>
        <source>Thinking…</source>
        <translation>Myślę…</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="300"/>
        <source>Thinking</source>
        <translation>Myślenie</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="319"/>
        <source>The server is starting…</source>
        <translation>Serwer startuje…</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="377"/>
        <source>No web search</source>
        <translation>Bez szukania w internecie</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="380"/>
        <source>%1 (add an API key in Settings)</source>
        <translation>%1 (dodaj klucz API w Ustawieniach)</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="405"/>
        <source>Searching the web…</source>
        <translation>Szukam w internecie…</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="405"/>
        <source>Answering…</source>
        <translation>Odpowiadam…</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="409"/>
        <source>Web search did not run, answering without it: %1</source>
        <translation>Wyszukiwanie nie zadziałało, odpowiadam bez niego: %1</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="416"/>
        <source>The model got stuck repeating itself and was stopped. Ask again or rephrase; a larger model may cope better.</source>
        <translation>Model utknął w powtarzaniu się i został zatrzymany. Zadaj pytanie ponownie lub sformułuj je inaczej; większy model może sobie lepiej poradzić.</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="419"/>
        <source>The reply hit the length limit and was cut off. Type &quot;continue&quot; to get the rest.</source>
        <translation>Odpowiedź osiągnęła limit długości i została ucięta. Napisz „kontynuuj”, aby dostać resztę.</translation>
    </message>
    <message>
        <location filename="../ui/pages/chat.py" line="436"/>
        <source>Sources</source>
        <translation>Źródła</translation>
    </message>
</context>
<context>
    <name>DashboardPage</name>
    <message>
        <location filename="../ui/pages/dashboard.py" line="23"/>
        <source>Your computer</source>
        <translation>Twój komputer</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="24"/>
        <source>Processor</source>
        <translation>Procesor</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="25"/>
        <source>Memory</source>
        <translation>Pamięć</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="25"/>
        <source>%1 GB (%2 GB free)</source>
        <translation>%1 GB (wolne: %2 GB)</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="26"/>
        <source>Memory bandwidth</source>
        <translation>Przepustowość pamięci</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="35"/>
        <source>Run on</source>
        <translation>Uruchom na</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="64"/>
        <source>Estimate</source>
        <translation>Szacunek</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="38"/>
        <source>Server</source>
        <translation>Serwer</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="39"/>
        <source>State</source>
        <translation>Stan</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="41"/>
        <source>Model</source>
        <translation>Model</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="42"/>
        <source>Device</source>
        <translation>Urządzenie</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="43"/>
        <source>Address</source>
        <translation>Adres</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="46"/>
        <source>Open chat</source>
        <translation>Otwórz czat</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="103"/>
        <source>Up to ~%1B parameters (about %2 GB in 4-bit). While answering, it will saturate the %3 and use up to %4 GB of memory.</source>
        <translation>Do ok. %1 mld parametrów (ok. %2 GB w 4 bitach). Podczas odpowiadania w pełni obciąży %3 i zajmie do %4 GB pamięci.</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="107"/>
        <source>GPU</source>
        <translation>GPU</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="107"/>
        <source>CPU</source>
        <translation>CPU</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="118"/>
        <source>Selected model: %1 of %2 GB</source>
        <translation>Wybrany model: %1 z %2 GB</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="132"/>
        <source>Running</source>
        <translation>Działa</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="132"/>
        <source>Starting…</source>
        <translation>Uruchamianie…</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="133"/>
        <source>Failed</source>
        <translation>Błąd</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="133"/>
        <source>Stopped</source>
        <translation>Zatrzymany</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="137"/>
        <source>no model selected</source>
        <translation>nie wybrano modelu</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="144"/>
        <source>Stop server</source>
        <translation>Zatrzymaj serwer</translation>
    </message>
    <message>
        <location filename="../ui/pages/dashboard.py" line="144"/>
        <source>Start server</source>
        <translation>Uruchom serwer</translation>
    </message>
</context>
<context>
    <name>MainWindow</name>
    <message>
        <location filename="../ui/main_window.py" line="30"/>
        <source>Dashboard</source>
        <translation>Pulpit</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="30"/>
        <source>Your computer and the server</source>
        <translation>Twój komputer i serwer</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="31"/>
        <source>Models</source>
        <translation>Modele</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="31"/>
        <source>Find and download models</source>
        <translation>Szukaj i pobieraj modele</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="32"/>
        <source>Chat</source>
        <translation>Czat</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="32"/>
        <source>Talk to the local model</source>
        <translation>Rozmowa z lokalnym modelem</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="33"/>
        <source>Settings</source>
        <translation>Ustawienia</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="33"/>
        <source>Language, web search, account</source>
        <translation>Język, wyszukiwanie, konto</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="50"/>
        <source>Server running</source>
        <translation>Serwer działa</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="50"/>
        <source>Server starting…</source>
        <translation>Serwer startuje…</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="51"/>
        <source>Server failed</source>
        <translation>Serwer: błąd</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="51"/>
        <source>Server stopped</source>
        <translation>Serwer zatrzymany</translation>
    </message>
    <message>
        <location filename="../ui/main_window.py" line="53"/>
        <source>port</source>
        <translation>port</translation>
    </message>
</context>
<context>
    <name>ModelsPage</name>
    <message>
        <location filename="../ui/pages/models.py" line="45"/>
        <source>Search Hugging Face (OpenVINO text models)…</source>
        <translation>Szukaj w Hugging Face (modele tekstowe OpenVINO)…</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="49"/>
        <source>Only OpenVINO/</source>
        <translation>Tylko OpenVINO/</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="50"/>
        <source>Hide unknown size</source>
        <translation>Ukryj nieznany rozmiar</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="60"/>
        <source>Downloads</source>
        <translation>Pobrania</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="60"/>
        <source>Likes</source>
        <translation>Polubienia</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="61"/>
        <source>Trending</source>
        <translation>Na topie</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="61"/>
        <source>Newest</source>
        <translation>Najnowsze</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="62"/>
        <source>Recently updated</source>
        <translation>Ostatnio zaktualizowane</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="63"/>
        <source>Parameters (largest first)</source>
        <translation>Parametry (od największych)</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="64"/>
        <source>Parameters (smallest first)</source>
        <translation>Parametry (od najmniejszych)</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="77"/>
        <source>Comfortable on this computer: up to about %1B parameters.</source>
        <translation>Komfortowo na tym komputerze: do ok. %1 mld parametrów.</translation>
    </message>
    <message>
        <location filename="../ui/__tests__/test_language.py" line="14"/>
        <location filename="../ui/pages/models.py" line="228"/>
        <source>Cancel</source>
        <translation>Anuluj</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="287"/>
        <source>Use</source>
        <translation>Użyj</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="289"/>
        <location filename="../ui/pages/models.py" line="292"/>
        <source>Verify / repair</source>
        <translation>Weryfikuj / napraw</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="290"/>
        <source>Delete</source>
        <translation>Usuń</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="119"/>
        <source>Error: </source>
        <translation>Błąd: </translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="54"/>
        <source>up to %1B</source>
        <translation>do %1B</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="55"/>
        <source>any size</source>
        <translation>dowolny rozmiar</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="122"/>
        <source>Searching…</source>
        <translation>Szukam…</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="151"/>
        <source>Comfortable</source>
        <translation>Komfortowo</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="151"/>
        <source>Tight</source>
        <translation>Na styk</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="152"/>
        <source>Too large</source>
        <translation>Za duży</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="160"/>
        <source>%1 of %2 models match the filters. Sizes and speeds are estimates.</source>
        <translation>Modele pasujące do filtrów: %1 z %2. Rozmiary i prędkości są szacunkowe.</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="183"/>
        <source>Installed</source>
        <translation>Zainstalowane</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="188"/>
        <source>Search results</source>
        <translation>Wyniki wyszukiwania</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="251"/>
        <source>More</source>
        <translation>Więcej</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="266"/>
        <source>%1 downloads</source>
        <translation>%1 pobrań</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="268"/>
        <source>Download</source>
        <translation>Pobierz</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="283"/>
        <source>Running</source>
        <translation>Działa</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="302"/>
        <location filename="../ui/pages/models.py" line="375"/>
        <location filename="../ui/pages/models.py" line="378"/>
        <source>Chata</source>
        <translation>Chata</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="303"/>
        <source>This model is probably too large for your computer. Download it anyway?</source>
        <translation>Ten model jest prawdopodobnie za duży dla Twojego komputera. Pobrać mimo to?</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="316"/>
        <source>Checking %1…</source>
        <translation>Sprawdzanie %1…</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="332"/>
        <source>Cancelling…</source>
        <translation>Anulowanie…</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="338"/>
        <source>Cancelled. The unfinished model stays listed as incomplete; delete it or download it again.</source>
        <translation>Anulowano. Niedokończony model pozostaje na liście jako niekompletny; usuń go albo pobierz ponownie.</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="349"/>
        <source>Verifying %1…</source>
        <translation>Weryfikacja %1…</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="349"/>
        <source>Downloading %1…</source>
        <translation>Pobieranie %1…</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="363"/>
        <source>%1 is ready and verified.</source>
        <translation>Model %1 jest gotowy i zweryfikowany.</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="274"/>
        <source>Ready</source>
        <translation>Gotowy</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="274"/>
        <source>Ready (selected)</source>
        <translation>Gotowy (wybrany)</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="375"/>
        <source>Stop the server before deleting the model it is using.</source>
        <translation>Zatrzymaj serwer, zanim usuniesz model, z którego korzysta.</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="379"/>
        <source>Delete %1 (%2 GB) from disk?</source>
        <translation>Usunąć %1 (%2 GB) z dysku?</translation>
    </message>
    <message>
        <location filename="../ui/pages/models.py" line="390"/>
        <source>%1 was deleted.</source>
        <translation>Usunięto %1.</translation>
    </message>
</context>
<context>
    <name>SettingsPage</name>
    <message>
        <location filename="../ui/pages/settings.py" line="68"/>
        <source>Show</source>
        <translation>Pokaż</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="72"/>
        <source>Optional. With a token, Hugging Face treats your downloads as authenticated: higher rate limits and access to gated models. It can help when anonymous downloads are throttled, but it cannot exceed your own connection speed. Create a token at huggingface.co/settings/tokens (read access is enough).</source>
        <translation>Opcjonalne. Z tokenem Hugging Face traktuje pobieranie jako uwierzytelnione: wyższe limity zapytań i dostęp do modeli z ograniczonym dostępem. Może pomóc, gdy anonimowe pobieranie jest dławione, ale nie przekroczy prędkości Twojego łącza. Token utworzysz na huggingface.co/settings/tokens (wystarczy dostęp tylko do odczytu).</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="76"/>
        <source>Save</source>
        <translation>Zapisz</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="25"/>
        <source>System default</source>
        <translation>Domyślny systemowy</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="30"/>
        <source>Restart now</source>
        <translation>Uruchom ponownie</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="33"/>
        <source>The new language applies after a restart.</source>
        <translation>Nowy język zadziała po ponownym uruchomieniu.</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="37"/>
        <source>Language</source>
        <translation>Język</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="49"/>
        <source>Optional. Wikipedia needs no key but covers encyclopedic knowledge only, not news or prices. LangSearch searches the whole web: create a free API key at langsearch.com (no card needed) and paste it here. LangSearch then appears in the chat&apos;s web search menu, next to the message box.</source>
        <translation>Opcjonalne. Wikipedia nie wymaga klucza, ale obejmuje tylko wiedzę encyklopedyczną, bez wiadomości i cen. LangSearch przeszukuje cały internet: darmowy klucz API utworzysz na langsearch.com (bez karty) i wkleisz go tutaj. LangSearch pojawi się wtedy w menu wyszukiwania w czacie, obok pola wiadomości.</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="79"/>
        <source>Remove</source>
        <translation>Usuń</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="88"/>
        <source>Hugging Face</source>
        <translation>Hugging Face</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="46"/>
        <source>LangSearch API key</source>
        <translation>Klucz API LangSearch</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="52"/>
        <source>Web search</source>
        <translation>Wyszukiwanie w internecie</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="127"/>
        <source>Token removed.</source>
        <translation>Token usunięty.</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="130"/>
        <source>Checking token…</source>
        <translation>Sprawdzam token…</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="139"/>
        <source>Saved. Signed in as %1.</source>
        <translation>Zapisano. Zalogowano jako %1.</translation>
    </message>
    <message>
        <location filename="../ui/pages/settings.py" line="143"/>
        <source>The token was not saved: %1</source>
        <translation>Token nie został zapisany: %1</translation>
    </message>
</context>
</TS>
