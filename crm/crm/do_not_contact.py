# Copyright (c) 2026, ParaLogic and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import cint
from frappe.utils.blocked_recipients import match_recipients

# Sent to many people, so not about one party
bulk_doctypes = ("SMS Center", "Newsletter", "Email Campaign")

party_fields = ("customer", "lead", "party_name", "party")

# Contact fields of a document start with these. The hook adds other apps' prefixes.
contact_prefixes = ("customer_contact", "secondary_contact", "receiver_contact")
contact_suffixes = {
	"Email": ("email",),
	"Phone": ("mobile", "mobile_2", "phone"),
}


def get_blocked_recipients(message):
	"""Hook for frappe.utils.blocked_recipients"""
	return get_blocked_party_recipients("Lead", message)


def get_blocked_party_recipients(party_type, message, get_more_parties=None):
	"""Recipients who are a Do Not Contact party in the message's document, or that party's contact in it.
	Others in the document, like its insurance company or supplier, can still be contacted."""
	if is_bulk_message(message):
		return match_party_contacts(party_type, message.recipients, message.medium)

	doc = get_reference_doc(message)
	parties, other_parties = get_parties(party_type, message, doc)
	if get_more_parties:
		parties.update(get_more_parties(message, doc))

	blocked_parties = set(get_do_not_contact_parties(party_type, parties | other_parties))
	if not blocked_parties:
		return []

	blocked_contacts = []
	allowed_contacts = []
	for owners, contacts in get_doc_contacts(party_type, doc, parties, other_parties, message.medium):
		if owners & blocked_parties:
			blocked_contacts += contacts
		elif owners:
			allowed_contacts += contacts

	def match_party(names):
		return match_party_contacts(party_type, message.recipients, message.medium, list(names)) if names else set()

	def match_contacts(contacts):
		return match_recipients(message.recipients, message.medium, lambda formats: contacts)

	# a number shared with another party of the document is still that party's contact
	blocked_others = match_party(blocked_parties - parties) - match_contacts(allowed_contacts)
	return match_party(blocked_parties & parties) | match_contacts(blocked_contacts) | blocked_others


def is_bulk_message(message):
	if message.reference_doctype:
		return message.reference_doctype in bulk_doctypes

	# emails without a document are system emails, like password resets
	return message.medium != "Email" and not message.party


def get_reference_doc(message):
	if not message.reference_doctype or not message.reference_name:
		return None
	if not frappe.db.exists(message.reference_doctype, message.reference_name):
		return None

	return frappe.get_doc(message.reference_doctype, message.reference_name)


def get_parties(party_type, message, doc):
	"""Parties the message is about, and the other ones linked in the document"""
	parties = set()
	other_parties = set()

	if message.party_doctype == party_type and message.party:
		parties.add(message.party)

	if not doc:
		return parties, other_parties

	if doc.doctype == party_type:
		parties.add(doc.name)
	elif doc.doctype == "Contact":
		parties.update(d.link_name for d in doc.links if d.link_doctype == party_type)
	else:
		for df in doc.meta.get("fields", {"fieldtype": ["in", ["Link", "Dynamic Link"]]}):
			doctype = df.options if df.fieldtype == "Link" else doc.get(df.options)
			if doctype == party_type and doc.get(df.fieldname):
				(parties if df.fieldname in party_fields else other_parties).add(doc.get(df.fieldname))

	return parties, other_parties


def get_do_not_contact_parties(party_type, parties):
	if not parties:
		return []

	return frappe.get_all(party_type, filters={"name": ["in", list(parties)], "do_not_contact": 1}, pluck="name")


def get_doc_contacts(party_type, doc, parties, other_parties, medium):
	"""Contacts in the document, with the parties they belong to"""
	if not doc:
		return []

	def get_values(prefix):
		suffixes = contact_suffixes["Email" if medium == "Email" else "Phone"]
		return [d for d in (doc.get(f"{prefix}_{suffix}") for suffix in suffixes) if d]

	bill_to = {doc.get("bill_to")} & other_parties
	contacts = [(bill_to, get_values("billing_contact"))]
	for prefix in (*contact_prefixes, *frappe.get_hooks("party_contact_field_prefixes")):
		contacts.append((parties, get_values(prefix)))

	# with a separate customer contact, this one is the supplier's
	if not doc.meta.has_field("customer_contact_person"):
		owners = get_contact_owners(party_type, doc, parties, other_parties)
		contacts.append((owners, get_values("contact")))

	return contacts


def get_contact_owners(party_type, doc, parties, other_parties):
	if doc.get("contact_person"):
		linked_parties = frappe.get_all("Dynamic Link", filters={
			"parenttype": "Contact",
			"parent": doc.contact_person,
			"link_doctype": party_type,
			"link_name": ["in", list(parties | other_parties)],
		}, pluck="link_name")
		if linked_parties:
			return set(linked_parties)

	# the contact is the billing customer's, unless that one has its own fields
	if doc.get("bill_to") and not doc.meta.has_field("billing_contact_person"):
		return {doc.bill_to} & (parties | other_parties)

	return parties


def match_party_contacts(party_type, recipients, medium, parties=None):
	"""Recipients in the Do Not Contact parties or in their Contacts"""
	def get_contacts(formats):
		if medium == "Email":
			contact_table, contact_field = "Contact Email", "email_id"
			fields = ["email_id"]
		else:
			contact_table, contact_field = "Contact Phone", "phone"
			fields = ["mobile_no", "mobile_no_2", "phone", "phone_no"]

		meta = frappe.get_meta(party_type)
		fields = [f for f in fields if meta.has_field(f)]

		filters = {"do_not_contact": 1}
		if parties is not None:
			filters["name"] = ["in", parties]

		found = frappe.get_all(
			party_type,
			filters=filters,
			or_filters={f: ["in", formats] for f in fields},
			fields=fields,
		)
		contacts = [d.get(f) for d in found for f in fields]

		contacts += frappe.db.sql_list(f"""
			select distinct c.{contact_field}
			from `tab{contact_table}` c
			inner join `tabDynamic Link` dl on dl.parent = c.parent and dl.parenttype = 'Contact'
			inner join `tab{party_type}` p on p.name = dl.link_name
			where c.parenttype = 'Contact'
				and c.{contact_field} in %(formats)s
				and dl.link_doctype = %(party_type)s
				and p.do_not_contact = 1
				and (%(all_parties)s = 1 or p.name in %(parties)s)
		""", {
			"formats": formats,
			"party_type": party_type,
			"all_parties": cint(parties is None),
			"parties": parties or [""],
		})
		return contacts

	return match_recipients(recipients, medium, get_contacts)
