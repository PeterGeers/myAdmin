# `User-manuals/` — H-DCN ledenadministratie introductiehandleidingen

Twee korte **introductiehandleidingen** voor de ledenadministratie van tenant **H-DCN**, één per rol:

| Rol | Bereik | Handleiding |
| --- | --- | --- |
| `Members_CRUD` | **Alle regio's** (regio-all) | [`members-crud-handleiding.md`](members-crud-handleiding.md) |
| `Members_Export` (+ `Members_Read`) | **Eén regio** (regionaal bereik) | [`members-export-handleiding.md`](members-export-handleiding.md) |

De handleidingen zijn bedoeld als **korte introductie** voor ledenbeheerders en export-/analysegebruikers. De volledige, actuele documentatie staat online (mkdocs) en wordt in de handleidingen gelinkt — zie <https://petergeers.github.io/myAdmin/docs/members/>.

Extra aandacht in beide documenten: **Analyse → Draaitabellen** (sets), de **metingen** (`COUNT`/`SUM`/`AVG`/`MIN`/`MAX`), de **filteroperatoren**, en de **onderliggende berekende functies** (leeftijd, lidjaren, verjaardag/geboortemaand, weergavenaam, lidmaatschapsbijdrage) met de H-DCN-specifieke kanttekening dat geboortedata bewust niet zijn geïmporteerd.

## Bestanden

| Bestand | Wat het is |
| --- | --- |
| `members-crud-handleiding.md` | **Bron** (single source of truth) van de handleiding voor `Members_CRUD`. |
| `members-export-handleiding.md` | **Bron** van de handleiding voor `Members_Export`. |
| `members-crud-handleiding.html` | Gegenereerde, **self-contained** HTML (inline CSS + ingebed H-DCN-logo). |
| `members-export-handleiding.html` | Idem voor de exportrol. |
| `members-crud-handleiding.pdf` | Gegenereerde **PDF** (A4) — direct leesbaar in Google Drive en om af te drukken. |
| `members-export-handleiding.pdf` | Idem voor de exportrol. |
| `assets/h-dcn-logo.png` | Geoptimaliseerde kopie van het H-DCN-merklogo (uit de CloudFront-huisstijl). |
| `build-user-manuals.py` | Bouwt de HTML + PDF uit de Markdown-bronnen. |

> **Bewerk de HTML/PDF nooit met de hand.** Pas de `.md` aan en bouw opnieuw; de HTML en PDF zijn gegenereerd.

## In Google Drive zetten

Er zijn twee routes — beide werken goed:

**A. PDF (snel, direct leesbaar)**

1. Upload `members-crud-handleiding.pdf` en/of `members-export-handleiding.pdf` naar de gewenste Google Drive-map.
2. Google Drive toont de PDF direct in de preview; delen/afdrukken werkt zoals bij elk Drive-bestand.

**B. HTML → bewerkbaar Google Document (aanbevolen als je wilt kunnen aanvullen)**

1. Upload `members-crud-handleiding.html` (of de export-variant) naar Drive.
2. Rechtsklik het bestand → **Openen met** → **Google Documenten**.
3. Google Documenten maakt een nieuw document met de koppen, lijsten, tabellen en het logo. Sla het op als Google Document (de conversie is een kopie; het originele `.html` blijft staan).
4. Pas daarna desgewenst tekst aan — de `.md` blijft de technische bron voor het repository-document.

> Het logo zit als **base64 in de HTML** (geen externe link), zodat het document ook offline klopt en Drive het niet hoeft op te halen. De PDF gebruikt hetzelfde logo.

## Opnieuw bouwen

Vanuit de repo-root (de backend-venv bevat de `markdown`-package):

```bash
cd /home/peter/projects/myAdmin && \
  backend/.venv/bin/python scripts/onboarding/members/h-dcn/User-manuals/build-user-manuals.py
```

Opties:

- `--skip-pdf` — alleen HTML (geen Chromium nodig).
- `--only members-export` — bouw één handleiding (ook `--only Members_CRUD` werkt).

Het script valideert de output (logo ingebed, tabellen en koppen aanwezig, geen front matter in de body) en meldt de bestandsgroottes. De PDF wordt met **headless Chromium** gemaakt; is Chromium niet gevonden, dan wordt alleen de HTML gebouwd en blijft een bestaande PDF ongemoeid.

## Logo verversen

Alleen nodig als het H-DCN-merklogo wijzigt. Het bronbestand is hetzelfde logo dat de h-dcn-mailtemplates gebruiken:

```text
https://d3le4vf2nffsil.cloudfront.net/h-dcn/landing-pages/ast_01M6SJYH78GAW1H9CPANXMP1JD_h-dcn-logo.png
```

Het `build-user-manuals.py`-docstring bevat het exacte commando om het logo te downloaden, te verkleinen (240 px breed), te quantiseren en **zonder het ingebedde ICC-profiel** op te slaan (dat profiel is ~385 kB en zou de HTML onnodig groot maken).

## Verwante bestanden

- `../ONBOARDING.md` — het volledige, uitvoerbare h-dcn-onboardingprotocol en het beslissingenlog.
- `../members_config.json` — de enige bron voor H-DCN's `members.scope_dimensions` (de 10 regio's) en `members.field_overlay`.
- `../html_templates/` — de H-DCN-mailtemplates (zelfde logo/huisstijl).
- `../../README.md` — de conventie voor `scripts/onboarding/` (modules, tenants, secrets).