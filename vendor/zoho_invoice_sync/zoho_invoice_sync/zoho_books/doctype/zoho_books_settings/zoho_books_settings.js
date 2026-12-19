frappe.ui.form.on("Zoho Books Settings", {
  refresh(frm) {
    if (!frm.is_new()) {
      frm.add_custom_button(__("Test Zoho Connection"), () => {
        frappe.call({
          method: "zoho_invoice_sync.api.importer.test_connection",
          freeze: true,
          freeze_message: __("Connecting to Zoho Books…"),
        }).then(({ message }) => frappe.show_alert({ message: message?.message || __("Connection confirmed"), indicator: "green" }));
      });
    }
  },
});
