# Ledenconfiguratie

> De velden, groepen en scope-dimensies van je ledenadministratie instellen — en zien of je wijzigingen de applicatie hebben bereikt.

## Overzicht

Als Tenant Admin bepaal je in het tabblad **Leden → Veldconfiguratie** hoe leden worden vastgelegd: welke velden er bestaan, in welke functionele groepen ze staan, in welke volgorde ze verschijnen, welke labels ze dragen en welke **scope-dimensies** (bijvoorbeeld *regio*) je gebruikt om leden af te bakenen.

De velden zijn niet vast. Elke organisatie bouwt de eigen veldconfiguratie op uit de **platformbasis** (de vaste velden) plus de **eigen toevoegingen** van je tenant. Een veld dat je zelf toevoegt, kun je later ook weer verwijderen of verbergen; een basisveld kun je aanpassen maar niet weghalen.

!!! info
De configuratie die je hier opbouwt, bepaalt hoe het [aanmeldformulier](../members/application-form.md) eruitziet **en** welke kolommen je in de ledenoverzichten kunt kiezen. Zie [Filteren & weergave](../members/filters-and-views.md).

## Wat je nodig hebt

- De rol `Tenant_Admin`
- Een geselecteerde tenant/administratie

## Wat je hier beheert

| Onderdeel            | Wat je ermee doet                                                     |
| -------------------- | --------------------------------------------------------------------- |
| Functionele groepen  | De secties waarin velden op het formulier en in de overzichten staan  |
| Velden               | Nieuwe velden toevoegen, bestaande velden aanpassen of verbergen      |
| Veldattributen       | Type, verplicht, label per taal, keuzelijst, standaardwaarde          |
| Scope-dimensies      | De dimensies (bijvoorbeeld *regio*) waarop je toegang afbakent        |

!!! tip
Een **scope-dimensie** koppelt een veld aan toegang: je wijst per gebruiker waarden toe, en die gebruiker ziet alleen de leden binnen die waarden. Zonder toewijzing ziet een gebruiker geen leden.

## De projectiestatus

Boven de veldconfiguratie staat het blok **Projectiestatus**. Je wijzigingen worden niet alleen opgeslagen, ze worden ook doorgezet naar de applicatie die je leden toont. Het blok laat per gegevenstype zien of dat doorzetten is gelukt:

| Regel                    | Wat het toont                                                                     |
| ------------------------ | --------------------------------------------------------------------------------- |
| **Gebruikers rollen**    | De roltoewijzingen van je gebruikers (wie mag welke ledenadministratie beheren)    |
| **Gebruikers scope**     | De scope-toewijzingen per gebruiker en per dimensie (bijvoorbeeld *Regio*)         |

Per regel zie je één van drie statussen:

| Status                 | Betekenis                                                                                       |
| ---------------------- | ----------------------------------------------------------------------------------------------- |
| **Geleverd**           | Alles wat verwacht wordt, is aangekomen. Niets staat achter.                                      |
| **Achter**             | Een deel is nog niet aangekomen. Je ziet `aangekomen / verwacht` met het aantal ontbrekende, verouderde en verweesde toewijzingen. |
| **Nog niet geleverd**  | Er wordt iets verwacht, maar er is nog niets aangekomen.                                          |

Onder **Gebruikers scope** staat per dimensie hoeveel toewijzingen zijn aangekomen. Elke dimensie
verschijnt onder **de naam die je er zelf aan gaf** (bijvoorbeeld *Regio*), nooit onder zijn technische
naam. Heeft een dimensie geen eigen naam, dan toont hij in **leesbare vorm** (bijvoorbeeld *Region*
in plaats van `region`). Zo zie je meteen **welke** dimensie achterloopt in plaats van alleen een
totaal.

!!! info
Blijft de regel **geladen versie** bij een rij weg, dan is daar geen versie beschikbaar (bijvoorbeeld
omdat dat gegeven geen tijdstempel draagt). Dat is geen fout: de status *Geleverd* of *Achter* geldt
onveranderd.

!!! info
Blijft het blok helemaal weg, dan is de status op dat moment niet beschikbaar. Er wordt dan bewust **niets** beweerd: je ziet geen valse "geleverd" en geen valse "nog niet geleverd".

## Wat te doen bij een achterstand

1. **Wacht even.** Toewijzingen worden automatisch doorgezet zodra je ze opslaat; meestal is dat binnen enkele tellen.
2. **Herlaad de pagina** om de status opnieuw op te halen.
3. **Staat er nog steeds *Achter*?** Vraag je SysAdmin een **projectie-hersynchronisatie** voor je tenant uit te voeren. Dat zet alle toewijzingen opnieuw door.
4. **Blijft het terugkomen?** Meld het met de regel en het aantal dat je ziet; dan kan de oorzaak in de toewijzing zelf zitten.

!!! warning
Een **verweesde** toewijzing is een toewijzing die je hebt ingetrokken, maar die nog in de applicatie staat. Zolang die niet is opgeruimd, kan een gebruiker **nog toegang houden** tot leden die je hem niet meer gunt. Trek je een scope in, controleer dan of de status daarna *Geleverd* is.

## Zie ook

- [Ledenadministratie — overzicht](../members/index.md)
- [Aanmeldformulier instellen](../members/application-form-builder.md)
- [Filteren & weergave](../members/filters-and-views.md)
- [Verzenden & bezorging](../members/delivery.md)
- [Afzender verifiëren](sender-verification.md)