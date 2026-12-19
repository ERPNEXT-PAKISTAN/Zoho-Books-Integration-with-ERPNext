import json
import re

import frappe
import requests
from frappe import _
from frappe.utils import flt, get_datetime, now_datetime

TIMEOUT = 30
DC_SUFFIXES = {
    "Saudi Arabia (.sa)": "sa",
    "United States (.com)": "com",
    "India (.in)": "in",
    "Europe (.eu)": "eu",
    "Australia (.com.au)": "com.au",
    "Japan (.jp)": "jp",
    "Canada (.ca)": "ca",
}


def _require_import_role():
    if not set(frappe.get_roles()).intersection({"System Manager", "Accounts Manager"}):
        frappe.throw(_("Only System Manager or Accounts Manager can use the Zoho invoice importer."), frappe.PermissionError)


def _settings():
    books = frappe.get_single("Zoho Books Settings")
    settings = frappe.get_single("Zoho Invoice Import Settings")
    suffix = DC_SUFFIXES.get(books.data_center or "Saudi Arabia (.sa)")
    if not suffix or not books.client_id or not books.organization_id:
        frappe.throw(_("Complete Zoho Books Settings first."))
    return books, settings, suffix


def _oauth_token(books, suffix):
    secret = books.get_password("client_secret")
    refresh = books.get_password("refresh_token")
    if not secret or not refresh:
        frappe.throw(_("Client Secret and Refresh Token are required in Zoho Books Settings."))
    response = requests.post(
        f"https://accounts.zoho.{suffix}/oauth/v2/token",
        data={"refresh_token": refresh, "client_id": books.client_id, "client_secret": secret, "grant_type": "refresh_token"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    data = response.json()
    if not data.get("access_token"):
        error = data.get("error")
        message = _("Zoho OAuth failed: {0}.").format(error) if error else _("Zoho did not return an access token.")
        frappe.throw(_("{0} Check the client, refresh token, and data center.").format(message))
    return data["access_token"]


def _zoho_request(method, url, token, **kwargs):
    headers = kwargs.pop("headers", {})
    headers["Authorization"] = f"Zoho-oauthtoken {token}"
    response = requests.request(method, url, headers=headers, timeout=TIMEOUT, **kwargs)
    if not response.ok:
        detail = ""
        try:
            detail = response.json().get("message") or response.json().get("code") or ""
        except Exception:
            pass
        frappe.throw(_("Zoho Books request failed ({0}): {1}").format(response.status_code, detail or response.reason))
    return response.json()


def _api_base(suffix):
    return f"https://www.zohoapis.{suffix}/books/v3"


@frappe.whitelist()
def test_connection():
    _require_import_role()
    config = _settings()
    books, suffix = config[0], config[2]
    token = _oauth_token(books, suffix)
    result = _zoho_request("GET", f"{_api_base(suffix)}/organizations", token)
    orgs = result.get("organizations", [])
    if not any(str(org.get("organization_id")) == str(books.organization_id) for org in orgs):
        frappe.throw(_("OAuth worked, but the configured Organization ID is not available to this Zoho user."))
    books.last_connection_check = now_datetime()
    books.save(ignore_permissions=True)
    return {"ok": True, "message": _("Zoho Books connection confirmed.")}


@frappe.whitelist()
def get_import_settings():
    _require_import_role()
    settings = frappe.get_single("Zoho Invoice Import Settings")
    return {
        "from_date": settings.from_date,
        "to_date": settings.to_date,
        "statuses": settings.statuses,
        "page_size": settings.page_size,
        "max_import_per_run": settings.max_import_per_run,
        "require_review_for_possible_match": bool(settings.require_review_for_possible_match),
    }


def _statuses(settings):
    return [s.strip().lower() for s in (settings.statuses or "sent,overdue,paid,partially_paid").split(",") if s.strip()]


def _list_invoices(token, suffix, books, settings, from_date, to_date):
    page = 1
    page_size = max(1, min(int(settings.page_size or 100), 200))
    invoices = []
    while True:
        data = _zoho_request(
            "GET", f"{_api_base(suffix)}/invoices", token,
            params={
                "organization_id": books.organization_id,
                "page": page,
                "per_page": page_size,
                "sort_column": "date",
                "sort_order": "A",
                "date_start": from_date,
                "date_end": to_date,
            },
        )
        batch = data.get("invoices", [])
        statuses = set(_statuses(settings))
        invoices.extend(i for i in batch if (i.get("status") or "").lower() in statuses)
        page_context = data.get("page_context") or {}
        if not page_context.get("has_more_page") or not batch:
            break
        page += 1
        if page > 100:
            frappe.throw(_("Zoho returned more than 100 pages. Narrow the date range."))
    return invoices


def _name_norm(value):
    return re.sub(r"\s+", " ", (value or "").strip().casefold())


def _existing_invoice(zoho_id, invoice_no):
    for field, value in (("custom_zoho_invoice_id", zoho_id), ("custom_zoho_invoice_no", invoice_no)):
        if value and frappe.db.has_column("Sales Invoice", field):
            found = frappe.db.get_value("Sales Invoice", {field: value}, ["name", "docstatus"], as_dict=True)
            if found:
                return found
    return None


def _possible_manual_match(summary, posted_by_date):
    total = flt(summary.get("total"), 2)
    cust = _name_norm(summary.get("customer_name"))
    matches = []
    for doc in posted_by_date.get(summary.get("date"), []):
        if _name_norm(doc.customer_name) == cust and abs(flt(doc.grand_total, 2) - total) <= 0.02:
            matches.append({"name": doc.name, "customer": doc.customer_name, "total": flt(doc.grand_total, 2)})
    return matches


def _item_import_plan(line):
    """Match only Zoho's item name to ERPNext's Item Code, as configured by the operator."""
    zoho_item_name = str(line.get("name") or "").strip()
    return ([zoho_item_name] if zoho_item_name else []), zoho_item_name, zoho_item_name


def _line_mapping_key(line, index):
    return str(line.get("line_item_id") or f"index:{index}")


def _comparison(status, text, matched_by=None):
    result = {"status": status, "text": text}
    if matched_by:
        result["matched_by"] = matched_by
    return result


def _zoho_contact(token, suffix, books, contact_id):
    if not contact_id:
        return {}
    result = _zoho_request(
        "GET", f"{_api_base(suffix)}/contacts/{contact_id}", token,
        params={"organization_id": books.organization_id},
    )
    return result.get("contact") or {}


def _zoho_customer_summary(invoice, contact):
    address = contact.get("billing_address") or invoice.get("billing_address") or {}
    people = contact.get("contact_persons") or invoice.get("contact_persons_associated") or []
    person = people[0] if people else {}
    street = ", ".join(str(value).strip() for value in (address.get("address"), address.get("street2")) if value)
    return {
        "name": contact.get("contact_name") or contact.get("customer_name") or invoice.get("customer_name"),
        "customer_type": "Individual" if (contact.get("customer_sub_type") or "").lower() == "individual" else "Company",
        "phone": contact.get("phone") or contact.get("mobile") or person.get("phone") or person.get("mobile") or address.get("phone"),
        "tax_treatment": invoice.get("tax_treatment") or contact.get("tax_treatment") or contact.get("vat_treatment"),
        "tax_registration_number": invoice.get("tax_reg_no") or invoice.get("vat_reg_no") or invoice.get("gst_no") or contact.get("tax_reg_no") or contact.get("gst_no"),
        "place_of_supply": invoice.get("place_of_supply") or contact.get("place_of_contact"),
        "country_region": address.get("country"),
        "street": street,
        "city": address.get("city"),
        "state": address.get("state"),
        "zip": address.get("zip"),
    }


def _all_posted_invoices(from_date, to_date):
    rows = frappe.get_all(
        "Sales Invoice",
        filters={"docstatus": 1, "posting_date": ["between", [from_date, to_date]]},
        fields=["name", "customer", "posting_date", "grand_total"],
        limit_page_length=10000,
    )
    customer_names = {row.customer: row.customer for row in rows}
    if customer_names:
        names = frappe.get_all("Customer", filters={"name": ["in", list(customer_names)]}, fields=["name", "customer_name"])
        customer_names = {row.name: row.customer_name for row in names}
    by_date = {}
    for row in rows:
        row.customer_name = customer_names.get(row.customer, row.customer)
        by_date.setdefault(str(row.posting_date), []).append(row)
    return by_date


@frappe.whitelist()
def preview(from_date=None, to_date=None):
    _require_import_role()
    books, settings, suffix = _settings()
    from_date = from_date or settings.from_date
    to_date = to_date or settings.to_date
    if not from_date:
        frappe.throw(_("Select a From Date in the importer or Import Settings."))
    if not to_date:
        frappe.throw(_("Select a To Date in the importer or Import Settings. Previews require a specific date range."))
    if get_datetime(from_date) > get_datetime(to_date):
        frappe.throw(_("From Date must be on or before To Date."))
    token = _oauth_token(books, suffix)
    invoices = _list_invoices(token, suffix, books, settings, from_date, to_date)
    posted = _all_posted_invoices(from_date, to_date)

    # Zoho's invoice-list response omits line items. Load invoice details so the preview can
    # compare Zoho lines with the ERPNext Item records the importer would use.
    invoice_lines = {}
    invoice_details = {}
    zoho_contacts = {}
    zoho_customer_summaries = {}
    item_codes = set()
    customer_names = set()
    for inv in invoices:
        zoho_id = str(inv.get("invoice_id") or "")
        detail_data = _zoho_request(
            "GET", f"{_api_base(suffix)}/invoices/{zoho_id}", token,
            params={"organization_id": books.organization_id},
        )
        full = detail_data.get("invoice") or {}
        invoice_details[zoho_id] = full
        lines = full.get("line_items", [])
        invoice_lines[zoho_id] = lines
        customer_name = (full.get("customer_name") or inv.get("customer_name") or "").strip()
        if customer_name:
            customer_names.add(customer_name)
        contact_id = str(full.get("customer_id") or inv.get("customer_id") or "")
        if contact_id and contact_id not in zoho_contacts:
            try:
                zoho_contacts[contact_id] = _zoho_contact(token, suffix, books, contact_id)
            except Exception:
                # Older OAuth scopes may allow invoice reads without contact reads.
                zoho_contacts[contact_id] = {}
        zoho_customer_summaries[zoho_id] = _zoho_customer_summary(full, zoho_contacts.get(contact_id, {}))
        for line in lines:
            candidates, _, item_name = _item_import_plan(line)
            item_codes.update(candidates)

    customers_by_name = {}
    if customer_names:
        for row in frappe.get_all(
            "Customer",
            filters={"customer_name": ["in", list(customer_names)]},
            fields=["name", "customer_name"],
        ):
            customers_by_name.setdefault(_name_norm(row.customer_name), []).append(row)

    items_by_code = {}
    if item_codes:
        items_by_code = {
            row.name: row
            for row in frappe.get_all(
                "Item", filters={"name": ["in", list(item_codes)]}, fields=["name", "item_name"]
            )
        }

    results = []
    for inv in invoices:
        no, zoho_id = inv.get("invoice_number"), str(inv.get("invoice_id") or "")
        existing = _existing_invoice(zoho_id, no)
        manual = _possible_manual_match(inv, posted) if not existing else []
        full = invoice_details.get(zoho_id, {})
        zoho_customer = zoho_customer_summaries.get(zoho_id, {})
        matches = customers_by_name.get(_name_norm(full.get("customer_name") or inv.get("customer_name")), [])
        if len(matches) == 1:
            erp_customer = _comparison("matched", matches[0].customer_name, "customer_name")
        elif len(matches) > 1:
            erp_customer = _comparison("ambiguous", _("{0} ERPNext customers share this name").format(len(matches)))
        elif settings.create_customers:
            erp_customer = _comparison("will_create", inv.get("customer_name") or _("Unnamed customer"))
        else:
            erp_customer = _comparison("missing", inv.get("customer_name") or _("Unnamed customer"))

        invoice_items = []
        for line_index, line in enumerate(invoice_lines.get(zoho_id, [])):
            candidates, proposed_code, item_name = _item_import_plan(line)
            label = item_name or _("Unnamed item")
            quantity = line.get("quantity")
            found = next((items_by_code[code] for code in candidates if code in items_by_code), None)
            if found:
                erp_item = _comparison("matched", f"{found.name} — {found.item_name}", "item_code")
            else:
                status = "will_create" if settings.create_items else "missing"
                erp_item = _comparison(status, label)
            invoice_items.append({
                "mapping_key": _line_mapping_key(line, line_index),
                "zoho_name": item_name,
                "quantity": flt(quantity),
                "rate": flt(line.get("rate"), 2),
                "vat_name": line.get("tax_name"),
                "vat_rate": flt(line.get("tax_percentage"), 2),
                "erp_item": erp_item,
                "matched_item_code": found.name if found else None,
                "selected_item_code": found.name if found else None,
            })

        results.append({
            "invoice_id": zoho_id,
            "invoice_number": no,
            "customer_name": inv.get("customer_name"),
            "zoho_customer": zoho_customer,
            "erp_customer": erp_customer,
            "erp_customer_code": matches[0].name if len(matches) == 1 else None,
            "selected_customer_code": matches[0].name if len(matches) == 1 else None,
            "items": invoice_items,
            "date": inv.get("date"),
            "due_date": inv.get("due_date"),
            "status": inv.get("status"),
            "currency": inv.get("currency_code"),
            "subtotal": flt(inv.get("sub_total"), 2),
            "tax_total": flt(inv.get("tax_total"), 2),
            "total": flt(inv.get("total"), 2),
            "already_imported": bool(existing),
            "erp_invoice": existing.name if existing else None,
            "possible_manual_matches": manual,
            "selected": not existing and not manual,
        })
    return {"invoices": results, "count": len(results), "from_date": from_date, "to_date": to_date}


def _find_or_create_customer(full, settings, selected_customer=None):
    if selected_customer:
        customer = frappe.db.get_value("Customer", selected_customer, ["name", "disabled"], as_dict=True)
        if not customer or customer.disabled:
            frappe.throw(_("Selected ERPNext Customer {0} does not exist or is disabled.").format(selected_customer))
        return customer.name
    name = (full.get("customer_name") or "").strip()
    if not name:
        frappe.throw(_("A Zoho invoice has no customer name."))
    rows = frappe.get_all("Customer", filters={"customer_name": name}, fields=["name"], limit_page_length=2)
    if rows:
        if len(rows) > 1:
            frappe.throw(_("More than one ERPNext customer is named {0}; resolve the mapping before import.").format(name))
        return rows[0].name
    if not settings.create_customers:
        frappe.throw(_("Customer {0} is missing. Enable Create Missing Customers or create/map it first.").format(name))
    customer = frappe.get_doc({
        "doctype": "Customer", "customer_name": name, "customer_type": "Company",
        "customer_group": settings.customer_group, "territory": settings.territory,
        "tax_id": full.get("tax_reg_no") or "",
    })
    customer.insert(ignore_permissions=True)
    return customer.name


@frappe.whitelist()
def create_customer_from_zoho(invoice_id, customer_data=None):
    """Create an ERPNext Customer from the Zoho contact attached to an invoice."""
    _require_import_role()
    books, settings, suffix = _settings()
    token = _oauth_token(books, suffix)
    data = _zoho_request(
        "GET", f"{_api_base(suffix)}/invoices/{invoice_id}", token,
        params={"organization_id": books.organization_id},
    )
    invoice = data.get("invoice") or {}
    contact = {}
    contact_id = invoice.get("customer_id")
    if contact_id:
        try:
            contact = _zoho_contact(token, suffix, books, contact_id)
        except Exception:
            contact = {}
    summary = _zoho_customer_summary(invoice, contact)
    if isinstance(customer_data, str):
        customer_data = json.loads(customer_data)
    if customer_data is None:
        customer_data = {}
    if not isinstance(customer_data, dict):
        frappe.throw(_("ERPNext Customer fields must be provided as an object."))
    allowed_fields = {
        "customer_name", "customer_type", "mobile_no", "tax_id", "tax_treatment",
        "place_of_supply", "address_line1", "city", "state", "country", "pincode",
    }
    if set(customer_data) - allowed_fields:
        frappe.throw(_("The ERPNext Customer fields contain unsupported values."))
    name = str(customer_data.get("customer_name") or summary.get("name") or "").strip()
    if not name:
        frappe.throw(_("Zoho did not provide a customer name."))
    existing = frappe.get_all("Customer", filters={"customer_name": name}, fields=["name", "customer_name"], limit_page_length=2)
    if len(existing) == 1:
        return {"name": existing[0].name, "customer_name": existing[0].customer_name, "existing": True}
    if len(existing) > 1:
        frappe.throw(_("More than one ERPNext customer is named {0}; choose the correct one manually.").format(name))

    customer_type = customer_data.get("customer_type") or summary.get("customer_type") or "Company"
    if customer_type not in {"Company", "Individual"}:
        frappe.throw(_("Customer Type must be Company or Individual."))
    customer = frappe.get_doc({
        "doctype": "Customer", "customer_name": name,
        "customer_type": customer_type,
        "customer_group": settings.customer_group, "territory": settings.territory,
        "tax_id": customer_data.get("tax_id", summary.get("tax_registration_number")) or "",
    })
    meta = customer.meta
    phone = customer_data.get("mobile_no", summary.get("phone"))
    for fieldname, value in (("mobile_no", phone), ("phone", phone)):
        if value and meta.has_field(fieldname):
            customer.set(fieldname, value)
    tax_treatment = customer_data.get("tax_treatment", summary.get("tax_treatment"))
    place_of_supply = customer_data.get("place_of_supply", summary.get("place_of_supply"))
    for fieldname, value in (("custom_zoho_tax_treatment", tax_treatment), ("custom_zoho_place_of_supply", place_of_supply)):
        if value and meta.has_field(fieldname):
            customer.set(fieldname, value)
    customer.insert(ignore_permissions=True)

    address_line = customer_data.get("address_line1", summary.get("street"))
    city = customer_data.get("city", summary.get("city"))
    state = customer_data.get("state", summary.get("state"))
    country = customer_data.get("country", summary.get("country_region"))
    postal_code = customer_data.get("pincode", summary.get("zip"))
    if address_line or city or state or country or postal_code:
        if country and not frappe.db.exists("Country", country):
            frappe.throw(_("Country {0} is not in ERPNext. Select a Country available in ERPNext before creating this Customer.").format(country))
        address = frappe.get_doc({
            "doctype": "Address", "address_title": name, "address_type": "Billing",
            "address_line1": address_line or city or name,
            "city": city, "state": state,
            "pincode": postal_code, "country": country,
            "phone": phone,
            "links": [{"link_doctype": "Customer", "link_name": customer.name}],
        })
        address.insert(ignore_permissions=True)
    extra = [
        f"Zoho Tax Treatment: {tax_treatment}" if tax_treatment else "",
        f"Zoho Place of Supply: {place_of_supply}" if place_of_supply else "",
    ]
    if any(extra):
        customer.add_comment("Comment", "\n".join(value for value in extra if value))
    return {"name": customer.name, "customer_name": customer.customer_name, "existing": False}


def _find_or_create_item(line, settings, selected_item_code=None):
    if selected_item_code:
        item = frappe.db.get_value("Item", selected_item_code, ["name", "disabled"], as_dict=True)
        if not item or item.disabled:
            frappe.throw(_("Selected ERPNext Item {0} does not exist or is disabled.").format(selected_item_code))
        return item.name

    candidates, proposed_code, item_name = _item_import_plan(line)
    for candidate_code in candidates:
        if frappe.db.exists("Item", candidate_code):
            return candidate_code
    if not item_name:
        frappe.throw(_("A Zoho invoice line has no item name. Choose its ERPNext Item in the importer."))
    if not settings.create_items:
        frappe.throw(_("Zoho item {0} is missing from ERPNext Item Code. Choose an ERPNext Item in the importer.").format(item_name))
    if len(proposed_code) > 140:
        frappe.throw(_("Zoho item name {0} is longer than ERPNext Item Code allows. Select an ERPNext Item manually.").format(item_name))
    uom = (line.get("unit") or settings.default_uom or "Nos").strip()
    if not frappe.db.exists("UOM", uom):
        frappe.throw(_("UOM {0} used by Zoho is missing. Add it in ERPNext or set up the item/UOM before importing.").format(uom))
    item = frappe.get_doc({
        "doctype": "Item", "item_code": proposed_code, "item_name": item_name[:140],
        "item_group": settings.item_group, "stock_uom": uom, "is_stock_item": 0,
        "include_item_in_manufacturing": 0,
    })
    item.insert(ignore_permissions=True)
    return item.name


def _make_taxes(full, settings):
    tax_total = flt(full.get("tax_total"), 2)
    if tax_total <= 0:
        return []
    if not settings.vat_account:
        frappe.throw(_("Zoho invoice has VAT but VAT Account is not configured."))
    return [{
        "charge_type": "On Net Total", "account_head": settings.vat_account,
        "description": f"VAT {flt(settings.vat_rate)}%", "rate": flt(settings.vat_rate),
        "included_in_print_rate": 1 if settings.vat_inclusive else 0,
    }]


def _create_sales_invoice(full, settings, import_anyway, item_mapping=None, selected_customer=None):
    inv_no = full.get("invoice_number") or ""
    zoho_id = str(full.get("invoice_id") or "")
    if not zoho_id or not inv_no:
        frappe.throw(_("Zoho invoice is missing its ID or invoice number."))
    existing = _existing_invoice(zoho_id, inv_no)
    if existing:
        return {"status": "Skipped", "sales_invoice": existing.name, "message": _("Already exists in ERPNext.")}
    possible = _possible_manual_match(full, _all_posted_invoices(full.get("date"), full.get("date")))
    if possible and settings.require_review_for_possible_match and not import_anyway:
        return {"status": "Skipped", "sales_invoice": possible[0]["name"], "message": _("Possible manually posted match; explicit confirmation required.")}
    customer = _find_or_create_customer(full, settings, selected_customer)
    items = []
    item_mapping = item_mapping or {}
    if not isinstance(item_mapping, dict):
        frappe.throw(_("Item selections for this Zoho invoice are invalid."))
    line_items = full.get("line_items", [])
    valid_mapping_keys = {_line_mapping_key(line, index) for index, line in enumerate(line_items)}
    if set(item_mapping) - valid_mapping_keys:
        frappe.throw(_("The item selections are out of date. Preview this invoice again before importing."))
    for index, line in enumerate(line_items):
        item_code = _find_or_create_item(
            line, settings, item_mapping.get(_line_mapping_key(line, index))
        )
        item = frappe.get_doc("Item", item_code)
        row = {
            "item_code": item_code,
            "qty": flt(line.get("quantity")),
            "rate": flt(line.get("rate")),
            "description": line.get("description") or line.get("name") or item.item_name,
            "uom": item.stock_uom,
            "conversion_factor": 1,
        }
        if settings.income_account:
            row["income_account"] = settings.income_account
        if settings.cost_center:
            row["cost_center"] = settings.cost_center
        items.append(row)
    if not items:
        frappe.throw(_("Zoho invoice {0} has no invoice lines.").format(inv_no))
    taxes = _make_taxes(full, settings)
    payload = {
        "doctype": "Sales Invoice", "company": settings.company, "customer": customer,
        "posting_date": full.get("date"), "due_date": full.get("due_date") or full.get("date"),
        "currency": full.get("currency_code") or frappe.get_cached_value("Company", settings.company, "default_currency"),
        "conversion_rate": flt(full.get("exchange_rate")) or 1,
        "update_stock": 0, "custom_zoho_invoice_no": inv_no,
        "custom_zoho_invoice_id": zoho_id,
        "po_no": full.get("reference_number") or "",
        "remarks": f"Imported from Zoho Books. Zoho Invoice ID: {zoho_id}. Payment status is not imported.",
        "items": items, "taxes": taxes,
    }
    doc = frappe.get_doc(payload)
    doc.insert()
    expected = flt(full.get("total"), doc.precision("grand_total"))
    actual = flt(doc.grand_total, doc.precision("grand_total"))
    if abs(expected - actual) > 0.05:
        frappe.throw(_("ERPNext calculated {0} but Zoho total is {1}. Draft was not kept; check discounts, VAT, currency, UOM, and item rates.").format(actual, expected))
    if settings.submit_invoices:
        doc.submit()
    return {"status": "Imported", "sales_invoice": doc.name, "message": _("Submitted") if doc.docstatus else _("Draft created")}


@frappe.whitelist()
def import_selected(invoice_ids, from_date=None, to_date=None, import_anyway=False, item_mappings=None, customer_mappings=None):
    _require_import_role()
    import_anyway = bool(frappe.utils.cint(import_anyway))
    books, settings, suffix = _settings()
    from_date = from_date or settings.from_date
    to_date = to_date or settings.to_date
    if not from_date:
        frappe.throw(_("Select a From Date before importing."))
    if not to_date:
        frappe.throw(_("Select a To Date before importing."))
    if isinstance(invoice_ids, str):
        invoice_ids = json.loads(invoice_ids)
    if isinstance(item_mappings, str):
        item_mappings = json.loads(item_mappings)
    if isinstance(customer_mappings, str):
        customer_mappings = json.loads(customer_mappings)
    item_mappings = item_mappings or {}
    customer_mappings = customer_mappings or {}
    if not isinstance(item_mappings, dict):
        frappe.throw(_("Item selections must be provided as a mapping by Zoho invoice."))
    if not isinstance(customer_mappings, dict):
        frappe.throw(_("Customer selections must be provided as a mapping by Zoho invoice."))
    invoice_ids = list(dict.fromkeys(str(x) for x in (invoice_ids or []) if x))
    if not invoice_ids:
        frappe.throw(_("Select at least one invoice."))
    if set(item_mappings) - set(invoice_ids) or set(customer_mappings) - set(invoice_ids):
        frappe.throw(_("The item selections include invoices that are not selected for import."))
    maximum = max(1, min(int(settings.max_import_per_run or 100), 500))
    if len(invoice_ids) > maximum:
        frappe.throw(_("This run exceeds the configured maximum of {0} invoices.").format(maximum))
    if import_anyway and settings.require_review_for_possible_match:
        frappe.msgprint(_("Possible matches were explicitly confirmed for import. Please review the resulting ERPNext drafts."), indicator="orange")
    token = _oauth_token(books, suffix)
    outcomes = []
    for zoho_id in invoice_ids:
        savepoint = f"zoho_invoice_{len(outcomes)}"
        frappe.db.savepoint(savepoint)
        summary = frappe._dict()
        try:
            data = _zoho_request(
                "GET", f"{_api_base(suffix)}/invoices/{zoho_id}", token,
                params={"organization_id": books.organization_id},
            )
            full = data.get("invoice") or {}
            invoice_date = str(full.get("date") or "")
            if not invoice_date or not str(from_date) <= invoice_date <= str(to_date):
                frappe.throw(_("Invoice {0} is outside the selected date range. Preview the current date range again.").format(full.get("invoice_number") or zoho_id))
            if (full.get("status") or "").lower() not in set(_statuses(settings)):
                frappe.throw(_("Invoice {0} no longer has an enabled Zoho status.").format(full.get("invoice_number") or zoho_id))
            summary.update({"invoice_number": full.get("invoice_number"), "customer_name": full.get("customer_name"), "invoice_date": full.get("date"), "zoho_status": full.get("status"), "currency": full.get("currency_code"), "subtotal": full.get("sub_total"), "tax_total": full.get("tax_total"), "grand_total": full.get("total")})
            invoice_mapping = item_mappings.get(zoho_id) or {}
            if not isinstance(invoice_mapping, dict):
                frappe.throw(_("Item selections for invoice {0} are invalid.").format(zoho_id))
            selected_customer = customer_mappings.get(zoho_id)
            result = _create_sales_invoice(full, settings, bool(import_anyway), invoice_mapping, selected_customer)
            summary.update(result)
        except Exception as exc:
            frappe.db.rollback(save_point=savepoint)
            summary.update({"status": "Failed", "message": str(exc)[:1000]})
        log_values = dict(summary)
        log_values["import_status"] = summary.get("status") or "Failed"
        log_values.pop("status", None)
        if not frappe.db.exists("Zoho Invoice Import", zoho_id):
            row = frappe.get_doc({"doctype": "Zoho Invoice Import", "zoho_invoice_id": zoho_id, **log_values, "imported_on": now_datetime()})
            row.insert(ignore_permissions=True)
        else:
            row = frappe.get_doc("Zoho Invoice Import", zoho_id)
            for key, value in log_values.items():
                row.set(key, value)
            row.imported_on = now_datetime()
            row.save(ignore_permissions=True)
        outcomes.append({"invoice_id": zoho_id, **summary})
    return outcomes
