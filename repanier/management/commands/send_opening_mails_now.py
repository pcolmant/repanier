from django.core.management.base import BaseCommand

from repanier.management.commands.send_opening_mail_batch import (
    send_due_opening_mails,
)


class Command(BaseCommand):
    help = (
        "Send ALL pending opening mails immediately, ignoring the 8h/17h slot "
        "(development/testing helper; never use on a production schedule). "
        "Same guards as send_opening_mail_batch: a permanence closed before "
        "its slot gets no mail, an already-sent mail (EmailLog OPENING) is "
        "never sent twice, and the slot is cleared only after a successful "
        "send."
    )

    def handle(self, *args, **options):
        sent, groups, already_sent, skipped_closed = send_due_opening_mails(
            force=True
        )
        self.stdout.write(
            "Opening mails sent now: %d permanence(s) in %d merged mail "
            "group(s), already sent (dedup): %d, skipped (closed before "
            "slot): %d" % (sent, groups, already_sent, skipped_closed)
        )
