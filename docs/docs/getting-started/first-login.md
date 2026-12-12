# Eerste login

> Inloggen bij myAdmin en je weg vinden in de applicatie.

## Overzicht

myAdmin gebruikt AWS Cognito voor authenticatie. Je ontvangt inloggegevens van je beheerder en kunt daarna direct aan de slag.

## Wat je nodig hebt

- Een moderne webbrowser (Chrome, Firefox, Edge of Safari)
- Je gebruikersnaam en wachtwoord (ontvangen van je beheerder)

## Stap voor stap

### 1. Open myAdmin

Ga naar de URL die je van je beheerder hebt ontvangen. Je ziet het inlogscherm.

![Inlogscherm](../assets/images/getting-started/login.png){ width="400" }

### 2. Log in

Vul je gebruikersnaam en wachtwoord in en klik op **Inloggen**.

!!! info
Bij je eerste login word je mogelijk gevraagd om je wachtwoord te wijzigen. Kies een sterk wachtwoord dat je kunt onthouden.

### 3. Navigatie

Na het inloggen zie je het hoofdmenu met de volgende onderdelen:

![Navigatiemenu](../assets/images/banking/nl-functions.png){ width="700" }

| Menu-item         | Wat het doet                                           |
| ----------------- | ------------------------------------------------------ |
| **Bankzaken**     | Bankafschriften importeren en transacties beheren      |
| **Facturen**      | Facturen uploaden en verwerken                         |
| **STR**           | Kortetermijnverhuur boekingen en omzet                 |
| **STR Prijzen**   | Prijsaanbevelingen voor verhuurobjecten                |
| **Rapportages**   | Dashboards, W&V en balansen                            |
| **Belastingen**   | BTW, IB en toeristenbelasting                          |
| **PDF Validatie** | Google Drive-links controleren                         |
| **Beheer**        | Instellingen en gebruikersbeheer _(alleen beheerders)_ |

## Automatisch uitloggen

myAdmin beveiligt je sessie op een gedeelde of onbeheerde computer. Je hoeft hiervoor niets in te stellen.

| Situatie | Wat er gebeurt |
| --- | --- |
| 60 minuten geen activiteit | Vijf minuten van tevoren verschijnt een melding met een aftellende klok. Kies **Ingelogd blijven** om door te werken; zonder actie word je automatisch uitgelogd. |
| Sessie ouder dan 24 uur | Je wordt uitgelogd, ook als je al die tijd actief bent geweest. Daarna log je opnieuw in. |
| Tabblad gesloten en later weer geopend | Was je langer dan 60 minuten weg, dan zie je meteen het inlogscherm — ook als het tabblad al die tijd dicht was. |
| Rit invoeren op de telefoon | Een half ingevulde rit blijft bewaard zolang je ingelogd bent (bijvoorbeeld na het herladen van de pagina). Bij uitloggen — zelf of automatisch — wordt het concept gewist, zodat er geen ritgegevens achterblijven. |

!!! info "Waarom automatisch uitloggen?"
    Een computer die niet op slot gaat, is de meest voorkomende manier waarop iemand anders met jouw rechten kan werken. Automatisch uitloggen beperkt dat.

### Overal uitloggen

Ben je je apparaat kwijt of vermoed je dat iemand anders is ingelogd?

1. Klik rechtsboven op je naam.
2. Kies **Logout**.
3. Kies **Overal uitloggen** in het venster dat verschijnt.

Alle sessies op al je apparaten worden beëindigd. Kies **Dit apparaat** als je alleen op dit apparaat wilt uitloggen.

!!! warning "Wat automatisch uitloggen niet doet"
    Uitloggen beëindigt je sessies, maar maakt een inlogtoken dat al is gestolen niet ongedaan. Vermoed je dat iemand je inloggegevens heeft? Kies **Overal uitloggen**, wijzig je wachtwoord en meld het bij je beheerder. De tijdregistratie die in je browser wordt bijgehouden, kan door iemand met toegang tot die browser worden aangepast: het is een hygiënemaatregel, geen beveiligingsgrens.

## Tips

- Gebruik de **zoekfunctie** in het menu om snel naar een module te navigeren
- Klik op het :material-help-circle: icoon rechtsboven op elke pagina voor contextuele hulp
- Na 60 minuten zonder activiteit word je automatisch uitgelogd — zie [Automatisch uitloggen](#automatisch-uitloggen)

## Volgende stap

Nu je bent ingelogd, stel je modules in: [Modules instellen](onboarding.md)

## Problemen oplossen

| Probleem               | Oorzaak             | Oplossing                                                         |
| ---------------------- | ------------------- | ----------------------------------------------------------------- |
| Kan niet inloggen      | Verkeerd wachtwoord | Gebruik "Wachtwoord vergeten" of neem contact op met je beheerder |
| Pagina laadt niet      | Netwerkprobleem     | Controleer je internetverbinding en ververs de pagina             |
| Geen modules zichtbaar | Onvoldoende rechten | Neem contact op met je beheerder voor de juiste rechten           |
| Onverwacht uitgelogd   | 60 minuten inactief, of de sessie is ouder dan 24 uur | Log opnieuw in. Een half ingevulde rit is bij het uitloggen gewist, dus vul die opnieuw in |
