def classFactory(iface):
    from .plugin import VahaGISPlugin
    return VahaGISPlugin(iface)
