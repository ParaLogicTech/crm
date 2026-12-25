# Copyright (c) 2015, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt

import json
from datetime import date

import frappe
from frappe import _
from frappe.email.inbox import link_communication_to_document
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.rate_limiter import rate_limit
from frappe.utils import add_days, cint, clean_whitespace, comma_or, cstr, getdate, today, validate_email_address
from frappe.utils.data import cast
from frappe.utils.status_updater import StatusUpdater

from crm.crm.doctype.sales_person.sales_person import get_sales_person_from_user
from crm.crm.utils import _get_contact_details, get_primary_address, get_primary_contact, render_address

subject_field = "title"
sender_field = "contact_email"


class Opportunity(StatusUpdater):
	selling_or_buying = "selling"

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self.force_party_fields = [
			"customer_name", "tax_id", "tax_cnic", "tax_strn", "territory",
			"address_display", "contact_display", "contact_email", "contact_mobile", "contact_phone",
		]

	def get_feed(self):
		return _("From {0}").format(self.get("customer_name") or self.get("party_name"))

	def onload(self):
		self.set_onload("do_not_contact", self.is_do_not_contact())

	def validate(self):
		self.set_missing_values()
		self.validate_contact_no()
		self.validate_follow_up()
		self.set_status()
		self.set_title()

	def after_insert(self):
		self.update_lead_status()

	def after_delete(self):
		self.update_lead_status(status="Interested")

	@classmethod
	def get_allowed_party_types(cls):
		return ["Lead"]

	@classmethod
	def validate_opportunity_from(cls, opportunity_from):
		allowed_party_types = cls.get_allowed_party_types()
		if opportunity_from not in allowed_party_types:
			frappe.throw(_("Opportunity From must be {0}").format(comma_or(allowed_party_types)))

	def set_title(self):
		self.title = self.customer_name
		if self.contact_display and self.contact_display != self.customer_name:
			self.title = "{0} ({1})".format(self.contact_display, self.customer_name)

	def set_status(self, update=False, status=None, update_modified=True):
		previous_status = self.status

		if status:
			self.status = status

		has_active_quotation = self.has_active_quotation()

		if self.is_converted():
			self.status = "Converted"
		elif self.status == "Closed":
			self.status = "Closed"
		elif self.status == "Lost" or (not has_active_quotation and self.has_lost_quotation()):
			self.status = "Lost"
		elif self.get("next_follow_up") and getdate(self.next_follow_up) >= getdate():
			self.status = "To Follow Up"
		elif has_active_quotation:
			self.status = "Quotation"
		elif self.has_communication():
			self.status = "Replied"
		else:
			self.status = "Open"

		self.add_status_comment(previous_status)

		if update:
			self.db_set("status", self.status, update_modified=update_modified)

	def set_sales_person_from_user(self):
		if not self.get("sales_person") and self.is_new():
			self.sales_person = get_sales_person_from_user()

	def set_missing_values(self):
		self.conversion_document = frappe.get_cached_value("Opportunity Type", self.opportunity_type, "conversion_document")
		self.set_sales_person_from_user()
		self.set_customer_details()
		self.set_sales_person_details()

	def set_customer_details(self):
		customer_details = get_customer_details(self.as_dict())
		for k, v in customer_details.items():
			if self.meta.has_field(k) and (not self.get(k) or k in self.force_party_fields):
				self.set(k, v)

	def set_sales_person_details(self):
		self.sales_person_mobile_no = None
		self.sales_person_email = None

		if not self.sales_person:
			return

		sales_person = frappe.get_cached_doc("Sales Person", self.sales_person)
		self.sales_person_mobile_no = sales_person.contact_mobile
		self.sales_person_email = sales_person.contact_email

	def validate_contact_no(self):
		if self.flags.ignore_mandatory:
			return

		contact_no_mandatory = cint(frappe.db.get_single_value("CRM Settings", "opportunity_contact_no_mandatory"))
		if contact_no_mandatory and not (self.contact_phone or self.contact_mobile):
			frappe.throw(_("Contact No is mandatory"))

	def validate_follow_up(self):
		self.next_follow_up = self.get_next_follow_up_date()

		for d in self.get("contact_schedule"):
			if not d.get("contact_date") and not d.get("schedule_date"):
				frappe.throw(_("Row #{0}: Please set Contact or Schedule Date in follow up").format(d.idx))

			if d.is_new() and not d.get("contact_date") and getdate(d.get("schedule_date")) < getdate(today()):
				frappe.throw(_("Row #{0}: Can't schedule a follow up for past dates").format(d.idx))

	def get_next_follow_up_date(self):
		pending_follow_ups = [d for d in self.get("contact_schedule") if d.schedule_date and not d.contact_date]
		pending_follow_ups = sorted(pending_follow_ups, key=lambda d: (getdate(d.schedule_date), d.idx))

		future_follow_ups = [d for d in pending_follow_ups if getdate(d.schedule_date) >= getdate()]

		next_follow_up = None
		if future_follow_ups:
			next_follow_up = future_follow_ups[0]
		elif pending_follow_ups:
			next_follow_up = pending_follow_ups[-1]

		return getdate(next_follow_up.schedule_date) if next_follow_up else None

	def add_next_follow_up(self, schedule_date, to_discuss=None):
		schedule_date = getdate(schedule_date)

		dup = [d for d in self.get("contact_schedule") if getdate(d.get("schedule_date")) == schedule_date]

		if dup:
			dup = dup[0]
			if (dup.to_discuss and to_discuss != dup.to_discuss) or (not dup.to_discuss and not to_discuss):
				frappe.throw(_("Row #{0}: Follow Up already scheduled for {1}").format(dup.idx, frappe.format(dup.schedule_date)))
			else:
				dup.to_discuss = to_discuss
		else:
			self.append("contact_schedule", {
				"schedule_date": schedule_date,
				"to_discuss": to_discuss,
				"sales_person": get_sales_person_from_user(),
			})

	def set_follow_up_contact_date(self, contact_date):
		follow_up = [f for f in self.get("contact_schedule") if not f.contact_date]
		if follow_up:
			follow_up[0].contact_date = getdate(contact_date)
			return follow_up[0]

	@frappe.whitelist()
	def set_is_lost(
		self,
		is_lost: bool,
		lost_reasons_list: list | None = None,
		detailed_reason: str | None = None,
		lost_date: str | date | None = None,
	):
		self.check_permission("write")

		is_lost = cint(is_lost)

		if is_lost and self.is_converted():
			frappe.throw(_("Cannot declare as Lost because Opportunity is already converted"))

		self.set_next_document_is_lost(is_lost, lost_reasons_list, detailed_reason)

		if is_lost:
			self.set_status(update=True, status="Lost")
			self.db_set({
				"order_lost_reason": detailed_reason,
				"lost_date": getdate(lost_date),
			})
			self.lost_reasons = []
			for reason in lost_reasons_list or []:
				self.append("lost_reasons", reason)
		else:
			self.set_status(update=True, status="Open")
			self.db_set({
				"order_lost_reason": None,
				"lost_date": None,
			})
			self.lost_reasons = []

		self.update_lead_status()
		self.update_child_table("lost_reasons")
		self.notify_update()

	def set_next_document_is_lost(self, is_lost, lost_reasons_list=None, detailed_reason=None):
		pass

	def update_lead_status(self, status=None):
		if self.opportunity_from == "Lead" and self.party_name:
			doc = frappe.get_doc("Lead", self.party_name)
			doc.set_status(update=True, status=status)
			doc.notify_update()

	def has_active_quotation(self):
		return False

	def has_lost_quotation(self):
		return False

	def is_converted(self):
		if self.is_new():
			return False

		appointment = frappe.db.get_value("Appointment", {
			"opportunity": self.name,
			"docstatus": (">", 0),
		})

		if appointment:
			return True

		return False

	def has_communication(self):
		if self.is_new():
			return False

		return frappe.db.get_value("Communication", filters={
			"reference_doctype": self.doctype,
			"reference_name": self.name,
			"communication_type": ["!=", "Automated Message"],
		})

	def trigger_recall_lost_opportunity(self):
		if self.is_do_not_contact():
			return

		self.run_method("notify_recall_lost_opportunity")

	def is_do_not_contact(self):
		if not self.opportunity_from or not self.party_name:
			return False

		party = frappe.get_cached_doc(self.opportunity_from, self.party_name)
		return bool(party.get("do_not_contact"))


@frappe.whitelist()
def get_customer_details_for_form(opportunity_from: str, party_name: str):
	frappe.has_permission(opportunity_from, "read", party_name, throw=True)

	return get_customer_details({"opportunity_from": opportunity_from, "party_name": party_name})


def get_customer_details(doc: dict):
	from frappe.model.base_document import get_controller

	doc = frappe._dict(doc)
	out = frappe._dict()

	if not doc.opportunity_from or not doc.party_name:
		frappe.throw(_("Party is mandatory"))

	opportunity_controller = get_controller("Opportunity")
	opportunity_controller.validate_opportunity_from(doc.opportunity_from)

	party = frappe.get_cached_doc(doc.opportunity_from, doc.party_name)

	# Customer Name
	if party.doctype == "Lead":
		out.customer_name = party.company_name or party.lead_name
	else:
		out.customer_name = party.get("customer_name")

	# Tax IDs
	out.tax_id = party.get("tax_id")
	out.tax_cnic = party.get("tax_cnic")
	out.tax_strn = party.get("tax_strn")

	lead = party if party.doctype == "Lead" else None

	# Address
	out.customer_address = doc.customer_address
	if not out.customer_address and party.doctype != "Lead":
		out.customer_address = get_primary_address(party.doctype, party.name)

	out.address_display = render_address(out.customer_address, lead=lead)

	# Contact
	out.contact_person = doc.contact_person
	if not out.contact_person and party.doctype != "Lead":
		out.contact_person = get_primary_contact(party.doctype, party.name)

	out.update(_get_contact_details(out.contact_person, lead=lead))

	out.territory = party.get("territory")
	out.campaign = party.get("campaign")

	if party.get("sales_person"):
		out.sales_person = party.get("sales_person")

	if party.get("source") and party.meta.get_options("source") == "Lead Source":
		out.source = party.get("source")

	return out


@frappe.whitelist()
def make_appointment(source_name: str, target_doc: str | Document | None = None):
	def set_missing_values(source, target):
		default_appointment_type = frappe.get_cached_value("Opportunity Type", source.opportunity_type, "default_appointment_type")
		if default_appointment_type:
			target.appointment_type = default_appointment_type

		target.run_method("set_missing_values")

	mapper = {
		"Opportunity": {
			"doctype": "Appointment",
			"field_map": {
				"name": "opportunity",
				"opportunity_from": "appointment_for",
				"applies_to_vehicle": "applies_to_vehicle",
				"applies_to_serial_no": "applies_to_serial_no",
				"vehicle_last_odometer": "vehicle_last_odometer",
				"campaign": "campaign",
				"sales_person": "sales_person",
			},
		},
	}

	frappe.utils.call_hook_method("update_appointment_from_opportunity_mapper", mapper, "Appointment")

	target_doc = get_mapped_doc("Opportunity", source_name, mapper, target_doc, set_missing_values)

	return target_doc


@frappe.whitelist()
def set_multiple_status(names: str, status: str):
	names = json.loads(names)
	for name in names:
		opp = frappe.get_doc("Opportunity", name)
		opp.status = status
		opp.save()


def auto_mark_opportunity_as_lost():
	if not frappe.db.get_single_value("CRM Settings", "auto_mark_opportunity_as_lost"):
		return

	mark_opportunity_lost_after_days = frappe.db.get_single_value("CRM Settings", "mark_opportunity_lost_after_days")
	if cint(mark_opportunity_lost_after_days) < 1:
		return

	lost_reasons_list = []
	lost_reason = frappe.db.get_single_value("CRM Settings", "opportunity_auto_lost_reason")
	if lost_reason:
		lost_reasons_list.append({"lost_reason": lost_reason})

	opportunities = frappe.db.sql_list("""
		SELECT name
		FROM `tabOpportunity`
		WHERE status IN ('Open', 'Replied', 'Quotation') AND modified < DATE_SUB(CURDATE(), INTERVAL %s DAY)
	""", mark_opportunity_lost_after_days)

	for name in opportunities:
		try:
			doc = frappe.get_doc("Opportunity", name)
			doc.set_is_lost(True, lost_reasons_list=lost_reasons_list)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(
				title="auto_mark_opportunity_as_lost failure",
				reference_doctype="Opportunity",
				reference_name=name,
			)
			frappe.db.commit()


def trigger_recall_lost_opportunities():
	from frappe.email.doctype.notification.notification import has_notification
	if not has_notification(
		"Opportunity",
		notification_key="Recall Lost Opportunity",
		trigger_method="notify_recall_lost_opportunity",
	):
		return

	recall_after_days = cint(frappe.db.get_single_value("CRM Settings", "recall_lost_opportunity_days_after"))
	if recall_after_days <= 0:
		return

	today_date = getdate()
	target_lost_date = add_days(today_date, -recall_after_days)

	lost_opportunities = frappe.get_all("Opportunity", filters={
		"status": "Lost",
		"lost_date": target_lost_date,
	}, pluck="name")

	for name in lost_opportunities:
		try:
			opportunity_doc = frappe.get_doc("Opportunity", name)
			opportunity_doc.trigger_recall_lost_opportunity()
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(
				title="Error triggering Recall Lost Opportunity",
				reference_doctype="Opportunity",
				reference_name=name,
			)
			frappe.db.commit()


@frappe.whitelist()
def schedule_follow_up(name: str, schedule_date: str | date | None, to_discuss: str | None = None):
	if not schedule_date:
		frappe.throw(_("Schedule Date is mandatory"))

	schedule_date = getdate(schedule_date)
	if schedule_date < getdate():
		frappe.throw(_("Can't schedule a follow up for past dates"))

	opp = frappe.get_doc("Opportunity", name)
	opp.add_next_follow_up(schedule_date, to_discuss)
	opp.save()


@frappe.whitelist()
def submit_communication_with_action(
	remarks: str,
	action: str,
	opportunity: str | Document,
	follow_up_date: str | date | None = None,
	lost_reason: str | None = None,
):
	contact_date = getdate()
	remarks = clean_whitespace(remarks)

	if not opportunity:
		frappe.throw(_("Opportunity not provided"))

	if isinstance(opportunity, Document):
		opp = opportunity
	else:
		opp = frappe.get_doc("Opportunity", opportunity)

	if action and opp.status in ["Lost", "Converted"] and action not in ("Submit Remarks Only", "Schedule Follow Up"):
		frappe.throw(_("Opportunity is already {0}").format(opp.status))

	opp.set_follow_up_contact_date(contact_date)

	if action == "Schedule Follow Up":
		follow_up_date = getdate(follow_up_date)
		if follow_up_date < getdate():
			frappe.throw(_("Can't schedule a follow up for past dates"))

		opp.add_next_follow_up(follow_up_date, to_discuss=remarks)

		if opp.status == "Lost":
			opp.set_is_lost(False)

	out = frappe._dict()

	if action == "Mark As Lost":
		lost_reason_list = json.loads(lost_reason or "[]")
		opp.set_is_lost(True, lost_reasons_list=lost_reason_list, detailed_reason=remarks)

	elif action == "Mark As Closed":
		opp.set_status(status="Closed", update=True)

	opp.flags.ignore_mandatory = True
	opp.save()

	out.opportunity = opp.name

	if action == "Create Appointment":
		appointment_doc = make_appointment(opp.name)
		out["appointment_doc"] = appointment_doc

	submit_communication(opp, contact_date, remarks, update_follow_up=False)

	return out


def submit_communication(opportunity: str | Document, contact_date: str | date, remarks: str, update_follow_up: bool = True):
	from frappe.model.document import Document

	if not remarks:
		frappe.throw(_("Remarks are mandatory for Communication"))

	remarks = clean_whitespace(remarks)

	if not opportunity:
		frappe.throw(_("Opportunity not provided"))

	if isinstance(opportunity, Document):
		opp = opportunity
	else:
		opp = frappe.get_doc("Opportunity", opportunity)

	comm = frappe.new_doc("Communication")
	comm.reference_doctype = opp.doctype
	comm.reference_name = opp.name
	comm.reference_owner = opp.owner

	comm.sender = frappe.session.user
	comm.sent_or_received = "Received"
	comm.subject = "Opportunity Communication"
	comm.content = remarks
	comm.communication_type = "Feedback"

	comm.append("timeline_links", {
		"link_doctype": opp.opportunity_from,
		"link_name": opp.party_name,
	})

	comm.insert(ignore_permissions=True)

	if cint(update_follow_up):
		if opp.set_follow_up_contact_date(contact_date):
			opp.save()


@frappe.whitelist()
def get_events(start: str, end: str, filters: str | list | None = None):
	from frappe.desk.calendar import get_event_conditions
	conditions = get_event_conditions("Opportunity", filters)

	data = frappe.db.sql("""
		select
			`tabOpportunity`.name, `tabOpportunity`.customer_name, `tabOpportunity`.status,
			`tabLead Follow Up`.schedule_date
		from
			`tabOpportunity`
		inner join
			`tabLead Follow Up` on `tabOpportunity`.name = `tabLead Follow Up`.parent
		where
			ifnull(`tabLead Follow Up`.schedule_date, '0000-00-00') != '0000-00-00'
			and `tabLead Follow Up`.schedule_date between %(start)s and %(end)s
			and `tabLead Follow Up`.parenttype = 'Opportunity'
			{conditions}
		""".format(conditions=conditions), {
			"start": start,
			"end": end,
		}, as_dict=True, update={"allDay": 1})

	return data


@frappe.whitelist()
def create_opportunity_from_communication(communication: str, ignore_communication_links: bool = False):
	from crm.crm.doctype.lead.lead import make_lead_from_communication
	doc = frappe.get_doc("Communication", communication)
	doc.check_permission("read")

	lead = doc.reference_name if doc.reference_doctype == "Lead" else None
	if not lead:
		lead = make_lead_from_communication(communication, ignore_communication_links=True)

	opportunity_from = "Lead"

	opportunity = frappe.get_doc({
		"doctype": "Opportunity",
		"opportunity_from": opportunity_from,
		"party_name": lead,
	}).insert()

	link_communication_to_document(doc, "Opportunity", opportunity.name, ignore_communication_links)

	return opportunity.name


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=100, seconds=60 * 60)
def make_opportunity_from_lead_form(
	sender: str | None,
	message: str | None = "",
	subject: str | None = "Website Query",
	full_name: str | None = "",
	organization: str | None = "",
	designation: str | None = "",
	mobile_no: str | None = "",
	phone_no: str | None = "",
	country: str | None = "",
	opportunity_args: str | dict | None = None,
):
	# Forward Email Message
	from frappe.www.contact import get_contact_message_context, get_contact_message_html, process_contact_message

	if not sender:
		frappe.throw(_("Please enter your email address"))

	sender = validate_email_address(sender, throw=True)
	subject = subject or "Website Query"

	if opportunity_args and isinstance(opportunity_args, str):
		opportunity_args = json.loads(opportunity_args)
	opportunity_args = opportunity_args or {}

	forward_message_args = {
		"full_name": full_name,
		"organization": organization,
		"designation": designation,
		"mobile_no": mobile_no,
		"phone_no": phone_no,
		"country": country,
	}

	for key, value in opportunity_args.items():
		if not forward_message_args.get(key):
			forward_message_args[key] = value

	process_contact_message(sender=sender, subject=subject, message=message, args=forward_message_args,
		create_communication=False)

	default_lead_source = frappe.db.get_single_value("Contact Us Settings", "default_lead_source")

	# Create/Update Lead
	lead = frappe.db.get_value("Lead", {"email_id": sender})
	if not lead:
		new_lead = frappe.new_doc("Lead")
		new_lead.update({
			"email_id": sender,
			"lead_name": full_name or sender.split("@")[0].title(),
			"company_name": organization,
			"designation": designation,
			"phone": phone_no,
			"mobile_no": mobile_no,
			"source": default_lead_source,
		})

		if country:
			new_lead.country = country

		new_lead.flags.ignore_mandatory = True
		new_lead.insert(ignore_permissions=True)
		lead = new_lead.name
	else:
		# Anyone can submit the form with an existing lead's email, so only fill in details the lead doesn't have.
		# The submitted details are still kept in the forwarded email and the Communication.
		old_lead = frappe.get_doc("Lead", lead)
		old_lead_changed = False
		submitted_details = {
			"lead_name": full_name,
			"company_name": organization,
			"phone": phone_no,
			"designation": designation,
		}
		for fieldname, value in submitted_details.items():
			if value and not old_lead.get(fieldname):
				old_lead.set(fieldname, value)
				old_lead_changed = True

		if mobile_no and mobile_no not in (old_lead.mobile_no, old_lead.mobile_no_2):
			if not old_lead.mobile_no:
				old_lead.mobile_no = mobile_no
				old_lead_changed = True
			elif not old_lead.mobile_no_2:
				old_lead.mobile_no_2 = mobile_no
				old_lead_changed = True

		if old_lead_changed:
			old_lead.flags.ignore_mandatory = True
			old_lead.save(ignore_permissions=True)

	# Create Opportunity
	opportunity = frappe.new_doc("Opportunity")

	# Guests can send any key, so only set the fields that apps list in the allowed_lead_form_opportunity_fields hook
	allowed_fields = frappe.get_hooks("allowed_lead_form_opportunity_fields")
	for fieldname, value in opportunity_args.items():
		df = opportunity.meta.get_field(fieldname)
		if fieldname not in allowed_fields or not df:
			continue

		value = get_lead_form_opportunity_value(df, value)
		if value is not None:
			opportunity.set(fieldname, value)

	opportunity.update({
		"opportunity_from": "Lead",
		"party_name": lead,
		"status": "Open",
		"title": subject,
		"details": message,
		"contact_email": sender,
	})

	opportunity_type = get_opportunity_type_from_query_option(subject)
	if opportunity_type:
		opportunity.opportunity_type = opportunity_type

	opportunity.flags.ignore_mandatory = True
	opportunity.insert(ignore_permissions=True)

	# Create Communication
	comm = frappe.get_doc({
		"doctype": "Communication",
		"subject": subject,
		"content": get_contact_message_html(get_contact_message_context(sender, subject, message, forward_message_args)),
		"sender": sender,
		"sender_full_name": full_name,
		"phone_no": mobile_no or phone_no,
		"sent_or_received": "Received",
		"reference_doctype": "Opportunity",
		"reference_name": opportunity.name,
		"timeline_links": [
			{"link_doctype": opportunity.opportunity_from, "link_name": opportunity.party_name},
		],
	})
	comm.insert(ignore_permissions=True)

	return "okay"


def get_lead_form_opportunity_value(df, value):
	# Values come from guests: return None for one that can't be set, rather than failing the whole submission
	if value in (None, "") or isinstance(value, dict | list):
		return None

	try:
		value = cast(df.fieldtype, value)
	except frappe.ValidationError:
		# getdate reports an invalid date with an error message for the visitor
		frappe.clear_last_message()
		return None
	except Exception:
		return None

	if df.fieldtype == "Link" and (not value or not frappe.db.exists(df.options, value)):
		return None

	if df.fieldtype == "Select" and value not in (df.options or "").split("\n"):
		return None

	return value


def get_opportunity_type_from_query_option(option):
	option = cstr(option)
	if not option:
		return None

	contact_us_settings = frappe.get_cached_doc("Contact Us Settings", None)
	row = [d for d in contact_us_settings.query_options if d.option == option]

	if not row:
		return None

	return row[0].opportunity_type
