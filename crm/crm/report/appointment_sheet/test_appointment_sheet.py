import frappe
from frappe.utils import add_days, nowdate

from crm.crm.doctype.appointment.test_appointment import make_appointment
from crm.crm.doctype.appointment_type.test_appointment_type import make_appointment_type
from crm.crm.report.appointment_sheet.appointment_sheet import execute
from crm.tests.utils import CRMTestCase


class TestAppointmentSheet(CRMTestCase):
	def test_user_permissions(self):
		# Appointment Type isn't a column, so frappe's report filter wouldn't apply this restriction
		allowed_type = make_appointment_type().name
		allowed = make_appointment(appointment_type=allowed_type, submit=True)
		other = make_appointment(appointment_type=make_appointment_type().name, submit=True)
		filters = {"from_date": add_days(nowdate(), 2), "to_date": add_days(nowdate(), 2)}

		self.assertEqual(get_appointments(filters), {allowed.name, other.name})

		user = self.make_restricted_user(["Sales User"], "Appointment Type", allowed_type)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(user)
		self.assertEqual(get_appointments(filters), {allowed.name})


def get_appointments(filters):
	columns, data = execute(filters)
	return {d.appointment for d in data}
