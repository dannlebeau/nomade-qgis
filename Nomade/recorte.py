"""Recorte de los servicios externos (WMS y ArcGIS) al territorio de la licencia.

- Vectoriales (ArcGIS FeatureServer): se piden las entidades del recuadro y se cortan al límite;
  queda una copia local con solo las del territorio, así la tabla de atributos no trae otras comunas.
- Imágenes (WMS, ArcGIS MapServer): siguen siendo servicios en vivo; se muestran dentro de un grupo
  con una máscara del límite que deja ver solo lo que cae dentro (modo de mezcla «Destination In»).
"""

from qgis.core import (
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature, QgsFeatureRequest, QgsFillSymbol,
    QgsGeometry, QgsMapLayer, QgsVectorFileWriter, QgsVectorLayer, QgsWkbTypes,
)
from qgis.PyQt.QtGui import QPainter

from .layout import PROP_MASCARA

try:  # QGIS 3.24 o superior
    from qgis.core import QgsGroupLayer
except ImportError:
    QgsGroupLayer = None

WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")


class RecorteError(Exception):
    pass


def puede_enmascarar():
    """¿Esta versión de QGIS dibuja un grupo como una sola capa (necesario para la máscara)?"""
    return QgsGroupLayer is not None


def limite_geometria(path):
    """Unión de los polígonos del límite (GeoJSON en WGS84)."""
    layer = QgsVectorLayer(path, "limite", "ogr")
    if not layer.isValid():
        raise RecorteError("el límite del territorio no se pudo leer")
    geoms = [f.geometry() for f in layer.getFeatures() if f.hasGeometry()]
    if not geoms:
        raise RecorteError("el límite del territorio viene vacío")
    return QgsGeometry.unaryUnion(geoms)


def recortar_vectorial(layer, limite, path, project):
    """Escribe en «path» (GeoJSON, WGS84) las entidades de «layer» cortadas al límite. Devuelve cuántas quedaron."""
    limite_capa = QgsGeometry(limite)
    limite_capa.transform(QgsCoordinateTransform(WGS84, layer.crs(), project))
    engine = QgsGeometry.createGeometryEngine(limite_capa.constGet())
    engine.prepareGeometry()
    a_wgs84 = QgsCoordinateTransform(layer.crs(), WGS84, project)
    tipo = QgsWkbTypes.geometryType(layer.wkbType())

    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GeoJSON"
    options.fileEncoding = "UTF-8"
    writer = QgsVectorFileWriter.create(path, layer.fields(), QgsWkbTypes.multiType(layer.wkbType()), WGS84,
                                        project.transformContext(), options)
    if writer.hasError() != QgsVectorFileWriter.WriterError.NoError:
        raise RecorteError(writer.errorMessage())
    n = 0
    request = QgsFeatureRequest().setFilterRect(limite_capa.boundingBox())
    for f in layer.getFeatures(request):
        geom = f.geometry()
        if geom.isNull() or not engine.intersects(geom.constGet()):
            continue
        parte = geom.intersection(limite_capa)
        # Un borde que solo toca el límite puede dar una colección: se conserva lo del tipo de la capa.
        if QgsWkbTypes.geometryType(parte.wkbType()) != tipo:
            parte = parte.convertToType(tipo, True)
        if parte is None or parte.isEmpty():
            continue
        parte.convertToMultiType()
        parte.transform(a_wgs84)
        nueva = QgsFeature(layer.fields())
        nueva.setAttributes(f.attributes())
        nueva.setGeometry(parte)
        writer.addFeature(nueva)
        n += 1
    del writer  # cierra el archivo
    return n


def mascara(path, nombre):
    """Capa del límite que, dentro de un grupo, recorta lo que está debajo (no se identifica ni se edita)."""
    mask = QgsVectorLayer(path, nombre, "ogr")
    if not mask.isValid():
        raise RecorteError("el límite del territorio no se pudo leer")
    mask.renderer().setSymbol(QgsFillSymbol.createSimple({"color": "0,0,0,255", "outline_style": "no"}))
    mask.setBlendMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    mask.setFlags(mask.flags() & ~QgsMapLayer.LayerFlag.Identifiable)
    mask.setCustomProperty(PROP_MASCARA, True)
    return mask


LUPA_OPACIDAD = 0.55  # cuánto se atenúa lo que está fuera del territorio (0 = nada, 1 = todo blanco)


def lupa(path, nombre, opacidad=LUPA_OPACIDAD):
    """«Efecto lupa»: velo blanco semitransparente sobre todo lo que está fuera del territorio, con su borde.

    Es el límite dibujado con polígonos invertidos (se pinta el exterior), así que sirve con cualquier mapa
    base y las teselas se descargan una sola vez. La transparencia se cambia como en cualquier capa."""
    from qgis.core import QgsInvertedPolygonRenderer, QgsSingleSymbolRenderer
    capa = QgsVectorLayer(path, nombre, "ogr")
    if not capa.isValid():
        raise RecorteError("el límite del territorio no se pudo leer")
    velo = QgsFillSymbol.createSimple({"color": "255,255,255,{}".format(round(255 * opacidad)),
                                       "outline_color": "60,60,60,230", "outline_width": "0.6",
                                       "outline_width_unit": "MM"})
    capa.setRenderer(QgsInvertedPolygonRenderer(QgsSingleSymbolRenderer(velo)))
    capa.setFlags(capa.flags() & ~QgsMapLayer.LayerFlag.Identifiable)
    capa.setCustomProperty(PROP_MASCARA, True)  # no va en la leyenda ni en las fuentes de la lámina
    return capa


def agregar_enmascarada(project, capa, mask, nombre):
    """Agrega «capa» (o una lista de capas) al proyecto dentro de un grupo dibujado como una sola capa,
    con «mask» encima."""
    capas = capa if isinstance(capa, (list, tuple)) else [capa]
    project.addMapLayer(mask, False)
    group = project.layerTreeRoot().insertGroup(0, nombre)
    group.addLayer(mask)  # la primera queda encima
    for c in capas:
        project.addMapLayer(c, False)
        group.addLayer(c)
    # La capa de grupo queda a cargo de quien la crea: hay que registrarla en el proyecto (como hace QGIS).
    project.addMapLayer(group.convertToGroupLayer(QgsGroupLayer.LayerOptions(project.transformContext())), False)
    group.setExpanded(False)
    return group
