# Proyecto 3 — Análisis del Mercado Inmobiliario en CDMX con Web Scraping

> **Documento de planificación** · versión 1.0 · 2026-06-14
> Estado: **plan aprobado, pendiente de ejecución**
> Fecha límite de entrega: **martes 16 de junio de 2026, 23:59:59**

---

## 1. Objetivo

Construir un pipeline completo de datos —extracción automatizada → limpieza →
análisis exploratorio → visualización → reporte de negocio— sobre el mercado de
**renta de inmuebles en la Ciudad de México, segmentado por alcaldía**.

Entregable final: un Jupyter Notebook ordenado y reproducible, los scrapers
ejecutables por el docente, el CSV crudo, el dataset limpio y 5 gráficas en PNG.

## 2. Alcance

- **Geografía:** exclusivamente la **Ciudad de México**, con la **alcaldía** como
  dimensión geográfica principal. Las 16 alcaldías:
  Álvaro Obregón, Azcapotzalco, Benito Juárez, Coyoacán, Cuajimalpa, Cuauhtémoc,
  Gustavo A. Madero, Iztacalco, Iztapalapa, Magdalena Contreras, Miguel Hidalgo,
  Milpa Alta, Tláhuac, Tlalpan, Venustiano Carranza, Xochimilco.
- **Columna `estado`** fija en "Ciudad de México"; **columna `alcaldia`** es la clave
  de los análisis y del Top-10.
- **Operación:** renta (no venta).

## 3. Portales seleccionados (4 de los 5 del PDF)

Se usan **4 buscadores**: 2 con BeautifulSoup (HTML estático) y 2 con Selenium
(carga dinámica), cumpliendo y superando el requisito de la rúbrica.

| Portal | Método | Filtrado por alcaldía CDMX | Dificultad | Riesgo |
|--------|--------|----------------------------|-----------|--------|
| **Propiedades.com** | BeautifulSoup + httpx HTTP/2 | Slug por zona (`/df/...`) + `?pagina=N` | Baja (probado en la libreta) | Bajo |
| **Vivanuncios** | BeautifulSoup | Filtro de ubicación CDMX + alcaldía (path/códigos de localidad) | Media | Medio (cambios de maqueta / redirects) |
| **MercadoLibre Inmuebles** | Selenium (paginación JS) | Path `.../renta/distrito-federal/<alcaldia>/` | Media | Bajo-medio |
| **Lamudi MX** | Selenium (carga dinámica/lazy) | Path `.../distrito-federal/<alcaldia>/for-rent/` | Media-alta | Medio |

### Por qué se excluye Inmuebles24
Aunque el PDF lo lista como "sin Cloudflare", en la práctica sirve protección
anti-bot agresiva (tipo DataDome) que rompe scrapers simples. Las técnicas de la
libreta no garantizan acceso a sitios con protección avanzada. Queda como
**reserva documentada** por si alguno de los 4 falla el día de entrega.

## 4. Esquema canónico de datos

Cada scraper normaliza su salida a este esquema común:

| Campo | Tipo | Notas |
|-------|------|-------|
| `precio` | float | MXN, sin símbolos ni comas |
| `tipo_inmueble` | str | departamento / casa / local |
| `alcaldia` | str | catálogo canónico (16 alcaldías) |
| `estado` | str | "Ciudad de México" |
| `m2` | float | metros cuadrados |
| `recamaras` | int | |
| `banos` | float | permite medios baños (1.5) |
| `estacionamientos` | int | |
| `url` | str | URL del anuncio (clave de dedupe intra-portal) |
| `fuente` | str | portal de origen |
| `precio_por_m2` | float | derivada en Etapa 2 |

## 5. Stack técnico

Python 3.11. Dependencias (`requirements.txt`):
`httpx[http2]`, `beautifulsoup4`, `selenium`, `webdriver-manager`,
`pandas`, `numpy`, `matplotlib`, `seaborn`.

### Toolkit anti-bloqueo (de la libreta `UserAgentCustomization.ipynb`)
- Pool de 5 User-Agents reales rotados aleatoriamente.
- Headers completos: `Sec-Fetch-*`, `Referer: https://www.google.com/`,
  `Accept-Language: es-MX,...`, `Upgrade-Insecure-Requests`.
  *(Se corrige el `Accept-Language` duplicado del ejemplo original.)*
- `time.sleep(random.uniform(2.5, 5.0))` entre requests.
- Selenium stealth: `--disable-blink-features=AutomationControlled`,
  `excludeSwitches=["enable-automation"]`, `useAutomationExtension=False`,
  ocultar `navigator.webdriver`, `--headless=new`, chromedriver vía
  `webdriver-manager`.

## 6. Estructura del repositorio

Ubicación: repo **`TecniEnes/Pruebas-1`**, rama
`claude/web-scraping-project-plan-bwm7fy`.

```
proyecto3_inmuebles/
├── PLAN.md                      # este documento
├── README.md                    # objetivo, portales + justificación, cómo correr
├── requirements.txt
├── src/
│   ├── config.py                # USER_AGENTS, headers, delays, ALCALDIAS[16], URLs base
│   ├── scraper_propiedades.py   # BeautifulSoup + httpx
│   ├── scraper_vivanuncios.py   # BeautifulSoup
│   ├── scraper_mercadolibre.py  # Selenium
│   ├── scraper_lamudi.py        # Selenium
│   ├── normaliza.py             # cada esquema → esquema canónico
│   └── utils.py                 # parseo precio/m²/recámaras/baños
├── data/
│   ├── raw/                     # *.csv crudo (salida Etapa 1)
│   └── clean/                   # dataset limpio (salida Etapa 2)
├── figures/                     # 5 PNG ≥150 dpi
└── notebook/
    └── proyecto3_reporte.ipynb  # entregable principal (Etapas 2-5 + narrativa)
```

## 7. Fases del proyecto

### Fase 0 — Andamiaje del repositorio
Crear estructura de carpetas, `requirements.txt`, `config.py` con el catálogo de
16 alcaldías y URLs base por portal, y el `README.md` inicial.

### Fase 1 — Web Scraping (rúbrica 2.5)
Los 4 scrapers iteran sobre las alcaldías de CDMX, aplican el toolkit anti-bloqueo
y `time.sleep()` entre páginas, extraen los 9 campos y vuelcan al esquema canónico
con `fuente` y `alcaldia`. Salida: `data/raw/*.csv`.
**Meta de volumen:** mínimo 200 registros; objetivo ~400–800 con 4 portales.

### Fase 2 — Limpieza con pandas (rúbrica 2.0)
- Eliminar duplicados (URL intra-portal) y **dedupe cross-source**
  (alcaldía + precio + m² + recámaras).
- Descartar registros sin precio y ubicaciones fuera de CDMX.
- Parsear/normalizar precio (quitar "MXN"/comas/"$" → float); igual m², recámaras, baños.
- Outliers de precio y m² con **IQR** (umbrales documentados).
- Estandarizar nombres de alcaldía (tildes, capitalización) al catálogo canónico.
- Derivar `precio_por_m2`. Exportar `data/clean/inmuebles_limpio.csv`.
- Cada decisión justificada en celda markdown (reproducibilidad).

### Fase 3 — Análisis exploratorio (rúbrica 2.0)
Responder con código, estadística descriptiva e **interpretación escrita**:
1. Distribución de precios de renta por tipo de inmueble.
2. Alcaldías con mayor precio por m².
3. Correlación entre m² y precio.
4. Variación del precio según número de recámaras.
Corte adicional por `fuente` para comentar cobertura/sesgo de cada portal.

### Fase 4 — Visualizaciones (rúbrica 2.5)
Evaluadas con los 4 principios de Tufte (maximizar data-ink, minimizar factor
mentira, minimizar chartjunk, escalas y etiquetado claros).

| # | Gráfico | Librería | Pts |
|---|---------|----------|-----|
| 1 | Histograma de distribución de precios | matplotlib | 0.4 |
| 2 | Boxplot de precio por tipo de inmueble | seaborn | 0.5 |
| 3 | Heatmap de correlaciones (precio, m², recámaras, baños) | seaborn | 0.5 |
| 4 | Barplot Top 10 alcaldías por precio/m² | seaborn | 0.5 |
| 5 | Scatter precio vs m² con regresión (`sns.regplot`/`lmplot`) | seaborn | 0.6 |

Todas: título, ejes etiquetados, leyenda si aplica, export `.png` a ≥150 dpi.

### Fase 5 — Reporte y presentación (rúbrica 1.0)
Notebook ordenado con celdas markdown explicando cada decisión. **Conclusiones de
negocio**: ¿en qué alcaldía conviene rentar?, ¿algún tipo de inmueble subvalorado?
README con instrucciones para que el docente ejecute los scrapers.

### Fase 6 — Verificación y entrega
Smoke-run de los 4 scrapers (pocas páginas), `Restart & Run All` del notebook,
verificar 5 PNG y conteo ≥200. Commits Conventional Commits en español; push a la
rama de trabajo. Sin Pull Request salvo solicitud explícita.

## 8. Rúbrica (10 puntos)

| Criterio | Puntaje |
|----------|---------|
| Scraper funcional + datos suficientes | 2.5 |
| Limpieza documentada y reproducible | 2.0 |
| EDA con interpretación correcta | 2.0 |
| 5 visualizaciones completas y limpias | 2.5 |
| Reporte y presentación | 1.0 |
| **Total** | **10.0** |

Evaluación doble: (1) fundamentos de visualización (principios de Tufte);
(2) proceso de scraping, data wrangling, resultados y conclusiones.

## 9. Riesgos y mitigaciones

| Riesgo | Mitigación |
|--------|-----------|
| Vivanuncios/Lamudi cambian de maqueta | Selectores aislados por scraper; guardar HTML crudo para reparsear sin re-scrapear |
| Un portal cae el día de entrega | Degradar a 3 portales documentándolo; Inmuebles24 como reserva |
| Volumen < 200 registros | Sumar más páginas/alcaldías o activar el portal reserva |
| Selenium sin GUI en el entorno | `--headless=new`; chromedriver vía webdriver-manager |
| Bloqueo anti-bot | Rotación de User-Agent, headers completos, delays aleatorios |

## 10. Decisiones confirmadas

- Alcance: **CDMX por alcaldía** (16 alcaldías).
- Portales: **Propiedades.com, Vivanuncios** (BeautifulSoup) + **MercadoLibre,
  Lamudi** (Selenium).
- Repositorio: `TecniEnes/Pruebas-1`, rama `claude/web-scraping-project-plan-bwm7fy`.
