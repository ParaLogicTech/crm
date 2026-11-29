doc_events = {
	"Customer": {
		"validate": "hook_fns.validate_customer",
		"on_update": ["hook_fns.update_customer", "frappe.some_frappe_hook"],
	},
}
