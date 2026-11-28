"""
Modelo de datos del módulo de lácteos (sección 1.5.4 del documento).

Grupos de entidades:
  * Origen: Proveedor, Potrero, Animal, Ordeno, EntregaLeche
  * Producción y calidad: Producto, OrdenProduccion, Lote, ConsumoLeche,
    EtapaLote, AnalisisCalidad, EnsayoVidaUtil
  * Físico-digital: Sensor, LecturaTemperatura, Alerta
  * Inventario: MovimientoInventario (kardex), ConteoFisico
  * Distribución y transporte: Cliente, Pedido, PedidoLinea, Vehiculo,
    Despacho, DespachoLinea, PuntoGPS
  * Cliente y logística inversa: Reclamo, RetiroLote
  * Agente y validación: PropuestaAgente, SimulacroRastreo, EvaluacionSUS
"""
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from .nucleo import gs1

USUARIO = settings.AUTH_USER_MODEL


def _codigo(prefijo, modelo, fecha=None):
    fecha = fecha or timezone.localdate()
    base = f"{prefijo}-{fecha:%Y%m%d}-"
    n = modelo.objects.filter(codigo__startswith=base).count() + 1
    while modelo.objects.filter(codigo=f"{base}{n:03d}").exists():
        n += 1
    return f"{base}{n:03d}"


# =============================================================================
# 1. Abastecimiento y origen
# =============================================================================
class Proveedor(models.Model):
    class Tipo(models.TextChoices):
        HATO_UPEC = "hato_upec", "Hato del centro experimental UPEC"
        PRODUCTOR = "productor", "Pequeño productor de leche"
        INSUMOS = "insumos", "Proveedor de insumos (cultivos, envases)"

    codigo = models.CharField(max_length=20, unique=True)
    nombre = models.CharField(max_length=120)
    tipo = models.CharField(max_length=12, choices=Tipo.choices, default=Tipo.PRODUCTOR)
    contacto = models.CharField(max_length=120, blank=True)
    telefono = models.CharField(max_length=30, blank=True)
    latitud = models.FloatField(null=True, blank=True)
    longitud = models.FloatField(null=True, blank=True)
    odoo_id = models.IntegerField(null=True, blank=True, help_text="res.partner en Odoo")
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "proveedores"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Potrero(models.Model):
    codigo = models.CharField(max_length=20, unique=True)
    nombre = models.CharField(max_length=80)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.CASCADE, related_name="potreros")
    latitud = models.FloatField(null=True, blank=True)
    longitud = models.FloatField(null=True, blank=True)
    area_ha = models.FloatField(null=True, blank=True)

    def __str__(self):
        return f"{self.codigo} · {self.nombre}"


class Animal(models.Model):
    codigo = models.CharField("arete / código", max_length=20, unique=True)
    nombre = models.CharField(max_length=60, blank=True)
    raza = models.CharField(max_length=40, blank=True)
    fecha_nacimiento = models.DateField(null=True, blank=True)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name="animales")
    potrero = models.ForeignKey(Potrero, on_delete=models.SET_NULL, null=True, blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "animales"
        ordering = ["codigo"]

    def __str__(self):
        return f"{self.codigo} {self.nombre}".strip()


class Ordeno(models.Model):
    class Turno(models.TextChoices):
        AM = "am", "Mañana"
        PM = "pm", "Tarde"

    animal = models.ForeignKey(Animal, on_delete=models.PROTECT, related_name="ordenos")
    fecha_hora = models.DateTimeField(default=timezone.now, db_index=True)
    turno = models.CharField(max_length=2, choices=Turno.choices, default=Turno.AM)
    litros = models.FloatField()
    observacion = models.CharField(max_length=200, blank=True)
    registrado_por = models.ForeignKey(USUARIO, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "ordeño"
        ordering = ["-fecha_hora"]

    def __str__(self):
        return f"{self.animal} {self.fecha_hora:%Y-%m-%d} {self.turno} {self.litros} L"


class Sensor(models.Model):
    class Ubicacion(models.TextChoices):
        TANQUE = "tanque", "Tanque de enfriamiento"
        PROCESO = "proceso", "Proceso (pasteurizador)"
        CAMARA = "camara", "Cámara de producto terminado"
        VEHICULO = "vehiculo", "Vehículo refrigerado"

    codigo = models.CharField(max_length=20, unique=True)
    codigo_externo = models.CharField(max_length=80, blank=True, db_index=True,
                                      help_text="Id del dispositivo en otra plataforma (p. ej. Vento: smart-dairy-frio)")
    nombre = models.CharField(max_length=80)
    ubicacion = models.CharField(max_length=10, choices=Ubicacion.choices)
    temp_min = models.FloatField(default=0.0)
    temp_max = models.FloatField(default=6.0)
    intervalo_min = models.PositiveIntegerField(default=5, help_text="Frecuencia esperada de lectura")
    activo = models.BooleanField(default=True)
    ultima_lectura = models.DateTimeField(null=True, blank=True)
    ultima_temperatura = models.FloatField(null=True, blank=True)

    class Meta:
        verbose_name_plural = "sensores"

    def __str__(self):
        return f"{self.codigo} · {self.nombre}"

    @property
    def en_linea(self):
        if not self.ultima_lectura:
            return False
        return timezone.now() - self.ultima_lectura <= timedelta(minutes=3 * self.intervalo_min)


class EntregaLeche(models.Model):
    """Recepción de leche cruda en acopio (contrato «leche del centro → planta»)."""

    class Estado(models.TextChoices):
        RECIBIDA = "recibida", "Recibida (en análisis)"
        ACEPTADA = "aceptada", "Aceptada"
        RECHAZADA = "rechazada", "Rechazada"

    codigo = models.CharField(max_length=30, unique=True, blank=True)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name="entregas")
    fecha_hora_llegada = models.DateTimeField(default=timezone.now, db_index=True)
    fecha_hora_fin_recepcion = models.DateTimeField(null=True, blank=True)
    litros = models.FloatField()
    temperatura_llegada = models.FloatField(null=True, blank=True)
    ordenos = models.ManyToManyField(Ordeno, blank=True, related_name="entregas",
                                     help_text="Ordeños que componen la entrega (trazabilidad al animal)")
    sensor_tanque = models.ForeignKey(Sensor, on_delete=models.SET_NULL, null=True, blank=True,
                                      limit_choices_to={"ubicacion": "tanque"})
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.RECIBIDA)
    motivo_rechazo = models.CharField(max_length=200, blank=True)
    odoo_compra_id = models.IntegerField(null=True, blank=True, help_text="purchase.order en Odoo")
    registrado_por = models.ForeignKey(USUARIO, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "entrega de leche"
        verbose_name_plural = "entregas de leche"
        ordering = ["-fecha_hora_llegada"]

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = _codigo("EL", EntregaLeche, timezone.localtime(self.fecha_hora_llegada).date())
        super().save(*args, **kwargs)

    @property
    def tiempo_recepcion_min(self):
        if self.fecha_hora_fin_recepcion:
            return round((self.fecha_hora_fin_recepcion - self.fecha_hora_llegada).total_seconds() / 60, 1)
        return None

    @property
    def litros_usados(self):
        return self.consumos.aggregate(s=Sum("litros"))["s"] or 0.0

    @property
    def litros_disponibles(self):
        return max(0.0, self.litros - self.litros_usados)

    def __str__(self):
        return f"{self.codigo} · {self.proveedor} · {self.litros} L"


# =============================================================================
# 2-3. Producción y calidad
# =============================================================================
class Producto(models.Model):
    class Tipo(models.TextChoices):
        LECHE = "leche", "Leche pasteurizada"
        YOGUR = "yogur", "Yogur"
        QUESO = "queso", "Queso fresco"
        OTRO = "otro", "Otro"

    codigo = models.CharField(max_length=20, unique=True)
    nombre = models.CharField(max_length=100)
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    gtin = models.CharField("GTIN-13/14", max_length=14, unique=True)
    unidad = models.CharField(max_length=20, default="unidad")
    contenido = models.CharField(max_length=30, blank=True, help_text="p. ej. 1 L, 500 g")
    litros_leche_por_unidad = models.FloatField(help_text="Rendimiento esperado (L de leche por unidad)")
    vida_util_ref_dias = models.FloatField(help_text="Vida útil a la temperatura de referencia")
    temp_ref = models.FloatField(default=4.0)
    temp_max_almacen = models.FloatField(default=6.0)
    q10 = models.FloatField(default=2.5, help_text="Supuesto inicial; calibrar en F8")
    peso_acopio = models.FloatField(default=0.25, help_text="Peso de la exposición térmica de la leche cruda")
    vida_min_despacho_dias = models.FloatField(default=2.0, help_text="Vida mínima para salir de planta")
    precio = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    odoo_id = models.IntegerField(null=True, blank=True, help_text="product.product en Odoo")
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class OrdenProduccion(models.Model):
    class Estado(models.TextChoices):
        PLAN = "plan", "Planificada"
        PROCESO = "proceso", "En proceso"
        TERMINADA = "terminada", "Terminada"
        CANCELADA = "cancelada", "Cancelada"

    codigo = models.CharField(max_length=30, unique=True, blank=True)
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT)
    fecha_plan = models.DateField(default=timezone.localdate)
    cantidad_plan = models.PositiveIntegerField()
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PLAN)
    odoo_id = models.IntegerField(null=True, blank=True, help_text="mrp.production en Odoo")
    creado_por = models.ForeignKey(USUARIO, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "orden de producción"
        verbose_name_plural = "órdenes de producción"
        ordering = ["-fecha_plan"]

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = _codigo("OP", OrdenProduccion, self.fecha_plan)
        super().save(*args, **kwargs)

    @property
    def cantidad_real(self):
        return self.lotes.aggregate(s=Sum("cantidad_producida"))["s"] or 0

    @property
    def cumplimiento_pct(self):
        return round(100 * self.cantidad_real / self.cantidad_plan, 1) if self.cantidad_plan else None

    def __str__(self):
        return f"{self.codigo} · {self.producto}"


class Lote(models.Model):
    class Estado(models.TextChoices):
        PROCESO = "proceso", "En proceso"
        LIBERADO = "liberado", "Liberado"
        RETENIDO = "retenido", "Retenido (calidad)"
        AGOTADO = "agotado", "Agotado / despachado"
        RETIRADO = "retirado", "Retirado del mercado"
        VENCIDO = "vencido", "Vencido"

    codigo = models.CharField(max_length=30, unique=True, blank=True)
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="lotes")
    orden = models.ForeignKey(OrdenProduccion, on_delete=models.SET_NULL, null=True, blank=True, related_name="lotes")
    fecha_elaboracion = models.DateTimeField(default=timezone.now, db_index=True)
    cantidad_producida = models.PositiveIntegerField()
    unidades_merma_proceso = models.PositiveIntegerField(default=0)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.LIBERADO)
    vencimiento_nominal = models.DateField(null=True, blank=True, help_text="Fecha impresa (vida útil de referencia)")
    # --- Vida útil dinámica (se recalcula con la historia térmica) ---
    horas_equivalentes = models.FloatField(default=0.0)
    vida_restante_dias = models.FloatField(null=True, blank=True)
    vencimiento_dinamico = models.DateTimeField(null=True, blank=True)
    metodo_vida = models.CharField(max_length=12, default="cinetico")
    resumen_termico = models.JSONField(default=dict, blank=True)
    ultimo_calculo = models.DateTimeField(null=True, blank=True)
    observaciones = models.TextField(blank=True)

    class Meta:
        ordering = ["-fecha_elaboracion"]

    def save(self, *args, **kwargs):
        if not self.codigo:
            f = timezone.localtime(self.fecha_elaboracion).date()
            self.codigo = _codigo(self.producto.codigo, Lote, f)
        if not self.vencimiento_nominal:
            self.vencimiento_nominal = (timezone.localtime(self.fecha_elaboracion)
                                        + timedelta(days=self.producto.vida_util_ref_dias)).date()
        super().save(*args, **kwargs)

    @property
    def litros_leche_usados(self):
        return self.consumos.aggregate(s=Sum("litros"))["s"] or 0.0

    @property
    def rendimiento_l_por_unidad(self):
        return round(self.litros_leche_usados / self.cantidad_producida, 3) if self.cantidad_producida else None

    @property
    def stock(self):
        return self.movimientos.aggregate(s=Sum("cantidad"))["s"] or 0

    @property
    def cadena_gs1(self):
        return gs1.cadena_elementos(self.producto.gtin, self.codigo, self.vencimiento_nominal,
                                    timezone.localtime(self.fecha_elaboracion))

    @property
    def url_procedencia(self):
        return gs1.digital_link(settings.DOMINIO_PUBLICO, self.producto.gtin, self.codigo, self.vencimiento_nominal)

    @property
    def semaforo(self):
        v = self.vida_restante_dias
        if v is None:
            return "secondary"
        if v <= 0:
            return "dark"
        if v < self.producto.vida_min_despacho_dias:
            return "danger"
        if v < 0.4 * self.producto.vida_util_ref_dias:
            return "warning"
        return "success"

    def __str__(self):
        return self.codigo


class ConsumoLeche(models.Model):
    """Vínculo lote ↔ entregas de leche (genealogía hacia el ordeño)."""
    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, related_name="consumos")
    entrega = models.ForeignKey(EntregaLeche, on_delete=models.PROTECT, related_name="consumos")
    litros = models.FloatField()

    class Meta:
        verbose_name = "consumo de leche"
        verbose_name_plural = "consumos de leche"


class EtapaLote(models.Model):
    """Dónde estuvo el lote y con qué sensor: arma su historia térmica."""

    class Etapa(models.TextChoices):
        ACOPIO = "acopio", "Acopio (leche cruda en tanque)"
        PROCESO = "proceso", "Proceso"
        CAMARA = "camara", "Cámara de producto terminado"
        TRANSITO = "transito", "Transporte refrigerado"

    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, related_name="etapas")
    etapa = models.CharField(max_length=10, choices=Etapa.choices)
    sensor = models.ForeignKey(Sensor, on_delete=models.SET_NULL, null=True, blank=True)
    inicio = models.DateTimeField()
    fin = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["inicio"]
        verbose_name = "etapa del lote"
        verbose_name_plural = "etapas del lote"

    def __str__(self):
        return f"{self.lote} · {self.get_etapa_display()}"


class AnalisisCalidad(models.Model):
    entrega = models.ForeignKey(EntregaLeche, on_delete=models.CASCADE, null=True, blank=True, related_name="analisis")
    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, null=True, blank=True, related_name="analisis")
    fecha = models.DateTimeField(default=timezone.now)
    grasa_pct = models.FloatField(null=True, blank=True)
    proteina_pct = models.FloatField(null=True, blank=True)
    solidos_totales_pct = models.FloatField(null=True, blank=True)
    densidad = models.FloatField(null=True, blank=True, help_text="g/mL a 15 °C")
    acidez_dornic = models.FloatField(null=True, blank=True, help_text="°D")
    ph = models.FloatField(null=True, blank=True)
    prueba_alcohol_ok = models.BooleanField(null=True, blank=True)
    antibioticos = models.BooleanField(default=False, help_text="Marcar si la prueba es positiva")
    ufc_ml = models.FloatField("UFC/mL", null=True, blank=True)
    ccs_ml = models.FloatField("CCS/mL", null=True, blank=True)
    aprobado = models.BooleanField(default=True)
    responsable = models.CharField(max_length=80, blank=True)
    observacion = models.CharField(max_length=200, blank=True)

    class Meta:
        verbose_name = "análisis de calidad"
        verbose_name_plural = "análisis de calidad"
        ordering = ["-fecha"]

    def __str__(self):
        return f"Análisis {self.entrega or self.lote} {'✔' if self.aprobado else '✖'}"


class EnsayoVidaUtil(models.Model):
    """Etiqueta para entrenar el modelo de F8: un lote se retiene a T_ref desde
    ``inicio`` hasta que falla (sensorial o microbiológicamente)."""
    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, related_name="ensayos")
    inicio = models.DateTimeField()
    fin_falla = models.DateTimeField(null=True, blank=True)
    criterio = models.CharField(max_length=120, default="Acidez > 18 °D o defecto sensorial")
    caracteristicas = models.JSONField(default=dict, blank=True, help_text="Se guardan al iniciar el ensayo")

    class Meta:
        verbose_name = "ensayo de vida útil"
        verbose_name_plural = "ensayos de vida útil"

    @property
    def vida_restante_real_dias(self):
        if self.fin_falla:
            return round((self.fin_falla - self.inicio).total_seconds() / 86400, 2)
        return None


# =============================================================================
# Capa físico-digital
# =============================================================================
class LecturaTemperatura(models.Model):
    sensor = models.ForeignKey(Sensor, on_delete=models.CASCADE, related_name="lecturas")
    fecha_hora = models.DateTimeField(db_index=True)
    temperatura = models.FloatField()
    humedad = models.FloatField(null=True, blank=True)
    fuera_rango = models.BooleanField(default=False)
    recibido = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha_hora"]
        constraints = [models.UniqueConstraint(fields=["sensor", "fecha_hora"], name="lectura_unica")]
        indexes = [models.Index(fields=["sensor", "fecha_hora"])]
        verbose_name = "lectura de temperatura"
        verbose_name_plural = "lecturas de temperatura"


class Alerta(models.Model):
    class Tipo(models.TextChoices):
        EXCURSION = "excursion", "Excursión térmica"
        VIDA_BAJA = "vida_baja", "Vida restante baja"
        VENCIDO = "vencido", "Lote vencido con stock"
        SENSOR = "sensor", "Sensor sin datos"
        CALIDAD = "calidad", "Rechazo de calidad"
        RETIRO = "retiro", "Retiro de lote"

    class Nivel(models.TextChoices):
        INFO = "info", "Información"
        ADVERTENCIA = "warning", "Advertencia"
        CRITICA = "danger", "Crítica"

    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    nivel = models.CharField(max_length=8, choices=Nivel.choices, default=Nivel.ADVERTENCIA)
    mensaje = models.CharField(max_length=300)
    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    sensor = models.ForeignKey(Sensor, on_delete=models.SET_NULL, null=True, blank=True)
    lote = models.ForeignKey(Lote, on_delete=models.SET_NULL, null=True, blank=True)
    atendida = models.BooleanField(default=False)
    atendida_por = models.ForeignKey(USUARIO, on_delete=models.SET_NULL, null=True, blank=True)
    fecha_atencion = models.DateTimeField(null=True, blank=True)
    notificada = models.BooleanField(default=False, help_text="Enviada por n8n")

    class Meta:
        ordering = ["-fecha"]

    def __str__(self):
        return f"[{self.get_tipo_display()}] {self.mensaje}"


# =============================================================================
# 4. Inventario
# =============================================================================
class MovimientoInventario(models.Model):
    """Kárdex por lote. ``cantidad`` es positiva para entradas y devoluciones y
    negativa para salidas y mermas (el stock es la suma)."""

    class Tipo(models.TextChoices):
        ENTRADA = "entrada", "Entrada de producción"
        SALIDA = "salida", "Salida por despacho"
        MERMA = "merma", "Merma / vencido"
        DEVOLUCION = "devolucion", "Devolución de cliente"
        AJUSTE = "ajuste", "Ajuste por conteo"

    lote = models.ForeignKey(Lote, on_delete=models.PROTECT, related_name="movimientos")
    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    cantidad = models.IntegerField()
    referencia = models.CharField(max_length=60, blank=True)
    usuario = models.ForeignKey(USUARIO, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "movimiento de inventario"
        verbose_name_plural = "kárdex (movimientos)"

    def save(self, *args, **kwargs):
        if self.tipo in (self.Tipo.SALIDA, self.Tipo.MERMA):
            self.cantidad = -abs(self.cantidad)
        elif self.tipo in (self.Tipo.ENTRADA, self.Tipo.DEVOLUCION):
            self.cantidad = abs(self.cantidad)
        super().save(*args, **kwargs)


class ConteoFisico(models.Model):
    fecha = models.DateTimeField(default=timezone.now)
    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, related_name="conteos")
    cantidad_sistema = models.IntegerField()
    cantidad_fisica = models.IntegerField()
    usuario = models.ForeignKey(USUARIO, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "conteo físico"
        verbose_name_plural = "conteos físicos"
        ordering = ["-fecha"]

    @property
    def exactitud_pct(self):
        if self.cantidad_fisica == 0 and self.cantidad_sistema == 0:
            return 100.0
        base = max(self.cantidad_fisica, 1)
        return max(0.0, 100.0 * (1 - abs(self.cantidad_fisica - self.cantidad_sistema) / base))


# =============================================================================
# 5-6. Distribución y transporte
# =============================================================================
class Cliente(models.Model):
    class Tipo(models.TextChoices):
        TIENDA = "tienda", "Tienda"
        COMEDOR = "comedor", "Comedor"
        ONLINE = "online", "Cliente de tienda en línea"
        CEDI = "cedi", "Centro de distribución UPEC"
        OTRO = "otro", "Otro"

    codigo = models.CharField(max_length=20, unique=True)
    nombre = models.CharField(max_length=120)
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    direccion = models.CharField(max_length=200, blank=True)
    latitud = models.FloatField(null=True, blank=True)
    longitud = models.FloatField(null=True, blank=True)
    vida_min_requerida_dias = models.FloatField(default=3.0, help_text="Vida restante mínima que acepta")
    email = models.EmailField(blank=True)
    odoo_id = models.IntegerField(null=True, blank=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Pedido(models.Model):
    class Canal(models.TextChoices):
        DIRECTO = "directo", "Directo"
        ODOO = "odoo", "Odoo ventas"
        ECOMMERCE = "ecommerce", "Tienda en línea (Odoo eCommerce)"
        CEDI = "cedi", "Reposición CEDI"

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        PROPUESTO = "propuesto", "Con propuesta de despacho"
        DESPACHADO = "despachado", "Despachado"
        ENTREGADO = "entregado", "Entregado"
        CANCELADO = "cancelado", "Cancelado"

    codigo = models.CharField(max_length=30, unique=True, blank=True)
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="pedidos")
    canal = models.CharField(max_length=10, choices=Canal.choices, default=Canal.DIRECTO)
    fecha = models.DateTimeField(default=timezone.now)
    fecha_requerida = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    odoo_id = models.IntegerField(null=True, blank=True, help_text="sale.order en Odoo")
    referencia_externa = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["-fecha"]

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = _codigo("PD", Pedido, timezone.localtime(self.fecha).date())
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.codigo} · {self.cliente}"


class PedidoLinea(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="lineas")
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT)
    cantidad = models.PositiveIntegerField()

    def __str__(self):
        return f"{self.cantidad} × {self.producto}"


class Vehiculo(models.Model):
    placa = models.CharField(max_length=10, unique=True)
    descripcion = models.CharField(max_length=80)
    refrigerado = models.BooleanField(default=True)
    sensor = models.ForeignKey(Sensor, on_delete=models.SET_NULL, null=True, blank=True,
                               limit_choices_to={"ubicacion": "vehiculo"})
    costo_km = models.DecimalField(max_digits=6, decimal_places=2, default=0.45)
    factor_co2_kg_km = models.FloatField(default=0.27, help_text="kg CO₂ por km (ajustar al vehículo)")

    class Meta:
        verbose_name = "vehículo"

    def __str__(self):
        return f"{self.placa} · {self.descripcion}"


class PropuestaAgente(models.Model):
    """Propuesta de despacho del agente. Nunca se ejecuta sin aprobación humana."""

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de aprobación"
        APROBADA = "aprobada", "Aprobada y ejecutada"
        RECHAZADA = "rechazada", "Rechazada por el responsable"

    codigo = models.CharField(max_length=30, unique=True, blank=True)
    fecha = models.DateTimeField(default=timezone.now)
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="propuestas")
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    lineas = models.JSONField(default=list, help_text="[{producto, lote, cantidad, vida_restante_dias}]")
    faltantes = models.JSONField(default=list, blank=True)
    acciones_bloqueadas = models.JSONField(default=list, blank=True)
    justificacion = models.TextField(blank=True)
    generado_por = models.CharField(max_length=20, default="reglas", help_text="reglas | llm")
    tiempo_generacion_s = models.FloatField(null=True, blank=True)
    revisado_por = models.ForeignKey(USUARIO, on_delete=models.SET_NULL, null=True, blank=True)
    fecha_revision = models.DateTimeField(null=True, blank=True)
    comentario_revisor = models.CharField(max_length=300, blank=True)
    correcta = models.BooleanField(null=True, blank=True, help_text="Evaluación del responsable (E3)")

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "propuesta del agente"
        verbose_name_plural = "propuestas del agente"

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = _codigo("PA", PropuestaAgente, timezone.localtime(self.fecha).date())
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.codigo} · {self.pedido.codigo} · {self.get_estado_display()}"


class Despacho(models.Model):
    class Estado(models.TextChoices):
        PROGRAMADO = "programado", "Programado"
        EN_RUTA = "en_ruta", "En ruta"
        ENTREGADO = "entregado", "Entregado"
        CANCELADO = "cancelado", "Cancelado"

    class Origen(models.TextChoices):
        OPERADOR = "operador", "Operador (práctica actual)"
        AGENTE = "agente", "Agente con aprobación"

    codigo = models.CharField(max_length=30, unique=True, blank=True)
    pedido = models.ForeignKey(Pedido, on_delete=models.SET_NULL, null=True, blank=True, related_name="despachos")
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="despachos")
    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.SET_NULL, null=True, blank=True)
    politica = models.CharField(max_length=15, default="fefo_dinamico")
    origen_decision = models.CharField(max_length=10, choices=Origen.choices, default=Origen.OPERADOR)
    propuesta = models.ForeignKey(PropuestaAgente, on_delete=models.SET_NULL, null=True, blank=True)
    tiempo_planificacion_min = models.FloatField(null=True, blank=True, help_text="Tiempo que tomó decidir (E3)")
    fecha_programada = models.DateTimeField(default=timezone.now)
    fecha_salida = models.DateTimeField(null=True, blank=True)
    fecha_entrega = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PROGRAMADO)
    km = models.FloatField(null=True, blank=True)
    costo = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    co2_kg = models.FloatField(null=True, blank=True)
    temp_max_transito = models.FloatField(null=True, blank=True)
    a_tiempo = models.BooleanField(null=True, blank=True)
    aprobado_por = models.ForeignKey(USUARIO, on_delete=models.SET_NULL, null=True, blank=True)
    sscc = models.CharField(max_length=18, blank=True)
    contrato_enviado = models.BooleanField(default=False)
    respuesta_cedi = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-fecha_programada"]

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = _codigo("DS", Despacho, timezone.localtime(self.fecha_programada).date())
        if self.km and self.vehiculo:
            self.costo = round(float(self.vehiculo.costo_km) * self.km, 2)
            self.co2_kg = round(self.vehiculo.factor_co2_kg_km * self.km, 2)
        super().save(*args, **kwargs)

    @property
    def unidades(self):
        return self.lineas.aggregate(s=Sum("cantidad"))["s"] or 0

    def __str__(self):
        return f"{self.codigo} → {self.cliente}"


class DespachoLinea(models.Model):
    despacho = models.ForeignKey(Despacho, on_delete=models.CASCADE, related_name="lineas")
    lote = models.ForeignKey(Lote, on_delete=models.PROTECT, related_name="despachos")
    cantidad = models.PositiveIntegerField()
    vida_restante_dias = models.FloatField(null=True, blank=True, help_text="Al momento de despachar")


class PuntoGPS(models.Model):
    despacho = models.ForeignKey(Despacho, on_delete=models.CASCADE, related_name="puntos")
    fecha_hora = models.DateTimeField()
    latitud = models.FloatField()
    longitud = models.FloatField()
    velocidad_kmh = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["fecha_hora"]
        verbose_name = "punto GPS"
        verbose_name_plural = "puntos GPS"


# =============================================================================
# 7. Cliente, servicio y logística inversa
# =============================================================================
class Reclamo(models.Model):
    class Tipo(models.TextChoices):
        RECLAMO = "reclamo", "Reclamo"
        DEVOLUCION = "devolucion", "Devolución"

    codigo = models.CharField(max_length=30, unique=True, blank=True)
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT)
    lote = models.ForeignKey(Lote, on_delete=models.SET_NULL, null=True, blank=True, related_name="reclamos")
    fecha = models.DateTimeField(default=timezone.now)
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    motivo = models.CharField(max_length=200)
    cantidad = models.PositiveIntegerField(default=0)
    abierto = models.BooleanField(default=True)
    resolucion = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-fecha"]

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = _codigo("RC", Reclamo, timezone.localtime(self.fecha).date())
        super().save(*args, **kwargs)


class RetiroLote(models.Model):
    lote = models.ForeignKey(Lote, on_delete=models.PROTECT, related_name="retiros")
    motivo = models.CharField(max_length=200)
    inicio = models.DateTimeField(default=timezone.now)
    cierre = models.DateTimeField(null=True, blank=True)
    unidades_recuperadas = models.PositiveIntegerField(default=0)
    es_simulacro = models.BooleanField(default=True)

    class Meta:
        verbose_name = "retiro de lote"
        verbose_name_plural = "retiros de lote"

    @property
    def minutos(self):
        return round((self.cierre - self.inicio).total_seconds() / 60, 1) if self.cierre else None


# =============================================================================
# Validación (E1, E3, SUS)
# =============================================================================
class SimulacroRastreo(models.Model):
    """Experimento E1: rastrear un lote al azar hasta su ordeño de origen."""

    class Metodo(models.TextChoices):
        PAPEL = "papel", "Registros en papel (línea base)"
        APLICATIVO = "aplicativo", "Aplicativo"

    fecha = models.DateTimeField(default=timezone.now)
    lote = models.ForeignKey(Lote, on_delete=models.CASCADE)
    metodo = models.CharField(max_length=10, choices=Metodo.choices)
    minutos = models.FloatField()
    origen_completo = models.BooleanField(help_text="¿Se llegó a todos los ordeños/animales de origen?")
    responsable = models.CharField(max_length=80, blank=True)
    notas = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "simulacro de rastreo (E1)"
        verbose_name_plural = "simulacros de rastreo (E1)"


class EvaluacionSUS(models.Model):
    fecha = models.DateTimeField(default=timezone.now)
    participante = models.CharField(max_length=60)
    rol = models.CharField(max_length=60, blank=True)
    respuestas = models.JSONField(help_text="Lista de 10 respuestas (1–5)")
    puntaje = models.FloatField(editable=False, default=0)

    class Meta:
        verbose_name = "evaluación SUS"
        verbose_name_plural = "evaluaciones SUS"

    def save(self, *args, **kwargs):
        from .nucleo.estadistica import puntaje_sus
        self.puntaje = puntaje_sus([int(r) for r in self.respuestas])
        super().save(*args, **kwargs)
