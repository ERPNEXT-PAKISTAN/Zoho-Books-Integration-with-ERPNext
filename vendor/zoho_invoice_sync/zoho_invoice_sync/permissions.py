import frappe


def has_app_permission():
    return bool(set(frappe.get_roles()).intersection({"System Manager", "Accounts Manager"}))
