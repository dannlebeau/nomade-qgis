"""Punto de entrada del plugin Nomade para QGIS."""

import os
from urllib.parse import quote

from qgis.core import (
    Qgis, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsMapLayerType, QgsProject, QgsRasterLayer,
    QgsRectangle, QgsVectorLayer,
)
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QApplication

from .api import ApiError, VahaGISClient
from .branding import Branding
from .dock import ICON, VERSION, VahaGISDock, analysis_allowed, layer_group
from .layout import build_layout, is_background, mark_layer, set_attribution
from .metadata import apply_metadata
from . import offline

USAGE_FLUSH_MS = 60_000


def xyz_layer(layer, name):
    uri = "type=xyz&url={}&zmin=0&zmax=19".format(quote(layer["source"], safe=":/"))
    return QgsRasterLayer(uri, name, "wms")


class VahaGISPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.client = VahaGISClient()
        self.dock = None
        self.action = None
        self.branding = Branding(iface)
        self.offline_mode = False
        self._limites = set()  # límites del territorio ya descargados en esta sesión
        # Eventos que no alcanzaron a enviarse en la sesión anterior.
        self.pending_events = offline.take_events()
        self.flush_timer = QTimer()
        self.flush_timer.setInterval(USAGE_FLUSH_MS)
        self.flush_timer.timeout.connect(self.flush_usage)

    # --- ciclo de vida ---

    def initGui(self):
        self.action = QAction(QIcon(ICON), "Nomade", self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.toggled.connect(self._toggle_dock)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToWebMenu("Nomade", self.action)

        self.dock = VahaGISDock(self.iface.mainWindow())
        self.dock.login_requested.connect(self.login)
        self.dock.logout_requested.connect(self.logout)
        self.dock.refresh_requested.connect(self.load_catalog)
        self.dock.layer_requested.connect(self.add_layer)
        self.dock.layout_requested.connect(self.create_layout)
        self.dock.analysis_requested.connect(self.open_analysis)
        self.dock.visibilityChanged.connect(self.action.setChecked)
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.branding.apply()

        self.flush_timer.start()
        if self.client.token:
            self.load_catalog(silent=True)
        else:
            self.dock.show_login(self.client.server, self._saved_email())

    def unload(self):
        self.flush_timer.stop()
        self.flush_usage()
        if self.pending_events:
            offline.save_events(self.pending_events)
        self._close_analysis()
        self.branding.restore()
        self.iface.removePluginWebMenu("Nomade", self.action)
        self.iface.removeToolBarIcon(self.action)
        if self.dock:
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None

    def _toggle_dock(self, checked):
        if self.dock:
            self.dock.setVisible(checked)

    def _saved_email(self):
        return self.client.settings.value("vahagis/email", "")

    # --- sesión ---

    def login(self, server, email, password):
        if not server or not email or not password:
            self.dock.show_login(server or self.client.server, email, "Completa servidor, correo y contraseña.")
            return
        self.client.server = server
        self.dock.set_busy(True)
        QApplication.processEvents()
        try:
            self.client.login(email, password, VERSION)
        except ApiError as err:
            self.dock.show_login(server, email, str(err))
            return
        finally:
            self.dock.set_busy(False)
        self.client.settings.setValue("vahagis/email", email)
        self.track("inicio_plugin")
        self.load_catalog()

    def logout(self):
        self.flush_usage()
        self.client.logout()
        self._dpa = None
        self.session = (None, None)
        self._close_analysis()
        offline.clear()
        self.offline_mode = False
        self.branding.set_session(None, None)
        self.dock.show_login(self.client.server, self._saved_email())

    def _session_closed(self, err):
        """Otro ingreso con el mismo usuario, o el administrador, cerró esta sesión.

        Vuelve al inicio de sesión con el aviso del servidor y borra lo guardado para el modo sin
        conexión: si no, la cuenta compartida seguiría sirviendo sin conexión en el equipo desplazado.
        """
        self.client.logout()
        offline.clear()
        self._dpa = None
        self.session = (None, None)
        self._close_analysis()
        self.offline_mode = False
        self.branding.set_session(None, None)
        self.dock.show_login(self.client.server, self._saved_email(), str(err))
        self._message(str(err), Qgis.MessageLevel.Warning)

    def load_catalog(self, silent=False):
        try:
            me = self.client.me()
            layers = self.client.layers()
        except ApiError as err:
            if err.status is None:
                # Sin conexión con el servidor: se usa lo guardado, si el plazo del plan sigue vigente.
                self._open_offline(str(err))
                return
            if err.sesion_cerrada:
                self._session_closed(err)
                return
            message = "" if silent and err.status == 401 else str(err)
            if err.status in (401, 403):
                self.client.logout()
            if err.status == 403:
                offline.clear()  # Licencia suspendida o vencida: no se permite seguir sin conexión.
            self.branding.set_session(None, None)
            self.dock.show_login(self.client.server, self._saved_email(), message)
            return
        self.offline_mode = False
        territorios = self._territorios()
        offline.save(self.client.server, me["user"], me.get("org"), layers, territorios)
        self.dock.set_territorios(territorios)
        if silent:
            self.track("inicio_plugin")
        self.flush_usage()
        self.branding.set_session(me["user"], me.get("org"))
        self.session = (me["user"], me.get("org"))
        self.dock.show_catalog(me["user"], me.get("org"), layers)

    def _open_offline(self, connection_error):
        data, reason = offline.load(self.client.server)
        if not data:
            self.branding.set_session(None, None)
            self.dock.show_login(self.client.server, self._saved_email(), "{}\n{}".format(connection_error, reason))
            return
        self.offline_mode = True
        unavailable = {lyr["id"] for lyr in data["layers"] if lyr["type"] == "geojson" and not offline.has_layer(lyr["id"])}
        note = ("Modo sin conexión: el servidor no responde. Puedes usar las capas ya descargadas "
                "hasta el {} ({} días). Presiona «Actualizar» para reconectar.").format(
                    data["valid_until"].strftime("%d-%m-%Y"), data["days_left"])
        self.branding.set_session(data["user"], data.get("org"), offline=True)
        self.dock.set_territorios(data.get("territorios"))
        self.session = (data["user"], data.get("org"))
        self.dock.show_catalog(data["user"], data.get("org"), data["layers"], offline_note=note, unavailable=unavailable)
        self.track("inicio_sin_conexion")

    def _territorios(self):
        """DPA para los filtros; se pide una vez por sesión. None si el servidor no la ofrece."""
        if getattr(self, "_dpa", None) is None:
            try:
                self._dpa = self.client.territorios()
            except ApiError:
                self._dpa = None
        return self._dpa

    # --- capas ---

    def add_layer(self, layer):
        selection = self.dock.selection()
        # Los servicios externos (menos los mapas base) se recortan al límite del territorio de la licencia.
        limite = self._limite(selection, layer) if selection and layer.get("externo") and layer["type"] != "xyz" else None
        # Nombre con el territorio cuando la capa llega recortada a él.
        clipped = bool(selection) and (layer.get("recortable") or layer["type"] == "arcgis-feature" or bool(limite))
        name = "{} · {}".format(layer["name"], self.dock.selection_label()) if clipped else layer["name"]
        had_layers = bool(QgsProject.instance().mapLayers())
        try:
            if layer["type"] == "geojson":
                qgs_layer = self._load_geojson(layer, selection if layer.get("recortable") else None, name)
            elif layer["type"] == "xyz":
                qgs_layer = xyz_layer(layer, name)
            elif layer["type"] == "arcgis-feature":
                qgs_layer = self._load_arcgis_feature(layer, name)
                if limite and qgs_layer.isValid():
                    qgs_layer = self._clip_vector(layer, qgs_layer, limite, selection, name)
                    if qgs_layer is None:
                        return
            elif layer["type"] == "arcgis-map" and len(layer.get("subcapas") or []) > 1:
                self._add_arcgis_sublayers(layer, name, limite, had_layers, selection)
                return
            elif layer["type"] == "arcgis-map":
                # Con una subcapa se pide solo esa: muchos servicios traen las subcapas apagadas y el servicio
                # completo se vería en blanco.
                sub = (layer.get("subcapas") or [None])[0]
                qgs_layer = self._arcgis_map(layer, sub, name)
            else:
                qgs_layer = QgsRasterLayer(layer["source"], name, "wms")
        except ApiError as err:
            if err.sesion_cerrada:
                self._session_closed(err)
                return
            self._message("No se pudo cargar «{}»: {}".format(name, err), Qgis.MessageLevel.Warning)
            return

        if not qgs_layer.isValid():
            if layer.get("externo"):
                self._message("«{}» es un servicio externo de {} y no respondió. No depende de Nomade: "
                              "inténtalo más tarde.".format(layer["name"], layer.get("attribution") or "otro organismo"),
                              Qgis.MessageLevel.Warning)
            else:
                self._message("La capa «{}» no es válida.".format(name), Qgis.MessageLevel.Warning)
            return
        if layer.get("attribution"):
            set_attribution(qgs_layer, layer["attribution"])
        # La lámina reconoce sus fuentes por esta marca: «vía [servicio]» o imagen de fondo.
        mark_layer(qgs_layer, layer, background=layer_group(layer) == "base")
        apply_metadata(qgs_layer, layer, self.client.server)
        self._apply_style(qgs_layer, layer, name)
        if limite and qgs_layer.type() == QgsMapLayerType.RasterLayer:
            self._add_masked(qgs_layer, limite, name)
        else:
            QgsProject.instance().addMapLayer(qgs_layer)
        if not had_layers and layer_group(layer) != "base":
            self._add_default_base()
        if selection and not had_layers:
            self._add_lupa(selection)
            self.zoom_to(selection)  # primera capa del proyecto: se parte mirando el territorio
        self.dock.set_status("Capa «{}» agregada.".format(name))
        self.track("capa_cargada", name)

    def _apply_style(self, qgs_layer, layer, name):
        """Aplica el estilo con que el servidor publica la capa (QML), si tiene uno.

        Queda en la caché para abrirla igual sin conexión. El estilo es un extra: si no se puede traer o
        aplicar, la capa se agrega de todos modos con el símbolo que elija QGIS.
        """
        if not layer.get("estilo"):
            return
        path = offline.estilo_path(layer["id"])
        try:
            if not self.offline_mode:
                content = self.client.download(layer["estilo"])
                with open(path, "wb") as fh:
                    fh.write(content)
            if not os.path.exists(path):
                return
            _, ok = qgs_layer.loadNamedStyle(path)
        except ApiError as err:
            if not os.path.exists(path):
                self._message("«{}» se cargó sin su estilo: {}".format(name, err))
            return
        except OSError as err:
            self._message("«{}» se cargó sin su estilo: {}".format(name, err))
            return
        if not ok:
            self._message("«{}» se cargó sin su estilo: QGIS no pudo aplicarlo.".format(name))

    @staticmethod
    def _arcgis_map(layer, sub, name):
        """Imagen de un MapServer: el servicio completo o solo la subcapa «sub» ({"id", "nombre"})."""
        uri = "url='{}'".format(layer["source"].rstrip("/"))
        if sub is not None:
            uri += " layer='{}'".format(sub["id"])
        return QgsRasterLayer(uri + " format='PNG32'", name, "arcgismapserver")

    def _add_arcgis_sublayers(self, layer, name, limite, had_layers, selection):
        """MapServer con varias subcapas con datos en el territorio: una capa por subcapa, en un grupo
        (recortado al límite si lo hay). QGIS no dibuja varias subcapas en una sola capa."""
        capas = []
        for sub in layer["subcapas"]:
            qgs_layer = self._arcgis_map(layer, sub, sub["nombre"])
            if not qgs_layer.isValid():
                continue
            if layer.get("attribution"):
                set_attribution(qgs_layer, layer["attribution"])
            mark_layer(qgs_layer, layer, background=False)
            apply_metadata(qgs_layer, layer, self.client.server)
            capas.append(qgs_layer)
        if not capas:
            self._message("«{}» es un servicio externo de {} y no respondió. No depende de Nomade: "
                          "inténtalo más tarde.".format(layer["name"], layer.get("attribution") or "otro organismo"),
                          Qgis.MessageLevel.Warning)
            return
        project = QgsProject.instance()
        if limite:
            self._add_masked(capas, limite, name)
        else:
            group = project.layerTreeRoot().insertGroup(0, name)
            for c in capas:
                project.addMapLayer(c, False)
                group.addLayer(c)
        if not had_layers:
            self._add_default_base()
        if selection and not had_layers:
            self._add_lupa(selection)
            self.zoom_to(selection)
        self.dock.set_status("Capa «{}» agregada ({} subcapas).".format(name, len(capas)))
        self.track("capa_cargada", name)

    def _add_lupa(self, selection):
        """Primera capa de un proyecto con territorio: «efecto lupa» justo encima de los mapas base.

        Lo de fuera del territorio queda atenuado y el territorio se ve nítido, con su borde."""
        from . import recorte
        limite = self._limite(selection, {"name": "Efecto lupa"})
        if not limite:
            return
        try:
            capa = recorte.lupa(limite, "Lupa · {}".format(self.dock.selection_label()))
        except recorte.RecorteError:
            return  # la lupa es un extra: sin límite legible, el proyecto sigue sin ella
        project = QgsProject.instance()
        project.addMapLayer(capa, False)
        root = project.layerTreeRoot()
        hijos = root.children()
        # Encima del primer mapa base (de arriba hacia abajo); si no hay, al fondo.
        pos = next((i for i, n in enumerate(hijos)
                    if hasattr(n, "layer") and n.layer() is not None and is_background(n.layer())), len(hijos))
        root.insertLayer(pos, capa)

    def _add_default_base(self):
        """Primera capa del proyecto: pone debajo el mapa base por defecto del catálogo (OpenStreetMap)."""
        base = next((lyr for lyr in self.dock.catalog if lyr.get("predeterminado")), None)
        if base is None or self.offline_mode:
            return
        qgs_layer = xyz_layer(base, base["name"])
        if not qgs_layer.isValid():
            return  # el mapa base es un extra: si no responde, el proyecto sigue sin él
        if base.get("attribution"):
            set_attribution(qgs_layer, base["attribution"])
        mark_layer(qgs_layer, base, background=True)
        apply_metadata(qgs_layer, base, self.client.server)
        project = QgsProject.instance()
        project.addMapLayer(qgs_layer, False)
        root = project.layerTreeRoot()
        root.insertLayer(len(root.children()), qgs_layer)  # al fondo

    def _load_geojson(self, layer, territorio, name):
        """Descarga la capa; si es recortable y hay territorio elegido, el servidor entrega solo ese recorte."""
        path = offline.layer_path(layer["id"], territorio)
        if self.offline_mode:
            if not os.path.exists(path):
                raise ApiError("esta capa nunca se descargó en este equipo para este territorio; "
                               "necesitas conexión para obtenerla.")
            self.dock.set_status("Capa «{}» cargada desde la copia local (sin conexión).".format(name))
            return QgsVectorLayer(path, name, "ogr")
        self.dock.set_status("Descargando «{}»…".format(name))
        QApplication.processEvents()
        source = layer["source"]
        if territorio:
            source += "?territorio=" + ",".join(territorio)
        try:
            content = self.client.download(source)
        except ApiError as err:
            # Si el servidor se cayó durante la sesión, se usa la copia local si existe.
            if err.status is None and os.path.exists(path):
                self._message("Sin conexión: se cargó la última copia descargada de «{}».".format(name))
                return QgsVectorLayer(path, name, "ogr")
            raise
        with open(path, "wb") as fh:
            fh.write(content)
        return QgsVectorLayer(path, name, "ogr")

    def _limite(self, selection, layer):
        """Ruta local del límite del territorio (GeoJSON), o None si no se pudo obtener.

        Se descarga una vez por sesión y queda en la caché para usarlo sin conexión.
        """
        path = offline.limite_path(selection)
        if not self.offline_mode and path not in self._limites:
            try:
                content = self.client.download("/api/territorios/limite?territorio=" + ",".join(selection))
                with open(path, "wb") as fh:
                    fh.write(content)
                self._limites.add(path)
            except ApiError as err:
                if not os.path.exists(path):
                    self._message("«{}» se cargó sin recortar: no se pudo obtener el límite de {} ({})."
                                  .format(layer["name"], self.dock.selection_label(), err), Qgis.MessageLevel.Warning)
                    return None
        return path if os.path.exists(path) else None

    def _clip_vector(self, layer, qgs_layer, limite, selection, name):
        """Copia local con solo las entidades del servicio que caen en el territorio; None si no hay ninguna."""
        from . import recorte
        self.dock.set_status("Recortando «{}» a {}…".format(layer["name"], self.dock.selection_label()))
        QApplication.processEvents()
        path = offline.servicio_path(layer["id"], selection)
        try:
            n = recorte.recortar_vectorial(qgs_layer, recorte.limite_geometria(limite), path, QgsProject.instance())
        except Exception as err:  # el servicio puede cortar la conexión a mitad de la lectura
            self._message("«{}» se cargó sin recortar al límite (solo a su recuadro): {}".format(layer["name"], err),
                          Qgis.MessageLevel.Warning)
            return qgs_layer
        if n == 0:
            self._message("«{}» no tiene entidades en {}: no se agregó.".format(layer["name"], self.dock.selection_label()))
            return None
        return QgsVectorLayer(path, name, "ogr")

    def _add_masked(self, qgs_layer, limite, name):
        """Imagen de un servicio recortada a la vista: grupo con la máscara del límite encima."""
        from . import recorte
        project = QgsProject.instance()

        def sin_recorte():
            if isinstance(qgs_layer, list):  # varias subcapas: en un grupo simple
                group = project.layerTreeRoot().insertGroup(0, name)
                for c in qgs_layer:
                    project.addMapLayer(c, False)
                    group.addLayer(c)
            else:
                project.addMapLayer(qgs_layer)

        if not recorte.puede_enmascarar():
            self._message("Esta versión de QGIS no permite recortar «{}» al límite (requiere QGIS 3.24 o superior)."
                          .format(name))
            sin_recorte()
            return
        try:
            mask = recorte.mascara(limite, "Recorte · {}".format(self.dock.selection_label()))
        except recorte.RecorteError as err:
            self._message("«{}» se cargó sin recortar: {}.".format(name, err), Qgis.MessageLevel.Warning)
            sin_recorte()
            return
        recorte.agregar_enmascarada(project, qgs_layer, mask, name)

    def _load_arcgis_feature(self, layer, name):
        """FeatureServer: con territorio elegido se piden solo las entidades de su recuadro.

        El proveedor de QGIS espera el bbox en el CRS del servicio, que se conoce al abrirlo.
        """
        uri = "url='{}'".format(layer["source"].rstrip("/"))
        qgs_layer = QgsVectorLayer(uri, name, "arcgisfeatureserver")
        bbox = self.dock.selection_bbox()
        if not bbox or not qgs_layer.isValid():
            return qgs_layer
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        transform = QgsCoordinateTransform(wgs84, qgs_layer.crs(), QgsProject.instance())
        r = transform.transformBoundingBox(QgsRectangle(*bbox))
        clipped = "{} bbox='{},{},{},{}'".format(uri, r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum())
        return QgsVectorLayer(clipped, name, "arcgisfeatureserver")

    def create_layout(self, size, orientation):
        """Crea la lámina con la vista actual, la agrega al proyecto y la abre en el diseñador."""
        project = QgsProject.instance()
        if not any(n.isVisible() for n in project.layerTreeRoot().findLayers()):
            self._message("Agrega al menos una capa visible antes de crear la lámina.", Qgis.MessageLevel.Warning)
            return
        user, org = getattr(self, "session", (None, None))
        author = (user or {}).get("name") or ""
        if (org or {}).get("name"):
            author = "{} ({})".format(author, org["name"]) if author else org["name"]
        manager = project.layoutManager()
        base = "Nomade · {} · {} {}".format(self.dock.selection_label(), size, orientation)
        title, n = base, 2
        while manager.layoutByName(title):
            title, n = "{} ({})".format(base, n), n + 1
        layout = build_layout(project, self.iface.mapCanvas(), size, orientation, author, title)
        manager.addLayout(layout)
        self.iface.openLayoutDesigner(layout)
        self.dock.set_status("Lámina «{}» creada: retócala en el diseñador.".format(title))
        self.track("lamina_creada", "{} {}".format(size, orientation))

    def open_analysis(self):
        """Ventana de análisis territorial; el permiso viene del plan de la organización (/api/me)."""
        user, org = getattr(self, "session", (None, None))
        if user is None or not analysis_allowed(org):
            self._message("El análisis territorial está incluido en los planes Pro e Institucional.", Qgis.MessageLevel.Warning)
            return
        from .analisis_dialog import AnalisisDialog  # carga Processing solo cuando se usa
        if getattr(self, "analysis_dialog", None) is None:
            self.analysis_dialog = AnalisisDialog(self.iface.mainWindow(), on_done=self._analysis_done)
        self.analysis_dialog.show()
        self.analysis_dialog.raise_()

    def _close_analysis(self):
        if getattr(self, "analysis_dialog", None) is not None:
            self.analysis_dialog.close()
            self.analysis_dialog.deleteLater()
            self.analysis_dialog = None

    def _analysis_done(self, clave, layer, resumen):
        self.dock.set_status(resumen)
        self.track("herramienta", "Análisis: {}".format(clave))

    def zoom_to(self, selection):
        """Acerca el mapa al recuadro del territorio de la licencia."""
        bbox = self.dock.selection_bbox() if selection else None
        canvas = self.iface.mapCanvas()
        if not bbox or canvas is None:
            return
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        target = canvas.mapSettings().destinationCrs()
        transform = QgsCoordinateTransform(wgs84, target, QgsProject.instance())
        extent = transform.transformBoundingBox(QgsRectangle(*bbox))
        extent.scale(1.1)
        canvas.setExtent(extent)
        canvas.refresh()

    # --- registro de uso ---

    def track(self, event_type, detail=None):
        self.pending_events.append({"type": event_type, "detail": detail})

    def flush_usage(self):
        if not self.pending_events or not self.client.token or self.offline_mode:
            return
        events, self.pending_events = self.pending_events, []
        try:
            self.client.send_usage(events, VERSION)
        except ApiError:
            # Se reintenta en el siguiente ciclo sin acumular sin límite.
            self.pending_events = (events + self.pending_events)[-500:]

    def _message(self, text, level=Qgis.MessageLevel.Info):
        self.iface.messageBar().pushMessage("Nomade", text, level=level, duration=6)
