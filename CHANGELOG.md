# Registro de cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/),
versionado según [SemVer](https://semver.org/lang/es/).

## [1.0.0] — 2026-08-10

### Añadido

- Primera versión funcional, verificada en Lenovo Legion 7 16IAX10 (MT 83KY)
  con CachyOS, KDE Plasma 6.7.4 Wayland, kernel 7.1.6 y Limine.
- Modo de simulación por defecto: ningún script modifica nada sin `--apply`.
- Copias de seguridad con marca de tiempo de cada archivo que se edita.
- Operaciones idempotentes: ejecutar dos veces no duplica cambios.
- Ruta de reversión completa.
- `docs/INVESTIGACION.md` con el diagnóstico y las hipótesis descartadas.
- Pruebas unitarias sin dependencias, con el EDID de referencia como
  contrato: cualquier cambio que altere un byte de la salida falla.
- CI con shellcheck, shfmt, ruff y las pruebas.
