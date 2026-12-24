from django.core.management.base import BaseCommand

from HomeServices_app.models import ServiceCatogarys


STARTER_SERVICES = [
    ("Home Cleaning", "Regular home cleaning for rooms, kitchen and bathrooms.", 699),
    ("Plumbing", "Leak, tap, pipe and bathroom fitting repairs.", 299),
    ("AC Repair", "AC cooling issues, servicing and repair support.", 599),
    ("Door Repair", "Door alignment, lock, hinge and handle repairs.", 349),
    ("TV Repair", "TV display, sound and power issue diagnosis and repair.", 499),
    ("Carpentry", "Furniture, door, shelf and woodwork repairs.", 399),
    ("Painting", "Wall painting and touch-up work for your home.", 899),
    ("Appliance Repair", "Repair support for everyday home appliances.", 499),
    (
        "Washing Machine Repair",
        "Washing machine drum, motor, leak and drainage repairs.",
        449,
    ),
]


class Command(BaseCommand):
    help = "Create or update Fixora's starter home services (safe to run again)."

    def handle(self, *args, **options):
        created_count = 0
        updated_count = 0

        for name, description, price in STARTER_SERVICES:
            _, created = ServiceCatogarys.objects.update_or_create(
                Name=name,
                defaults={"Description": description, "price": price},
            )
            if created:
                created_count += 1
            else:
                updated_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Starter services ready: {created_count} created, "
                f"{updated_count} updated."
            )
        )
