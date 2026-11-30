"""Specification 021-A2 continuity references (D-122, GP-03): the Calendly invitee URI forms.

The embed's message and the webhook document two forms of one invitee URI (fact sheet section
1); both reduce to the same reference, and nothing else is accepted. Synthetic values only.
"""

import pytest

from app.services.continuity import calendly_reference

EVENT, INVITEE = "AAAABBBBCCCCDDDD", "EEEEFFFF00001111"


def test_both_documented_forms_reduce_to_one_reference():
    embed = f"https://api.calendly.com/api/v2/scheduled_events/{EVENT}/invitees/{INVITEE}"
    webhook = f"https://api.calendly.com/scheduled_events/{EVENT}/invitees/{INVITEE}"
    assert calendly_reference(embed) == calendly_reference(webhook)
    assert calendly_reference(webhook) == f"calendly:v1:{EVENT}:{INVITEE}"


@pytest.mark.parametrize(
    "value",
    [
        None,
        123,
        "",
        f"http://api.calendly.com/scheduled_events/{EVENT}/invitees/{INVITEE}",
        f"https://calendly.com/scheduled_events/{EVENT}/invitees/{INVITEE}",
        f"https://api.calendly.com.example.test/scheduled_events/{EVENT}/invitees/{INVITEE}",
        f"https://api.calendly.com/scheduled_events/{EVENT}/extra/invitees/{INVITEE}",
        f"https://api.calendly.com/api/v1/scheduled_events/{EVENT}/invitees/{INVITEE}",
        f"https://api.calendly.com/scheduled_events/{EVENT}/invitees/{INVITEE}/",
        f"https://api.calendly.com/scheduled_events/{EVENT}/invitees/{INVITEE}?x=1",
        f"https://api.calendly.com/scheduled_events/{EVENT}/invitees/{INVITEE}#x",
        f"https://api.calendly.com/scheduled_events/{EVENT}/invitees/{INVITEE}\n",
        f"https://api.calendly.com/scheduled_events/{'A' * 65}/invitees/{INVITEE}",
        f"https://api.calendly.com/scheduled_events/{EVENT}/invitees/" + "B" * 300,
        "https://calendly.com/someone/30min",
    ],
)
def test_anything_else_is_not_a_reference(value):
    assert calendly_reference(value) is None
