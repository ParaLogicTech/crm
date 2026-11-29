import frappe


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return [], get_data(filters)


def get_data(filters):
	frappe.db.sql("select * from tabX where party = %(party)s", filters)
	return frappe.db.sql(f"select * from tabX where party = '{filters.party}'")  # BAD
