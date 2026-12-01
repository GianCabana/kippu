from django import template

from carta.precios import descuento_de_hoy, precio_vigente

register = template.Library()


@register.filter
def precio_hoy(producto):
    """{{ producto|precio_hoy }}: el precio con el descuento del menú del día, si hoy tiene."""
    return precio_vigente(producto)


@register.filter
def descuento_hoy(producto):
    """{{ producto|descuento_hoy }}: 0, 25, 50 o 75."""
    return descuento_de_hoy(producto)
