# Changelog

Todos los cambios relevantes de este proyecto se documentan en este archivo.

El formato sigue [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/) y el proyecto usa [Versionado Semántico](https://semver.org/lang/es/).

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

[0.15.6]: https://github.com/dannlebeau/nomade-qgis/compare/v0.15.5...v0.15.6
[0.15.5]: https://github.com/dannlebeau/nomade-qgis/compare/v0.15.4...v0.15.5
[0.15.4]: https://github.com/dannlebeau/nomade-qgis/compare/v0.15.2...v0.15.4
[0.15.2]: https://github.com/dannlebeau/nomade-qgis/compare/v0.15.1...v0.15.2
[0.15.1]: https://github.com/dannlebeau/nomade-qgis/releases/tag/v0.15.1
