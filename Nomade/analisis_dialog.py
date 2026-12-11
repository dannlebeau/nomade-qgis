"""Ventana del análisis territorial: elige capa, análisis y parámetros; el resultado se agrega al mapa."""

import traceback

from qgis.core import Qgis, QgsMapLayerProxyModel, QgsMessageLog, QgsProject
from qgis.gui import QgsMapLayerComboBox
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QPushButton, QSpinBox,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .analisis import ANALISIS, AnalisisError, ejecutar, sugerencias

AYUDA = {
    "kmeans": "Divide las entidades en N grupos según su cercanía. Sirve para zonificar (por ejemplo, sectores de "
              "atención). Siempre asigna cada entidad a un grupo.",
    "dbscan": "Busca concentraciones: puntos con al menos «mínimo» vecinos dentro de la distancia. Los puntos "
              "aislados quedan como ruido. No hay que fijar el número de grupos.",
    "hotspots": "Cuenta las entidades en una grilla de hexágonos y calcula Getis-Ord Gi*: marca dónde hay más "
                "(calientes) o menos (fríos) que lo esperable, con 90, 95 y 99 % de confianza.",
    "densidad": "Mapa de calor (kernel): suaviza la cantidad de entidades por superficie dentro del radio.",
    "vecino": "Compara la distancia media al vecino más próximo con la esperada al azar: dice si el patrón es "
              "agrupado, aleatorio o disperso. No crea capa.",
}


def _metros(maximo=1_000_000):
    box = QDoubleSpinBox()
    box.setRange(1, maximo)
    box.setDecimals(0)
    box.setSuffix(" m")
    box.setSingleStep(100)
    return box


class AnalisisDialog(QDialog):
    def __init__(self, parent=None, on_done=None):
        super().__init__(parent)
        self.setWindowTitle("Nomade · Análisis territorial")
        self.setMinimumWidth(440)
        self.on_done = on_done  # callback(clave, capa_resultado, resumen)

        self.layer_combo = QgsMapLayerComboBox()
        self.layer_combo.setFilters(QgsMapLayerProxyModel.Filter.VectorLayer)
        self.analisis_combo = QComboBox()
        for key, label in ANALISIS:
            self.analisis_combo.addItem(label, key)

        self.k = QSpinBox(); self.k.setRange(2, 50); self.k.setValue(5)
        self.eps = _metros(); self.min_size = QSpinBox(); self.min_size.setRange(2, 1000); self.min_size.setValue(5)
        self.celda = _metros(); self.banda = _metros(2_000_000)
        self.radio = _metros(); self.pixel = _metros(100_000)
        self.stack = QStackedWidget()
        self.pages = {}
        for key, fields in (("kmeans", [("Número de grupos", self.k)]),
                            ("dbscan", [("Distancia máxima", self.eps), ("Mínimo de entidades", self.min_size)]),
                            ("hotspots", [("Tamaño del hexágono", self.celda), ("Distancia de vecindad", self.banda)]),
                            ("densidad", [("Radio", self.radio), ("Tamaño del píxel", self.pixel)]),
                            ("vecino", [])):
            page = QWidget()
            form = QFormLayout(page)
            form.setContentsMargins(0, 0, 0, 0)
            for label, widget in fields:
                form.addRow(label, widget)
            self.pages[key] = self.stack.addWidget(page)

        self.ayuda = QLabel(); self.ayuda.setWordWrap(True); self.ayuda.setStyleSheet("color:#555;")
        self.proponer = QPushButton("Proponer valores para esta capa")
        self.proponer.clicked.connect(self._proponer)
        self.resultado = QLabel(); self.resultado.setWordWrap(True)
        self.resultado.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        buttons = QDialogButtonBox()
        self.run_button = buttons.addButton("Ejecutar", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cerrar", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.run)
        buttons.rejected.connect(self.reject)

        top = QFormLayout()
        top.addRow("Capa", self.layer_combo)
        top.addRow("Análisis", self.analisis_combo)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.ayuda)
        layout.addWidget(self.stack)
        layout.addWidget(self.proponer)
        layout.addWidget(self.resultado)
        layout.addWidget(buttons)

        self.analisis_combo.currentIndexChanged.connect(self._analisis_changed)
        self.layer_combo.layerChanged.connect(lambda _: self._proponer(silencioso=True))
        self._analisis_changed()
        self._proponer(silencioso=True)

    def clave(self):
        return self.analisis_combo.currentData()

    def _analisis_changed(self, *_):
        key = self.clave()
        self.stack.setCurrentIndex(self.pages[key])
        self.ayuda.setText(AYUDA[key])
        self.proponer.setVisible(key != "vecino")

    def _proponer(self, silencioso=False):
        layer = self.layer_combo.currentLayer()
        if layer is None:
            return
        try:
            s = sugerencias(layer)
        except AnalisisError as err:
            if not silencioso:
                self.resultado.setText(str(err))
            return
        except Exception as err:  # noqa: BLE001 - se muestra en la ventana y queda en el registro
            self._error("No se pudieron proponer valores para «{}»".format(layer.name()), err)
            return
        self.eps.setValue(s["eps"]); self.min_size.setValue(s["min_size"])
        self.celda.setValue(s["celda"]); self.banda.setValue(s["banda"])
        self.radio.setValue(s["radio"]); self.pixel.setValue(s["pixel"])

    def _error(self, titulo, err):
        """Muestra el error en la ventana y deja el detalle completo en el registro de mensajes (pestaña Nomade)."""
        self.resultado.setText("{}: {}. El detalle quedó en Ver → Paneles → Registro de mensajes, pestaña Nomade."
                               .format(titulo, err))
        QgsMessageLog.logMessage("{}\n{}".format(titulo, traceback.format_exc()), "Nomade", Qgis.MessageLevel.Critical)

    def params(self):
        return {"kmeans": {"k": self.k.value()},
                "dbscan": {"eps": self.eps.value(), "min_size": self.min_size.value()},
                "hotspots": {"celda": self.celda.value(), "banda": self.banda.value()},
                "densidad": {"radio": self.radio.value(), "pixel": self.pixel.value()},
                "vecino": {}}[self.clave()]

    def run(self):
        layer = self.layer_combo.currentLayer()
        if layer is None:
            self.resultado.setText("Carga primero una capa vectorial en el mapa.")
            return
        self.run_button.setEnabled(False)
        self.resultado.setText("Calculando…")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            out, resumen = ejecutar(self.clave(), layer, **self.params())
        except AnalisisError as err:
            self.resultado.setText(str(err))
            return
        except Exception as err:  # noqa: BLE001 - errores de Processing: se muestran y quedan en el registro
            self._error("No se pudo completar el análisis", err)
            return
        finally:
            QApplication.restoreOverrideCursor()
            self.run_button.setEnabled(True)
        if out is not None:
            QgsProject.instance().addMapLayer(out)
        self.resultado.setText(resumen)
        if self.on_done:
            self.on_done(self.clave(), out, resumen)
