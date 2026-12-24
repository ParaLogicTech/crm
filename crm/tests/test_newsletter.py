from html import unescape
from unittest.mock import patch
from urllib.parse import urlsplit

import frappe
from frappe.utils import set_request
from frappe.utils.verified_command import get_signed_params

from crm.crm.newsletter import confirm_subscription, get_default_email_group, get_member, subscribe
from crm.tests.utils import CRMTestCase

EMAIL = "newsletter.subscriber@example.com"
GROUP = "_Test Newsletter Group"


class TestNewsletterSignup(CRMTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Guest")
		self.addCleanup(frappe.set_user, "Administrator")

		sendmail = patch("frappe.sendmail")
		self.sendmail = sendmail.start()
		self.addCleanup(sendmail.stop)

	def make_group(self, **values):
		return frappe.get_doc({"doctype": "Email Group", "title": GROUP, **values}).insert(ignore_permissions=True)

	def make_member(self, unsubscribed=0):
		frappe.get_doc({
			"doctype": "Email Group Member",
			"email": EMAIL,
			"email_group": GROUP,
			"unsubscribed": unsubscribed,
		}).insert(ignore_permissions=True)

	def open_confirmation_link(self, query_string):
		self.addCleanup(setattr, frappe.local, "request", getattr(frappe.local, "request", None))
		self.addCleanup(frappe.local.flags.pop, "commit", None)
		self.addCleanup(frappe.local.response.clear)
		set_request(method="GET", path="/", query_string=query_string)
		confirm_subscription(EMAIL, GROUP)

	def get_link_in_email(self):
		content = self.sendmail.call_args.kwargs["content"]
		return unescape(content.split('href="')[1].split('"')[0])

	def test_subscribe(self):
		self.assertEqual(subscribe(EMAIL), "subscribed")
		self.assertEqual(get_member(EMAIL, get_default_email_group()).unsubscribed, 0)
		self.sendmail.assert_not_called()

		# signing up twice doesn't fail
		self.assertEqual(subscribe(EMAIL), "subscribed")

	def test_invalid_addresses(self):
		self.assertRaises(frappe.InvalidEmailAddressError, subscribe, "not an address")
		self.assertRaises(frappe.ValidationError, subscribe, f"{EMAIL}, other@example.com")

	def test_unknown_group(self):
		self.assertRaisesRegex(frappe.ValidationError, "Email Group not found", subscribe, EMAIL, GROUP)
		self.assertFalse(frappe.db.exists("Email Group", GROUP))

		# a confirmation link for a group deleted since
		params = get_signed_params({"email": EMAIL, "email_group": GROUP})
		self.assertRaisesRegex(
			frappe.ValidationError, "Email Group not found", self.open_confirmation_link, params,
		)
		self.assertFalse(frappe.db.exists("Email Group", GROUP))

	def test_default_group_is_created(self):
		default_group = get_default_email_group()
		frappe.delete_doc("Email Group", default_group, ignore_permissions=True, ignore_missing=True)

		self.assertEqual(subscribe(EMAIL, default_group), "subscribed")
		self.assertTrue(frappe.db.exists("Email Group", default_group))

	def test_email_verification(self):
		self.make_group(require_email_verification=1)

		self.assertEqual(subscribe(EMAIL, GROUP), "confirmation")
		self.assertIsNone(get_member(EMAIL, GROUP))

		link = urlsplit(self.get_link_in_email())
		self.assertTrue(link.path.endswith("crm.crm.newsletter.confirm_subscription"))
		self.open_confirmation_link(link.query)
		self.assertEqual(get_member(EMAIL, GROUP).unsubscribed, 0)

	def test_subscribe_again_after_unsubscribing(self):
		# confirmed by email even if the group doesn't ask for it
		self.make_group()
		self.make_member(unsubscribed=1)

		self.assertEqual(subscribe(EMAIL, GROUP), "confirmation")
		self.assertEqual(get_member(EMAIL, GROUP).unsubscribed, 1)

		self.open_confirmation_link(urlsplit(self.get_link_in_email()).query)
		self.assertEqual(get_member(EMAIL, GROUP).unsubscribed, 0)

	def test_confirmation_needs_a_valid_signature(self):
		self.make_group()
		params = get_signed_params({"email": "someone.else@example.com", "email_group": GROUP})
		self.open_confirmation_link(params.replace("someone.else", "newsletter.subscriber"))
		self.assertIsNone(get_member(EMAIL, GROUP))

	def test_welcome_url(self):
		self.make_group(welcome_url="https://example.com/welcome")
		self.open_confirmation_link(get_signed_params({"email": EMAIL, "email_group": GROUP}))
		self.assertEqual(frappe.local.response["type"], "redirect")
		self.assertEqual(frappe.local.response["location"], "https://example.com/welcome")

	def test_old_method_paths(self):
		# websites and confirmation links sent before v16 use frappe's old paths
		for method in ("subscribe", "confirm_subscription"):
			self.assertEqual(
				frappe.override_whitelisted_method(f"frappe.email.doctype.newsletter.newsletter.{method}"),
				f"crm.crm.newsletter.{method}",
			)
