from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import Count, Q
from django.utils import timezone

from repanier.const import EmailDeliveryStatus, EmailNature
from repanier.models.emaillog import EmailLog


class Command(BaseCommand):
    help = (
        "Measure email volume from EmailLog per nature and per day over the "
        "last N days (KPI reference for the Brevo quota reduction plan).\n"
        "Read-only. Each Repanier site has its own database, so run this "
        "command on every site and compare the outputs. --quota=300 gives the "
        "daily Brevo quota used to flag days above it and the 80% alert."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=14,
            help="Période analysée en jours (défaut : 14).",
        )
        parser.add_argument(
            "--quota",
            type=int,
            default=300,
            help="Quota de mails par jour du fournisseur SMTP (défaut : 300).",
        )
        parser.add_argument(
            "--top",
            type=int,
            default=10,
            help="Nombre de destinataires les plus sollicités à afficher (défaut : 10).",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            help="Sortie JSON (une ligne) pour consolidation multi-sites.",
        )

    def handle(self, *args, **options):
        days = options["days"]
        quota = options["quota"]
        top = options["top"]
        as_json = options["json"]

        site_name = getattr(settings, "REPANIER_SETTINGS_GROUP_NAME", "?")
        since = timezone.now() - timedelta(days=days)

        per_nature = list(self._aggregate(since, "nature"))
        per_day = list(self._aggregate(since, "created_at__date"))
        total = sum(row["total"] for row in per_day)
        if as_json:
            import json

            self.stdout.write(
                json.dumps(
                    {
                        "site": site_name,
                        "days": days,
                        "quota": quota,
                        "total": total,
                        "per_nature": per_nature,
                        "per_day": [
                            {**row, "created_at__date": str(row["created_at__date"])}
                            for row in per_day
                        ],
                    }
                )
            )
            return

        self.stdout.write(f"=== Mesure mails - {site_name} ===")
        self.stdout.write(f"Période : {days} derniers jours, quota : {quota}/jour")
        if total == 0:
            self.stdout.write("Aucun mail sur la période.")
            return

        # --- Per nature ---
        self.stdout.write("")
        self.stdout.write("[Par nature]")
        for row in per_nature:
            label = EmailNature(row["nature"]).label
            pct = (100.0 * row["errors"] / row["total"]) if row["total"] else 0.0
            self.stdout.write(
                f"  {label:<20} total={row['total']:<6} erreurs={row['errors']:<5} "
                f"({pct:.1f}%)  moyenne={row['total'] / days:.1f}/jour"
            )

        # --- Per day, with quota breaches ---
        self.stdout.write("")
        self.stdout.write("[Par jour]")
        breach_days = 0
        peak_total = 0
        peak_day = None
        for row in per_day:
            day = row["created_at__date"]
            if row["total"] > peak_total:
                peak_total = row["total"]
                peak_day = day
            flag = " << QUOTA" if row["total"] > quota else ""
            if row["total"] > quota:
                breach_days += 1
            self.stdout.write(
                f"  {day}  total={row['total']:<6} erreurs={row['errors']}{flag}"
            )

        # --- Quota alert ---
        last7 = since + timedelta(days=max(days - 7, 0))
        last7_total = EmailLog.objects.filter(created_at__gte=last7).count()
        last7_avg = last7_total / 7.0
        alert_pct = 100.0 * last7_avg / quota if quota else 0.0
        self.stdout.write("")
        self.stdout.write("[Quota]")
        self.stdout.write(
            f"  moyenne 7 derniers jours : {last7_avg:.1f}/jour "
            f"({alert_pct:.0f}% du quota)"
        )
        if alert_pct >= 80:
            self.stdout.write(
                self.style.WARNING(
                    f"  ALERTE : moyenne 7j >= 80% du quota ({quota}/jour)"
                )
            )
        self.stdout.write(
            f"  jours au-dessus du quota : {breach_days} ; "
            f"pic : {peak_total} le {peak_day}"
        )

        # --- Top recipients ---
        self.stdout.write("")
        self.stdout.write(f"[Top {top} destinataires]")
        for row in (
            EmailLog.objects.filter(created_at__gte=since)
            .values("recipient_email")
            .annotate(total=Count("id"))
            .order_by("-total")[:top]
        ):
            self.stdout.write(f"  {row['recipient_email']:<40} {row['total']}")

        self.stdout.write("")
        self.stdout.write(f"Total période : {total} mails.")

    @staticmethod
    def _aggregate(since, field):
        return (
            EmailLog.objects.filter(created_at__gte=since)
            .values(field)
            .annotate(
                total=Count("id"),
                errors=Count(
                    "id", filter=Q(status=EmailDeliveryStatus.SEND_ERROR)
                ),
            )
            .order_by(field)
        )
