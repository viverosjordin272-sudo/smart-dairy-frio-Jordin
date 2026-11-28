from django.core.management.base import BaseCommand, CommandError

from lacteos import odoo


class Command(BaseCommand):
    help = "Sincroniza productos, socios, compras de leche y pedidos con Odoo (XML-RPC)"

    def handle(self, *args, **o):
        try:
            res = odoo.sincronizar_todo()
        except odoo.OdooNoConfigurado as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"Odoo sincronizado: {res}"))
