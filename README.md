# nomade-qgis

Plugin de QGIS de Nomade: capas territoriales oficiales de Chile listas para usar en QGIS.

Nomade reúne en QGIS la información territorial de Chile (IDE Chile y otras fuentes públicas) en GeoJSON, con metadatos ISO 19115 según el perfil LAMP v2 del SNIT. El plugin se conecta a un servidor Nomade y requiere una cuenta con licencia activa. Lo hace [Geopolis](https://www.geopolis.cl/territorio-nomade); los cambios están en [`CHANGELOG.md`](CHANGELOG.md).

## Instalación

### Dependencias

- QGIS 3.16 o superior.

Desde QGIS: **Complementos → Administrar e instalar complementos**, buscar «Nomade» e instalar. Mientras el plugin esté marcado como experimental, hay que activar «Mostrar también los complementos experimentales» en la pestaña Configuración.

Para instalarlo desde este repositorio, genera el ZIP y usa **Instalar a partir de ZIP**:

```sh
git archive --format=zip -o nomade.zip HEAD vahagis
```

## Uso

1. Abre el panel con el ícono de Nomade o desde el menú **Web → Nomade**.
2. Escribe la dirección del servidor, tu correo y tu contraseña, y entra.
3. Elige capas del catálogo: llegan recortadas al territorio de tu licencia.

```text
Servidor:   https://<servidor de Nomade>
Correo:     <tu correo>
Contraseña: <tu contraseña>
```

## Estructura

| Carpeta | Qué hay |
|---|---|
| `vahagis/` | El plugin (el nombre de la carpeta es el identificador del plugin en QGIS) |

## Contribuir

Los cambios se proponen con una rama y un PR, que revisa y mezcla un humano. Los problemas y las dudas van en los [issues](https://github.com/dannlebeau/nomade-qgis/issues).

## Licencia

`GPL-2.0-or-later` © Geopolis. Texto completo en [`LICENSE`](LICENSE).
