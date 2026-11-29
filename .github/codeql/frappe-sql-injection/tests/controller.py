import frappe
from frappe.model.document import Document
from frappe.utils.status_updater import StatusUpdater


class Thing(Document):
	def on_update(self):
		frappe.db.sql(f"update tabX set a = 1 where b = '{self.customer_name}'")  # BAD
		frappe.db.sql("update tabX set a = 1 where b = '{0}'".format(self.get("customer_name")))  # BAD
		for d in self.items:
			frappe.db.sql(f"select * from tabItem where name = '{d.item_code}'")  # BAD
		self.update_other()
		update_party(self)

	def update_other(self):
		frappe.db.sql(f"select * from tabX where title = '{self.get_title()}'")  # BAD (through a method)

	def get_title(self):
		return self.title

	def validate(self):
		frappe.db.sql("select * from tabX where b = %s", self.customer_name)
		frappe.db.sql(f"select * from `tab{self.doctype}` where name = %s", self.name)
		frappe.db.sql(f"select * from tabX where b = {frappe.db.escape(self.customer_name)}")
		frappe.db.sql(f"select * from tabX where table_name = '{self.get_table()}'")

	def get_table(self):
		return "tabX"


class OtherThing(StatusUpdater):
	def validate(self):
		frappe.db.sql(f"select * from tabX where a = '{self.remarks}'")  # BAD


class SubThing(Thing):
	def validate(self):
		frappe.db.sql(f"select * from tabX where a = '{self.party}'")  # BAD (inherited controller)


class NotADocument:
	def run(self):
		frappe.db.sql(f"select * from tabX where a = '{self.value}'")


def update_party(doc):
	frappe.db.sql(f"select * from tabParty where name = '{doc.party}'")  # BAD (document passed on)


class LinkSelectThing(Document):
	def validate(self):
		frappe.db.sql(f"select * from tabX where status = '{self.status}'")  # BROAD (Select)
		frappe.db.sql(f"select * from tabX where a = '{self.get('sales_person')}'")  # BROAD (Link)
		for d in self.items:
			frappe.db.sql(f"select * from tabX where a = '{d.sales_person}'")  # BROAD (Link, child row)
