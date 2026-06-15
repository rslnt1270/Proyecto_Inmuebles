# Proyecto 3 — Mercado de Renta de Inmuebles en CDMX (Web Scraping)

Pipeline reproducible de **extracción → limpieza → análisis exploratorio →
visualización → reporte de negocio** sobre la renta de inmuebles en la Ciudad de
México, segmentado por **alcaldía** (16 alcaldías).

## Portales y método

Se scrapean **4 buscadores** (2 con BeautifulSoup sobre HTML estático y 2 con
Selenium sobre carga dinámica), cumpliendo el diseño de la rúbrica:

| Portal | Método | Notas |
|--------|--------|-------|
| **Lamudi MX** | BeautifulSoup + httpx (HTTP/2) | HTML estático; selectores `data-test`, paginación `?page=N` |
| **Nuroa MX** | BeautifulSoup + httpx (HTTP/2) | Agregador; microdata `itemprop`; se filtra ruido de otros estados |
| **MercadoLibre Inmuebles** | Selenium (stealth) | Datos en JSON embebido; paginación por offset `_Desde_` |
| **Vivanuncios** | Selenium (stealth) | Categoría renta `c1098`; alcaldía derivada de la ubicación |

### Portales excluidos (reserva documentada)
- **Propiedades.com**: sirve un *"Challenge Validation"* (protección anti-bot)
  que bloquea incluso a Selenium con stealth. Sustituido por **Nuroa**.
- **Inmuebles24**: responde 403 (protección tipo DataDome). No accesible con las
  técnicas del curso.

## Estructura

```
proyecto3_inmuebles/
├── PLAN.md                       # documento de planificación
├── README.md                     # este archivo
├── requirements.txt
├── src/
│   ├── config.py                 # User-Agents, headers, delays, ALCALDIAS[16], URLs
│   ├── utils.py                  # parseo de precio/m²/recámaras/baños + normaliza_alcaldia
│   ├── normaliza.py              # esquema canónico + volcado a CSV
│   ├── scraper_lamudi.py         # BeautifulSoup
│   ├── scraper_nuroa.py          # BeautifulSoup
│   ├── scraper_mercadolibre.py   # Selenium
│   └── scraper_vivanuncios.py    # Selenium
├── data/
│   ├── raw/                      # CSV crudo por portal (salida de los scrapers)
│   └── clean/                    # inmuebles_limpio.csv (salida de la limpieza)
├── figures/                      # 5 gráficas PNG (≥150 dpi)
└── notebook/
    └── proyecto3_reporte.ipynb   # entregable principal (limpieza + EDA + viz + narrativa)
```

## Cómo ejecutar

### 1. Instalar dependencias
```bash
pip install -r requirements.txt
```
Selenium descarga `chromedriver` automáticamente vía `webdriver-manager`; requiere
Google Chrome/Chromium instalado. Los scrapers de Selenium corren en
`--headless=new`, sin necesidad de interfaz gráfica.

### 2. Ejecutar los scrapers
Desde la carpeta `src/`. Cada scraper acepta `--smoke` (prueba rápida: 1 alcaldía,
pocas páginas) o se corre sin argumentos para el scrape completo de las 16
alcaldías, que escribe `../data/raw/<portal>.csv`.

```bash
cd src
python scraper_lamudi.py --smoke        # prueba rápida
python scraper_lamudi.py                # scrape completo
python scraper_nuroa.py
python scraper_mercadolibre.py          # ~15-20 min (Selenium)
python scraper_vivanuncios.py
```

### 3. Generar el reporte
Abrir `notebook/proyecto3_reporte.ipynb` y ejecutar **Kernel → Restart & Run All**.
El notebook lee `data/raw/*.csv`, produce `data/clean/inmuebles_limpio.csv`, las 5
gráficas en `figures/` y la narrativa con las conclusiones de negocio.

## Esquema canónico de datos

`precio` · `tipo_inmueble` · `alcaldia` · `estado` · `m2` · `recamaras` · `banos`
· `estacionamientos` · `url` · `fuente` (+ `precio_por_m2`, derivada en la limpieza).

## Notas anti-bloqueo
Pool de 5 User-Agents rotados, headers de navegador completos (`Sec-Fetch-*`,
`Referer`, `Accept-Language: es-MX`), pausas aleatorias de 2.5–5 s entre peticiones
y, en Selenium, ocultamiento de `navigator.webdriver` y desactivación de las
banderas de automatización.
