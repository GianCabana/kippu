"""Textos de la carta en el idioma activo.

La carta se escribe en español; cada idioma extra es una fila en la tabla de traducciones del objeto
(producto.traducciones, categoria.traducciones...). Si falta la fila o el texto, se muestra el español.
Las vistas hacen prefetch_related("traducciones") para no consultar la base por cada plato.
"""
from django.conf import settings
from django.utils.translation import get_language


def traduccion_activa(objeto):
    idioma = get_language()
    traducciones = getattr(objeto, "traducciones", None)
    if traducciones is None or not idioma or idioma == settings.LANGUAGE_CODE:
        return None
    return next((fila for fila in traducciones.all() if fila.idioma == idioma), None)


def traducir(objeto, campo):
    texto = getattr(objeto, campo, "")
    fila = traduccion_activa(objeto)
    return (getattr(fila, campo, "") if fila else "") or texto
