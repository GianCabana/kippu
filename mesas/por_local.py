"""Admin de Django separado por local: el personal ve y edita solo lo de su restaurante."""
from django.contrib import admin

from .models import PerfilPersonal


def local_del_admin(request):
    """El local sale del usuario autenticado; el superusuario no tiene uno porque ve todos."""
    if not hasattr(request, "_local_admin"):
        perfil = (PerfilPersonal.objects.select_related("local")
                  .filter(usuario=request.user, local__activo=True).first())
        request._local_admin = perfil.local if perfil else None
    return request._local_admin


class PorLocalAdmin(admin.ModelAdmin):
    """Cada admin indica en `ruta_local` cómo llega su modelo a Local."""
    ruta_local = "local"

    def ve_todo(self, request):
        return request.user.is_superuser

    def get_queryset(self, request):
        consulta = super().get_queryset(request)
        if self.ve_todo(request):
            return consulta
        local = local_del_admin(request)
        if local is None:
            return consulta.none()
        return consulta.filter(**{self.ruta_local: local.pk})

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not self.ve_todo(request):
            admin_relacionado = self.admin_site._registry.get(db_field.related_model)
            if isinstance(admin_relacionado, PorLocalAdmin):
                kwargs["queryset"] = admin_relacionado.get_queryset(request)
        campo = super().formfield_for_foreignkey(db_field, request, **kwargs)
        if self.tiene_campo_local() and db_field.name == "local" and not self.ve_todo(request):
            # Bloqueado y no oculto: así Django sigue validando "local + número" sin aceptar otro local.
            campo.disabled = True
        return campo

    def get_form(self, request, obj=None, **kwargs):
        formulario = super().get_form(request, obj, **kwargs)
        local = local_del_admin(request)
        if not self.tiene_campo_local() or self.ve_todo(request) or local is None:
            return formulario

        class FormularioDelLocal(formulario):
            # Un campo bloqueado toma su valor de `initial`, también al guardar (POST).
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.initial["local"] = local.pk

        return FormularioDelLocal

    def tiene_campo_local(self):
        return self.ruta_local == "local"

    def save_model(self, request, obj, form, change):
        if self.tiene_campo_local() and not self.ve_todo(request):
            obj.local = local_del_admin(request)
        super().save_model(request, obj, form, change)

    def has_add_permission(self, request, *args):
        if not self.ve_todo(request) and local_del_admin(request) is None:
            return False
        return super().has_add_permission(request, *args)
