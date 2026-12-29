"""Modo sin conexión: catálogo y capas descargadas disponibles por unos días sin servidor.

El plazo lo define el plan de la organización (días desde la última validación de la licencia).
"""

import json
import os
from datetime import date, datetime, timedelta, timezone

from qgis.core import QgsApplication, QgsSettings

KEY = "vahagis/offline"
EVENTS_KEY = "vahagis/pending_events"


def cache_dir():
    path = os.path.join(QgsApplication.qgisSettingsDirPath(), "vahagis_cache")
    os.makedirs(path, exist_ok=True)
    return path


def layer_path(layer_id, territorio=None):
    """Copia local de una capa; las recortadas se guardan aparte por territorio."""
    suffix = "_" + "-".join(territorio) if territorio else ""
    return os.path.join(cache_dir(), "capa_{}{}.geojson".format(layer_id, suffix))


def limite_path(territorio):
    """Límite del territorio (polígonos de sus comunas), para recortar los servicios externos."""
    return os.path.join(cache_dir(), "limite_{}.geojson".format("-".join(territorio)))


def estilo_path(layer_id):
    """Estilo QGIS (QML) de una capa, para aplicarlo también sin conexión."""
    return os.path.join(cache_dir(), "estilo_{}.qml".format(layer_id))


def servicio_path(layer_id, territorio):
    """Copia local de un servicio vectorial externo recortado al territorio."""
    return os.path.join(cache_dir(), "servicio_{}_{}.geojson".format(layer_id, "-".join(territorio)))


def has_layer(layer_id):
    """¿Hay alguna copia local de la capa, completa o recortada?"""
    prefix = "capa_{}".format(layer_id)
    return any(f == prefix + ".geojson" or f.startswith(prefix + "_") for f in os.listdir(cache_dir()))


def save(server, user, org, layers, territorios=None):
    """Guarda lo necesario para trabajar sin conexión, tras una validación exitosa."""
    QgsSettings().setValue(KEY, json.dumps({
        "server": server,
        "user": user,
        "org": org,
        "layers": layers,
        "territorios": territorios,
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "offline_days": (org or {}).get("offline_days", 7),
    }))


def clear():
    QgsSettings().remove(KEY)


def load(server):
    """Devuelve (datos, None) si el modo sin conexión está vigente, o (None, motivo) si no."""
    raw = QgsSettings().value(KEY, "")
    if not raw:
        return None, "No hay datos guardados para trabajar sin conexión. Conéctate al menos una vez."
    try:
        data = json.loads(raw)
    except ValueError:
        return None, "Los datos sin conexión están dañados. Conéctate de nuevo."
    if data.get("server") != server:
        return None, "Los datos sin conexión son de otro servidor."
    days = int(data.get("offline_days") or 0)
    if days <= 0:
        return None, "El plan de tu organización requiere conexión permanente."
    validated = datetime.fromisoformat(data["validated_at"])
    until = validated + timedelta(days=days)
    now = datetime.now(timezone.utc)
    if now > until:
        return None, "El período sin conexión venció el {}. Conéctate para validar tu licencia.".format(
            until.astimezone().strftime("%d-%m-%Y"))
    expires = (data.get("org") or {}).get("expires_at")
    if expires and expires < date.today().isoformat():
        return None, "La licencia de tu organización venció el {}.".format(expires)
    data["valid_until"] = until.astimezone()
    data["days_left"] = max(0, (until - now).days)
    return data, None


# Eventos de uso que no se pudieron enviar: se guardan para enviarlos al reconectar.

def save_events(events):
    QgsSettings().setValue(EVENTS_KEY, json.dumps(events[-500:]))


def take_events():
    raw = QgsSettings().value(EVENTS_KEY, "")
    QgsSettings().remove(EVENTS_KEY)
    try:
        return json.loads(raw) if raw else []
    except ValueError:
        return []
