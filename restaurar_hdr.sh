#!/usr/bin/env bash
#
# Deshace el parche de EDID para HDR y devuelve el sistema a su estado previo.
# Autonomo: no necesita install_hdr_edid.py ni ningun otro archivo del repo.
#
# Usa las copias de seguridad con marca de tiempo si existen. Si no, elimina
# las dos lineas insertadas con sed, lo que deja los archivos identicos al
# original.

set -euo pipefail

readonly VERSION="1.0.0"
readonly FW=/lib/firmware/edid/edp-hdr.bin
readonly MK=/etc/mkinitcpio.conf
readonly LI=/etc/default/limine

usage() {
  cat <<EOF
Restaura el sistema tras aplicar el parche de EDID para HDR.

Uso:
  sudo bash ${0##*/}            muestra que haria, sin tocar nada
  sudo bash ${0##*/} --apply    restaura
  sudo bash ${0##*/} --help     esta ayuda
  sudo bash ${0##*/} --version

Deshace:
  - elimina $FW
  - vacia la entrada del firmware en FILES=() de $MK
  - elimina la linea drm.edid_firmware de $LI
  - regenera initramfs y entradas de arranque
EOF
}

# Devuelve la copia de seguridad mas reciente de $1, o cadena vacia.
newest_backup() {
  local base="$1" newest="" candidate
  for candidate in "$base".bak-*; do
    [ -e "$candidate" ] || continue
    if [ -z "$newest" ] || [ "$candidate" -nt "$newest" ]; then
      newest="$candidate"
    fi
  done
  printf '%s' "$newest"
}

regenerate() {
  if command -v limine-mkinitcpio >/dev/null 2>&1; then
    limine-mkinitcpio
  else
    mkinitcpio -P
  fi
  if command -v limine-update >/dev/null 2>&1; then
    limine-update
  fi
}

main() {
  local action="${1:-}"

  case "$action" in
    --help | -h)
      usage
      return 0
      ;;
    --version)
      printf '%s\n' "$VERSION"
      return 0
      ;;
    --apply | "") ;;
    *)
      printf 'Opcion desconocida: %s\n\n' "$action" >&2
      usage >&2
      return 2
      ;;
  esac

  if [ "$(id -u)" -ne 0 ]; then
    printf 'Ejecutalo con sudo.\n' >&2
    return 1
  fi

  printf '=== estado actual ===\n'
  if [ -e "$FW" ]; then
    printf '  firmware presente: %s\n' "$FW"
  else
    printf '  firmware ausente (ya limpio)\n'
  fi
  grep -n 'edp-hdr' "$MK" || printf '  %s: sin rastro del parche\n' "$MK"
  grep -n 'drm.edid_firmware' "$LI" || printf '  %s: sin rastro del parche\n' "$LI"

  local mk_bak li_bak
  mk_bak="$(newest_backup "$MK")"
  li_bak="$(newest_backup "$LI")"

  printf '\n=== copias de seguridad encontradas ===\n'
  printf '  %s\n' "${mk_bak:-(ninguna para $MK)}"
  printf '  %s\n' "${li_bak:-(ninguna para $LI)}"

  if [ "$action" != "--apply" ]; then
    printf '\n(simulacion: no se toco nada)\n'
    printf 'Para restaurar:  sudo bash %s --apply\n' "${0##*/}"
    return 0
  fi

  printf '\n=== restaurando ===\n'

  if [ -n "$mk_bak" ]; then
    cp -v -- "$mk_bak" "$MK"
  else
    sed -i 's#^\(FILES=(\)[^)]*\()\)#\1\2#' "$MK"
    printf '  %s: FILES=() vaciado (sin copia de seguridad disponible)\n' "$MK"
  fi

  if [ -n "$li_bak" ]; then
    cp -v -- "$li_bak" "$LI"
  else
    sed -i '/drm\.edid_firmware/d' "$LI"
    printf '  %s: linea drm.edid_firmware eliminada (sin copia)\n' "$LI"
  fi

  rm -fv -- "$FW"

  printf '\n=== regenerando ===\n'
  regenerate

  printf '\nRestaurado. Comprueba que no quede rastro:\n'
  printf "  grep -n 'edp-hdr\\|edid_firmware' %s %s ; ls -l %s\n" "$MK" "$LI" "$FW"
  printf 'Luego reinicia.\n'
}

main "$@"
