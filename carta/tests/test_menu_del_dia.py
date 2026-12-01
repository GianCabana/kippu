"""Menú del día con descuento: un solo precio vigente para la carta, el carrito, Webpay y caja."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from carta.models import DiaDestacado, GrupoOpcion, OpcionProducto, Producto
from carta.precios import aplicar_descuento, dia_de_hoy, precio_vigente
from mesas.models import Local
from pedidos.models import DetallePedido, Pedido
from pedidos.tests import test_webpay_demo as base
from pedidos.tests.test_pago_presencial import PagoPresencialBase
from pedidos.vistas_webpay import _url_resultado


class AplicarDescuentoTests(SimpleTestCase):
    def test_redondea_al_peso_mas_cercano(self):
        self.assertEqual(aplicar_descuento(13900, 25), Decimal("10425"))
        self.assertEqual(aplicar_descuento(1990, 25), Decimal("1493"))   # 1492,50 sube
        self.assertEqual(aplicar_descuento(1990, 50), Decimal("995"))
        self.assertEqual(aplicar_descuento(1999, 75), Decimal("500"))    # 499,75 sube

    def test_sin_descuento_no_cambia_el_precio(self):
        self.assertEqual(aplicar_descuento(3500, 0), Decimal("3500"))


class PrecioVigenteTests(TestCase):
    def setUp(self):
        local = Local.objects.create(nombre="Local precios", slug="local-precios")
        categoria = local.categorias.create(nombre="Fondos")
        self.producto = Producto.objects.create(categoria=categoria, nombre="Lomo", precio=12000)
        self.hoy = dia_de_hoy()

    def vigente(self):
        return precio_vigente(Producto.objects.prefetch_related("dias_destacado").get(pk=self.producto.pk))

    def test_sin_destacado_es_el_precio_de_la_carta(self):
        self.assertEqual(self.vigente(), Decimal("12000"))

    def test_con_descuento_hoy(self):
        DiaDestacado.objects.create(producto=self.producto, dia=self.hoy, descuento=50)

        self.assertEqual(self.vigente(), Decimal("6000"))

    def test_el_descuento_de_otro_dia_no_corre_hoy(self):
        DiaDestacado.objects.create(producto=self.producto, dia=(self.hoy + 1) % 7, descuento=50)

        self.assertEqual(self.vigente(), Decimal("12000"))

    def test_un_destacado_inactivo_no_descuenta(self):
        DiaDestacado.objects.create(producto=self.producto, dia=self.hoy, descuento=50, activo=False)

        self.assertEqual(self.vigente(), Decimal("12000"))

    def test_destacado_sin_descuento(self):
        DiaDestacado.objects.create(producto=self.producto, dia=self.hoy)

        self.assertEqual(self.vigente(), Decimal("12000"))

    def test_la_base_rechaza_otros_porcentajes(self):
        for porcentaje in (30, 100):
            with self.subTest(porcentaje=porcentaje), self.assertRaises(IntegrityError), transaction.atomic():
                DiaDestacado.objects.create(producto=self.producto, dia=self.hoy, descuento=porcentaje)


class MenuDelDiaEnElFlujoTests(PagoPresencialBase):
    """El producto de prueba cuesta $3.500; con 25 % queda en $2.625. Tiene un extra de $1.000."""

    aprobar = base.PagoPrevioTests.aprobar

    def setUp(self):
        super().setUp()
        DiaDestacado.objects.create(producto=self.producto, dia=dia_de_hoy(), descuento=25)
        grupo = GrupoOpcion.objects.create(producto=self.producto, nombre="Agregados", seleccion_multiple=True, max_selecciones=2)
        self.extra = OpcionProducto.objects.create(grupo=grupo, nombre="Huevo", precio_extra=1000)

    def carta(self):
        return self.client.get(reverse("carta:por_mesa", args=[self.mesa.codigo]))

    def test_la_carta_muestra_el_precio_tachado_y_el_descuento(self):
        respuesta = self.carta()

        self.assertContains(respuesta, "Precio normal:")
        self.assertContains(respuesta, "$3.500</s>")
        self.assertContains(respuesta, 'data-precio-base="2625"')
        self.assertContains(respuesta, "−25 %")

    def test_un_destacado_inactivo_no_sale_arriba_de_la_carta(self):
        DiaDestacado.objects.update(activo=False)

        respuesta = self.carta()

        self.assertNotContains(respuesta, "Precio normal:")
        self.assertNotContains(respuesta, 'class="destacado"')

    def test_el_carrito_cobra_el_precio_con_descuento(self):
        respuesta = self.carta()  # el carrito tiene 2 unidades

        self.assertContains(respuesta, 'data-total="5250"')
        self.assertContains(respuesta, 'name="subtotal_visto" value="5250"')

    def test_el_pedido_guarda_el_precio_con_descuento_y_el_original(self):
        pedido = self.pedido(subtotal_visto="5250")

        detalle = DetallePedido.objects.get(pedido=pedido)
        self.assertEqual((detalle.precio_unitario, detalle.precio_original), (Decimal("2625"), Decimal("3500")))
        self.assertEqual(pedido.detalles.get().subtotal, Decimal("5250"))

    def test_el_descuento_no_toca_los_extras(self):
        sesion = self.client.session
        sesion[f"opciones_carrito_{self.mesa.codigo}"] = {str(self.producto.pk): [self.extra.pk]}
        sesion.save()

        pedido = self.pedido()

        detalle = DetallePedido.objects.get(pedido=pedido)
        self.assertEqual((detalle.precio_unitario, detalle.precio_original), (Decimal("3625"), Decimal("4500")))

    def test_sin_descuento_no_guarda_precio_original(self):
        DiaDestacado.objects.update(descuento=0)

        detalle = DetallePedido.objects.get(pedido=self.pedido())

        self.assertEqual(detalle.precio_unitario, Decimal("3500"))
        self.assertIsNone(detalle.precio_original)

    def test_si_el_precio_cambio_no_crea_el_pedido(self):
        visto = self.carta()  # con descuento: $5.250
        self.assertContains(visto, 'name="subtotal_visto" value="5250"')
        DiaDestacado.objects.update(activo=False)  # por ejemplo, pasó la medianoche

        respuesta = self.client.post(
            reverse("pedidos:pagar_en_caja", args=[self.mesa.codigo]),
            {"propina": "10", "subtotal_visto": "5250"}, follow=True,
        )

        self.assertFalse(Pedido.objects.filter(estado=Pedido.Estado.POR_COBRAR).exists())
        self.assertContains(respuesta, "El precio de un producto cambió. Revisa tu carrito y vuelve a confirmar.")
        self.assertContains(respuesta, 'name="subtotal_visto" value="7000"')  # el carrito ya muestra el precio nuevo

    def test_un_subtotal_visto_invalido_tampoco_pasa(self):
        for valor in ("abc", "", "NaN", "sNaN", "Infinity", "-5250"):
            with self.subTest(valor=valor):
                respuesta = self.pedir(subtotal_visto=valor)

                self.assertEqual(respuesta.status_code, 302)
                self.assertFalse(Pedido.objects.filter(estado=Pedido.Estado.POR_COBRAR).exists())

    def test_webpay_cobra_con_descuento_y_el_comprobante_lo_muestra(self):
        intento = self.crear()

        self.assertEqual(intento.subtotal, Decimal("5250"))
        self.aprobar(intento)
        html = self.client.get(_url_resultado(intento.pk)).content.decode()
        self.assertIn("Precio normal:", html)
        self.assertIn("$7.000</s>", html)

    def test_mis_pedidos_muestra_el_tachado(self):
        self.cobrar(self.pedido())

        respuesta = self.client.get(reverse("pedidos:mis_pedidos", args=[self.mesa.codigo]))

        self.assertContains(respuesta, "$7.000</s>")
