# Investigación: por qué KWin no veía el HDR

Registro de cómo se llegó al diagnóstico, incluidos los callejones sin salida.
Se conserva porque las hipótesis descartadas ahorran tiempo a quien repita esto.

## Punto de partida

Síntoma: `kscreen-doctor -o` reportaba `HDR: incapable` en el panel interno.

Primera hipótesis, **equivocada**: que el panel de 240 Hz no fuera HDR. Se dedujo
del refresco en lugar de leer el hardware. La especificación oficial (PSREF) del
Legion 7 16IAX10 confirma que existe una variante 2.5K OLED con 1100 nits de pico
HDR y Dolby Vision. Lección: leer el EDID antes de opinar sobre el panel.

## El EDID sí declara HDR

```
$ sudo cat /sys/class/drm/card2-eDP-1/edid | edid-decode
```

384 bytes: bloque base + **dos bloques de extensión DisplayID 2.0**. Dentro del
primero:

```
  Display Device Technology: Organic LED
  Native Maximum Luminance (10% Rectangular Coverage): 1100.000000 cd/m^2
  ...
  CTA-861 DisplayID Data Block:
  Colorimetry Data Block:
    BT2020RGB
  HDR Static Metadata Data Block:
    Electro optical transfer functions:
      Traditional gamma - SDR luminance range
      SMPTE ST2084
    Desired content max luminance: 143 (1107.128 cd/m^2)
```

Los datos HDR están, pero **empaquetados dentro de un bloque DisplayID 2.0**, no
en el bloque de extensión CTA-861 clásico. Los bytes concretos, en el offset 107
del primer bloque de extensión:

```
81 00 0b   e3 05 80 00   e6 06 05 01 8f 6a 02
│  │  │    │             └─ HDR Static Metadata DB: EOTF 0x05 (gamma+ST2084),
│  │  │    │                tipo 1, 143 max, 106 max-frame-avg, 2 min
│  │  │    └─ Colorimetry DB: 0x80 = BT2020RGB
│  │  └─ longitud 11
│  └─ revisión
└─ tag 0x81 = CTA-861 DisplayID Data Block
```

Ya vienen con formato de data block CTA. Eso es lo que hace el arreglo viable:
no hay que sintetizar nada, sólo reubicarlo.

## El kernel no es el problema

```
$ modetest -M i915 -c | grep HDR_OUTPUT_METADATA
	8 HDR_OUTPUT_METADATA:
```

La propiedad KMS existe en el conector. Esto **descarta** el otro fallo conocido
(ausencia de `HDR_OUTPUT_METADATA` en `i915` para gráficas Gen9/Coffeelake), que
es de otra generación de hardware.

## La prueba decisiva

`kwin_wayland` enlaza contra `libdisplay-info`:

```
$ ldd /usr/bin/kwin_wayland | grep display-info
	libdisplay-info.so.3 => /usr/lib/libdisplay-info.so.3
```

Y `di-edid-decode`, la herramienta de referencia de esa misma librería, sobre los
dos EDID:

```
$ di-edid-decode < edid-original.bin | grep -iE 'hdr|st2084'
(sin salida)

$ di-edid-decode < edp-hdr.bin | grep -iE 'hdr|st2084'
  HDR Static Metadata Data Block:
      SMPTE ST2084
```

Esto convierte la causa en hecho verificado y no en cita de foro: **la librería
que usa KWin no lee HDR desde DisplayID 2.0, y sí desde CTA-861.**

## Construcción del bloque CTA-861

Bloque de extensión de 128 bytes, revisión 3:

| Offset | Valor | Motivo |
|---|---|---|
| 0 | `0x02` | tag de extensión CTA |
| 1 | `0x03` | revisión 3 |
| 2 | `4 + len` | offset del primer DTD; no hay DTDs, apunta al relleno |
| 3 | `0x00` | sin DTDs nativos, sin audio, sin YCbCr — es un panel eDP |
| 4… | payload | los 11 bytes extraídos, tal cual |
| 127 | checksum | suma de los 128 bytes ≡ 0 mod 256 |

Después: incrementar el contador de extensiones del bloque base (byte 126) y
recalcular su checksum. Resultado: 384 → 512 bytes.

El bit de audio se deja a cero a propósito, para no anunciar capacidades de audio
inexistentes en un panel interno.

## Resultado

```
antes:  HDR: incapable
después: HDR: disabled
```

`disabled` significa «capaz pero apagado». Ese cambio es la confirmación de que
el parser ya lo ve.

## Hipótesis descartadas

| Hipótesis | Por qué se descartó |
|---|---|
| El panel no es HDR | Falso: el EDID declara OLED, ST2084 y 1100 cd/m². |
| Falta `HDR_OUTPUT_METADATA` en el driver | La propiedad existe; ese fallo es de Gen9/Coffeelake. |
| El EDID no se lee (0 bytes en sysfs) | Falso positivo: `sysfs` reporta tamaño 0 pero se lee bien; hacía falta root. |
| Guías de audio del Legion Pro 7 16IAX10H | Otro modelo y otro problema; irrelevante aquí. |

## Fuentes

- La mayor parte del diagnóstico salió de la propia máquina: volcado del EDID,
  `modetest`, `kscreen-doctor`, `ldd`, `di-edid-decode`.
- El mecanismo general (los compositores sólo parsean CTA-861) y la técnica de
  `drm.edid_firmware` vienen de un hilo del foro de Arch:
  <https://bbs.archlinux.org/viewtopic.php?id=303434> — no es de un Legion; trata
  paneles Samsung SDC 16791/16796/16797/16760.
- Descartado por no aplicar: hilo de KDE Discuss sobre Gen9/Coffeelake,
  <https://discuss.kde.org/t/no-hdr-available-on-oled-laptop-with-intel-igpu/31580>

## Qué queda sin verificar

Confirmado: el parseo. `di-edid-decode` lee el HDR del EDID parcheado y no del
original, y KDE pasó de `incapable` a `disabled`.

No verificado formalmente: que el pipeline de color de KWin renderice HDR con
precisión colorimétrica. Si el interruptor aparece pero los colores salen
lavados, eso es calibración del compositor, no del parche.
