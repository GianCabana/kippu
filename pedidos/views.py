from django.contrib import messages
from django.utils.translation import gettext

from carta.idioma import traducir
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.cache import never_cache
from django.db import transaction

from .models import Cuenta, DetallePedido, Pedido, IntentoWebpay, Pago
from .pagos import ESTADOS_ACTIVOS, intento_activo, sincronizar_carrito, renovar_carrito, cliente_clave
from django.db.models import Q
from django.utils import timezone
from datetime import timedelta

from carta.models import Producto
from mesas.models import Local, Mesa
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render

from .carrito import Carrito, ErrorOpciones
from .cierre import cerrar_cuenta, cerrar_cuentas_del_local, revisar_cierre
from .presencial import vencer_por_cobrar
from .recuento import leer_fecha, recuento_del_dia
from .personal import con_local
from .pagos import ErrorPago, calcular_propina, exigir_pedidos_abiertos, nombre_recordado
from django.http import HttpResponse
from django.contrib.auth.views import redirect_to_login
from django.urls import reverse
from django.utils.cache import patch_cache_control, patch_vary_headers


def _opciones_post(request):
    valores = request.POST.getlist("opcion")
    for nombre in request.POST:
        if nombre.startswith("opcion_grupo_"):
            valores.extend(request.POST.getlist(nombre))
    return valores


def _redireccion_carrito(request, url):
    if request.headers.get('HX-Request') == 'true':
        respuesta = HttpResponse(status=200)
        respuesta['HX-Redirect'] = url
    else:
        respuesta = redirect(url)
    patch_cache_control(respuesta, no_store=True, private=True)
    patch_vary_headers(respuesta, ['HX-Request', 'Cookie'])
    return respuesta


def _respuesta_carrito(request, mesa, carrito):
    if request.headers.get('HX-Request') != 'true':
        return redirect('carta:por_mesa', codigo=mesa.codigo)
    detalle, total = carrito.obtener_detalle()
    requiere_mayoria_edad = any(
        item['producto'].requiere_mayoria_edad
        for item in detalle
    )
    propina_10 = calcular_propina(total, '10')
    respuesta = render(request, 'carta/fragmentos/carrito.html', {
        'mesa': mesa, 'detalle_carrito': detalle,
        'cantidad_carrito': carrito.cantidad_total(), 'total_carrito': total,
        'propina_10': propina_10, 'total_con_propina': total + propina_10,
        'requiere_mayoria_edad': requiere_mayoria_edad,
        'nombre_pedido': nombre_recordado(request),
    })
    patch_cache_control(respuesta, no_store=True, private=True)
    patch_vary_headers(respuesta, ['HX-Request', 'Cookie'])
    return respuesta


@require_POST
@transaction.atomic
def agregar_al_carrito(request, codigo, producto_id):
    mesa = get_object_or_404(
        Mesa.objects.select_for_update(),
        codigo=codigo,
        activa=True,
        local__activo=True,
    )

    producto = get_object_or_404(
        Producto,
        pk=producto_id,
        disponible=True,
        categoria__activa=True,
        categoria__local=mesa.local,
    )

    activo = intento_activo(request, mesa)
    if activo:
        from .vistas_webpay import _url_resultado
        messages.info(request, gettext('Resuelve el pago en curso antes de modificar el carrito.'))
        return _redireccion_carrito(request, _url_resultado(activo.pk))
    sincronizar_carrito(request, mesa)

    carrito = Carrito(request, mesa)

    try:
        exigir_pedidos_abiertos(mesa)
    except ErrorPago as exc:
        messages.warning(request, str(exc))
        return _respuesta_carrito(request, mesa, carrito)

    try:
        opciones = Carrito.validar_opciones(
            producto,
            _opciones_post(request),
        )
    except ErrorOpciones as exc:
        messages.warning(request, str(exc))
        return _respuesta_carrito(request, mesa, carrito)

    agregado = carrito.agregar(producto, [opcion.pk for opcion in opciones])
    if agregado:
        renovar_carrito(request, mesa)
        messages.success(
            request,
            gettext("Agregaste %(producto)s.") % {"producto": traducir(producto, "nombre")},
        )
    elif carrito.ultimo_error == "opciones_distintas":
        messages.warning(
            request,
            gettext(
                "Ese producto ya está en el carrito con otra configuración. "
                "Quítalo antes de elegir opciones diferentes."
            ),
        )
    else:
        messages.warning(
            request,
            gettext("Puedes agregar hasta %(maximo)s unidades de cada producto.")
            % {"maximo": Carrito.MAXIMO_POR_PRODUCTO},
        )

    respuesta = _respuesta_carrito(request, mesa, carrito)
    if agregado:
        # Señal propia para la página: cierra la ventana del producto solo si de verdad se agregó.
        respuesta["HX-Trigger"] = "kippu-agregado"
    return respuesta


@require_POST
@transaction.atomic
def quitar_del_carrito(request, codigo, producto_id):
    mesa = get_object_or_404(
        Mesa.objects.select_for_update(),
        codigo=codigo,
        activa=True,
        local__activo=True,
    )

    producto = get_object_or_404(
        Producto,
        pk=producto_id,
        categoria__local=mesa.local,
    )

    activo = intento_activo(request, mesa)
    if activo:
        from .vistas_webpay import _url_resultado
        messages.info(request, gettext('Resuelve el pago en curso antes de modificar el carrito.'))
        return _redireccion_carrito(request, _url_resultado(activo.pk))
    sincronizar_carrito(request, mesa)

    carrito = Carrito(request, mesa)
    carrito.quitar(producto)
    renovar_carrito(request, mesa)

    messages.success(
        request,
        gettext("Quitaste una unidad de %(producto)s.") % {"producto": traducir(producto, "nombre")},
    )

    return _respuesta_carrito(request, mesa, carrito)
@require_POST
def enviar_pedido(request, codigo):
    # La URL antigua también debe pasar por Webpay; nunca envía sin pagar.
    from .vistas_webpay import iniciar_cliente
    return iniciar_cliente(request, codigo)

@staff_member_required
@con_local
def cocina(request):
    pedidos = (
        Pedido.objects.filter(
            mesa__local=request.local_personal,
            pago__isnull=False,
            estado__in=[
                Pedido.Estado.PENDIENTE,
                Pedido.Estado.EN_PREPARACION,
            ]
        )
        # El reloj y el orden parten desde el pago: lo que esperó en caja no es tiempo de cocina.
        .select_related("mesa", "mesa__local", "pago")
        .prefetch_related("detalles")
        .order_by("pago__creado", "pk")
    )

    return render(
        request,
        "pedidos/cocina.html",
        {"pedidos": pedidos},
    )
@staff_member_required
@con_local
@require_POST
def cambiar_estado(request, pedido_id):
    nuevo_estado = request.POST.get("estado")

    transiciones = {
        Pedido.Estado.EN_PREPARACION: Pedido.Estado.PENDIENTE,
        Pedido.Estado.LISTO: Pedido.Estado.EN_PREPARACION,
    }

    estado_anterior = transiciones.get(nuevo_estado)

    if estado_anterior is None:
        messages.error(request, "El cambio solicitado no es válido.")
        return redirect("pedidos:cocina")

    pedido = get_object_or_404(
        Pedido.objects.select_related("mesa", "mesa__local"),
        pk=pedido_id,
        mesa__local=request.local_personal,
    )

    actualizado = Pedido.objects.filter(
        pk=pedido.pk,
        pago__isnull=False,
        estado=estado_anterior,
    ).update(estado=nuevo_estado)

    if actualizado:
        messages.success(
            request,
            f"Pedido #{pedido.pk}: "
            f"{Pedido.Estado(nuevo_estado).label}.",
        )
    else:
        messages.warning(
            request,
            "El pedido ya cambió de estado. Revisa la pantalla.",
        )

    return redirect("pedidos:cocina")
@staff_member_required
@con_local
def entregas(request):
    pedidos = (
        Pedido.objects.filter(estado=Pedido.Estado.LISTO, pago__isnull=False, mesa__local=request.local_personal)
        .select_related("mesa", "mesa__local", "pago")
        .prefetch_related("detalles")
        .order_by("pago__creado", "pk")
    )

    return render(
        request,
        "pedidos/entregas.html",
        {"pedidos": pedidos},
    )


@staff_member_required
@con_local
@require_POST
def marcar_entregado(request, pedido_id):
    pedido = get_object_or_404(
        Pedido.objects.select_related("mesa", "mesa__local"),
        pk=pedido_id,
        mesa__local=request.local_personal,
    )

    actualizado = Pedido.objects.filter(
        pk=pedido.pk,
        pago__isnull=False,
        estado=Pedido.Estado.LISTO,
    ).update(estado=Pedido.Estado.ENTREGADO)

    if actualizado:
        messages.success(
            request,
            f"Pedido #{pedido.pk} entregado: {pedido.mesa.local.nombre}, "
            f"Mesa {pedido.mesa.numero}.",
        )
    else:
        messages.warning(
            request,
            "El pedido ya no está en estado Listo. Revisa la pantalla.",
        )

    return redirect("pedidos:entregas")
ESTADOS_FINALES = {Pedido.Estado.ENTREGADO, Pedido.Estado.CANCELADO}
# Respuesta que HTMX entiende como "deja de consultar".
DETENER_CONSULTA = 286
# Tras cerrar la mesa, el cliente sigue viendo su comprobante en Mis pedidos durante este tiempo.
VISITA_CERRADA_VISIBLE = timedelta(hours=5)


def _mesa_del_cliente(codigo):
    return get_object_or_404(Mesa, codigo=codigo, activa=True, local__activo=True)


def _pedidos_del_navegador(request, mesa):
    """Solo los pedidos de este navegador en la visita actual (cuenta abierta), nunca los de otra persona."""
    pedidos_sesion = request.session.get(f"pedidos_{mesa.codigo}", [])
    return (
        Pedido.objects.filter(Q(pk__in=pedidos_sesion) | Q(cliente_clave=cliente_clave(request)),
                              mesa=mesa, cuenta__estado=Cuenta.Estado.ABIERTA)
        .select_related("pago")
        .order_by("-creado", "-pk")
    )


def _pedidos_para_mostrar(request, mesa):
    """Solo para mostrar: la visita abierta o, si el navegador no tiene pedidos ahí, su última visita
    cerrada hace menos de VISITA_CERRADA_VISIBLE (para volver a ver el comprobante). Nunca para actuar."""
    abiertos = _pedidos_del_navegador(request, mesa)
    if abiertos.exists():
        return abiertos, False
    pedidos_sesion = request.session.get(f"pedidos_{mesa.codigo}", [])
    ultimo = (
        Pedido.objects.filter(Q(pk__in=pedidos_sesion) | Q(cliente_clave=cliente_clave(request)),
                              mesa=mesa, cuenta__estado=Cuenta.Estado.CERRADA,
                              cuenta__cerrada__gte=timezone.now() - VISITA_CERRADA_VISIBLE)
        .order_by("-cuenta__cerrada", "-pk").first()
    )
    if ultimo is None:
        return abiertos, False
    cerrados = (
        Pedido.objects.filter(Q(pk__in=pedidos_sesion) | Q(cliente_clave=cliente_clave(request)),
                              cuenta_id=ultimo.cuenta_id)
        .select_related("pago")
        .order_by("-creado", "-pk")
    )
    return cerrados, True


def _sin_anulados_viejos(pedidos):
    """Un anulado sin pago no deja registro de dinero: solo se muestra si es el pedido más reciente."""
    return [pedido for i, pedido in enumerate(pedidos)
            if i == 0 or pedido.estado != Pedido.Estado.CANCELADO or hasattr(pedido, "pago")]


def _hay_pedidos_activos(pedidos):
    return any(pedido.estado not in ESTADOS_FINALES for pedido in pedidos)


@never_cache
def mis_pedidos(request, codigo):
    mesa = _mesa_del_cliente(codigo)
    vencer_por_cobrar(mesa)
    sincronizar_carrito(request, mesa)
    pedidos, visita_cerrada = _pedidos_para_mostrar(request, mesa)
    pedidos = _sin_anulados_viejos(pedidos.prefetch_related("detalles__producto__traducciones", "intentos_webpay"))

    from .vistas_webpay import _url_resultado
    for pedido in pedidos:
        intentos = list(pedido.intentos_webpay.all())
        ultimo = next((i for i in intentos if i.estado == 'autorizado'), intentos[0] if intentos else None)
        pedido.resultado_url = _url_resultado(ultimo.pk) if ultimo else ''

    return render(
        request,
        "pedidos/mis_pedidos.html",
        {
            "mesa": mesa,
            "pedidos": pedidos,
            "visita_cerrada": visita_cerrada,
            "consultar_estado": not visita_cerrada and _hay_pedidos_activos(pedidos),
            "ya_pidio": not visita_cerrada and any(_es_pedido_real(pedido) for pedido in pedidos),
        },
    )


def _es_pedido_real(pedido):
    """Un pago fallido o un anulado sin pago no cuentan: no hay "algo más" que pedir."""
    sin_efecto = pedido.estado in (Pedido.Estado.SIN_PAGAR, Pedido.Estado.CANCELADO)
    return not sin_efecto or hasattr(pedido, "pago")


@never_cache
def estado_mis_pedidos(request, codigo):
    # Solo lectura: no sincroniza el carrito, para que la consulta automática no cuente como actividad.
    mesa = _mesa_del_cliente(codigo)
    # Cancelar un por_cobrar vencido no es actividad de la cuenta: solo cambia su estado.
    vencer_por_cobrar(mesa)
    pedidos, visita_cerrada = _pedidos_para_mostrar(request, mesa)
    pedidos = _sin_anulados_viejos(pedidos)
    estado = 200 if not visita_cerrada and _hay_pedidos_activos(pedidos) else DETENER_CONSULTA
    return render(
        request,
        "pedidos/mis_pedidos_estado.html",
        {"mesa": mesa, "pedidos": pedidos},
        status=estado,
    )


@staff_member_required
@con_local
def caja(request):
    return render(request, 'pedidos/caja.html', _contexto_caja(request.local_personal))


@require_GET
def caja_listas(request):
    # Lo pide HTMX cada 15 s: sin sesión de personal no se entrega el login dentro de las listas.
    if not (request.user.is_active and request.user.is_staff):
        al_login = redirect_to_login(reverse('pedidos:caja'), reverse('admin:login'))
        if request.headers.get('HX-Request') == 'true':
            return HttpResponse(headers={'HX-Redirect': al_login.url})
        return al_login
    return _listas_del_local(request)


@con_local
def _listas_del_local(request):
    return render(request, 'pedidos/fragmentos/caja_listas.html',
                  {**_contexto_caja(request.local_personal), 'oob': True})


def _contexto_caja(local):
    vencer_por_cobrar()
    por_cobrar = (Pedido.objects.filter(estado=Pedido.Estado.POR_COBRAR, pago__isnull=True, mesa__local=local)
        .select_related('mesa', 'mesa__local').prefetch_related('detalles').order_by('creado', 'pk'))
    pagos = Pago.objects.filter(cuenta__mesa__local=local).select_related('cuenta__mesa', 'cuenta__mesa__local', 'pedido', 'intento_webpay').order_by('-creado')[:100]
    pendientes = IntentoWebpay.objects.filter(estado__in=ESTADOS_ACTIVOS, cuenta__mesa__local=local).select_related('cuenta__mesa', 'cuenta__mesa__local', 'pedido').order_by('creado')
    cuentas = list(Cuenta.objects.filter(estado=Cuenta.Estado.ABIERTA, mesa__local=local).select_related('mesa', 'mesa__local').order_by('mesa__local__nombre', 'mesa__numero'))
    for cuenta in cuentas:
        cuenta.revision = revisar_cierre(cuenta)
    cerradas = Cuenta.objects.filter(estado=Cuenta.Estado.CERRADA, mesa__local=local).select_related('mesa', 'mesa__local').order_by('-cerrada')[:10]
    locales = [local]
    return {'pagos': pagos, 'pendientes': pendientes, 'por_cobrar': por_cobrar,
            'cuentas': cuentas, 'cerradas': cerradas, 'locales': locales}


@staff_member_required
@con_local
def recuento_caja(request):
    fecha = leer_fecha(request.GET.get("fecha"))
    return render(request, "pedidos/recuento_caja.html",
                  {"fecha": fecha, "locales": recuento_del_dia(fecha, request.local_personal)})


@staff_member_required
@con_local
@require_POST
def cambiar_servicio(request):
    # Se pide el estado final (no "alternar"): un doble envío no lo da vuelta.
    local = request.local_personal
    acciones = {'cerrar': False, 'abrir': True}
    accion = request.POST.get('accion')
    if accion not in acciones:
        messages.error(request, 'La acción solicitada no es válida.')
        return redirect('pedidos:caja')
    Local.objects.filter(pk=local.pk).update(recibe_pedidos=acciones[accion])
    if acciones[accion]:
        messages.success(request, f'{local.nombre}: pedidos por QR abiertos.')
    else:
        cerradas, abiertas = cerrar_cuentas_del_local(local)
        messages.success(request, f'{local.nombre}: pedidos por QR cerrados. Lo ya pagado sigue en cocina. '
                                  f'Mesas cerradas: {cerradas}.')
        if abiertas:
            detalle = '; '.join(f'Mesa {mesa.numero} ({motivo})' for mesa, motivo in abiertas)
            messages.warning(request, f'Siguen abiertas: {detalle}')
    return redirect('pedidos:caja')


@staff_member_required
@con_local
@require_POST
def cerrar_mesa(request, cuenta_id):
    get_object_or_404(Cuenta, pk=cuenta_id, mesa__local=request.local_personal)
    try:
        cuenta, cerrada = cerrar_cuenta(cuenta_id)
    except ErrorPago as exc:
        messages.warning(request, str(exc))
    else:
        if cerrada:
            messages.success(request, f'{cuenta.mesa.local.nombre}, Mesa {cuenta.mesa.numero}: cuenta '
                f'#{cuenta.pk} cerrada. Lista para una nueva visita.')
        else:
            messages.info(request, f'La cuenta #{cuenta.pk} ya estaba cerrada.')
    return redirect('pedidos:caja')
