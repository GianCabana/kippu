"""Tablas de traducción de la carta: una fila por objeto e idioma, y el español si falta."""
import shutil
import tempfile
from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.db import IntegrityError, connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation

from carta.idioma import traducir
from carta.models import (
    Categoria, GrupoOpcion, OpcionProducto, Producto, ProductoTraduccion, idiomas_de_traduccion,
)
from mesas.models import Local, Mesa

INGLES = {"HTTP_ACCEPT_LANGUAGE": "en-US,en;q=0.9"}


class ModeloDeTraduccionTests(TestCase):
    def setUp(self):
        local = Local.objects.create(nombre="Local traducciones", slug="local-traducciones")
        self.categoria = Categoria.objects.create(local=local, nombre="Fondos")
        self.producto = Producto.objects.create(
            categoria=self.categoria, nombre="Cau cau", precio=11200, descripcion="Guiso.",
        )

    def test_los_idiomas_son_los_de_settings_sin_el_espanol(self):
        codigos = [codigo for codigo, _nombre in idiomas_de_traduccion()]

        self.assertNotIn(settings.LANGUAGE_CODE, codigos)
        self.assertEqual(codigos, [c for c, _n in settings.LANGUAGES if c != settings.LANGUAGE_CODE])

    def test_una_sola_fila_por_objeto_e_idioma(self):
        self.producto.traducciones.create(idioma="en", nombre="Tripe stew")

        with self.assertRaises(IntegrityError):
            self.producto.traducciones.create(idioma="en", nombre="Otra")

    def test_cada_texto_vacio_cae_al_espanol(self):
        self.producto.traducciones.create(idioma="en", nombre="", descripcion="Tripe stew.")

        with translation.override("en"):
            self.assertEqual(traducir(self.producto, "nombre"), "Cau cau")
            self.assertEqual(traducir(self.producto, "descripcion"), "Tripe stew.")

    def test_en_espanol_no_usa_la_traduccion(self):
        self.producto.traducciones.create(idioma="en", nombre="Tripe stew")

        with translation.override(settings.LANGUAGE_CODE):
            self.assertEqual(traducir(self.producto, "nombre"), "Cau cau")

    def test_sin_objeto_devuelve_vacio(self):
        with translation.override("en"):
            self.assertEqual(traducir(None, "nombre"), "")


class CartaSinConsultasPorPlatoTests(TestCase):
    """Las traducciones vienen con prefetch_related: más platos no son más consultas."""

    def setUp(self):
        self.local = Local.objects.create(nombre="Local consultas", slug="local-consultas")
        self.mesa = Mesa.objects.create(local=self.local, numero=1, activa=True)
        self.categoria = Categoria.objects.create(local=self.local, nombre="Fondos")
        self.categoria.traducciones.create(idioma="en", nombre="Main courses")
        self.agregar_platos(2)

    def agregar_platos(self, cantidad):
        for _ in range(cantidad):
            numero = Producto.objects.count() + 1
            producto = Producto.objects.create(categoria=self.categoria, nombre=f"Plato {numero}", precio=1000)
            producto.traducciones.create(idioma="en", nombre=f"Dish {numero}")
            grupo = GrupoOpcion.objects.create(producto=producto, nombre="Tamaño")
            grupo.traducciones.create(idioma="en", nombre="Size")
            opcion = OpcionProducto.objects.create(grupo=grupo, nombre="Grande")
            opcion.traducciones.create(idioma="en", nombre="Large")

    def consultas_de_la_carta(self):
        # Cliente nuevo cada vez: con una sesión ya creada, la página hace otras consultas.
        self.client = self.client_class()
        with CaptureQueriesContext(connection) as consultas:
            respuesta = self.client.get(reverse("carta:por_mesa", args=[self.mesa.codigo]), **INGLES)
        self.assertEqual(respuesta.status_code, 200)
        return len(consultas), respuesta

    def test_la_cantidad_de_consultas_no_crece_con_los_platos(self):
        con_dos, _ = self.consultas_de_la_carta()
        self.agregar_platos(4)

        con_seis, respuesta = self.consultas_de_la_carta()

        self.assertEqual(con_seis, con_dos)
        self.assertContains(respuesta, "Dish 6")
        self.assertContains(respuesta, "Large")


class SemillaDeTraduccionesTests(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        ajuste = override_settings(MEDIA_ROOT=media)
        ajuste.enable()
        self.addCleanup(ajuste.disable)

    def cargar(self):
        call_command("cargar_casa_causa", stdout=StringIO())

    def test_carga_el_ingles_en_las_tablas(self):
        self.cargar()

        seco = ProductoTraduccion.objects.get(producto__nombre="Seco de cordero", idioma="en")
        self.assertEqual(seco.nombre, "Lamb seco")
        self.assertTrue(seco.descripcion.startswith("Lamb slowly stewed"))
        self.assertTrue(Categoria.objects.get(nombre="Fondos").traducciones.filter(nombre="Main courses").exists())

    def test_no_duplica_ni_pisa_lo_escrito_en_el_admin(self):
        self.cargar()
        ProductoTraduccion.objects.filter(producto__nombre="Lomo saltado", idioma="en").update(nombre="House lomo")
        filas = ProductoTraduccion.objects.count()

        self.cargar()

        self.assertEqual(ProductoTraduccion.objects.count(), filas)
        self.assertEqual(ProductoTraduccion.objects.get(producto__nombre="Lomo saltado", idioma="en").nombre, "House lomo")

    def test_completa_un_texto_que_quedo_vacio(self):
        self.cargar()
        ProductoTraduccion.objects.filter(producto__nombre="Cau cau", idioma="en").update(descripcion="")

        self.cargar()

        self.assertTrue(ProductoTraduccion.objects.get(producto__nombre="Cau cau", idioma="en").descripcion)


class MigracionDeColumnasATablasTests(TransactionTestCase):
    """carta/0008 copia el inglés de las columnas *_en a filas "en", y al revertir lo devuelve."""

    serialized_rollback = True
    antes = [("carta", "0007_nombres_en_ingles")]
    despues = [("carta", "0008_traducciones")]

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.migrate(destino)
        return MigrationExecutor(connection).loader.project_state(destino).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        self.migrar(executor.loader.graph.leaf_nodes())

    def test_copia_el_ingles_y_lo_devuelve_al_revertir(self):
        apps = self.migrar(self.antes)
        # mesas sigue en su última migración: su modelo actual calza con la tabla.
        local = Local.objects.create(nombre="Local migración", slug="local-migracion")
        categoria = apps.get_model("carta", "Categoria").objects.create(local_id=local.pk, nombre="Fondos", nombre_en="Main courses")
        Producto0007 = apps.get_model("carta", "Producto")
        lomo = Producto0007.objects.create(categoria=categoria, nombre="Lomo", precio=1, nombre_en="Beef", descripcion_en="Stir-fried.")
        solo_descripcion = Producto0007.objects.create(categoria=categoria, nombre="Cau", precio=1, descripcion_en="Stew.")
        sin_ingles = Producto0007.objects.create(categoria=categoria, nombre="Seco", precio=1)
        grupo = apps.get_model("carta", "GrupoOpcion").objects.create(producto=lomo, nombre="Tamaño", nombre_en="Size")
        apps.get_model("carta", "OpcionProducto").objects.create(grupo=grupo, nombre="Grande", nombre_en="Large")

        apps = self.migrar(self.despues)
        ProductoTraduccion0008 = apps.get_model("carta", "ProductoTraduccion")
        self.assertEqual(apps.get_model("carta", "CategoriaTraduccion").objects.get(categoria_id=categoria.pk).nombre, "Main courses")
        self.assertEqual(
            (ProductoTraduccion0008.objects.get(producto_id=lomo.pk).nombre, ProductoTraduccion0008.objects.get(producto_id=lomo.pk).descripcion),
            ("Beef", "Stir-fried."),
        )
        self.assertEqual(ProductoTraduccion0008.objects.get(producto_id=solo_descripcion.pk).nombre, "")
        self.assertFalse(ProductoTraduccion0008.objects.filter(producto_id=sin_ingles.pk).exists())
        self.assertEqual(apps.get_model("carta", "GrupoOpcionTraduccion").objects.get().nombre, "Size")
        self.assertEqual(apps.get_model("carta", "OpcionProductoTraduccion").objects.get().nombre, "Large")
        self.assertTrue(all(fila.idioma == "en" for fila in ProductoTraduccion0008.objects.all()))

        apps = self.migrar(self.antes)
        lomo = apps.get_model("carta", "Producto").objects.get(pk=lomo.pk)
        self.assertEqual((lomo.nombre_en, lomo.descripcion_en), ("Beef", "Stir-fried."))
        self.assertEqual(apps.get_model("carta", "Categoria").objects.get(pk=categoria.pk).nombre_en, "Main courses")
        self.assertEqual(apps.get_model("carta", "OpcionProducto").objects.get().nombre_en, "Large")


class AdminDeTraduccionesTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model

        self.client.force_login(get_user_model().objects.create_superuser("admin-traducciones", password="x-no-se-usa"))
        local = Local.objects.create(nombre="Local admin", slug="local-admin")
        self.categoria = Categoria.objects.create(local=local, nombre="Fondos")
        self.producto = Producto.objects.create(categoria=self.categoria, nombre="Cau cau", precio=11200)
        self.grupo = GrupoOpcion.objects.create(producto=self.producto, nombre="Tamaño")
        self.opcion = OpcionProducto.objects.create(grupo=self.grupo, nombre="Grande")

    def test_cada_ficha_muestra_sus_traducciones(self):
        for modelo, objeto in (
            ("categoria", self.categoria), ("producto", self.producto),
            ("grupoopcion", self.grupo), ("opcionproducto", self.opcion),
        ):
            with self.subTest(modelo=modelo):
                respuesta = self.client.get(reverse(f"admin:carta_{modelo}_change", args=[objeto.pk]))
                self.assertContains(respuesta, "Traducciones (si falta un idioma, se muestra el español)")
                self.assertContains(respuesta, '<option value="en">English</option>', html=True)
                self.assertNotContains(respuesta, '<option value="es-cl">')
