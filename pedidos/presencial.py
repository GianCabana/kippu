"""Pago presencial en caja: el pedido espera en por_cobrar y entra a cocina solo cuando el
personal cobra. Mismo orden de bloqueo que Webpay: Mesa -> Cuenta -> Pedido."""
from datetime import timedelta

from django.db import transaction
from django.utils.translation import gettext
from django.utils import timezone

from mesas.models import Mesa
from .carrito import Carrito
from .models import Pago, Pedido
from .pagos import (ErrorPago, _bloquear_cuenta, clave_checkout, cliente_clave, detalle_pedido,
                    intento_activo, preparar_pedido, renovar_carrito)

# Sin cobrar en este tiempo, el pedido se cancela solo (se revisa al pedir y al abrir Mis pedidos o Caja, sin tareas programadas).
VENCE_POR_COBRAR = timedelta(minutes=30)
METODOS_CAJA = (Pago.Metodo.EFECTIVO, Pago.Metodo.DEBITO, Pago.Metodo.CREDITO)
# Tope por mesa: sin él, varios teléfonos podrían llenar Caja de pedidos que nadie viene a pagar.
MAXIMO_POR_COBRAR_POR_MESA = 3


class YaPorCobrar(ErrorPago):
    pass


def vencer_por_cobrar(mesa=None, ahora=None):
    limite = (ahora or timezone.now()) - VENCE_POR_COBRAR
    # Sin filtrar por Pago: con ese JOIN, PostgreSQL no vuelve a revisar la fila tras esperar
    # al cobro y cancelaba un pedido recién cobrado. Cobrar ya saca al pedido de POR_COBRAR.
    pedidos = Pedido.objects.filter(estado=Pedido.Estado.POR_COBRAR, creado__lte=limite)
    if mesa is not None:
        pedidos = pedidos.filter(mesa=mesa)
    return pedidos.update(estado=Pedido.Estado.CANCELADO)


def _vencido(pedido):
    return timezone.now() - pedido.creado >= VENCE_POR_COBRAR


def crear_por_cobrar(request, codigo):
    with transaction.atomic():
        mesa = Mesa.objects.select_for_update().get(codigo=codigo, activa=True, local__activo=True)
        vencer_por_cobrar(mesa)
        if Pedido.objects.filter(cliente_clave=cliente_clave(request), estado=Pedido.Estado.POR_COBRAR).exists():
            raise YaPorCobrar(gettext('Ya tienes un pedido por pagar en caja. Págalo o anúlalo antes de pedir otro.'))
        if intento_activo(request, mesa):
            raise ErrorPago(gettext('Tienes un pago con Webpay en curso. Resuélvelo antes de pagar en caja.'))
        if Pedido.objects.filter(mesa=mesa, estado=Pedido.Estado.POR_COBRAR).count() >= MAXIMO_POR_COBRAR_POR_MESA:
            raise ErrorPago(gettext('Esta mesa ya tiene varios pedidos esperando pago en caja. '
                                    'Pide al personal que los cobre antes de agregar otro.'))
        carrito = Carrito(request, mesa)
        clave = clave_checkout(request, mesa, carrito.snapshot())
        pedido = Pedido.objects.filter(checkout_clave=clave).first()
        if pedido and Pago.objects.filter(pedido=pedido).exists():
            raise ErrorPago(gettext('Este pedido ya no admite pagos. Actualiza tu carrito.'))
        pedido, _, _, _, _ = preparar_pedido(request, mesa, carrito, clave, pedido)
        pedido.estado = Pedido.Estado.POR_COBRAR
        pedido.save(update_fields=['estado'])
        # El carrito ya es un pedido: se vacía como después de pagar.
        carrito.vaciar()
        renovar_carrito(request, mesa)
        ids = request.session.get(f'pedidos_{mesa.codigo}', [])
        request.session[f'pedidos_{mesa.codigo}'] = [*ids, pedido.pk]
    return pedido


def _bloquear_pedido(pedido_id):
    cuenta_id = Pedido.objects.values_list('cuenta_id', flat=True).get(pk=pedido_id)
    if cuenta_id is None:
        raise ErrorPago('Este pedido no tiene cuenta. Requiere revisión.')
    cuenta = _bloquear_cuenta(cuenta_id)
    return cuenta, Pedido.objects.select_for_update().get(pk=pedido_id)


def cobrar_por_cobrar(pedido_id, metodo, usuario):
    """Devuelve (pago, nuevo). Un segundo envío devuelve el pago ya registrado."""
    if metodo not in METODOS_CAJA:
        raise ErrorPago('Método de pago no válido. Usa efectivo, débito o crédito.')
    error = ''
    with transaction.atomic():
        cuenta, pedido = _bloquear_pedido(pedido_id)
        pago = Pago.objects.filter(pedido=pedido).first()
        if pago:
            return pago, False
        if pedido.estado == Pedido.Estado.POR_COBRAR and _vencido(pedido):
            pedido.estado = Pedido.Estado.CANCELADO
            pedido.save(update_fields=['estado'])
            error = f'El pedido #{pedido.pk} venció sin cobrar (30 minutos) y se anuló.'
        elif pedido.estado != Pedido.Estado.POR_COBRAR:
            error = f'El pedido #{pedido.pk} ya no está por cobrar ({pedido.get_estado_display().lower()}).'
        elif cuenta.estado != cuenta.Estado.ABIERTA:
            error = 'La cuenta de este pedido está cerrada. Requiere revisión.'
        else:
            lineas, subtotal = detalle_pedido(pedido)
            monto = subtotal + pedido.propina
            if not lineas or monto <= 0 or monto != monto.to_integral_value():
                error = 'El importe del pedido no es válido. Requiere revisión.'
            else:
                pago = Pago.objects.create(cuenta=cuenta, pedido=pedido, monto=monto,
                                           metodo=metodo, registrado_por=usuario)
                pedido.estado = Pedido.Estado.PENDIENTE
                pedido.save(update_fields=['estado'])
                return pago, True
    raise ErrorPago(error)


def cancelar_por_cobrar(pedido_id):
    """Solo cancela si sigue por cobrar y sin pago. Devuelve si lo canceló."""
    with transaction.atomic():
        _, pedido = _bloquear_pedido(pedido_id)
        if pedido.estado != Pedido.Estado.POR_COBRAR or Pago.objects.filter(pedido=pedido).exists():
            return False
        pedido.estado = Pedido.Estado.CANCELADO
        pedido.save(update_fields=['estado'])
        return True
