# SmartWMS v1.0.1 – oprava spustenia na Render

Log: `ModuleNotFoundError: No module named 'psycopg'`.

Zmena v `requirements.txt`: doplnené `psycopg[binary]>=3.2,<4`.

Nahraj obsah ZIP priamo do koreňa existujúceho GitHub repozitára, Commit changes a Render > Manual Deploy > Deploy latest commit. Nemeniť DATABASE_URL ani databázu. Po nasadení skontroluj /health a prihlásenie.
