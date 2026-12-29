---
title: Ledenadministratie
subtitle: Introductiehandleiding — leden beheren, analyseren en exporteren
role: Members_CRUD
scope: Alle regio's (regio-all)
tenant: H-DCN
version: 1.0
date: december 2026
---

<!-- TOC -->

## In één oogopslag

| Onderwerp | Wat het voor jou betekent |
| --- | --- |
| **Rol** | `Members_CRUD` — leden bekijken, toevoegen, bewerken en verwijderen, de status laten wijzigen, lidmaatschapstypen beheren, analyseren en exporteren. |
| **Bereik** | **Alle regio's (regio-all)** — je ziet en beheert de leden van heel H-DCN. |
| **Nodig** | Een account in de tenant **H-DCN** met de rol `Members_CRUD` en bereik *Alle*. |
| **Niet in deze handleiding** | Rollen en bereik toewijzen (Tenant Admin) en de inrichting van velden, weergaven en analyse (Ledenconfiguratie). |
| **Online documentatie** | [Ledenadministratie](https://petergeers.github.io/myAdmin/docs/members/) is de volledige, actuele documentatie. Deze handleiding is een introductie. |

> **Kort gezegd:** je beheert de complete ledenlijst van H-DCN en gebruikt **Analyse → Draaitabellen** om tellingen, lijsten en exports te maken. Je bereik wordt aan de **serverkant** afgedwongen: je kunt binnen je bereik inzoomen, maar nooit leden buiten je bereik zien.

## 1. Aanmelden en navigeren

1. Open myAdmin en meld je aan met je H-DCN-account.
2. Kies de tenant **H-DCN** in de tenantkeuze.
3. In het menu vind je de ledensectie **Leden** met twee pagina's:

| Menu-item | Wat het is |
| --- | --- |
| **Overzicht** | Het **Leden Overzicht**: de ledentabel met zoeken, filters, kolommen en beheeracties. |
| **Analyse** | De analysepagina: overzicht, verdelingen en **draaitabellen**. Alleen-lezen rekenen en exporteren — je wijzigt hier geen leden. |

Je rol bevat de rechten `Members_Read`, `Members_CRUD` (schrijven) en `Members_Export` (exporteren). Zonder een Members-rol is de ledensectie niet zichtbaar; neem dan contact op met je Tenant Admin.

## 2. Jouw bereik: alle regio's

H-DCN heeft één bereikdimensie: **Regio**. Dit zijn de waarden die in de ledenadministratie voorkomen:

| Regio | Regio |
| --- | --- |
| Brabant/Zeeland | Groningen/Drenthe |
| Duitsland | Limburg |
| Friesland | Noord Holland |
| Geen | Oost |
| Utrecht | Zuid Holland |

- **Bereik *Alle* (regio-all)** betekent: geen regiobeperking. Je ziet alle leden, ook leden met regio *Geen* of een lege regio.
- Het bereik is **geen instelling op de pagina**: het systeem past het toe op elke leesactie, analyse, export en mail. Je kunt het niet zelf verbreden of verleggen.
- Bereik wijzigen doet je **Tenant Admin**: **Tenant Beheer → Gebruikers → (gebruiker) → Ledenbereik** (schakelaar **Alle**).
- Je kunt wél **inzoomen** met filters (bijvoorbeeld alleen regio *Noord Holland*), maar een filter kan je bereik nooit uitbreiden.

## 3. Het Leden Overzicht

Het Leden Overzicht toont de leden in een tabel. De kolom **Lidnummer** staat altijd vooraan en kan niet verborgen worden. De overige kolommen komen uit de veldconfiguratie van H-DCN (vaste velden, extra velden en berekende velden).

### De werkbalk

| Element | Werking |
| --- | --- |
| **Zoeken** | Eén zoekveld over **alle** velden van een lid — ook velden die niet als kolom zichtbaar zijn. |
| **Kolommen** | Kies zelf welke velden als kolom verschijnen. Je keuze wordt **per gebruiker** onthouden. |
| **Weergave** | Kant-en-klare kolommensets met een standaardsortering, als H-DCN die heeft ingericht. Een weergave bepaalt kolommen, nooit rijen. |
| **Exporteren** | Volledige CSV-dump van de ledentabel. Alleen zichtbaar voor **Tenant Admin** en **SysAdmin** — zie §8 voor het alternatief. |
| **Nieuw lid** | Voeg een nieuw lid toe. |

Boven de tabel staat een strip met vier live-tellers: **Totaal** (alle leden binnen je bereik), **Gefilterd** (de nu getoonde rijen), **Actief** (leden met status Actief) en **Regio's** (aantal verschillende regio's in de getoonde rijen).

Filteren doe je per kolom (typ in het filterveld in de kolomkop); klik op een kolomkop om te sorteren (oplopend/aflopend). Getallen en datums sorteren op waarde, niet alfabetisch. Zoekopdracht en kolomfilters gelden tegelijk.

> **Tip:** klik op een rij om het lid in een **alleen-lezen venster** te bekijken. Wijzigen doe je met **Bewerken**.

## 4. Leden beheren

### Een lid bekijken

1. Ga naar **Leden → Overzicht**.
2. Klik op de rij van het lid.
3. Het alleen-lezen venster toont de volledige gegevens. Sluit het venster om terug te keren.

### Een lid toevoegen

1. Klik rechtsboven op **Nieuw lid**.
2. Vul het formulier in. De velden en secties komen uit de **veldconfiguratie** van H-DCN (bijvoorbeeld *Persoonsgegevens*, *Adres*, *Lidmaatschap*, *Motor*, *Financieel*, *Administratief*).
3. Klik op **Opslaan**.

Het formulier is parameter-gestuurd: **voorwaardelijke velden** verschijnen pas bij een bepaalde keuze en **berekende velden** zijn alleen-lezen. Verplichte velden en de exacte veldenset bepaalt H-DCN in de ledenconfiguratie.

> **Lidnummer bij H-DCN:** geïmporteerde leden hebben een nummer als `M00001`. Contacten zonder lidnummer beginnen met `C_` (bijvoorbeeld `C_Jansen`). Bij handmatige invoer is het lidnummer een **vrije tekst** — neem het bestaande nummer over; het systeem keurt het niet op een patroon.

### Een lid bewerken

1. Open het lid en klik op **Bewerken**.
2. Pas de gewenste velden aan (dezelfde secties en velden als bij toevoegen).
3. Klik op **Opslaan** — de wijzigingen zijn direct zichtbaar in de tabel.

De keuzelijst **Lidmaatschapstype** toont alleen **actieve** typen. Berekende velden blijven alleen-lezen.

### Een lid verwijderen

1. Open het lid en kies **Verwijderen**.
2. Bevestig in het bevestigingsvenster.

> **Let op:** verwijderen kan **niet ongedaan** worden gemaakt. Controleer het lidnummer vóór je bevestigt. Wil je een lid alleen uit de actieve administratie halen, gebruik dan een **statusovergang** (bijvoorbeeld naar *Uitgeschreven*) in plaats van verwijderen.

## 5. Status, overgangen en lidmaatschapstypen

Een statuswijziging heet een **overgang**. Je ziet alleen de overgangen die vanuit de huidige status zijn toegestaan; de levenscyclus van H-DCN bepaalt de doelstatussen (zoals *Aangevraagd*, *In behandeling*, *Actief*, *Geschorst*, *Verlopen*, *Uitgeschreven* — precies zoals ingesteld).

| Taak | Stap voor stap |
| --- | --- |
| **Eén lid** | Open het lid → **Status wijzigen** → kies de doelstatus → bevestig. |
| **Meerdere leden (bulk)** | Vink de rijen aan in de tabel → kies de bulkactie **Status wijzigen** → kies de doelstatus → bevestig. |

> **Tip:** combineer bulkovergangen met filters. Filter bijvoorbeeld op status *Aangevraagd*, selecteer de leden en zet ze in één keer op *Actief*.

**Lidmaatschapstypen** (de catalogus) beheer je als `Members_CRUD`-beheerder. H-DCN gebruikt onder andere *Gewoon lid*, *Gezinslid*, *Donateur*, *Gezinsdonateur*, *Erelid*, *Sponsor* en *Overig*. Een type wordt nooit hard verwijderd: je **archiveert** het (op niet-actief), zodat bestaande leden en historie blijven kloppen en het type niet meer in de keuzelijst verschijnt. Erelid en Overig zijn rollen-gestuurd en alleen voor beheerders kiesbaar.

## 6. Analyse: overzicht en verdelingen

**Analyse** is een aparte, **alleen-lezen** pagina: je rekent en rapporteert over je leden, je wijzigt er niets. Je bereikt hem via **Analyse** onder Leden.

Op de pagina:

- een **filterbalk** (lidnummer, naam, e-mail, status, lidmaatschapstype en regio);
- een live **teller** van het aantal leden dat na filteren overblijft;
- een paneel met drie onderdelen, waartussen je wisselt met de knoppen bovenaan:

| Onderdeel | Waarvoor |
| --- | --- |
| **Overzicht** | Kerncijfers in één oogopslag: aantallen, gemiddelden en de verdeling per lidmaatschapstype. |
| **Verdelingen** | Viooldiagrammen van leeftijd en lidjaren, optioneel gegroepeerd. |
| **Draaitabellen** | Zelfgemaakte tellingen en lijsten die je uitvoert, bewaart en exporteert (zie §7). |

De pagina haalt **zelf** de leden op binnen jouw bereik en kan die set met de filterbalk alleen **inperken**, nooit verbreden. Alle drie de onderdelen werken op dezelfde gefilterde dataset: wijzig je een filter, dan bewegen cijfers en grafieken direct mee.

> **Bij een (zeer) grote ledenset** waarschuwt de pagina dat resultaten onvolledig kunnen zijn; boven de technische limiet meldt hij dat de set te groot is om te analyseren. Perk in dat geval eerst in met de filterbalk. Voor H-DCN (±1.200 leden) speelt dit normaal gesproken niet.

### Hoe de cijfers tot stand komen (onderliggende functies)

De analyse rekent op **berekende velden** die de ledenadministratie aan de **serverkant** afleidt uit de ledengegevens. Ze worden als tekst opgeslagen en in de app alleen-lezen getoond.

| Berekend veld | Berekening | Bijzonderheid |
| --- | --- | --- |
| **Leeftijd** (`age`) | Gehele jaren tussen geboortedatum en vandaag. | Geen of ongeldige geboortedatum → geen waarde (nooit 0). Een toekomstdatum levert geen leeftijd. |
| **Lidjaren** (`years_member`) | Eerder opgegeven lidjaren (`previous_years`) + verstreken jaren sinds de inschrijfdatum. | Is het lidmaatschap gesloten (*Verlopen*/*Uitgeschreven*), dan wordt gerekend tot de vertrekdatum, zodat de looptijd bevriest. |
| **Verjaardag** (`birthday`) | Dag en maand van de geboortedatum (`MM-DD`). | Jaartalonafhankelijk; gebruikt voor verjaardagslijsten. |
| **Geboortemaand** (`birth_month`) | Maand van de geboortedatum (`01`–`12`). | Nul-gevuld, zodat filteren eenduidig is. |
| **Weergavenaam** (`display_name`) | Voornaam + tussenvoegsel + achternaam. | Voor mails, lijsten en etiketten. |
| **Lidmaatschapsbijdrage** (`membership_fee`) | Uit de tariefcatalogus van H-DCN, op basis van het lidmaatschapstype. | Alleen als H-DCN die catalogus heeft ingericht. |

**Gemiddelden** worden berekend over de leden met een **geldige** waarde. Leden zonder geldige waarde tellen niet mee als nul, maar worden overgeslagen; de pagina meldt dan bijvoorbeeld *"3 van 120 rijen uitgesloten (ontbrekende of ongeldige waarde)"*. Ontbreekt een berekend veld bij H-DCN, dan verdwijnt dat ene cijfer netjes en blijft de rest staan.

> **Let op bij H-DCN:** bij de ledenimport is de **geboortedatum bewust niet meegekomen** (privacykeuze: alleen dag/maand waren nodig). Zolang dat veld leeg is, tonen **leeftijd** en op geboortedatum gebaseerde weergaven *"onvoldoende gegevens"*. **Lidjaren werken wel**, omdat de inschrijfdatum is gevuld. Vul je later geboortedata aan, dan verschijnen die cijfers vanzelf.

### Overzicht

Het onderdeel **Overzicht** toont kerncijfers over de gefilterde leden: **Aantal leden**, **Gemiddelde leeftijd**, **Gemiddeld aantal lidjaren**, **Actieve leden** en **Topregio's**, met daaronder de **verdeling per lidmaatschapstype** (aantal leden per type, aflopend gesorteerd).

### Verdelingen

Het onderdeel **Verdelingen** toont **viooldiagrammen**: één voor **leeftijd** en één voor **lidjaren**, met kerncijfers (minimum, mediaan, gemiddelde, maximum en spreiding).

- Met **Groeperen op** splits je elke grafiek in meerdere violen: **Regio**, **Lidmaatschapstype** of **Geslacht** — maar alleen als H-DCN dat veld daadwerkelijk heeft.
- Een grafiek heeft genoeg gegevenspunten nodig. Onder het minimum (5 geldige punten) toont de grafiek *"onvoldoende gegevens"* in plaats van een misleidend diagram. De drempel geldt voor het totaal, dus groeperen verbergt nooit een metriek die ongegroepeerd wél genoeg data had.

## 7. Draaitabellen (pivotweergaven)

Een **draaitabel** (in de software een **set** genoemd) is een opgeslagen definitie van een telling of een lijst. Er zijn twee soorten:

- **Telling** — groepeert leden en telt ze (of somt, middelt, neemt minimum/maximum per groep). Bijvoorbeeld *"aantal leden per lidmaatschapstype"*.
- **Lijst** — toont **één rij per lid** met een vaste set kolommen. Bijvoorbeeld *"leden per regio met naam, e-mail en lidnummer"*.

> **Belangrijk:** er zijn **geen vooraf ingebouwde weergaven**. Elke weergave is een set die je zelf bouwt en bewaart. En er wordt **niets automatisch** berekend: je kiest zelf wanneer een set draait.

### Een set uitvoeren

1. Ga naar **Analyse → Draaitabellen**.
2. Kies een set in de keuzelijst. Die lijst toont **jouw voorkeurslijst** (een persoonlijke shortlist).
3. Klik op **Uitvoeren**. Het resultaat verschijnt als tabel onder de knop.
4. Sorteer of filter in de resultaattabel als je een specifieke subset wilt zien.

Met de knop **Alle sets** open je de volledige bibliotheek (alle opgeslagen sets van H-DCN, op naam). Daar kun je een set **direct uitvoeren**, hem **toevoegen aan of verwijderen uit** je voorkeurslijst en de volgorde aanpassen.

Een set rekent altijd over **jouw gefilterde ledenset**: de filterbalk van de pagina beperkt de data, en de set voegt daar zijn **eigen vaste filters** aan toe. De set kan je bereik niet verbreden.

### Een eigen set bouwen

Boven het resultaat staan de acties **Nieuwe set**, **Opslaan als** en **Bijwerken**. In de set-bouwer vul je in:

| Onderdeel | Wat je opgeeft |
| --- | --- |
| **Naam** | Verplicht. De naam waaronder de set in de bibliotheek verschijnt. |
| **Groeperen op** | Nul of meer velden om op te groeperen. **Geen groepering = een lijst** (één rij per lid). |
| **Lijstkolommen** | Alleen bij een lijst: welke kolommen de lijst toont. |
| **Metingen** | Nul of meer berekeningen: `COUNT`, `SUM`, `AVG`, `MIN` of `MAX` over een veld (of `COUNT` van alle rijen). |
| **Filters** | Optionele **vaste filters** (veld, operator, waarde) die bij de set horen en bij elke uitvoering gelden. |

De set wordt opgeslagen in de ledenadministratie van H-DCN en is **gedeeld binnen de tenant**: iedereen met toegang ziet hem in de bibliotheek. De **live filterbalk** van de pagina wordt nooit in een set opgeslagen — een set bevat alleen zijn eigen definitie en vaste filters.

### Metingen: wat ze precies doen

| Functie | Rekent | Details |
| --- | --- | --- |
| `COUNT` | Aantal rijen | `COUNT` van **alle rijen** telt elke rij in de groep. `COUNT` van een **kolom** telt alleen rijen waarin die kolom een waarde heeft (lege waarden tellen niet mee, net als in SQL). |
| `SUM` | Som | Alleen **geldige getallen** tellen mee; lege of niet-numerieke waarden worden overgeslagen (nooit als 0). Zijn er geen geldige waarden, dan is de som `0`. |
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
- Een **leeg veld** bij een lid voldoet nooit aan een waardefilter — ook niet aan *bevat niet* of *komt niet overeen met*: de ontkenning geldt alleen voor een wél ingevulde waarde.
- Een **ongeldig patroon** bij een patroonfilter levert **geen treffers** op (en laat de pagina niet crashen).

### Opslaan, delen en verwijderen

- **Opslaan als** bewaart de gekozen set (of een bestaande set) onder een nieuwe naam.
- **Bijwerken** past een opgeslagen set aan; de set houdt zijn plek in de bibliotheek.
- Sets zijn **gedeeld binnen H-DCN**; iedereen met toegang ziet ze. Alleen jouw **voorkeurslijst** is persoonlijk.
- Een set **definitief verwijderen** kan alleen een **Tenant Admin**, of een gebruiker met **tenant-brede toegang (alle regio's) én `Members_CRUD`**. Heb je die knop niet, vraag het dan je Tenant Admin.

### Voorbeeldsets voor H-DCN

| Doel | Soort | Instellingen |
| --- | --- | --- |
| Leden per regio en type | Telling | Groeperen op **Regio** en **Lidmaatschapstype**; meting `COUNT` van alle rijen. |
| Adreslijst per regio | Lijst | Filter **Regio** *is gelijk aan* de gewenste regio; lijstkolommen naam, straat, postcode, plaats, land. |
| Jubilea (25 jaar of langer lid) | Lijst | Filter **Lidjaren** *groter dan of gelijk aan* `25`; sorteer op lidjaren. |
| Clubblad op papier per regio | Telling | Filter **Clubblad** *is gelijk aan* `ja`; groeperen op **Regio**; meting `COUNT`. |
| Nieuwe leden sinds een datum | Lijst | Filter **Inschrijfdatum** *groter dan of gelijk aan* `2026-01-01`; lijstkolommen lidnummer, naam, e-mail, regio. |
| Opzeggingen dit jaar | Lijst | Filter **Opzeg-/einddatum** *is niet leeg* (en eventueel op jaar); lijstkolommen lidnummer, naam, regio. |

> **Tip:** de filterbalk van de Analyse-pagina en de vaste filters van een set werken samen. Wil je dezelfde set voor verschillende regio's gebruiken, laat de regio dan uit de setdefinitie en kies de regio telkens in de filterbalk. Wil je een vaste, deelbare rapportage, zet de regio dan juist **in** de set.

## 8. Resultaten exporteren, mailen en etiketten

Onder een resultaat verschijnen — afhankelijk van je rechten en de inrichting van H-DCN — deze acties:

| Actie | Wat het doet |
| --- | --- |
| **Exporteren naar CSV** | Downloadt het resultaat als `member-analytics.csv`. Werkt voor tellingen én lijsten. |
| **Mailen** | Opent het mailvenster (alleen als H-DCN is vrijgegeven om te verzenden). |
| **Labels genereren** | Maakt een PDF met adresetiketten (alleen met een labelsjabloon). |
| **Bezorging** | Bewaart op een set wat er met het resultaat moet gebeuren (mailen naar leden of naar een vaste adreslijst). |
| **Nu versturen** | Verstuurt het resultaat van een set met een bezorging naar een **vaste adreslijst** direct. |
| **Inplannen** | Laat een bezorging automatisch terugkeren (maandelijks/wekelijks) — alleen voor een Tenant Admin of tenant-brede beheerder. |

**Wat exporteer je precies?** De rijen die je op dat moment in de resultaattabel **ziet**. Filter of sorteer je het resultaat, dan exporteer/mail je exact die subset. De kolomkoppen in het CSV-bestand zijn de labels uit de veldconfiguratie van H-DCN. Het interne technische lid-id en systeemtijdstempels worden niet geëxporteerd.

### Mailen: ontvangers, Cc en bijlagen

In het mailvenster kies je eerst **Verzenden aan**:

- **Elk lid apart (persoonlijk)** — één mail per geselecteerd lid, met de gegevens van dat lid ingevuld (standaard). Ontvangers zien elkaars adres niet.
- **Eén bericht naar adressen** — één mail naar de adressen die je bij **Externe ontvangers** typt (bijvoorbeeld een drukker of een bestuurslid dat het overzicht ter info krijgt).

Selecteer je in de resultaattabel specifieke leden (selectievakjes), dan mail je **alleen die leden**; selecteer je niets, dan mail je de hele (gefilterde) resultaatset.

**Cc (kopie).** In het veld **Cc** geef je adressen op die van elk bericht een kopie krijgen. Je kunt daar ook `{{scope_slug}}` gebruiken, bijvoorbeeld `secretaris.{{scope_slug}}@h-dcn.nl`: dan krijgt de **regiosecretaris van elk lid** de kopie van dát lid. Zo wordt `Noord Holland` → `noord-holland` en `Groningen/Drenthe` → `groningen-drenthe`. Een Cc mag nooit een ledenveld bevatten (privacy); alleen vaste adressen of `{{scope_slug}}`.

> **Let op:** Cc in een 1-op-1-verzending betekent één kopie **per lid**. Stuur je naar 60 leden met een vaste Cc `office@…`, dan ontvangt `office@…` 60 kopieën. Gebruik bij voorkeur `{{scope_slug}}`. Dubbele Cc-adressen (en een Cc die gelijk is aan de ontvanger) worden automatisch verwijderd; per bericht geldt de limiet van 50 ontvangers voor **Aan + Cc** samen.

**Bijlagen:** het **CSV-bestand** van het resultaat en, als H-DCN de adresvelden heeft gekoppeld, **PDF-adresetiketten**.

**Sjablonen:** een opgeslagen sjabloon vult onderwerp en tekst alvast in; je kunt het daarna nog aanpassen. Een sjabloon mag samenvoegvelden bevatten (bijvoorbeeld `{{first_name}}`), die per ontvanger worden ingevuld. Een sjabloon kan ook een vaste Cc en een logo uit de huisstijl bevatten.

### Adresetiketten (PDF)

Met **Labels genereren** maak je een PDF met adresetiketten. Dit vereist je exportrecht **en** minstens één opgeslagen **labelsjabloon**. Je kiest:

- een **labelsjabloon** (de regels en velden per etiket);
- een **labelformaat** (Avery L7160, L7163, L7162, L7161 of een groot custom-formaat);
- een **sorteervolgorde** (naam, postcode of regio), een **startpositie** (voor een half gebruikte sheet), **uitlijning**, **lettergrootte**, **rand** en of het **land** wordt getoond.

Etiketten met een onvolledig adres worden **overgeslagen** en geteld, zodat je weet hoeveel er niet zijn afgedrukt. Je kunt de PDF **downloaden** of direct **afdrukken**.

### Bezorging, inplannen en verzendstatus

Op een **opgeslagen set** kun je een **bezorging** instellen: de set onthoudt dan wat er met zijn resultaat moet gebeuren, zodat je niet elke keer alles opnieuw invult.

| Modus | Wat het doet |
| --- | --- |
| **Elk lid afzonderlijk e-mailen** | Mailt elk lid in het resultaat apart, met de samenvoegvelden van een gekozen **sjabloon** per lid ingevuld. De adressen komen uit de gegevens en worden niet opgeslagen. |
| **Naar een vaste adreslijst sturen** | Stuurt het resultaat als **bijlage** naar de adressen die je opgeeft (bijvoorbeeld een verwerkingsbureau). |

- **Bezorging opslaan / wissen** bewaart of verwijdert de instructie; de set rekent zelf niets anders.
- **Nu versturen** verstuurt het **huidige resultaat** van de set direct naar de vaste adreslijst. Het kan alleen bij een set die naar een vaste adreslijst stuurt en pas nadat je de set hebt **uitgevoerd**.
- **Inplannen** laat de set én de bezorging automatisch terugkeren: **maandelijks** (op de 1e) of **wekelijks** (elke maandag). Inplannen is voorbehouden aan een **Tenant Admin** of een gebruiker met **tenant-brede toegang (alle regio's) én `Members_CRUD`** — een regionaal beperkte beheerder kan geen ongezien deelrapport laten terugkeren.
- Verzendingen gebeuren **op de achtergrond**: je venster blijft niet hangen.

**Verzendstatus** (naast de ingang van **Alle sets**) toont wat er met elke verzending is gebeurd: **In wachtrij**, **Bezig met verzenden** of **Voltooid**, met per run het aantal ontvangers, hoeveel er zijn verzonden en hoeveel er zijn mislukt.

- Je ziet als gewone gebruiker **je eigen** verzendingen; een **Tenant Admin** ziet **alle** verzendingen van H-DCN.
- Bij een mislukte verzending zie je per adres de uitkomst (**Mislukt**, **Teruggestuurd** of **Klacht**) en de reden.
- *"Verzonden"* betekent: **geaccepteerd door de mailservice**, niet: bevestigd afgeleverd in de inbox. Een bericht kan later alsnog terugkomen (bounce) of als klacht worden gemarkeerd.
- Verzendrecords worden na verloop van tijd automatisch opgeruimd (standaard na 90 dagen); je kunt een record ook zelf verwijderen.

> **Exportknop in het Leden Overzicht:** die knop (volledige CSV-dump van de ledentabel) is alleen zichtbaar voor **Tenant Admin** en **SysAdmin**. Als `Members_CRUD`-beheerder zonder die rollen exporteer je via **Analyse → Draaitabellen → Exporteren naar CSV** — met als voordeel dat je precies de gefilterde of gegroepeerde subset exporteert die je nodig hebt.

## 9. Rechten en grenzen

| Actie | Kan ik dat? | Toelichting |
| --- | --- | --- |
| Leden bekijken, zoeken, filteren | ✅ | Binnen je bereik (alle regio's). |
| Lid toevoegen, bewerken, verwijderen | ✅ | Veldenset en verplichtingen volgens de H-DCN-configuratie. |
| Status wijzigen (één of bulk) | ✅ | Alleen toegestane overgangen. |
| Lidmaatschapstypen beheren | ✅ | Archiveren in plaats van verwijderen. |
| Analyse openen en draaien | ✅ | Alleen-lezen op de ledendata. |
| Sets maken, opslaan als, bijwerken | ✅ | Sets zijn gedeeld binnen H-DCN. |
| Een set definitief verwijderen | ⚠️ | Alleen Tenant Admin of tenant-brede toegang (alle regio's) én `Members_CRUD`. |
| Resultaat exporteren naar CSV | ✅ | `member-analytics.csv`, precies de zichtbare rijen. |
| Volledige ledentabel exporteren (knop in Overzicht) | ⚠️ | Alleen Tenant Admin / SysAdmin. |
| Mailen vanaf een resultaat | ✅ | Mits H-DCN is vrijgegeven om te verzenden. |
| Adresetiketten (PDF) | ✅ | Mits er een labelsjabloon bestaat. |
| Bezorging instellen / Nu versturen | ✅ | *Nu versturen* alleen bij een vaste adreslijst, ná uitvoeren. |
| Een bezorging inplannen | ⚠️ | Alleen Tenant Admin of tenant-brede toegang (alle regio's) én `Members_CRUD`. |
| Veldconfiguratie, weergaven of analyse-configuratie wijzigen | ❌ | Dat doet je Tenant Admin (Ledenconfiguratie). |

## 10. Problemen oplossen

| Probleem | Oorzaak | Oplossing |
| --- | --- | --- |
| **Nieuw lid** of **Bewerken** ontbreekt | Je rol mist schrijf recht | Vraag je Tenant Admin om `Members_CRUD`. |
| Gewenst lidmaatschapstype ontbreekt | Het type is gearchiveerd | Activeer het type (of vraag je Tenant Admin). |
| Gewenste status ontbreekt bij **Status wijzigen** | De overgang is niet toegestaan vanuit de huidige status | De levenscyclus van H-DCN bepaalt de toegestane overgangen; kies een geldige stap. |
| **Exporteren** ontbreekt in het Leden Overzicht | Die knop is alleen voor Tenant Admin / SysAdmin | Gebruik **Analyse → Draaitabellen → Exporteren naar CSV**. |
| Geen export-/mailknoppen onder een resultaat | Je mist `Members_Export`, of H-DCN is niet vrijgegeven om te mailen | Vraag exportrecht of laat de afzender verifiëren. |
| Geen **Labels genereren** | Geen labelsjabloon (of geen exportrecht) | Laat een labelsjabloon aanmaken (soort *Label*). |
| Een gemiddelde (leeftijd/lidjaren) ontbreekt | Het berekende veld is leeg of H-DCN heeft het niet | Bij H-DCN: geboortedatum is niet geïmporteerd. Lidjaren werken wel. |
| Een verdeling toont *"onvoldoende gegevens"* | Minder dan 5 geldige punten | Verruim de filterbalk; onder het minimum toont de grafiek geen diagram. |
| De keuzelijst toont weinig sets | De keuzelijst toont alleen **jouw voorkeurslijst** | Open **Alle sets** en voeg de gewenste set toe aan je lijst. |
| *"Gegevensset te groot"* | De ledenset overschrijdt de analyselimiet | Perk eerst in met de filterbalk. |
| Een lid staat niet in mijn export | Het valt buiten je filter of buiten je bereik | Controleer filterbalk en bereik (het laatste wijzigt je Tenant Admin). |
| Een mail is niet aangekomen | *Verzonden* betekent alleen: geaccepteerd door de mailservice | Open **Verzendstatus** en bekijk het mislukte adres en de reden. |

## Meer weten

De volledige, actuele documentatie staat online (mkdocs). Deze handleiding verwijst daar bewust naar in plaats van alles te herhalen:

- [Ledenadministratie — overzicht](https://petergeers.github.io/myAdmin/docs/members/)
- [Filteren & weergave](https://petergeers.github.io/myAdmin/docs/members/filters-and-views/)
- [Leden beheren](https://petergeers.github.io/myAdmin/docs/members/managing-members/)
- [Status & overgangen](https://petergeers.github.io/myAdmin/docs/members/transitions/)
- [Lidmaatschapstypen](https://petergeers.github.io/myAdmin/docs/members/membership-types/)
- [Analyse](https://petergeers.github.io/myAdmin/docs/members/analytics/)
- [Verzenden & bezorging](https://petergeers.github.io/myAdmin/docs/members/delivery/)
- [Mailstatus](https://petergeers.github.io/myAdmin/docs/members/mail-status/)
- [Gebruikersbeheer (rollen en bereik)](https://petergeers.github.io/myAdmin/docs/tenant-admin/user-management/)

> Deze handleiding is een **introductie** voor de rol `Members_CRUD` binnen tenant H-DCN. Bij twijfel over rechten, bereik of inrichting: vraag je **Tenant Admin**. Bij een storing: noteer tijdstip, scherm en lidnummer en meld het bij de beheerder.