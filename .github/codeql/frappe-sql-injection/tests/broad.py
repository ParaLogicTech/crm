import frappe


@frappe.whitelist()
def stored_value(customer):
	territory = frappe.db.get_value("Customer", customer, "territory")
	return frappe.db.sql(f"select * from tabX where territory = '{territory}'")  # BROAD (stored value)


@frappe.whitelist()
def unlisted_frappe_function(name):
	return frappe.db.sql(f"select * from tabX where a = '{frappe.utils.unlisted_helper(name)}'")  # BROAD


def stored_doc_field(name):
	doc = frappe.get_doc("Customer", name)
	return frappe.db.sql(f"select * from tabX where a = '{doc.customer_name}'")  # BROAD (stored value)


def stored_number():
	limit = frappe.db.get_single_value("System Settings", "page_length")
	return frappe.db.sql("select * from tabX limit {0}".format(frappe.utils.cint(limit)))


@frappe.whitelist()
def ok_event_conditions(filters):
	from frappe.desk.calendar import get_event_conditions

	conditions = get_event_conditions("Appointment", filters)
	return frappe.db.sql(f"select name from tabAppointment where docstatus < 2 {conditions}")
