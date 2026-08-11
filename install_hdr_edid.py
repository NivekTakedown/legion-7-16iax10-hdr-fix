#!/usr/bin/env python3
"""
Habilita HDR en el panel OLED interno inyectando un bloque CTA-861 en el EDID.

Contexto: el panel declara su HDR Static Metadata dentro de un bloque
DisplayID 2.0. KWin y Mutter solo leen HDR desde bloques CTA-861, asi que lo
ignoran aunque el kernel si exponga la propiedad HDR_OUTPUT_METADATA.
Este script copia esos datos a un bloque CTA-861 y lo instala como EDID
de override via drm.edid_firmware.

Sistema objetivo: CachyOS + Limine + mkinitcpio.

Uso:
    sudo python3 install_hdr_edid.py            # muestra los cambios, no toca nada
    sudo python3 install_hdr_edid.py --apply    # aplica los cambios
    sudo python3 install_hdr_edid.py --revert   # deshace los cambios
"""

import argparse
import datetime
import glob
import os
import re
import shutil
import subprocess
import sys

FW_REL = "edid/edp-hdr.bin"
FW_ABS = f"/lib/firmware/{FW_REL}"
MKINITCPIO_CONF = "/etc/mkinitcpio.conf"
LIMINE_CONF = "/etc/default/limine"

TAG_DISPLAYID_EXT = 0x70
TAG_CTA_EXT = 0x02
DID_TAG_CTA_DATA = 0x81

EDID_HEADER = b"\x00\xff\xff\xff\xff\xff\xff\x00"


# --------------------------------------------------------------------------
# EDID
# --------------------------------------------------------------------------


def checksum(block):
    return (256 - (sum(block[:127]) % 256)) % 256


def displayid_datablocks(block):
    if len(block) != 128 or block[0] != TAG_DISPLAYID_EXT:
        return []
    end = min(5 + block[2], 126)
    blocks, off = [], 5
    while off + 3 <= end:
        tag = block[off]
        if tag == 0x00:
            break
        length = block[off + 2]
        payload = block[off + 3 : off + 3 + length]
        if len(payload) != length:
            break
        blocks.append((tag, block[off + 1], payload))
        off += 3 + length
    return blocks


def find_cta_payload(edid):
    for i in range(edid[126]):
        block = edid[128 * (i + 1) : 128 * (i + 2)]
        if len(block) != 128:
            continue
        for tag, _rev, payload in displayid_datablocks(block):
            if tag == DID_TAG_CTA_DATA:
                return payload
    return None


def build_cta_block(payload):
    block = bytearray(128)
    block[0] = TAG_CTA_EXT
    block[1] = 0x03  # revision 3
    block[2] = 4 + len(payload)  # offset del primer DTD (no hay DTDs)
    block[3] = 0x00  # sin DTDs nativos, sin audio, sin YCbCr
    block[4 : 4 + len(payload)] = payload
    block[127] = checksum(block)
    return bytes(block)


def find_panel():
    """Devuelve (nombre_conector, bytes_edid) del panel eDP interno."""
    for path in sorted(glob.glob("/sys/class/drm/card*-eDP-*/edid")):
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            continue
        if len(data) >= 128 and data[:8] == EDID_HEADER:
            # /sys/class/drm/card2-eDP-1/edid -> eDP-1
            conn = os.path.basename(os.path.dirname(path)).split("-", 1)[1]
            return conn, bytearray(data)
    return None, None


def make_patched_edid(edid):
    for i in range(edid[126]):
        if edid[128 * (i + 1)] == TAG_CTA_EXT:
            sys.exit("El EDID ya tiene un bloque CTA-861: este parche no aplica.")
    payload = find_cta_payload(edid)
    if payload is None:
        sys.exit(
            "No se encontro el CTA-861 DisplayID Data Block (tag 0x81) en el EDID."
        )
    patched = bytearray(edid)
    patched[126] = edid[126] + 1
    patched[127] = checksum(patched[:128])
    patched += build_cta_block(payload)
    return bytes(patched), payload


# --------------------------------------------------------------------------
# Edicion de configuracion
# --------------------------------------------------------------------------


def patch_mkinitcpio(text):
    """Anade el firmware al array FILES=(). Idempotente."""
    if FW_ABS in text:
        return text, False
    # sin re.S y sin \s*$: no debe consumir el salto de linea que sigue
    m = re.search(r"^FILES=\(([^)]*)\)", text, re.M)
    if not m:
        sys.exit(f"No se encontro una linea FILES=(...) en {MKINITCPIO_CONF}")
    inner = m.group(1).strip()
    new_inner = f"{inner} {FW_ABS}".strip() if inner else FW_ABS
    return text[: m.start()] + f"FILES=({new_inner})" + text[m.end() :], True


def patch_limine(text, conn):
    """Anade el parametro de kernel. Idempotente."""
    if "drm.edid_firmware" in text:
        return text, False
    line = f'KERNEL_CMDLINE[default]+=" drm.edid_firmware={conn}:{FW_REL}"\n'
    if not text.endswith("\n"):
        text += "\n"
    return text + line, True


def unpatch(text, needle):
    out = []
    changed = False
    for line in text.splitlines(keepends=True):
        if needle in line and "KERNEL_CMDLINE" in line:
            changed = True
            continue
        if needle in line and line.lstrip().startswith("FILES=("):
            line = line.replace(f" {FW_ABS}", "").replace(FW_ABS, "")
            changed = True
        out.append(line)
    return "".join(out), changed


def read_text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def backup(path):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = f"{path}.bak-{stamp}"
    shutil.copy2(path, dst)
    return dst


def run(cmd):
    print(f"  $ {' '.join(cmd)}")
    res = subprocess.run(cmd)
    if res.returncode != 0:
        sys.exit(f"fallo: {' '.join(cmd)} (codigo {res.returncode})")


def regenerate():
    """Regenera initramfs y entradas de arranque.

    En CachyOS con limine-mkinitcpio-hook no hay presets en /etc/mkinitcpio.d:
    'mkinitcpio -P' falla y hay que usar 'limine-mkinitcpio'.
    """
    if shutil.which("limine-mkinitcpio"):
        run(["limine-mkinitcpio"])
    else:
        run(["mkinitcpio", "-P"])
    if shutil.which("limine-update"):
        run(["limine-update"])


# --------------------------------------------------------------------------


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="aplicar los cambios")
    ap.add_argument("--revert", action="store_true", help="deshacer los cambios")
    args = ap.parse_args()

    if os.geteuid() != 0:
        sys.exit(
            "Hay que ejecutarlo con sudo "
            "(escribe en /lib/firmware y regenera el arranque)."
        )

    mk_text = read_text(MKINITCPIO_CONF)
    li_text = read_text(LIMINE_CONF)

    # ---------------- revert ----------------
    if args.revert:
        mk_new, mk_ch = unpatch(mk_text, FW_ABS)
        li_new, li_ch = unpatch(li_text, "drm.edid_firmware")
        if not (mk_ch or li_ch or os.path.exists(FW_ABS)):
            print("No hay nada que revertir.")
            return
        print(f"backup: {backup(MKINITCPIO_CONF)}")
        write_text(MKINITCPIO_CONF, mk_new)
        print(f"backup: {backup(LIMINE_CONF)}")
        write_text(LIMINE_CONF, li_new)
        if os.path.exists(FW_ABS):
            os.remove(FW_ABS)
            print(f"eliminado: {FW_ABS}")
        print("\nRegenerando initramfs y entradas de arranque:")
        regenerate()
        print("\nListo. Reinicia para volver al estado anterior.")
        return

    # ---------------- generar EDID ----------------
    conn, edid = find_panel()
    if conn is None:
        sys.exit("No se encontro un panel eDP con EDID legible.")
    print(f"Panel detectado: {conn}  ({len(edid)} bytes de EDID)")

    patched, payload = make_patched_edid(edid)
    print(f"Datos HDR extraidos del bloque DisplayID: {payload.hex(' ')}")
    print(
        f"EDID resultante: {len(edid)} -> {len(patched)} bytes "
        f"({edid[126]} -> {patched[126]} extensiones)"
    )

    mk_new, mk_ch = patch_mkinitcpio(mk_text)
    li_new, li_ch = patch_limine(li_text, conn)

    print("\n--- cambios previstos ---")
    print(f"  [{'nuevo' if not os.path.exists(FW_ABS) else 'reemplaza'}] {FW_ABS}")
    print(f"  [{'edita' if mk_ch else 'sin cambios'}] {MKINITCPIO_CONF}")
    if mk_ch:
        print(f"      FILES=(...)  <- anade {FW_ABS}")
    print(f"  [{'edita' if li_ch else 'sin cambios'}] {LIMINE_CONF}")
    if li_ch:
        print(f'      + KERNEL_CMDLINE[default]+=" drm.edid_firmware={conn}:{FW_REL}"')

    if not args.apply:
        print("\n(simulacion: no se toco nada)")
        print("Para aplicar:  sudo python3 install_hdr_edid.py --apply")
        return

    # ---------------- aplicar ----------------
    print("\n--- aplicando ---")
    os.makedirs(os.path.dirname(FW_ABS), exist_ok=True)
    with open(FW_ABS, "wb") as fh:
        fh.write(patched)
    os.chmod(FW_ABS, 0o644)
    print(f"  escrito {FW_ABS}")

    if shutil.which("edid-decode"):
        res = subprocess.run(["edid-decode", FW_ABS], capture_output=True, text=True)
        if "HDR Static Metadata Data Block" not in res.stdout:
            os.remove(FW_ABS)
            sys.exit(
                "El EDID generado no valida (sin bloque HDR). Abortado, nada cambiado."
            )
        print("  verificado con edid-decode: bloque HDR presente")

    if mk_ch:
        print(f"  backup: {backup(MKINITCPIO_CONF)}")
        write_text(MKINITCPIO_CONF, mk_new)
    if li_ch:
        print(f"  backup: {backup(LIMINE_CONF)}")
        write_text(LIMINE_CONF, li_new)

    print("\n--- regenerando initramfs y arranque ---")
    regenerate()

    print(f"""
Listo. Reinicia y comprueba con:

    kscreen-doctor -o | grep -A2 {conn}

Si 'HDR:' pasa de 'incapable' a 'capable', funciono, y el interruptor
aparece en Preferencias del Sistema -> Pantalla y monitor.

Si el arranque falla: en el menu de Limine pulsa 'e', borra
'drm.edid_firmware=...' de la linea de comandos y arranca normal.
Luego: sudo python3 install_hdr_edid.py --revert
""")


if __name__ == "__main__":
    main()
