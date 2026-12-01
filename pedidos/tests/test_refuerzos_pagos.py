"""Refuerzos de pagos: tope de pedidos por pagar en caja, pago ya registrado, vuelta de Webpay, admin y señal de agregar."""
from django.contrib.auth import get_user_model
from django.test import Client, override_settings
from django.urls import reverse

from ..models import IntentoWebpay, Pago, Pedido
from ..presencial import MAXIMO_POR_COBRAR_POR_MESA
from .test_pago_presencial import POR_COBRAR, PagoPresencialBase


class TopePorCobrarPorMesaTests(PagoPresencialBase):
    def test_no_deja_pasar_del_tope_aunque_sean_telefonos_distintos(self):
        for _ in range(MAXIMO_POR_COBRAR_POR_MESA):
            otro = Client()
            self.llenar(otro)
            self.pedir(otro)
        respuesta = self.client.post(reverse("pedidos:pagar_en_caja", args=[self.mesa.codigo]),
                                     {"propina": "10"}, follow=True)
        self.assertEqual(Pedido.objects.filter(mesa=self.mesa, estado=POR_COBRAR).count(), MAXIMO_POR_COBRAR_POR_MESA)
        self.assertContains(respuesta, "Esta mesa ya tiene varios pedidos esperando pago en caja.")

    def test_al_cobrar_uno_se_libera_un_cupo(self):
        pedidos = []
        for _ in range(MAXIMO_POR_COBRAR_POR_MESA):
            otro = Client()
            self.llenar(otro)
            pedidos.append(self.pedido(otro))
        self.cobrar(pedidos[0])
        self.pedir()
        self.assertEqual(Pedido.objects.filter(mesa=self.mesa, estado=POR_COBRAR).count(), MAXIMO_POR_COBRAR_POR_MESA)


class PagoYaRegistradoTests(PagoPresencialBase):
    def test_un_pedido_con_pago_no_vuelve_a_quedar_por_cobrar(self):
        intento = self.crear()
        IntentoWebpay.objects.filter(pk=intento.pk).update(estado=IntentoWebpay.Estado.RECHAZADO)
        Pago.objects.create(cuenta=intento.cuenta, pedido=intento.pedido, monto=intento.monto, metodo="efectivo")

        self.pedir(propina="0")

        intento.pedido.refresh_from_db()
        self.assertEqual(intento.pedido.estado, Pedido.Estado.SIN_PAGAR)
        self.assertFalse(Pedido.objects.filter(estado=POR_COBRAR).exists())


class VueltaDeWebpayTests(PagoPresencialBase):
    @override_settings(PUBLIC_BASE_URL="https://kippu.ejemplo")
    def test_la_vuelta_sale_de_la_configuracion_y_no_del_host(self):
        self.iniciar()
        return_url = self.sdk.create.call_args.args[3]
        self.assertEqual(return_url, "https://kippu.ejemplo" + reverse("pedidos:webpay_retorno"))


class PedidoSoloLecturaEnAdminTests(PagoPresencialBase):
    def test_ni_el_superusuario_edita_un_pedido(self):
        pedido = self.pedido()
        jefe = get_user_model().objects.create_superuser(username="jefe_pedidos", password="Pruebas123!")
        cliente = Client()
        cliente.force_login(jefe)
        url = reverse("admin:pedidos_pedido_change", args=[pedido.pk])

        self.assertEqual(cliente.get(url).status_code, 200)
        self.assertEqual(cliente.post(url, {"nombre": "Cambiado"}).status_code, 403)
        pedido.refresh_from_db()
        self.assertNotEqual(pedido.nombre, "Cambiado")


class SenalDeAgregadoTests(PagoPresencialBase):
    def agregar(self):
        return self.client.post(reverse("pedidos:agregar", args=[self.mesa.codigo, self.producto.pk]),
                                HTTP_HX_REQUEST="true")

    def test_avisa_solo_cuando_de_verdad_agrega(self):
        self.assertEqual(self.agregar().headers.get("HX-Trigger"), "kippu-agregado")
        self.llenar(self.client, cantidad=20)
        sin_agregar = self.agregar()
        self.assertEqual(sin_agregar.status_code, 200)
        self.assertNotIn("HX-Trigger", sin_agregar.headers)
