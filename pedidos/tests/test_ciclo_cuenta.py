"""Ciclo de la cuenta: cerrar el servicio cierra lo que se puede, y Mis pedidos muestra la visita cerrada por un tiempo."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from mesas.models import Local, Mesa, PerfilPersonal

from ..models import Cuenta, Pedido
from ..views import VISITA_CERRADA_VISIBLE
from .test_mis_pedidos import MisPedidosBase


class CerrarServicioCierraCuentasTests(MisPedidosBase):
    def setUp(self):
        super().setUp()
        usuario = get_user_model().objects.create_user(username="caja_ciclo", password="Pruebas123!", is_staff=True)
        PerfilPersonal.objects.create(usuario=usuario, local=self.mesa.local)
        self.caja = Client()
        self.caja.force_login(usuario)
        self.url_servicio = reverse("pedidos:cambiar_servicio")

    def estado(self, cuenta):
        cuenta.refresh_from_db()
        return cuenta.estado

    def test_cierra_la_cuenta_ya_entregada(self):
        self.crear_pedido("entregado")
        respuesta = self.caja.post(self.url_servicio, {"accion": "cerrar"}, follow=True)
        self.assertEqual(self.estado(self.cuenta), Cuenta.Estado.CERRADA)
        self.assertContains(respuesta, "Mesas cerradas: 1.")

    def test_deja_abierta_la_que_tiene_algo_pendiente_y_avisa_por_que(self):
        self.crear_pedido("pendiente")
        respuesta = self.caja.post(self.url_servicio, {"accion": "cerrar"}, follow=True)
        self.assertEqual(self.estado(self.cuenta), Cuenta.Estado.ABIERTA)
        self.assertContains(respuesta, f"Siguen abiertas: Mesa {self.mesa.numero} (Falta entregar")

    def test_no_toca_las_cuentas_de_otro_local(self):
        otro = Local.objects.create(nombre="Otro local", slug="otro-local")
        cuenta_ajena = Cuenta.objects.create(mesa=Mesa.objects.create(local=otro, numero=1))
        self.caja.post(self.url_servicio, {"accion": "cerrar"})
        self.assertEqual(self.estado(cuenta_ajena), Cuenta.Estado.ABIERTA)

    def test_abrir_el_servicio_no_cierra_cuentas(self):
        self.crear_pedido("entregado")
        self.caja.post(self.url_servicio, {"accion": "abrir"})
        self.assertEqual(self.estado(self.cuenta), Cuenta.Estado.ABIERTA)


class VisitaCerradaEnMisPedidosTests(MisPedidosBase):
    def cerrar_visita(self, hace=timedelta(hours=1)):
        Cuenta.objects.filter(pk=self.cuenta.pk).update(estado=Cuenta.Estado.CERRADA, cerrada=timezone.now() - hace)

    def test_muestra_el_comprobante_de_la_visita_recien_cerrada(self):
        self.crear_pedido("entregado")
        self.cerrar_visita()
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, "Tu visita ya se cerró.")
        self.assertContains(respuesta, "$15.290")
        self.assertContains(respuesta, "Ir a la carta")
        self.assertNotContains(respuesta, "Pedir algo más")
        self.assertNotContains(respuesta, f'hx-get="{self.url_estado}"')

    def test_despues_del_plazo_ya_no_la_muestra(self):
        self.crear_pedido("entregado")
        self.cerrar_visita(hace=VISITA_CERRADA_VISIBLE + timedelta(minutes=1))
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, "Aún no tienes pedidos en esta visita.")
        self.assertNotContains(respuesta, "Tu visita ya se cerró.")

    def test_otro_navegador_no_ve_la_visita_cerrada(self):
        self.crear_pedido("entregado")
        self.cerrar_visita()
        respuesta = Client().get(self.url)
        self.assertNotContains(respuesta, "$15.290")
        self.assertNotContains(respuesta, "Tu visita ya se cerró.")

    def test_si_ya_pidio_en_la_visita_nueva_muestra_solo_esa(self):
        anterior = self.crear_pedido("entregado")
        self.cerrar_visita()
        self.cuenta = Cuenta.objects.create(mesa=self.mesa)
        nuevo = self.crear_pedido("pendiente")
        pedidos = list(self.client.get(self.url).context["pedidos"])
        self.assertEqual(pedidos, [nuevo])
        self.assertNotIn(anterior, pedidos)

    def test_la_consulta_automatica_se_detiene_con_la_visita_cerrada(self):
        self.crear_pedido("entregado")
        self.cerrar_visita()
        self.assertEqual(self.client.get(self.url_estado).status_code, 286)

    def test_no_se_puede_anular_un_pedido_de_una_visita_cerrada(self):
        pedido = self.crear_pedido(Pedido.Estado.POR_COBRAR, pagado=False)
        self.cerrar_visita()
        url = reverse("pedidos:cancelar_por_cobrar", args=[self.mesa.codigo, pedido.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.POR_COBRAR)
