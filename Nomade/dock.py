"""Panel lateral de Nomade: inicio de sesión y catálogo de capas."""

import configparser
import os
from datetime import datetime, timedelta, timezone

from qgis.PyQt.QtCore import Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QApplication, QComboBox, QDockWidget, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .layout import FORMATS as LAYOUT_FORMATS

ICON = os.path.join(os.path.dirname(__file__), "icon.svg")
FLAG = os.path.join(os.path.dirname(__file__), "flag.svg")


def _metadata(clave):
    """Lee un campo de metadata.txt, la única fuente de la versión del plugin."""
    meta = configparser.ConfigParser(interpolation=None)
    meta.read(os.path.join(os.path.dirname(__file__), "metadata.txt"), encoding="utf-8")
    return meta.get("general", clave, fallback="")


VERSION = _metadata("version")
# Año de publicación de la versión actual, para la cita. Actualizarlo al publicar en un año nuevo.
ANIO_VERSION = 2026
TYPE_LABELS = {"geojson": "Vectorial", "xyz": "Mapa base", "wms": "WMS",
               "arcgis-feature": "ArcGIS vectorial", "arcgis-map": "ArcGIS mapa"}
# Grupos del catálogo, en el orden en que se muestran. La categoría de cada capa es el subgrupo.
# Los filtros por territorio y ámbito están en el portal master; aquí manda la licencia.
GROUPS = [("base", "Mapas base"), ("transversal", "Transversal"), ("urbano", "Urbano"), ("rural", "Rural"),
          ("ambiental", "Medio ambiente"), ("riesgos", "Riesgos"), ("servidores", "Servidores públicos"),
          ("ocuc", "OCUC · Gratis")]
# Grupos de servidores 0.6.0.
OLD_GROUPS = {"nacional": "transversal", "regional": "urbano", "comunal": "urbano"}
PERFIL_AUTOR = "https://dannlebeau.github.io/ownroute.github.io/"
PERFIL_EMPRESA = "https://www.geopolis.cl"


def citation(italic=False):
    """Referencia del plugin en formato APA 7 (software), con la versión de metadata.txt."""
    title = "<i>Nomade</i>" if italic else "Nomade"
    return "LeBeau, D. ({}). {} (Versión {}) [Complemento de QGIS]. Geopolis. {}".format(
        ANIO_VERSION, title, VERSION, PERFIL_EMPRESA)


def layer_group(layer):
    """Grupo de una capa; los servidores anteriores a los grupos no lo envían."""
    if layer.get("grupo"):
        return OLD_GROUPS.get(layer["grupo"], layer["grupo"])
    return {"xyz": "base", "wms": "servidores"}.get(layer.get("type"), "transversal")


def overlaps(a, b):
    """¿Comparten territorio dos listas de códigos CUT? None es todo Chile.

    Con los ceros a la izquierda, un territorio es prefijo de los que contiene (07 ⊃ 071 ⊃ 07103).
    """
    if not a or not b:
        return True
    return any(x.startswith(y) or y.startswith(x) for x in a for y in b)


def analysis_allowed(org):
    """El plan incluye el análisis territorial. Sin organización es un usuario master: lo ve todo."""
    return org is None or bool(org.get("analisis"))


def _plural(n, singular, plural):
    return "{} {}".format(n, singular if n == 1 else plural)


def license_status(expires_at, now=None):
    """Texto y color del tiempo de uso que le queda a la licencia, en días y horas.

    La licencia vale hasta el final del día de `expires_at`. El servidor compara
    fechas en UTC, así que el corte es a las 00:00 UTC del día siguiente.
    """
    if not expires_at:
        return "Licencia sin fecha de término", "#5f6368"
    try:
        end_day = datetime.strptime(expires_at[:10], "%Y-%m-%d") + timedelta(days=1)
    except ValueError:
        return None
    end = end_day.replace(tzinfo=timezone.utc)
    left = end - (now or datetime.now(timezone.utc))
    if left.total_seconds() <= 0:
        return "Licencia vencida el {}".format(expires_at[:10]), "#b3261e"
    days, hours = left.days, left.seconds // 3600
    if days == 0 and hours == 0:
        text = "Te queda menos de 1 hora de uso"
    else:
        partes = [_plural(days, "día", "días")] if days else []
        partes.append(_plural(hours, "hora", "horas"))
        verbo = "queda" if partes[0].startswith("1 ") else "quedan"
        text = "Te {} {} de uso".format(verbo, " y ".join(partes))
    color = "#b3261e" if days < 7 else "#b26a00" if days < 30 else "#1b7f3b"
    return text, color


def format_size(n_bytes):
    """Peso legible con coma decimal: 340 MB, 1,2 GB."""
    mb = n_bytes / 1024 ** 2
    if mb < 1:
        return "{} KB".format(max(1, round(n_bytes / 1024)))
    if mb < 1024:
        return "{} MB".format(("{:.0f}" if mb >= 10 else "{:.1f}").format(mb).replace(".", ","))
    return "{} GB".format("{:.1f}".format(mb / 1024).replace(".", ","))


def data_size_text(layers):
    """«Datos disponibles: 1,2 GB» con el peso de las capas propias para el territorio de la licencia.

    Suma el campo `peso` que manda el servidor (desde la 0.37.0). Sin ese campo, o si nada pesa, None.
    """
    pesos = [lyr.get("peso") for lyr in layers if isinstance(lyr.get("peso"), (int, float))]
    total = sum(pesos)
    if not total:
        return None
    return "Datos disponibles: {}".format(format_size(total))


class VahaGISDock(QDockWidget):
    login_requested = pyqtSignal(str, str, str)
    logout_requested = pyqtSignal()
    refresh_requested = pyqtSignal()
    layer_requested = pyqtSignal(dict)
    layout_requested = pyqtSignal(str, str)
    analysis_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__("Nomade", parent)
        self.setObjectName("VahaGISDock")
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_login())
        self.stack.addWidget(self._build_catalog())
        self.setWidget(self.stack)

    # --- vistas ---

    def _build_login(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        header = QLabel()
        header.setPixmap(QIcon(ICON).pixmap(72, 72))
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(header)
        title = QLabel("<h2 style='margin:0'>Nomade</h2>")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        chile = QHBoxLayout()
        chile.addStretch()
        flag = QLabel()
        flag.setPixmap(QIcon(FLAG).pixmap(21, 14))
        chile.addWidget(flag)
        chile.addWidget(QLabel("Datos territoriales de Chile"))
        chile.addStretch()
        layout.addLayout(chile)
        intro = QLabel("Ingresa con tu cuenta Nomade para acceder al catálogo de capas, "
                       "con metadatos ISO 19115 y disponibles también sin conexión.")
        intro.setWordWrap(True)
        intro.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(intro)

        form = QFormLayout()
        self.server_edit = QLineEdit()
        self.email_edit = QLineEdit()
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.returnPressed.connect(self._emit_login)
        form.addRow("Servidor", self.server_edit)
        form.addRow("Correo", self.email_edit)
        form.addRow("Contraseña", self.password_edit)
        layout.addLayout(form)

        self.login_button = QPushButton("Ingresar")
        self.login_button.clicked.connect(self._emit_login)
        layout.addWidget(self.login_button)

        self.login_message = QLabel()
        self.login_message.setWordWrap(True)
        self.login_message.setStyleSheet("color: #b3261e;")
        layout.addWidget(self.login_message)
        layout.addStretch()
        layout.addWidget(self._credits())
        return page

    @staticmethod
    def _credits():
        """Pie del panel: autoría y, debajo, cómo citar el plugin."""
        label = QLabel(
            "Nomade {} · <a href='{}'>Dann LeBeau</a> by <a href='{}'>Geopolis</a>".format(
                VERSION, PERFIL_AUTOR, PERFIL_EMPRESA))
        label.setOpenExternalLinks(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet("color: #6b7280; font-size: 10px;")

        # El enlace "Copiar" no abre nada: copia la cita en texto plano al portapapeles.
        cite = QLabel("Cómo citar: {} · <a href='copiar'>Copiar</a>".format(citation(italic=True)))
        cite.setWordWrap(True)
        cite.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        cite.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cite.setStyleSheet("color: #6b7280; font-size: 10px;")
        cite.setToolTip("Referencia en formato APA 7.")
        cite.linkActivated.connect(lambda _link: QApplication.clipboard().setText(citation()))

        footer = QWidget()
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(0, 0, 0, 0)
        footer_layout.setSpacing(2)
        footer_layout.addWidget(label)
        footer_layout.addWidget(cite)
        return footer

    def _build_catalog(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        header = QHBoxLayout()
        flag = QLabel()
        flag.setPixmap(QIcon(ICON).pixmap(28, 28))
        header.addWidget(flag)
        header.addWidget(QLabel("<b style='font-size:14px'>Nomade</b>"))
        chile = QLabel()
        chile.setPixmap(QIcon(FLAG).pixmap(18, 12))
        header.addWidget(chile)
        header.addWidget(QLabel("Chile"))
        header.addStretch()
        layout.addLayout(header)
        self._expires_at = None
        self._has_org = False
        # El tiempo restante se recalcula solo, cada minuto (por si QGIS queda abierto).
        self._license_timer = QTimer(self)
        self._license_timer.setInterval(60 * 1000)
        self._license_timer.timeout.connect(self._update_license)

        self.offline_label = QLabel()
        self.offline_label.setWordWrap(True)
        self.offline_label.setStyleSheet(
            "background:#fff3dc; color:#7a4d00; border:1px solid #f2b84b; border-radius:6px; padding:6px;")
        self.offline_label.hide()
        layout.addWidget(self.offline_label)

        self.account_label = QLabel()
        self.account_label.setWordWrap(True)
        layout.addWidget(self.account_label)
        # Peso de los datos propios del catálogo para el territorio de la licencia, sobre el tiempo de uso.
        self.data_label = QLabel()
        self.data_label.setToolTip(
            "Peso de las capas GeoJSON de Nomade para el territorio de tu licencia. "
            "No incluye los mapas base ni los servicios externos.")
        self.data_label.hide()
        layout.addWidget(self.data_label)
        # Tiempo de uso que le queda a la licencia, bajo el nombre del plan.
        self.license_label = QLabel()
        self.license_label.hide()
        layout.addWidget(self.license_label)

        self.territorios = None
        self.catalog = []  # capas del catálogo vigente (para el mapa base por defecto)
        self.license = None
        self._names = {}
        self._unavailable = set()

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Buscar capa…")
        self.search_edit.textChanged.connect(self._apply_filters)
        layout.addWidget(self.search_edit)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Capa", "Tipo"])
        self.tree.setColumnWidth(0, 220)
        self.tree.itemDoubleClicked.connect(self._emit_layer)
        layout.addWidget(self.tree)

        buttons = QHBoxLayout()
        add = QPushButton("Agregar al mapa")
        add.clicked.connect(lambda: self._emit_layer(self.tree.currentItem()))
        refresh = QPushButton("Actualizar")
        refresh.clicked.connect(self.refresh_requested.emit)
        logout = QPushButton("Salir")
        logout.clicked.connect(self.logout_requested.emit)
        buttons.addWidget(add)
        buttons.addWidget(refresh)
        buttons.addWidget(logout)
        layout.addLayout(buttons)

        # Análisis territorial (clusters, zonas calientes, densidad): solo en los planes que lo incluyen.
        self.analysis_button = QPushButton("Análisis territorial…")
        self.analysis_button.setToolTip("K-means, DBSCAN, zonas calientes (Gi*), densidad y vecino más próximo "
                                        "sobre las capas del mapa.")
        self.analysis_button.clicked.connect(self.analysis_requested.emit)
        self.analysis_button.hide()
        layout.addWidget(self.analysis_button)

        # Lámina con la vista actual: norte, leyenda, escala, fuentes y autor.
        sheet = QHBoxLayout()
        self.format_combo = QComboBox()
        for size, orientation in LAYOUT_FORMATS:
            self.format_combo.addItem("{} {}".format(size, orientation), (size, orientation))
        sheet_button = QPushButton("Crear lámina")
        sheet_button.setToolTip("Diseño de impresión con la vista actual del mapa, el norte, la leyenda, la escala, "
                                "las fuentes de datos y cartográfica y tu nombre como autor.")
        sheet_button.clicked.connect(lambda: self.layout_requested.emit(*self.format_combo.currentData()))
        sheet.addWidget(QLabel("Lámina"))
        sheet.addWidget(self.format_combo, 1)
        sheet.addWidget(sheet_button)
        layout.addLayout(sheet)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        layout.addWidget(self._credits())
        return page

    # --- territorio: el de la licencia (los filtros por región, provincia y comuna están en el portal) ---

    def set_territorios(self, data):
        """Recibe la DPA del servidor (regiones, provincias y comunas con su recuadro)."""
        self.territorios = data if data and data.get("regiones") else None
        self._names = {}
        if self.territorios:
            for nivel in ("regiones", "provincias", "comunas"):
                for t in self.territorios[nivel]:
                    self._names[t["cut"]] = t

    def selection(self):
        """Territorio de la licencia como lista de códigos CUT; None = todo Chile."""
        return list(self.license) if self.license else None

    def selection_label(self):
        sel = self.selection()
        if not sel:
            return "todo Chile"
        return ", ".join(self._names.get(c, {}).get("nombre", c) for c in sel)

    def selection_bbox(self):
        """Recuadro [oeste, sur, este, norte] del territorio elegido, o None."""
        boxes = [self._names[c]["bbox"] for c in (self.selection() or []) if c in self._names]
        if not boxes:
            return None
        return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]

    # --- estado ---

    def show_login(self, server, email="", message=""):
        self.server_edit.setText(server)
        if email:
            self.email_edit.setText(email)
        self.password_edit.clear()
        self.login_message.setText(message)
        self.login_button.setEnabled(True)
        self.stack.setCurrentIndex(0)

    def set_busy(self, busy):
        self.login_button.setEnabled(not busy)
        self.login_button.setText("Conectando…" if busy else "Ingresar")

    def show_catalog(self, user, org, layers, offline_note=None, unavailable=()):
        org_text = ""
        if org:
            org_text = "<br>{} · plan {}".format(org["name"], org.get("plan_name") or org["plan"])
        self.account_label.setText("<b>{}</b>{}".format(user["name"], org_text))
        self._has_org = bool(org)
        self._expires_at = (org or {}).get("expires_at")
        self._update_license()
        self.offline_label.setText(offline_note or "")
        self.offline_label.setVisible(bool(offline_note))
        self.license = (org or {}).get("territorio") or None
        self.analysis_button.setVisible(analysis_allowed(org))

        self.catalog = list(layers)
        data_text = data_size_text(self.catalog)
        self.data_label.setText(data_text or "")
        self.data_label.setVisible(bool(data_text))
        self.tree.clear()
        tops, subs = {}, {}
        labels = dict(GROUPS)
        order = [key for key, _ in GROUPS]
        for layer in sorted(layers, key=lambda lyr: (order.index(layer_group(lyr)) if layer_group(lyr) in order else 99,
                                                     lyr["category"], not lyr.get("predeterminado"), lyr["name"])):
            key = layer_group(layer)
            top = tops.get(key)
            if top is None:
                top = QTreeWidgetItem(self.tree, [labels.get(key, key.capitalize())])
                top.setFlags(Qt.ItemFlag.ItemIsEnabled)
                font = top.font(0)
                font.setBold(True)
                top.setFont(0, font)
                # Mapas base y servidores parten cerrados: son listas largas y no dependen del territorio.
                top.setExpanded(key not in ("base", "servidores", "ocuc"))
                tops[key] = top
            group = subs.get((key, layer["category"]))
            if group is None and layer["category"] == top.text(0):
                group = subs[(key, layer["category"])] = top  # sin subgrupo repetido («Mapas base › Mapas base»)
            if group is None:
                group = QTreeWidgetItem(top, [layer["category"]])
                group.setFlags(Qt.ItemFlag.ItemIsEnabled)
                group.setExpanded(key not in ("servidores", "ocuc"))  # ministerios y temas del OCUC: son muchos
                subs[(key, layer["category"])] = group
            item = QTreeWidgetItem(group, [layer["name"], TYPE_LABELS.get(layer["type"], layer["type"])])
            item.setData(0, Qt.ItemDataRole.UserRole, layer)
            tooltip = layer.get("description") or layer["name"]
            if layer.get("attribution"):
                tooltip += "\nFuente: " + layer["attribution"]
            if layer.get("filtrada"):
                tooltip += "\nIncluye solo los datos del territorio de tu licencia."
            if layer.get("externo"):
                tooltip += "\nServicio externo: su disponibilidad depende del organismo que lo publica."
            if layer.get("territorio"):
                tooltip += "\nTerritorio: " + ", ".join(self._names.get(c, {}).get("nombre", c) for c in layer["territorio"])
            if layer["id"] in unavailable:
                item.setDisabled(True)
                tooltip += "\nNo disponible sin conexión: nunca se descargó en este equipo."
            item.setToolTip(0, tooltip)
        self._unavailable = set(unavailable)
        self._apply_filters()
        self.stack.setCurrentIndex(1)

    def set_status(self, text):
        self.status_label.setText(text)

    # --- eventos ---

    def _emit_login(self):
        self.login_requested.emit(
            self.server_edit.text().strip(), self.email_edit.text().strip(), self.password_edit.text(),
        )

    def _emit_layer(self, item):
        layer = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if layer:
            self.layer_requested.emit(layer)
        else:
            self.set_status("Selecciona una capa del catálogo.")

    def _update_license(self):
        status = license_status(self._expires_at) if self._has_org else None
        if not status:
            self.license_label.hide()
            self._license_timer.stop()
            return
        text, color = status
        if self._expires_at and not text.startswith("Licencia vencida"):
            text += " · hasta el {}".format(self._expires_at[:10])
        self.license_label.setText(text)
        self.license_label.setToolTip(
            "Tiempo de uso que le queda a la licencia de tu organización. Se actualiza cada minuto.")
        self.license_label.setStyleSheet("color:{}; font-weight:bold;".format(color))
        self.license_label.show()
        if self._expires_at:
            self._license_timer.start()
        else:
            self._license_timer.stop()

    def _apply_filters(self, *_):
        """Muestra solo las capas que coinciden con el texto buscado y tocan el territorio de la licencia."""
        text = self.search_edit.text().lower()
        selection = self.selection()

        def layer_visible(layer):
            return overlaps(layer.get("territorio"), selection)

        def walk(item, parent_match):
            match = parent_match or text in item.text(0).lower()
            layer = item.data(0, Qt.ItemDataRole.UserRole)
            if layer:
                shown = bool(match and layer_visible(layer))
                item.setHidden(not shown)
                return int(shown and layer["id"] not in self._unavailable)
            visible = 0
            any_shown = False
            for k in range(item.childCount()):
                visible += walk(item.child(k), match)
                any_shown = any_shown or not item.child(k).isHidden()
            item.setHidden(not any_shown)
            if text and any_shown:
                item.setExpanded(True)
            return visible

        total = sum(walk(self.tree.topLevelItem(i), False) for i in range(self.tree.topLevelItemCount()))
        where = " para {}".format(self.selection_label()) if selection else ""
        self.status_label.setText("{} capas disponibles{}. Doble clic para agregar al mapa.".format(total, where))

    _filter = _apply_filters  # nombre anterior
