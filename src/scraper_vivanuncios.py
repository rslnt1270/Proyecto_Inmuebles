"""Scraper de renta de inmuebles en CDMX vía Vivanuncios.com.mx.

Método: Selenium stealth (Cloudflare bloquea httpx plano).
URL base: https://www.vivanuncios.com.mx/s-renta-inmuebles/distrito-federal/v1c1098l1008p1
  - Categoría c1098 = renta-inmuebles (c1097 era venta; se confirma en el título de la página).
  - La paginación SPA hace POST a /rplis-api/postings, que también está protegida por Cloudflare
    (403 en headless). Por eso cada "página" se trata como UNA carga SSR independiente de la
    URL de CDMX con 30 tarjetas. En modo smoke (max_paginas=1-3) esto entrega >= 30 registros.
  - Alcaldía: NO se puede filtrar por alcaldía de forma fiable (las URLs de alcaldía específica
    también están bloqueadas por Cloudflare en headless). Se usa FALLBACK: se extrae el texto de
    ubicación y se mapea con `utils.normaliza_alcaldia`; se descartan los que devuelvan None.
"""
from __future__ import annotations

import argparse
import re
import sys
from typing import Optional

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from webdriver_manager.chrome import ChromeDriverManager
import random

from config import (
    SELENIUM_ARGS,
    USER_AGENTS,
    VIVANUNCIOS_BASE,
    polite_sleep,
)
from normaliza import a_canonico, guarda_csv
from utils import (
    clean_text,
    normaliza_alcaldia,
    parse_banos,
    parse_estacionamientos,
    parse_m2,
    parse_precio,
    parse_recamaras,
)

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

FUENTE = "vivanuncios"

# URL SSR de renta a nivel CDMX. El sufijo v1c1098l1008p1:
#   v1  = vista 1   (no cambia)
#   c1098 = categoría "renta inmuebles"  (c1097 = venta → descartado)
#   l1008 = localidad "Distrito Federal / CDMX"
#   p1  = página 1 (páginas superiores disparan Cloudflare en headless)
VIVANUNCIOS_RENTA_CDMX = (
    "https://www.vivanuncios.com.mx/s-renta-inmuebles/distrito-federal/v1c1098l1008p1"
)

# Tiempo de espera tras la navegación (la página es ~980 KB de HTML renderizado)
_WAIT_LOAD = 10  # segundos


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------


def _make_driver() -> webdriver.Chrome:
    """Crea un Chrome headless con stealth anti-bot."""
    o = Options()
    for a in SELENIUM_ARGS:
        o.add_argument(a)
    o.add_experimental_option("excludeSwitches", ["enable-automation"])
    o.add_experimental_option("useAutomationExtension", False)
    o.add_argument("user-agent=" + random.choice(USER_AGENTS))
    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()), options=o
    )
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"},
    )
    return driver


# ---------------------------------------------------------------------------
# Parseo de precio (acepta "MN 23,500" y "USD 6,500")
# ---------------------------------------------------------------------------

_RE_PRECIO_MN = re.compile(r"MN\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
_RE_PRECIO_USD = re.compile(r"USD\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
_RE_PRECIO_DESDE = re.compile(
    r"(?:desde|from)\s*MN\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE
)


def _parse_precio_viva(texto: str | None) -> float | None:
    """Extrae el precio de los formatos de Vivanuncios ('MN 23,500', etc.)."""
    if not texto:
        return None
    # Precio "desde" en desarrollos → usa el valor mínimo
    m = _RE_PRECIO_DESDE.search(texto)
    if m:
        return parse_precio(m.group(1))
    m = _RE_PRECIO_MN.search(texto)
    if m:
        return parse_precio(m.group(1))
    # Precio en dólares: descartamos (no comparables en MXN)
    if _RE_PRECIO_USD.search(texto):
        return None
    # Fallback genérico
    return parse_precio(texto)


# ---------------------------------------------------------------------------
# Inferencia de tipo_inmueble desde la URL del anuncio
# ---------------------------------------------------------------------------

_TIPO_SLUG = {
    "departamento": "departamento",
    "casa": "casa",
    "oficina": "oficina",
    "local-comercial": "local comercial",
    "bodega": "bodega",
    "terreno": "terreno",
    "desarrollo": "desarrollo",
}


def _tipo_desde_url(url: str | None) -> str:
    """Infiere tipo_inmueble desde el slug de la URL del anuncio."""
    if not url:
        return "departamento"
    url_lower = url.lower()
    for slug, tipo in _TIPO_SLUG.items():
        if slug in url_lower:
            return tipo
    return "departamento"


# ---------------------------------------------------------------------------
# Extracción de features ("115 m² lote\n2 rec.\n2 baños\n2 estac.")
# ---------------------------------------------------------------------------

_RE_M2 = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:a\s*\d+)?\s*m[²2]", re.IGNORECASE)
_RE_REC = re.compile(r"(\d+)(?:\s*a\s*\d+)?\s*rec\.", re.IGNORECASE)
_RE_BANOS = re.compile(r"(\d+(?:[.,]\d+)?)\s*ba[ñn]", re.IGNORECASE)
_RE_ESTAC = re.compile(r"(\d+)\s*estac\.", re.IGNORECASE)


def _parse_features(feat_text: str | None) -> dict:
    """Extrae m2, recamaras, banos, estacionamientos del texto de features."""
    if not feat_text:
        return {}
    result: dict = {}
    m = _RE_M2.search(feat_text)
    if m:
        result["m2"] = parse_m2(m.group(1))
    m = _RE_REC.search(feat_text)
    if m:
        result["recamaras"] = parse_recamaras(m.group(1))
    m = _RE_BANOS.search(feat_text)
    if m:
        result["banos"] = parse_banos(m.group(1))
    m = _RE_ESTAC.search(feat_text)
    if m:
        result["estacionamientos"] = parse_estacionamientos(m.group(1))
    return result


# ---------------------------------------------------------------------------
# Extracción de una tarjeta
# ---------------------------------------------------------------------------

_CARD_SEL = "div[class*='postingsList-module__card-container']"


def _extrae_card(card_el) -> Optional[dict]:
    """Extrae un registro de una tarjeta Selenium. Devuelve None si se descarta."""
    try:
        # URL del anuncio
        link_el = card_el.find_elements(
            By.CSS_SELECTOR, "[data-qa='POSTING_CARD_DESCRIPTION'] a"
        )
        url = link_el[0].get_attribute("href") if link_el else None

        # Descartar anuncios de VENTA que aparecen mezclados
        if url and ("venta" in url.lower()) and ("renta" not in url.lower()):
            return None

        # Precio
        price_el = card_el.find_elements(
            By.CSS_SELECTOR, "[data-qa='POSTING_CARD_PRICE']"
        )
        precio_raw = price_el[0].text if price_el else None
        precio = _parse_precio_viva(precio_raw)

        # Ubicación (zona + alcaldía): "Ampliación Granada, Miguel Hidalgo"
        loc_el = card_el.find_elements(
            By.CSS_SELECTOR, "[data-qa='POSTING_CARD_LOCATION']"
        )
        loc_text = clean_text(loc_el[0].text) if loc_el else None

        # Dirección (calle / colonia, a veces incluye la alcaldía)
        addr_el = card_el.find_elements(
            By.CSS_SELECTOR,
            "span[class*='postingLocations-module__location-address']",
        )
        addr_text = clean_text(addr_el[0].text) if addr_el else None

        # Intentar normaliza_alcaldia primero en loc_text (más fiable),
        # luego en addr_text como respaldo.
        alcaldia = normaliza_alcaldia(loc_text) or normaliza_alcaldia(addr_text)
        if alcaldia is None:
            return None  # No es CDMX o no pudimos mapear → descartar

        # Características (m², rec., baños, estac.)
        feat_el = card_el.find_elements(
            By.CSS_SELECTOR, "[data-qa='POSTING_CARD_FEATURES']"
        )
        feat_text = feat_el[0].text if feat_el else None
        feats = _parse_features(feat_text)

        # Tipo de inmueble desde URL (más fiable que el título)
        tipo_inmueble = _tipo_desde_url(url)
        # Desarrollos multi-unidad → tipo "desarrollo"
        layout_el = card_el.find_elements(By.CSS_SELECTOR, "[data-posting-type]")
        if layout_el and layout_el[0].get_attribute("data-posting-type") == "DEVELOPMENT":
            tipo_inmueble = "desarrollo"

        registro: dict = {
            "precio": precio,
            "tipo_inmueble": tipo_inmueble,
            "alcaldia": alcaldia,
            "m2": feats.get("m2"),
            "recamaras": feats.get("recamaras"),
            "banos": feats.get("banos"),
            "estacionamientos": feats.get("estacionamientos"),
            "url": url,
        }
        return registro

    except Exception:
        return None


# ---------------------------------------------------------------------------
# Scrape de una "página" SSR de Vivanuncios
# ---------------------------------------------------------------------------


def _scrape_pagina_cdmx(driver: webdriver.Chrome) -> list[dict]:
    """
    Carga la URL de renta CDMX (SSR, 30 tarjetas) y extrae todos los registros.
    El driver ya debe estar en la URL antes de llamar a esta función.
    """
    tarjetas = driver.find_elements(By.CSS_SELECTOR, _CARD_SEL)
    resultados: list[dict] = []
    for tarjeta in tarjetas:
        try:
            reg = _extrae_card(tarjeta)
            if reg is not None:
                resultados.append(reg)
        except Exception:
            continue
    return resultados


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------


def scrape_alcaldia(
    driver: webdriver.Chrome,
    nombre_canonico: str,
    max_paginas: int = 3,
) -> list[dict]:
    """Devuelve registros de renta para una alcaldía específica.

    Como la API de paginación está protegida por Cloudflare, se obtienen los
    30 registros SSR de la página CDMX-wide y se filtra por alcaldía.
    `max_paginas` controla cuántas cargas SSR se hacen (1 carga = 30 tarjetas;
    cada carga extra requiere una recarga de la URL con polite_sleep).

    En la práctica cada carga devuelve los mismos 30 listados destacados, por lo
    que para obtener diversidad real se hace UNA carga por alcaldía solicitada
    y se filtran los resultados. El parámetro max_paginas se respeta como límite
    de cargas totales.
    """
    acumulado: list[dict] = []
    vistas: set[str] = set()

    for pagina in range(1, max_paginas + 1):
        try:
            if pagina == 1:
                driver.get(VIVANUNCIOS_RENTA_CDMX)
                import time
                time.sleep(_WAIT_LOAD)
            else:
                # Recargar para potencialmente obtener orden diferente
                driver.refresh()
                import time
                time.sleep(_WAIT_LOAD)

            registros = _scrape_pagina_cdmx(driver)
            nuevos = 0
            for reg in registros:
                url_key = reg.get("url") or ""
                if reg.get("alcaldia") == nombre_canonico and url_key not in vistas:
                    vistas.add(url_key)
                    acumulado.append(
                        a_canonico(reg, FUENTE, nombre_canonico)
                    )
                    nuevos += 1

            if nuevos == 0 and pagina > 1:
                break  # Sin resultados nuevos para esta alcaldía

        except Exception:
            break

        if pagina < max_paginas:
            polite_sleep()

    return acumulado


def scrape_todas(
    max_paginas: int = 3,
    alcaldias: list[str] | None = None,
) -> list[dict]:
    """Scrape de renta en CDMX para todas (o una selección de) alcaldías.

    Estrategia:
    - Crea un único driver Selenium.
    - Por cada "vuelta" (hasta max_paginas), carga la URL CDMX y extrae las
      30 tarjetas SSR, acumulando registros únicos (deduplicados por URL).
    - Cada registro se mapea a su alcaldía mediante normaliza_alcaldia().
    - Los que no pertenecen a las 16 alcaldías de CDMX se descartan.
    """
    import time

    filtro = set(alcaldias) if alcaldias else None
    vistas: set[str] = set()
    acumulado: list[dict] = []

    driver = _make_driver()
    try:
        for pagina in range(1, max_paginas + 1):
            try:
                if pagina == 1:
                    driver.get(VIVANUNCIOS_RENTA_CDMX)
                    time.sleep(_WAIT_LOAD)
                else:
                    driver.refresh()
                    time.sleep(_WAIT_LOAD)

                registros = _scrape_pagina_cdmx(driver)
                nuevos = 0
                for reg in registros:
                    url_key = reg.get("url") or ""
                    alcaldia = reg.get("alcaldia")
                    if not alcaldia:
                        continue
                    if filtro and alcaldia not in filtro:
                        continue
                    if url_key and url_key in vistas:
                        continue
                    if url_key:
                        vistas.add(url_key)
                    acumulado.append(a_canonico(reg, FUENTE, alcaldia))
                    nuevos += 1

            except Exception as exc:
                print(f"  [warn] Error en vuelta {pagina}: {exc}", file=sys.stderr)
                break

            if pagina < max_paginas:
                polite_sleep()

    finally:
        driver.quit()

    return acumulado


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _smoke() -> None:
    """Modo smoke: prueba Benito Juárez (o las primeras páginas CDMX) y reporta."""
    import time

    print("=== SMOKE TEST ===")
    print(f"URL renta: {VIVANUNCIOS_RENTA_CDMX}")

    driver = _make_driver()
    try:
        driver.get(VIVANUNCIOS_RENTA_CDMX)
        time.sleep(_WAIT_LOAD)
        title = driver.title
        print(f"Título cargado: {title[:100]}")

        # Verificar que dice "renta" y no "venta"
        if "venta" in title.lower() and "renta" not in title.lower():
            print("ERROR: La página cargada es de VENTA, no de RENTA.")
            sys.exit(1)

        registros = _scrape_pagina_cdmx(driver)
        print(f"Tarjetas scrapeadas (total): {len(registros)}")

        # Filtrar con precio no nulo y alcaldía asignada
        validos = [
            r for r in registros
            if r.get("precio") is not None and r.get("alcaldia")
        ]
        print(f"Con precio y alcaldía: {len(validos)}")

    finally:
        driver.quit()

    # Pasar por a_canonico
    filas = [a_canonico(r, FUENTE, r.get("alcaldia", "")) for r in validos]

    # Mostrar 2 muestras
    print("\n--- Muestras ---")
    for f in filas[:2]:
        print(f"  precio={f['precio']}, tipo={f['tipo_inmueble']}, "
              f"alcaldia={f['alcaldia']}, m2={f['m2']}, "
              f"rec={f['recamaras']}, ban={f['banos']}, "
              f"url={str(f['url'])[:60]}")

    print(f"\nSMOKE_ROWS={len(filas)}")

    if len(filas) < 8:
        print("ADVERTENCIA: Menos de 8 filas válidas. Revisar selectores o URL.")
        sys.exit(1)


def _full() -> None:
    """Modo full: scrape completo y volcado a ../data/raw/vivanuncios.csv."""
    import os

    print("=== FULL SCRAPE ===")
    filas = scrape_todas(max_paginas=3)
    print(f"Total registros obtenidos: {len(filas)}")

    ruta = os.path.join(
        os.path.dirname(__file__), "..", "data", "raw", "vivanuncios.csv"
    )
    ruta = os.path.abspath(ruta)
    n = guarda_csv(filas, ruta)
    print(f"Guardado: {ruta} ({n} filas)")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scraper de renta de inmuebles en CDMX — Vivanuncios"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--smoke",
        action="store_true",
        help="Prueba rápida: extrae las primeras tarjetas de renta CDMX y valida >= 8 filas.",
    )
    group.add_argument(
        "--full",
        action="store_true",
        help="Scrape completo → ../data/raw/vivanuncios.csv",
    )
    args = parser.parse_args()

    if args.smoke:
        _smoke()
    elif args.full:
        _full()
    else:
        parser.print_help()
        sys.exit(0)


if __name__ == "__main__":
    main()
