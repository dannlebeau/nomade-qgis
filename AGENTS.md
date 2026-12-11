# AGENTS.md

Guía para agentes que trabajen en este repositorio. Todo el proyecto (código, comentarios, docs y UI) está en **español**.

## Reglas comunes

Las reglas que valen para todos los repos viven en el repo **`dotfiles`** (`dotfiles/AGENTS.md`). Este archivo solo agrega lo específico del proyecto; si algo choca, manda el de este repo.

## Qué es

Copia pública del plugin de QGIS de Nomade, la que enlaza el repositorio oficial de QGIS (plugins.qgis.org) en `repository` y `tracker`. El servidor, el portal y los datos viven en el repo privado `dannlebeau/plugin-Nomade` y **nunca** se copian aquí.

## Estructura

| Carpeta | Contenido |
|---|---|
| `vahagis/` | El plugin (Python, PyQGIS). No renombrar: es el identificador del plugin en QGIS |

## Comandos

```sh
# ZIP para subir a plugins.qgis.org o instalar desde ZIP
git archive --format=zip -o nomade.zip HEAD vahagis
```

## Flujo de trabajo

- El plugin se desarrolla en `dannlebeau/plugin-Nomade` (`plugin/vahagis/`). Aquí entra una copia por cada versión publicada, con `git archive <commit>:plugin vahagis`.
- La versión de `CHANGELOG.md` es la misma de `vahagis/metadata.txt`; cada versión que se sube a plugins.qgis.org debe ser nueva.
- Antes de copiar, revisa que no entren secretos, direcciones internas ni datos.
