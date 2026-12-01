"""Portugués de Brasil como tercer idioma de las páginas del cliente."""
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import formats, translation

from carta.management.commands import cargar_casa_causa as semilla
from carta.models import Categoria, GrupoOpcion, OpcionProducto, Producto, idiomas_de_traduccion
from mesas.models import Local, Mesa

PORTUGUES = {"HTTP_ACCEPT_LANGUAGE": "pt-BR,pt;q=0.9"}


class PaginasEnPortuguesTests(TestCase):
    def setUp(self):
        self.local = Local.objects.create(nombre="Local portugués", slug="local-portugues")
        self.mesa = Mesa.objects.create(local=self.local, numero=7, activa=True)
        fondos = Categoria.objects.create(local=self.local, nombre="Fondos")
        fondos.traducciones.create(idioma="pt-br", nombre="Pratos principais")
        fondos.traducciones.create(idioma="en", nombre="Main courses")
        lomo = Producto.objects.create(categoria=fondos, nombre="Seco de cordero", precio=15900, descripcion="Cordero guisado.")
        lomo.traducciones.create(idioma="pt-br", nombre="Seco de cordeiro", descripcion="Cordeiro cozido lentamente.")
        Producto.objects.create(categoria=fondos, nombre="Cau cau", precio=11200)
        grupo = GrupoOpcion.objects.create(producto=lomo, nombre="Acompañamiento", requerido=True)
        grupo.traducciones.create(idioma="pt-br", nombre="Acompanhamento")
        opcion = OpcionProducto.objects.create(grupo=grupo, nombre="Arroz blanco")
        opcion.traducciones.create(idioma="pt-br", nombre="Arroz branco")

    def carta(self, **cabeceras):
        return self.client.get(reverse("carta:por_mesa", args=[self.mesa.codigo]), **cabeceras)

    def test_telefono_en_portugues_ve_la_carta_en_portugues(self):
        respuesta = self.carta(**PORTUGUES)

        self.assertContains(respuesta, '<html lang="pt-BR">')
        self.assertEqual(respuesta["Content-Language"], "pt-br")
        self.assertContains(respuesta, "Boas-vindas ao")
        self.assertContains(respuesta, "Mesa 7")
        self.assertContains(respuesta, "Pratos principais")
        self.assertContains(respuesta, "Seco de cordeiro")
        self.assertContains(respuesta, "Cordeiro cozido lentamente.")
        self.assertContains(respuesta, "Acompanhamento")
        self.assertContains(respuesta, "Arroz branco")
        self.assertNotContains(respuesta, "Bienvenido a")
        self.assertNotContains(respuesta, "Main courses")

    def test_sin_traduccion_al_portugues_muestra_el_espanol(self):
        self.assertContains(self.carta(**PORTUGUES), "Cau cau")

    def test_portugues_de_portugal_usa_el_de_brasil(self):
        respuesta = self.carta(HTTP_ACCEPT_LANGUAGE="pt-PT,pt;q=0.9")

        self.assertEqual(respuesta["Content-Language"], "pt-br")

    def test_el_selector_ofrece_los_tres_idiomas(self):
        respuesta = self.carta()

        for codigo, sigla in (("es-cl", "ES"), ("en", "EN"), ("pt-br", "PT")):
            with self.subTest(idioma=codigo):
                self.assertContains(respuesta, f'value="{codigo}" lang="{codigo}"')
                self.assertContains(respuesta, f'<span class="selector-idioma__codigo" aria-hidden="true">{sigla}</span>')

    def test_elegir_portugues_en_el_selector(self):
        carta = reverse("carta:por_mesa", args=[self.mesa.codigo])
        self.client.post(reverse("set_language"), {"language": "pt-br", "next": carta})

        self.assertContains(self.client.get(carta), "Boas-vindas ao")

    def test_mis_pedidos_en_portugues(self):
        respuesta = self.client.get(reverse("pedidos:mis_pedidos", args=[self.mesa.codigo]), **PORTUGUES)

        self.assertContains(respuesta, "MEUS PEDIDOS")


class FormatoEnPortuguesTests(SimpleTestCase):
    def test_los_pesos_llevan_punto_de_miles(self):
        with translation.override("pt-br"):
            self.assertEqual(formats.number_format(15900, use_l10n=True, force_grouping=True), "15.900")


class SemillaCompletaEnCadaIdiomaTests(SimpleTestCase):
    def nombres_de_la_carta(self):
        categorias, productos, grupos, opciones = set(), set(), set(), set()
        for categoria, platos in semilla.CARTA_CASA_CAUSA:
            categorias.add(categoria)
            for nombre, _precio, _disponible, _mayor_edad, grupos_plato in platos:
                productos.add(nombre)
                for grupo, _requerido, _multiple, _maximo, opciones_grupo in grupos_plato:
                    grupos.add(grupo)
                    opciones.update(opcion for opcion, _extra in opciones_grupo)
        return categorias, productos, grupos, opciones

    def test_la_semilla_cubre_cada_idioma_de_settings(self):
        self.assertEqual(set(semilla.TRADUCCIONES), {codigo for codigo, _nombre in idiomas_de_traduccion()})

    def test_cada_texto_de_la_carta_tiene_traduccion(self):
        esperados = self.nombres_de_la_carta()
        for idioma, diccionarios in semilla.TRADUCCIONES.items():
            for tipo, nombres, diccionario in zip(("categorías", "productos", "grupos", "opciones"), esperados, diccionarios):
                with self.subTest(idioma=idioma, tipo=tipo):
                    self.assertEqual(sorted(nombres - set(diccionario)), [])
            for nombre, (traducido, descripcion) in diccionarios[1].items():
                with self.subTest(idioma=idioma, producto=nombre):
                    self.assertTrue(traducido and descripcion)
