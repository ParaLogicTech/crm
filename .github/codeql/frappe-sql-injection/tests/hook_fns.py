import frappe


def validate_customer(doc, method=None):
	frappe.db.sql(f"select * from tabX where a = '{doc.customer_name}'")  # BAD
	frappe.db.sql(f"select * from `tab{doc.doctype}` where name = %s", doc.name)
	frappe.db.sql("select * from tabX where a = %s", doc.customer_name)
	set_party(doc)


def update_customer(doc, method=None):
	for d in doc.get("accounts"):
		frappe.db.sql(f"select * from tabAccount where name = '{d.account}'")  # BAD


def set_party(doc):
	frappe.db.sql(f"select * from tabParty where name = '{doc.party}'")  # BAD (document passed on)


def not_a_hook(doc, method=None):
	frappe.db.sql(f"select * from tabX where a = '{doc.customer_name}'")
