from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone

from repanier.const import EmailDeliveryStatus, EmailNature, SaleStatus
from repanier.models.customer import Customer
from repanier.models.emaillog import EmailLog
from repanier.models.permanenceboard import PermanenceBoard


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
        parser.add_argument(
            "--reader-window-days",
            type=int,
            default=180,
            help=(
                "Fenêtre de lecture (jours) pour l'estimation du volume "
                "d'envois d'ouverture après filtre (défaut : 180, comme "
                "Configuration.opening_mail_reader_window_days)."
            ),
        )
        parser.add_argument(
            "--member",
            type=str,
            default="",
            help=(
                "Diagnostic d'un membre (e-mail, fragment accepté) : pourquoi "
                "il recevrait ou non le mail d'ouverture (portes de sortie)."
            ),
        )

    def handle(self, *args, **options):
        days = options["days"]
        quota = options["quota"]
        top = options["top"]
        as_json = options["json"]
        reader_window_days = options["reader_window_days"]
        member_fragment = options["member"]

        if member_fragment:
            self._member_report(member_fragment, reader_window_days)
            return

        site_name = getattr(settings, "REPANIER_SETTINGS_GROUP_NAME", "?")
        since = timezone.now() - timedelta(days=days)

        per_nature = list(self._aggregate(since, "nature"))
        per_day = list(self._aggregate(since, "created_at__date"))
        total = sum(row["total"] for row in per_day)
        estimate = self._opening_estimate(reader_window_days)
        sensitivity = [
            {**self._opening_estimate(window), "window_days": window}
            for window in (90, 180, 365)
        ]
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
                        "opening_estimate": estimate,
                        "opening_estimate_sensitivity": sensitivity,
                    }
                )
            )
            return

        self.stdout.write(f"=== Mesure mails - {site_name} ===")
        self.stdout.write(f"Période : {days} derniers jours, quota : {quota}/jour")
        if total == 0:
            self.stdout.write("Aucun mail sur la période.")
            # The estimate is independent of the measurement window: show it
            # even (especially) when the period is empty.
            self.stdout.write("")
            self.stdout.write(
                f"[Estimation envoi ouverture (fenêtre lecteurs : {reader_window_days} j)]"
            )
            estimate = self._opening_estimate(reader_window_days)
            kept = estimate["kept"]
            pct = (100.0 * kept / estimate["total"]) if estimate["total"] else 0.0
            self.stdout.write(
                f"  membres éligibles (may_order) : {estimate['total']} ; "
                f"destinataires estimés : {kept} ({pct:.0f}%) ; "
                f"écartés : {estimate['excluded']}"
            )
            self.stdout.write("  sensibilité de la fenêtre :")
            for window in (90, 180, 365):
                marker = " <- configurée" if window == reader_window_days else ""
                snapshot = self._opening_estimate(window)
                snap_pct = (
                    100.0 * snapshot["kept"] / snapshot["total"]
                    if snapshot["total"] else 0.0
                )
                self.stdout.write(
                    f"    {window:>3} j : {snapshot['kept']:>6} destinataires "
                    f"({snap_pct:.0f}% des {snapshot['total']} éligibles){marker}"
                )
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

        # --- Opening estimate under the reader filter ---
        kept = estimate["kept"]
        pct = (100.0 * kept / estimate["total"]) if estimate["total"] else 0.0
        self.stdout.write("")
        self.stdout.write(
            f"[Estimation envoi ouverture (fenêtre lecteurs : {reader_window_days} j)]"
        )
        self.stdout.write(
            f"  membres éligibles (may_order) : {estimate['total']} ; "
            f"destinataires estimés : {kept} ({pct:.0f}%) ; "
            f"écartés : {estimate['excluded']}"
        )
        self.stdout.write(
            f"  dont lecteurs ({reader_window_days} j) : {estimate['readers']} ; "
            f"connexion récente : {estimate['recent_login_only']} ; "
            f"nouveaux : {estimate['new_members_only']} ; "
            f"tâches à venir : {estimate['boards_only']}"
        )
        self.stdout.write(
            "  (hors membres désabonnés, exclus à l'envoi comme aujourd'hui)"
        )

        # --- Window sensitivity: validate the reader window size ---
        self.stdout.write("  sensibilité de la fenêtre :")
        for window in (90, 180, 365):
            if window == reader_window_days:
                marker = " <- configurée"
            else:
                marker = ""
            snapshot = self._opening_estimate(window)
            self.stdout.write(
                f"    {window:>3} j : {snapshot['kept']:>6} destinataires "
                f"({100.0 * snapshot['kept'] / snapshot['total'] if snapshot['total'] else 0:.0f}% "
                f"des {snapshot['total']} éligibles){marker}"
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

    @staticmethod
    def _opening_estimate(reader_window_days):
        """Estimate how many members would receive an opening email under the
        reader filter (see email_offer._filter_reader_customers): readers
        within the window, or a safeguard door — recent sign-in (60 j), new
        account (90 j), or a task on an upcoming permanence."""
        now = timezone.now()
        reader_since = now - timedelta(days=reader_window_days)
        base = Customer.objects.filter(
            represent_this_buyinggroup=False, may_order=True
        )
        total = base.count()
        readers = set(
            base.filter(
                Exists(
                    EmailLog.objects.filter(
                        customer=OuterRef("pk"),
                        status=EmailDeliveryStatus.OPENED,
                        created_at__gte=reader_since,
                    )
                )
            ).values_list("id", flat=True)
        )
        recent_login = set(
            base.filter(user__last_login__gte=now - timedelta(days=60))
            .values_list("id", flat=True)
        )
        new_members = set(
            base.filter(user__date_joined__gte=now - timedelta(days=90))
            .values_list("id", flat=True)
        )
        boards = set(
            PermanenceBoard.objects.filter(
                customer__isnull=False,
                permanence__permanence_date__gte=now.date(),
                permanence__status__lt=SaleStatus.SEND,
            ).values_list("customer_id", flat=True)
        )
        kept = readers | recent_login | new_members | boards
        return {
            "total": total,
            "readers": len(readers),
            "recent_login_only": len(recent_login - readers),
            "new_members_only": len(new_members - readers - recent_login),
            "boards_only": len(boards - readers - recent_login - new_members),
            "kept": len(kept),
            "excluded": total - len(kept),
        }

    def _member_report(self, member_fragment, reader_window_days):
        """Why a member would (or not) receive the opening mail."""
        now = timezone.now()
        reader_since = now - timedelta(days=reader_window_days)
        customers = Customer.objects.filter(
            user__email__icontains=member_fragment
        ).select_related("user")[:5]
        for customer in customers:
            user = customer.user
            logs = EmailLog.objects.filter(
                customer=customer, status=EmailDeliveryStatus.OPENED
            ).order_by("-created_at")
            recent_open = logs.filter(created_at__gte=reader_since).exists()
            last_open = logs.first().created_at if logs.exists() else None
            boards = PermanenceBoard.objects.filter(
                customer=customer,
                permanence__permanence_date__gte=now.date(),
                permanence__status__lt=SaleStatus.SEND,
            )
            doors = []
            if recent_open:
                doors.append(f"lecteur (dernière ouverture : {last_open:%d-%m-%Y})")
            if user.last_login and user.last_login >= now - timedelta(days=60):
                doors.append(f"connexion récente ({user.last_login:%d-%m-%Y})")
            if user.date_joined >= now - timedelta(days=90):
                doors.append(f"nouveau membre ({user.date_joined:%d-%m-%Y})")
            if boards.exists():
                doors.append(
                    "tâche en cours : "
                    + ", ".join(str(b.permanence) for b in boards[:3])
                )
            decision = "REÇOIT l'ouverture" if doors else "EXCLU de l'ouverture"
            self.stdout.write(
                f"{customer} <{user.email}> : {decision}\n"
                f"  may_order={customer.may_order} "
                f"subscribe_to_email={customer.subscribe_to_email}\n"
                f"  last_login={user.last_login} date_joined={user.date_joined}\n"
                f"  portes : {('; '.join(doors)) or 'aucune'}"
            )
