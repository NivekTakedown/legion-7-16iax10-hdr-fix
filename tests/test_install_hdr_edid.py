"""Pruebas de la logica pura del instalador.

No tocan el sistema: trabajan sobre los EDID de referencia en docs/ y sobre
cadenas de configuracion sinteticas. Se ejecutan con:

    python3 -m unittest discover -s tests -v
"""

import importlib.util
import pathlib
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
DOCS = REPO / "docs"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "install_hdr_edid", REPO / "install_hdr_edid.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


m = _load_module()

# Los 11 bytes que el panel declara dentro de su bloque DisplayID 2.0:
# Colorimetry Data Block (BT2020RGB) + HDR Static Metadata (ST2084).
PAYLOAD_ESPERADO = bytes(
    [
        0xE3, 0x05, 0x80, 0x00,              # Colorimetry Data Block: BT2020RGB
        0xE6, 0x06, 0x05, 0x01, 0x8F, 0x6A, 0x02,  # HDR Static Metadata: ST2084
    ]
)  # fmt: skip

MKINITCPIO_PRISTINO = "# comentario\nFILES=()\nHOOKS=(base systemd autodetect)\n"
LIMINE_PRISTINO = (
    'ESP_PATH="/boot"\n'
    'KERNEL_CMDLINE[default]+="quiet splash rw root=UUID=abc"\n'
    'BOOT_ORDER="*, *lts"\n'
)


class TestChecksum(unittest.TestCase):
    def test_suma_cero_modulo_256(self):
        bloque = bytearray(128)
        bloque[0] = 0x02
        bloque[127] = m.checksum(bloque)
        self.assertEqual(sum(bloque) % 256, 0)

    def test_bloque_ya_nulo(self):
        self.assertEqual(m.checksum(bytearray(128)), 0)


class TestEdidDeReferencia(unittest.TestCase):
    def setUp(self):
        self.original = bytearray((DOCS / "edid-original.bin").read_bytes())
        self.esperado = (DOCS / "edid-parcheado.bin").read_bytes()

    def test_el_original_es_valido(self):
        self.assertEqual(len(self.original), 384)
        self.assertEqual(self.original[:8], m.EDID_HEADER)
        for i in range(3):
            bloque = self.original[i * 128 : (i + 1) * 128]
            self.assertEqual(sum(bloque) % 256, 0, f"checksum del bloque {i}")

    def test_extrae_el_payload_hdr(self):
        self.assertEqual(m.find_cta_payload(self.original), PAYLOAD_ESPERADO)

    def test_el_original_no_tiene_bloque_cta(self):
        for i in range(self.original[126]):
            self.assertNotEqual(self.original[128 * (i + 1)], m.TAG_CTA_EXT)

    def test_reproduce_exactamente_el_edid_instalado(self):
        parcheado, payload = m.make_patched_edid(self.original)
        self.assertEqual(payload, PAYLOAD_ESPERADO)
        self.assertEqual(bytes(parcheado), self.esperado)

    def test_el_parcheado_tiene_checksums_validos(self):
        parcheado, _ = m.make_patched_edid(self.original)
        self.assertEqual(len(parcheado), 512)
        self.assertEqual(parcheado[126], 3)
        for i in range(4):
            bloque = parcheado[i * 128 : (i + 1) * 128]
            self.assertEqual(sum(bloque) % 256, 0, f"checksum del bloque {i}")

    def test_rechaza_un_edid_que_ya_tiene_cta(self):
        parcheado, _ = m.make_patched_edid(self.original)
        with self.assertRaises(SystemExit):
            m.make_patched_edid(bytearray(parcheado))


class TestBloqueCta(unittest.TestCase):
    def test_cabecera_y_relleno(self):
        bloque = m.build_cta_block(PAYLOAD_ESPERADO)
        self.assertEqual(len(bloque), 128)
        self.assertEqual(bloque[0], m.TAG_CTA_EXT)
        self.assertEqual(bloque[1], 0x03, "revision 3")
        self.assertEqual(bloque[2], 4 + len(PAYLOAD_ESPERADO))
        self.assertEqual(bloque[3], 0x00, "sin DTDs, sin audio, sin YCbCr")
        self.assertEqual(bloque[4 : 4 + len(PAYLOAD_ESPERADO)], PAYLOAD_ESPERADO)

    def test_el_bit_de_audio_esta_apagado(self):
        # Un panel eDP no tiene audio: anunciarlo confundiria al driver.
        self.assertEqual(m.build_cta_block(PAYLOAD_ESPERADO)[3] & 0x40, 0)


class TestConfiguracion(unittest.TestCase):
    def test_anade_a_files_vacio(self):
        nuevo, cambio = m.patch_mkinitcpio(MKINITCPIO_PRISTINO)
        self.assertTrue(cambio)
        self.assertIn(f"FILES=({m.FW_ABS})", nuevo)

    def test_conserva_entradas_previas_en_files(self):
        previo = "FILES=(/otro/archivo)\n"
        nuevo, _ = m.patch_mkinitcpio(previo)
        self.assertIn("/otro/archivo", nuevo)
        self.assertIn(m.FW_ABS, nuevo)

    def test_no_se_come_el_salto_de_linea(self):
        # Regresion: una version con re.S consumia el \n tras FILES=().
        nuevo, _ = m.patch_mkinitcpio(MKINITCPIO_PRISTINO)
        self.assertIn("HOOKS=(base systemd autodetect)", nuevo.splitlines())

    def test_anade_parametro_de_kernel(self):
        nuevo, cambio = m.patch_limine(LIMINE_PRISTINO, "eDP-1")
        self.assertTrue(cambio)
        self.assertIn("drm.edid_firmware=eDP-1:edid/edp-hdr.bin", nuevo)

    def test_idempotencia(self):
        mk, _ = m.patch_mkinitcpio(MKINITCPIO_PRISTINO)
        li, _ = m.patch_limine(LIMINE_PRISTINO, "eDP-1")
        self.assertFalse(m.patch_mkinitcpio(mk)[1])
        self.assertFalse(m.patch_limine(li, "eDP-1")[1])

    def test_round_trip_deja_los_archivos_identicos(self):
        mk, _ = m.patch_mkinitcpio(MKINITCPIO_PRISTINO)
        li, _ = m.patch_limine(LIMINE_PRISTINO, "eDP-1")
        self.assertEqual(m.unpatch(mk, m.FW_ABS)[0], MKINITCPIO_PRISTINO)
        self.assertEqual(m.unpatch(li, "drm.edid_firmware")[0], LIMINE_PRISTINO)


if __name__ == "__main__":
    unittest.main()
