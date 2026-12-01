# SmartWMS 1.1.1 – oprava HTTP 500 na stránke Mapa

## Príčina
V `templates/map.html` chýbal jeden `{% endif %}` pre vetvenie `{% if not warehouses %}`. Jinja preto vyhodila `TemplateSyntaxError` pri otvorení `/map`.

## Oprava
Doplnený chýbajúci uzatvárací tag. Syntakticky skontrolovaných 19 HTML šablón; render mapy otestovaný s prázdnym aj naplneným skladom.

## Nasadenie
Vytvor zálohu DB, nahraj obsah ZIP do koreňa repozitára SmartWMS, potvrď commit a v Render nasad novú verziu. Existujúca PostgreSQL databáza ostáva nezmenená. Alternatívne nahraď iba `templates/map.html`.
