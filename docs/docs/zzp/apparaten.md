# Apparaten koppelen

> Koppel je telefoon aan een voertuig, zodat je op de weg ritten kunt vastleggen zonder opnieuw in te loggen.

## Wat is koppelen?

Koppelen maakt van je telefoon een **gekoppeld apparaat**: het apparaat krijgt een eigen toegangssleutel
voor één voertuig. Die sleutel hoort bij jouw administratie en bij dat voertuig — niet bij een sessie in de
browser. Je doet dit één keer, op het apparaat zelf, terwijl je daar bent ingelogd.

## Zo koppel je dit apparaat

1. Log in op het apparaat dat je wilt koppelen (je telefoon).
2. Open **ZZP → Rittenregistratie**.
3. Kies rechtsboven **Dit apparaat koppelen**.
4. Geef het apparaat een herkenbare naam (bijvoorbeeld *Mijn telefoon*) en kies het voertuig.
5. Bevestig. Het apparaat staat daarna in de lijst **Gekoppelde apparaten**.

!!! info "Eén apparaat per voertuig"
    Een voertuig heeft één actief gekoppeld apparaat. Koppel je hetzelfde voertuig opnieuw (bijvoorbeeld
    op je nieuwe telefoon), dan wordt het vorige apparaat automatisch ingetrokken. Dat apparaat kan daarna
    niets meer vastleggen. De oude koppeling blijft zichtbaar in de lijst met de status *Ingetrokken*.

## Wat de koppeling wel en niet doet

| Wel | Niet |
| --- | --- |
| Eén toegangssleutel per voertuig, gekoppeld aan jouw administratie | Geen volledige inlog: de sleutel geeft geen toegang tot het systeem, je rechten of andere modules |
| Intrekken is direct: daarna werkt het apparaat niet meer | De sleutel kan niets lezen of wijzigen in je rittenadministratie |
| Je ziet per apparaat de naam, het voertuig, de koppeldatum en het laatste gebruik | De sleutel verloopt niet vanzelf binnen een werkdag |

!!! note "Nu ook loginvrij invoeren"
    Koppelen bepaalt welk apparaat bij welk voertuig hoort. Op een gekoppeld apparaat kun je nu ook
    **ritten vastleggen zonder in te loggen** — zie
    [Ritten vastleggen op een gekoppeld apparaat](telefoon-ritten.md). In de app zelf blijft de gewone
    [Snelle invoer](snelle-invoer.md) bestaan.

## Koppeling opheffen

- **Dit apparaat:** open **Rittenregistratie → Dit apparaat koppelen** en kies **Koppeling opheffen**.
  De sleutel wordt van dit apparaat verwijderd en de koppeling wordt ingetrokken.
- **Een ander apparaat:** open de lijst **Gekoppelde apparaten** en kies **Intrekken** bij dat apparaat.

## Telefoon kwijt of gestolen

1. Log in op een ander apparaat (bijvoorbeeld je laptop).
2. Open **ZZP → Rittenregistratie → Dit apparaat koppelen**.
3. Kies **Intrekken** bij het kwijte apparaat.

Het apparaat werkt vanaf dat moment niet meer. Je hoeft je aanmelding niet te wijzigen: de koppeling staat
los van je inloggegevens. Twijfel je of iemand toegang heeft tot je account? Kies **Overal uitloggen** en
trek passkeys die je niet meer vertrouwt in via **Instellingen → Passkeys**.

!!! warning "De sleutel staat op het apparaat"
    De toegangssleutel wordt in de browser van het apparaat bewaard. Wie het apparaat ontgrendeld in handen
    krijgt, kan de sleutel uitlezen. Intrekken is daarom de maatregel die telt — niet het wissen van de
    browsergegevens.