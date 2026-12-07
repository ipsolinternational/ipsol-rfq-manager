/* IPSOL Communications v0.2 — app asset, not a Client Script. */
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

    // Start company-scoped historical matching whenever a document is opened.
    // Matching runs on the server's background worker; users should never need
    // to manually search a reference or press an import button.
    function autoSync(frm, doctype) {
        const name = frm.doc.name;
        const key = `${doctype}:${name}`;
        const last = state.get(key) || 0;
        if (Date.now() - last < 300000) return;
        state.set(key, Date.now());
        call("matching.request_backfill", {doctype, name}).catch(() => state.delete(key));
    }

    // One realtime listener per Desk browser tab. New matched emails update
    // dashboards and supplier ordering automatically without a page reload.
    // Never discard an email a user currently has expanded and is reading.
    if (frappe.realtime?.on) {
        let refreshTimer = null;
        frappe.realtime.on("ipsol_comms_counter_update", (event) => {
            const frm=window.cur_frm;
            if (!frm || frm.is_new() || frm.is_dirty() || event?.doctype!==frm.doc.doctype) return;
            if (!(["Opportunity","Request for Quotation"].includes(frm.doc.doctype))) return;
            if (refreshTimer) clearTimeout(refreshTimer);
            refreshTimer = setTimeout(() => {
                refreshTimer=null;
                const field=frm.doc.doctype==="Opportunity" ?
                    "custom_customer_email_threads" : "custom_supplier_email_threads";
                const root=frm.fields_dict[field]?.$wrapper;
                if (!root) return;
                if (root.find(".ipsol-tile[open] .ipsol-email-frame").length) {
                    let notice=root.children(".ipsol-update-notice");
                    if (!notice.length) notice=$("<div class='ipsol-update-notice ipsol-info'>")
                        .prependTo(root);
                    notice.empty().append($("<span>").text(__("A conversation update is available.")))
                        .append(btn("Refresh conversations", () => {
                            if (frm.doc.doctype==="Opportunity") renderCustomer(frm);
                            else renderRFQ(frm);
                        }));
                    return;
                }
                if (frm.doc.doctype==="Opportunity") renderCustomer(frm);
                else renderRFQ(frm);
            }, 1800);
        });
    }

    function latestBody(html) {
        // Template contents remain inert while we locate quote boundaries.
        const template = document.createElement("template");
        template.innerHTML = html || "";
        const root = template.content;
        let trimmed = false;
        for (const el of root.querySelectorAll("blockquote,.gmail_quote,.gmail_extra,.yahoo_quoted,.protonmail_quote,[type=cite]")) {
            el.remove();
            trimmed = true;
        }
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
            const node = walker.currentNode;
            const marker = /(?:^|\n)\s*(?:On [^\n]{4,250} wrote:|[-–— ]{2,}Original Message[-–— ]{2,}|Begin forwarded message:)/im.exec(node.data);
            const header = node.parentElement?.closest("#divRplyFwdMsg,.moz-cite-prefix");
            if (!marker && !header) continue;
            const tail = document.createRange();
            tail.selectNodeContents(root);
            if (header) tail.setStartBefore(header);
            else tail.setStart(node, marker.index);
            tail.deleteContents();
            trimmed = true;
            break;
        }
        return {html:template.innerHTML, trimmed};
    }

    function frameWithHTML(container, html, latestFirst) {
        // No scripts or browser interaction in untrusted messages. Source remains
        // in the dedicated iframe; never inject received email HTML into ERPNext DOM.
        const frame = document.createElement("iframe");
        frame.className = "ipsol-email-frame";
        frame.setAttribute("sandbox", "allow-same-origin allow-popups");
        frame.setAttribute("referrerpolicy", "no-referrer");
        const latest = latestBody(html);
        let compact = latestFirst && latest.trimmed;
        let remote = false;
        frame.title = __("Formatted email");
        frame.addEventListener("load", () => {
            const body = frame.contentDocument?.body;
            if (body) frame.style.height = Math.min(650, Math.max(45, body.scrollHeight + 24)) + "px";
        });
        function setHtml() {
            const showRemote = remote;
            const csp = `default-src 'none'; img-src 'self' data: blob:${showRemote ? ' https:' : ''}; ` +
                        "style-src 'unsafe-inline'; font-src data:; base-uri 'none'; form-action 'none';";
            frame.srcdoc = `<!doctype html><html><head><meta charset="utf-8">` +
                `<meta http-equiv="Content-Security-Policy" content="${csp}">` +
                `<style>body{font-family:Arial,sans-serif;margin:12px;overflow-wrap:anywhere;}` +
                `table{max-width:100%;}img{max-width:100%;height:auto;}</style></head><body>` +
                text(compact ? latest.html : html) + `</body></html>`;
        }
        container.append(frame);
        setHtml();
        const controls = $("<div class='ipsol-actions'>").appendTo(container);
        if (latest.trimmed) {
            const toggle = btn(compact ? "Show Full Thread" : "Show Latest Only", () => {
                compact = !compact;
                toggle.text(__(compact ? "Show Full Thread" : "Show Latest Only"));
                setHtml();
            }).appendTo(controls);
        }
        if (/<img\b/i.test(html)) {
            const images = btn("Show external images", () => {
                remote = !remote;
                images.text(__(remote ? "Hide external images" : "Show external images"));
                setHtml();
            }).appendTo(controls);
        }
    }

    async function showMessage(frm, scope, supplier, item, target) {
        if (target.data("loaded") || target.data("loading")) return;
        target.data("loading", true);
        target.text(__("Loading formatted email..."));
        try {
            const m = await call("conversations.message", {doctype: scope, name: frm.doc.name,
                communication: item.name, supplier, section:item.forwarded_copy ? "customer" : null});
            target.empty().data("loaded", true);
            frameWithHTML(target, m.html, true);
            if (item.forwarded_copy && m.sender) {
                target.closest(".ipsol-email").find(".ipsol-mail-from").text(m.sender);
            }
            if (m.attachments && m.attachments.length) {
                const drawer = $("<details class='ipsol-attachments'>").appendTo(target);
                $("<summary>").text(__("Attachments") + " (" + m.attachments.length + ")").appendTo(drawer);
                const files = $("<div class='ipsol-actions'>").appendTo(drawer);
                m.attachments.forEach(a => {
                    if (a.file_url && /^\/(?!\/)/.test(a.file_url)) {
                        $("<a target='_blank' rel='noopener noreferrer'>")
                            .attr("href", a.file_url).text("📎 " + (a.file_name || "Attachment"))
                            .appendTo(files);
                    }
                });
            }
            if (item.unread && target[0].isConnected && target.closest(".ipsol-tile").prop("open")) {
                await call("conversations.mark_seen", {doctype: scope, name: frm.doc.name,
                    communications: JSON.stringify([item.name])});
                item.unread = false;
                target.closest(".ipsol-email").find(".ipsol-unread").remove();
                const badge = target.closest(".ipsol-tile").find(".ipsol-new-count").first();
                if (badge.length) {
                    const remaining = Math.max(0, Number(badge.data("count")) - 1);
                    badge.data("count", remaining).text(remaining + " new / unread")
                        .toggleClass("ipsol-has-unread", remaining > 0);
                }
            }
        } catch (error) {
            target.removeData("loaded").empty().append(btn("Retry loading email", () =>
                showMessage(frm, scope, supplier, item, target)));
        } finally {
            target.removeData("loading");
        }
    }

    async function compose(frm, scope, supplier, original, mode) {
        const ctx = await call("conversations.context", {doctype: scope, name: frm.doc.name});
        const accounts = ctx.accounts || [];
        if (!accounts.length) { frappe.msgprint(__("No outgoing company Email Account is configured.")); return; }
        const myAddresses = new Set(accounts.map(x => x.email.toLowerCase()));
        const ref = scope === "Opportunity" ? frm.doc.custom_customer_rfq_number : frm.doc.custom_internal_rfq_no;
        let to = "", cc = "", subject = original?.subject || (ref ? `RFQ # ${ref}` : `${scope} ${frm.doc.name}`);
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
        if (mode === "new") {
            const row = (frm.doc.suppliers || []).find(r => r.supplier === supplier);
            to = scope === "Opportunity" ? (frm.doc.contact_email || "") : (row?.email_id || "");
        }
        const account = accounts[0];
        const subjectBase = subject;
        const attachments = [];
        const docName = frm.doc.name;
        async function quoteMessage(row, latestOnly) {
            const source = await call("conversations.message", {doctype:scope, name:docName,
                communication:row.name, supplier, section:row.forwarded_copy ? "customer" : null});
            const body = latestOnly ? latestBody(source.html).html : source.html;
            return `<blockquote><p>${esc(row.communication_date || row.creation || "")} · ${esc(source.sender || row.sender)}<br>${esc(row.subject)}</p>${body || ""}</blockquote>`;
        }
        async function threadHistory() {
            const section = scope === "Opportunity" ? (original?.is_internal && !original.forwarded_copy ?
                "internal" : "customer") : supplier ? null : "internal";
            const parts = [];
            const ids = new Set();
            let start = 0;
            do {
                const page = await call("conversations.headers", {doctype:scope, name:docName,
                    supplier, section, start, page_length:40});
                for (const row of page.rows) {
                    if (ids.has(row.name)) continue;
                    if (section !== "internal" && row.is_internal && !row.forwarded_copy) continue;
                    ids.add(row.name);
                    parts.push(await quoteMessage(row, true));
                }
                start = page.next;
            } while (start != null);
            return parts.join("");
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
                 default: ""},
                {fieldtype:"Check", fieldname:"include_signature", label:__("Include signature"), default:1},
                {fieldtype:"Select", fieldname:"history", label:__("Include in email"),
                    options:[__("No history"), ...(original ? [__("Selected email with its thread")] : []),
                        __("Entire conversation")].join("\n"),
                    default:original ? __("Selected email with its thread") : __("No history")},
                {fieldtype:"HTML", fieldname:"attachment_area"},
            ],
            primary_action_label: __("Queue Email"),
            primary_action: async (values) => {
                if (!text(values.body_html).trim()) { frappe.msgprint(__("Enter an email message.")); return; }
                dlg.disable_primary_action();
                try {
                    const selected = accounts.find(a => a.email === values.sender);
                    let content = values.body_html;
                    if (values.include_signature && selected?.signature) content += "<br>" + selected.signature;
                    if (values.history === __("Entire conversation")) content += await threadHistory();
                    else if (values.history === __("Selected email with its thread")) content += await quoteMessage(original, false);
                    await call("dispatch.send_conversation", {
                        doctype:scope, name:docName, sender:values.sender, to:values.to,
                        cc:values.cc, subject:values.subject, body_html:content,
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

    }

    async function messageList(frm, scope, supplier, holder, section=null, prefetched=null) {
        const rows = prefetched || await call("conversations.headers", {doctype:scope, name:frm.doc.name,
            supplier, section, start:0, page_length:40});
        holder.empty();
        const thread = $("<section class='ipsol-thread'>").appendTo(holder);
        const bar = $("<header class='ipsol-thread-bar'>").appendTo(thread);
        const caption = supplier || (section === "internal" ? __("Internal team") :
            frm.doc.customer_name || frm.doc.party_name || __("Customer"));
        $("<strong>").text(caption).appendTo(bar);
        $("<span>").text(rows.total + " " + __("messages")).appendTo(bar);
        const order = $("<select>").attr("aria-label", __("Message order")).appendTo(bar);
        for (const [value, label] of [["desc","Newest first"],["asc","Oldest first"]])
            $("<option>").val(value).text(__(label)).appendTo(order);
        const stream = $("<div class='ipsol-thread-stream'>").appendTo(thread);
        order.on("change", () => {
            const nodes = stream.children().get().reverse();
            stream.append(nodes);
        });
        let firstMessage = true;
        async function addRows(data) {
            for (const m of data) {
                const card = $("<details class='ipsol-email ipsol-thread-message'>");
                if (order.val() === "asc") stream.prepend(card);
                else stream.append(card);
                const head = $("<summary class='ipsol-thread-row'>").appendTo(card);
                const sender = m.forwarded_copy ? __("Extracted customer inquiry") :
                    m.sender_full_name || m.sender || __("Unknown sender");
                const kind = section === "internal" ? "internal" :
                    m.sent_or_received === "Sent" ? "sent" : supplier ? "supplier" : "customer";
                const labels = {internal:"Internal team", sent:"Outgoing email",
                    supplier:"Supplier email", customer:"Customer email"};
                card.addClass("ipsol-kind-" + kind);
                const title = $("<span class='ipsol-thread-title'>").appendTo(head);
                $("<small class='ipsol-type-label'>").text(__(m.forwarded_copy ?
                    "Extracted customer inquiry" : labels[kind])).appendTo(title);
                $("<strong>").text(m.subject || __("(No subject)")).appendTo(title);
                const envelope = m.forwarded_copy ? sender : [
                    __("From") + ": " + (m.sender || sender),
                    m.recipients && __("To") + ": " + m.recipients
                ].filter(Boolean).join("  ·  ");
                $("<span class='ipsol-address-line'>").text(envelope).appendTo(title);
                const stamp = $("<span class='ipsol-thread-stamp'>").appendTo(head);
                $("<span>").text(m.communication_date || m.creation || "").appendTo(stamp);
                $("<small>").text(m.is_intake ? __("Opportunity creation email") :
                    m.forwarded_copy ? __("Extracted Customer Inquiry") : __(m.sent_or_received || "")).appendTo(stamp);
                if (m.unread) $("<span class='ipsol-unread'>").text(__("NEW")).appendTo(stamp);
                if (m.has_attachment) $("<small>").text(__("Attachment")).appendTo(stamp);
                const read = $("<span class='ipsol-thread-read'>").text(__("Read Email")).appendTo(head);
                const detail = $("<div class='ipsol-thread-detail'>").appendTo(card);
                const meta = $("<details class='ipsol-envelope'>").appendTo(detail);
                $("<summary>").text(__("Message details")).appendTo(meta);
                for (const [label, value] of [["From", m.forwarded_copy ? "" : m.sender],
                    ["To", m.forwarded_copy ? "" : m.recipients], ["CC", m.forwarded_copy ? "" : m.cc],
                    ["Date & Time", m.communication_date || m.creation]]) {
                    const line = $("<div>").appendTo(meta);
                    $("<strong>").text(__(label) + ": ").appendTo(line);
                    $("<span>").toggleClass("ipsol-mail-from", label === "From").text(value || "—").appendTo(line);
                }
                if (m.match_reason) $("<small class='ipsol-muted'>").text(m.match_reason).appendTo(meta);
                const actions = $("<div class='ipsol-actions'>").appendTo(detail);
                // A forwarded CRM email is FROM an internal employee. Avoid
                // replying to that employee while pretending it is customer.
                if (!m.forwarded_copy) {
                    btn("Reply", () => compose(frm,scope,supplier,m,"reply")).appendTo(actions);
                    btn("Reply All", () => compose(frm,scope,supplier,m,"replyall")).appendTo(actions);
                }
                btn("Forward", () => compose(frm,scope,supplier,m,"forward")).appendTo(actions);
                btn("Unlink Email", () => {
                    frappe.confirm(__("Remove this email from this conversation? The original email will remain in ERPNext and you can restore it later."),
                        async () => {
                            try {
                                await call("conversations.manual_link", {doctype:scope,
                                    name:frm.doc.name,communication:m.name,action:"Excluded",
                                    reason:"Removed by employee after review"});
                                alert("Email unlinked; original Communication preserved.");
                                reload(frm,scope);
                            } catch(err) { frappe.msgprint(__("Could not unlink the email.")); }
                        });
                }).appendTo(actions);
                const teamAction = btn(m.action_status === "Needs Reply" ? "Mark Answered" : "Needs Reply", async () => {
                    const status = m.action_status === "Needs Reply" ? "Replied" : "Needs Reply";
                    await call("conversations.set_team_action", {doctype:scope, name:frm.doc.name,
                        supplier, communication:m.name, status});
                    m.action_status = status;
                    teamAction.text(__(status === "Needs Reply" ? "Mark Answered" : "Needs Reply"));
                    alert("Team action status updated");
                }).appendTo(actions);
                const body = $("<div class='ipsol-mail-body'>").prependTo(detail);
                card.on("toggle", () => {
                    read.text(card.prop("open") ? __("Collapse") : __("Read Email"));
                    if (card.prop("open")) showMessage(frm, scope, supplier, m, body);
                });
                if (firstMessage) {
                    firstMessage = false;
                    card.prop("open", true);
                }
            }
        }
        await addRows(rows.rows || []);
        if (rows.next !== null && rows.next !== undefined) {
            let next = rows.next;
            const sentinel = $("<div class='ipsol-muted'>");
            const placeSentinel = () => {
                if (order.val() === "asc") stream.before(sentinel);
                else stream.after(sentinel);
            };
            placeSentinel();
            order.on("change", () => { if (next != null) placeSentinel(); });
            let loading = false;
            const observer = new IntersectionObserver(async ([entry]) => {
                if (!entry.isIntersecting || loading || next == null) return;
                loading = true;
                observer.unobserve(sentinel[0]);
                sentinel.text(__("Loading older emails…"));
                try {
                    const part = await call("conversations.headers", {doctype:scope, name:frm.doc.name,
                        supplier, section, start:next, page_length:40});
                    await addRows(part.rows || []);
                    next = part.next;
                    sentinel.empty();
                    if (next == null) sentinel.remove();
                    else observer.observe(sentinel[0]);
                } catch {
                    sentinel.empty().append(btn("Retry older emails", () => observer.observe(sentinel[0])));
                } finally {
                    loading = false;
                }
            }, {rootMargin:"250px"});
            observer.observe(sentinel[0]);
        }
        if (!rows.total) $("<p class='ipsol-muted'>").text(
            __("No linked emails yet. Reference and email-thread matching is running in the background.")
        ).appendTo(holder);
    }

    async function classifySupplier(frm, supplier) {
        const data = await call("suppliers.supplier_classification", {rfq:frm.doc.name,supplier});
        const current = data.groups || [];
        const dlg = new frappe.ui.Dialog({
            title: __("Supplier Classification: ") + supplier, size:"large",
            fields:[
                {fieldtype:"Link",fieldname:"primary",label:__("Primary Supplier Group"),
                 options:"Supplier Group",reqd:1,default:current[0]},
                {fieldtype:"MultiSelectList",fieldname:"additional",label:__("Additional Supplier Groups — max 10"),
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
                if (groups.length > 11) { frappe.msgprint(__("Maximum 10 additional supplier groups.")); return; }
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

    async function restoreUnlinked(frm, scope) {
        let entries;
        try { entries = await call("conversations.excluded_headers", {doctype:scope, name:frm.doc.name}); }
        catch (e) { frappe.msgprint(__("Cannot list unlinked emails.")); return; }
        const dlg = new frappe.ui.Dialog({title:__("Restore Unlinked Emails"),size:"large",
            fields:[{fieldtype:"HTML",fieldname:"entries"}]});
        dlg.show();
        const area=dlg.fields_dict.entries.$wrapper.empty();
        if(!entries.length) { area.text(__("No manually unlinked emails on this document.")); return; }
        for (const entry of entries) {
            const line=$("<div class='ipsol-email'>").appendTo(area);
            $("<strong>").text(entry.subject||"(No subject)").appendTo(line);
            $("<div class='ipsol-muted'>").text(`${entry.sender||""} · ${entry.communication_date||""}`).appendTo(line);
            btn("Restore Email", ()=> {
                const doRestore=async (supplier=null)=> {
                    try {
                        await call("conversations.manual_link",{doctype:scope,name:frm.doc.name,
                            communication:entry.name,action:"Included",supplier,
                            reason:"Restored by employee after review"});
                        dlg.hide();alert("Email restored to conversation");reload(frm,scope);
                    } catch (e) { frappe.msgprint(__("Could not restore the email.")); }
                };
                if(scope==="Request for Quotation" && !entry.is_internal) {
                    frappe.prompt([{fieldtype:"Link",fieldname:"supplier",label:__("Supplier on this RFQ"),
                        options:"Supplier",reqd:1}],v=>doRestore(v.supplier),
                        __("Restore Supplier Email"),__("Restore"));
                } else doRestore();
            }).appendTo(line);
        }
    }

    async function manualReminder(frm,supplier=null) {
        const target=supplier?__("this supplier"):__("all eligible zero-reply suppliers");
        frappe.confirm(__("Queue the next available reminder for {0}? Only suppliers with no received replies are eligible, and no supplier can receive more than two reminders.",[target]),
            async ()=>{
                try {
                    const result=await call("dispatch.queue_manual_reminders",{
                        rfq:frm.doc.name,supplier:supplier||null
                    });
                    const paused=result.sending_enabled ? "" : " Sending is currently paused in IPSOL Comms Settings.";
                    frappe.msgprint(__("Queued {0} reminder(s); {1} suppliers skipped.{2}",[
                        result.queued,(result.skipped||[]).length,paused]));
                    renderRFQ(frm);
                }catch(e){frappe.msgprint(__("Unable to queue reminders. Review the initial-send status and company email configuration."));}
            });
    }

    function workspaceHeading(top, frm, caption) {
        const identity = $("<div class='ipsol-workspace-id'>").appendTo(top);
        $("<small>").text(frm.doc.company || __("IPSOL Communications")).appendTo(identity);
        $("<h4>").text(__(caption)).appendTo(identity);
        $("<span>").text([frm.doc.name, frm.doc.customer_name || frm.doc.title]
            .filter(Boolean).join(" · ")).appendTo(identity);
    }

    async function renderCustomer(frm) {
        const root=shell(frm,"custom_customer_email_threads"); if (!root) return;
        autoSync(frm,"Opportunity");
        const ticket=frm.doc.name;
        root.empty();
        try {
            const review = $("<section class='ipsol-rfq-review'>").appendTo(root);
            const reviewTitle = $("<strong>").text(__("Unmatched emails")).appendTo(review);
            const top=$("<div class='ipsol-top'>").appendTo(root);
            workspaceHeading(top, frm, "Customer Conversation");
            const actions=$("<div class='ipsol-actions'>").appendTo(top);
            btn("Compose",()=>compose(frm,"Opportunity",null,null,"new"),"btn-primary btn-sm").appendTo(actions);
            btn("Refresh",()=>renderCustomer(frm),"btn-default btn-sm").appendTo(actions);
            btn("Review unmatched emails",()=>searchAndLink(frm,"Opportunity"),"btn-default btn-sm").appendTo(actions);
            btn("Link Email (Manual)",()=>searchAndLink(frm,"Opportunity"),"btn-default btn-sm").appendTo(actions);
            btn("Restore Unlinked",()=>restoreUnlinked(frm,"Opportunity"),"btn-default btn-sm").appendTo(actions);
            const kpis=$("<div class='ipsol-kpis'>").appendTo(root);
            call("conversations.customer_summary",{opportunity:ticket}).then(summary => {
                if (!review[0].isConnected) return;
                reviewTitle.text(__("Unmatched emails") + " (" + summary.unmatched.length + ")");
                for (const mail of summary.unmatched) {
                    const line = $("<div>").appendTo(review);
                    $("<a>").attr("href",frappe.utils.get_form_link("Communication",mail.name))
                        .text([mail.subject, mail.sender, mail.date].filter(Boolean).join(" · ")).appendTo(line);
                    btn("Link to Opportunity", async () => {
                        await call("conversations.manual_link",{doctype:"Opportunity",name:ticket,
                            communication:mail.name,action:"Included",reason:"Reviewed on Opportunity"});
                        renderCustomer(frm);
                    }).appendTo(line);
                }
                kpi(kpis,summary.customer_received,"Customer replies");
                kpi(kpis,summary.unread,"My unread");
                kpi(kpis,summary.needs_reply,"Needs team reply");
                kpi(kpis,summary.internal,"Internal emails");
                kpi(kpis,summary.forwarded_customer||0,"Forwarded customer inquiries");
            }).catch(() => reviewTitle.text(__("Unable to load unmatched emails")));
            const box=$("<div class='ipsol-info'>").appendTo(root);
            const reference = frm.doc.custom_customer_rfq_number;
            box.text([ticket, reference && __("Customer RFQ Number") + ": " + reference].filter(Boolean).join(" · "));
            for (const [section,caption] of [["customer","Customer Email Threads"],["internal","Internal Team Email Threads"]]) {
                const tile=$("<details class='ipsol-tile'>").appendTo(root);
                $("<summary>").append($("<strong>").text(__(caption))).appendTo(tile);
                const list=$("<div class='ipsol-detail'>").appendTo(tile);
                let loaded=false;
                const load=async()=>{
                    if(loaded)return;loaded=true;
                    try {
                        await messageList(frm,"Opportunity",null,list,section);
                    } catch {
                        loaded=false;
                        list.empty().append(btn("Retry loading conversation", load));
                    }
                };
                tile.on("toggle",()=>{if(tile.prop("open"))load();});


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
        autoSync(frm,"Request for Quotation");
        const ticket=frm.doc.name;
        root.empty().append($("<p class='ipsol-muted'>").text(__("Loading supplier conversation summaries...")));
        try {
            const summary = await call("conversations.supplier_tiles", {rfq:ticket});
            if(frm.doc.name!==ticket)return;
            root.empty();
            const top=$("<div class='ipsol-top'>").appendTo(root);
            workspaceHeading(top, frm, "Supplier Conversations");
            const actions=$("<div class='ipsol-actions'>").appendTo(top);
            btn("Refresh",()=>renderRFQ(frm),"btn-default btn-sm").appendTo(actions);
            btn("Email Dispatch Status",()=>dispatchMonitor(frm),"btn-default btn-sm").appendTo(actions);
            btn("Link Email (Manual)",()=>searchAndLink(frm,"Request for Quotation"),"btn-default btn-sm").appendTo(actions);
            btn("Possible Replies",()=>possibleReplies(frm),"btn-default btn-sm").appendTo(actions);
            btn("Restore Unlinked",()=>restoreUnlinked(frm,"Request for Quotation"),"btn-default btn-sm").appendTo(actions);
            btn("Send Reminders to Zero-Reply Suppliers",()=>manualReminder(frm),"btn-default btn-sm").appendTo(actions);
            const kpis=$("<div class='ipsol-kpis'>").appendTo(root);
            kpi(kpis,summary.counts.suppliers,"Suppliers on RFQ");
            kpi(kpis,summary.counts.responded,"Suppliers replied");
            kpi(kpis,summary.counts.reply_emails,"Supplier reply emails");
            kpi(kpis,summary.counts.unread,"My unread");
            kpi(kpis,summary.counts.quotations,"Supplier quotations");
            kpi(kpis,summary.counts.unmatched||0,"Unmatched for review");
            kpi(kpis,summary.delivery_counts.Sent||0,"Emails sent");
            kpi(kpis,summary.delivery_counts.Pending||0,"Emails pending");
            kpi(kpis,summary.delivery_counts.Error||0,"Sending errors");
            const info=$("<div class='ipsol-info'>").appendTo(root);
            info.text(__("Zero-reply suppliers receive only Day 3 / Day 7 reminders, maximum two. Sending quota: 120 RFQ recipient attempts/hour and 180 app-controlled domain attempts/hour."));
            $("<div class='ipsol-muted'>").text(__("RFQ matching references") + ": " +
                summary.references.join(" · ")).appendTo(root);
            const review = $("<section class='ipsol-rfq-review'>").prependTo(root);
            $("<strong>").text(__("Unmatched emails") + " (" + summary.unmatched.length + ")").appendTo(review);
            if (!summary.unmatched.length) $("<div class='ipsol-muted'>").text(__("No emails awaiting review.")).appendTo(review);
            for (const mail of summary.unmatched) {
                const line = $("<div class='ipsol-email'>").appendTo(review);
                $("<a>").attr("href", frappe.utils.get_form_link("Communication", mail.name))
                    .text(mail.subject || __("(No subject)")).appendTo(line);
                $("<div class='ipsol-muted'>").text([mail.sender, mail.date].filter(Boolean).join(" · ")).appendTo(line);
                btn("Link to supplier", () => {
                    frappe.prompt([{fieldtype:"Autocomplete", fieldname:"supplier", label:__("Supplier on this RFQ"),
                        options:summary.tiles.map(t => t.supplier), reqd:1}], async values => {
                        await call("conversations.manual_link", {doctype:"Request for Quotation", name:ticket,
                            communication:mail.name, supplier:values.supplier, action:"Included",
                            reason:"Reviewed on RFQ"});
                        if (frm.doc.name === ticket) renderRFQ(frm);
                    }, __("Link supplier email"), __("Link"));
                }).appendTo(line);
            }
            call("conversations.possible_replies", {rfq:ticket}).then(rows => {
                if (!review[0].isConnected || !rows.length) return;
                $("<strong>").text(__("Possible replies by sender")).appendTo(review);
                for (const mail of rows) {
                    const line = $("<div class='ipsol-email'>").appendTo(review);
                    $("<a>").attr("href", frappe.utils.get_form_link("Communication", mail.name))
                        .text([mail.subject, mail.sender].filter(Boolean).join(" · ")).appendTo(line);
                    btn("Link to supplier", async () => {
                        await call("conversations.manual_link", {doctype:"Request for Quotation",name:ticket,
                            communication:mail.name,supplier:mail.supplier,action:"Included",reason:"Reviewed possible reply"});
                        if (frm.doc.name === ticket) renderRFQ(frm);
                    }).appendTo(line);
                }
            }).catch(() => {/* The Possible Replies action remains available to retry. */});
            if(!summary.tiles.length){$("<p>").text(__("No suppliers selected. Use Fetch Suppliers before submitting.")) .appendTo(root);}
            const tiles = summary.tiles || [];
            // Preload headers for the most active supplier tiles in the
            // background, not 500 complete email bodies at page load.
            const internalTile=$('<details class="ipsol-tile">').appendTo(root);
            $("<summary>").append($("<strong>").text(__("Internal RFQ Team Discussion")))
                .appendTo(internalTile);
            const internalBody=$("<div class='ipsol-detail'>").appendTo(internalTile);
            let internalLoaded=false;
            internalTile.on("toggle",async()=>{
                if (!internalTile.prop("open") || internalLoaded) return;
                internalLoaded=true;
                await messageList(frm,"Request for Quotation",null,internalBody,"internal");
            });
            // All supplier headers are available immediately. Only mail headers
            // for recently active tiles are prefetched; email bodies remain lazy.
            const searchRow=$("<div class='ipsol-filters'>").appendTo(root);
            const search=$("<input type='search' class='form-control input-sm' placeholder='Search supplier or email...'>")
                .attr("aria-label",__("Search supplier conversation tiles")).appendTo(searchRow);
            const filter=$("<select class='form-control input-sm' aria-label='Filter supplier response status'>")
                .appendTo(searchRow);
            const choices=["All statuses",...unique(tiles.map(x=>x.status||"Awaiting Reply"))];
            choices.forEach(v=>$("<option>").val(v).text(v).appendTo(filter));
            const matchesLabel=$("<span class='ipsol-muted'>").appendTo(searchRow);
            const supplierList=$("<div class='ipsol-supplier-list'>").appendTo(root);
            const pills = $("<div class='ipsol-filter-pills'>").insertBefore(searchRow);
            let quick = "All suppliers";
            for (const label of ["All suppliers", "Quotation received", "Zero replies", "Unread"]) {
                const chip = btn(label, () => {
                    quick = label;
                    pills.children().attr("aria-pressed", "false");
                    chip.attr("aria-pressed", "true");
                    applyFilters();
                }).attr("aria-pressed", String(label === quick)).appendTo(pills);
            }
            const entries=[];
            const applyFilters=()=>{
                const query=text(search.val()).trim().toLowerCase();
                const status=text(filter.val());
                let count=0;
                for(const entry of entries){
                    const match=(!query||entry.key.includes(query)) &&
                        (status==="All statuses"||entry.status===status);
                    const row = entry.tile.data("supplierTile");
                    const subset = quick === "All suppliers" ||
                        (quick === "Quotation received" && (row.status === "Quotation Received" || row.quotations?.length > 0)) ||
                        (quick === "Zero replies" && row.replies === 0) ||
                        (quick === "Unread" && row.unread > 0);
                    entry.tile.toggle(match && subset);
                    if(match && subset)count++;
                }
                matchesLabel.text(`${count} of ${entries.length} supplier tile(s)`);
            };
            search.on("input",applyFilters);
            filter.on("change",applyFilters);
            for(const s of tiles) {
                const tile=$("<details class='ipsol-tile'>").appendTo(supplierList);
                tile.data("supplierTile", s);

                entries.push({tile,status:s.status||"Awaiting Reply",
                    key:`${s.supplier||""} ${s.email||""} ${s.status||""} ${(s.quotations||[]).map(q=>q.name).join(" ")}`.toLowerCase()});
                const head=$("<summary>").appendTo(tile);
                const header=$("<div class='ipsol-supplier-header'>").appendTo(head);
                const left=$("<div class='ipsol-supplier-header-main'>").appendTo(header);
                $("<strong>").text(s.supplier).appendTo(left);
                $("<div class='ipsol-muted'>").text(
                    `${s.replies} supplier reply(s) · ${s.total} total email(s) · ${s.email||""}`
                ).appendTo(left);
                // A draft quotation number must be visible without opening tile.
                const quotationLine=$("<div class='ipsol-quotation-refs'>").appendTo(left);
                for (const q of (s.quotations||[])) {
                    $("<a>").attr("href",frappe.utils.get_form_link("Supplier Quotation",q.name))
                        .text(`${q.name} (${q.docstatus===0?"Draft":"Submitted"})`)
                        .on("click",ev=>ev.stopPropagation()).appendTo(quotationLine);
                }
                const meta=$("<div class='ipsol-supplier-status-corner'>").appendTo(header);
                $("<span class='ipsol-response-label'>").text(s.status||"Awaiting Reply").appendTo(meta);
                $("<span class='ipsol-muted'>").text(s.last_reply?`Last reply: ${s.last_reply}`:"No supplier reply")
                    .appendTo(meta);
                $("<span class='ipsol-new-count'>").data("count", s.unread || 0).text(`${s.unread||0} new / unread`)
                    .toggleClass("ipsol-has-unread",Boolean(s.unread)).appendTo(meta);
                const detail=$("<div class='ipsol-detail'>").appendTo(tile);
                let loaded=false;
                tile.on("toggle",async()=>{
                    if(!tile.prop("open")||loaded)return;
                    loaded=true;
                    detail.empty();
                    const buttons=$("<div class='ipsol-actions'>").appendTo(detail);
                    btn("Compose",()=>compose(frm,"Request for Quotation",s.supplier,null,"new"),"btn-primary btn-xs")
                        .appendTo(buttons);
                    btn("Response Status",()=>changeSupplierStatus(frm,s.supplier,s.status)).appendTo(buttons);
                    btn("Manage Classification",()=>classifySupplier(frm,s.supplier)).appendTo(buttons);
                    if(!s.replies) btn("Send Reminder Now",()=>manualReminder(frm,s.supplier)).appendTo(buttons);
                    btn("Supplier Quotations",()=>{
                        const dlg=new frappe.ui.Dialog({title:__("Supplier Quotations: ")+s.supplier,
                            fields:[{fieldtype:"HTML",fieldname:"items"}]});dlg.show();
                        const area=dlg.fields_dict.items.$wrapper.empty();
                        if(!(s.quotations||[]).length)area.text(__("No quotation yet. Mark Quotation Received to create a draft."));
                        for(const q of s.quotations||[]) {
                            $("<div class='ipsol-email'>").append($("<a>")
                                .attr("href",frappe.utils.get_form_link("Supplier Quotation",q.name))
                                .text(`${q.name} (${q.docstatus===0?"Draft":"Submitted"})`)).appendTo(area);
                        }
                    }).appendTo(buttons);
                    const messages=$("<div>").appendTo(detail);
                    messages.text(__("Opening conversation..."));
                    try {
                        await messageList(frm,"Request for Quotation",s.supplier,messages);
                    }catch(err){ loaded=false;messages.text(__("Cannot open conversation; retry by closing and reopening tile.")); }
                });
            }
            applyFilters();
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
        frappe.prompt([{fieldtype:"Data",fieldname:"term",label:__("RFQ reference or keyword"),default:scope === "Request for Quotation" ? frm.doc.name : frm.doc.custom_customer_rfq_number,reqd:1}],async(v)=>{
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
        classifySupplier,searchAndLink,restoreUnlinked,manualReminder,alert,call,esc};
})();
