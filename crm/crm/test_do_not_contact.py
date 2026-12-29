import frappe
from frappe.utils.blocked_recipients import get_blocked_recipients

from crm.crm.doctype.lead.test_lead import make_lead
from crm.crm.doctype.opportunity.test_opportunity import make_opportunity
from crm.tests.utils import CRMTestCase

NUMBER = "03001117001"
EMAIL = "do.not.contact@example.com"


class TestDoNotContact(CRMTestCase):
	def test_lead_messages(self):
		lead = make_lead(mobile_no=NUMBER, email_id=EMAIL)
		opportunity = make_opportunity(party_name=lead.name)
		others = ["03001117002", "other@example.com"]

		self.assertFalse(get_blocked_recipients([NUMBER], "SMS", "Lead", lead.name))

		lead.reload()
		lead.do_not_contact = 1
		lead.save()

		for reference in (("Lead", lead.name), ("Opportunity", opportunity.name)):
			self.assertEqual(get_blocked_recipients([NUMBER, others[0]], "SMS", *reference), [NUMBER])
			self.assertEqual(
				get_blocked_recipients([f"Lead <{EMAIL.upper()}>", others[1]], "Email", *reference),
				[f"Lead <{EMAIL.upper()}>"],
			)

		self.assertEqual(
			get_blocked_recipients([NUMBER], "SMS", party_doctype="Lead", party=lead.name), [NUMBER],
		)

	def test_document_contact(self):
		lead = make_lead(do_not_contact=1)
		opportunity = make_opportunity(party_name=lead.name)
		opportunity.db_set("contact_mobile", NUMBER)

		self.assertEqual(get_blocked_recipients([NUMBER], "SMS", "Opportunity", opportunity.name), [NUMBER])

		# the party's deletion doesn't stop the form from loading
		frappe.db.delete("Lead", {"name": lead.name})
		frappe.clear_document_cache("Lead", lead.name)
		self.assertFalse(opportunity.is_do_not_contact())

	def test_shared_number(self):
		make_lead(mobile_no=NUMBER, email_id=EMAIL, do_not_contact=1)
		other_lead = make_lead(mobile_no=NUMBER)

		# about someone else with the same number
		self.assertFalse(get_blocked_recipients([NUMBER], "SMS", "Lead", other_lead.name))

		# not about anyone
		self.assertEqual(get_blocked_recipients([NUMBER], "SMS"), [NUMBER])
		self.assertEqual(get_blocked_recipients([NUMBER], "SMS", "SMS Center", "SMS Center"), [NUMBER])
		self.assertEqual(get_blocked_recipients([EMAIL], "Email", "Newsletter", "Test"), [EMAIL])

		# system emails
		self.assertFalse(get_blocked_recipients([EMAIL], "Email"))
		self.assertFalse(get_blocked_recipients([EMAIL], "Email", "User", "Administrator"))

	def test_contact_of_lead(self):
		lead = make_lead(do_not_contact=1)
		contact = frappe.get_doc({
			"doctype": "Contact",
			"first_name": "_Test Do Not Contact",
			"phone_nos": [{"phone": NUMBER, "is_primary_mobile_no": 1}],
			"email_ids": [{"email_id": EMAIL, "is_primary": 1}],
			"links": [{"link_doctype": "Lead", "link_name": lead.name}],
		}).insert()

		self.assertEqual(get_blocked_recipients([NUMBER], "SMS", "Lead", lead.name), [NUMBER])
		self.assertEqual(get_blocked_recipients([EMAIL], "Email", "Contact", contact.name), [EMAIL])
		self.assertEqual(get_blocked_recipients([NUMBER], "WhatsApp"), [NUMBER])
