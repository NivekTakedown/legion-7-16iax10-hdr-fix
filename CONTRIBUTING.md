# Cómo contribuir

Lo más útil que puedes aportar es **confirmar si funciona en tu equipo**, sobre
todo si tu panel o tu portátil no son los que están probados.

## Reportar un panel nuevo

Abre una incidencia con la salida de estos tres comandos:

```bash
cat /sys/class/dmi/id/product_name /sys/class/dmi/id/product_version
sudo cat /sys/class/drm/card*-eDP-*/edid | edid-decode
kscreen-doctor -o | grep -A2 eDP
```

Con eso se puede determinar si tu panel mete el HDR en un bloque DisplayID 2.0
—el caso que este repo resuelve— o si tu problema es otro.

## Principios del código

Estos scripts modifican la configuración de arranque. Cualquier cambio debe
mantener estas garantías:

1. **Simulación por defecto.** Sin `--apply` no se toca nada.
2. **Validar antes de mutar.** El EDID generado se comprueba con `edid-decode`
   antes de editar ningún archivo; si no valida, se aborta sin cambios.
3. **Copia de seguridad de todo lo que se edita**, con marca de tiempo.
4. **Idempotencia.** Ejecutarlo dos veces no debe duplicar nada.
5. **Reversión completa.** Todo cambio necesita su camino de vuelta, y el
   resultado debe quedar byte a byte idéntico al original.
6. **Nada de dependencias nuevas** más allá de Python 3 y utilidades base.

## Estilo

- Python: `ruff check` y `ruff format`, línea de 88.
- Shell: `shellcheck --severity=style` y `shfmt -i 2 -ci`.
- Ambos se comprueban en CI. Puedes ejecutarlos en local antes de enviar.

## Probar sin arriesgar el arranque

Toda la lógica de parcheo es pura: no toca el sistema y se ejercita sin
privilegios. Las pruebas no necesitan dependencias.

```bash
python3 -m unittest discover -s tests -v
```

Cubren el checksum del EDID, la extracción del payload desde el bloque
DisplayID, la construcción del bloque CTA-861, la idempotencia del parcheo de
configuración y el round-trip de la reversión. La prueba más importante es
`test_reproduce_exactamente_el_edid_instalado`: compara la salida contra el EDID
de referencia en `docs/`, así que cualquier refactor que altere un solo byte
falla de inmediato.

Si cambias la lógica del EDID, añade la prueba correspondiente antes.
