import frappe
from frappe.contacts.doctype.address.address import get_default_address
from frappe.contacts.doctype.contact.contact import get_default_contact
from frappe.utils import cint, cstr


def get_primary_contact(doctype: str, name: str | None):
	primary_contact = frappe.utils.call_hook_method("get_primary_contact", doctype, name)
	return primary_contact or get_default_contact(doctype, name)


@frappe.whitelist()
def get_primary_address(doctype: str, name: str | None, shipping_address: bool = False):
	shipping_address = cint(shipping_address)
	if shipping_address:
		return get_shipping_address(doctype, name)

	primary_address = frappe.utils.call_hook_method("get_primary_address", doctype, name)
	return primary_address or get_default_address(doctype, name)


def get_shipping_address(doctype: str, name: str | None):
	shipping_address = frappe.utils.call_hook_method("get_shipping_address", doctype, name)

	if not shipping_address:
		shipping_address = get_default_address(doctype, name, sort_key="is_shipping_address", primary_only=True)

	if not shipping_address:
		shipping_address = get_primary_address(doctype, name, shipping_address=False)

	return shipping_address or None


@frappe.whitelist()
def get_address_display(address: str | None = None, lead: str | None = None):
	return render_address(address, lead=lead, check_permissions=True)


def render_address(address=None, lead=None, check_permissions=False):
	from frappe.contacts.doctype.address.address import render_address

	from crm.crm.doctype.lead.lead import get_lead_address_details

	out = None

	if address:
		out = render_address(address, check_permissions=check_permissions)
	elif lead:
		lead_address_details = get_lead_address_details(lead, check_permissions=check_permissions)
		out = render_address(lead_address_details)

	return out


@frappe.whitelist()
def get_contact_details(
	contact: str | None = None,
	lead: str | None = None,
	get_contact_no_list: bool = False,
	link_doctype: str | None = None,
	link_name: str | None = None,
):
	return _get_contact_details(
		contact,
		lead=lead,
		get_contact_no_list=get_contact_no_list,
		link_doctype=link_doctype,
		link_name=link_name,
		check_permissions=True,
	)


def _get_contact_details(
	contact=None,
	lead=None,
	get_contact_no_list=False,
	link_doctype=None,
	link_name=None,
	check_permissions=False,
):
	from frappe.contacts.doctype.contact.contact import _get_contact_details

	from crm.crm.doctype.lead.lead import _get_lead_contact_details

	if contact:
		out = _get_contact_details(
			contact,
			get_contact_no_list=get_contact_no_list,
			link_doctype=link_doctype,
			link_name=link_name,
			check_permissions=check_permissions,
		)
	elif lead:
		out = _get_lead_contact_details(lead, check_permissions=check_permissions)
	else:
		out = _get_contact_details(None, check_permissions=check_permissions)

	return out


@frappe.whitelist()
def get_last_interaction(contact: str | None = None, lead: str | None = None):

	if not contact and not lead:
		return

	last_communication = None
	last_issue = None
	if contact:
		query_condition = ""
		values = []
		contact = frappe.get_doc("Contact", contact)
		contact.check_permission("read")
		for link in contact.links:
			if link.link_doctype == "Customer":
				last_issue = get_last_issue_from_customer(link.link_name)
			query_condition += "(`reference_doctype`=%s AND `reference_name`=%s) OR"
			values += [link.link_doctype, link.link_name]

		if query_condition:
			# remove extra appended 'OR'
			query_condition = query_condition[:-2]
			last_communication = frappe.db.sql("""
				SELECT `name`, `content`
				FROM `tabCommunication`
				WHERE `sent_or_received`='Received'
				AND ({})
				ORDER BY `creation` DESC
				LIMIT 1
			""".format(query_condition), values, as_dict=1)  # nosec

	if lead:
		frappe.has_permission("Lead", "read", lead, throw=True)
		last_communication = frappe.get_all("Communication", filters={
			"reference_doctype": "Lead",
			"reference_name": lead,
			"sent_or_received": "Received",
		}, fields=["name", "content"], order_by="`creation` DESC", limit=1)

	last_communication = last_communication[0] if last_communication else None

	return {
		"last_communication": last_communication,
		"last_issue": last_issue,
	}


def check_customer_details_permission(args, party):
	# get_customer_details also renders the contacts and address named in the request
	if party:
		party.check_permission("read")

	for fieldname, doctype in (
		("customer_address", "Address"),
		("contact_person", "Contact"),
		("secondary_contact_person", "Contact"),
	):
		if args.get(fieldname):
			frappe.has_permission(doctype, "read", args.get(fieldname), throw=True)


def get_last_issue_from_customer(customer_name):
	issues = frappe.get_all("Issue", {
		"customer": customer_name,
	}, ["name", "subject", "customer"], order_by="`creation` DESC", limit=1)

	return issues[0] if issues else None


def get_scheduled_employees_for_popup(communication_medium):
	if not communication_medium:
		return []

	now_time = frappe.utils.nowtime()
	weekday = frappe.utils.get_weekday()

	available_employee_groups = frappe.get_all("Communication Medium Timeslot", filters={
		"day_of_week": weekday,
		"parent": communication_medium,
		"from_time": ["<=", now_time],
		"to_time": [">=", now_time],
	}, fields=["employee_group"])

	available_employee_groups = tuple([emp.employee_group for emp in available_employee_groups])

	employees = frappe.get_all("Employee Group Table", filters={
		"parent": ["in", available_employee_groups],
	}, fields=["user_id"])

	employee_emails = set([employee.user_id for employee in employees])

	return employee_emails


def strip_number(number):
	if not number:
		return
	# strip 0 from the start of the number for proper number comparisions
	# eg. 07888383332 should match with 7888383332
	number = number.lstrip("0")
	return number


def get_phone_number_formats(number):
	"""Local and international forms of a phone number (for the site's country), to search stored numbers
	with. Stored numbers are expected without spaces and dashes."""
	from frappe.regional.regional import get_all_mobile_formats

	number = cstr(number).replace(" ", "").replace("-", "")
	formats = get_all_mobile_formats(number)

	# Temporary until Pakistani mobile nos are stored without dashes:
	# they're saved as 03##-#######, so search that form too
	if frappe.db.get_default("country") == "Pakistan":
		from frappe.regional.pakistan import mobile_regex

		dashed_formats = [f"{d[:4]}-{d[4:]}" for d in formats]
		formats += [d for d in dashed_formats if mobile_regex.match(d)]

	return formats
