import frappe
from frappe.utils import nowdate

from crm.crm.doctype.opportunity.test_opportunity import make_opportunity
from crm.crm.report.minutes_to_first_response_for_opportunity.minutes_to_first_response_for_opportunity import (
	execute,
)
from crm.tests.utils import CRMTestCase


class TestMinutesToFirstResponseForOpportunity(CRMTestCase):
	def test_user_permissions(self):
		allowed_type = make_opportunity_type()
		make_opportunity(opportunity_type=allowed_type).db_set("mins_to_first_response", 10)
		make_opportunity(opportunity_type=make_opportunity_type()).db_set("mins_to_first_response", 30)
		filters = frappe._dict({"from_date": nowdate(), "to_date": nowdate()})

		# Other tests' opportunities may be on today as well, so compare with them included
		average_of_all = get_average(filters)
		self.assertNotEqual(average_of_all, 10)

		user = self.make_restricted_user(["Sales User"], "Opportunity Type", allowed_type)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(user)
		self.assertEqual(get_average(filters), 10)


def get_average(filters):
	columns, data = execute(filters)
	return data[0][1]


def make_opportunity_type():
	return frappe.get_doc({
		"doctype": "Opportunity Type",
		"name": "_Test Opportunity Type " + frappe.generate_hash(length=8),
	}).insert().name
