"""Modo claro u oscuro de las páginas del cliente.

Sin elección, la página sigue el modo del teléfono (prefers-color-scheme, en el CSS). Si el cliente
toca el botón sol/luna, su elección queda en una cookie y el servidor dibuja la página con ese tema,
sin parpadeo. El admin y los paneles del personal siguen siempre en claro.
"""
from config.idioma import es_pagina_del_cliente

COOKIE_TEMA = "kippu_tema"
TEMAS_ELEGIBLES = ("claro", "oscuro")


def tema(request):
    if not es_pagina_del_cliente(request.path):
        return {"tema_cliente": None}
    elegido = request.COOKIES.get(COOKIE_TEMA)
    return {"tema_cliente": elegido if elegido in TEMAS_ELEGIBLES else "auto"}
