# Ritten vastleggen op een gekoppeld apparaat

> Je telefoon is aan één voertuig gekoppeld: registreer ritten onderweg, zonder in te loggen.

## Overzicht

Op een **gekoppeld apparaat** opent hetzelfde invulscherm als de [Snelle Invoer](snelle-invoer.md), op het
adres van de app zelf: `/zzp/ritten/quick`. Je hoeft daar niet in te loggen: het apparaat gebruikt zijn
eigen toegangssleutel — zie [Apparaten koppelen](apparaten.md). Daardoor kun je ritten blijven vastleggen als je
sessie in de app is verlopen, precies wanneer je onderweg bent.

!!! info "Zelfde scherm, één invulformulier"
    Je vult precies hetzelfde formulier in als in de app: voertuig, van-adres, tellerstand, categorie,
    reisdoel, Klant en route presets. Het voertuig waaraan dit apparaat is gekoppeld staat alvast
    geselecteerd; rijd je een andere auto uit je administratie, dan kies je die in de lijst.

## Zo blijft het werken (kort samengevat)

*Bewaar dit bij de telefoon die je voor ritten gebruikt.*

**Wat je moet doen:** niets, zolang je hetzelfde toestel gebruikt en het **gekoppeld** blijft.

**De koppeling verloopt na 180 dagen.** Daarna vraagt het scherm om opnieuw te koppelen.

- Alleen **opnieuw koppelen** geeft een nieuwe 180 dagen. De app gebruiken verlengt de termijn **niet**.
- De einddatum staat in de app: Rittenregistratie → **Gekoppelde apparaten**.

**Opnieuw koppelen (± 2 minuten):**

1. Log op **dat toestel** in bij myAdmin.
2. Open **ZZP → Rittenregistratie**.
3. Kies **Dit apparaat koppelen**, kies hetzelfde voertuig en bevestig.
4. Ritten die nog wachtten (geen bereik) gaan daarna weg met **Nu verzenden**.

**Ander toestel?** Koppel hetzelfde voertuig op je nieuwe telefoon. Het oude toestel wordt automatisch
**ingetrokken** en kan daarna niets meer vastleggen — je hoeft het niet apart te verwijderen. Ritten die op
het oude toestel nog in de wachtrij stonden, worden **niet** verstuurd: verstuur ze vóór het wisselen, of vul
ze opnieuw in.

**Per administratie kun je maximaal 5 toestellen koppelen.**

**Toestel kwijt?** Trek de koppeling in vanaf een ander apparaat: Rittenregistratie → het toestel →
**Intrekken**. Wat al verstuurd is, blijft in je administratie staan.

## Openen op je telefoon

1. Open op de gekoppelde telefoon:

    ```
    https://[jouw-domein]/zzp/ritten/quick
    ```

2. Zet het adres op je beginscherm (iOS: **Zet op beginscherm** via het deel-icoon; Android:
   **Toevoegen aan startscherm** via het drie-puntjes menu), dan open je het als een app-icoon.
3. Het scherm controleert de koppeling. Is die in orde, dan zie je direct het invulformulier.

!!! warning "Niet (meer) gekoppeld?"
    Zie je *Dit apparaat is niet (meer) gekoppeld*, dan is de sleutel ingetrokken of verlopen. Koppel het
    apparaat opnieuw: log op **dit** apparaat in bij de app en kies in de rittenregistratie
    **Dit apparaat koppelen**. Daarna kun je hier weer verder.

## Een rit vastleggen

1. Het **voertuig** staat alvast goed: dat is de auto waaraan dit apparaat is gekoppeld. Rijd je die dag
   een andere auto, kies hem dan in de lijst.
2. Het **van-adres** en de **tellerstand** zijn waar mogelijk al ingevuld met de vorige rit.
3. Vul het **reisdoel** en het **naar-adres** in. Weet je het adres niet? De **GPS-knop** vult alleen het
   naar-veld in. Vul eventueel de **Klant** in.
4. Vul de **eindtellerstand** in (lees die af van je dashboard) en kies de **categorie**.
5. Bevestig. De rit staat direct in je rittenregistratie.

!!! tip "Klant en projecten"
    De **Klant**-notitie vul je ook hier in (die gaat mee met de rit). Een **project** koppelen doe je in
    de app.

## Geen bereik? De rit wacht op je toestel

Verstuurt de rit niet (geen bereik in een tunnel of parkeergarage), dan blijft hij **op dit apparaat**
bewaard en wordt hij automatisch verzonden zodra er weer verbinding is.

- Onder het formulier zie je hoeveel ritten nog wachten.
- Met **Nu verzenden** probeer je het meteen opnieuw.
- Je mag het scherm of de browser sluiten: de wachtrij blijft bewaard en gaat verder waar je gebleven was.

!!! warning "Nooit dubbel geboekt"
    Elke rit krijgt bij het vastleggen een eigen nummer. Wordt dezelfde rit twee keer verstuurd (bijvoorbeeld
    omdat je netwerk haperde), dan komt hij **één keer** in je administratie.

## Wat op dit scherm niet kan

| Kan wel | Kan niet |
| --- | --- |
| Ritten vastleggen, ook zonder bereik | Een project koppelen |
| Route-presets, categorie, reisdoel en Klant invullen | Ritten bekijken, wijzigen of verwijderen |
| Van/tellerstand voorvullen, GPS voor het naar-adres | Rapporten, export of facturen |

## Koppeling ingetrokken of verlopen

- Wachtende ritten worden **niet** verstuurd — ze blijven op het apparaat staan tot je opnieuw koppelt.
- Koppel opnieuw (zie hierboven) en verstuur daarna de wachtrij met **Nu verzenden**.
- Is het apparaat kwijt of niet meer van jou? Trek de koppeling in vanaf een ander apparaat
  (zie [Apparaten koppelen](apparaten.md)) en laat de wachtrij staan.

## Problemen oplossen

| Probleem | Oorzaak | Oplossing |
| --- | --- | --- |
| Scherm vraagt om opnieuw te koppelen | Koppeling ingetrokken of sleutel verlopen | Koppel opnieuw in de app, op dit apparaat |
| Rit blijft in de wachtrij | Geen (of tijdelijk geen) verbinding | Controleer je verbinding en tik **Nu verzenden** |
| GPS vult het verkeerde veld | GPS werkt alleen voor het naar-adres | Vul het van-adres met de tellerstand of typ het |
| Voertuig is niet wat je verwacht | Dit apparaat is aan een ander voertuig gekoppeld | Kies het juiste voertuig in de lijst boven in het scherm — opnieuw koppelen is niet nodig |

## Zie ook

- [Apparaten koppelen](apparaten.md) — koppelen, intrekken en wat een sleutel wel en niet mag
- [Snelle Invoer](snelle-invoer.md) — hetzelfde scherm, maar ingelogd in de app
- [Rittenregistratie](rittenregistratie.md) — ritten corrigeren en terugzoeken in de app
