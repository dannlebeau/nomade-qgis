"""Identidad visual de Nomade dentro de QGIS: título, ícono de ventana y barra de estado."""

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QWidget

from .dock import ICON

TITLE_SUFFIX = " · Nomade Chile"


class Branding:
    def __init__(self, iface):
        self.iface = iface
        self.window = iface.mainWindow()
        self.original_icon = None
        self.status_widget = None
        self.status_text = None

    def apply(self):
        self.original_icon = self.window.windowIcon()
        self.window.setWindowIcon(QIcon(ICON))
        # QGIS reescribe el título al abrir o modificar proyectos; se vuelve a marcar cada vez.
        self.window.windowTitleChanged.connect(self._brand_title)
        self._brand_title(self.window.windowTitle())

        self.status_widget = QWidget()
        layout = QHBoxLayout(self.status_widget)
        layout.setContentsMargins(6, 0, 6, 0)
        flag = QLabel()
        flag.setPixmap(QIcon(ICON).pixmap(16, 16))
        self.status_text = QLabel()
        layout.addWidget(flag)
        layout.addWidget(self.status_text)
        self.iface.statusBarIface().addPermanentWidget(self.status_widget, 0)
        self.set_session(None, None)

    def set_session(self, user, org, offline=False):
        if not self.status_text:
            return
        if user:
            org_name = org["name"] if org else "Administración"
            suffix = " · sin conexión" if offline else ""
            self.status_text.setText("Nomade · {} · {}{}".format(user["name"], org_name, suffix))
        else:
            self.status_text.setText("Nomade · sin sesión")

    def restore(self):
        try:
            self.window.windowTitleChanged.disconnect(self._brand_title)
        except TypeError:
            pass
        title = self.window.windowTitle()
        if title.endswith(TITLE_SUFFIX):
            self.window.setWindowTitle(title[:-len(TITLE_SUFFIX)])
        if self.original_icon is not None:
            self.window.setWindowIcon(self.original_icon)
        if self.status_widget:
            self.iface.statusBarIface().removeWidget(self.status_widget)
            self.status_widget.deleteLater()
            self.status_widget = None
            self.status_text = None

    def _brand_title(self, title):
        if title and not title.endswith(TITLE_SUFFIX):
            self.window.setWindowTitle(title + TITLE_SUFFIX)
