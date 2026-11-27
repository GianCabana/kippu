"""En pantalla se dice "anular", nunca "cancelar": en Chile "cancelar" también significa pagar."""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

CANCELAR = re.compile(r"canc[eé]l", re.IGNORECASE)
PO = Path(settings.BASE_DIR) / "locale" / "en" / "LC_MESSAGES" / "django.po"
CAJA = Path(settings.BASE_DIR) / "pedidos" / "templates" / "pedidos" / "fragmentos" / "caja_listas.html"


class TextosAnularTests(SimpleTestCase):
    def test_ningun_texto_del_cliente_dice_cancelar(self):
        textos = re.findall(r'^msgid "(.+)"$', PO.read_text(encoding="utf-8"), re.MULTILINE)

        self.assertEqual([t for t in textos if CANCELAR.search(t)], [])

    def test_los_botones_de_caja_para_no_confirmar_dicen_volver(self):
        html = CAJA.read_text(encoding="utf-8")

        self.assertNotIn(">Cancelar<", html)
        self.assertIn(">Volver<", html)
