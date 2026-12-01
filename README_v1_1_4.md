# SmartWMS v1.1.4 – Regály, poschodia a pozície

## Použitie
1. V sekcii Mapa vytvor objekt typu Regál alebo otvor existujúci regál cez **Otvoriť regál**.
2. Nastav počet poschodí a miest na poschodí. Poschodie 01 je najnižšie; miesto 01 je zľava pri pohľade spredu.
3. Použi **Automaticky vytvoriť pozície**, alebo priraď už evidované pozície osobitne (bez zmeny ich ID).
4. Pozície môžeš priamo z regálu otvárať, editovať, tlačiť QR a pozrieť zásoby.
5. Regál je 2D objekt na pôdoryse; náhľad spredu vyjadruje poschodia a miesta, nezaručuje presné fyzické rozmery ani váhovú únosnosť.

## Aktualizácia Render
- Pred zmenou zazálohuj PostgreSQL databázu a over možnosť obnovy.
- Nahraj všetky súbory ZIP do koreňa existujúceho repozitára SmartWMS a potvrď commit.
- Render spustí nové nasadenie. PostgreSQL musí zostať tá istá databáza.
- SQLAlchemy `create_all()` vytvorí nové tabuľky `rack_layouts` a `rack_slots`; existujúce tabuľky sa neprepisujú.
- Over GET `/map`, potom regál, jeho konfiguráciu, generovanie a editovanie jednej pozície.

## Kompatibilita
Existujúce pozície zostávajú na úrovni skladu, kým ich explicitne nepriradíš regálu. Takto sa nestratia pôvodné skladové pohyby ani ich trvalé identifikátory. Nemazané skladové pozície možno odpojiť od regálu; priradené regály nemožno odstrániť, kým majú väzby.

## Obmedzenia
V1.1.4 zatiaľ nemá automatické prideľovanie produktov po poschodiach, fyzické rozmerové a hmotnostné limity, ani trasovanie. Prevádzkový test na Render treba vykonať po nasadení.
