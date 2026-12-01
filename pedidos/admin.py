from django.contrib import admin

from mesas.por_local import PorLocalAdmin

from .models import DetallePedido, Pedido


class DetallePedidoInline(admin.TabularInline):
    model = DetallePedido
    extra = 0

    fields = (
        "producto",
        "nombre_producto",
        "precio_unitario",
        "cantidad",
        "requiere_mayoria_edad",
        "opciones",
        "subtotal",
    )

    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Pedido)
class PedidoAdmin(PorLocalAdmin):
    ruta_local = "mesa__local"
    list_display = (
        "id",
        "mesa",
        "estado",
        "propina_clp",
        "creado",
        "total",
    )

    list_filter = ("estado", ("mesa", admin.RelatedOnlyFieldListFilter), "creado")
    search_fields = ("=id",)

    # El estado solo cambia por el flujo (pago, cocina, entregas, caja), que valida cada paso.
    readonly_fields = (
        "estado",
        "mesa",
        "cuenta",
        "creado",
        "subtotal",
        "propina",
        "mayoria_edad_confirmada",
        "total",
     )

    inlines = [DetallePedidoInline]
    list_select_related = ("mesa","cuenta")

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("detalles")

    @admin.display(description="Subtotal CLP")
    def subtotal(self, obj):
        monto = sum(detalle.subtotal for detalle in obj.detalles.all())
        return f"${monto:,.0f}".replace(",", ".")

    @admin.display(description="Propina CLP")
    def propina_clp(self, obj):
        return f"${obj.propina:,.0f}".replace(",", ".")

    @admin.display(description="Total CLP")
    def total(self, obj):
        monto = sum(detalle.subtotal for detalle in obj.detalles.all()) + obj.propina
        return f"${monto:,.0f}".replace(",", ".")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    # Solo se mira: el pedido cambia por el flujo (pago, cocina, entregas, caja), nunca a mano.
    def has_change_permission(self, request, obj=None):
        return False
