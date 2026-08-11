#!/usr/bin/env bash
# Deshace el parche de EDID para HDR y devuelve el sistema a su estado previo.
# Autonomo: no necesita install_hdr_edid.py.
#
#   sudo bash restaurar_hdr.sh          # muestra que haria
#   sudo bash restaurar_hdr.sh --apply  # restaura de verdad

set -euo pipefail

FW=/lib/firmware/edid/edp-hdr.bin
MK=/etc/mkinitcpio.conf
LI=/etc/default/limine
APPLY=${1:-}

[ "$(id -u)" -eq 0 ] || { echo "Ejecutalo con sudo."; exit 1; }

newest_backup() { ls -t "$1".bak-* 2>/dev/null | head -1; }

echo "=== estado actual ==="
[ -e "$FW" ] && echo "  firmware presente: $FW" || echo "  firmware ausente (ya limpio)"
grep -n 'edp-hdr' "$MK" 2>/dev/null || echo "  $MK: sin rastro del parche"
grep -n 'drm.edid_firmware' "$LI" 2>/dev/null || echo "  $LI: sin rastro del parche"

MK_BAK=$(newest_backup "$MK" || true)
LI_BAK=$(newest_backup "$LI" || true)
echo
echo "=== backups encontrados ==="
echo "  ${MK_BAK:-(ninguno para $MK)}"
echo "  ${LI_BAK:-(ninguno para $LI)}"

if [ "$APPLY" != "--apply" ]; then
  echo
  echo "(simulacion: no se toco nada). Para restaurar:"
  echo "  sudo bash $0 --apply"
  exit 0
fi

echo
echo "=== restaurando ==="

# 1) Configuracion: preferir el backup; si no hay, quitar las lineas a mano.
if [ -n "$MK_BAK" ]; then
  cp -v "$MK_BAK" "$MK"
else
  sed -i 's#^\(FILES=(\)[^)]*\()\)#\1\2#' "$MK"
  echo "  $MK: FILES=() vaciado (sin backup disponible)"
fi

if [ -n "$LI_BAK" ]; then
  cp -v "$LI_BAK" "$LI"
else
  sed -i '/drm\.edid_firmware/d' "$LI"
  echo "  $LI: linea drm.edid_firmware eliminada (sin backup disponible)"
fi

# 2) Firmware
rm -fv "$FW"

# 3) Regenerar initramfs y entradas de arranque
echo
echo "=== regenerando ==="
if command -v limine-mkinitcpio >/dev/null 2>&1; then
  limine-mkinitcpio
else
  mkinitcpio -P
fi
command -v limine-update >/dev/null 2>&1 && limine-update

echo
echo "Restaurado. Comprueba que no quede rastro:"
echo "  grep -n 'edp-hdr\|edid_firmware' $MK $LI ; ls -l $FW"
echo "Luego reinicia."
