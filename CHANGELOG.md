# Changelog

Todos los cambios relevantes de este proyecto se documentan en este archivo.

El formato sigue [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/) y el proyecto usa [Versionado Semántico](https://semver.org/lang/es/).

## [0.20.2] - 2026-12-29

Plugin 0.20.2, copiado desde `joma-labs/nomade`. Solo cambia `metadata.txt`: ninguna línea de código.

### Removed

- El campo `supportsQt6` sale de `Nomade/metadata.txt`. plugins.qgis.org lo declaró obsoleto y ya no lo usa: la compatibilidad con QGIS 4 se determina solo por `qgisMaximumVersion`, que el plugin declara en `4.99`. Sin cambios de funcionamiento.

## [0.20.1] - 2026-12-29

Plugin 0.20.1, copiado desde `joma-labs/nomade`. Solo cambia `metadata.txt`: ninguna línea de código.

### Changed

- **El complemento deja de declararse experimental** (`experimental=False`): con la marca anterior, QGIS solo lo mostraba a quien activara los complementos experimentales en la configuración, y en plugins.qgis.org aparecía con la etiqueta "Experimental".
- **La descripción pasa al inglés** (`description` y `about`), como exige el repositorio oficial de QGIS para publicar un complemento. El resumen en español queda al final de `about`, precedido de `Español:`, porque los usuarios del plugin son chilenos.

## [0.20.0] - 2026-12-29

Sincronización con el código del plugin que publica el servidor, seis versiones después de la 0.15.6. Plugin 0.20.0, copiado desde `joma-labs/nomade`.

### Added

- **Las capas con estilo propio llegan ya dibujadas** (0.20.0): las que tienen un estilo en Nomade se cargan como corresponde, sin aplicar el `.qml` a mano, por ejemplo las empresas del SII separadas por el destino del predio. El estilo queda guardado para usarlo también sin conexión. Necesita el servidor 0.41.0 o posterior; con uno anterior las capas se cargan como siempre.
- **Datos disponibles en el panel** (0.19.0): sobre el tiempo de uso aparece cuántos datos de Nomade hay para el territorio de la licencia. Necesita el servidor 0.37.0 o posterior.
- **Cómo citar el plugin en formato APA 7** (0.17.0), bajo la autoría y con un enlace que copia la cita. El pie pasa a mostrar la versión real del plugin, que antes decía 0.10.0.
- **Tiempo de uso que le queda a la licencia** (0.16.0), en días y horas, actualizado cada minuto, y la carpeta OCUC · Gratis.

### Changed

- **Un equipo y una sesión activa por usuario** (0.18.0): el plugin envía un identificador de esta instalación de QGIS al ingresar. Para usar otro equipo, el administrador debe liberar el anterior; si el usuario ingresa de nuevo en otra ventana, aquí se cierra la sesión con un aviso. Necesita el servidor 0.27.0 o posterior.

### Fixed

- **Compatibilidad declarada hasta QGIS 4** (0.15.7): `metadata.txt` declara `qgisMaximumVersion=4.99`; sin ese dato, QGIS 4 marcaba el plugin como incompatible.

## [0.15.6] - 2026-12-11

### Fixed

- **Compatibilidad con Qt6 (QGIS 4)**: los 51 valores de Qt y QGIS que marcó el chequeo Qt6 de plugins.qgis.org van con el nombre completo de su enumeración, y `metadata.txt` declara `supportsQt6=True`. Plugin 0.15.6, copiado desde plugin-Nomade (PR #20).

## [0.15.5] - 2026-12-11

### Fixed

- **Avisos de flake8 que marcó plugins.qgis.org**: variables `l` renombradas a `lyr` (E741) y un import sin usar quitado (F401). Sin cambios de funcionamiento. Plugin 0.15.5, copiado desde plugin-Nomade (PR #19).

## [0.15.4] - 2026-12-11

### Fixed

- La carpeta del plugin pasa a `Nomade/`, con mayúscula, igual que el paquete registrado en plugins.qgis.org, que rechazaba el ZIP con la carpeta `nomade`. Plugin 0.15.4, copiado desde `dannlebeau/plugin-Nomade` (PR #18).

### Security

- El cliente solo abre direcciones `http://` o `https://` en el campo «Servidor» (Bandit B310) y el token de la sesión se borra con `clear_token()` (B105, falso positivo).

## [0.15.2] - 2026-12-11

### Changed

- La carpeta del plugin pasa a llamarse `nomade/` (antes `vahagis/`): es su identificador permanente en plugins.qgis.org. Plugin 0.15.2, copiado desde `dannlebeau/plugin-Nomade` (PR #17).

## [0.15.1] - 2026-12-11

### Added

- Versión inicial del repositorio público: el plugin de QGIS de Nomade (`vahagis/`, versión 0.15.1), copiado desde `dannlebeau/plugin-Nomade`, con licencia GPL-2.0-or-later. Es el código que enlaza el repositorio oficial de QGIS.

[0.20.2]: https://github.com/dannlebeau/nomade-qgis/compare/v0.20.1...v0.20.2
[0.20.1]: https://github.com/dannlebeau/nomade-qgis/compare/v0.20.0...v0.20.1
[0.20.0]: https://github.com/dannlebeau/nomade-qgis/compare/v0.15.6...v0.20.0
[0.15.6]: https://github.com/dannlebeau/nomade-qgis/compare/v0.15.5...v0.15.6
[0.15.5]: https://github.com/dannlebeau/nomade-qgis/compare/v0.15.4...v0.15.5
[0.15.4]: https://github.com/dannlebeau/nomade-qgis/compare/v0.15.2...v0.15.4
[0.15.2]: https://github.com/dannlebeau/nomade-qgis/compare/v0.15.1...v0.15.2
[0.15.1]: https://github.com/dannlebeau/nomade-qgis/releases/tag/v0.15.1
