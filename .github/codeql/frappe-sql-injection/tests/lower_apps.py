import frappe
from frappe.contacts.doctype.address.address import Address

from crm.crm.doctype.lead.lead import Lead, LeadNotAllowedError
from crm.crm.doctype.sales_person.sales_person import SalesPerson


class LeadOverride(Lead):
	def validate(self):
		frappe.db.sql(f"select * from tabX where a = '{self.lead_name}'")  # BAD (DocType controller of a lower app)


class SalesPersonOverride(SalesPerson):
	def validate(self):
		frappe.db.sql(f"select * from tabX where a = '{self.remarks}'")  # BAD


class AddressOverride(Address):
	def validate(self):
		frappe.db.sql(f"select * from tabX where a = '{self.address_line1}'")  # BAD (frappe DocType)


class LeadError(LeadNotAllowedError):
	def run(self):
		frappe.db.sql(f"select * from tabX where a = '{self.value}'")
