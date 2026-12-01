# SmartWMS 1.3.1 – Paletové rozmery a farebné štítky

## Čo je nové
- Editácia fyzických rozmerov pozície: šírka (štandardne 80 cm), hĺbka (štandardne 120 cm), maximálna povolená výška palety (cm).
- Inteligentné zaskladnenie: zadáva sa výška, šírka, hĺbka naloženej palety. Pozície s nevyhovujúcim rozmerom alebo bez stanovenej max. výšky sa neponúknu.
- Pri vytvorení úlohy sa rozmery palety zapíšu do `task_pallets`; pri dokončení sa fyzická kompatibilita overí opäť.
- Tlač etikety na pozíciu, Code128 s obsahom `LOC:<id>`; presne ten istý identifikátor už pozná mobilné vyhľadávanie. Farebné označenie podľa poschodia: 0 biela, 1 žltá, 2 červená, 3 zelená, 4 modrá, 5 ružová; vyššie poschodia neutrálna sivá.
- Tlač štítku na 100×60 mm cez prehliadač; pre farby zapni tlač pozadia.

## Aktualizácia Render
1. Zálohuj PostgreSQL databázu a over obnoviteľnosť.
2. Nahraj obsah ZIP do koreňa repozitára SmartWMS (nie do vnoreného priečinka).
3. Over commit a nastav Deploy latest commit na Render.
4. `Base.metadata.create_all()` automaticky založí iba dve nové tabuľky `location_dimensions`, `task_pallets`, bez alterácie existujúcich tabuliek.
5. Skontroluj hlavičku SmartWMS 1.3.1.
6. Pri starých pozíciách otvor Upraviť a zadaj maximálnu výšku. Kým nie je zadaná, pozícia sa pre paletové zaskladnenie NEODPORÚČA.
7. Otestuj zaskladnenie palety výšky 170 cm voči pozícii max. 150 cm (nesmie sa ponúknuť), potom voči max. 200 cm (môže sa ponúknuť).
8. V Lokácie klikni Čiarový štítok a skontroluj Code128, farbu a tlač.

## Dôležité prevádzkové pravidlá
- Doterajšia `capacity` je počet aktívnych SKU/LOT slotov, nie množstvo paliet či voľný objem.
- Fyzické rozmery sa kontrolujú v inteligentnom zaskladnení, pri manuálnom vytvorení príjmovej úlohy a pri dokončení príjmových úloh s evidovanými rozmermi. Priame manuálne pohyby cez stránku Operácie nemajú povinné zadanie výšky palety a neprechádzajú týmto fyzickým filtrom.
- Každá pozícia má jeden deklarovaný rozmer priestoru a nemusí predstavovať jednu paletu, ak jej slotová kapacita >1. Presná evidencia viacerých paliet a ich výšok je ďalšie rozšírenie.
- Existujúca zásoba ani staré úlohy sa spätne nemenia. Nie je garantované, že starý materiál na pozícii odpovedá novo zadaným rozmerom.
- Farba je daná hodnotou `rack_slots.level`; pozícia bez regálu je vo farebnej schéme poschodie 0.
- Regály majú úrovne 1..N a voliteľné prízemie 0. Pri hromadnom generovaní pozícií možno zaškrtnúť „Vytvoriť aj 0. poschodie“; úrovne 0 sa zobrazia v čelnom pohľade po vytvorení. Nepriradená pozícia sa na účely farebného štítku tiež označí 0. poschodím.
- Kód je Code128, **nie EAN-13**. Code128 umožňuje bezpečne kódovať stabilnú hodnotu `LOC:<id>`.
- PostgreSQL sa nepreinicializuje a pôvodné ID zostávajú.
