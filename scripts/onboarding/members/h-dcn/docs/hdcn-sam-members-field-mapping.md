# SAM Members – h-dcn Field Mapping Table

> Source: App domain code (`fixed_fields.py`, `calculated_fields.py`) and overlay config (`scripts/onboarding/members/h-dcn/members_config.json`).

## Overview

| Category | Count | Description |
|---|---|---|
| Fixed (base) fields | 18 | Platform-defined fields, shared by all tenants |
| Calculated (derived) fields | 9 | Read-only computed fields, never stored |
| Overlay (variable) fields | 14 | Tenant-defined "club detail" fields specific to h-dcn |
| **Total** | **41** | All resolved fields for h-dcn |

---

## 1. Fixed Fields – Personal (`personal.*`)

| # | Key | Dutch (`nl`) | English / GB (`en`) | Type | Req | Func. group | Notes |
|---|---|---|---|---|---|---|---|
| 1 | `personal.first_name` | Voornaam | First name | string | no | personal | Optional; 58 contact rows have no first name |
| 2 | `personal.last_name` | Achternaam | Last name | string | yes | personal | Identity anchor |
| 3 | `personal.name_infix` | Tussenvoegsel | Name infix | string | no | personal | |
| 4 | `personal.initials` | Initialen | Initials | string | no | personal | |
| 5 | `personal.birth_date` | Geboortedatum | Date of birth | date | no | personal | |
| 6 | `personal.gender` | Geslacht | Gender | enum | no | personal | h-dcn: M=Man/Male, V=Vrouw/Female, X=Anders/Other, N=Wil niet zeggen/Prefer not to say |
| 7 | `personal.email` | E-mail | Email | string | no | personal | ~66% of h-dcn members have no email |
| 8 | `personal.phone` | Telefoon | Phone | string | no | personal | |
| 9 | `personal.street` | Straat | Street | string | no | address | h-dcn override to address fg |
| 10 | `personal.postal_code` | Postcode | Postal code | string | no | address | h-dcn override to address fg |
| 11 | `personal.city` | Woonplaats | City | string | no | address | h-dcn override to address fg |
| 12 | `personal.country` | Land | Country | string | no | address | h-dcn override to address fg |

---

## 2. Fixed Fields – Membership (`membership.*`)

| # | Key | Dutch (`nl`) | English / GB (`en`) | Type | Req | Func. group | Notes |
|---|---|---|---|---|---|---|---|
| 13 | `membership.member_number` | Lidnummer | Member number | string | no | membership | Optional free string |
| 14 | `membership.status` | Status | Status | enum | yes | membership | h-dcn: application, pending, active, suspended, lapsed, left |
| 15 | `membership.membership_type` | Lidmaatschapstype | Membership type | reference | yes | membership | References Lidmaatschap Beheer catalog |
| 16 | `membership.membership_fee` | Lidmaatschapsbijdrage | Membership fee | reference | yes | membership | References Lidmaatschap Beheer catalog |
| 17 | `membership.joined_date` | Ingangsdatum | Joined date | date | yes | membership | |
| 18 | `membership.created_at` | Aangemaakt op | Created at | string | no | administrative | System timestamp |
| 19 | `membership.updated_at` | Bijgewerkt op | Updated at | string | no | administrative | System timestamp |


---

## 3. Calculated Fields (derived, read-only, never stored)

| # | Key | Dutch (`nl`) | English / GB (`en`) | Type | Func. group | Derived from |
|---|---|---|---|---|---|---|
| 19 | `personal.display_name` | Korte naam | Display name | string | personal | first_name + name_infix + last_name |
| 20 | `personal.age` | Leeftijd | Age | string | personal | birth_date |
| 21 | `personal.birthday` | Verjaardag | Birthday | string | personal | birth_date (MM-DD) |
| 22 | `personal.birth_day` | Geboortedag | Birth day | string | personal | birth_date (day-of-month) |
| 23 | `personal.birth_month` | Geboortemaand | Birth month | string | personal | birth_date (zero-padded) |
| 24 | `personal.birth_year` | Geboortejaar | Birth year | string | personal | birth_date (YYYY) |
| 25 | `personal.birth_quarter` | Geboortekwartaal | Birth quarter | string | personal | birth_date (1–4) |
| 26 | `membership.years_member` | Jaren lid | Years member | string | membership | joined_date + previous_years |
| 27 | `membership.application_year` | Aanmeldingsjaar | Application year | string | membership | created_at / joined_date |

---

## 4. Overlay (Variable) Fields – h-dcn specific (`overlay.*`)

| # | Key | Dutch (`nl`) | English / GB (`en`) | Type | Req | Func. group | Choices / Notes |
|---|---|---|---|---|---|---|---|
| 28 | `region` | Regio | Region | enum | no | membership | Scope dim: Brabant/Zeeland, Duitsland, Friesland, Geen, Groningen/Drenthe, Limburg, Noord Holland, Oost, Utrecht, Zuid Holland |
| 29 | `magazine_pref` | Clubblad | Magazine | enum | no | membership | Geen/None, Papier/Paper, Digitaal/Digital |
| 30 | `newsletter_pref` | Nieuwsbrief | Newsletter | enum | no | membership | ja/Yes, nee/No |
| 31 | `referral_source` | Wie/wat/waar | Referral source | string | no | membership | Free text |
| 32 | `motor_brand` | Motormerk | Motorcycle brand | enum | no | motor | harley_davidson/Harley-Davidson, indian/Indian, buell/Buell, eigenbouw/Custom-built |
| 33 | `motor_type` | Type | Model | string | no | motor | |
| 34 | `build_year` | Bouwjaar | Build year | string | no | motor | |
| 35 | `license_plate` | Kenteken | License plate | string | no | motor | |
| 36 | `iban` | IBAN | IBAN | string | no | financial | |
| 37 | `payment_method` | Betaalwijze | Payment method | string | no | financial | Free text (e.g. incasso) |
| 38 | `notes` | Notities | Notes | string | no | administrative | |
| 39 | `additional_info` | Aanvullende informatie | Additional info | string | no | administrative | Catch-all for imported free-text columns |
| 40 | `deregistration_date` | Afmelding | Deregistration date | date | no | membership | Status is independent (s5m dec. A) |
| 41 | `termination_date` | Beeindiging | Termination date | date | no | membership | Status is independent (s5m dec. A) |

---

## 5. Functional Groups (h-dcn display categories)

| Key | Dutch (`nl`) | English / GB (`en`) | Order |
|---|---|---|---|
| personal | Persoonlijk | Personal | 10 |
| address | Adres | Address | 20 |
| membership | Lidmaatschap | Membership | 30 |
| motor | Motor | Motorcycle | 40 |
| financial | Financieel | Financial | 50 |
| administrative | Administratief | Administrative | 60 |

---

## 6. CSV Mapping (key, nl, en, origin)

```
key,label_nl,label_en,origin
personal.first_name,Voornaam,First name,fixed
personal.last_name,Achternaam,Last name,fixed
personal.name_infix,Tussenvoegsel,Name infix,fixed
personal.initials,Initialen,Initials,fixed
personal.birth_date,Geboortedatum,Date of birth,fixed
personal.gender,Geslacht,Gender,fixed
personal.email,E-mail,Email,fixed
personal.phone,Telefoon,Phone,fixed
personal.street,Straat,Street,fixed
personal.postal_code,Postcode,Postal code,fixed
personal.city,Woonplaats,City,fixed
personal.country,Land,Country,fixed
membership.member_number,Lidnummer,Member number,fixed
membership.status,Status,Status,fixed
membership.membership_type,Lidmaatschapstype,Membership type,fixed
membership.joined_date,Ingangsdatum,Joined date,fixed
membership.created_at,Aangemaakt op,Created at,fixed
membership.updated_at,Bijgewerkt op,Updated at,fixed
personal.display_name,Korte naam,Display name,calculated
personal.age,Leeftijd,Age,calculated
personal.birthday,Verjaardag,Birthday,calculated
personal.birth_day,Geboortedag,Birth day,calculated
personal.birth_month,Geboortemaand,Birth month,calculated
personal.birth_year,Geboortejaar,Birth year,calculated
personal.birth_quarter,Geboortekwartaal,Birth quarter,calculated
membership.years_member,Jaren lid,Years member,calculated
membership.application_year,Aanmeldingsjaar,Application year,calculated
region,Regio,Region,variable
magazine_pref,Clubblad,Magazine,variable
newsletter_pref,Nieuwsbrief,Newsletter,variable
referral_source,Wie/wat/waar,Referral source,variable
motor_brand,Motormerk,Motorcycle brand,variable
motor_type,Type,Model,variable
build_year,Bouwjaar,Build year,variable
license_plate,Kenteken,License plate,variable
iban,IBAN,IBAN,variable
payment_method,Betaalwijze,Payment method,variable
notes,Notities,Notes,variable
additional_info,Aanvullende informatie,Additional info,variable
deregistration_date,Afmelding,Deregistration date,variable
termination_date,Beeindiging,Termination date,variable
```

---

## 7. DynamoDB Storage

| Property | Value |
|---|---|
| Table (prod) | `sam-members` |
| Table (test) | `test_sam-members` |
| Partition key | `tenant_id` = `h-dcn` |
| Sort key | `sk` = `config#fields#h-dcn` |
| Labels format | `label = {"nl": "...", "en": "..."}` |
| i18n resolve order | `label[active_locale] -> en -> nl -> key` (never blank) |

### AWS CLI query

```bash
cd /home/peter/projects/myAdmin && \
env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN \
  aws dynamodb get-item \
    --table-name sam-members \
    --key '{"tenant_id":{"S":"h-dcn"},"sk":{"S":"config#fields#h-dcn"}}' \
    --profile nonprofit-deploy --region eu-west-1 --output json
```
