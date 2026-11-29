import frappe
from frappe.utils import cint, cstr


@frappe.whitelist()
def bad_direct(name):
	return frappe.db.sql(f"select * from tabItem where name = '{name}'")  # BAD


@frappe.whitelist()
def bad_via_helper(customer):
	cond = get_cond(customer)
	return frappe.db.sql("select * from tabX where 1=1 {0}".format(cond))  # BAD (helper)


def get_cond(customer):
	return " and customer = '{0}'".format(customer)


@frappe.whitelist()
def bad_form_dict():
	q = frappe.form_dict.q
	return frappe.db.sql("select * from tabX where a = '%s'" % q)  # BAD


@frappe.whitelist()
def ok_param(name):
	return frappe.db.sql("select * from tabItem where name = %s", name)


@frappe.whitelist()
def ok_escaped(name):
	return frappe.db.sql("select * from tabItem where name = {0}".format(frappe.db.escape(name)))


@frappe.whitelist()
def ok_cint(limit):
	return frappe.db.sql("select * from tabItem limit {0}".format(cint(limit)))


@frappe.whitelist()
def ok_conditions(company=None, status=None):
	conditions = ""
	if company:
		conditions += " and company = %(company)s"
	if status:
		conditions += " and status = %(status)s"
	return frappe.db.sql(f"select * from tabX where 1=1 {conditions}", {"company": company, "status": status})


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def ok_search(doctype, txt, searchfield, start, page_len, filters):
	return frappe.db.sql(f"select name from tabX where `{searchfield}` like %(txt)s limit {start}, {page_len}", {"txt": txt})


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def bad_search(doctype, txt, searchfield, start, page_len, filters):
	return frappe.db.sql(f"select name from tabX where name like '%{txt}%'")  # BAD


def not_whitelisted(name):
	return frappe.db.sql(f"select * from tabItem where name = '{name}'")


@frappe.whitelist()
def bad_cstr(name):
	return frappe.db.sql("select * from tabX where a = '{0}'".format(cstr(name)))  # BAD


@frappe.whitelist()
def bad_scrub(name):
	return frappe.db.sql("select * from tabX where a = '{0}'".format(frappe.scrub(name)))  # BAD


@frappe.whitelist()
def bad_form_dict_get():
	return frappe.db.sql("select * from tabX where a = '{0}'".format(frappe.form_dict.get("q")))  # BAD


@frappe.whitelist()
def bad_request_args():
	return frappe.db.sql(f"select * from tabX where a = '{frappe.request.args['q']}'")  # BAD


@frappe.whitelist()
def ok_allowlist(sort_key):
	if sort_key not in ["is_primary_address", "is_shipping_address"]:
		return
	return frappe.db.sql(f"select name from tabAddress order by `{sort_key}` desc")


@frappe.whitelist()
def bad_allowlist_other_branch(sort_key):
	if sort_key in ["is_primary_address", "is_shipping_address"]:
		return
	return frappe.db.sql(f"select name from tabAddress order by `{sort_key}` desc")  # BAD
