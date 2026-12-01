import qrcode

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils.html import format_html

from .models import Local, Mesa, PerfilPersonal
from .por_local import PorLocalAdmin


@admin.register(Local)
class LocalAdmin(PorLocalAdmin):
    ruta_local = "pk"
    list_display = ("nombre", "slug", "activo", "recibe_pedidos", "cantidad_mesas")
    list_filter = ("activo", "recibe_pedidos")
    search_fields = ("nombre", "slug")
    prepopulated_fields = {"slug": ("nombre",)}

    @admin.display(description="Mesas")
    def cantidad_mesas(self, obj):
        return obj.mesas.count()

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(Mesa)
class MesaAdmin(PorLocalAdmin):
    list_display = ("numero", "local", "activa", "boton_qr")
    list_filter = (("local", admin.RelatedOnlyFieldListFilter), "activa")
    search_fields = ("local__nombre", "numero")
    list_select_related = ("local",)
    readonly_fields = ("codigo", "boton_qr")

    def get_urls(self):
        rutas_extra = [
            path(
                "<int:object_id>/qr/",
                self.admin_site.admin_view(self.descargar_qr),
                name="mesas_mesa_qr",
            ),
        ]
        return rutas_extra + super().get_urls()

    @admin.display(description="Código QR")
    def boton_qr(self, obj):
        if obj is None or obj.pk is None:
            return "Guarda la mesa para descargar su QR."

        enlace = reverse("admin:mesas_mesa_qr", args=[obj.pk])
        return format_html(
            '<a class="button" href="{}">Descargar QR</a>',
            enlace,
        )

    def descargar_qr(self, request, object_id):
        mesa = get_object_or_404(
            self.get_queryset(request),
            pk=object_id,
        )

        if not self.has_view_or_change_permission(request, mesa):
            raise PermissionDenied

        enlace = settings.PUBLIC_BASE_URL + mesa.get_absolute_url()
        imagen = qrcode.make(enlace)

        respuesta = HttpResponse(content_type="image/png")
        respuesta["Content-Disposition"] = (
            f'attachment; filename="kippu-{mesa.local.slug}-mesa-{mesa.numero}.png"'
        )
        imagen.save(respuesta, format="PNG")
        return respuesta


class PerfilPersonalInline(admin.StackedInline):
    model = PerfilPersonal
    can_delete = True
    extra = 0
    max_num = 1


Usuario = get_user_model()
admin.site.unregister(Usuario)


@admin.register(Usuario)
class UsuarioConLocalAdmin(UserAdmin):
    inlines = [PerfilPersonalInline]
    list_display = (*UserAdmin.list_display, "local_del_personal")
    list_select_related = ("perfil_personal__local",)

    @admin.display(description="Local")
    def local_del_personal(self, obj):
        perfil = getattr(obj, "perfil_personal", None)
        return perfil.local if perfil else "—"

    # Crear o cambiar personal da acceso a un local: solo lo hace el superusuario.
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
