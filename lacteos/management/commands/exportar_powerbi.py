from pathlib import Path

from django.core.management.base import BaseCommand

from lacteos.api import EXPORTABLES, escribir_csv


class Command(BaseCommand):
    help = "Exporta las tablas a CSV (UTF-8 con BOM) para Power BI / Power Query"

    def add_arguments(self, parser):
        parser.add_argument("--carpeta", default="analitica/datos")

    def handle(self, *args, **o):
        carpeta = Path(o["carpeta"])
        carpeta.mkdir(parents=True, exist_ok=True)
        for tabla in EXPORTABLES:
            with open(carpeta / f"{tabla}.csv", "w", encoding="utf-8-sig", newline="") as f:
                escribir_csv(f, tabla)
        self.stdout.write(self.style.SUCCESS(f"{len(EXPORTABLES)} archivos CSV en {carpeta.resolve()}"))
