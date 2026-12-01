from django.db import models
from django.conf import settings
import uuid
from decimal import Decimal

class Pedido(models.Model):

    class Estado(models.TextChoices):
        SIN_PAGAR = ('sin_pagar', 'Pendiente de pago')
        POR_COBRAR = ('por_cobrar', 'Por pagar en caja')
        PENDIENTE = ('pendiente', 'Pendiente')
        EN_PREPARACION = ('en_preparacion', 'En preparación')
        LISTO = ('listo', 'Listo')
        ENTREGADO = ('entregado', 'Entregado')
        CANCELADO = ('cancelado', 'Cancelado')
    mesa = models.ForeignKey('mesas.Mesa', on_delete=models.PROTECT, related_name='pedidos')
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.SIN_PAGAR)
    cuenta = models.ForeignKey('Cuenta', on_delete=models.PROTECT, related_name='pedidos', null=True, blank=True)
    cliente_clave = models.CharField(max_length=64, blank=True, db_index=True)
    checkout_clave = models.CharField(max_length=64, unique=True, null=True, blank=True)
    propina = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    mayoria_edad_confirmada = models.BooleanField(default=False)
    nombre = models.CharField(max_length=30, blank=True, default='')
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(propina__gte=0),
                name='pedido_propina_no_negativa',
            ),
        ]

    @property
    def subtotal_productos(self):
        return sum((detalle.subtotal for detalle in self.detalles.all()), Decimal('0'))

    @property
    def total_con_propina(self):
        return self.subtotal_productos + self.propina

    def __str__(self):
        return f'Pedido #{self.pk} - Mesa {self.mesa.numero}'

class DetallePedido(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='detalles')
    producto = models.ForeignKey('carta.Producto', on_delete=models.PROTECT, related_name='detalles_pedido')
    nombre_producto = models.CharField(max_length=255)
    precio_unitario = models.DecimalField(max_digits=12, decimal_places=2)
    # Precio sin el descuento del menú del día, para mostrarlo tachado. Vacío si no hubo descuento.
    precio_original = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    cantidad = models.PositiveIntegerField()
    requiere_mayoria_edad = models.BooleanField(default=False)
    opciones = models.JSONField(default=list, blank=True)

    @property
    def subtotal(self):
        return self.precio_unitario * self.cantidad

    @property
    def subtotal_original(self):
        return None if self.precio_original is None else self.precio_original * self.cantidad

    def __str__(self):
        return f'{self.cantidad} × {self.nombre_producto}'

class Cuenta(models.Model):

    class Estado(models.TextChoices):
        ABIERTA = ('abierta', 'Abierta')
        CERRADA = ('cerrada', 'Cerrada')
    mesa = models.ForeignKey('mesas.Mesa', on_delete=models.PROTECT, related_name='cuentas')
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ABIERTA)
    creada = models.DateTimeField(auto_now_add=True)
    cerrada = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-creada']
        constraints = [models.UniqueConstraint(fields=['mesa'], condition=models.Q(estado='abierta'), name='una_cuenta_abierta_por_mesa')]

    def __str__(self):
        return f'Cuenta #{self.pk} - Mesa {self.mesa.numero}'

class Pago(models.Model):

    class Metodo(models.TextChoices):
        EFECTIVO = ('efectivo', 'Efectivo')
        DEBITO = ('debito', 'Tarjeta de débito')
        CREDITO = ('credito', 'Tarjeta de crédito')
        WEBPAY = ('webpay', 'Webpay Plus (integración)')
    cuenta = models.ForeignKey('Cuenta', on_delete=models.PROTECT, related_name='pagos')
    pedido = models.OneToOneField('Pedido', on_delete=models.PROTECT, related_name='pago', null=True, blank=True)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    metodo = models.CharField(max_length=20, choices=Metodo.choices)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='pagos_registrados', null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    intento_webpay = models.OneToOneField('IntentoWebpay', on_delete=models.PROTECT, related_name='pago_confirmado', null=True, blank=True)

    class Meta:
        ordering = ['-creado']
        constraints = [models.CheckConstraint(condition=models.Q(monto__gt=0), name='pago_monto_positivo')]

    def __str__(self):
        return f'Pago #{self.pk} - Cuenta #{self.cuenta_id}'

def generar_orden_webpay():
    return 'K' + uuid.uuid4().hex[:25]

class IntentoWebpay(models.Model):

    class Estado(models.TextChoices):
        CREADO = ('creado', 'Creado')
        INICIADO = ('iniciado', 'Iniciado')
        POR_VERIFICAR = ('por_verificar', 'Por verificar')
        AUTORIZADO = ('autorizado', 'Autorizado')
        RECHAZADO = ('rechazado', 'Rechazado')
        ANULADO = ('anulado', 'Anulado')
        FALLIDO = ('fallido', 'Fallido')
    pedido = models.ForeignKey('Pedido', on_delete=models.PROTECT, related_name='intentos_webpay', null=True, blank=True)
    cuenta = models.ForeignKey('Cuenta', on_delete=models.PROTECT, related_name='intentos_webpay')
    orden_compra = models.CharField(max_length=26, unique=True, default=generar_orden_webpay, editable=False)
    session_id = models.UUIDField(default=uuid.uuid4, editable=False)
    token = models.CharField(max_length=64, unique=True, null=True, blank=True)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    propina = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.CREADO)
    iniciado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='intentos_webpay', null=True, blank=True)
    codigo_autorizacion = models.CharField(max_length=32, blank=True)
    codigo_respuesta = models.IntegerField(null=True, blank=True)
    tipo_pago = models.CharField(max_length=8, blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-creado']
        constraints = [
            models.CheckConstraint(condition=models.Q(monto__gt=0), name='intento_webpay_monto_positivo'),
            models.CheckConstraint(condition=models.Q(subtotal__gte=0), name='intento_subtotal_no_negativo'),
            models.CheckConstraint(condition=models.Q(propina__gte=0), name='intento_propina_no_negativa'),
            models.UniqueConstraint(fields=['cuenta'], condition=models.Q(pedido__isnull=True, estado__in=['creado', 'iniciado', 'por_verificar']), name='un_intento_webpay_activo_por_cuenta'),
            models.UniqueConstraint(fields=['pedido'], condition=models.Q(pedido__isnull=False, estado__in=['creado', 'iniciado', 'por_verificar']), name='un_intento_activo_por_pedido'),
        ]

    def __str__(self):
        return f'{self.orden_compra} - {self.get_estado_display()}'
    detalle = models.JSONField(default=list, blank=True)
    url_webpay = models.URLField(max_length=255, blank=True)
    ultimos_digitos = models.CharField(max_length=4, blank=True)
    fecha_transaccion = models.CharField(max_length=64, blank=True)
    observacion = models.CharField(max_length=255, blank=True)
    retorno_confirmable = models.BooleanField(default=False)

    # Una cancelación local impide confirmar después un token abandonado.
    cancelacion_solicitada = models.BooleanField(default=False)
    formulario_abierto = models.BooleanField(default=False)
    # Cada botón de reintento tiene un único sucesor, incluso con doble clic.
    reintento_de = models.OneToOneField('self', on_delete=models.PROTECT,
        related_name='siguiente_intento', null=True, blank=True)
