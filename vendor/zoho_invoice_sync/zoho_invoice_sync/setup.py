import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def after_install():
    after_migrate()
    install_workspace()


def after_migrate():
    create_custom_fields(
        {
            "Sales Invoice": [
                {
                    "fieldname": "custom_zoho_invoice_no",
                    "label": "Zoho Invoice Number",
                    "fieldtype": "Data",
                    "insert_after": "po_no",
                    "read_only": 1,
                    "in_list_view": 0,
                },
                {
                    "fieldname": "custom_zoho_invoice_id",
                    "label": "Zoho Invoice ID",
                    "fieldtype": "Data",
                    "insert_after": "custom_zoho_invoice_no",
                    "read_only": 1,
                    "in_list_view": 0,
                },
            ]
        },
    )
    install_workspace()
    ensure_import_log_list_view()
    install_desktop_icon()


def ensure_import_log_list_view():
    if frappe.db.exists("DocField", {"parent": "Zoho Invoice Import", "fieldname": "imported_on"}):
        if not frappe.db.get_value("DocField", {"parent": "Zoho Invoice Import", "fieldname": "imported_on"}, "in_list_view"):
            frappe.db.set_value("DocField", {"parent": "Zoho Invoice Import", "fieldname": "imported_on"}, "in_list_view", 1)
            frappe.clear_cache(doctype="Zoho Invoice Import")


def install_workspace():
    install_workspace_icon()
    if not frappe.db.exists("Module Def", "Zoho Books"):
        frappe.get_doc({"doctype": "Module Def", "module_name": "Zoho Books", "app_name": "zoho_invoice_sync"}).insert(ignore_permissions=True)
    if not frappe.db.exists("Workspace", "Zoho Books"):
        ws = frappe.get_doc({
            "doctype": "Workspace", "label": "Zoho Books", "title": "Zoho Books",
            "module": "Zoho Books", "icon": "zoho-books", "type": "Workspace", "public": 1,
            "content": "[]",
        })
        ws.flags.ignore_mandatory = True
        ws.flags.with_module = True
        ws.insert(ignore_permissions=True)

    ws = frappe.get_doc("Workspace", "Zoho Books")
    changed = False
    for fieldname, value in (("title", "Zoho Books"), ("module", "Zoho Books"), ("icon", "zoho-books"), ("type", "Workspace"), ("public", 1)):
        if ws.get(fieldname) != value:
            ws.set(fieldname, value)
            changed = True

    shortcuts = [
        {"label": "Open Importer", "type": "Page", "link_to": "zoho-invoice-importer"},
        {"label": "Invoice Import", "type": "DocType", "link_to": "Zoho Invoice Import", "doc_view": "List"},
        {"label": "Sales Invoices", "type": "DocType", "link_to": "Sales Invoice", "doc_view": "List"},
        {"label": "Zoho Books Settings", "type": "DocType", "link_to": "Zoho Books Settings"},
        {"label": "Import Settings", "type": "DocType", "link_to": "Zoho Invoice Import Settings"},
    ]
    for shortcut in shortcuts:
        if not any(row.label == shortcut["label"] for row in ws.shortcuts):
            ws.append("shortcuts", shortcut)
            changed = True

    links = [
        {"label": "Sync History", "type": "Card Break", "hidden": 0},
        {"label": "Invoice Import Records", "type": "Link", "link_type": "DocType", "link_to": "Zoho Invoice Import"},
        {"label": "Sales Invoices", "type": "Link", "link_type": "DocType", "link_to": "Sales Invoice"},
        {"label": "Configuration", "type": "Card Break", "hidden": 0},
        {"label": "Zoho Books Settings", "type": "Link", "link_type": "DocType", "link_to": "Zoho Books Settings"},
        {"label": "Zoho Invoice Import Settings", "type": "Link", "link_type": "DocType", "link_to": "Zoho Invoice Import Settings"},
    ]
    for link in links:
        if not any(row.label == link["label"] for row in ws.links):
            ws.append("links", link)
            changed = True

    changed |= install_sync_dashboard_elements(ws)
    content = frappe.parse_json(ws.content or "[]")
    if not isinstance(content, list):
        content = []
    blocks = [
        {"id": "zoho_sync_header", "type": "header", "data": {"text": '<span class="h4"><b>Zoho Books Sync Overview</b></span>', "col": 12}},
        *[{"id": f"zoho_stat_{key}", "type": "number_card", "data": {"number_card_name": label, "col": 3}} for key, label in (
            ("total", "Zoho Sync Records"), ("imported", "Imported Invoices"), ("failed", "Failed Syncs"), ("skipped", "Skipped Invoices")
        )],
        {"id": "zoho_history_header", "type": "header", "data": {"text": '<span class="h4"><b>Sync Activity and History</b></span>', "col": 12}},
        {"id": "zoho_daily_chart", "type": "chart", "data": {"chart_name": "Zoho Daily Sync Activity", "col": 8}},
        {"id": "zoho_status_chart", "type": "chart", "data": {"chart_name": "Zoho Import Results", "col": 4}},
        {"id": "zoho_recent_sync_header", "type": "header", "data": {"text": '<span class="h4"><b>Latest Sync Records</b></span>', "col": 12}},
        {"id": "zoho_recent_sync_list", "type": "quick_list", "data": {"quick_list_name": "Recent Zoho Sync Records", "col": 12}},
    ]
    known_ids = {block.get("id") for block in content if isinstance(block, dict)}
    for block in blocks:
        if block["id"] not in known_ids:
            content.append(block)
            changed = True
    if content != frappe.parse_json(ws.content or "[]"):
        ws.content = frappe.as_json(content)
        changed = True

    if changed:
        ws.flags.ignore_mandatory = True
        ws.save(ignore_permissions=True)
        frappe.clear_cache(doctype="Workspace")


def install_sync_dashboard_elements(workspace):
    """Create live sync counters/charts and connect them to the Zoho workspace."""
    changed = False
    card_specs = [
        ("Zoho Sync Records", None, "#3478f6"),
        ("Imported Invoices", "Imported", "#159a52"),
        ("Failed Syncs", "Failed", "#dc3545"),
        ("Skipped Invoices", "Skipped", "#e4a900"),
    ]
    for label, status, color in card_specs:
        filters = [["Zoho Invoice Import", "import_status", "=", status]] if status else []
        values = {
            "doctype": "Number Card", "label": label, "type": "Document Type",
            "document_type": "Zoho Invoice Import", "function": "Count", "module": "Zoho Books",
            "is_public": 1, "show_full_number": 1, "show_percentage_stats": 0,
            "filters_json": frappe.as_json(filters), "color": color,
        }
        card = _ensure_workspace_doc("Number Card", label, values)
        if not any(row.number_card_name == card.name for row in workspace.number_cards):
            workspace.append("number_cards", {"number_card_name": card.name, "label": label})
            changed = True

    chart_specs = [
        ("Zoho Daily Sync Activity", {
            "chart_type": "Count", "document_type": "Zoho Invoice Import", "based_on": "imported_on",
            "timeseries": 1, "time_interval": "Daily", "timespan": "Last Month", "type": "Line",
            "filters_json": "[]", "is_public": 1, "module": "Zoho Books",
            "empty_state_message": "No import activity in the selected period.",
        }),
        ("Zoho Import Results", {
            "chart_type": "Group By", "document_type": "Zoho Invoice Import", "group_by_type": "Count",
            "group_by_based_on": "import_status", "timeseries": 0, "type": "Donut",
            "filters_json": "[]", "is_public": 1, "module": "Zoho Books", "number_of_groups": 6,
            "empty_state_message": "No import records yet.",
        }),
    ]
    for name, values in chart_specs:
        chart = _ensure_workspace_doc("Dashboard Chart", name, {"doctype": "Dashboard Chart", "chart_name": name, **values})
        if not any(row.chart_name == chart.name for row in workspace.charts):
            workspace.append("charts", {"chart_name": chart.name, "label": name})
            changed = True

    quick_label = "Recent Zoho Sync Records"
    if not any(row.label == quick_label for row in workspace.quick_lists):
        workspace.append("quick_lists", {
            "document_type": "Zoho Invoice Import", "label": quick_label, "quick_list_filter": "{}",
        })
        changed = True
    return changed


def _ensure_workspace_doc(doctype, name, values):
    if frappe.db.exists(doctype, name):
        doc = frappe.get_doc(doctype, name)
        changed = False
        for fieldname, value in values.items():
            if fieldname != "doctype" and doc.get(fieldname) != value:
                doc.set(fieldname, value)
                changed = True
        if changed:
            doc.save(ignore_permissions=True)
        return doc
    doc = frappe.get_doc(values)
    doc.insert(ignore_permissions=True)
    return doc


def install_workspace_icon():
    if not frappe.db.exists("DocType", "Custom Icon"):
        return

    import os

    icon_path = os.path.join(frappe.get_app_path("zoho_invoice_sync"), "public", "images", "zoho-books-v4.svg")
    with open(icon_path, encoding="utf-8") as icon_file:
        svg = icon_file.read()

    if frappe.db.exists("Custom Icon", "zoho-books"):
        icon = frappe.get_doc("Custom Icon", "zoho-books")
        if icon.svg != svg:
            icon.svg = svg
            icon.save(ignore_permissions=True)
    else:
        frappe.get_doc({"doctype": "Custom Icon", "icon_name": "zoho-books", "svg": svg}).insert(ignore_permissions=True)

    from frappe.core.doctype.custom_icon.custom_icon import clear_symbol_cache

    clear_symbol_cache()


def install_desktop_icon():
    """Register the app on sites using Frappe's Desktop Icons launcher."""
    from frappe.desk.doctype.desktop_settings.desktop_settings import is_desktop_icons_page

    if not is_desktop_icons_page():
        return

    app_name = "zoho_invoice_sync"
    app_details = frappe.get_hooks("add_to_apps_screen", app_name=app_name)
    if not app_details:
        return

    app = app_details[0]
    label = app.get("title") or "Zoho Books"
    existing = frappe.db.exists("Desktop Icon", {"label": label, "icon_type": "App"})
    if existing:
        icon = frappe.get_doc("Desktop Icon", existing)
        icon.app = app_name
        icon.link_type = "External"
        icon.link = app.get("route") or "/desk/zoho-books"
        icon.logo_url = app.get("logo") or "/assets/zoho_invoice_sync/images/zoho-books-v4.svg"
        icon.hidden = 0
        icon.save(ignore_permissions=True)
        sync_desktop_layout_icons(icon.logo_url)
        return

    frappe.get_doc(
        {
            "doctype": "Desktop Icon",
            "label": label,
            "icon_type": "App",
            "app": app_name,
            "link_type": "External",
            "link": app.get("route") or "/desk/zoho-books",
            "logo_url": app.get("logo") or "/assets/zoho_invoice_sync/images/zoho-books-v4.svg",
            "hidden": 0,
            "idx": 100,
        }
    ).insert(ignore_permissions=True)
    sync_desktop_layout_icons(app.get("logo") or "/assets/zoho_invoice_sync/images/zoho-books-v4.svg")


def sync_desktop_layout_icons(logo_url):
    """Refresh the saved per-user launcher snapshot for this app's logo."""
    if not frappe.db.exists("DocType", "Desktop Layout"):
        return

    for row in frappe.get_all("Desktop Layout", fields=["name", "layout"]):
        icons = frappe.parse_json(row.layout or "[]")
        if not isinstance(icons, list):
            continue
        changed = False
        for icon in icons:
            if icon.get("app") == "zoho_invoice_sync" or icon.get("label") == "Zoho Books":
                if icon.get("logo_url") != logo_url:
                    icon["logo_url"] = logo_url
                    changed = True
        if changed:
            frappe.db.set_value("Desktop Layout", row.name, "layout", frappe.as_json(icons), update_modified=False)

    frappe.cache.delete_key("desktop_icons")
    frappe.cache.delete_key("bootinfo")
