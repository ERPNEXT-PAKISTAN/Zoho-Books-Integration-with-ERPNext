app_name = "zoho_invoice_sync"
app_title = "Zoho Invoice Import"
app_publisher = "Local"
app_description = "Review and import Zoho Books invoices into ERPNext"
app_email = "admin@example.com"
app_license = "MIT"

app_home = "/desk/zoho-books"
app_logo_url = "/assets/zoho_invoice_sync/images/zoho-books-v4.svg"
add_to_apps_screen = [
    {
        "name": app_name,
        "title": "Zoho Books",
        "logo": app_logo_url,
        "route": app_home,
        "desk_route": "/desk/zoho-invoice-importer",
        "has_permission": "zoho_invoice_sync.permissions.has_app_permission",
        "sequence_id": 15,
    }
]

app_include_js = []
app_include_css = []
page_js = {
    "zoho-invoice-importer": "zoho_books/page/zoho_invoice_importer/zoho_invoice_importer.js",
}
doctype_js = {
    "Zoho Books Settings": "zoho_books/doctype/zoho_books_settings/zoho_books_settings.js",
}

after_migrate = "zoho_invoice_sync.setup.after_migrate"
