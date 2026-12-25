async function ipsolDefaultRfqSender(frm) {
    if (!frm.doc.company || frm.doc.docstatus !== 0 || frm.__ipsolSenderCheck) return;
    // Each company has one allowed procurement mailbox: fill it, and replace a
    // stale one left over from another company or a copied RFQ.
    frm.__ipsolSenderCheck = true;
    try {
        const result = await frappe.call({
            method: "ipsol_comms.services.dispatch.default_sender_account",
            args: {company: frm.doc.company}
        });
        if (result.message?.account && frm.doc.custom_ipsol_sender_account !== result.message.account)
            await frm.set_value("custom_ipsol_sender_account", result.message.account);
        // the company's own RFQ email template (IPSOL / NIKEON); a template picked
        // on purpose is kept, the other company's template is replaced
        const tpl = result.message?.template;
        const companyTemplates = ["IPSOL - Supplier RFQ", "NIKEON - Supplier RFQ"];
        if (tpl && frm.doc.email_template !== tpl
                && (!frm.doc.email_template || companyTemplates.includes(frm.doc.email_template)))
            await frm.set_value("email_template", tpl);
    } catch(e) {
        // A missing NIKEON outgoing account is reported again on submit;
        // never silently switch companies or use a default ERPNext sender.
    } finally {frm.__ipsolSenderCheck = false;}
}

frappe.ui.form.on("Request for Quotation", {
    company(frm) {ipsolDefaultRfqSender(frm);},
    refresh(frm) {
        if (!frm.is_new()) {
            frm.add_custom_button(__("Link to Opportunity"), () => {
                const d = new frappe.ui.Dialog({title: __("Link this RFQ to an inquiry"), fields: [
                    {fieldtype: "Link", fieldname: "opportunity", label: __("Opportunity"), options: "Opportunity", reqd: 1,
                     default: frm.doc.opportunity,
                     description: __("Same company as the RFQ. A NIKEON RFQ may also pick the IPSOL inquiry: it then goes to the linked NIKEON inquiry.")}],
                    primary_action_label: __("Link"),
                    primary_action: (v) => {
                        d.hide();
                        frappe.call({method: "ipsol_comms.services.landed_cost.link_rfq_to_opportunity",
                            args: {rfq: frm.doc.name, opportunity: v.opportunity}, freeze: true}).then(r => {
                                const m = r.message || {};
                                frappe.show_alert({message: __("Linked to {0} (case {1})", [m.opportunity, m.case_no]), indicator: "green"});
                                frm.reload_doc();
                            });
                    }});
                d.show();
            }, __("IPSOL Procurement"));
        }
        if (frm.doc.docstatus === 1 && frm.doc.opportunity && (frm.doc.company || "").startsWith("NIKEON")) {
            frappe.db.get_value("Opportunity", frm.doc.opportunity, "company").then(r => {
                if (r.message && r.message.company && r.message.company !== frm.doc.company) {
                    frm.dashboard.set_headline(__("This NIKEON RFQ is on an IPSOL inquiry: move it to the NIKEON inquiry before creating supplier quotations."));
                    frm.add_custom_button(__("Move to NIKEON inquiry"), () =>
                        frappe.call({method: "ipsol_comms.services.landed_cost.move_rfq_to_nikeon", args: {rfq: frm.doc.name},
                                     freeze: true}).then(res => {
                            const m = res.message || {};
                            frappe.show_alert({message: __("Moved to {0} (case {1})", [m.opportunity, m.case_no]), indicator: "green"});
                            frm.reload_doc();
                        })).addClass("btn-primary");
                }
            });
        }
        ipsolDefaultRfqSender(frm);
        if (!window.ipsolComms) return;
        frm.add_custom_button(__("Fetch Suppliers (Multiple Groups)"), () => ipsolFetchSuppliers(frm), __("IPSOL Procurement"));
        if (!frm.is_new()) {
            frm.add_custom_button(__("Team Dashboard"), () =>
                window.ipsolComms.dashboard("Request for Quotation",frm.doc.company), __("Management"));
            frm.add_custom_button(__("Request Comparison Sheet"), () =>
                window.ipsolComms.assign("Request for Quotation",frm.doc.name), __("Management"));
            frm.add_custom_button(__("Email Dispatch Status"), () =>
                window.ipsolComms.dispatchMonitor(frm), __("IPSOL Procurement"));
            if (!frm.is_dirty()) window.ipsolComms.renderRFQ(frm);
        }
    }
});

async function ipsolFetchSuppliers(frm) {
    if (frm.is_new()) { frappe.msgprint(__("Save the RFQ draft before selecting suppliers.")); return; }
    if (frm.doc.docstatus !== 0) { frappe.msgprint(__("Supplier selection is available on draft RFQs.")); return; }
    const regionPicks = await window.ipsolComms.call("suppliers.regions", {});
    const dlg = new frappe.ui.Dialog({title:__("Find Suppliers by Multiple Product Groups"),size:"large",
        fields:[
            {fieldtype:"HTML",fieldname:"scope_hint",options:"<p class='text-muted'>Select product groups, then regions and/or single countries (e.g. Europe + China + USA & Canada). Suppliers whose primary or secondary group matches and who are in any chosen region/country are added, without duplicates. Leave regions and countries empty for all countries.</p>"},
            {fieldtype:"MultiSelectList",fieldname:"groups",label:__("Supplier Groups — max 11"),reqd:1,
                get_data:q=>frappe.db.get_link_options("Supplier Group",q)},
            {fieldtype:"MultiSelectList",fieldname:"regions",label:__("Pick Regions — max 3 (continent, sub-region, China only, GCC only, or Whole World)"),
                get_data:q=>(regionPicks||[]).filter(r=>!q||r.toLowerCase().includes(String(q).toLowerCase())).map(r=>({value:r,description:""}))},
            {fieldtype:"Check",fieldname:"include_unknown_country",label:__("Also include suppliers with no country recorded"),default:1},
            {fieldtype:"MultiSelectList",fieldname:"countries",label:__("Single countries (optional, added to regions)"),
                get_data:q=>frappe.db.get_link_options("Country",q)},
            {fieldtype:"Select",fieldname:"business_type",label:__("Business Classification"),
                options:"\nManufacturer\nTrader\nStockist\nManufacturer & Trader"},
            {fieldtype:"Select",fieldname:"verification",label:__("Verification"),
                options:"\nVerified\nPreferred\nUnverified"},
            {fieldtype:"Check",fieldname:"with_email_only",label:__("Only suppliers with an email"),default:1},
            {fieldtype:"Int",fieldname:"wanted",label:__("How many more suppliers per region to find on the office PC (max 200)"),default:100},
        ],
        secondary_action_label:__("Ask office PC to find more"),
        secondary_action:async()=>{
            const v=dlg.get_values(true)||{};
            const groups=(v.groups||[]).map(x=>typeof x==="object"?x.value:x);
            const countries=(v.countries||[]).map(x=>typeof x==="object"?x.value:x);
            const regions=(v.regions||[]).map(x=>typeof x==="object"?x.value:x);
            if(!groups.length){frappe.msgprint(__("Select the product group first."));return;}
            if(regions.length>3){frappe.msgprint(__("Pick a maximum of 3 regions for one RFQ."));return;}
            const made=[];
            for(const g of groups){
                made.push(await window.ipsolComms.call("suppliers.request_lookup",{rfq:frm.doc.name,group:g,
                    countries:JSON.stringify(countries),regions:JSON.stringify(regions),wanted:v.wanted||100,
                    include_unknown_country:v.include_unknown_country?1:0}));
            }
            dlg.hide();
            frappe.msgprint(__("Request sent to the office PC ({0}). New suppliers with emails will appear in ERPNext; then use Find Suppliers again.",[made.join(", ")]));
        },primary_action_label:__("Fetch and Add Suppliers"),primary_action:async(v)=>{
            const groups=(v.groups||[]).map(x=>typeof x==="object"?x.value:x);
            const countries=(v.countries||[]).map(x=>typeof x==="object"?x.value:x);
            if(!groups.length || groups.length>11 || new Set(groups).size!==groups.length){
                frappe.msgprint(__("Select between 1 and 11 unique supplier groups."));return;
            }
            const regions=(v.regions||[]).map(x=>typeof x==="object"?x.value:x);
            if(regions.length>3){frappe.msgprint(__("Pick a maximum of 3 regions for one RFQ."));return;}
            if(countries.length>10 || new Set(countries).size!==countries.length){
                frappe.msgprint(__("Select no more than 10 unique single countries."));return;
            }
            try{
                const data=await window.ipsolComms.call("suppliers.fetch_suppliers",{rfq:frm.doc.name,
                    groups:JSON.stringify(groups),countries:JSON.stringify(countries),
                    business_type:v.business_type,verification:v.verification,with_email_only:v.with_email_only?1:0,
                    regions:JSON.stringify(regions),include_unknown_country:v.include_unknown_country?1:0});
                const known=new Set((frm.doc.suppliers||[]).map(x=>x.supplier));
                let added=0;
                for(const s of data){
                    if(known.has(s.supplier))continue;
                    const row=frm.add_child("suppliers");
                    row.supplier=s.supplier;
                    row.supplier_name=s.supplier_name;
                    row.email_id=s.email_id;
                    row.contact=s.contact;
                    row.send_email=s.send_email;
                    known.add(s.supplier);added++;
                }
                frm.refresh_field("suppliers");
                dlg.hide();
                frappe.msgprint(__("Added {0} suppliers (duplicates skipped). Review selections and outgoing sender before saving/submitting.",[added]));
            }catch(e){frappe.msgprint(__("Cannot fetch suppliers. Verify selected groups, permissions and supplier classification."));}
        }
    }); dlg.show();
}
