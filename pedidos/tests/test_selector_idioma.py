"""Selector de idioma de las páginas del cliente: lo que se elige manda sobre el idioma del teléfono."""
from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from carta.traducciones import textos_marcados
from mesas.models import Local, Mesa

INGLES = {"HTTP_ACCEPT_LANGUAGE": "en-US,en;q=0.9"}
ESPANOL = {"HTTP_ACCEPT_LANGUAGE": "es-CL,es;q=0.9"}


class SelectorDeIdiomaTests(TestCase):
    def setUp(self):
        local = Local.objects.create(nombre="Local selector", slug="local-selector")
        self.mesa = Mesa.objects.create(local=local, numero=7, activa=True)
        self.carta = reverse("carta:por_mesa", args=[self.mesa.codigo])

    def elegir(self, idioma, siguiente=None):
        return self.client.post(reverse("set_language"), {"language": idioma, "next": siguiente or self.carta})

    def test_la_carta_ofrece_cada_idioma_y_marca_el_actual(self):
        respuesta = self.client.get(self.carta, **ESPANOL)

        for codigo, nombre in settings.LANGUAGES:
            self.assertContains(respuesta, f'name="language" value="{codigo}"')
            self.assertContains(respuesta, f'<span class="selector-idioma__nombre">{nombre}</span>')
        self.assertContains(respuesta, 'value="es-cl" lang="es-cl" aria-current="true"')
        self.assertContains(respuesta, 'value="en" lang="en">')
        self.assertContains(respuesta, 'aria-current="true"', count=1)

    def test_a_la_vista_solo_el_idioma_actual_y_el_panel_cerrado(self):
        respuesta = self.client.get(self.carta, **INGLES)
        html = respuesta.content.decode()
        boton = html.split('class="selector-idioma__actual"')[1].split("</button>")[0]

        self.assertIn('<span aria-hidden="true">EN</span>', boton)
        self.assertIn("Language: English", boton)
        self.assertIn('aria-expanded="false"', boton)
        self.assertIn('aria-controls="selector-idioma-panel"', boton)
        self.assertContains(respuesta, 'id="selector-idioma-panel" method="post"')
        panel = html.split('id="selector-idioma-panel"')[1].split("</form>")[0]
        self.assertIn("x-cloak", panel)

    def test_mis_pedidos_tambien_tiene_el_selector(self):
        respuesta = self.client.get(reverse("pedidos:mis_pedidos", args=[self.mesa.codigo]))

        self.assertContains(respuesta, 'class="selector-idioma"')

    def test_elegir_ingles_vuelve_a_la_carta_en_ingles_aunque_el_telefono_este_en_espanol(self):
        salida = self.elegir("en")

        self.assertRedirects(salida, self.carta, fetch_redirect_response=False)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, "en")
        respuesta = self.client.get(self.carta, **ESPANOL)
        self.assertContains(respuesta, '<html lang="en">')
        self.assertContains(respuesta, "Welcome to")

    def test_elegir_espanol_manda_sobre_un_telefono_en_ingles(self):
        self.elegir("es-cl")

        respuesta = self.client.get(self.carta, **INGLES)

        self.assertContains(respuesta, '<html lang="es-CL">')
        self.assertContains(respuesta, "Bienvenido a")

    def test_un_idioma_que_no_existe_no_cambia_nada(self):
        self.elegir("xx")

        self.assertNotIn(settings.LANGUAGE_COOKIE_NAME, self.client.cookies)
        self.assertContains(self.client.get(self.carta, **ESPANOL), "Bienvenido a")

    def test_no_redirige_a_otro_sitio(self):
        salida = self.elegir("en", "https://otro-sitio.example/")

        self.assertNotIn("otro-sitio", salida["Location"])

    def test_el_panel_del_personal_sigue_en_espanol_con_la_cookie(self):
        self.elegir("en")

        respuesta = self.client.get(reverse("admin:login"))

        self.assertContains(respuesta, '<html lang="es-CL">')

    def test_la_cookie_dura_un_ano_y_no_sale_a_otros_sitios(self):
        self.elegir("en")
        cookie = self.client.cookies[settings.LANGUAGE_COOKIE_NAME]

        self.assertEqual(cookie["max-age"], 60 * 60 * 24 * 365)
        self.assertEqual(cookie["samesite"], "Lax")


class AvisosDeWebpayTraduciblesTests(TestCase):
    AVISO = "Pago rechazado. Tu carrito se conserva y el pedido no pasó a cocina."

    def test_los_avisos_quedan_marcados_para_traducir(self):
        self.assertIn((self.AVISO, None), textos_marcados())

    def test_se_guardan_en_espanol_y_se_muestran_traducidos(self):
        from django.template import Context, Template

        plantilla = Template("{% load i18n %}{% translate aviso %}")
        with translation.override("en"):
            self.assertEqual(plantilla.render(Context({"aviso": self.AVISO})),
                             "Payment declined. Your cart is saved and the order was not sent to the kitchen.")
        with translation.override("es-cl"):
            self.assertEqual(plantilla.render(Context({"aviso": self.AVISO})), self.AVISO)
