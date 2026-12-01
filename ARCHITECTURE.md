# Databázový model a technická architektúra

## Model (PostgreSQL / SQLAlchemy)

| Entita | Úloha |
|---|---|
| `users` | Identita, bezpečne hashované heslo, rola |
| `warehouses` | Logické sklady |
| `locations` | Skladové pozície: sklad, zóna, kapacita slotov, mapa X/Y, blokovanie |
| `products` | Katalóg SKUs, jednotka, kategória, min/max, preferovaná zóna |
| `stocks` | Fyzický stav produktu v pozícii a šarži; unikátne `(product_id, location_id, lot)` |
| `movements` | Neodstrániteľné záznamy príjmu/výdaja/presunu/korekcie |
| `tasks` | Vytvorená a uzatvorená skladová úloha; zaúčtovanie až pri potvrdení |
| `counts` | Inventúrne záznamy s rozdielom a voliteľným pohybom |
| `audit` | Záznamy o zmenách a používateľovi |

## Transakčná integrita

- Zdrojové/cieľové lokácie sa zamykajú v pevnom poradí `SELECT ... FOR UPDATE`, aby súbežné operácie s rôznymi skladovými kartami a novými riadkami nemohli prekročiť počet slotov.
- Zdrojová zásoba sa zamkne a kontroluje sa `qty - reserved >= requested`.
- Zápis pohybu, úprava zásoby a audit sa potvrdzujú spoločne v jednej databázovej transakcii.
- Všetky objemy sa počítajú pomocou `Numeric(14,3)` a Python `Decimal`, nie float.
- Rezervovaný stĺpec je pripravený na rozšírenie; workflow rezervácií ešte nie je implementované.

## Roly

- **admin**: celý systém, správa používateľov.
- **manager**: skladové operácie, editácia kariet, pozície, audit.
- **operator**: skladové operácie, vytváranie kariet, inventúry, úlohy.
- **viewer**: len prehľady, mapa, skenovanie a CSV export (bez zápisov).

## Ďalšie entity pripravené v návrhu, ale nie implementované

`warehouse_map_objects`, `warehouse_path_edges`, `location_dimensions`, `putaway_rules`, `pick_waves`, `reservations`, `suppliers`, `purchase_orders`, `customers`, `outbound_orders`, `bom`, `production_orders`, `replenishment_jobs`, `integration_events`.

Návrh nepredstiera, že tieto entity už existujú v databáze v1.0.
