from django.core.management.base import BaseCommand

from lacteos import servicios


class Command(BaseCommand):
    help = "Recalcula la vida útil dinámica de los lotes con stock y revisa sensores (programar cada 15 min)"

    def handle(self, *args, **o):
        n = servicios.recalcular_todos()
        s = servicios.revisar_sensores()
        self.stdout.write(self.style.SUCCESS(f"{n} lotes recalculados; {s} alertas de sensor nuevas"))
