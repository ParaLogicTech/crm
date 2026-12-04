import frappe

from crm.crm.doctype.lead.test_lead import make_lead
from crm.crm.doctype.opportunity.test_opportunity import make_opportunity
from crm.crm.report.prospects_engaged_but_not_converted.prospects_engaged_but_not_converted import execute
from crm.tests.utils import CRMTestCase


class TestProspectsEngagedButNotConverted(CRMTestCase):
	def test_user_permissions(self):
		allowed_type = make_opportunity_type()
		lead = make_lead()
		allowed = make_opportunity(party_name=lead.name, opportunity_type=allowed_type)
		other = make_opportunity(party_name=lead.name, opportunity_type=make_opportunity_type())
		for opportunity in (allowed, other):
			make_received_communication(opportunity.name, f"Message on {opportunity.name}")

		filters = frappe._dict({"lead": lead.name, "no_of_interaction": 10})
		self.assertEqual(get_reference_names(filters), {allowed.name, other.name})

		# The Lead itself isn't restricted, but messages on opportunities the user can't read aren't shown
		user = self.make_restricted_user(["Sales User"], "Opportunity Type", allowed_type)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(user)
		self.assertEqual(get_reference_names(filters), {allowed.name})


def get_reference_names(filters):
	columns, data = execute(filters)
	return {row[4] for row in data}


def make_opportunity_type():
	return frappe.get_doc({
		"doctype": "Opportunity Type",
		"name": "_Test Opportunity Type " + frappe.generate_hash(length=8),
	}).insert().name


def make_received_communication(opportunity, content):
	frappe.get_doc({
		"doctype": "Communication",
		"communication_type": "Communication",
		"sent_or_received": "Received",
		"reference_doctype": "Opportunity",
		"reference_name": opportunity,
		"subject": "Enquiry",
		"content": content,
	}).insert(ignore_permissions=True)
