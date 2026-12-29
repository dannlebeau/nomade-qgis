"""Cliente HTTP del servidor Nomade."""

import json
import platform
import urllib.error
import urllib.parse
import urllib.request
import uuid

from qgis.core import QgsSettings

DEFAULT_SERVER = "http://localhost:4080"
TIMEOUT_SECONDS = 30


class ApiError(Exception):
    def __init__(self, message, status=None, data=None):
        super().__init__(message)
        self.status = status
        # Campos extra del JSON de error (p. ej. sesion_cerrada, equipos_completos).
        self.data = data or {}

    @property
    def sesion_cerrada(self):
        """La sesión la cerró otro ingreso con el mismo usuario o el administrador liberó este equipo."""
        return bool(self.data.get("sesion_cerrada"))


class VahaGISClient:
    def __init__(self):
        self.settings = QgsSettings()

    @property
    def server(self):
        return self.settings.value("vahagis/server", DEFAULT_SERVER).rstrip("/")

    @server.setter
    def server(self, value):
        self.settings.setValue("vahagis/server", value.strip().rstrip("/"))

    @property
    def token(self):
        return self.settings.value("vahagis/token", "")

    @token.setter
    def token(self, value):
        self.settings.setValue("vahagis/token", value or "")

    def clear_token(self):
        """Olvida el token de la sesión (al cerrar sesión o si el servidor lo rechaza)."""
        self.settings.remove("vahagis/token")

    def _request(self, method, path, body=None, raw=False):
        url = path if path.startswith("http") else self.server + path
        # Solo http y https: el servidor lo escribe el usuario y urlopen también abriría file:// y otros esquemas.
        if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
            raise ApiError("La dirección del servidor debe empezar con http:// o https://")
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", "Bearer " + self.token)
        try:
            # Excepción B310 acotada a la línea siguiente: el esquema ya se validó arriba.
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # nosec B310
                content = resp.read()
        except urllib.error.HTTPError as err:
            try:
                payload = json.loads(err.read().decode("utf-8"))
            except Exception:
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            if err.code == 401:
                self.clear_token()
            raise ApiError(payload.get("error") or "Error {} del servidor".format(err.code), err.code, payload)
        except urllib.error.URLError as err:
            raise ApiError("No se pudo conectar con {} ({})".format(self.server, err.reason))
        return content if raw else json.loads(content.decode("utf-8"))

    @property
    def equipo(self):
        """Id de esta instalación de QGIS: se genera una vez y el servidor lo cuenta para el tope de equipos."""
        value = self.settings.value("vahagis/equipo", "")
        if not value:
            value = str(uuid.uuid4())
            self.settings.setValue("vahagis/equipo", value)
        return value

    @staticmethod
    def equipo_nombre():
        """Nombre que ve el administrador en el portal para reconocer el equipo."""
        return "{} ({})".format(platform.node() or "Equipo", platform.system() or "?")[:80]

    def login(self, email, password, version):
        data = self._request("POST", "/api/auth/login", {
            "email": email, "password": password, "client": "qgis", "version": version,
            "equipo": self.equipo, "equipo_nombre": self.equipo_nombre(),
        })
        self.token = data["token"]
        return data

    def logout(self):
        self.clear_token()

    def me(self):
        return self._request("GET", "/api/me")

    def layers(self):
        return self._request("GET", "/api/capas")

    def territorios(self):
        return self._request("GET", "/api/territorios")

    def download(self, path):
        return self._request("GET", path, raw=True)

    def send_usage(self, events, version):
        return self._request("POST", "/api/uso", {"events": events, "version": version})
