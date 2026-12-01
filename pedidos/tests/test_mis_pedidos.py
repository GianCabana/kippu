from datetime import timedelta

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from carta.models import Categoria, Producto
from mesas.models import Local, Mesa

from ..models import Cuenta, DetallePedido, Pago, Pedido


class MisPedidosBase(TestCase):
    def setUp(self):
        self.mesa = Mesa.objects.create(local=Local.objects.create(nombre='Local de prueba', slug='local-de-prueba'), numero=994, activa=True)
        self.cuenta = Cuenta.objects.create(mesa=self.mesa)
        categoria = Categoria.objects.create(local=self.mesa.local, nombre='Ticket')
        self.producto = Producto.objects.create(nombre='Lomo saltado', categoria=categoria, precio=13900)
        self.url = reverse('pedidos:mis_pedidos', args=[self.mesa.codigo])
        self.url_estado = reverse('pedidos:mis_pedidos_estado', args=[self.mesa.codigo])

    def crear_pedido(self, estado, pagado=True, cliente=None):
        cliente = cliente or self.client
        pedido = Pedido.objects.create(mesa=self.mesa, cuenta=self.cuenta, estado=estado, propina=1390)
        DetallePedido.objects.create(pedido=pedido, producto=self.producto, nombre_producto='Lomo saltado',
                                     precio_unitario=13900, cantidad=1)
        if pagado:
            Pago.objects.create(cuenta=self.cuenta, pedido=pedido, monto=15290, metodo='webpay')
        sesion = cliente.session
        sesion[f'pedidos_{self.mesa.codigo}'] = sesion.get(f'pedidos_{self.mesa.codigo}', []) + [pedido.pk]
        sesion.save()
        return pedido


class MisPedidosTicketTests(MisPedidosBase):
    def test_pedido_pagado_en_cola(self):
        self.crear_pedido('pendiente')
        r = self.client.get(self.url)
        self.assertContains(r, 'Pagado')
        self.assertContains(r, 'En cocina · en cola')
        self.assertContains(r, '$15.290')
        self.assertContains(r, 'class="tk-pasos"')
        self.assertContains(r, 'Pedir algo más')
        self.assertNotContains(r, 'http-equiv="refresh"')
        self.assertContains(r, f'hx-get="{self.url_estado}"')

    def test_titulo_y_aviso_para_lector_de_pantalla(self):
        self.crear_pedido('pendiente')
        r = self.client.get(self.url)
        self.assertContains(r, '<h1 class="tk-etiqueta">MIS PEDIDOS</h1>', html=True)
        self.assertContains(r, 'role="status" id="aviso-estado"')
        self.assertContains(r, 'data-anuncio="Tu pedido llegó a cocina."')

    def test_ticket_muestra_metodo_de_pago_en_caja(self):
        self.crear_pedido('pendiente')
        self.assertContains(self.client.get(self.url), 'WEBPAY · ')
        for metodo, texto in (('efectivo', 'EFECTIVO'), ('debito', 'DÉBITO'), ('credito', 'CRÉDITO')):
            Pago.objects.update(metodo=metodo)
            self.assertContains(self.client.get(self.url), f'PAGADO EN CAJA · {texto} · ')

    def test_sin_pedidos_reales_invita_a_ir_a_la_carta(self):
        self.assertContains(self.client.get(self.url), 'Ir a la carta')
        for estado in ('sin_pagar', 'cancelado'):
            with self.subTest(estado=estado):
                Pedido.objects.all().delete()
                self.crear_pedido(estado, pagado=False)
                r = self.client.get(self.url)
                self.assertContains(r, 'Ir a la carta')
                self.assertNotContains(r, 'Pedir algo más')

    def test_pedido_por_pagar_en_caja_invita_a_pedir_algo_mas(self):
        self.crear_pedido('por_cobrar', pagado=False)
        self.assertContains(self.client.get(self.url), 'Pedir algo más')

    def test_anulado_sin_pago_antiguo_no_se_muestra(self):
        anulado = self.crear_pedido('cancelado', pagado=False)
        self.crear_pedido('pendiente')
        r = self.client.get(self.url)
        self.assertNotContains(r, f'#{anulado.pk} · ')
        self.assertNotContains(r, 'Anulado')
        self.assertNotContains(self.client.get(self.url_estado), f'sello-{anulado.pk}')

    def test_anulado_sin_pago_se_muestra_si_es_el_mas_reciente(self):
        self.crear_pedido('entregado')
        anulado = self.crear_pedido('cancelado', pagado=False)
        r = self.client.get(self.url)
        self.assertContains(r, f'PEDIDO #{anulado.pk} · ')
        self.assertContains(r, 'Anulado')

    def test_anulado_con_pago_siempre_se_muestra(self):
        anulado = self.crear_pedido('cancelado')
        self.crear_pedido('pendiente')
        self.assertContains(self.client.get(self.url), f'#{anulado.pk} · ')

    def test_sin_pedidos_activos_no_hay_aviso_en_vivo(self):
        self.crear_pedido('entregado')
        self.assertNotContains(self.client.get(self.url), 'id="aviso-estado"')

    def test_estados_de_la_linea_de_tiempo(self):
        pedido = self.crear_pedido('en_preparacion')
        self.assertContains(self.client.get(self.url), 'En cocina · preparando')
        Pedido.objects.filter(pk=pedido.pk).update(estado='listo')
        self.assertContains(self.client.get(self.url), 'Te lo llevamos a la mesa')

    def test_pago_pendiente_y_cancelado(self):
        self.crear_pedido('sin_pagar', pagado=False)
        r = self.client.get(self.url)
        self.assertContains(r, 'Pago pendiente')
        Pedido.objects.update(estado='cancelado')
        r = self.client.get(self.url)
        self.assertContains(r, 'Anulado')
        self.assertNotContains(r, 'class="tk-pasos"')

    def test_pedidos_anteriores_como_ticket_corto(self):
        self.crear_pedido('entregado')
        self.crear_pedido('pendiente')
        r = self.client.get(self.url)
        self.assertContains(r, 'Pedidos anteriores')
        self.assertContains(r, 'tk tk--corto')

    def test_sin_pedidos_activos_la_pagina_no_consulta(self):
        self.crear_pedido('entregado')
        self.assertNotContains(self.client.get(self.url), 'hx-get=')


class EstadoMisPedidosTests(MisPedidosBase):
    def test_fragmento_trae_el_estado_actual(self):
        pedido = self.crear_pedido('en_preparacion')
        r = self.client.get(self.url_estado)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'En cocina · preparando')
        self.assertContains(r, f'id="vivo-{pedido.pk}" hx-swap-oob="innerHTML"')
        self.assertContains(r, f'id="sello-{pedido.pk}" hx-swap-oob="innerHTML"')
        self.assertNotContains(r, 'Lomo saltado')
        Pedido.objects.filter(pk=pedido.pk).update(estado='listo')
        self.assertContains(self.client.get(self.url_estado), 'Te lo llevamos a la mesa')

    def test_fragmento_no_trae_pedidos_de_otro_navegador(self):
        propio = self.crear_pedido('pendiente')
        ajeno = self.crear_pedido('en_preparacion', cliente=Client())
        r = self.client.get(self.url_estado)
        self.assertContains(r, f'sello-{propio.pk}')
        self.assertNotContains(r, f'sello-{ajeno.pk}')
        self.assertNotContains(r, f'vivo-{ajeno.pk}')
        self.assertNotContains(r, 'En cocina · preparando')

    def test_fragmento_sin_pedidos_propios_no_trae_nada(self):
        self.crear_pedido('pendiente', cliente=Client())
        r = self.client.get(self.url_estado)
        self.assertNotContains(r, 'sello-', status_code=286)

    def test_deja_de_consultar_cuando_todo_termino(self):
        pedido = self.crear_pedido('listo')
        self.assertEqual(self.client.get(self.url_estado).status_code, 200)
        Pedido.objects.filter(pk=pedido.pk).update(estado='entregado')
        self.crear_pedido('cancelado', pagado=False)
        r = self.client.get(self.url_estado)
        self.assertEqual(r.status_code, 286)
        self.assertContains(r, 'Entregado', status_code=286)

    def test_mesa_inactiva_responde_404(self):
        self.crear_pedido('pendiente')
        Mesa.objects.filter(pk=self.mesa.pk).update(activa=False)
        self.assertEqual(self.client.get(self.url_estado).status_code, 404)


class VisitaActualTests(MisPedidosBase):
    """Mis pedidos muestra solo la visita en curso (la cuenta abierta de la mesa)."""

    def cerrar_visita(self):
        Cuenta.objects.filter(pk=self.cuenta.pk).update(estado=Cuenta.Estado.CERRADA, cerrada=timezone.now())

    def nueva_visita(self):
        self.cerrar_visita()
        self.cuenta = Cuenta.objects.create(mesa=self.mesa)

    def test_con_la_mesa_cerrada_hace_mas_de_5_horas_no_se_ven_los_pedidos(self):
        pedido = self.crear_pedido('entregado')
        Cuenta.objects.filter(pk=self.cuenta.pk).update(estado=Cuenta.Estado.CERRADA,
                                                        cerrada=timezone.now() - timedelta(hours=5, minutes=1))
        r = self.client.get(self.url)
        self.assertNotContains(r, f'#{pedido.pk} · ')
        self.assertContains(r, 'Aún no tienes pedidos en esta visita.')
        self.assertContains(r, 'Ir a la carta')
        self.assertNotContains(r, 'Pedir algo más')

    def test_solo_se_ven_los_pedidos_de_la_visita_actual(self):
        anterior = self.crear_pedido('entregado')
        self.nueva_visita()
        actual = self.crear_pedido('pendiente')
        r = self.client.get(self.url)
        self.assertContains(r, f'#{actual.pk} · ')
        self.assertNotContains(r, f'#{anterior.pk} · ')
        self.assertNotContains(r, 'Pedidos anteriores')

    def test_fragmento_no_trae_pedidos_de_otra_visita(self):
        anterior = self.crear_pedido('en_preparacion')
        self.nueva_visita()
        actual = self.crear_pedido('pendiente')
        r = self.client.get(self.url_estado)
        self.assertContains(r, f'sello-{actual.pk}')
        self.assertNotContains(r, f'sello-{anterior.pk}')

    def test_los_pedidos_de_la_visita_anterior_siguen_en_la_base(self):
        anterior = self.crear_pedido('entregado')
        self.nueva_visita()
        self.client.get(self.url)
        self.assertTrue(Pedido.objects.filter(pk=anterior.pk).exists())
        self.assertTrue(Pago.objects.filter(pedido=anterior).exists())
