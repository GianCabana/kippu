"""Admin de Django por local: el personal ve y edita solo lo de su restaurante; el superusuario, todo."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse

from carta.models import Categoria, Producto
from pedidos.models import Cuenta, Pedido

from ..models import Local, Mesa, PerfilPersonal


def entrar(nombre, local=None, **extra):
    usuario = get_user_model().objects.create_user(username=nombre, password="Pruebas123!", is_staff=True, **extra)
    usuario.user_permissions.set(Permission.objects.filter(content_type__app_label__in=["carta", "mesas", "pedidos", "auth"]))
    if local:
        PerfilPersonal.objects.create(usuario=usuario, local=local)
    cliente = Client()
    cliente.force_login(usuario)
    return cliente


class AdminPorLocalTests(TestCase):
    def setUp(self):
        self.causa = Local.objects.create(nombre="Causa Uno", slug="causa-uno")
        self.otro = Local.objects.create(nombre="Otro Dos", slug="otro-dos")
        self.mesa_causa = Mesa.objects.create(local=self.causa, numero=1)
        self.mesa_otro = Mesa.objects.create(local=self.otro, numero=1)
        self.cat_causa = Categoria.objects.create(local=self.causa, nombre="Fondos")
        self.cat_otro = Categoria.objects.create(local=self.otro, nombre="Postres ajenos")
        self.plato_causa = Producto.objects.create(categoria=self.cat_causa, nombre="Lomo propio", precio=9000)
        self.plato_otro = Producto.objects.create(categoria=self.cat_otro, nombre="Plato ajeno", precio=5000)
        self.pedido_causa = Pedido.objects.create(mesa=self.mesa_causa, cuenta=Cuenta.objects.create(mesa=self.mesa_causa))
        self.pedido_otro = Pedido.objects.create(mesa=self.mesa_otro, cuenta=Cuenta.objects.create(mesa=self.mesa_otro))
        self.ana = entrar("ana_causa", self.causa)

    def lista(self, cliente, modelo):
        return cliente.get(reverse(f"admin:{modelo}_changelist"))

    # Listas: solo el local propio, y los filtros del costado no muestran otros locales

    def test_productos_solo_de_su_local(self):
        respuesta = self.lista(self.ana, "carta_producto")
        self.assertContains(respuesta, "Lomo propio")
        self.assertNotContains(respuesta, "Plato ajeno")
        self.assertNotContains(respuesta, "Otro Dos")

    def test_categorias_mesas_y_pedidos_solo_de_su_local(self):
        self.assertEqual(list(self.lista(self.ana, "carta_categoria").context["cl"].result_list), [self.cat_causa])
        self.assertEqual(list(self.lista(self.ana, "mesas_mesa").context["cl"].result_list), [self.mesa_causa])
        self.assertEqual(list(self.lista(self.ana, "pedidos_pedido").context["cl"].result_list), [self.pedido_causa])
        self.assertNotContains(self.lista(self.ana, "pedidos_pedido"), "Otro Dos")

    def test_solo_ve_su_local_y_no_crea_ni_borra_locales(self):
        self.assertEqual(list(self.lista(self.ana, "mesas_local").context["cl"].result_list), [self.causa])
        self.assertEqual(self.ana.get(reverse("admin:mesas_local_add")).status_code, 403)
        self.assertEqual(self.ana.get(reverse("admin:mesas_local_delete", args=[self.causa.pk])).status_code, 403)

    # Objetos de otro local: no se abren, no se editan, no se descarga su QR

    def test_no_abre_un_producto_de_otro_local(self):
        respuesta = self.ana.get(reverse("admin:carta_producto_change", args=[self.plato_otro.pk]))
        self.assertRedirects(respuesta, reverse("admin:index"))

    def test_no_edita_un_producto_de_otro_local(self):
        self.ana.post(reverse("admin:carta_producto_change", args=[self.plato_otro.pk]), {
            "nombre": "Cambiado", "categoria": self.cat_otro.pk, "precio": 1,
        })
        self.plato_otro.refresh_from_db()
        self.assertEqual(self.plato_otro.nombre, "Plato ajeno")

    def test_no_descarga_el_qr_de_una_mesa_de_otro_local(self):
        respuesta = self.ana.get(reverse("admin:mesas_mesa_qr", args=[self.mesa_otro.pk]))
        self.assertEqual(respuesta.status_code, 404)

    # Formularios: opciones del propio local y el local lo pone el servidor

    def test_las_categorias_a_elegir_son_solo_de_su_local(self):
        formulario = self.ana.get(reverse("admin:carta_producto_add")).context["adminform"].form
        self.assertEqual(list(formulario.fields["categoria"].queryset), [self.cat_causa])

    def test_no_puede_crear_un_producto_en_una_categoria_ajena(self):
        self.ana.post(reverse("admin:carta_producto_add"), {
            "nombre": "Intruso", "categoria": self.cat_otro.pk, "precio": 1000,
        })
        self.assertFalse(Producto.objects.filter(nombre="Intruso").exists())

    def test_la_mesa_nueva_queda_en_su_local_aunque_mande_otro(self):
        respuesta = self.ana.post(reverse("admin:mesas_mesa_add"), {
            "local": self.otro.pk, "numero": 2, "activa": "on",
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Mesa.objects.get(numero=2).local, self.causa)

    def test_numero_de_mesa_repetido_en_su_local_es_un_error_del_formulario(self):
        respuesta = self.ana.post(reverse("admin:mesas_mesa_add"), {"numero": 1, "activa": "on"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context["adminform"].form.errors)
        self.assertEqual(Mesa.objects.filter(local=self.causa, numero=1).count(), 1)

    # Estado del pedido y personal

    def test_el_estado_del_pedido_es_de_solo_lectura(self):
        respuesta = self.ana.get(reverse("admin:pedidos_pedido_change", args=[self.pedido_causa.pk]))
        self.assertNotIn("estado", respuesta.context["adminform"].form.fields)

    def test_solo_el_superusuario_administra_al_personal(self):
        self.assertEqual(self.lista(self.ana, "auth_user").status_code, 403)
        self.assertEqual(self.ana.get(reverse("admin:auth_user_add")).status_code, 403)
        jefe = entrar("jefe", is_superuser=True)
        self.assertEqual(self.lista(jefe, "auth_user").status_code, 200)

    # Sin local y superusuario

    def test_personal_sin_local_no_ve_nada_ni_crea(self):
        sin_local = entrar("sin_local")
        self.assertEqual(list(self.lista(sin_local, "carta_producto").context["cl"].result_list), [])
        self.assertEqual(sin_local.get(reverse("admin:mesas_mesa_add")).status_code, 403)

    def test_el_superusuario_ve_todos_los_locales(self):
        jefe = entrar("jefe_todo", is_superuser=True)
        productos = set(self.lista(jefe, "carta_producto").context["cl"].result_list)
        self.assertEqual(productos, {self.plato_causa, self.plato_otro})
