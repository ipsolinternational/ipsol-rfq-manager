// Outreach Account: one company in the IPSOL outreach pipeline.
const OUTREACH = "ipsol_comms.services.outreach.";
const CALL_OUTCOMES = ["No Answer", "Wrong Number", "Gatekeeper - Call Again", "Spoke - Follow Up",
    "Interested - Send Profile", "Visit Booked", "Call Back Later", "Not Interested", "Not a Fit"];

function pkMobile(num) {
    let d = (num || "").replace(/\D/g, "");
    if (d.startsWith("00")) d = d.slice(2);
    if (d.startsWith("0")) d = "92" + d.slice(1);
    return d;
}

function outreachCall(frm, method, args, msg) {
    return frappe.call({method: OUTREACH + method, args: Object.assign({account: frm.doc.name}, args || {}),
        freeze: true}).then(r => {
            if (msg) frappe.show_alert({message: msg, indicator: "green"});
            frm.reload_doc();
            return r.message;
        });
}

frappe.ui.form.on("Outreach Account", {
    refresh(frm) {
        if (frm.is_new()) return;
        const st = frm.doc.status;
        frm.dashboard.clear_headline();
        if (frm.doc.next_call_on) {
            const late = frappe.datetime.get_diff(frappe.datetime.get_today(), frm.doc.next_call_on) >= 0;
            frm.dashboard.set_headline(__("Next call: {0}", [frappe.datetime.str_to_user(frm.doc.next_call_on)]),
                late ? "red" : "blue");
        }
        if (frm.doc.mobile) {
            frm.add_custom_button(__("Call {0}", [frm.doc.mobile]), () => window.open("tel:" + frm.doc.mobile), __("Contact"));
            frm.add_custom_button(__("WhatsApp"), () => window.open("https://wa.me/" + pkMobile(frm.doc.mobile), "_blank"), __("Contact"));
        }
        frm.add_custom_button(__("Log Call"), () => {
            const d = new frappe.ui.Dialog({
                title: __("Log call: {0}", [frm.doc.organization]),
                fields: [
                    {fieldname: "outcome", label: __("Outcome"), fieldtype: "Select", reqd: 1,
                     options: [""].concat(CALL_OUTCOMES).join("\n")},
                    {fieldname: "spoke_to", label: __("Spoke to"), fieldtype: "Data"},
                    {fieldname: "next_date", label: __("Next call / call back on"), fieldtype: "Date",
                     description: __("Leave empty to let the system pick (no answer: tomorrow)")},
                    {fieldname: "notes", label: __("Notes"), fieldtype: "Small Text"},
                ],
                primary_action_label: __("Save"),
                primary_action(v) {
                    d.hide();
                    outreachCall(frm, "log_call", v, __("Call logged")).then(() => {
                        if (v.outcome === "Visit Booked") frm.trigger("schedule_visit_dialog");
                    });
                },
            });
            d.show();
        }).addClass("btn-primary");
        if (!["Not Interested", "Not a Fit", "Unsubscribed", "Opportunity Created"].includes(st)) {
            frm.add_custom_button(__("Schedule Visit"), () => frm.trigger("schedule_visit_dialog"), __("Next Step"));
            frm.add_custom_button(__("Share Company Profile"), () => {
                frappe.prompt([{fieldname: "to", label: __("Send to"), fieldtype: "Data", options: "Email",
                                default: frm.doc.email, reqd: 1}],
                    v => outreachCall(frm, "share_profile", v, __("Company profile sent")),
                    __("Email the company profile, line card and authorization letters"), __("Send"));
            }, __("Next Step"));
            frm.add_custom_button(__("Mark Prequalified"), () => {
                frappe.prompt([{fieldname: "vendor_code", label: __("Vendor code"), fieldtype: "Data"},
                               {fieldname: "notes", label: __("Registration notes"), fieldtype: "Small Text"}],
                    v => outreachCall(frm, "mark_prequalified", v, __("Marked prequalified")),
                    __("Vendor registration confirmed"), __("Save"));
            }, __("Next Step"));
        }
        if (frm.doc.opportunity) {
            frm.add_custom_button(__("Open Opportunity"), () => frappe.set_route("Form", "Opportunity", frm.doc.opportunity));
        } else if (!["Not Interested", "Not a Fit", "Unsubscribed"].includes(st)) {
            frm.add_custom_button(__("Create Opportunity"), () => {
                frappe.confirm(__("Create the ERPNext customer and Opportunity for {0}? Use this when their first inquiry arrives.",
                    [frm.doc.organization]), () => outreachCall(frm, "create_opportunity", {}, __("Opportunity created"))
                        .then(name => name && frappe.set_route("Form", "Opportunity", name)));
            }, __("Next Step"));
        }
    },
    schedule_visit_dialog(frm) {
        frappe.prompt([
            {fieldname: "visit_on", label: __("Visit date and time"), fieldtype: "Datetime", reqd: 1},
            {fieldname: "place", label: __("Place (plant / office, city)"), fieldtype: "Data"},
            {fieldname: "attendees", label: __("Attendees (procurement and technical)"), fieldtype: "Small Text"},
        ], v => outreachCall(frm, "schedule_visit", v, __("Visit scheduled")), __("Schedule visit"), __("Save"));
    },
});
