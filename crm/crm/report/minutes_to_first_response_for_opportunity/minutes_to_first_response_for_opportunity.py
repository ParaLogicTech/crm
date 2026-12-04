# Copyright (c) 2013, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.desk.reportview import get_match_cond


def execute(filters=None):
	columns = [
		{
			"fieldname": "creation_date",
			"label": _("Date"),
			"fieldtype": "Date",
		},
		{
			"fieldname": "mins",
			"fieldtype": "Float",
			"label": _("Mins to First Response"),
		},
	]

	data = frappe.db.sql("""select date(creation) as creation_date,
		avg(mins_to_first_response) as mins
		from tabOpportunity
			where date(creation) between %s and %s
			and mins_to_first_response > 0 {0}
		group by creation_date order by creation_date desc""".format(get_match_cond("Opportunity")), (filters.from_date, filters.to_date))

	return columns, data
