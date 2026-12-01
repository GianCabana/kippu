from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

PESO_MAXIMO_IMAGEN = 2 * 1024 * 1024


def ruta_imagen_producto(producto, archivo):
    # Una carpeta por local. La migración 0005 usa este nombre: no renombrarla.
    return f"productos/{producto.categoria.local.slug}/{archivo}"


def validar_peso_imagen(archivo):
    if archivo.size > PESO_MAXIMO_IMAGEN:
        raise ValidationError("La imagen no puede pesar más de 2 MB.")


def local_principal_pk():
    # La migración carta/0002 usa este nombre; la lógica vive en mesas.
    from mesas.models import local_principal_pk as principal

    return principal()


class Categoria(models.Model):
    local = models.ForeignKey(
        "mesas.Local",
        on_delete=models.PROTECT,
        related_name="categorias",
    )
    nombre = models.CharField(max_length=100)
    activa = models.BooleanField(default=True)
    orden = models.PositiveSmallIntegerField(
        default=0,
        help_text="Las categorías con número menor salen primero en la carta; si empatan, por nombre.",
    )

    class Meta:
        verbose_name = "categoría"
        verbose_name_plural = "categorías"
        ordering = ["local__nombre", "orden", "nombre"]
        constraints = [
            models.UniqueConstraint(
                fields=["local", "nombre"],
                name="carta_local_categoria_unica",
            ),
        ]

    def __str__(self):
        return f"{self.local.nombre} · {self.nombre}"


class Producto(models.Model):
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.PROTECT,
        related_name="productos",
    )
    nombre = models.CharField(max_length=150)
    descripcion = models.TextField("descripción", blank=True)
    precio = models.DecimalField(
        max_digits=10,
        decimal_places=0,
        validators=[MinValueValidator(1)],
        help_text="Precio en pesos chilenos, sin decimales.",
    )
    disponible = models.BooleanField(default=True)
    requiere_mayoria_edad = models.BooleanField(
        "requiere mayoría de edad",
        default=False,
        help_text="Marca esta opción para alcohol u otros productos exclusivos para mayores de 18 años.",
    )
    imagen = models.ImageField(
        "imagen",
        upload_to=ruta_imagen_producto,
        blank=True,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"]), validar_peso_imagen],
        help_text="JPG, PNG o WebP de hasta 2 MB. Ideal: WebP de unos 800 px de ancho.",
    )

    class Meta:
        ordering = ["nombre"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(precio__gte=1),
                name="carta_producto_precio_positivo",
            ),
        ]

    def __str__(self):
        return self.nombre


class DiaDestacado(models.Model):
    """Días de la semana en que un producto sale en "Destacado de hoy" arriba de la carta (fase 3)."""

    class Dia(models.IntegerChoices):
        # Mismo número que date.weekday(): lunes = 0.
        LUNES = 0, _("Lunes")
        MARTES = 1, _("Martes")
        MIERCOLES = 2, _("Miércoles")
        JUEVES = 3, _("Jueves")
        VIERNES = 4, _("Viernes")
        SABADO = 5, _("Sábado")
        DOMINGO = 6, _("Domingo")

    class Descuento(models.IntegerChoices):
        NINGUNO = 0, "Sin descuento"
        VEINTICINCO = 25, "25 %"
        CINCUENTA = 50, "50 %"
        SETENTA_Y_CINCO = 75, "75 %"

    producto = models.ForeignKey(
        Producto,
        on_delete=models.CASCADE,
        related_name="dias_destacado",
    )
    dia = models.PositiveSmallIntegerField("día", choices=Dia.choices)
    descuento = models.PositiveSmallIntegerField(
        choices=Descuento.choices,
        default=Descuento.NINGUNO,
        help_text="Solo sobre el precio base, no sobre los extras de las opciones.",
    )
    activo = models.BooleanField(
        default=True,
        help_text="Desmárcalo para que ese día no salga destacado ni con descuento, sin borrarlo.",
    )

    class Meta:
        verbose_name = "día destacado"
        verbose_name_plural = "días destacados"
        ordering = ["dia", "producto__nombre"]
        constraints = [
            models.UniqueConstraint(
                fields=["producto", "dia"],
                name="carta_destacado_dia_unico",
            ),
            models.CheckConstraint(
                condition=models.Q(dia__lte=6),
                name="carta_destacado_dia_valido",
            ),
            models.CheckConstraint(
                condition=models.Q(descuento__in=[0, 25, 50, 75]),
                name="carta_destacado_descuento_valido",
            ),
        ]

    def __str__(self):
        return f"{self.get_dia_display()} · {self.producto.nombre}"


class GrupoOpcion(models.Model):
    producto = models.ForeignKey(
        Producto,
        on_delete=models.CASCADE,
        related_name="grupos_opciones",
    )
    nombre = models.CharField(max_length=100)
    requerido = models.BooleanField(default=False)
    seleccion_multiple = models.BooleanField(
        "permite varias opciones",
        default=False,
    )
    max_selecciones = models.PositiveSmallIntegerField(
        "máximo de selecciones",
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(20)],
    )
    activo = models.BooleanField(default=True)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "grupo de opciones"
        verbose_name_plural = "grupos de opciones"
        ordering = ["orden", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["producto", "nombre"],
                name="carta_grupo_nombre_unico_producto",
            ),
            models.CheckConstraint(
                condition=models.Q(max_selecciones__gte=1),
                name="carta_grupo_max_selecciones_positivo",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(seleccion_multiple=True)
                    | models.Q(max_selecciones=1)
                ),
                name="carta_grupo_simple_maximo_uno",
            ),
        ]

    def __str__(self):
        return f"{self.producto.nombre} · {self.nombre}"


class OpcionProducto(models.Model):
    grupo = models.ForeignKey(
        GrupoOpcion,
        on_delete=models.CASCADE,
        related_name="opciones",
    )
    nombre = models.CharField(max_length=100)
    precio_extra = models.DecimalField(
        max_digits=10,
        decimal_places=0,
        default=0,
        validators=[MinValueValidator(0)],
        help_text="Recargo en pesos chilenos. Usa 0 si no cambia el precio.",
    )
    activa = models.BooleanField(default=True)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "opción de producto"
        verbose_name_plural = "opciones de productos"
        ordering = ["orden", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["grupo", "nombre"],
                name="carta_opcion_nombre_unico_grupo",
            ),
            models.CheckConstraint(
                condition=models.Q(precio_extra__gte=0),
                name="carta_opcion_precio_extra_no_negativo",
            ),
        ]

    def __str__(self):
        return f"{self.grupo.nombre} · {self.nombre}"


def idiomas_de_traduccion():
    """Los idiomas de LANGUAGES salvo el español, que es el texto original de la carta.

    Es una función y no una lista fija para que sumar un idioma en settings no exija una migración.
    """
    return [(codigo, nombre) for codigo, nombre in settings.LANGUAGES if codigo != settings.LANGUAGE_CODE]


class Traduccion(models.Model):
    """Una fila por objeto e idioma. Si falta la fila (o un texto), se muestra el español."""

    idioma = models.CharField(max_length=10, choices=idiomas_de_traduccion)

    class Meta:
        abstract = True
        ordering = ["idioma"]


class CategoriaTraduccion(Traduccion):
    categoria = models.ForeignKey(Categoria, on_delete=models.CASCADE, related_name="traducciones")
    nombre = models.CharField(max_length=100)

    class Meta(Traduccion.Meta):
        verbose_name = "traducción de la categoría"
        verbose_name_plural = "traducciones de la categoría"
        constraints = [
            models.UniqueConstraint(fields=["categoria", "idioma"], name="carta_categoria_traduccion_unica"),
        ]

    def __str__(self):
        return f"{self.idioma} · {self.nombre}"


class ProductoTraduccion(Traduccion):
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name="traducciones")
    nombre = models.CharField(max_length=150, blank=True, help_text="Si queda vacío, se muestra el nombre en español.")
    descripcion = models.TextField("descripción", blank=True, help_text="Si queda vacía, se muestra la descripción en español.")

    class Meta(Traduccion.Meta):
        verbose_name = "traducción del producto"
        verbose_name_plural = "traducciones del producto"
        constraints = [
            models.UniqueConstraint(fields=["producto", "idioma"], name="carta_producto_traduccion_unica"),
        ]

    def __str__(self):
        return f"{self.idioma} · {self.nombre or self.producto.nombre}"


class GrupoOpcionTraduccion(Traduccion):
    grupo = models.ForeignKey(GrupoOpcion, on_delete=models.CASCADE, related_name="traducciones")
    nombre = models.CharField(max_length=100)

    class Meta(Traduccion.Meta):
        verbose_name = "traducción del grupo de opciones"
        verbose_name_plural = "traducciones del grupo de opciones"
        constraints = [
            models.UniqueConstraint(fields=["grupo", "idioma"], name="carta_grupo_traduccion_unica"),
        ]

    def __str__(self):
        return f"{self.idioma} · {self.nombre}"


class OpcionProductoTraduccion(Traduccion):
    opcion = models.ForeignKey(OpcionProducto, on_delete=models.CASCADE, related_name="traducciones")
    nombre = models.CharField(max_length=100)

    class Meta(Traduccion.Meta):
        verbose_name = "traducción de la opción"
        verbose_name_plural = "traducciones de la opción"
        constraints = [
            models.UniqueConstraint(fields=["opcion", "idioma"], name="carta_opcion_traduccion_unica"),
        ]

    def __str__(self):
        return f"{self.idioma} · {self.nombre}"
