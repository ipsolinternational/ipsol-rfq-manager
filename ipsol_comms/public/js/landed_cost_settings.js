frappe.ui.form.on("Landed Cost Settings", {
    refresh(frm) {
        frm.add_custom_button(__("Load HS codes from FBR"), () => {
            const go = () => frappe.call({method: "ipsol_comms.services.landed_cost.load_hs_codes"})
                .then(() => frappe.show_alert({message: __("Loading HS codes in the background; refresh in a few minutes."), indicator: "blue"}));
            frm.is_dirty() ? frm.save().then(go) : go();
        });
        frm.add_custom_button(__("Load Customs Tariff (CD %)"), () => {
            const go = () => frappe.call({method: "ipsol_comms.services.landed_cost.load_tariff"})
                .then(() => frappe.show_alert({message: __("Reading the Customs Tariff in the background (several minutes)."), indicator: "blue"}));
            frm.is_dirty() ? frm.save().then(go) : go();
        });
        frm.add_custom_button(__("Check RD against SRO (all codes)"), () => frappe.confirm(
            __("Read the regulatory duty SRO and tick every PCT code not listed in it (RD 0%)? Listed codes are left for you to enter the rate."),
            () => frappe.call({method: "ipsol_comms.services.landed_cost.check_rd_all"})
                .then(() => frappe.show_alert({message: __("Checking in the background; see 'Last load' in a few minutes."), indicator: "blue"}))));
        frm.add_custom_button(__("Import duty rates file"), () => {
            const go = () => frappe.call({method: "ipsol_comms.services.landed_cost.import_rates", freeze: true,
                freeze_message: __("Updating PCT codes...")}).then(r => { frappe.msgprint(r.message); frm.reload_doc(); });
            frm.is_dirty() ? frm.save().then(go) : go();
        });
        frm.add_custom_button(__("PCT Codes"), () => frappe.set_route("List", "PCT Code"));
    },
});
