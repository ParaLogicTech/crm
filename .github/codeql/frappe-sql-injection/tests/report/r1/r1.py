import frappe


def execute(filters=None):
	return [], get_data(filters)


def get_data(filters):
	conditions = get_conditions(filters)
	return frappe.db.sql(f"select * from tabX where 1=1 {conditions}", filters)


def get_conditions(filters):
	conditions = ""
	if filters.get("company"):
		conditions += " and company = %(company)s"
	if filters.get("party"):
		conditions += " and party = '{0}'".format(filters.get("party"))  # BAD
	return conditions
