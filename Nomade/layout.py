"""Lámina cartográfica de Nomade: mapa a toda la hoja, norte, leyenda, escala, fuentes y autor.

Formato de referencia: norte arriba a la izquierda, leyenda abajo a la izquierda en un recuadro
blanco (sin mapas base) y, abajo a la derecha, la escala con las fuentes y el autor.
"""

import math
import os
import textwrap
from datetime import date

from qgis.core import (
    QgsLayoutItemLabel, QgsLayoutItemLegend, QgsLayoutItemMap, QgsLayoutItemPicture, QgsLayoutItemScaleBar,
    QgsLayoutItemShape, QgsLayoutPoint, QgsLayoutSize, QgsLayoutItem, QgsMapLayer, QgsPrintLayout,
    QgsBasicNumericFormat, QgsLegendRenderer, QgsLegendStyle, QgsMapLayerLegendUtils, QgsScaleBarSettings,
    QgsTextFormat, QgsUnitTypes,
    QgsFillSymbol,
)
from qgis.PyQt.QtGui import QColor, QFont

NORTE = os.path.join(os.path.dirname(__file__), "norte.svg")
# Tamaño de hoja en mm (horizontal).
PAGES = {"A4": (297, 210), "A3": (420, 297)}
FORMATS = [("A4", "horizontal"), ("A4", "vertical"), ("A3", "horizontal"), ("A3", "vertical")]

# Propiedades que el plugin guarda en cada capa que carga desde Nomade.
PROP_SERVICIO = "nomade/servicio"
PROP_FONDO = "nomade/fondo"
PROP_MASCARA = "nomade/mascara"  # límite que recorta un servicio externo: no va en la leyenda ni en las fuentes


def mark_layer(qgs_layer, layer, background):
    """Marca una capa cargada desde Nomade: su servicio (para «vía …») y si es imagen de fondo."""
    servicio = layer.get("attribution") or layer.get("category") or "Nomade"
    qgs_layer.setCustomProperty(PROP_SERVICIO, servicio)
    qgs_layer.setCustomProperty(PROP_FONDO, bool(background))


def attribution(qgs_layer):
    """Atribución de la capa (QGIS 3.38+ la guarda en serverProperties)."""
    props = getattr(qgs_layer, "serverProperties", None)
    if props is not None and hasattr(props(), "attribution"):
        return props().attribution()
    return qgs_layer.attribution()


def set_attribution(qgs_layer, text):
    props = getattr(qgs_layer, "serverProperties", None)
    if props is not None and hasattr(props(), "setAttribution"):
        props().setAttribution(text)
    else:
        qgs_layer.setAttribution(text)


def nice_scale(scale):
    """Escala redonda hacia arriba con dos cifras significativas: 1:1.104.627 → 1:1.200.000."""
    if scale <= 0:
        return scale
    step = 10 ** (math.floor(math.log10(scale)) - 1)
    return math.ceil(scale / step) * step


def is_background(qgs_layer):
    mark = qgs_layer.customProperty(PROP_FONDO)
    if mark is not None:
        return mark in (True, "true", "1", 1)
    return qgs_layer.type() == QgsMapLayer.LayerType.RasterLayer  # capas ajenas a Nomade: toda imagen es fondo


def _unique(items):
    seen, out = set(), []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _grupo_capa(node):
    """¿Es un grupo dibujado como una sola capa (QGIS 3.24+), como los servicios recortados al territorio?"""
    return node is not None and getattr(node, "groupLayer", lambda: None)() is not None


def sources(layers):
    """(fuente de datos, fuente cartográfica) de las capas visibles."""
    nomade, otras, fondo = [], [], []
    for lyr in layers:
        if is_background(lyr):
            fondo.append(attribution(lyr) or lyr.customProperty(PROP_SERVICIO) or lyr.name())
        elif lyr.customProperty(PROP_SERVICIO):
            nomade.append(lyr.customProperty(PROP_SERVICIO))
        else:
            otras.append(attribution(lyr) or "{} (elaboración propia)".format(lyr.name()))
    datos = []
    if nomade:
        datos.append("Plugin Nomade vía " + ", ".join(_unique(nomade)))
    datos.extend(_unique(otras))
    return "; ".join(datos) or "—", "; ".join(_unique(fondo)) or "Sin imagen de fondo"


def _font(size, bold=False):
    fmt = QgsTextFormat()
    font = QFont("Arial")
    font.setBold(bold)
    fmt.setFont(font)
    fmt.setSize(size)
    return fmt


def _white_box(item):
    item.setBackgroundEnabled(True)
    item.setBackgroundColor(QColor("white"))
    item.setFrameEnabled(True)
    item.setFrameStrokeColor(QColor("#9ca3af"))


def build_layout(project, canvas, size="A4", orientation="horizontal", author="", title=None):
    """Crea la lámina (sin agregarla al proyecto) con la vista actual del mapa."""
    width, height = PAGES[size]
    if orientation == "vertical":
        width, height = height, width
    k = min(width, height) / 210.0  # todo escala con la hoja: A3 = 1,41
    margin = 6 * k

    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName(title or "Nomade")
    page = layout.pageCollection().page(0)
    page.setPageSize(QgsLayoutSize(width, height))

    # Mapa a toda la hoja, con la misma vista y sistema de referencia que el lienzo.
    crs = canvas.mapSettings().destinationCrs()
    if not crs.isValid():
        crs = project.crs()
    mapa = QgsLayoutItemMap(layout)
    mapa.setId("mapa")
    mapa.attemptMove(QgsLayoutPoint(0, 0))
    mapa.attemptResize(QgsLayoutSize(width, height))
    if crs.isValid():
        mapa.setCrs(crs)
    mapa.zoomToExtent(canvas.extent())
    mapa.setScale(nice_scale(mapa.scale()))  # escala redonda, como se imprime una lámina
    mapa.setFrameEnabled(True)
    layout.addLayoutItem(mapa)

    # Norte arriba a la izquierda.
    norte = QgsLayoutItemPicture(layout)
    norte.setId("norte")
    norte.setPicturePath(NORTE)
    norte.setLinkedMap(mapa)
    norte.setNorthMode(QgsLayoutItemPicture.NorthMode.GridNorth)
    norte.attemptMove(QgsLayoutPoint(margin, margin))
    norte.attemptResize(QgsLayoutSize(12 * k, 20 * k))
    layout.addLayoutItem(norte)

    root = project.layerTreeRoot()
    visibles = [n.layer() for n in root.findLayers()
                if n.isVisible() and n.layer() and not n.layer().customProperty(PROP_MASCARA)]

    # Leyenda abajo a la izquierda: solo capas visibles y sin imágenes de fondo.
    leyenda = QgsLayoutItemLegend(layout)
    leyenda.setId("leyenda")
    leyenda.setTitle("Leyenda")
    leyenda.setLinkedMap(mapa)
    leyenda.setAutoUpdateModel(False)
    tree = leyenda.model().rootGroup()
    for node in tree.findLayers():
        lyr = node.layer()
        if lyr is None or lyr not in visibles or is_background(lyr):
            if _grupo_capa(node.parent()):
                # La copia de la leyenda comparte la capa de grupo con el proyecto: quitar el nodo
                # la sacaría también del grupo real (y el servicio dejaría de verse recortado). Se oculta.
                QgsLegendRenderer.setNodeLegendStyle(node, QgsLegendStyle.Style.Hidden)
                QgsMapLayerLegendUtils.setLegendNodeOrder(node, [])  # sin símbolos: el título oculto no basta
                leyenda.model().refreshLayerLegend(node)
            else:
                node.parent().removeChildNode(node)
    for group in tree.findGroups(True):
        if _grupo_capa(group):  # servicio recortado: basta el nombre de su capa, sin el título del grupo
            QgsLegendRenderer.setNodeLegendStyle(group, QgsLegendStyle.Style.Hidden)
    leyenda.rstyle(QgsLegendStyle.Style.Title).setTextFormat(_font(12 * k))
    leyenda.rstyle(QgsLegendStyle.Style.Group).setTextFormat(_font(10 * k))
    leyenda.rstyle(QgsLegendStyle.Style.Subgroup).setTextFormat(_font(10 * k))
    leyenda.rstyle(QgsLegendStyle.Style.SymbolLabel).setTextFormat(_font(8 * k))
    leyenda.setBoxSpace(3 * k)
    _white_box(leyenda)
    layout.addLayoutItem(leyenda)
    leyenda.adjustBoxSize()
    leyenda.setReferencePoint(QgsLayoutItem.ReferencePoint.LowerLeft)
    leyenda.attemptMove(QgsLayoutPoint(margin, height - margin))

    # Abajo a la derecha: escala y textos de fuentes, sobre un recuadro blanco.
    datos, cartografia = sources(visibles)
    autor = author or "—"
    lineas = []
    for etiqueta, valor in (("Fuente de datos", datos), ("Fuente cartográfica", cartografia),
                            ("Sistema de referencia",
                             "{} ({})".format(crs.description(), crs.authid()) if crs.isValid() else "—"),
                            ("Autor", "{} · {}".format(autor, date.today().strftime("%d-%m-%Y")))):
        lineas.extend(textwrap.wrap("{}: {}".format(etiqueta, valor), 62, subsequent_indent="   "))
    box_w = 92 * k
    pad = 3 * k
    line_h = 3.1 * k
    text_h = len(lineas) * line_h
    bar_h = 9 * k
    box_h = pad + bar_h + pad + text_h + pad
    x0, y0 = width - margin - box_w, height - margin - box_h

    fondo = QgsLayoutItemShape(layout)
    fondo.setId("recuadro fuentes")
    fondo.setShapeType(QgsLayoutItemShape.Shape.Rectangle)
    fondo.setSymbol(QgsFillSymbol.createSimple({"color": "255,255,255,255", "outline_color": "156,163,175,255",
                                                "outline_width": "0.2"}))
    fondo.attemptMove(QgsLayoutPoint(x0, y0))
    fondo.attemptResize(QgsLayoutSize(box_w, box_h))
    layout.addLayoutItem(fondo)

    escala = QgsLayoutItemScaleBar(layout)
    escala.setId("escala")
    escala.setStyle("Single Box")
    escala.setLinkedMap(mapa)
    escala.applyDefaultSize(QgsUnitTypes.DistanceUnit.DistanceKilometers if mapa.scale() > 20000 else QgsUnitTypes.DistanceUnit.DistanceMeters)
    escala.setNumberOfSegmentsLeft(0)
    escala.setNumberOfSegments(4)
    escala.setHeight(1.6 * k)
    escala.setTextFormat(_font(7 * k))
    escala.setBackgroundEnabled(False)
    # Tramos redondos que caben en la mitad del recuadro: deja sitio a la etiqueta de unidades.
    escala.setSegmentSizeMode(QgsScaleBarSettings.SegmentSizeMode.SegmentSizeFitWidth)
    escala.setMinimumBarWidth(box_w * 0.3)
    escala.setMaximumBarWidth(box_w * 0.5)
    formato = QgsBasicNumericFormat()
    formato.setNumberDecimalPlaces(0)
    formato.setShowThousandsSeparator(True)
    escala.setNumericFormat(formato)
    layout.addLayoutItem(escala)
    escala.attemptMove(QgsLayoutPoint(x0 + pad, y0 + pad))
    escala.update()

    numerica = QgsLayoutItemScaleBar(layout)
    numerica.setId("escala numérica")
    numerica.setStyle("Numeric")
    numerica.setLinkedMap(mapa)
    numerica.setTextFormat(_font(8 * k, bold=True))
    numerica.setBackgroundEnabled(False)
    numerica.setNumericFormat(formato.clone())
    numerica.setAlignment(QgsScaleBarSettings.Alignment.AlignRight)
    layout.addLayoutItem(numerica)
    numerica.setReferencePoint(QgsLayoutItem.ReferencePoint.UpperRight)
    numerica.attemptMove(QgsLayoutPoint(x0 + box_w - pad, y0 + pad + 3.5 * k))  # junto a la barra

    texto = QgsLayoutItemLabel(layout)
    texto.setId("fuentes")
    texto.setText("\n".join(lineas))
    texto.setTextFormat(_font(7 * k))
    layout.addLayoutItem(texto)
    texto.attemptMove(QgsLayoutPoint(x0 + pad, y0 + pad + bar_h + pad))
    texto.attemptResize(QgsLayoutSize(box_w - 2 * pad, text_h))
    return layout
