"""La carta muestra las categorías según su orden, y por nombre si empatan."""
from django.test import TestCase
from django.urls import reverse

from carta.models import Categoria, Producto
from mesas.models import Local, Mesa


class OrdenDeCategoriasTests(TestCase):
    def setUp(self):
        local = Local.objects.create(nombre="Local del orden", slug="local-del-orden")
        self.mesa = Mesa.objects.create(local=local, numero=1)
        for nombre, orden in (("Barra", 30), ("Postres", 20), ("Entradas", 10), ("Bebidas", 30)):
            categoria = Categoria.objects.create(local=local, nombre=nombre, orden=orden)
            Producto.objects.create(categoria=categoria, nombre=f"Plato de {nombre}", precio=1000)

    def categorias_en_la_carta(self):
        respuesta = self.client.get(reverse("carta:por_mesa", kwargs={"codigo": self.mesa.codigo}))
        nombres = []
        for producto in respuesta.context["productos"]:
            if producto.categoria.nombre not in nombres:
                nombres.append(producto.categoria.nombre)
        return nombres

    def test_la_carta_sigue_el_orden_y_desempata_por_nombre(self):
        self.assertEqual(self.categorias_en_la_carta(), ["Entradas", "Postres", "Barra", "Bebidas"])

    def test_cambiar_el_orden_cambia_la_carta(self):
        Categoria.objects.filter(nombre="Bebidas").update(orden=1)
        self.assertEqual(self.categorias_en_la_carta()[0], "Bebidas")
