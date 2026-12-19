frappe.pages["zoho-invoice-importer"].on_page_load = function (wrapper) {
  const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Zoho Invoice Importer"), single_column: true });
  const body = $(wrapper).find(".layout-main-section");
  const state = { invoices: [], customerControls: {} };

  page.add_button(__("Zoho Books Settings"), () => frappe.set_route("Form", "Zoho Books Settings", "Zoho Books Settings"));
  page.add_button(__("Import Settings"), () => frappe.set_route("Form", "Zoho Invoice Import Settings", "Zoho Invoice Import Settings"));
  page.add_button(__("Test Zoho Connection"), () => testConnection());

  body.html(`
    <div class="zoho-import-date-range" style="display:flex;align-items:flex-end;gap:16px;flex-wrap:wrap;margin:0 0 16px;padding:16px;border:1px solid var(--border-color);border-radius:8px;background:var(--fg-color);">
      <div style="min-width:220px;flex:1;max-width:320px;">
        <label for="zoho-from-date" style="display:block;margin-bottom:6px;font-weight:600;">${__("From Date")}</label>
        <input id="zoho-from-date" class="form-control" type="date" required>
      </div>
      <div style="min-width:220px;flex:1;max-width:320px;">
        <label for="zoho-to-date" style="display:block;margin-bottom:6px;font-weight:600;">${__("To Date")}</label>
        <input id="zoho-to-date" class="form-control" type="date" required>
      </div>
      <button class="btn btn-primary zoho-preview">${__("Preview Zoho Invoices")}</button>
    </div>
    <div class="zoho-import-help alert alert-info">
      ${__("Set both dates to restrict the preview. Each Zoho line is shown separately. Matching uses Zoho Item Name against ERPNext Item Code; SKU is ignored. Select an ERPNext Item for any Missing line. Existing Zoho IDs are skipped, possible posted matches are flagged, and imports are drafts by default.")}
    </div>
    <div class="zoho-import-summary text-muted" style="margin: 12px 0;"></div>
    <div class="zoho-import-table-wrap" style="overflow-x:auto;"></div>
    <div class="zoho-import-actions" style="margin: 16px 0; display:none;">
      <label style="display:inline-flex;align-items:center;gap:8px;margin-right:16px;">
        <input type="checkbox" class="zoho-force-matches"> ${__("I reviewed the flagged posted invoices and confirm importing selected matches")}
      </label>
      <button class="btn btn-primary zoho-import-selected">${__("Import Selected as Drafts")}</button>
    </div>
  `);

  const fromDate = body.find("#zoho-from-date");
  const toDate = body.find("#zoho-to-date");
  const previewButton = body.find(".zoho-preview");
  previewButton.on("click", loadPreview);

  frappe.call({ method: "zoho_invoice_sync.api.importer.get_import_settings" }).then(({ message }) => {
    if (message?.from_date) fromDate.val(message.from_date);
    if (message?.to_date) toDate.val(message.to_date);
  });

  function testConnection() {
    frappe.call({ method: "zoho_invoice_sync.api.importer.test_connection", freeze: true, freeze_message: __("Connecting to Zoho Books…") })
      .then(({ message }) => frappe.show_alert({ message: message?.message || __("Zoho connection confirmed."), indicator: "green" }));
  }

  function loadPreview() {
    const from = fromDate.val();
    const to = toDate.val();
    if (!from) return frappe.msgprint(__("Select a From Date."));
    if (!to) return frappe.msgprint(__("Select a To Date. A preview must use a specific date range."));
    if (from > to) return frappe.msgprint(__("From Date must be on or before To Date."));
    previewButton.prop("disabled", true);
    frappe.call({
      method: "zoho_invoice_sync.api.importer.preview",
      args: { from_date: from, to_date: to },
      freeze: true,
      freeze_message: __("Loading invoices from Zoho Books…"),
    }).then(({ message }) => {
      state.invoices = message?.invoices || [];
      renderInvoices(message || {});
    }).then(
      () => previewButton.prop("disabled", false),
      () => previewButton.prop("disabled", false)
    );
  }

  function escape(value) {
    return frappe.utils.escape_html(String(value ?? ""));
  }

  function comparisonCell(value) {
    if (!value) return `<span class="text-muted">—</span>`;
    const colors = { matched: "green", will_create: "blue", missing: "red", ambiguous: "orange" };
    const labels = {
      matched: __("✓ Matched"),
      will_create: __("Will create"),
      missing: __("Missing"),
      ambiguous: __("Ambiguous"),
    };
    const matchFields = {
      customer_name: __("ERPNext Customer Name"),
      item_code: __("ERPNext Item Code"),
      item_name: __("ERPNext Item Name"),
    };
    const matchedBy = value.matched_by
      ? `<small class="text-muted" style="display:block;margin-top:3px">${__("Matched by {0}", [matchFields[value.matched_by] || escape(value.matched_by)])}</small>`
      : "";
    return `<div class="zoho-match-row"><span class="indicator-pill ${colors[value.status] || "gray"}">${labels[value.status] || escape(value.status)}</span> <span>${escape(value.text)}</span>${matchedBy}</div>`;
  }

  function statusPill(value, selected = false) {
    if (selected) return `<span class="indicator-pill green">${__("✓ Selected")}</span>`;
    const status = value?.status || "missing";
    const colors = { matched: "green", will_create: "blue", missing: "red", ambiguous: "orange" };
    const labels = { matched: __("✓ Matched"), will_create: __("Will create"), missing: __("Missing"), ambiguous: __("Ambiguous") };
    return `<span class="indicator-pill ${colors[status] || "gray"}">${labels[status] || escape(status)}</span>`;
  }

  function zohoCustomerCell(inv, index) {
    const customer = inv.zoho_customer || {};
    const fields = [
      [__("Phone"), customer.phone],
      [__("Tax Treatment"), customer.tax_treatment],
      [__("TRN"), customer.tax_registration_number],
      [__("Place of Supply"), customer.place_of_supply],
      [__("Country/Region"), customer.country_region],
      [__("Street"), customer.street],
      [__("City"), customer.city],
      [__("State"), customer.state],
    ].filter(([, value]) => value);
    const details = fields.map(([label, value]) => `<div><strong>${escape(label)}:</strong> ${escape(value)}</div>`).join("");
    return `<div class="zoho-customer-details"><strong>${escape(customer.name || inv.customer_name)}</strong>${details || `<div class="text-muted">${__("No additional Zoho customer details returned")}</div>`}</div>
      <button class="btn btn-xs btn-default zoho-copy-customer" data-index="${index}" style="margin-top:4px">${__("Copy")}</button>`;
  }

  function erpCustomerFields(inv, index) {
    const zoho = inv.zoho_customer || {};
    const values = {
      customer_name: zoho.name || inv.customer_name || "",
      customer_type: zoho.customer_type === "Individual" ? "Individual" : "Company",
      mobile_no: zoho.phone || "",
      tax_id: zoho.tax_registration_number || "",
      tax_treatment: zoho.tax_treatment || "",
      place_of_supply: zoho.place_of_supply || "",
      address_line1: zoho.street || "",
      city: zoho.city || "",
      state: zoho.state || "",
      country: zoho.country_region || "",
      pincode: zoho.zip || "",
    };
    const input = (field, label, value) => `<label class="zoho-erp-customer-field"><span>${escape(label)}</span><input class="form-control zoho-customer-field" data-index="${index}" data-field="${field}" value="${escape(value)}"></label>`;
    return `<details class="zoho-erp-customer-fields"><summary>${__("ERPNext fields to create / update")}</summary>
      ${input("customer_name", __("Customer Name"), values.customer_name)}
      <label class="zoho-erp-customer-field"><span>${__("Customer Type")}</span><select class="form-control zoho-customer-field" data-index="${index}" data-field="customer_type"><option value="Company" ${values.customer_type === "Company" ? "selected" : ""}>${__("Company")}</option><option value="Individual" ${values.customer_type === "Individual" ? "selected" : ""}>${__("Individual")}</option></select></label>
      ${input("mobile_no", __("Mobile No"), values.mobile_no)}
      ${input("tax_id", __("Tax ID (TRN)"), values.tax_id)}
      ${input("tax_treatment", __("Zoho Tax Treatment"), values.tax_treatment)}
      ${input("place_of_supply", __("Zoho Place of Supply"), values.place_of_supply)}
      ${input("address_line1", __("Billing Address Line 1"), values.address_line1)}
      ${input("city", __("City"), values.city)}
      ${input("state", __("State"), values.state)}
      ${input("country", __("Country"), values.country)}
      ${input("pincode", __("Postal Code"), values.pincode)}
      <small class="text-muted">${__("Tax Treatment and Place of Supply use matching ERPNext custom fields when available; otherwise they are saved in Customer comments.")}</small>
    </details>`;
  }

  function invoiceItemsCell(items, invoiceIndex) {
    if (!(items || []).length) return `<span class="text-muted">—</span>`;
    const rows = items.map((item, lineIndex) => {
      const vat = [item.vat_name ? escape(item.vat_name) : "", item.vat_rate ? `${escape(item.vat_rate)}%` : ""]
        .filter(Boolean).join(" ") || "—";
      return `<tr>
        <td class="zoho-name-cell">${escape(item.zoho_name || __("Unnamed Zoho item"))}</td>
        <td class="zoho-link-cell"><div class="zoho-item-link" data-invoice-index="${invoiceIndex}" data-line-index="${lineIndex}"></div></td>
        <td class="text-right zoho-qty-cell">${escape(item.quantity)}</td>
        <td class="text-right zoho-rate-cell">${escape(item.rate)}</td>
        <td class="zoho-vat-cell">${vat}</td>
        <td class="zoho-item-status">${statusPill(item.erp_item, !!item.selected_item_code)}</td>
      </tr>`;
    }).join("");
    return `<table class="table table-bordered table-condensed zoho-lines-table" style="margin:0;min-width:960px;table-layout:fixed">
      <colgroup><col style="width:230px"><col style="width:306px"><col style="width:58px"><col style="width:82px"><col style="width:125px"><col style="width:105px"></colgroup>
      <thead><tr><th>${__("Zoho Item Name")}</th><th>${__("ERPNext Item (Item Code)")}</th><th class="text-right">${__("Qty")}</th><th class="text-right">${__("Rate")}</th><th>${__("VAT")}</th><th>${__("Item Status")}</th></tr></thead>
      <tbody>${rows}</tbody></table>`;
  }

  function renderInvoices(result) {
    const summary = body.find(".zoho-import-summary");
    const wrap = body.find(".zoho-import-table-wrap");
    const actions = body.find(".zoho-import-actions");
    summary.text(__("{0} invoices found from {1} through {2}.", [result.count || 0, result.from_date || "", result.to_date || ""]));
    if (!state.invoices.length) {
      wrap.html(`<div class="text-muted">${__("No invoices matched the selected dates and configured statuses.")}</div>`);
      actions.hide();
      return;
    }
    const rows = state.invoices.map((inv, index) => {
      const matches = inv.possible_manual_matches || [];
      const badge = inv.already_imported
        ? `<span class="indicator-pill green">${__("Already imported")}: ${escape(inv.erp_invoice)}</span>`
        : matches.length
          ? `<span class="indicator-pill orange">${__("Possible posted match")}: ${matches.map(m => escape(m.name)).join(", ")}</span>`
          : `<span class="indicator-pill blue">${__("Ready")}</span>`;
      const checked = inv.selected && !inv.already_imported ? "checked" : "";
      const disabled = inv.already_imported ? "disabled" : "";
      return `<tr>
        <td><input class="zoho-row-select" type="checkbox" data-index="${index}" ${checked} ${disabled}></td>
        <td>${escape(inv.invoice_number)}</td>
        <td style="min-width:250px">${zohoCustomerCell(inv, index)}</td>
        <td style="min-width:260px"><div class="zoho-customer-link" data-index="${index}"></div>${erpCustomerFields(inv, index)}<button class="btn btn-xs btn-primary zoho-create-customer" data-index="${index}" style="margin-top:4px">${__("Create")}</button></td>
        <td style="min-width:140px" class="zoho-customer-status">${statusPill(inv.erp_customer, !!inv.selected_customer_code)}</td>
        <td class="zoho-lines-cell"><div>${invoiceItemsCell(inv.items, index)}</div></td>
        <td>${escape(inv.date)}</td>
        <td>${badge}</td>
      </tr>`;
    }).join("");
    wrap.html(`<table class="table table-bordered table-hover">
      <thead><tr><th><input type="checkbox" class="zoho-select-all"></th><th>${__("Zoho Invoice")}</th>
        <th style="min-width:250px">${__("Zoho Customer")}</th><th style="min-width:260px">${__("ERPNext Customer")}</th>
        <th>${__("Customer Status")}</th><th style="min-width:910px">${__("Invoice Items")}</th>
        <th>${__("Date")}</th><th>${__("ERPNext Check")}</th></tr></thead>
      <tbody>${rows}</tbody></table>`);
    wrap.find("> table").addClass("zoho-invoice-table").css("min-width", "1500px");
    wrap.prepend(`<style>
      .zoho-invoice-table>thead>tr>th,.zoho-invoice-table>tbody>tr>td{padding:4px 6px!important;vertical-align:middle}
      .zoho-lines-table>thead>tr>th,.zoho-lines-table>tbody>tr>td{padding:3px 5px!important;vertical-align:middle;line-height:1.2}
      .zoho-lines-table .zoho-name-cell{white-space:normal;overflow-wrap:anywhere}
      .zoho-lines-table .zoho-link-cell .frappe-control,.zoho-lines-table .zoho-link-cell .link-field{margin:0}
      .zoho-lines-table .zoho-link-cell input{height:28px;min-height:28px;padding:3px 7px}
      .zoho-lines-table .indicator-pill{padding:2px 7px;font-size:11px;line-height:1.3}
      .zoho-lines-cell>div{min-width:960px;max-width:1200px;overflow-x:auto}
      .zoho-lines-table{font-size:12px}
      .zoho-customer-details{line-height:1.35;white-space:normal;overflow-wrap:anywhere}
      .zoho-customer-details>div{margin-top:2px}
      .zoho-customer-link .frappe-control,.zoho-customer-link .link-field{margin:0}
      .zoho-customer-link input{height:28px;min-height:28px;padding:3px 7px}
      .zoho-erp-customer-fields{margin-top:5px;max-width:360px}
      .zoho-erp-customer-fields summary{cursor:pointer;font-size:11px;color:var(--text-muted);margin-bottom:4px}
      .zoho-erp-customer-field{display:block;margin:4px 0;font-size:11px}
      .zoho-erp-customer-field span{display:block;margin-bottom:2px}
      .zoho-erp-customer-field .form-control{height:27px;min-height:27px;padding:3px 6px;font-size:12px}
    </style>`);
    actions.show();
    state.customerControls = {};
    wrap.find(".zoho-customer-link").each(function () {
      const index = Number(this.dataset.index);
      const invoice = state.invoices[index];
      if (!invoice) return;
      let control;
      const df = {
        fieldname: `erp_customer_${index}`,
        fieldtype: "Link",
        options: "Customer",
        placeholder: __("Select ERPNext Customer"),
        get_query: () => ({ filters: { disabled: 0 } }),
        change: () => {
          invoice.selected_customer_code = control.get_value();
          $(this).closest("tr").find(".zoho-customer-status").html(statusPill(invoice.erp_customer, !!invoice.selected_customer_code));
        },
      };
      control = frappe.ui.form.make_control({ df, parent: $(this), only_input: true });
      control.refresh();
      state.customerControls[index] = control;
      if (invoice.selected_customer_code) control.set_value(invoice.selected_customer_code);
    });
    wrap.find(".zoho-copy-customer").on("click", async function () {
      const inv = state.invoices[Number(this.dataset.index)];
      const customer = inv?.zoho_customer || {};
      const text = [
        customer.name || inv?.customer_name,
        [__("Phone"), customer.phone], [__("Tax Treatment"), customer.tax_treatment],
        [__("Tax Registration Number (TRN)"), customer.tax_registration_number], [__("Place of Supply"), customer.place_of_supply],
        [__("Country/Region"), customer.country_region], [__("Street"), customer.street],
        [__("City"), customer.city], [__("State"), customer.state],
      ].map(value => Array.isArray(value) ? (value[1] ? `${value[0]}: ${value[1]}` : "") : value).filter(Boolean).join("\n");
      try {
        await navigator.clipboard.writeText(text);
        frappe.show_alert({ message: __("Zoho customer details copied."), indicator: "green" });
      } catch (_) {
        frappe.msgprint(__("Clipboard access is unavailable in this browser. You can still select and copy the Zoho customer details above."));
      }
    });
    wrap.find(".zoho-create-customer").on("click", function () {
      const index = Number(this.dataset.index);
      const invoice = state.invoices[index];
      const button = $(this).prop("disabled", true);
      const customerData = {};
      wrap.find(`.zoho-customer-field[data-index="${index}"]`).each(function () {
        customerData[this.dataset.field] = $(this).val();
      });
      frappe.call({
        method: "zoho_invoice_sync.api.importer.create_customer_from_zoho",
        args: { invoice_id: invoice.invoice_id, customer_data: JSON.stringify(customerData) },
        freeze: true,
        freeze_message: __("Creating ERPNext Customer from Zoho details…"),
      }).then(({ message }) => {
        if (!message?.name) return;
        invoice.selected_customer_code = message.name;
        state.customerControls[index]?.set_value(message.name);
        wrap.find(`.zoho-customer-link[data-index="${index}"]`).closest("tr").find(".zoho-customer-status").html(statusPill(invoice.erp_customer, true));
        frappe.show_alert({ message: message.existing ? __("Existing ERPNext Customer selected.") : __("ERPNext Customer created and selected."), indicator: "green" });
      }).then(
        () => button.prop("disabled", false),
        () => button.prop("disabled", false)
      );
    });
    wrap.find(".zoho-item-link").each(function () {
      const invoiceIndex = Number(this.dataset.invoiceIndex);
      const lineIndex = Number(this.dataset.lineIndex);
      const line = state.invoices[invoiceIndex]?.items?.[lineIndex];
      if (!line) return;
      let control;
      const df = {
        fieldname: `erp_item_${invoiceIndex}_${lineIndex}`,
        fieldtype: "Link",
        options: "Item",
        placeholder: __("Select ERPNext Item"),
        get_query: () => ({ filters: { disabled: 0 } }),
        change: () => {
          line.selected_item_code = control.get_value();
          $(this).closest("tr").find(".zoho-item-status").html(statusPill(line.erp_item, !!line.selected_item_code));
        },
      };
      control = frappe.ui.form.make_control({ df, parent: $(this), only_input: true });
      control.refresh();
      if (line.selected_item_code || line.matched_item_code) control.set_value(line.selected_item_code || line.matched_item_code);
    });
    wrap.find(".zoho-select-all").on("change", function () {
      wrap.find(".zoho-row-select:not(:disabled)").prop("checked", this.checked);
    });
    body.find(".zoho-import-selected").off("click").on("click", () => importSelected());
  }

  function importSelected() {
    const indexes = body.find(".zoho-row-select:checked").map((_, input) => Number(input.dataset.index)).get();
    if (!indexes.length) return frappe.msgprint(__("Select at least one invoice."));
    const selected = indexes.map(index => state.invoices[index]);
    const unresolved = selected.flatMap(inv => (inv.items || [])
      .filter(item => item.erp_item?.status === "missing" && !item.selected_item_code)
      .map(item => `${inv.invoice_number}: ${item.zoho_name || __("Unnamed Zoho item")}`));
    if (unresolved.length) {
      return frappe.msgprint(__(
        "Select an ERPNext Item for each Missing line before importing: {0}",
        [unresolved.slice(0, 8).join("; ")]
      ));
    }
    const hasPossibleMatch = selected.some(inv => (inv.possible_manual_matches || []).length);
    const force = body.find(".zoho-force-matches").is(":checked");
    const itemMappings = {};
    const customerMappings = {};
    for (const inv of selected) {
      const lineMappings = {};
      for (const item of inv.items || []) {
        if (item.selected_item_code) lineMappings[item.mapping_key] = item.selected_item_code;
      }
      if (Object.keys(lineMappings).length) itemMappings[inv.invoice_id] = lineMappings;
      if (inv.selected_customer_code) customerMappings[inv.invoice_id] = inv.selected_customer_code;
    }
    if (hasPossibleMatch && !force) {
      return frappe.msgprint(__("One or more selected invoices may already be posted in ERPNext. Review those rows and confirm the checkbox before importing them."));
    }
    const proceed = () => frappe.call({
      method: "zoho_invoice_sync.api.importer.import_selected",
      args: {
        invoice_ids: selected.map(inv => inv.invoice_id),
        item_mappings: JSON.stringify(itemMappings),
        customer_mappings: JSON.stringify(customerMappings),
        from_date: fromDate.val(),
        to_date: toDate.val(),
        import_anyway: force ? 1 : 0,
      },
      freeze: true,
      freeze_message: __("Creating ERPNext Sales Invoice records…"),
    }).then(({ message }) => {
      const outcomes = message || [];
      const imported = outcomes.filter(row => row.status === "Imported").length;
      const failed = outcomes.filter(row => row.status === "Failed").length;
      frappe.msgprint(__("Import complete: {0} created, {1} failed. Review each result in Invoice Imports.", [imported, failed]));
      loadPreview();
    });
    if (hasPossibleMatch) {
      frappe.confirm(__("This will create ERPNext invoices even though a posted invoice has a matching customer, date, and total. Confirm only if these are separate invoices."), proceed);
    } else {
      frappe.confirm(__("Create the selected invoices in ERPNext? They will be drafts unless Submit Imported Invoices is enabled in Import Settings."), proceed);
    }
  }
};
