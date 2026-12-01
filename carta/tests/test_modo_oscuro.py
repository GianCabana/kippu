"""Modo oscuro de las páginas del cliente: sigue al teléfono hasta que el cliente elige con el botón sol/luna."""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from config.tema import COOKIE_TEMA
from mesas.models import Local, Mesa

KIPPU_CSS = Path(settings.BASE_DIR) / "static" / "css" / "kippu.css"


class TemaDeLaPaginaTests(TestCase):
    def setUp(self):
        local = Local.objects.create(nombre="Local tema", slug="local-tema")
        self.mesa = Mesa.objects.create(local=local, numero=3, activa=True)
        self.carta = reverse("carta:por_mesa", args=[self.mesa.codigo])

    def con_cookie(self, valor):
        self.client.cookies[COOKIE_TEMA] = valor
        return self.client.get(self.carta)

    def test_sin_eleccion_sigue_al_telefono(self):
        self.assertContains(self.client.get(self.carta), 'class="tema-auto"')

    def test_la_eleccion_del_cliente_manda(self):
        for tema in ("oscuro", "claro"):
            with self.subTest(tema=tema):
                self.assertContains(self.con_cookie(tema), f'class="tema-{tema}"')

    def test_un_valor_raro_en_la_cookie_vuelve_a_seguir_al_telefono(self):
        for valor in ("rojo", '"><script>', ""):
            with self.subTest(valor=valor):
                respuesta = self.con_cookie(valor)
                self.assertContains(respuesta, 'class="tema-auto"')
                self.assertNotContains(respuesta, "<script>alert")

    def test_mis_pedidos_tambien_respeta_la_eleccion(self):
        self.client.cookies[COOKIE_TEMA] = "oscuro"
        respuesta = self.client.get(reverse("pedidos:mis_pedidos", args=[self.mesa.codigo]))

        self.assertContains(respuesta, 'class="tema-oscuro"')

    def test_el_panel_del_personal_no_tiene_modo_oscuro(self):
        self.client.cookies[COOKIE_TEMA] = "oscuro"
        respuesta = self.client.get(reverse("admin:login"))

        self.assertContains(respuesta, '<html lang="es-CL">')
        self.assertNotContains(respuesta, "tema-oscuro")

    def test_la_carta_tiene_el_boton_sol_luna(self):
        respuesta = self.client.get(self.carta)

        self.assertContains(respuesta, 'class="selector-tema" type="button" aria-label="Modo oscuro" aria-pressed="false"')
        self.assertContains(respuesta, "kippu_tema=")

    def test_la_respuesta_varia_segun_la_cookie(self):
        self.assertIn("Cookie", self.client.get(self.carta)["Vary"])


class HojaDelModoOscuroTests(SimpleTestCase):
    def bloque(self, selector):
        css = KIPPU_CSS.read_text(encoding="utf-8")
        cuerpo = re.search(re.escape(selector) + r"\s*\{(.*?)\}", css, re.S).group(1)
        return sorted(linea.strip() for linea in cuerpo.splitlines() if linea.strip())

    def test_los_dos_bloques_oscuros_son_iguales(self):
        self.assertEqual(
            self.bloque(".tema-oscuro body:not(.tk-pantalla)"),
            self.bloque(".tema-auto body:not(.tk-pantalla)"),
        )

    def test_la_paleta_solo_cambia_dentro_de_un_tema(self):
        css = re.sub(r"/\*.*?\*/", "", KIPPU_CSS.read_text(encoding="utf-8"), flags=re.S)
        for selector in re.findall(r"([^{}]+)\{[^{}]*--papel:", css):
            with self.subTest(selector=selector.strip()):
                self.assertRegex(selector.strip(), r"^(:root|\.tema-(oscuro|auto) body:not\(\.tk-pantalla\))$")
