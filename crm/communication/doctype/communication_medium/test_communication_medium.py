# Copyright (c) 2020, Frappe Technologies Pvt. Ltd. and Contributors
# See license.txt

# import frappe
from frappe.tests import IntegrationTestCase

# Links to ERPNext DocTypes, which don't exist on a site with only crm
IGNORE_TEST_RECORD_DEPENDENCIES = ["Employee Group", "Supplier"]


class TestCommunicationMedium(IntegrationTestCase):
	pass
