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

La lógica de parcheo del EDID es pura y se puede ejercitar sin permisos:

```bash
python3 -c "
import importlib.util
s = importlib.util.spec_from_file_location('m', 'install_hdr_edid.py')
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
edid = bytearray(open('docs/edid-original.bin','rb').read())
patched, payload = m.make_patched_edid(edid)
print(payload.hex(' '), len(edid), '->', len(patched))
"
```

Debe imprimir `e3 05 80 00 e6 06 05 01 8f 6a 02 384 -> 512`.
