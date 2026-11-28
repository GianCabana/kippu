from django import template
from django.conf import settings
from django.utils.translation import to_locale

from carta.idioma import traducir

register = template.Library()


@register.simple_tag
def idiomas_del_selector():
    """LANGUAGES tal cual: cada idioma con su nombre en ese idioma ("English", no "Inglés")."""
    return settings.LANGUAGES


@register.filter
def etiqueta_lang(codigo):
    """Código de Django ("es-cl", "pt-br") a la etiqueta del atributo lang ("es-CL", "pt-BR")."""
    return to_locale(codigo or "").replace("_", "-")


@register.filter
def traducido(objeto, campo):
    """{{ producto|traducido:"nombre" }}: nombre_en si la página está en inglés y existe; si no, nombre."""
    return traducir(objeto, campo)
