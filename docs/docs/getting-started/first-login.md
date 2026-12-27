# Eerste login

> Inloggen bij myAdmin en je weg vinden in de applicatie.

## Overzicht

myAdmin gebruikt AWS Cognito voor authenticatie. Je account wordt door je beheerder aangemaakt. Je meldt je aan met een **passkey** (vingerafdruk, gezicht of toestel-pincode) of met een **eenmalige code per e-mail** — er is geen wachtwoord meer.

## Wat je nodig hebt

- Een moderne webbrowser (Chrome, Firefox, Edge of Safari)
- Het e-mailadres waarmee je account is aangemaakt
- (Aanbevolen) een apparaat met passkey-ondersteuning: vingerafdruk, gezicht of toestel-pincode

## Stap voor stap

### 1. Open myAdmin

Ga naar de URL die je van je beheerder hebt ontvangen. Je ziet het inlogscherm met een **e-mailveld** en de knop **Aanmelden met Passkey**.

### 2. Aanmelden

Vul je **e-mailadres** in en kies hoe je aanmeldt.

**Met een passkey (aanbevolen)**

Klik op **Aanmelden met Passkey** en bevestig met je vingerafdruk, gezicht of toestel-pincode.

**Met een eenmalige code per e-mail**

Heb je (nog) geen passkey, of werk je op een ander apparaat? Kies de link **E-mail mij een code** onder de knop. Je ontvangt een eenmalige code in je e-mailbox; voer die in op het scherm **Voer uw code in**.

!!! info
Na een aanmelding met een code vraagt myAdmin: **Een passkey toevoegen aan dit apparaat?** Kies **Passkey aanmaken** — daarna meld je je voortaan aan met je vingerafdruk, gezicht of pincode. Later toevoegen kan ook via **Instellingen → Passkeys**.

**Openbaar of gedeeld apparaat**

Werk je op een computer die je deelt of die niet van jou is? Vink **Openbaar of gedeeld apparaat** aan. Het tabblad wordt dan automatisch uitgelogd zodra je het sluit.

**Aanmelden op een ander apparaat**

Heb je geen passkey op dit apparaat? Kies bij de melding **Een telefoon gebruiken** en bevestig de aanmelding met je telefoon.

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
    Uitloggen beëindigt je sessies, maar maakt een inlogtoken dat al is gestolen niet ongedaan. Vermoed je dat iemand anders toegang heeft? Kies **Overal uitloggen**, trek passkeys die je niet meer vertrouwt in via **Instellingen → Passkeys** en meld het bij je beheerder. De tijdregistratie die in je browser wordt bijgehouden, kan door iemand met toegang tot die browser worden aangepast: het is een hygiënemaatregel, geen beveiligingsgrens.

## Tips

- Gebruik de **zoekfunctie** in het menu om snel naar een module te navigeren
- Klik op het :material-help-circle: icoon rechtsboven op elke pagina voor contextuele hulp
- Geen passkey op dit apparaat? Kies **E-mail mij een code** op het inlogscherm en maak daarna een passkey aan
- Na 60 minuten zonder activiteit word je automatisch uitgelogd — zie [Automatisch uitloggen](#automatisch-uitloggen)

## Volgende stap

Nu je bent ingelogd, stel je modules in: [Modules instellen](onboarding.md)

## Problemen oplossen

| Probleem                      | Oorzaak                                             | Oplossing                                                                     |
| ----------------------------- | --------------------------------------------------- | ----------------------------------------------------------------------------- |
| Geen passkey op dit apparaat  | Nog geen passkey aangemaakt op dit apparaat          | Kies **E-mail mij een code**, meld je aan en kies daarna **Passkey aanmaken**  |
| Kan niet inloggen             | Code verlopen of verkeerd ingevoerd                  | Vraag een nieuwe code aan; controleer je e-mailadres (en je spamfolder)        |
| Aanmelden met passkey mislukt | Passkey hoort bij een ander account of is ingetrokken | Meld je aan met een e-mailcode en maak een nieuwe passkey aan op dit apparaat |
| Pagina laadt niet             | Netwerkprobleem                                     | Controleer je internetverbinding en ververs de pagina                          |
| Geen modules zichtbaar        | Onvoldoende rechten                                 | Neem contact op met je beheerder voor de juiste rechten                        |
| Onverwacht uitgelogd          | 60 minuten inactief, of de sessie is ouder dan 24 uur | Log opnieuw in. Een half ingevulde rit is bij het uitloggen gewist, dus vul die opnieuw in |
