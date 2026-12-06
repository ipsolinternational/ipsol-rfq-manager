frappe.ui.form.on("Opportunity", {
    refresh(frm) {
        if (frm.is_new() || !window.ipsolComms) return;
        frm.add_custom_button(__("Compose Customer Email"), () =>
            window.ipsolComms.compose(frm,"Opportunity",null,null,"new"), __("Communication"));
        frm.add_custom_button(__("Team Dashboard"), () =>
            window.ipsolComms.dashboard("Opportunity",frm.doc.company), __("Management"));
        frm.add_custom_button(__("Push to Team"), () =>
            window.ipsolComms.assign("Opportunity",frm.doc.name), __("Management"));
        if (!frm.is_dirty()) window.ipsolComms.renderCustomer(frm);
    }
});
