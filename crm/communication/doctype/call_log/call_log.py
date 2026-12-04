# Copyright (c) 2019, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from crm.crm.doctype.lead.lead import get_lead_with_phone_number
from crm.crm.utils import get_phone_number_formats, get_scheduled_employees_for_popup, strip_number


class CallLog(Document):
	def before_insert(self):
		self.contact = get_contact_with_phone_number(self.get("from"))
		self.lead = get_lead_with_phone_number(self.get("from"))

	def after_insert(self):
		self.trigger_call_popup()

	def on_update(self):
		doc_before_save = self.get_doc_before_save()
		if not doc_before_save:
			return
		if doc_before_save.status in ["Ringing"] and self.status in ["Missed", "Completed"]:
			for email in self.get_call_popup_users():
				frappe.publish_realtime("call_{id}_disconnected".format(id=self.id), self, user=email)
		elif doc_before_save.to != self.to:
			self.trigger_call_popup()

	def trigger_call_popup(self):
		for email in self.get_call_popup_users():
			frappe.publish_realtime("show_call_popup", self, user=email)

	def get_call_popup_users(self):
		# Popup recipients are Employees, which come from ERPNext. Without it there is no one to notify.
		if not has_employee_doctypes():
			return []

		scheduled_employees = get_scheduled_employees_for_popup(self.medium)
		employee_emails = get_employees_with_number(self.to)

		# check if employees with matched number are scheduled to receive popup
		emails = set(scheduled_employees).intersection(employee_emails)

		# # if no employee found with matching phone number then show popup to scheduled employees
		# emails = emails or scheduled_employees if employee_emails

		return emails


@frappe.whitelist()
def add_call_summary(call_log: str, summary: str):
	doc = frappe.get_doc("Call Log", call_log)
	doc.check_permission("read")
	doc.add_comment("Comment", frappe.bold(_("Call Summary")) + "<br><br>" + summary)


def get_contact_with_phone_number(number):
	phone_numbers = get_phone_number_formats(number)
	if not phone_numbers:
		return None

	contacts = frappe.get_all("Contact Phone", filters={
		"parenttype": "Contact",
		"phone": ["in", phone_numbers],
	}, pluck="parent", limit=1)

	return contacts[0] if contacts else None


def has_employee_doctypes():
	return frappe.db.table_exists("Employee") and frappe.db.table_exists("Employee Group Table")


def get_employees_with_number(number):
	number = strip_number(number)
	if not number:
		return []

	employee_emails = frappe.cache.hget("employees_with_number", number)
	if employee_emails:
		return employee_emails

	employees = frappe.get_all("Employee", filters={
		"cell_number": ["like", "%{}%".format(number)],
		"user_id": ["!=", ""],
	}, fields=["user_id"])

	employee_emails = [employee.user_id for employee in employees]
	frappe.cache.hset("employees_with_number", number, employee_emails)

	return employee_emails


def set_caller_information(doc, state):
	"""Called from hooks on creation of Lead or Contact"""
	if doc.doctype not in ["Lead", "Contact"]:
		return

	numbers = [doc.get("phone"), doc.get("mobile_no")]
	# contact for Contact and lead for Lead
	fieldname = doc.doctype.lower()

	# contact_name or lead_name
	display_name_field = "{}_name".format(fieldname)

	# Contact now has all the nos saved in child table
	if doc.doctype == "Contact":
		numbers = [d.phone for d in doc.phone_nos]

	for number in numbers:
		phone_numbers = get_phone_number_formats(number)
		if not phone_numbers:
			continue

		# only calls not yet linked to a lead / contact
		logs = frappe.get_all("Call Log", filters={
			"from": ["in", phone_numbers],
			fieldname: "",
		}, pluck="name")

		for log in logs:
			frappe.db.set_value("Call Log", log, {
				fieldname: doc.name,
				display_name_field: doc.get_title(),
			}, update_modified=False)
