"""Tarjeta del destacado: una a todo el ancho o fila deslizable, precio con o sin descuento y chip "Hoy"."""
from datetime import date
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from carta.models import Categoria, DiaDestacado, Producto
from mesas.models import Local, Mesa

LUNES = date(2026, 11, 16)


class DisenoDelDestacadoTests(TestCase):
    def setUp(self):
        local = Local.objects.create(nombre="Local diseño", slug="local-diseno")
        self.mesa = Mesa.objects.create(local=local, numero=1, activa=True)
        categoria = Categoria.objects.create(local=local, nombre="Fondos")
        self.aji = Producto.objects.create(categoria=categoria, nombre="Ají de gallina", precio=11500)
        self.seco = Producto.objects.create(categoria=categoria, nombre="Seco de cordero", precio=14900)
        self.dia_aji = DiaDestacado.objects.create(producto=self.aji, dia=DiaDestacado.Dia.LUNES)

    def carta(self):
        with patch("carta.precios.timezone.localdate", return_value=LUNES):
            return self.client.get(reverse("carta:por_mesa", args=[self.mesa.codigo])).content.decode()

    def test_uno_va_a_todo_el_ancho(self):
        html = self.carta()

        self.assertIn('class="destacados"', html)
        self.assertNotIn("destacados--varios", html)
        self.assertIn("Hoy · Menú del día", html)

    def test_varios_van_en_fila_deslizable(self):
        DiaDestacado.objects.create(producto=self.seco, dia=DiaDestacado.Dia.LUNES)

        self.assertIn("destacados--varios", self.carta())

    def test_sin_descuento_solo_el_precio(self):
        html = self.carta()

        self.assertIn("$11.500", html)
        self.assertNotIn('class="precio-original"', html)
        self.assertNotIn('class="precio-rebajado"', html)
        self.assertNotIn('class="insignia-descuento"', html)

    def test_con_descuento_tachado_precio_rebajado_e_insignia(self):
        self.dia_aji.descuento = 25
        self.dia_aji.save()

        html = self.carta()

        # Tarjeta y fila de la lista muestran lo mismo.
        self.assertEqual(html.count('class="insignia-descuento">−25 %'), 2)
        self.assertGreaterEqual(html.count('class="precio-rebajado"'), 2)
        self.assertIn("$8.625", html)

    def test_chip_hoy_solo_en_el_destacado(self):
        html = self.carta()

        self.assertEqual(html.count('class="chip-hoy"'), 1)
        fila_aji = html.split(f'data-producto="{self.aji.pk}"')[1].split("</h3>")[0]
        self.assertIn('class="chip-hoy"', fila_aji)
