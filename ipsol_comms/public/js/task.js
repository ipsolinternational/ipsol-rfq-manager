// Task: shortcut back to the project's Company Conversations tab.
frappe.ui.form.on("Task", {
    refresh(frm) {
        if (frm.is_new() || !frm.doc.project) return;
        frm.add_custom_button(__("Company Conversation"), () => {
            frappe.set_route("Form", "Project", frm.doc.project).then(() => {
                const f = cur_frm && cur_frm.fields_dict.custom_ipsol_conv_tab;
                if (f && f.tab) f.tab.set_active();
            });
        });
    },
});
