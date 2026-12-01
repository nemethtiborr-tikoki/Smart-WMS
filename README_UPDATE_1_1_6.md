# SmartWMS 1.1.6 – Viditeľná úprava skladových pozícií

## Overenie nasadenia
Po nasadení v hornej lište bude **SmartWMS 1.1.6** a na stránke **Lokácie** sa zobrazí pruh **SmartWMS v1.1.6 · Editovanie pozícií aktívne**.

V tabuľke **Evidované pozície** má správca alebo manažér v stĺpci **Akcia** tlačidlo **✎ Upraviť pozíciu**, ktoré otvorí formulár na zmienku kódu, zóny, kapacity, blokovania a polohy na mape.

## Dôležité
Ak po deployi nevidíš označenie verzie 1.1.6, na Render sa **nenasadil kód z tohto balíka**. Skontroluj GitHub commit, vetvu (branch), Root Directory a službu na Render. Neopakuj náhodné opravy databázy.

## Inštalácia
1. Zálohuj databázu pred aktualizáciou.
2. Nahraj obsah ZIP *priamo do koreňa repozitára* (nie do nového podpriečinka). Na GitHube over súbory `templates/base.html`, `templates/locations.html`, `templates/edit_location.html` a `app.py`.
3. Vytvor commit. V Render over, že deploy používa **rovnaký commit SHA** a správnu vetvu.
4. Použi Deploy latest commit a po nasadení obnov stránku Ctrl+F5.

Zmena nemení databázovú schému ani históriu; editovacia route je už vo v1.1.5.
