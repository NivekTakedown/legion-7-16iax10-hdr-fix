# Legion 7 16IAX10 — HDR en el panel OLED bajo Linux

KDE reporta `HDR: incapable` en el panel OLED interno del Lenovo Legion 7 16IAX10,
aunque el panel sea HDR real y el kernel exponga todo lo necesario. Este repo
contiene el diagnóstico y el arreglo.

**Causa:** el panel declara su HDR Static Metadata dentro de un bloque
**DisplayID 2.0**. La librería `libdisplay-info` —contra la que enlaza
`kwin_wayland`— sólo lee HDR desde bloques **CTA-861**. El dato está en el EDID,
pero en un sitio donde el parser no mira.

**Arreglo:** copiar esos mismos bytes a un bloque CTA-861 sintético e instalar el
EDID resultante como sustituto vía `drm.edid_firmware`.

---

## Hardware afectado

| | |
|---|---|
| Portátil | Lenovo Legion 7 16IAX10 (MT 83KY) |
| Panel | Samsung Display **ATNA60HU01-0** (SDC 16907), OLED 2560×1600 @240 Hz |
| HDR del panel | SMPTE ST2084 · BT2020RGB · 1107 cd/m² pico, 0,001 cd/m² negro |
| iGPU | Intel Arrow Lake-S (`i915`) — el panel interno cuelga de aquí |
| Sistema probado | CachyOS · KDE Plasma 6.7.4 Wayland · kernel 7.1.6 · Limine + mkinitcpio |

Probablemente sirva en cualquier portátil cuyo panel meta el HDR en DisplayID 2.0
—se han reportado los paneles Samsung SDC 16791, 16796, 16797 y 16760— pero sólo
está verificado en el de arriba.

## Antes de empezar: ¿es tu caso?

```bash
kscreen-doctor -o | grep -A2 'eDP'
```

Si dice `HDR: incapable`, sigue:

```bash
sudo cat /sys/class/drm/card*-eDP-*/edid | edid-decode | grep -iE 'HDR Static|DisplayID|CTA-861'
```

Este arreglo aplica si ves **`HDR Static Metadata Data Block`** dentro de un
**`DisplayID Extension Block`** y **no** hay ningún `CTA-861 Extension Block`.

Confirmación adicional de que el bloqueo es el parser y no el kernel:

```bash
modetest -M i915 -c | grep HDR_OUTPUT_METADATA   # debe aparecer
di-edid-decode < /tmp/tu-edid.bin | grep -i hdr  # no debe devolver nada
```

## Uso

```bash
sudo python3 install_hdr_edid.py            # simula, no toca nada
sudo python3 install_hdr_edid.py --apply    # aplica
sudo python3 install_hdr_edid.py --revert   # deshace
```

El script detecta el panel solo, extrae los datos HDR del bloque DisplayID,
construye el bloque CTA-861, **valida el resultado con `edid-decode` antes de
tocar la configuración** (si el bloque HDR no aparece, borra el archivo y aborta),
hace copia de seguridad con marca de tiempo de los archivos que edita, y regenera
initramfs y entradas de arranque.

Qué cambia exactamente:

```
/lib/firmware/edid/edp-hdr.bin                        (nuevo)
/etc/mkinitcpio.conf   FILES=()  →  FILES=(/lib/firmware/edid/edp-hdr.bin)
/etc/default/limine    + KERNEL_CMDLINE[default]+=" drm.edid_firmware=eDP-1:edid/edp-hdr.bin"
```

El archivo debe entrar en el initramfs porque el hook `kms` arranca `i915` antes
de montar la raíz.

Después de reiniciar:

```bash
kscreen-doctor -o | grep -A2 eDP-1          # HDR: disabled  (ya no "incapable")
kscreen-doctor output.eDP-1.hdr.enable output.eDP-1.wcg.enable
```

Si el contenido SDR se ve apagado, ajusta el brillo de referencia
(`100`–`1000`, empieza por el valor de nits SDR de tu panel):

```bash
kscreen-doctor output.eDP-1.sdr-brightness.400
```

## Recuperación

`restaurar_hdr.sh` es autónomo: no necesita el instalador.

```bash
sudo bash restaurar_hdr.sh            # simula
sudo bash restaurar_hdr.sh --apply    # restaura
```

Usa las copias de seguridad si existen; si no, limpia las dos líneas con `sed`
(verificado: deja los archivos byte a byte idénticos al original).

**Si el sistema no arranca:** en el menú de Limine pulsa <kbd>e</kbd>, borra
`drm.edid_firmware=...` de la línea de comandos y arranca. Es temporal.

El riesgo real es bajo: un EDID inválido normalmente hace que el kernel lo
descarte y use el del panel, no que el sistema no arranque.

## Otros bootloaders

Los scripts asumen **Limine** (`/etc/default/limine` + `limine-update`) y
mkinitcpio. Con GRUB o systemd-boot el EDID generado sirve igual; sólo cambia
cómo añadir `drm.edid_firmware=eDP-1:edid/edp-hdr.bin` a la línea de comandos del
kernel y cómo meter el archivo en el initramfs.

## Contenido

```
install_hdr_edid.py        instalador (simular / aplicar / revertir)
restaurar_hdr.sh           restauración autónoma
docs/INVESTIGACION.md      cómo se llegó al diagnóstico, con la evidencia
docs/edid-original.txt     edid-decode del panel sin parchear
docs/edid-parcheado.txt    edid-decode con el bloque CTA-861 inyectado
docs/*.bin                 los EDID en crudo
tests/                     pruebas de la lógica pura (sin dependencias)
CONTRIBUTING.md            cómo reportar un panel nuevo, principios del código
CHANGELOG.md               registro de versiones
```

## Garantías de los scripts

Ambos modifican la configuración de arranque, así que están construidos sobre
cinco reglas, verificadas antes de cada versión:

1. **Simulación por defecto** — sin `--apply` no se toca nada.
2. **Validar antes de mutar** — el EDID se comprueba con `edid-decode` antes de
   editar ningún archivo; si no valida, se borra y se aborta sin cambios.
3. **Copia de seguridad fechada** de todo lo que se edita.
4. **Idempotencia** — ejecutarlos dos veces no duplica nada.
5. **Reversión byte a byte** — restaurar deja los archivos idénticos al original.

`--help` y `--version` funcionan en todos ellos sin privilegios.

Las cinco reglas están cubiertas por pruebas que no tocan el sistema:

```bash
python3 -m unittest discover -s tests -v
```

## Licencia

MIT — ver [LICENSE](LICENSE).
