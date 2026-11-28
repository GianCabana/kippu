"""Tiempo estimado de un pedido según los platos que hay en la cocina de su local (fase 3).

Kippu no guarda cuánto tarda la cocina en cada plato, así que el tiempo se estima con una base
fija más un minuto por cada plato: los del propio pedido y los de los pedidos pagados antes que
siguen en cocina. Cuenta todas las unidades, también las bebidas, porque Kippu no distingue qué va
a cocina y qué a la barra. Son supuestos ajustables: si un local los necesita distintos, se pueden
pasar a la configuración del local más adelante.
"""
from datetime import timedelta

from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Sum
from django.utils import timezone

from .models import DetallePedido, Pedido

MINUTOS_BASE = 12          # preparar cualquier pedido, aunque la cocina esté vacía
MINUTOS_POR_PLATO = 1      # cada unidad del pedido y de la cola
MARGEN_MINUTOS = 5         # el estimado se muestra como rango
UMBRAL_ALTA_DEMANDA = 18   # desde cuántos platos en cocina se avisa al cliente
EN_COCINA = (Pedido.Estado.PENDIENTE, Pedido.Estado.EN_PREPARACION)


def _platos_en_cola(local, antes_de=None, excluir=None):
    pedidos = Pedido.objects.filter(mesa__local=local, pago__isnull=False, estado__in=EN_COCINA)
    if antes_de is not None:
        pedidos = pedidos.filter(pago__creado__lt=antes_de)
    if excluir is not None:
        pedidos = pedidos.exclude(pk=excluir)
    return DetallePedido.objects.filter(pedido__in=pedidos).aggregate(total=Sum("cantidad"))["total"] or 0


def _rango(cola, platos):
    minimo = MINUTOS_BASE + MINUTOS_POR_PLATO * (cola + platos)
    return {
        "cola": cola,
        "platos": platos,
        "minimo": minimo,
        "maximo": minimo + MARGEN_MINUTOS,
        "alta_demanda": cola >= UMBRAL_ALTA_DEMANDA,
    }


def espera_actual(local, platos=0):
    """Para quien todavía no paga: cuánto esperaría si pagara ahora un pedido de `platos` unidades."""
    return _rango(_platos_en_cola(local), max(platos or 0, 0))


def espera_del_pedido(pedido, ahora=None):
    """Para un pedido pagado que sigue en cocina: rango de hora en que estaría listo. None si no aplica.

    Si la hora estimada ya pasó, "atrasado" es True: la página no debe mostrar una hora pasada.
    """
    if pedido is None or pedido.estado not in EN_COCINA:
        return None
    try:
        pagado = pedido.pago.creado
    except ObjectDoesNotExist:
        return None
    platos = sum(detalle.cantidad for detalle in pedido.detalles.all())
    espera = _rango(_platos_en_cola(pedido.mesa.local_id, antes_de=pagado, excluir=pedido.pk), platos)
    espera["desde"] = pagado + timedelta(minutes=espera["minimo"])
    espera["hasta"] = pagado + timedelta(minutes=espera["maximo"])
    espera["atrasado"] = (ahora or timezone.now()) > espera["hasta"]
    return espera
