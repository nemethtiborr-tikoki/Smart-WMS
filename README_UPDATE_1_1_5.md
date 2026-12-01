# SmartWMS 1.1.5 – editovanie skladov, regálov a pozícií

## Nové možnosti
- **Lokácie → Evidované sklady → Upraviť sklad**: kód a názov skladu.
- **Lokácie → Evidované pozície → Upraviť**: kód, zóna, kapacita, blokovanie a poloha; táto funkcia je zachovaná z v1.1.3.
- **Mapa skladu → Objekty mapy → Upraviť**: označenie, rozmery a poloha regálu či iného objektu.
- **Mapa skladu → Otvoriť regál → Premiestniť**: poschodie a miesto konkrétnej pozície. Kontroluje voľnosť miesta.

## Aktualizácia Render
1. Zálohovať PostgreSQL databázu a overiť dostupnosť obnovy.
2. Nahrať obsah ZIP do koreňa existujúceho SmartWMS GitHub repozitára.
3. Commit; Render nasadí nový commit.
4. Overiť úpravu skladu, pozície, regálu aj poschodia na testovacích údajoch.

**Bez zmeny databázovej schémy.** Pozície ani sklady sa nemažú a nemení sa ich ID. Zmeny zaznamenáva audit. Nesúvisí s projektom Filament Sklad.
