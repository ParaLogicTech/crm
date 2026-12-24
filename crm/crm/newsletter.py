"""Website sign-up for newsletters. It collects addresses in frappe's Email Groups; writing and sending newsletters
to them is left to frappe's separate newsletter app."""

import frappe
from frappe import _
from frappe.email.doctype.email_group.email_group import add_subscribers
from frappe.rate_limiter import rate_limit
from frappe.utils import get_url, validate_email_address
from frappe.utils.verified_command import get_signed_params, verify_request


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def subscribe(email: str, email_group: str | None = None):
	"""Returns "subscribed", or "confirmation" when the address has to be confirmed by email first"""
	email = validate_email_address(email, throw=True)
	if not email or "," in email:
		frappe.throw(_("Please enter one email address"))

	email_group = get_valid_email_group(email_group)

	member = get_member(email, email_group)
	if member and not member.unsubscribed:
		return "subscribed"

	# Anyone can enter someone else's address, so subscribing again after unsubscribing is always confirmed
	if member or frappe.db.get_value("Email Group", email_group, "require_email_verification"):
		send_confirmation_email(email, email_group)
		return "confirmation"

	add_member(email, email_group)
	return "subscribed"


@frappe.whitelist(allow_guest=True)
def confirm_subscription(email: str, email_group: str | None = None):
	"""Opened from the link in the confirmation email"""
	if not verify_request():
		return

	email_group = get_valid_email_group(email_group)

	member = get_member(email, email_group)
	if not member:
		add_member(email, email_group)
	elif member.unsubscribed:
		doc = frappe.get_doc("Email Group Member", member.name)
		doc.unsubscribed = 0
		doc.save(ignore_permissions=True)

	# frappe rolls back GET requests otherwise
	frappe.local.flags.commit = True

	welcome_url = frappe.get_doc("Email Group", email_group).get_welcome_url(email)
	if welcome_url:
		frappe.local.response["type"] = "redirect"
		frappe.local.response["location"] = welcome_url
	else:
		frappe.respond_as_web_page(
			_("Confirmed"),
			_("{0} has been successfully added to the Email Group.").format(frappe.utils.escape_html(email)),
			indicator_color="green",
		)


def send_confirmation_email(email, email_group):
	params = get_signed_params({"email": email, "email_group": email_group})
	confirmation_url = get_url(f"/api/method/crm.crm.newsletter.confirm_subscription?{params}")

	template = frappe.db.get_value("Email Group", email_group, "confirmation_email_template")
	if template:
		template = frappe.get_doc("Email Template", template)
		subject = template.subject
		content = frappe.render_template(template.response_, {
			"email": email,
			"confirmation_url": confirmation_url,
			"email_group": email_group,
		}, restrict_globals=True)
	else:
		subject = _("Confirm Your Email")
		content = '<p>{0}. {1}.</p><p><a href="{2}">{3}</a></p>'.format(
			_("Thank you for your interest in subscribing to our updates"),
			_("Please verify your Email Address"),
			frappe.utils.escape_html(confirmation_url),
			_("Click here to verify"),
		)

	frappe.sendmail(email, subject=subject, content=content)


def add_member(email, email_group):
	if not frappe.db.exists("Email Group", email_group):
		frappe.get_doc({"doctype": "Email Group", "title": email_group}).insert(ignore_permissions=True)

	# add_subscribers also sends the group's welcome email, but takes ignore_permissions only as a flag
	previous_flag = frappe.flags.ignore_permissions
	frappe.flags.ignore_permissions = True
	try:
		add_subscribers(email_group, [email])
	finally:
		frappe.flags.ignore_permissions = previous_flag


def get_member(email, email_group):
	return frappe.db.get_value(
		"Email Group Member",
		{"email": email, "email_group": email_group},
		["name", "unsubscribed"],
		as_dict=True,
	)


def get_valid_email_group(email_group=None):
	"""Visitors can only use existing groups, or the default one, which is created when first needed"""
	default_group = get_default_email_group()
	email_group = email_group or default_group
	if email_group != default_group and not frappe.db.exists("Email Group", email_group):
		frappe.throw(_("Email Group not found"))

	return email_group


def get_default_email_group():
	return _("Website", lang=frappe.db.get_default("language"))
