# SmartWMS v1.1 – samostatný univerzálny WMS

**Stav:** prvá funkčná implementácia (MVP), nie produkčne certifikovaný systém. Projekt je kompletne oddelený od Filament Skladu. **Nikdy neprepisuj pôvodný repozitár Filament Sklad ani jeho databázu.**

## Funkčné moduly

- Prihlasovanie, založenie prvého správcu cez `SETUP_TOKEN`; roly `admin`, `manager`, `operator`, `viewer`.
- Skladové karty pre tovar/materiály/hotové výrobky; jednotky ks, g, kg, m, l, bal; minimum a preferovaná zóna.
- Viac skladov a lokácií, blokovanie pozícií; orientačná 2D mapa z číselných súradníc X/Y.
- Príjem, výdaj, presun a inventúrna korekcia; presná aritmetika Decimal na 3 desatinné miesta.
- Evidencia šarží, bilancia podľa produktu/lokácie/šarže, audit, CSV export.
- QR štítky produktov a pozícií, ručný a mobilný kamerový skener (len podporované prehliadače).
- Pravidlové odporúčanie zaskladnenia, skladové úlohy s potvrdením a automatickým skladovým pohybom.

## Lokálne spustenie (Windows 11)

Po rozbalení spusti `START_WINDOWS.bat`, alebo ručne:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:SECRET_KEY='vlastny-dlhy-nahodny-kluc'
$env:SETUP_TOKEN='vlastny-tajny-aktivacny-kod'
$env:DATABASE_URL='sqlite:///smartwms_dev.sqlite3'
python app.py
```

Otvor `http://localhost:8080/setup`, zadaj token a vytvor účet správcu. Lokálny SQLite režim slúži **iba na vývoj a testovanie**. Pre skutočný multiuser sklad použi PostgreSQL.

## Render – nový samostatný projekt

1. Vytvor **nový súkromný GitHub repozitár** napr. `smartwms`. Nahraj doň obsah tohto balíka priamo do koreňa (súbor `render.yaml` musí byť viditeľný v koreňovom priečinku).
2. V Render Dashboard vyber **New → Blueprint**, pripoj nový repozitár a skontroluj cenu služby a databázy pred potvrdením.
3. Blueprint vytvára **samostatnú webovú službu** `smartwms-app` a **samostatnú PostgreSQL databázu** `smartwms-db`; nepoužíva dáta z Filament Skladu. Používa Frankfurt a platené plány.
4. Nastav tajnú premennú `SETUP_TOKEN` (neukladať do GitHubu). `SECRET_KEY` sa generuje pri nasadení a `DATABASE_URL` sa preberá z PostgreSQL.
5. Po úspešnom nasadení otvor adresu pridelenú Renderom, následne `/setup`; zadaj `SETUP_TOKEN` a vytvor administrátora so silným heslom.
6. Pridaj sklad, pozície, prvé produkty; otestuj príjem → presun → výdaj → inventúru.
7. Zabezpeč samostatné **externé zálohy PostgreSQL**, retenciu a test obnovy. Táto implementácia **neobsahuje nakonfigurované automatické externé zálohovanie**; skontroluj možnosti databázového plánu Render a doplň externý backup workflow skôr než vložíš reálne dáta.

`DATABASE_URL` musí ukazovať výlučne na databázu nového SmartWMS. Bez nej sa aplikácia prepne na lokálny SQLite súbor, ktorý na Render nie je trvalý; **pred reálnou prevádzkou over pripojenie PostgreSQL**.

## Testy

```bash
pip install pytest
python -m pytest -q tests/test_services.py
python -m compileall -q .
```

Testy overujú príjem, presun, výdaj, odmietnutie záporných zásob, inventúru, blokovanú pozíciu a pravidlové zaskladňovanie. Testy boli spustené na izolovanej SQLite databáze; živé nasadenie PostgreSQL a web UI sa musia osobitne otestovať.

## Základný workflow

1. **Sklady a pozície:** vytvor sklad `HL` a pozície `A-01`, `B-01` s kapacitou (počet slotov SKU+šarža). V rámci jednej pozície môže byť veľa kusov jednej skladovej karty; počet kusov neznižuje kapacitu slotov.
2. **Karty:** vytvor SKU a vyber jeho vlastnú mernú jednotku. Zmena jednotky existujúcej karty nie je dovolená.
3. **Príjem:** na kartu a pozíciu zadaj počet a nepovinnú šaržu; systém vytvorí pohyb a zásobu.
4. **Presun:** vyber presnú šaržu a zdroj/cieľ; výdaj väčšieho množstva než dostupná zásoba systém odmietne.
5. **Inteligentné zaskladnenie:** výber produktu zobrazí odporúčané pozície podľa voľnej kapacity, rovnakého produktu a preferovanej zóny. Skóre nezohľadňuje objem, nosnosť ani skutočnú vzdialenosť.
6. **Mapa:** pozícia má súradnice 0–99; mapa obsahuje drag-and-drop editor. Kliknutie otvorí zásoby pozície.
7. **Úlohy:** vytvor plánovanú operáciu a po fyzickom vykonaní ju potvrď. **Samotné vytvorenie úlohy ešte nemení zásobu.**
8. **Inventúra:** zaúčtovanie skutočného množstva vytvorí opravný pohyb a nemenný inventúrny záznam.
9. **QR skener:** skenuje SKU alebo QR pozície (kód `LOC:id`), používa HTTPS a BarcodeDetector; ak nie je dostupný, použi ručný vstup alebo externý skener.

## Dôležité limity v1.0

- Mapa skladu je 2D pozičná schéma s presúvaním regálov a pozícií. Slotová kapacita nepredstavuje kilogramy/m³.
- Smart Putaway je deterministická heuristika; **zatiaľ nemá automatické skladové príkazy podľa trasy, ABC, kapacitných rozmerov alebo výber lokácie na základe rozmerov balenia**.
- Výrobné zákazky, multipicking, automatické nákupné objednávky, rezervácie, detailné schvaľovania, reporty výkonu, externé API a napojenia na ERP **sú plánované rozšírenia**, nie hotové súčasti v1.0.
- Databázové tabuľky sa pri prvom spustení vytvoria cez SQLAlchemy `create_all`; zmeny schémy v ďalších verziách sa musia realizovať verzovanými migráciami (Alembic) pred upgradem.
- Prihlasovanie poskytuje základné roly a CSRF ochranu formulárov, ale ešte **neobsahuje 2FA, reset hesla, centrálne obmedzovanie pokusov o prihlásenie ani plný bezpečnostný audit**. Tieto veci treba doplniť pred širším verejným nasadením.
- PostgreSQL zaisťuje databázové zámky; pri SQLite nemožno očakávať rovnakú súbežnosť a záruky.

## Návrh ďalších etáp

- **v1.1**: grafický editor mapy, uličky a geometriu regálov, skutočné rozmery a nosnosť.
- **v1.2**: slotting engine podľa rozmerov a kapacity; skladové úlohy na mobil s povinným skenom zdroja a cieľa.
- **v1.3**: riadené vychystávanie, rezervácie a multipicking.
- **v1.4**: výrobné zákazky, kusovníky, príjem hotových výrobkov.
- **v2.0**: inteligentná optimalizácia trás, ABC analýza, automatické nákupy, API/integrácie, pravidlové workflow a hlbšia analytika.

Aktualizácia v1.1: pozri `README_MAP_EDITOR.md`.


SmartWMS v1.1.5: úprava skladov, objektov mapy a poschodia/miesta existujúcich pozícií bez zmeny ich ID.
