---
title: Ledenadministratie
subtitle: Introductiehandleiding — leden bekijken, analyseren en exporteren
role: Members_Export
scope: Eén regio (regionaal bereik)
tenant: H-DCN
version: 1.0
date: december 2026
---

<!-- TOC -->

## In één oogopslag

| Onderwerp | Wat het voor jou betekent |
| --- | --- |
| **Rol** | `Members_Export` — leden **bekijken**, **analyseren** en resultaten **exporteren** (CSV, mail, adresetiketten). |
| **Bereik** | **Eén regio.** Je ziet uitsluitend de leden van de regio die je Tenant Admin aan jou heeft toegewezen. |
| **Nodig** | Een account in de tenant **H-DCN** met de rollen **`Members_Read`** (lezen — opent de ledensectie) en **`Members_Export`** (exporteren), met een bereik van één regio. Je Tenant Admin wijst die twee rollen samen toe. |
| **Niet in deze handleiding** | Leden toevoegen, bewerken of verwijderen en statusovergangen — dat is voorbehouden aan `Members_CRUD`. |
| **Online documentatie** | [Ledenadministratie](https://petergeers.github.io/myAdmin/docs/members/) is de volledige, actuele documentatie. Deze handleiding is een introductie. |

> **Kort gezegd:** je werkt binnen **jouw regio** en gebruikt **Analyse → Draaitabellen** om tellingen en lijsten te maken en te exporteren. Je bereik wordt aan de **serverkant** afgedwongen: in het overzicht, in de analyse, in elke export en in elke mail. Je kunt binnen je regio inzoomen, maar nooit leden van een andere regio zien of exporteren.

## 1. Aanmelden en navigeren

1. Open myAdmin en meld je aan met je H-DCN-account.
2. Kies de tenant **H-DCN** in de tenantkeuze.
3. In het menu vind je de ledensectie **Leden** met twee pagina's:

| Menu-item | Wat het is |
| --- | --- |
| **Overzicht** | Het **Leden Overzicht**: de ledentabel (voor jou alleen-lezen). |
| **Analyse** | De analysepagina: overzicht, verdelingen en **draaitabellen**. Hiermee maak je je rapportages en exports. |

Je account heeft de rollen **`Members_Read`** (lezen) en **`Members_Export`** (exporteren). Beide zijn nodig: `Members_Export` levert het exportrecht, `Members_Read` opent de ledensectie. Zonder een Members-rol is de ledensectie niet zichtbaar; neem dan contact op met je Tenant Admin.

## 2. Jouw bereik: één regio

H-DCN heeft één bereikdimensie: **Regio**. Je bereik is **één waarde** uit deze lijst:

| Regio | Regio |
| --- | --- |
| Brabant/Zeeland | Groningen/Drenthe |
| Duitsland | Limburg |
| Friesland | Noord Holland |
| Geen | Oost |
| Utrecht | Zuid Holland |

Wat dat concreet betekent:

- Het **Leden Overzicht** toont alleen de leden van jouw regio; de teller **Totaal** is het aantal leden in jouw regio.
- **Analyse** haalt zelf alleen jouw regio op. De filterbalk kan die set **inperken** (bijvoorbeeld op status of lidmaatschapstype), nooit verbreden.
- **Exports, mails en etiketten** bevatten uitsluitend leden uit jouw regio — ook als je geen filter gebruikt.
- Je kunt je bereik **niet zelf wijzigen**. Een andere of ruimere regio nodig? Vraag je **Tenant Admin** (Tenant Beheer → Gebruikers → (gebruiker) → Ledenbereik).

> **Let op:** je regio is een **harde grens**, geen filter. Een lid dat (nog) geen regio heeft, valt buiten elk regionaal bereik en zie je dus niet. Zie je een lid niet dat je verwacht, vraag dan je Tenant Admin diens **Regio** te controleren.

## 3. Leden bekijken in het Leden Overzicht

Het Leden Overzicht is voor jou **alleen-lezen**: je bekijkt, zoekt en filtert, maar wijzigt niets.

| Element | Werking |
| --- | --- |
| **Zoeken** | Eén zoekveld over **alle** velden van een lid — ook velden die niet als kolom zichtbaar zijn. |
| **Kolommen** | Kies zelf welke velden als kolom verschijnen. Je keuze wordt **per gebruiker** onthouden. |
| **Weergave** | Kant-en-klare kolommensets met een standaardsortering, als H-DCN die heeft ingericht. |
| **Exporteren** | Volledige CSV-dump van de ledentabel — **niet** beschikbaar voor deze rol (zie §6). |

Boven de tabel staan vier live-tellers: **Totaal** (alle leden in jouw regio), **Gefilterd** (de nu getoonde rijen), **Actief** (leden met status Actief) en **Regio's** (aantal verschillende regio's in de getoonde rijen — voor jou dus maximaal 1).

- Klik op een rij om het lid in een **alleen-lezen venster** te bekijken.
- Filter per kolom (typ in het filterveld in de kolomkop) en sorteer door op een kolomkop te klikken. Zoekopdracht en filters gelden tegelijk.
- De kolom **Lidnummer** staat altijd vooraan. Geïmporteerde leden hebben een nummer als `M00001`; contacten zonder lidnummer beginnen met `C_` (bijvoorbeeld `C_Jansen`).

> **Waarom zie ik geen Nieuw lid / Bewerken / Verwijderen / Status wijzigen?** Die acties horen bij `Members_CRUD`. Met `Members_Export` beheer je geen leden; je rapporteert en exporteert. Klopt je rol niet, vraag dan je Tenant Admin.

## 4. Analyse: overzicht en verdelingen

**Analyse** is een aparte, **alleen-lezen** pagina. Je bereikt hem via **Analyse** onder Leden. Bovenaan staan een **filterbalk** (lidnummer, naam, e-mail, status, lidmaatschapstype en regio) en een live **teller** van het aantal leden dat na filteren overblijft.

Het paneel heeft drie onderdelen, waartussen je wisselt met de knoppen bovenaan:

| Onderdeel | Waarvoor |
| --- | --- |
| **Overzicht** | Kerncijfers: aantallen, gemiddelden en de verdeling per lidmaatschapstype. |
| **Verdelingen** | Viooldiagrammen van leeftijd en lidjaren, optioneel gegroepeerd. |
| **Draaitabellen** | Tellingen en lijsten die je uitvoert, bewaart en exporteert (zie §5). |

Alle drie werken op dezelfde dataset: **de leden van jouw regio**, verder ingeperkt door de filterbalk. Wijzig je een filter, dan bewegen cijfers en grafieken direct mee. De pagina kan je regio nooit verbreden.

> **Bij een (zeer) grote ledenset** waarschuwt de pagina dat resultaten onvolledig kunnen zijn; boven de technische limiet meldt hij dat de set te groot is om te analyseren. Perk in dat geval eerst in met de filterbalk. Voor één H-DCN-regio speelt dit normaal gesproken niet.

### Hoe de cijfers tot stand komen (onderliggende functies)

De analyse rekent op **berekende velden** die de ledenadministratie aan de **serverkant** afleidt uit de ledengegevens. Ze worden als tekst opgeslagen en in de app alleen-lezen getoond. Dit is belangrijk als je een cijfer in een rapport moet uitleggen.

| Berekend veld | Berekening | Bijzonderheid |
| --- | --- | --- |
| **Leeftijd** (`age`) | Gehele jaren tussen geboortedatum en vandaag. | Geen of ongeldige geboortedatum → geen waarde (nooit 0). |
| **Lidjaren** (`years_member`) | Eerder opgegeven lidjaren (`previous_years`) + verstreken jaren sinds de inschrijfdatum. | Is het lidmaatschap gesloten (*Verlopen*/*Uitgeschreven*), dan wordt gerekend tot de vertrekdatum, zodat de looptijd bevriest. |
| **Verjaardag** (`birthday`) | Dag en maand van de geboortedatum (`MM-DD`). | Jaartalonafhankelijk; voor verjaardagslijsten. |
| **Geboortemaand** (`birth_month`) | Maand van de geboortedatum (`01`–`12`). | Nul-gevuld, zodat filteren eenduidig is. |
| **Weergavenaam** (`display_name`) | Voornaam + tussenvoegsel + achternaam. | Voor mails, lijsten en etiketten. |
| **Lidmaatschapsbijdrage** (`membership_fee`) | Uit de tariefcatalogus van H-DCN, op basis van het lidmaatschapstype. | Alleen als H-DCN die catalogus heeft ingericht. |

**Gemiddelden** worden berekend over de leden met een **geldige** waarde. Leden zonder geldige waarde tellen niet mee als nul, maar worden overgeslagen; de pagina meldt dan bijvoorbeeld *"3 van 120 rijen uitgesloten (ontbrekende of ongeldige waarde)"*. Ontbreekt een berekend veld, dan verdwijnt dat ene cijfer netjes en blijft de rest staan.

> **Let op bij H-DCN:** bij de ledenimport is de **geboortedatum bewust niet meegekomen** (privacykeuze). Zolang dat veld leeg is, tonen **leeftijd** en op geboortedatum gebaseerde weergaven *"onvoldoende gegevens"*. **Lidjaren werken wel**, omdat de inschrijfdatum is gevuld.

### Overzicht

Kerncijfers over de gefilterde leden: **Aantal leden**, **Gemiddelde leeftijd**, **Gemiddeld aantal lidjaren**, **Actieve leden** en **Topregio's** (binnen jouw bereik dus één regio), met daaronder de **verdeling per lidmaatschapstype**.

### Verdelingen

Twee **viooldiagrammen**: één voor **leeftijd** en één voor **lidjaren**, met kerncijfers (minimum, mediaan, gemiddelde, maximum en spreiding).

- Met **Groeperen op** splits je een grafiek in meerdere violen: **Regio**, **Lidmaatschapstype** of **Geslacht** — alleen als H-DCN dat veld heeft. Binnen jouw bereik levert groeperen op regio één viool op.
- Onder de drempel van **5 geldige punten** toont de grafiek *"onvoldoende gegevens"* in plaats van een misleidend diagram.

## 5. Draaitabellen: uitvoeren en zelf bouwen

Een **draaitabel** (in de software een **set** genoemd) is een opgeslagen definitie van een **telling** of een **lijst**. Er zijn geen vooraf ingebouwde weergaven: elke weergave is een set die iemand heeft gebouwd en bewaard. En er wordt **niets automatisch** berekend — je kiest zelf wanneer een set draait.

### Een bestaande set uitvoeren

1. Ga naar **Analyse → Draaitabellen**.
2. Kies een set in de keuzelijst. Die toont **jouw voorkeurslijst** (persoonlijke shortlist).
3. Klik op **Uitvoeren**. Het resultaat verschijnt als tabel onder de knop.
4. Sorteer of filter in de resultaattabel om de subset te kiezen die je wilt exporteren.

Met **Alle sets** open je de volledige bibliotheek met alle opgeslagen sets van H-DCN. Daar kun je een set **direct uitvoeren**, hem **toevoegen aan of verwijderen uit** je voorkeurslijst en de volgorde aanpassen.

Een set rekent over **jouw regio**, verder ingeperkt door de filterbalk van de pagina, plus de **eigen vaste filters** van de set. De set kan je bereik nooit verbreden.

### Een eigen set bouwen

Je mag als `Members_Export` **je eigen sets maken en bijwerken**: boven het resultaat staan **Nieuwe set**, **Opslaan als** en **Bijwerken**.

| Onderdeel | Wat je opgeeft |
| --- | --- |
| **Naam** | Verplicht. De naam waaronder de set in de bibliotheek verschijnt. |
| **Groeperen op** | Nul of meer velden om op te groeperen. **Geen groepering = een lijst** (één rij per lid). |
| **Lijstkolommen** | Alleen bij een lijst: welke kolommen de lijst toont. |
| **Metingen** | Nul of meer berekeningen: `COUNT`, `SUM`, `AVG`, `MIN` of `MAX` over een veld (of `COUNT` van alle rijen). |
| **Filters** | Optionele **vaste filters** (veld, operator, waarde) die bij de set horen en bij elke uitvoering gelden. |

Sets zijn **gedeeld binnen H-DCN**: iedereen met toegang ziet ze in de bibliotheek. De **live filterbalk** van de pagina wordt nooit in een set opgeslagen — een set bevat alleen zijn eigen definitie en vaste filters.

> **Wat kan ik niet met sets?** Een set **definitief verwijderen** en een bezorging **inplannen** zijn voorbehouden aan een **Tenant Admin** of een gebruiker met **tenant-brede toegang én `Members_CRUD`**. Je kunt wel sets maken en bijwerken; vraag je Tenant Admin om een set op te ruimen.

### Metingen: wat ze precies doen

| Functie | Rekent | Details |
| --- | --- | --- |
| `COUNT` | Aantal rijen | `COUNT` van **alle rijen** telt elke rij in de groep. `COUNT` van een **kolom** telt alleen rijen waarin die kolom een waarde heeft (lege waarden tellen niet mee, net als in SQL). |
| `SUM` | Som | Alleen **geldige getallen** tellen mee; lege of niet-numerieke waarden worden overgeslagen. Zijn er geen geldige waarden, dan is de som `0`. |
| `AVG` | Gemiddelde | Alleen geldige getallen; geen geldige waarden → **leeg** (geen misleidende 0). |
| `MIN` / `MAX` | Minimum / maximum | Alleen geldige getallen; geen geldige waarden → **leeg**. |

### Filters: de operatoren

| Operator | Betekenis |
| --- | --- |
| **is gelijk aan** (`eq`) | Waarde is gelijk (hoofdletterongevoelig; spaties rond de waarde tellen niet). |
| **is niet gelijk aan** (`ne`) | Waarde is niet gelijk. |
| **groter dan** / **groter dan of gelijk aan** (`gt` / `gte`) | Getallen en datums vergelijken op waarde; tekst vergelijkt als tekst. |
| **kleiner dan** / **kleiner dan of gelijk aan** (`lt` / `lte`) | Idem, omgekeerd. |
| **bevat** / **bevat niet** (`contains` / `notContains`) | Tekst bevat (of bevat niet) het stukje tekst, hoofdletterongevoelig. |
| **komt overeen met patroon** / **komt niet overeen met patroon** (`regex` / `notRegex`) | Patroonherkenning (reguliere expressie), hoofdletterongevoelig. |
| **is leeg** / **is niet leeg** (`empty` / `notEmpty`) | Het veld heeft geen (ingevulde) waarde / heeft wél een waarde. |

Hoe filters werken:

- Alle actieve filters gelden **tegelijk** (EN).
- Een **lege waarde** bij een vergelijkingsoperator betekent: *filter uit* (hij perkt niets in).
- Een **leeg veld** bij een lid voldoet nooit aan een waardefilter — ook niet aan *bevat niet* of *komt niet overeen met*.
- Een **ongeldig patroon** bij een patroonfilter levert **geen treffers** op (en laat de pagina niet crashen).

### Voorbeeldsets voor een regio

| Doel | Soort | Instellingen |
| --- | --- | --- |
| Leden per lidmaatschapstype | Telling | Groeperen op **Lidmaatschapstype**; meting `COUNT` van alle rijen. |
| Adreslijst van mijn regio | Lijst | Geen vaste regiofilter nodig (je bereik is al één regio); lijstkolommen naam, straat, postcode, plaats, land. |
| Clubblad op papier | Lijst | Filter **Clubblad** *is gelijk aan* `ja`; lijstkolommen lidnummer, naam, straat, postcode, plaats. |
| Jubilea (25 jaar of langer lid) | Lijst | Filter **Lidjaren** *groter dan of gelijk aan* `25`; sorteer op lidjaren. |
| Nieuwe leden sinds een datum | Lijst | Filter **Inschrijfdatum** *groter dan of gelijk aan* `2026-01-01`; lijstkolommen lidnummer, naam, e-mail. |
| Opzeggingen dit jaar | Lijst | Filter **Opzeg-/einddatum** *is niet leeg*; lijstkolommen lidnummer, naam. |

> **Tip:** laat de regio weg uit je setdefinitie. Je bereik beperkt de set al tot jouw regio; zo blijft de set bruikbaar als je ooit een andere regio krijgt toegewezen.

## 6. Exporteren naar CSV

De exportknop in het **Leden Overzicht** is alleen voor Tenant Admin/SysAdmin. Als `Members_Export` exporteer je via **Analyse → Draaitabellen**. Dat is juist sterker: je exporteert een **telling** of een **gekozen lijst** in plaats van de ruwe ledentabel.

### Stap voor stap

1. Ga naar **Analyse → Draaitabellen**.
2. Kies een set en klik op **Uitvoeren** (of bouw eerst je eigen set — zie §5).
3. Verfijn indien nodig met de **filterbalk** boven de pagina en met de filters/sortering **in de resultaattabel**.
4. Klik onder het resultaat op **Exporteren naar CSV**.
5. Je browser downloadt `member-analytics.csv`.

### Wat staat er in het bestand?

- **Precies de rijen die je op dat moment ziet** in de resultaattabel. Filter of sorteer je het resultaat, dan exporteer je exact die subset.
- Eén kolom per veld van de set (bij een lijst: de gekozen lijstkolommen; bij een telling: de groepeerkolommen en de metingen).
- Kolomkoppen zijn de **labels** uit de veldconfiguratie van H-DCN.
- Het interne technische lid-id en systeemtijdstempels worden **niet** geëxporteerd.
- Alleen leden uit **jouw regio** — de server-side bereikbeperking geldt ook voor de export.

> **Tip — vaste rapportage:** bewaar de set (bijvoorbeeld *"Adreslijst Noord Holland"*) en voeg hem toe aan je voorkeurslijst. Dan is een maandelijkse export drie klikken: set kiezen → Uitvoeren → Exporteren naar CSV.

> **Tip — controleren:** vergelijk het aantal rijen in je CSV met de teller boven de resultaattabel. Wijkt het af, controleer dan of er in de resultaattabel nog een filter of sortering actief is.

## 7. Mailen, etiketten en verzendstatus

Onder een resultaat verschijnen — afhankelijk van de inrichting van H-DCN — deze acties:

| Actie | Wat het doet |
| --- | --- |
| **Mailen** | Opent het mailvenster (alleen als H-DCN is vrijgegeven om te verzenden). |
| **Labels genereren** | Maakt een PDF met adresetiketten (alleen met een labelsjabloon). |
| **Bezorging** | Bewaart op een set wat er met het resultaat moet gebeuren (mailen naar leden of naar een vaste adreslijst). |
| **Nu versturen** | Verstuurt het resultaat van een set met een bezorging naar een **vaste adreslijst** direct. |
| **Inplannen** | Laat een bezorging automatisch terugkeren — alleen voor een Tenant Admin of tenant-brede beheerder. |

### Mailen

In het mailvenster kies je eerst **Verzenden aan**:

- **Elk lid apart (persoonlijk)** — één mail per geselecteerd lid, met de gegevens van dat lid ingevuld. Ontvangers zien elkaars adres niet.
- **Eén bericht naar adressen** — één mail naar de adressen die je bij **Externe ontvangers** typt (bijvoorbeeld een drukker of een bestuurslid dat het overzicht ter info krijgt).

Selecteer je in de resultaattabel specifieke leden (selectievakjes), dan mail je **alleen die leden**; selecteer je niets, dan mail je de hele (gefilterde) resultaatset. Alleen leden uit **jouw regio** komen in aanmerking.

**Cc (kopie).** Je kunt in het veld **Cc** vaste adressen opgeven, of `{{scope_slug}}` gebruiken — bijvoorbeeld `secretaris.{{scope_slug}}@h-dcn.nl`. Dan krijgt de **regiosecretaris van elk lid** de kopie van dát lid; `Noord Holland` wordt `noord-holland` en `Groningen/Drenthe` wordt `groningen-drenthe`. Een Cc mag nooit een ledenveld bevatten (privacy).

> **Let op:** Cc in een 1-op-1-verzending betekent één kopie **per lid**. Stuur je naar 60 leden met een vaste Cc `office@…`, dan ontvangt `office@…` 60 kopieën. Per bericht geldt de limiet van 50 ontvangers voor **Aan + Cc** samen; dubbele Cc-adressen worden automatisch verwijderd.

**Bijlagen:** het **CSV-bestand** van het resultaat en, als H-DCN de adresvelden heeft gekoppeld, **PDF-adresetiketten**. Een **sjabloon** vult onderwerp en tekst alvast in (met samenvoegvelden per ontvanger); je kunt het daarna nog aanpassen.

### Adresetiketten (PDF)

**Labels genereren** vereist je exportrecht **en** minstens één opgeslagen **labelsjabloon**. Je kiest het sjabloon, het **labelformaat** (Avery L7160, L7163, L7162, L7161 of groot custom), een **sorteervolgorde** (naam, postcode of regio), een **startpositie** (voor een half gebruikte sheet), **uitlijning**, **lettergrootte**, **rand** en of het **land** wordt getoond. Etiketten met een onvolledig adres worden **overgeslagen** en geteld. Je kunt de PDF **downloaden** of **afdrukken**.

### Bezorging en verzendstatus

Op een **opgeslagen set** kun je een **bezorging** instellen: de set onthoudt wat er met zijn resultaat moet gebeuren.

- **Elk lid afzonderlijk e-mailen** — mailt elk lid apart met de samenvoegvelden van een gekozen sjabloon; adressen komen uit de gegevens en worden niet opgeslagen.
- **Naar een vaste adreslijst sturen** — stuurt het resultaat als bijlage naar de opgegeven adressen. **Nu versturen** kan alleen in deze modus, en pas nadat je de set hebt **uitgevoerd**.
- **Inplannen** (maandelijks op de 1e of wekelijks op maandag) is voorbehouden aan een **Tenant Admin** of een gebruiker met **tenant-brede toegang én `Members_CRUD`**. Je ziet de knop dan ook niet.

**Verzendstatus** (naast **Alle sets**) toont per verzending: **In wachtrij**, **Bezig met verzenden** of **Voltooid**, met het aantal ontvangers, verzonden en mislukt. Je ziet **je eigen** verzendingen; een Tenant Admin ziet alle verzendingen van H-DCN. Bij een mislukking zie je per adres de uitkomst (**Mislukt**, **Teruggestuurd** of **Klacht**) en de reden.

> *"Verzonden"* betekent: **geaccepteerd door de mailservice**, niet: bevestigd afgeleverd in de inbox. Een bericht kan later alsnog terugkomen (bounce) of als klacht worden gemarkeerd. Verzendrecords worden standaard na 90 dagen automatisch opgeruimd.

## 8. Rechten en grenzen

| Actie | Kan ik dat? | Toelichting |
| --- | --- | --- |
| Leden bekijken, zoeken, filteren | ✅ | Alleen binnen jouw regio. |
| Lid toevoegen, bewerken, verwijderen | ❌ | Voorbehouden aan `Members_CRUD`. |
| Status wijzigen (één of bulk) | ❌ | Voorbehouden aan `Members_CRUD`. |
| Lidmaatschapstypen beheren | ❌ | Voorbehouden aan `Members_CRUD`. |
| Analyse openen en draaien | ✅ | Alleen-lezen op de leden van jouw regio. |
| Sets maken, opslaan als, bijwerken | ✅ | Sets zijn gedeeld binnen H-DCN. |
| Een set definitief verwijderen | ❌ | Alleen Tenant Admin of tenant-brede toegang én `Members_CRUD`. |
| Resultaat exporteren naar CSV | ✅ | `member-analytics.csv`, precies de zichtbare rijen. |
| Volledige ledentabel exporteren (knop in Overzicht) | ❌ | Alleen Tenant Admin / SysAdmin. |
| Mailen vanaf een resultaat | ✅ | Mits H-DCN is vrijgegeven om te verzenden. |
| Adresetiketten (PDF) | ✅ | Mits er een labelsjabloon bestaat. |
| Bezorging instellen / Nu versturen | ✅ | *Nu versturen* alleen bij een vaste adreslijst, ná uitvoeren. |
| Een bezorging inplannen | ❌ | Alleen Tenant Admin of tenant-brede toegang én `Members_CRUD`. |
| Een ander of ruimer regiobereik | ❌ | Wijzigt je Tenant Admin (Ledenbereik). |
| Veldconfiguratie of analyse-configuratie wijzigen | ❌ | Dat doet je Tenant Admin (Ledenconfiguratie). |

## 9. Problemen oplossen

| Probleem | Oorzaak | Oplossing |
| --- | --- | --- |
| Ik zie de ledensectie **Leden** niet in het menu | Je mist `Members_Read` (of een Members-rol) | Vraag je Tenant Admin `Members_Read` + `Members_Export` toe te wijzen. |
| Ik zie maar één regio in het overzicht | Dat is je bereik | Dit is correct. Een andere regio nodig? Vraag je Tenant Admin. |
| Een verwacht lid ontbreekt | Het lid heeft een andere regio of geen regio | Laat je Tenant Admin de **Regio** van dat lid controleren. |
| **Nieuw lid** / **Bewerken** ontbreekt | Je rol is `Members_Export` (lezen + exporteren) | Vraag `Members_CRUD` als je leden moet beheren. |
| **Exporteren** ontbreekt in het Leden Overzicht | Die knop is alleen voor Tenant Admin / SysAdmin | Gebruik **Analyse → Draaitabellen → Exporteren naar CSV**. |
| Geen export-/mailknoppen onder een resultaat | Je mist `Members_Export`, of H-DCN is niet vrijgegeven om te mailen | Vraag exportrecht of laat de afzender verifiëren. |
| Geen **Labels genereren** | Geen labelsjabloon (of geen exportrecht) | Laat een labelsjabloon aanmaken (soort *Label*). |
| Een gemiddelde (leeftijd) ontbreekt | Geboortedatum is niet geïmporteerd bij H-DCN | Dit is correct; lidjaren werken wel. |
| Een verdeling toont *"onvoldoende gegevens"* | Minder dan 5 geldige punten | Verruim de filterbalk; onder het minimum toont de grafiek geen diagram. |
| CSV bevat minder rijen dan verwacht | Er staat nog een filter of sortering in de resultaattabel | Maak het resultaat leeg/ververs en exporteer opnieuw. |
| De keuzelijst toont weinig sets | De keuzelijst toont alleen **jouw voorkeurslijst** | Open **Alle sets** en voeg de gewenste set toe aan je lijst. |
| *"Gegevensset te groot"* | De ledenset overschrijdt de analyselimiet | Perk eerst in met de filterbalk. |
| Een mail is niet aangekomen | *Verzonden* betekent alleen: geaccepteerd door de mailservice | Open **Verzendstatus** en bekijk het mislukte adres en de reden. |
| Ik kan een set niet verwijderen of inplannen | Verwijderen/inplannen is voorbehouden aan beheerders | Vraag je Tenant Admin. |

## Meer weten

De volledige, actuele documentatie staat online (mkdocs). Deze handleiding verwijst daar bewust naar in plaats van alles te herhalen:

- [Ledenadministratie — overzicht](https://petergeers.github.io/myAdmin/docs/members/)
- [Filteren & weergave](https://petergeers.github.io/myAdmin/docs/members/filters-and-views/)
- [Analyse](https://petergeers.github.io/myAdmin/docs/members/analytics/)
- [Verzenden & bezorging](https://petergeers.github.io/myAdmin/docs/members/delivery/)
- [Mailstatus](https://petergeers.github.io/myAdmin/docs/members/mail-status/)
- [Gebruikersbeheer (rollen en bereik)](https://petergeers.github.io/myAdmin/docs/tenant-admin/user-management/)

> Deze handleiding is een **introductie** voor de rol `Members_Export` binnen tenant H-DCN. Je bereik (één regio) wordt door het systeem afgedwongen; wijzigingen daarin vraag je aan je **Tenant Admin**. Bij een storing: noteer tijdstip, scherm en lidnummer en meld het bij de beheerder.