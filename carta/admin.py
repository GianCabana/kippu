from django.contrib import admin

from mesas.por_local import PorLocalAdmin

from .models import (
    Categoria, CategoriaTraduccion, DiaDestacado, GrupoOpcion, GrupoOpcionTraduccion,
    OpcionProducto, OpcionProductoTraduccion, Producto, ProductoTraduccion,
)

# Los filtros del costado muestran solo lo que hay en la lista: así no asoman otros locales.
SOLO_CON_DATOS = admin.RelatedOnlyFieldListFilter


class TraduccionInline(admin.TabularInline):
    extra = 0
    verbose_name = "traducción"
    verbose_name_plural = "Traducciones (si falta un idioma, se muestra el español)"


class CategoriaTraduccionInline(TraduccionInline):
    model = CategoriaTraduccion


class ProductoTraduccionInline(TraduccionInline):
    model = ProductoTraduccion


class GrupoOpcionTraduccionInline(TraduccionInline):
    model = GrupoOpcionTraduccion


class OpcionProductoTraduccionInline(TraduccionInline):
    model = OpcionProductoTraduccion


class DiaDestacadoInline(admin.TabularInline):
    model = DiaDestacado
    extra = 0
    fields = ("dia", "descuento", "activo")
    verbose_name = "día en que sale destacado"
    verbose_name_plural = "Destacado del día (sale arriba de la carta esos días)"


class GrupoOpcionInline(admin.TabularInline):
    model = GrupoOpcion
    extra = 0
    fields = (
        "nombre", "requerido", "seleccion_multiple",
        "max_selecciones", "activo", "orden",
    )


@admin.register(Categoria)
class CategoriaAdmin(PorLocalAdmin):
    list_display = ("nombre", "local", "orden", "activa")
    list_editable = ("orden",)
    list_filter = (("local", SOLO_CON_DATOS), "activa")
    search_fields = ("nombre", "traducciones__nombre", "local__nombre")
    list_select_related = ("local",)
    inlines = [CategoriaTraduccionInline]


@admin.register(Producto)
class ProductoAdmin(PorLocalAdmin):
    ruta_local = "categoria__local"
    list_display = (
        "nombre", "local", "categoria", "precio", "disponible",
        "requiere_mayoria_edad",
    )
    list_filter = (
        ("categoria__local", SOLO_CON_DATOS), ("categoria", SOLO_CON_DATOS), "disponible",
        "requiere_mayoria_edad",
    )
    search_fields = ("nombre", "traducciones__nombre", "descripcion", "categoria__local__nombre")
    list_select_related = ("categoria", "categoria__local")
    inlines = [ProductoTraduccionInline, DiaDestacadoInline, GrupoOpcionInline]

    @admin.display(description="Local", ordering="categoria__local__nombre")
    def local(self, obj):
        return obj.categoria.local


class OpcionProductoInline(admin.TabularInline):
    model = OpcionProducto
    extra = 1
    fields = ("nombre", "precio_extra", "activa", "orden")


@admin.register(GrupoOpcion)
class GrupoOpcionAdmin(PorLocalAdmin):
    ruta_local = "producto__categoria__local"
    list_display = (
        "nombre", "producto", "requerido", "seleccion_multiple",
        "max_selecciones", "activo", "orden",
    )
    list_filter = (
        ("producto__categoria__local", SOLO_CON_DATOS), "activo", "requerido",
        "seleccion_multiple",
    )
    search_fields = (
        "nombre", "producto__nombre", "producto__categoria__local__nombre",
    )
    list_select_related = (
        "producto", "producto__categoria", "producto__categoria__local",
    )
    inlines = [GrupoOpcionTraduccionInline, OpcionProductoInline]


@admin.register(OpcionProducto)
class OpcionProductoAdmin(PorLocalAdmin):
    ruta_local = "grupo__producto__categoria__local"
    list_display = (
        "nombre", "grupo", "producto", "precio_extra", "activa", "orden",
    )
    list_filter = (("grupo__producto__categoria__local", SOLO_CON_DATOS), "activa")
    search_fields = (
        "nombre", "grupo__nombre", "grupo__producto__nombre",
    )
    list_select_related = (
        "grupo", "grupo__producto", "grupo__producto__categoria",
    )
    inlines = [OpcionProductoTraduccionInline]

    @admin.display(description="Producto", ordering="grupo__producto__nombre")
    def producto(self, obj):
        return obj.grupo.producto
