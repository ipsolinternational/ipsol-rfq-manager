/* IPSOL Communications v0.1 — app asset, not a Client Script. */
(function () {
    "use strict";
    if (window.ipsolComms) return;
    const $ = window.jQuery;
    const API = "ipsol_comms.services.";
    const esc = (x) => $("<div>").text(String(x == null ? "" : x)).html();
    const call = async (path, args) => {
        const out = await frappe.call({ method: API + path, args: args || {} });
        return out.message;
    };
    const btn = (label, click, cls = "btn-default btn-xs") => $("<button type='button'>")
        .addClass("btn " + cls).text(__(label)).on("click", (e) => { e.preventDefault(); e.stopPropagation(); click(); });
    const alert = (message, indicator = "green") => frappe.show_alert({message: __(message), indicator}, 6);
    const text = (value) => String(value == null ? "" : value);
    const splitEmails = (value) => (text(value).match(/[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}/gi) || [])
        .map(v => v.toLowerCase());
    const unique = (arr) => [...new Set(arr.filter(Boolean))];
    const listOptions = (doctype) => (q) => frappe.db.get_link_options(doctype, q);
    const state = new Map();

    function frameWithHTML(container, html) {
        // No scripts or browser interaction in untrusted messages. Source remains
        // in the dedicated iframe; never inject received email HTML into ERPNext DOM.
        const frame = document.createElement("iframe");
        frame.className = "ipsol-email-frame";
        frame.setAttribute("sandbox", "allow-same-origin allow-popups");
        frame.setAttribute("referrerpolicy", "no-referrer");
        function setHtml(showRemote) {
            const csp = `default-src 'none'; img-src 'self' data: blob:${showRemote ? ' https:' : ''}; ` +
                        "style-src 'unsafe-inline'; font-src data:; base-uri 'none'; form-action 'none';";
            frame.srcdoc = `<!doctype html><html><head><meta charset="utf-8">` +
                `<meta http-equiv="Content-Security-Policy" content="${csp}">` +
                `<style>body{font-family:Arial,sans-serif;margin:12px;overflow-wrap:anywhere;}` +
                `table{max-width:100%;}img{max-width:100%;height:auto;}</style></head><body>` +
                text(html) + `</body></html>`;
        }
        setHtml(false);
        container.append(frame);
        container.append(btn("Show external images", () => setHtml(true)));
    }

    async function showMessage(frm, scope, supplier, item, target) {
        if (target.data("loaded")) { target.toggle(); return; }
        target.text(__("Loading formatted email..."));
        try {
            const m = await call("conversations.message", {doctype: scope, name: frm.doc.name,
                communication: item.name, supplier});
            target.empty().data("loaded", true);
            frameWithHTML(target, m.html);
            if (m.attachments && m.attachments.length) {
                const files = $("<div class='ipsol-actions'>").appendTo(target);
                m.attachments.forEach(a => {
                    if (a.file_url && /^\/(?!\/)/.test(a.file_url)) {
                        $("<a target='_blank' rel='noopener noreferrer'>")
                            .attr("href", a.file_url).text("📎 " + (a.file_name || "Attachment"))
                            .appendTo(files);
                    }
                });
            }
            if (item.unread) {
                await call("conversations.mark_seen", {doctype: scope, name: frm.doc.name,
                    communications: JSON.stringify([item.name])});
                item.unread = false;
            }
        } catch (error) {
            target.text(__("Unable to load message. Check company permissions or Email Account sync."));
        }
    }

    async function compose(frm, scope, supplier, original, mode) {
        const ctx = await call("conversations.context", {doctype: scope, name: frm.doc.name});
        const accounts = ctx.accounts || [];
        if (!accounts.length) { frappe.msgprint(__("No outgoing company Email Account is configured.")); return; }
        const myAddresses = new Set(accounts.map(x => x.email.toLowerCase()));
        let to = "", cc = "", subject = original?.subject || `${scope} ${frm.doc.name}`;
        if (mode !== "new" && original) {
            const from = splitEmails(original.sender);
            const recipients = splitEmails(original.recipients);
            if (mode === "forward") {
                to = "";
                subject = "Fwd: " + subject.replace(/^(?:re|fw|fwd):\s*/ig, "");
            } else {
                to = unique((original.sent_or_received === "Received" ? from : recipients)
                    .filter(x => !myAddresses.has(x))).join(", ");
                subject = "Re: " + subject.replace(/^(?:re|fw|fwd):\s*/ig, "");
                if (mode === "replyall") {
                    cc = unique([...(original.sent_or_received === "Received" ? recipients : from),
                        ...splitEmails(original.cc)].filter(x => !myAddresses.has(x) && x !== to)).join(", ");
                }
            }
        }
        // Never guess the customer address from the sales manager's internal CRM forward.
        if (scope === "Opportunity" && original?.is_internal && mode !== "forward") {
            to = "";
        }
        const account = accounts[0];
        const subjectBase = subject;
        const attachments = [];
        let quoted = "";
        if (original && mode !== "new") {
            try {
                const source = await call("conversations.message", {
                    doctype:scope,name:frm.doc.name,communication:original.name,supplier
                });
                quoted = `<p><br></p><blockquote style="border-left:2px solid #ccd7e2;padding-left:12px">` +
                    `<p>On ${esc(original.communication_date||original.creation||"")}, ` +
                    `${esc(original.sender||"")} wrote:</p>${source.html||""}</blockquote>`;
            } catch(e) { quoted = ""; }
        }
        const dlg = new frappe.ui.Dialog({
            title: __(mode === "new" ? "Compose Email" : mode === "replyall" ? "Reply All" : mode === "forward" ? "Forward" : "Reply"),
            size: "extra-large",
            fields: [
                {fieldtype:"Select", fieldname:"sender", label:__("From"), reqd:1,
                 options: accounts.map(x => x.email).join("\n"), default:account.email},
                {fieldtype:"Data", fieldname:"to", label:__("To"), reqd:1, default:to},
                {fieldtype:"Data", fieldname:"cc", label:__("CC"), default:cc},
                {fieldtype:"Data", fieldname:"subject", label:__("Subject"), reqd:1, default:subjectBase},
                {fieldtype:"Text Editor", fieldname:"body_html", label:__("Email body"),
                 default: "<p></p>" + (account.signature ? "<br>" + account.signature : "") + quoted},
                {fieldtype:"HTML", fieldname:"attachment_area"},
            ],
            primary_action_label: __("Queue Email"),
            primary_action: async (values) => {
                if (!text(values.body_html).trim()) { frappe.msgprint(__("Enter an email message.")); return; }
                dlg.disable_primary_action();
                try {
                    const out = await call("dispatch.send_conversation", {
                        doctype:scope, name:frm.doc.name, sender:values.sender, to:values.to,
                        cc:values.cc, subject:values.subject, body_html:values.body_html,
                        reply_to_communication: original?.name || "", supplier,
                        attachments:JSON.stringify(attachments),
                    });
                    dlg.hide();
                    alert("Email added to controlled sending queue.");
                    setTimeout(() => reload(frm, scope), 250);
                } catch (e) { frappe.msgprint(__("Could not queue email. Review addresses and permissions.")); }
                finally { dlg.enable_primary_action(); }
            },
        });
        dlg.show();
        const area = dlg.fields_dict.attachment_area.$wrapper;
        const files = $("<div class='ipsol-muted'>").appendTo(area);
        btn("Add attachments", () => {
            if (!frappe.ui.FileUploader) { frappe.msgprint(__("File uploader is unavailable")); return; }
            new frappe.ui.FileUploader({
                doctype:frm.doc.doctype, docname:frm.doc.name, allow_multiple:true,
                on_success:file => {
                    if (file?.name && !attachments.includes(file.name)) attachments.push(file.name);
                    files.text(attachments.length + " attachment(s) selected");
                }
            });
        }, "btn-default btn-sm").prependTo(area);
        dlg.fields_dict.sender.df.onchange = () => {
            const current = accounts.find(x => x.email === dlg.get_value("sender"));
            if (current && current.signature && !dlg.get_value("body_html"))
                dlg.set_value("body_html", "<p></p>" + current.signature);
        };
        dlg.fields_dict.sender.refresh();
    }

    async function messageList(frm, scope, supplier, holder, section=null) {
        const rows = await call("conversations.headers", {doctype:scope, name:frm.doc.name,
            supplier, section, start:0, page_length:40});
        holder.empty();
        async function addRows(data) {
            for (const m of data) {
                const card = $("<div class='ipsol-email'>").appendTo(holder);
                const top = $("<div class='ipsol-top'>").appendTo(card);
                $("<div>").append($("<strong>").text(m.sender_full_name || m.sender || "Unknown"))
                    .append($("<div class='ipsol-muted'>").text(`${m.subject || "(No subject)"} · ${m.communication_date || m.creation || ""}`))
                    .appendTo(top);
                if (m.unread) $("<span class='ipsol-unread'>").text(__("NEW")).appendTo(top);
                const actions = $("<div class='ipsol-actions'>").appendTo(card);
                btn("Read formatted email", () => showMessage(frm,scope,supplier,m,body)).appendTo(actions);
                btn("Reply", () => compose(frm,scope,supplier,m,"reply")).appendTo(actions);
                btn("Reply All", () => compose(frm,scope,supplier,m,"replyall")).appendTo(actions);
                btn("Forward", () => compose(frm,scope,supplier,m,"forward")).appendTo(actions);
                btn(m.action_status === "Needs Reply" ? "Mark Answered" : "Needs Reply", async () => {
                    const status = m.action_status === "Needs Reply" ? "Replied" : "Needs Reply";
                    await call("conversations.set_team_action", {doctype:scope, name:frm.doc.name,
                        supplier, communication:m.name, status});
                    m.action_status = status; alert("Team action status updated");
                }).appendTo(actions);
                const body = $("<div>").appendTo(card);
            }
        }
        await addRows(rows.rows || []);
        if (rows.next !== null && rows.next !== undefined) {
            let next = rows.next;
            const loadBtn = btn("Load older emails", async () => {
                const part = await call("conversations.headers", {doctype:scope,name:frm.doc.name,
                    supplier,section,start:next,page_length:40});
                await addRows(part.rows || []);
                next = part.next;
                if (next == null) loadBtn.remove();
            }, "btn-default btn-sm").appendTo(holder);
        }
        if (!rows.total) $("<p class='ipsol-muted'>").text(__("No linked emails. Search or link a message for review.")).appendTo(holder);
    }

    async function classifySupplier(frm, supplier) {
        const data = await call("suppliers.supplier_classification", {rfq:frm.doc.name,supplier});
        const current = data.groups || [];
        const dlg = new frappe.ui.Dialog({
            title: __("Supplier Classification: ") + supplier, size:"large",
            fields:[
                {fieldtype:"Link",fieldname:"primary",label:__("Primary Supplier Group"),
                 options:"Supplier Group",reqd:1,default:current[0]},
                {fieldtype:"MultiSelectList",fieldname:"additional",label:__("Additional Supplier Groups"),
                 get_data:listOptions("Supplier Group"),default:current.slice(1)},
                {fieldtype:"Select",fieldname:"verification",label:__("Verification"),
                 options:"Unverified\nVerified\nPreferred\nBlocked",default:data.verification||"Unverified"},
                {fieldtype:"Select",fieldname:"business_type",label:__("Business Classification"),
                 options:"\nManufacturer\nTrader\nStockist\nManufacturer & Trader",default:data.business_type||""},
                {fieldtype:"Small Text",fieldname:"notes",label:__("Product Capabilities"),default:data.notes||""},
                {fieldtype:"Small Text",fieldname:"reason",label:__("Reason for change"),reqd:1},
            ],primary_action_label:__("Save Classification"),
            primary_action:async(v)=>{
                const groups=unique([v.primary,...(v.additional||[]).map(x=>typeof x==="object"?x.value:x)]);
                try { await call("suppliers.set_classification", {rfq:frm.doc.name,supplier,groups:JSON.stringify(groups),
                    verification:v.verification,business_type:v.business_type,notes:v.notes,reason:v.reason});
                    dlg.hide();alert("Supplier classification saved"); }
                catch(e){ frappe.msgprint(__("Could not update supplier classification.")); }
            }
        }); dlg.show();
    }

    function changeSupplierStatus(frm, supplier, targetStatus) {
        frappe.prompt([{fieldname:"status",fieldtype:"Select",reqd:1,
            label:__("Supplier Response Status"), default:targetStatus || "Awaiting Reply",
            options:"Awaiting Reply\nWill Quote\nQuotation Received\nTechnical Clarification\nNo Stock\nNo Quote\nNot Our Product\nInvalid Email\nDiscontinued Product\nDo Not Contact"}],
            async (v)=>{
                try {
                    const result=await call("suppliers.set_response", {rfq:frm.doc.name,supplier,status:v.status});
                    alert("Supplier response updated");
                    if(result.supplier_quotation) {
                        frappe.msgprint({title:__("Supplier Quotation"),
                            message:`Draft ready: <a href='/app/supplier-quotation/${encodeURIComponent(result.supplier_quotation)}'>${esc(result.supplier_quotation)}</a>`});
                    }
                    reload(frm,"Request for Quotation");
                } catch(e){ frappe.msgprint(__("Could not save supplier status or create quotation.")); }
            },__("Supplier Response"),__("Save"));
    }

    function kpi(holder, value, label) {
        $("<div class='ipsol-kpi'>").append($("<strong>").text(value))
            .append($("<div class='ipsol-muted'>").text(__(label))).appendTo(holder);
    }

    function shell(frm, fieldName) {
        const field=frm.fields_dict[fieldName];
        if (!field || frm.is_new()) return null;
        const root=field.$wrapper || $(field.wrapper);
        root.addClass("ipsol-comms");
        return root;
    }

    async function renderCustomer(frm) {
        const root=shell(frm,"custom_customer_email_threads"); if (!root) return;
        const ticket=frm.doc.name;
        root.empty().append($("<p class='ipsol-muted'>").text(__("Loading customer conversations...")));
        try {
            const summary=await call("conversations.customer_summary",{opportunity:ticket});
            if(frm.doc.name!==ticket) return;
            root.empty();
            const top=$("<div class='ipsol-top'>").appendTo(root);
            $("<h4>").text(__("Customer Conversation")).appendTo(top);
            const actions=$("<div class='ipsol-actions'>").appendTo(top);
            btn("Compose",()=>compose(frm,"Opportunity",null,null,"new"),"btn-primary btn-sm").appendTo(actions);
            btn("Refresh",()=>renderCustomer(frm),"btn-default btn-sm").appendTo(actions);
            btn("Search & Link",()=>searchAndLink(frm,"Opportunity"),"btn-default btn-sm").appendTo(actions);
            const kpis=$("<div class='ipsol-kpis'>").appendTo(root);
            kpi(kpis,summary.customer_received,"Customer replies");
            kpi(kpis,summary.unread,"My unread");
            kpi(kpis,summary.needs_reply,"Needs team reply");
            kpi(kpis,summary.internal,"Internal emails");
            const box=$("<div class='ipsol-info'>").appendTo(root);
            box.text(__("Customer replies, internal forwards and unrelated supplier messages remain separately identified. Company and RFQ matching are enforced server-side."));
            for (const [section,caption] of [["customer","Customer Email Threads"],["internal","Internal Team Email Threads"]]) {
                const tile=$("<details class='ipsol-tile'>").prop("open",section==="customer").appendTo(root);
                $("<summary>").append($("<strong>").text(__(caption))).appendTo(tile);
                const list=$("<div class='ipsol-detail'>").appendTo(tile);
                let loaded=false;
                const load=async()=>{if(loaded)return;loaded=true;await messageList(frm,"Opportunity",null,list,section);};
                tile.on("toggle",()=>{if(tile.prop("open"))load();});
                if(section==="customer")await load();
            }
        }catch(err){root.empty().text(__("Unable to load Customer Conversation. Check Email Account configuration and permissions."));}
    }

    async function dispatchMonitor(frm) {
        const data=await call("dispatch.dispatch_summary",{rfq:frm.doc.name});
        const d=new frappe.ui.Dialog({title:__("RFQ Email Dispatch — ")+frm.doc.name,size:"extra-large",
            fields:[{fieldtype:"HTML",fieldname:"monitor"}]});
        d.show();
        const area=d.fields_dict.monitor.$wrapper.addClass("ipsol-comms").empty();
        $("<p class='ipsol-info'>").text(data.sending_enabled
            ? `Controlled sending enabled: ${data.rfq_limit}/hour RFQ and ${data.domain_limit}/hour application domain limits.`
            : "Email dispatch is PAUSED in IPSOL Comms Settings. Submitting an RFQ only creates pending invitations.")
            .appendTo(area);
        const kpis=$("<div class='ipsol-kpis'>").appendTo(area);
        Object.entries(data.counts||{}).forEach(([name,count])=>kpi(kpis,count,name));
        const table=$("<table class='table table-bordered'>").appendTo(area);
        const head=$("<thead><tr><th>Supplier</th><th>Stage</th><th>Status</th><th>Recipient</th><th>Sent at</th></tr></thead>").appendTo(table);
        const body=$("<tbody>").appendTo(table);
        for(const row of data.rows||[]){
            const tr=$("<tr>").appendTo(body);
            for(const cell of [row.supplier||"",row.stage||"",row.state||"",row.to_email||"",row.sent_at||""]){
                $("<td>").text(String(cell)).appendTo(tr);
            }
            if(row.last_error) $("<tr>").append($("<td colspan='5' class='text-muted'>").text(
                "Error: " + row.last_error)).appendTo(body);
        }
        if(!(data.rows||[]).length) $("<p class='ipsol-muted'>").text(
            "No app-controlled RFQ invitations have been created yet.").appendTo(area);
        return d;
    }

    async function renderRFQ(frm) {
        const root=shell(frm,"custom_supplier_email_threads"); if(!root)return;
        const ticket=frm.doc.name;
        root.empty().append($("<p class='ipsol-muted'>").text(__("Loading supplier conversation summaries...")));
        try {
            const [summary,deliveries]=await Promise.all([
                call("conversations.supplier_tiles", {rfq:ticket}),
                call("dispatch.dispatch_summary",{rfq:ticket})
            ]);
            if(frm.doc.name!==ticket)return;
            root.empty();
            const top=$("<div class='ipsol-top'>").appendTo(root);
            $("<h4>").text(__("Supplier Conversations")).appendTo(top);
            const actions=$("<div class='ipsol-actions'>").appendTo(top);
            btn("Refresh",()=>renderRFQ(frm),"btn-default btn-sm").appendTo(actions);
            btn("Email Dispatch Status",()=>dispatchMonitor(frm),"btn-default btn-sm").appendTo(actions);
            btn("Search & Link",()=>searchAndLink(frm,"Request for Quotation"),"btn-default btn-sm").appendTo(actions);
            btn("Possible Replies",()=>possibleReplies(frm),"btn-default btn-sm").appendTo(actions);
            const kpis=$("<div class='ipsol-kpis'>").appendTo(root);
            kpi(kpis,summary.counts.suppliers,"Suppliers on RFQ");
            kpi(kpis,summary.counts.responded,"Suppliers replied");
            kpi(kpis,summary.counts.reply_emails,"Supplier reply emails");
            kpi(kpis,summary.counts.unread,"My unread");
            kpi(kpis,summary.counts.quotations,"Supplier quotations");
            kpi(kpis,summary.counts.unmatched||0,"Unmatched for review");
            kpi(kpis,deliveries.counts.Sent||0,"Emails sent");
            kpi(kpis,deliveries.counts.Pending||0,"Emails pending");
            kpi(kpis,deliveries.counts.Error||0,"Sending errors");
            const info=$("<div class='ipsol-info'>").appendTo(root);
            info.text(__("Zero-reply suppliers receive only Day 3 / Day 7 reminders, maximum two. Sending quota: 120 RFQ recipient attempts/hour and 180 app-controlled domain attempts/hour."));
            if(!summary.tiles.length){$("<p>").text(__("No suppliers selected. Use Fetch Suppliers before submitting.")) .appendTo(root);return;}
            const tiles = summary.tiles || [];
            let visible = 0;
            const renderBatch = () => {
                const batch = tiles.slice(visible, visible + 40);
                visible += batch.length;
                batch.forEach(s => renderOne(s));
                moreBtn.toggle(visible < tiles.length);
            };
            function renderOne(s){
                const tile=$("<details class='ipsol-tile'>").appendTo(root);
                const head=$("<summary>").appendTo(tile);
                const line=$("<div class='ipsol-top'>").appendTo(head);
                $("<div>").append($("<strong>").text(s.supplier))
                    .append($("<div class='ipsol-muted'>").text(
                        `${s.replies} supplier reply(s) · ${s.total} total email(s) · ${s.email||""}`)).appendTo(line);
                if(s.unread)$("<span class='ipsol-unread'>").text(s.unread+" new").appendTo(line);
                $("<div class='ipsol-muted'>").text(`Status: ${s.status} · Supplier quotations: ${(s.quotations||[]).length}`)
                    .appendTo(head);
                const detail=$("<div class='ipsol-detail'>").appendTo(tile);
                const actions=$("<div class='ipsol-actions'>").appendTo(detail);
                btn("Compose",()=>compose(frm,"Request for Quotation",s.supplier,null,"new"),"btn-primary btn-xs").appendTo(actions);
                btn("Response Status",()=>changeSupplierStatus(frm,s.supplier,s.status)).appendTo(actions);
                btn("Manage Classification",()=>classifySupplier(frm,s.supplier)).appendTo(actions);
                btn("Supplier Quotations",()=>{
                    const d=new frappe.ui.Dialog({title:__("Supplier Quotations: ")+s.supplier,
                        fields:[{fieldtype:"HTML",fieldname:"items"}]});d.show();
                    const area=d.fields_dict.items.$wrapper.empty();
                    if(!(s.quotations||[]).length)area.text(__("No quotation yet. Mark Quotation Received to create a draft."));
                    (s.quotations||[]).forEach(q=>{
                        $("<div class='ipsol-email'>").append($("<a>")
                            .attr("href",`/app/supplier-quotation/${encodeURIComponent(q.name)}`)
                            .text(q.name+(q.docstatus===0?" (Draft)":" (Submitted)"))).appendTo(area);
                    });
                }).appendTo(actions);
                if((s.quotations||[]).length){
                    s.quotations.forEach(q=>{
                        const link=$("<a class='btn btn-default btn-xs'>").text(q.name);
                        link.attr("href",`/app/supplier-quotation/${encodeURIComponent(q.name)}`).appendTo(actions);
                    });
                }
                const messages=$("<div>").appendTo(detail);
                let loaded=false;
                tile.on("toggle",async()=>{
                    if(!tile.prop("open") || loaded)return;
                    loaded=true;
                    messages.text(__("Loading email headers..."));
                    await messageList(frm,"Request for Quotation",s.supplier,messages);
                });
            }
            const moreBtn = btn("Show more suppliers", renderBatch, "btn-default btn-sm").appendTo(root);
            renderBatch();
        }catch(err){root.empty().text(__("Unable to load supplier conversations. Check company permissions and app logs."));}
    }

    async function possibleReplies(frm) {
        const found = await call("conversations.possible_replies", {rfq:frm.doc.name});
        const d = new frappe.ui.Dialog({title:__("Possible Supplier Replies — Manual Review"),size:"large",
            fields:[{fieldtype:"HTML",fieldname:"rows"}]}); d.show();
        const area=d.fields_dict.rows.$wrapper.empty();
        if(!found.length) area.text(__("No unlinked recent supplier-sender emails found."));
        for(const row of found){
            const line=$("<div class='ipsol-email'>").appendTo(area);
            $("<strong>").text(row.subject||"(No subject)").appendTo(line);
            $("<div class='ipsol-muted'>").text(`${row.sender||""} · ${row.communication_date||""}`).appendTo(line);
            btn("Link to supplier",async()=>{
                await call("conversations.manual_link", {doctype:"Request for Quotation",name:frm.doc.name,
                    communication:row.name,supplier:row.supplier,action:"Included",reason:"Manually reviewed possible reply"});
                alert("Supplier email linked");d.hide();renderRFQ(frm);
            }).appendTo(line);
        }
    }

    function searchAndLink(frm,scope) {
        frappe.prompt([{fieldtype:"Data",fieldname:"term",label:__("RFQ / email subject reference"),reqd:1}],async(v)=>{
            const found=await call("conversations.candidates",{doctype:scope,name:frm.doc.name,term:v.term});
            const d=new frappe.ui.Dialog({title:__("Review Email Matching Candidates"),size:"large",
                fields:[{fieldname:"results",fieldtype:"HTML"}]}); d.show();
            const area=d.fields_dict.results.$wrapper.empty();
            if(!found.length)area.text(__("No company-matching Communications found."));
            for(const row of found){
                const line=$("<div class='ipsol-email'>").appendTo(area);
                $("<strong>").text(row.subject||"(No subject)").appendTo(line);
                $("<div class='ipsol-muted'>").text(row.sender||"").appendTo(line);
                btn("Link / Review",()=>{
                    const link=async(supplier)=>{
                        await call("conversations.manual_link",{doctype:scope,name:frm.doc.name,
                            communication:row.name,supplier,action:"Included",reason:"Manual review"});
                        alert("Email associated with conversation"); d.hide();reload(frm,scope);
                    };
                    if(scope==="Request for Quotation"){
                        frappe.prompt([{fieldtype:"Link",fieldname:"supplier",label:__("Supplier on this RFQ"),
                            options:"Supplier",reqd:1}],v=>link(v.supplier),__("Link Supplier Email"),__("Link"));
                    }else link(null);
                }).appendTo(line);
            }
        },__("Search Communications"),__("Search"));
    }

    function reload(frm,scope){
        if(frm.is_dirty())return;
        if(scope==="Opportunity")renderCustomer(frm);else renderRFQ(frm);
    }

    async function dashboard(doctype,company){
        const data=await call("dashboard.overview",{doctype,company});
        const d=new frappe.ui.Dialog({title:__(doctype+" Team Dashboard"),size:"extra-large",
            fields:[{fieldtype:"HTML",fieldname:"dashboard"}]}); d.show();
        const area=d.fields_dict.dashboard.$wrapper.addClass("ipsol-comms").empty();
        const kpis=$("<div class='ipsol-kpis'>").appendTo(area);
        Object.entries(data.counts||{}).forEach(([key,val])=>kpi(kpis,val,key.replace(/_/g," ")));
        const table=$("<table class='table table-bordered'>").appendTo(area);
        const header=$("<thead>").appendTo(table);
        $("<tr>").append($("<th>").text(__("Document"))).append($("<th>").text(__("Due date")))
            .append($("<th>").text(__("Status"))).append($("<th>").text(__("Actions"))).appendTo(header);
        const body=$("<tbody>").appendTo(table);
        for(const r of data.rows||[]){
            const tr=$("<tr>").appendTo(body);
            const href=frappe.utils.get_form_link(doctype,r.name);
            $("<td>").append($("<a>").attr("href",href).text(r.name)).appendTo(tr);
            $("<td>").text(r.due_date||r.custom_ipsol_cst_due||"").appendTo(tr);
            $("<td>").text(r.custom_ipsol_cst_status||r.status||"").appendTo(tr);
            btn("Push to Team",()=>assign(doctype,r.name)).appendTo($("<td>").appendTo(tr));
        }
    }

    function assign(doctype,name) {
        frappe.prompt([
            {fieldtype:"Link",fieldname:"user",label:__("Assign to"),options:"User",reqd:1},
            {fieldtype:"Date",fieldname:"due_date",label:__("Due date"),default:frappe.datetime.get_today(),reqd:1},
            {fieldtype:"Select",fieldname:"work_type",label:__("Assignment type"),reqd:1,
             options:doctype==="Opportunity"?"Follow Up\nCustomer Quotation\nTechnical Clarification":"Follow Up\nPrepare Comparison Sheet\nTechnical Clarification"},
            {fieldtype:"Small Text",fieldname:"message",label:__("Team instructions"),reqd:1},
        ],async(values)=>{await call("dashboard.assign_work",{doctype,name,...values});alert("Work assigned to team member");},
        __("Assign / Push to Team"),__("Assign"));
    }

    window.ipsolComms={renderCustomer,renderRFQ,dispatchMonitor,compose,dashboard,assign,changeSupplierStatus,
        classifySupplier,searchAndLink,alert,call,esc};
})();
