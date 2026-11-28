from .models import RegistroAuditoria


def registrar(actor, tipo_actor, accion, objeto="", detalle=None, resultado="ok"):
    return RegistroAuditoria.objects.create(
        actor=str(actor)[:120], tipo_actor=tipo_actor, accion=accion[:120],
        objeto=str(objeto)[:120], detalle=detalle or {}, resultado=resultado,
    )
