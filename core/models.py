"""Base común a los siete proyectos: tokens de API con alcances y auditoría."""
import secrets

from django.db import models


def _nueva_clave():
    return secrets.token_hex(20)


class TokenAPI(models.Model):
    """Credencial para sensores, Node-RED, n8n, Odoo, el CEDI y el agente.

    Cada token tiene solo los alcances que necesita (mínimo privilegio):
    lectura, sensores, integracion, agente, analitica.
    """
    ALCANCES = ["lectura", "sensores", "integracion", "agente", "analitica"]

    nombre = models.CharField(max_length=80, unique=True)
    clave = models.CharField(max_length=64, unique=True, default=_nueva_clave)
    alcances = models.CharField(max_length=200, help_text="Separados por coma: " + ", ".join(ALCANCES))
    activo = models.BooleanField(default=True)
    creado = models.DateTimeField(auto_now_add=True)
    ultimo_uso = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "token de API"
        verbose_name_plural = "tokens de API"

    def lista_alcances(self):
        return [a.strip() for a in self.alcances.split(",") if a.strip()]

    def tiene(self, alcance):
        return self.activo and alcance in self.lista_alcances()

    def __str__(self):
        return f"{self.nombre} ({self.alcances})"


class RegistroAuditoria(models.Model):
    """Bitácora inmutable de acciones relevantes (incluidas las del agente)."""

    class TipoActor(models.TextChoices):
        USUARIO = "usuario", "Usuario"
        AGENTE = "agente", "Agente de IA"
        SISTEMA = "sistema", "Sistema"
        API = "api", "Integración por API"

    class Resultado(models.TextChoices):
        OK = "ok", "Correcto"
        BLOQUEADO = "bloqueado", "Bloqueado"
        ERROR = "error", "Error"

    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.CharField(max_length=120)
    tipo_actor = models.CharField(max_length=10, choices=TipoActor.choices)
    accion = models.CharField(max_length=120)
    objeto = models.CharField(max_length=120, blank=True)
    detalle = models.JSONField(default=dict, blank=True)
    resultado = models.CharField(max_length=10, choices=Resultado.choices, default=Resultado.OK)

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "registro de auditoría"
        verbose_name_plural = "registros de auditoría"

    def __str__(self):
        return f"{self.fecha:%Y-%m-%d %H:%M} {self.actor}: {self.accion} [{self.resultado}]"
