from datetime import timedelta

from django import forms
from django.utils import timezone

from . import models as m


class Bootstrap:
    """Agrega las clases de Bootstrap 5 a todos los campos."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for campo in self.fields.values():
            w = campo.widget
            if isinstance(w, (forms.CheckboxInput,)):
                w.attrs.setdefault("class", "form-check-input")
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                w.attrs.setdefault("class", "form-select")
            else:
                w.attrs.setdefault("class", "form-control")


FECHA_HORA = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


class OrdenoForm(Bootstrap, forms.ModelForm):
    class Meta:
        model = m.Ordeno
        fields = ["animal", "fecha_hora", "turno", "litros", "observacion"]
        widgets = {"fecha_hora": FECHA_HORA}


class EntregaForm(Bootstrap, forms.ModelForm):
    class Meta:
        model = m.EntregaLeche
        fields = ["proveedor", "fecha_hora_llegada", "litros", "temperatura_llegada", "sensor_tanque", "ordenos"]
        widgets = {"fecha_hora_llegada": FECHA_HORA, "ordenos": forms.SelectMultiple(attrs={"size": 8})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        desde = timezone.now() - timedelta(days=2)
        self.fields["ordenos"].queryset = (m.Ordeno.objects.filter(fecha_hora__gte=desde, entregas__isnull=True)
                                           .select_related("animal"))
        self.fields["ordenos"].help_text = "Ordeños de las últimas 48 h aún sin entrega (Ctrl+clic para varios)"


class AnalisisEntregaForm(Bootstrap, forms.ModelForm):
    class Meta:
        model = m.AnalisisCalidad
        fields = ["grasa_pct", "proteina_pct", "solidos_totales_pct", "densidad", "acidez_dornic", "ph",
                  "prueba_alcohol_ok", "antibioticos", "ufc_ml", "ccs_ml", "responsable", "observacion"]


class LoteForm(Bootstrap, forms.Form):
    producto = forms.ModelChoiceField(m.Producto.objects.filter(activo=True))
    orden = forms.ModelChoiceField(m.OrdenProduccion.objects.exclude(estado__in=["terminada", "cancelada"]),
                                   required=False)
    fecha_elaboracion = forms.DateTimeField(initial=timezone.now, widget=FECHA_HORA)
    cantidad_producida = forms.IntegerField(min_value=1)
    unidades_merma_proceso = forms.IntegerField(min_value=0, initial=0)
    entregas = forms.ModelMultipleChoiceField(
        m.EntregaLeche.objects.none(),
        help_text="Entregas de leche usadas; los litros se reparten en proporción a lo disponible",
        widget=forms.SelectMultiple(attrs={"size": 6}))
    litros_usados = forms.FloatField(min_value=0.1)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        desde = timezone.now() - timedelta(days=4)
        self.fields["entregas"].queryset = (m.EntregaLeche.objects.filter(estado="aceptada", fecha_hora_llegada__gte=desde)
                                            .select_related("proveedor").order_by("-fecha_hora_llegada"))

    def clean(self):
        d = super().clean()
        entregas = d.get("entregas") or []
        disp = sum(e.litros_disponibles for e in entregas)
        if d.get("litros_usados") and d["litros_usados"] > disp + 1e-6:
            raise forms.ValidationError(f"Las entregas seleccionadas solo tienen {disp:.1f} L disponibles")
        return d


class OrdenProduccionForm(Bootstrap, forms.ModelForm):
    class Meta:
        model = m.OrdenProduccion
        fields = ["producto", "fecha_plan", "cantidad_plan"]
        widgets = {"fecha_plan": forms.DateInput(attrs={"type": "date"})}


class PedidoForm(Bootstrap, forms.ModelForm):
    class Meta:
        model = m.Pedido
        fields = ["cliente", "canal", "fecha_requerida", "referencia_externa"]
        widgets = {"fecha_requerida": FECHA_HORA}


LineasPedidoFormSet = forms.inlineformset_factory(m.Pedido, m.PedidoLinea, fields=["producto", "cantidad"],
                                                  extra=3, can_delete=False)


class ConteoForm(Bootstrap, forms.Form):
    lote = forms.ModelChoiceField(m.Lote.objects.filter(estado="liberado"))
    cantidad_fisica = forms.IntegerField(min_value=0)


class MermaForm(Bootstrap, forms.Form):
    lote = forms.ModelChoiceField(m.Lote.objects.exclude(estado="agotado"))
    cantidad = forms.IntegerField(min_value=1)
    motivo = forms.CharField(max_length=60, initial="Vencido en cámara")


class ReclamoForm(Bootstrap, forms.ModelForm):
    class Meta:
        model = m.Reclamo
        fields = ["cliente", "lote", "tipo", "motivo", "cantidad"]


class RetiroForm(Bootstrap, forms.ModelForm):
    class Meta:
        model = m.RetiroLote
        fields = ["lote", "motivo", "es_simulacro"]


class SimulacroForm(Bootstrap, forms.ModelForm):
    class Meta:
        model = m.SimulacroRastreo
        fields = ["lote", "metodo", "minutos", "origen_completo", "responsable", "notas"]


class SUSForm(Bootstrap, forms.Form):
    PREGUNTAS = [
        "Creo que me gustaría usar este aplicativo con frecuencia.",
        "Encontré el aplicativo innecesariamente complejo.",
        "Pensé que el aplicativo era fácil de usar.",
        "Creo que necesitaría ayuda de un técnico para poder usarlo.",
        "Encontré que las funciones estaban bien integradas.",
        "Pensé que había demasiada inconsistencia en el aplicativo.",
        "Imagino que la mayoría aprendería a usarlo muy rápido.",
        "Encontré el aplicativo muy engorroso de usar.",
        "Me sentí muy seguro usando el aplicativo.",
        "Necesité aprender muchas cosas antes de poder usarlo.",
    ]
    participante = forms.CharField(max_length=60)
    rol = forms.CharField(max_length=60, required=False)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        opciones = [(i, str(i)) for i in range(1, 6)]
        for i, p in enumerate(self.PREGUNTAS, 1):
            self.fields[f"p{i}"] = forms.TypedChoiceField(label=f"{i}. {p}", choices=opciones, coerce=int,
                                                         widget=forms.RadioSelect(attrs={"class": "form-check-input"}))


class AprobacionForm(Bootstrap, forms.Form):
    vehiculo = forms.ModelChoiceField(m.Vehiculo.objects.all(), required=False)
    km = forms.FloatField(required=False, min_value=0, help_text="Distancia de la ruta (QGIS)")
    correcta = forms.BooleanField(required=False, initial=True, label="La propuesta es correcta (evaluación E3)")
    comentario = forms.CharField(required=False, max_length=300)


class DespachoManualForm(Bootstrap, forms.Form):
    """Práctica actual (línea base): el operador elige lotes por orden de llegada."""
    vehiculo = forms.ModelChoiceField(m.Vehiculo.objects.all(), required=False)
    km = forms.FloatField(required=False, min_value=0)
    tiempo_planificacion_min = forms.FloatField(required=False, min_value=0, label="Minutos que tomó planificar")
