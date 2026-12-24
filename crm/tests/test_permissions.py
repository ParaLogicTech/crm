import frappe

from crm.crm.doctype.appointment.appointment import (
	get_appointment_timeslots,
	get_appointment_timeslots_for_daterange,
	get_customer_details_for_form,
)
from crm.crm.doctype.opportunity.opportunity import make_opportunity_from_lead_form
from crm.crm.utils import get_contact_details, has_app_permission
from crm.tests.utils import CRMTestCase, get_user_without_roles


class TestPermissions(CRMTestCase):
	def test_methods_are_for_desk_users(self):
		# hooks.py sets desk_only_whitelist: website users can't call crm's whitelisted methods
		self.addCleanup(frappe.set_user, "Administrator")
		website_user = get_user_without_roles()
		self.assertEqual(frappe.db.get_value("User", website_user, "user_type"), "Website User")
		frappe.is_whitelisted(get_contact_details)

		frappe.set_user(website_user)
		self.assertRaises(frappe.PermissionError, frappe.is_whitelisted, get_contact_details)
		self.assertRaises(frappe.PermissionError, frappe.is_whitelisted, get_customer_details_for_form)
		# allow_website: website apps book appointments, and these check permissions themselves
		frappe.is_whitelisted(get_appointment_timeslots)
		frappe.is_whitelisted(get_appointment_timeslots_for_daterange)

		frappe.set_user("Guest")
		frappe.is_whitelisted(make_opportunity_from_lead_form)

	def test_home_screen_icon(self):
		self.addCleanup(frappe.set_user, "Administrator")
		self.assertTrue(has_app_permission())

		frappe.set_user(get_user_without_roles())
		self.assertFalse(has_app_permission())
