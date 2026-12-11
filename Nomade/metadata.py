"""Traspasa los metadatos ISO 19115-1 / LAMPv2 del catálogo Nomade a la capa de QGIS.

Quedan visibles en Propiedades de la capa → Metadatos.
"""

from qgis.core import (
    QgsAbstractMetadataBase, QgsBox3d, QgsCoordinateReferenceSystem, QgsLayerMetadata, QgsMessageLog, Qgis,
)

TOPICS = {
    "farming": "Agricultura", "biota": "Biota", "boundaries": "Límites",
    "climatologyMeteorologyAtmosphere": "Climatología, meteorología y atmósfera", "economy": "Economía",
    "elevation": "Elevación", "environment": "Medio ambiente", "geoscientificInformation": "Información geocientífica",
    "health": "Salud", "imageryBaseMapsEarthCover": "Imágenes, mapas base y cobertura terrestre",
    "intelligenceMilitary": "Inteligencia y militar", "inlandWaters": "Aguas continentales",
    "location": "Localización", "oceans": "Océanos", "planningCadastre": "Planificación y catastro",
    "society": "Sociedad", "structure": "Estructuras", "transportation": "Transporte",
    "utilitiesCommunication": "Servicios públicos y comunicaciones",
    "extraTerrestrial": "Extraterrestre", "disaster": "Desastres",
}


def apply_metadata(qgs_layer, layer, server=""):
    meta = layer.get("metadata") or {}
    if not meta:
        return
    try:
        md = QgsLayerMetadata()
        md.setIdentifier(meta.get("uuid") or "")
        md.setTitle(layer["name"])
        md.setAbstract(layer.get("description") or "")
        md.setType("dataset")
        md.setLanguage(meta.get("idioma") or "spa")

        topic = meta.get("categoria_iso")
        if topic:
            # QGIS guarda las categorías como palabras clave "gmd:topicCategory".
            md.setCategories([TOPICS.get(topic, topic)])
        if meta.get("palabras_clave"):
            md.addKeywords("Palabras clave", meta["palabras_clave"])

        history = [h for h in (meta.get("linaje"), meta.get("proceso")) if h]
        if meta.get("crs_origen"):
            history.append("Sistema de referencia de origen: " + meta["crs_origen"])
        md.setHistory(history)

        if meta.get("restricciones_uso"):
            md.setLicenses([meta["restricciones_uso"]])
        if layer.get("attribution"):
            md.setRights([layer["attribution"]])

        r = meta.get("responsable") or {}
        if r.get("organizacion") or r.get("nombre"):
            contact = QgsAbstractMetadataBase.Contact(r.get("nombre") or "")
            contact.organization = r.get("organizacion") or ""
            contact.position = r.get("cargo") or ""
            contact.email = r.get("email") or ""
            contact.voice = r.get("telefono") or ""
            contact.role = r.get("rol") or ""
            if r.get("direccion") or r.get("ciudad"):
                address = QgsAbstractMetadataBase.Address()
                address.type = "postal"
                address.address = r.get("direccion") or ""
                address.city = r.get("ciudad") or ""
                address.administrativeArea = r.get("region") or ""
                address.postalCode = r.get("codigo_postal") or ""
                address.country = "Chile"
                contact.addresses = [address]
            md.setContacts([contact])

        crs = QgsCoordinateReferenceSystem(meta.get("crs") or "EPSG:4326")
        md.setCrs(crs)
        bbox = meta.get("bbox")
        if bbox and len(bbox) == 4:
            spatial = QgsLayerMetadata.SpatialExtent()
            spatial.extentCrs = QgsCoordinateReferenceSystem("EPSG:4326")
            spatial.bounds = QgsBox3d(bbox[0], bbox[1], 0, bbox[2], bbox[3], 0)
            extent = QgsLayerMetadata.Extent()
            extent.setSpatialExtents([spatial])
            md.setExtent(extent)

        if layer.get("metadato_xml"):
            url = server + layer["metadato_xml"]
            md.addLink(QgsAbstractMetadataBase.Link(
                "Metadato ISO 19115-3 (ISO 19115-1)", "ISO 19115-3", url + "?f=iso19115-3"))
            md.addLink(QgsAbstractMetadataBase.Link(
                "Metadato ISO 19139 (ISO 19115)", "ISO 19139", url + "?f=iso19139"))

        qgs_layer.setMetadata(md)
    except Exception as err:  # Los metadatos nunca deben impedir cargar la capa.
        QgsMessageLog.logMessage("No se pudieron aplicar los metadatos: {}".format(err), "Nomade", Qgis.MessageLevel.Warning)
