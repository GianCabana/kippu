"""Precio vigente de un producto: el de la carta o, si hoy es su menú del día, con descuento.

Es el único cálculo del precio base: lo usan la carta, el carrito, el pedido de Webpay y el de caja.
El descuento va solo sobre el precio base (no sobre los extras de las opciones) y se redondea al
peso más cercano (los 50 centavos suben). Lee producto.dias_destacado.all(): con
prefetch_related("dias_destacado") no hace consultas extra por plato.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone


def dia_de_hoy():
    # Hora de Chile (TIME_ZONE): el menú del día cambia a medianoche del local. Lunes = 0.
    return timezone.localdate().weekday()


def destacado_de_hoy(producto, dia=None):
    dia = dia_de_hoy() if dia is None else dia
    return next((d for d in producto.dias_destacado.all() if d.dia == dia and d.activo), None)


def descuento_de_hoy(producto, dia=None):
    destacado = destacado_de_hoy(producto, dia)
    return destacado.descuento if destacado else 0


def aplicar_descuento(precio, porcentaje):
    if not porcentaje:
        return Decimal(precio)
    return (Decimal(precio) * (100 - porcentaje) / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def precio_vigente(producto, dia=None):
    return aplicar_descuento(producto.precio, descuento_de_hoy(producto, dia))
