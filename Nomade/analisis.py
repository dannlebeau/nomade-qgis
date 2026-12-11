"""Análisis territorial de Nomade (planes Pro e Institucional).

Trabaja sobre capas vectoriales ya cargadas en QGIS. Todo se calcula en metros: si la capa está en
grados se proyecta a la zona UTM que le corresponde. Los polígonos y líneas se analizan por su centroide.

- K-means y DBSCAN: algoritmos de QGIS (Processing).
- Zonas calientes: Getis-Ord Gi* sobre una grilla de hexágonos, calculado aquí con numpy.
- Densidad: mapa de calor (kernel) de QGIS, e índice de vecino más próximo.
"""

import math

import numpy as np
from qgis import processing
from qgis.core import (
    QgsCategorizedSymbolRenderer, QgsColorRampShader, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsCsException,
    QgsFeature,
    QgsGeometry, QgsProject, QgsRasterLayer, QgsRasterShader, QgsRendererCategory,
    QgsSingleBandPseudoColorRenderer, QgsStyle, QgsSymbol, QgsUnitTypes, QgsVectorLayer, QgsWkbTypes,
)
from qgis.PyQt.QtGui import QColor

from .layout import set_attribution

ANALISIS = [
    ("kmeans", "Clusters K-means"),
    ("dbscan", "Clusters DBSCAN"),
    ("hotspots", "Zonas calientes (Getis-Ord Gi*)"),
    ("densidad", "Densidad (mapa de calor)"),
    ("vecino", "Vecino más próximo"),
]
MAX_HEXAGONOS = 40000
# Clases de Gi* por nivel de confianza (z de dos colas).
CLASES_GI = [
    (3, "Caliente · 99 %", "#b2182b"), (2, "Caliente · 95 %", "#ef8a62"), (1, "Caliente · 90 %", "#fddbc7"),
    (0, "No significativo", "#f7f7f7"),
    (-1, "Frío · 90 %", "#d1e5f0"), (-2, "Frío · 95 %", "#67a9cf"), (-3, "Frío · 99 %", "#2166ac"),
]


class AnalisisError(Exception):
    """Error que se muestra tal cual al usuario."""


def _run(alg, params):
    return processing.run(alg, params)


def metric_crs(layer):
    """CRS en metros para la capa: el suyo si ya es métrico; si no, la zona UTM de su centro."""
    crs = layer.crs()
    if crs.isValid() and not crs.isGeographic() and crs.mapUnits() == QgsUnitTypes.DistanceUnit.DistanceMeters:
        return crs
    ext = layer.extent()
    if crs.isValid() and not crs.isGeographic():  # otra unidad: se pasa por grados
        ext = QgsCoordinateTransform(crs, QgsCoordinateReferenceSystem("EPSG:4326"),
                                     QgsProject.instance()).transformBoundingBox(ext)
    lon, lat = ext.center().x(), ext.center().y()
    zone = min(60, max(1, int((lon + 180) // 6) + 1))
    return QgsCoordinateReferenceSystem("EPSG:{}{}".format(327 if lat < 0 else 326, zone))


def puntos(layer):
    """La capa como puntos en metros: un punto por entidad (centroide si no es un punto simple), proyectado.

    Se arma aquí y no con Processing porque hay capas con geometrías mixtas (por ejemplo, una
    GeometryCollection dentro de una capa de MultiPolygon en la zonificación de algunos PRC), que
    native:reprojectlayer rechaza. Las entidades sin geometría o que no se pueden proyectar se omiten.
    """
    if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
        raise AnalisisError("Elige una capa vectorial válida.")
    if layer.featureCount() == 0:
        raise AnalisisError("La capa «{}» no tiene entidades.".format(layer.name()))
    crs = metric_crs(layer)
    transform = QgsCoordinateTransform(layer.crs(), crs, QgsProject.instance()) if layer.crs() != crs else None
    out = QgsVectorLayer("Point?crs={}".format(crs.authid() or crs.toWkt()), layer.name(), "memory")
    prov = out.dataProvider()
    prov.addAttributes(layer.fields().toList())
    out.updateFields()
    simple = QgsWkbTypes.flatType(layer.wkbType()) == QgsWkbTypes.Type.Point
    nuevas = []
    for f in layer.getFeatures():
        g = f.geometry()
        if g is None or g.isNull() or g.isEmpty():
            continue
        p = QgsGeometry(g) if simple else g.centroid()
        if p is None or p.isNull() or p.isEmpty():
            continue
        if transform is not None:
            try:
                p.transform(transform)
            except QgsCsException:
                continue
        nf = QgsFeature(out.fields())
        nf.setGeometry(p)
        nf.setAttributes(f.attributes())
        nuevas.append(nf)
    if not nuevas:
        raise AnalisisError("Ninguna entidad de «{}» tiene una geometría utilizable.".format(layer.name()))
    prov.addFeatures(nuevas)
    out.updateExtents()
    return out


def nice(value):
    """El 1, 2 o 5 por potencia de 10 más cercano (para proponer distancias)."""
    if value <= 0:
        return 1
    exp = 10 ** math.floor(math.log10(value))
    return min((m * exp for m in (1, 2, 5, 10)), key=lambda v: abs(math.log(v / value)))


def miles(n):
    """Número sin decimales con punto de miles: 61053088 → 61.053.088."""
    return "{:,.0f}".format(n).replace(",", ".")


def sugerencias(layer):
    """Parámetros propuestos según la extensión de la capa, en metros."""
    pts = puntos(layer)
    ext = pts.extent()
    diag = math.hypot(ext.width(), ext.height()) or 1000
    celda = nice(diag / 40)
    radio = nice(diag / 30)
    return {"k": 5, "eps": nice(diag / 50), "min_size": 5, "celda": celda, "banda": celda * 2,
            "radio": radio, "pixel": nice(radio / 10)}


def _nombre(layer, analisis):
    return "{} · {}".format(layer.name(), analisis)


def _fuente(result, layer, analisis):
    set_attribution(result, "Elaboración propia con el análisis territorial de Nomade ({} de «{}»)".format(
        analisis, layer.name()))


def _categorizado(layer, field, labels=None):
    """Colores por categoría; los nulos (ruido de DBSCAN) en gris."""
    idx = layer.fields().indexOf(field)
    values = sorted(v for v in layer.uniqueValues(idx) if v is not None and v != "" and str(v) != "NULL")
    ramp = QgsStyle.defaultStyle().colorRamp("Spectral")
    cats = []
    geom = layer.geometryType()
    for i, value in enumerate(values):
        sym = QgsSymbol.defaultSymbol(geom)
        sym.setColor(ramp.color(i / max(1, len(values) - 1)) if ramp else QColor.fromHsv(int(360 * i / len(values)), 200, 220))
        cats.append(QgsRendererCategory(value, sym, (labels or {}).get(value, "Grupo {}".format(value))))
    if layer.uniqueValues(idx) - set(values):
        sym = QgsSymbol.defaultSymbol(geom)
        sym.setColor(QColor("#9ca3af"))
        cats.append(QgsRendererCategory(None, sym, "Sin grupo (ruido)"))
    layer.setRenderer(QgsCategorizedSymbolRenderer(field, cats))


def kmeans(layer, k=5):
    pts = puntos(layer)
    if pts.featureCount() < k:
        raise AnalisisError("Hay {} entidades: no alcanzan para {} grupos.".format(pts.featureCount(), k))
    out = _run("native:kmeansclustering", {"INPUT": pts, "CLUSTERS": int(k), "FIELD_NAME": "grupo",
                                           "SIZE_FIELD_NAME": "tamano", "OUTPUT": "TEMPORARY_OUTPUT"})["OUTPUT"]
    out.setName(_nombre(layer, "K-means ({} grupos)".format(k)))
    _categorizado(out, "grupo")
    _fuente(out, layer, "K-means")
    return out, "{} entidades en {} grupos.".format(out.featureCount(), k)


def dbscan(layer, eps=500, min_size=5):
    pts = puntos(layer)
    res = _run("native:dbscanclustering", {"INPUT": pts, "MIN_SIZE": int(min_size), "EPS": float(eps),
                                           "FIELD_NAME": "grupo", "SIZE_FIELD_NAME": "tamano",
                                           "OUTPUT": "TEMPORARY_OUTPUT"})
    out = res["OUTPUT"]
    n = int(res.get("NUM_CLUSTERS") or 0)
    out.setName(_nombre(layer, "DBSCAN ({:g} m, mín. {})".format(eps, min_size)))
    _categorizado(out, "grupo")
    _fuente(out, layer, "DBSCAN")
    idx = out.fields().indexOf("grupo")
    ruido = sum(1 for f in out.getFeatures() if f[idx] is None or str(f[idx]) == "NULL")
    return out, "{} grupos; {} entidades sin grupo (ruido).".format(n, ruido)


def getis_ord(centros, valores, banda):
    """Gi* (z) de cada celda con vecinos a distancia ≤ banda, incluida la propia celda (pesos binarios)."""
    x = np.asarray(valores, dtype=float)
    c = np.asarray(centros, dtype=float)
    n = len(x)
    if n < 3:
        raise AnalisisError("Se necesitan al menos 3 celdas para calcular zonas calientes.")
    media = x.mean()
    s = math.sqrt(max((x ** 2).mean() - media ** 2, 0))
    if s == 0:
        return np.zeros(n)
    z = np.empty(n)
    paso = max(1, 4_000_000 // n)
    for i in range(0, n, paso):
        dx = c[i:i + paso, 0, None] - c[None, :, 0]
        dy = c[i:i + paso, 1, None] - c[None, :, 1]
        w = (dx * dx + dy * dy) <= banda * banda
        sw = w.sum(axis=1)
        swx = w @ x
        den = s * np.sqrt((n * sw - sw ** 2) / (n - 1))
        z[i:i + paso] = np.where(den > 0, (swx - media * sw) / np.where(den > 0, den, 1), 0)
    return z


def clase_gi(z):
    a = abs(z)
    nivel = 3 if a >= 2.576 else 2 if a >= 1.960 else 1 if a >= 1.645 else 0
    return nivel if z > 0 else -nivel


def hotspots(layer, celda=1000, banda=2000):
    pts = puntos(layer)
    ext = pts.extent()
    ext.grow(celda)
    cols = ext.width() / celda
    filas = ext.height() / (celda * math.sqrt(3) / 2)
    if cols * filas > MAX_HEXAGONOS:
        raise AnalisisError("La grilla tendría unos {} hexágonos (máximo {}). Usa una celda más grande.".format(
            miles(cols * filas), miles(MAX_HEXAGONOS)))
    crs = pts.crs()
    grid = _run("native:creategrid", {"TYPE": 4, "EXTENT": ext, "HSPACING": float(celda), "VSPACING": float(celda),
                                      "CRS": crs, "OUTPUT": "TEMPORARY_OUTPUT"})["OUTPUT"]
    conteo = _run("native:countpointsinpolygon", {"POLYGONS": grid, "POINTS": pts, "FIELD": "n",
                                                  "OUTPUT": "TEMPORARY_OUTPUT"})["OUTPUT"]
    feats = list(conteo.getFeatures())
    idx_n = conteo.fields().indexOf("n")
    centros = [(f.geometry().centroid().asPoint().x(), f.geometry().centroid().asPoint().y()) for f in feats]
    z = getis_ord(centros, [f[idx_n] for f in feats], banda)

    uri = "Polygon?crs={}&field=n:integer&field=gi_z:double&field=clase:integer".format(crs.authid() or crs.toWkt())
    out = QgsVectorLayer(uri, _nombre(layer, "zonas calientes ({:g} m)".format(celda)), "memory")
    prov = out.dataProvider()
    nuevas = []
    for f, zi in zip(feats, z):
        g = QgsGeometry(f.geometry())
        nf = QgsFeature(out.fields())
        nf.setGeometry(g)
        nf.setAttributes([int(f[idx_n]), round(float(zi), 3), clase_gi(float(zi))])
        nuevas.append(nf)
    prov.addFeatures(nuevas)
    out.updateExtents()

    cats = []
    for valor, etiqueta, color in CLASES_GI:
        sym = QgsSymbol.defaultSymbol(out.geometryType())
        sym.setColor(QColor(color))
        sym.symbolLayer(0).setStrokeColor(QColor(255, 255, 255, 0) if valor == 0 else QColor("#ffffff"))
        if valor == 0:
            sym.setOpacity(0.35)
        cats.append(QgsRendererCategory(valor, sym, etiqueta))
    out.setRenderer(QgsCategorizedSymbolRenderer("clase", cats))
    _fuente(out, layer, "Getis-Ord Gi*")
    calientes = sum(1 for v in z if clase_gi(v) > 0)
    frias = sum(1 for v in z if clase_gi(v) < 0)
    return out, "{} hexágonos: {} calientes y {} fríos con 90 % de confianza o más.".format(len(feats), calientes, frias)


def densidad(layer, radio=1000, pixel=100):
    pts = puntos(layer)
    ext = pts.extent()
    if (ext.width() / pixel) * (ext.height() / pixel) > 25_000_000:
        raise AnalisisError("El mapa de calor tendría demasiados píxeles: usa un píxel más grande.")
    path = _run("qgis:heatmapkerneldensityestimation", {"INPUT": pts, "RADIUS": float(radio), "PIXEL_SIZE": float(pixel),
                                                        "KERNEL": 0, "OUTPUT_VALUE": 0,
                                                        "OUTPUT": "TEMPORARY_OUTPUT"})["OUTPUT"]
    out = QgsRasterLayer(path, _nombre(layer, "densidad (radio {:g} m)".format(radio)))
    if not out.isValid():
        raise AnalisisError("QGIS no pudo crear el mapa de calor.")
    stats = out.dataProvider().bandStatistics(1)
    maximo = stats.maximumValue or 1
    shader_fn = QgsColorRampShader(0, maximo)
    shader_fn.setColorRampType(QgsColorRampShader.Type.Interpolated)
    shader_fn.setColorRampItemList([
        QgsColorRampShader.ColorRampItem(0, QColor(255, 255, 178, 0), "0"),
        QgsColorRampShader.ColorRampItem(maximo * 0.25, QColor("#fecc5c"), "Baja"),
        QgsColorRampShader.ColorRampItem(maximo * 0.6, QColor("#fd8d3c"), "Media"),
        QgsColorRampShader.ColorRampItem(maximo, QColor("#bd0026"), "Alta"),
    ])
    shader = QgsRasterShader()
    shader.setRasterShaderFunction(shader_fn)
    out.setRenderer(QgsSingleBandPseudoColorRenderer(out.dataProvider(), 1, shader))
    out.setOpacity(0.8)
    _fuente(out, layer, "densidad kernel")
    return out, "Mapa de calor con radio de {:g} m y píxel de {:g} m.".format(radio, pixel)


def vecino(layer):
    """Índice de vecino más próximo (Clark-Evans): <1 agrupado, ≈1 aleatorio, >1 disperso."""
    pts = puntos(layer)
    if pts.featureCount() < 3:
        raise AnalisisError("Se necesitan al menos 3 entidades.")
    r = _run("native:nearestneighbouranalysis", {"INPUT": pts, "OUTPUT_HTML_FILE": "TEMPORARY_OUTPUT"})
    idx, z = r["NN_INDEX"], r["Z_SCORE"]
    if z <= -1.96:
        lectura = "agrupado (concentrado), con 95 % de confianza"
    elif z >= 1.96:
        lectura = "disperso (más regular que el azar), con 95 % de confianza"
    else:
        lectura = "sin diferencia significativa con una distribución aleatoria"
    texto = ("{} entidades. Distancia media observada {} m; esperada {} m. Índice {:.2f} (z = {:.2f}): "
             "el patrón es {}.").format(r["POINT_COUNT"], miles(r["OBSERVED_MD"]), miles(r["EXPECTED_MD"]), idx, z, lectura)
    return None, texto


def ejecutar(clave, layer, **params):
    """Corre un análisis: devuelve (capa resultado o None, resumen en texto)."""
    funcs = {"kmeans": kmeans, "dbscan": dbscan, "hotspots": hotspots, "densidad": densidad, "vecino": vecino}
    if clave not in funcs:
        raise AnalisisError("Análisis desconocido: {}".format(clave))
    return funcs[clave](layer, **params)
