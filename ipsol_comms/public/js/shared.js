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
                if (frm.doc.doctype !== "Opportunity" && frm.__ipsolRfq?.refreshTiles) {
                    frm.__ipsolRfq.refreshTiles();
                    return;
                }
                if (root.find(".ipsol-split-reader .ipsol-email-frame, .ipsol-tile[open] .ipsol-email-frame").length) {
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

    // Outlook-style attachment cards, shown under the Reply / Forward buttons.
    const FILE_KINDS = [
        [/\.pdf$/i, "PDF", "pdf"], [/\.(xlsx?|xlsm|csv)$/i, "XLS", "xls"], [/\.(docx?|rtf|odt)$/i, "DOC", "doc"],
        [/\.(pptx?)$/i, "PPT", "ppt"], [/\.(png|jpe?g|gif|bmp|webp|tiff?)$/i, "IMG", "img"],
        [/\.(zip|rar|7z)$/i, "ZIP", "zip"], [/\.(dwg|dxf|step|stp|igs)$/i, "CAD", "cad"], [/\.(msg|eml)$/i, "MAIL", "mail"]];
    function fileKind(name) {
        const hit = FILE_KINDS.find(([re]) => re.test(name || ""));
        return hit ? {label: hit[1], cls: hit[2]} : {label: ((name || "").split(".").pop() || "FILE").slice(0, 4).toUpperCase(), cls: "file"};
    }
    function fileSize(bytes) {
        bytes = Number(bytes) || 0;
        if (!bytes) return "";
        if (bytes < 1024) return bytes + " B";
        if (bytes < 1048576) return Math.round(bytes / 1024) + " KB";
        return (bytes / 1048576).toFixed(1) + " MB";
    }
    function attachmentBar(attachments, hiddenImages) {
        const files = (attachments || []).filter(a => a.file_url && /^\/(?!\/)/.test(a.file_url));
        if (!files.length) return $();
        const bar = $("<div class='ipsol-attach-bar'>");
        const total = files.reduce((n, a) => n + (Number(a.file_size) || 0), 0);
        $("<div class='ipsol-attach-title'>").text("📎 " + __("{0} attachment(s)", [files.length])
            + (total ? " · " + fileSize(total) : "")
            + (hiddenImages ? " · " + __("{0} signature image(s) hidden", [hiddenImages]) : "")).appendTo(bar);
        const grid = $("<div class='ipsol-attach-grid'>").appendTo(bar);
        files.forEach(a => {
            const name = a.file_name || a.file_url.split("/").pop();
            const kind = fileKind(name);
            const card = $("<div class='ipsol-attach-card'>").attr("title", name).appendTo(grid);
            const open = $("<a class='ipsol-attach-open' target='_blank' rel='noopener noreferrer'>")
                .attr("href", a.file_url).appendTo(card);
            $("<span class='ipsol-attach-icon'>").addClass("is-" + kind.cls).text(kind.label).appendTo(open);
            const text = $("<span class='ipsol-attach-text'>").appendTo(open);
            $("<span class='ipsol-attach-name'>").text(name).appendTo(text);
            $("<span class='ipsol-attach-size'>").text(fileSize(a.file_size)).appendTo(text);
            $("<a class='ipsol-attach-dl'>").attr({href: a.file_url, download: name, title: __("Download")})
                .text("⬇").appendTo(card);
        });
        return bar;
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
            attachmentBar(m.attachments, m.hidden_images).prependTo(target);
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

    // Reply window: the employee chooses the sending mailbox and signature,
    // sees the earlier emails that will be quoted, and confirms a full preview
    // before anything is queued.
    async function compose(frm, scope, supplier, original, mode, section=null, preset=null) {
        const ctx = await call("conversations.context", {doctype: scope, name: frm.doc.name});
        const accounts = ctx.accounts || [];
        if (!accounts.length) { frappe.msgprint(__("No outgoing company Email Account is configured.")); return; }
        const myAddresses = new Set(accounts.map(x => x.email.toLowerCase()));
        const internalMode = section === "internal" ||
            (scope === "Opportunity" && original?.is_internal && !original?.forwarded_copy);
        const ref = scope === "Opportunity" ? frm.doc.custom_customer_rfq_number : frm.doc.custom_internal_rfq_no;
        const isPO = scope === "Purchase Order";
        let to = "", cc = "", subject = original?.subject || (scope === "Task" ? (frm.doc.subject || "")
            : isPO ? `PO No. ${frm.doc.name} - M/s ${frm.doc.supplier_name || frm.doc.supplier || ""}`
            : ref ? `RFQ # ${ref}` : `${scope} ${frm.doc.name}`);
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
        if (scope === "Opportunity" && original?.is_internal && mode !== "forward" && !internalMode) {
            to = "";
        }
        if (mode === "new") {
            const row = (frm.doc.suppliers || []).find(r => r.supplier === supplier);
            to = internalMode ? "" : scope === "Opportunity" ? (frm.doc.contact_email || "")
                : scope === "Task" ? (frm.doc.custom_ipsol_email || "")
                : isPO ? (frm.doc.contact_email || "") : (row?.email_id || "");
        }
        if (preset?.subject) subject = preset.subject;
        if (preset?.to) to = preset.to;
        // Keep the Opportunity number in the subject so replies link back.
        if (scope === "Opportunity" && !subject.includes(frm.doc.name)) subject += ` [${frm.doc.name}]`;
        // Keep the PO number in the subject so the supplier's replies link back.
        if (isPO && !subject.includes(frm.doc.name)) subject += ` - PO No. ${frm.doc.name}`;
        const subjectBase = subject;
        const attachments = (preset?.attachments || []).map(a => a.name);
        const docName = frm.doc.name;
        const historySection = scope === "Opportunity" ? (internalMode ? "internal" : "customer")
            : scope === "Task" || isPO || supplier ? null : "internal";

        async function quoteMessage(row, latestOnly) {
            const source = await call("conversations.message", {doctype:scope, name:docName,
                communication:row.name, supplier, section:row.forwarded_copy ? "customer" : null});
            const body = latestOnly ? latestBody(source.html).html : source.html;
            return `<blockquote><p>${esc(row.communication_date || row.creation || "")} · ${esc(source.sender || row.sender)}<br>${esc(row.subject)}</p>${body || ""}</blockquote>`;
        }
        async function threadHistory() {
            const parts = [];
            const ids = new Set();
            let start = 0;
            do {
                const page = await call("conversations.headers", {doctype:scope, name:docName,
                    supplier, section:historySection, start, page_length:40});
                for (const row of page.rows) {
                    if (ids.has(row.name)) continue;
                    if (historySection !== "internal" && row.is_internal && !row.forwarded_copy) continue;
                    ids.add(row.name);
                    parts.push(await quoteMessage(row, true));
                }
                start = page.next;
            } while (start != null);
            return parts.join("");
        }

        // Select values are plain keys; ERPNext escapes quotes and other
        // characters in option text, so labels are never compared.
        const HISTORY_OPTIONS = [{value: "none", label: __("Do not include earlier emails")},
            ...(original ? [{value: "selected", label: __("Include the email you are replying to")}] : []),
            {value: "all", label: __("Include the whole conversation")}];
        const historyCache = {};
        async function historyHtml(choice) {
            if (!choice || choice === "none") return "";
            if (!(choice in historyCache)) {
                historyCache[choice] = choice === "all" ? threadHistory()
                    : original ? quoteMessage(original, false) : Promise.resolve("");
            }
            return historyCache[choice];
        }

        const signatureFor = (choice, senderEmail) => {
            if (choice === "personal") return ctx.user_signature || "";
            if (choice === "mailbox") return accounts.find(a => a.email === senderEmail)?.signature || "";
            return "";
        };
        const signatureOptions = (senderEmail) => {
            const opts = [{value: "none", label: __("No signature")}];
            const account = accounts.find(a => a.email === senderEmail);
            if (account?.signature) opts.push({value: "mailbox", label: __("Mailbox signature ({0})", [account.email])});
            if (ctx.user_signature) opts.push({value: "personal",
                label: __("My signature") + (ctx.user_full_name ? ` (${ctx.user_full_name})` : "")});
            return opts;
        };
        let signatureChosen = false;
        let applyingSignature = false;  // the window itself is changing the value
        let currentSignature = "none";
        let historyRequest = 0;

        const title = mode === "new" ? (internalMode ? "New internal email" : "New email")
            : mode === "replyall" ? "Reply all" : mode === "forward" ? "Forward" : "Reply";
        const dlg = new frappe.ui.Dialog({
            title: __(title),
            size: "extra-large",
            fields: [
                {fieldtype:"Select", fieldname:"sender", label:__("Send from"), reqd:1,
                 options: ["", ...accounts.map(x => x.email)].join("\n"),
                 onchange: () => refreshSignature(),
                 description: __("Choose which mailbox sends this email. {0} mailboxes are listed first.",
                    [ctx.company || __("This company's")])},
                {fieldtype:"Data", fieldname:"to", label:__("To"), reqd:1, default:to},
                {fieldtype:"Data", fieldname:"cc", label:__("CC"), default:cc},
                {fieldtype:"Data", fieldname:"subject", label:__("Subject"), reqd:1, default:subjectBase},
                {fieldtype:"Text Editor", fieldname:"body_html", label:__("Message"), default: preset?.body || ""},
                {fieldtype:"HTML", fieldname:"attachment_area"},
                {fieldtype:"Section Break", label:__("Signature")},
                {fieldtype:"Select", fieldname:"signature", label:__("Signature"),
                 options: signatureOptions(""), default: "none",
                 onchange: () => {
                     if (applyingSignature) return;
                     signatureChosen = true;
                     currentSignature = dlg.get_value("signature") || "none";
                     renderSignature();
                 },
                 description: __("Choose the mailbox first to see its signature.")},
                {fieldtype:"HTML", fieldname:"signature_preview"},
                {fieldtype:"Section Break", label:__("Earlier emails")},
                {fieldtype:"Select", fieldname:"history", label:__("Earlier emails in this message"),
                 options: HISTORY_OPTIONS, default: original ? "selected" : "none",
                 onchange: () => renderHistory()},
                {fieldtype:"HTML", fieldname:"history_preview"},
            ],
            primary_action_label: __("Preview and send"),
            primary_action: async (values) => {
                if (!text(values.body_html).replace(/<[^>]*>/g, "").trim()) {
                    frappe.msgprint(__("Write a message first.")); return;
                }
                const ours = ctx.internal_addresses || ["@ipsol-intl.com", "@ngt-fzco.ae"];
                const external = splitEmails(values.to + "," + (values.cc || ""))
                    .filter(x => !ours.some(o => o.startsWith("@") ? x.endsWith(o) : x === o));
                if (internalMode && external.length) {
                    const ok = await new Promise(r => frappe.confirm(
                        __("This is an internal team email, but it's addressed outside the company: {0}. Send it anyway?",
                            [external.map(esc).join(", ")]), () => r(true), () => r(false)));
                    if (!ok) return;
                }
                dlg.disable_primary_action();
                try {
                    let content = values.body_html;
                    const signature = signatureFor(currentSignature, values.sender);
                    if (signature) content += "<br>" + signature;
                    content += await historyHtml(values.history);
                    confirmAndSend(values, content);
                } catch (e) { frappe.msgprint(__("Couldn't prepare the preview. Try again.")); }
                finally { dlg.enable_primary_action(); }
            },
        });

        function confirmAndSend(values, content) {
            const preview = new frappe.ui.Dialog({
                title: __("Check before sending"), size: "extra-large",
                fields: [{fieldtype:"HTML", fieldname:"summary"}, {fieldtype:"HTML", fieldname:"body"}],
                primary_action_label: __("Send now"),
                secondary_action_label: __("Back to editing"),
                secondary_action: () => preview.hide(),
                primary_action: async () => {
                    preview.disable_primary_action();
                    try {
                        await call("dispatch.send_conversation", {
                            doctype:scope, name:docName, sender:values.sender, to:values.to,
                            cc:values.cc, subject:values.subject, body_html:content,
                            reply_to_communication: original?.name || "", supplier,
                            attachments:JSON.stringify(attachments), reply_mode: mode,
                        });
                        if (original && (mode === "reply" || mode === "replyall")) original.action_status = "Replied";
                        preview.hide();
                        dlg.hide();
                        alert("Email queued for sending");
                        setTimeout(() => reload(frm, scope), 250);
                    } catch (e) {
                        preview.enable_primary_action();
                        frappe.msgprint(__("Couldn't queue the email. Check the addresses and your permissions."));
                    }
                },
            });
            const lines = [["From", values.sender], ["To", values.to], ["CC", values.cc || "—"],
                ["Subject", values.subject], ["Attachments", attachments.length ? attachments.length + " " + __("file(s)") : "—"]];
            const summary = preview.fields_dict.summary.$wrapper.addClass("ipsol-comms").empty();
            const table = $("<table class='table table-bordered ipsol-send-summary'>").appendTo(summary);
            for (const [label, value] of lines) {
                $("<tr>").append($("<th>").text(__(label))).append($("<td>").text(value)).appendTo(table);
            }
            const body = preview.fields_dict.body.$wrapper.addClass("ipsol-comms").empty();
            frameWithHTML(body, content, false);
            preview.show();
        }

        function refreshSignature() {
            const sender = dlg.get_value("sender");
            const field = dlg.fields_dict.signature;
            const opts = signatureOptions(sender);
            field.df.options = opts;
            field.df.description = sender ? "" : __("Choose the mailbox first to see its signature.");
            field.refresh();
            const values = opts.map(o => o.value);
            const current = dlg.get_value("signature");
            // Until the employee picks one, use their personal signature, else the mailbox's.
            const best = values.includes("personal") ? "personal" : values[values.length - 1];
            const next = signatureChosen && values.includes(current) ? current : best;
            currentSignature = next;
            renderSignature();
            applyingSignature = true;
            Promise.resolve(dlg.set_value("signature", next))
                .finally(() => { applyingSignature = false; });
        }
        function renderSignature() {
            const area = dlg.fields_dict.signature_preview.$wrapper.addClass("ipsol-comms").empty();
            const html = signatureFor(currentSignature, dlg.get_value("sender"));
            if (!html) { $("<p class='ipsol-muted'>").text(__("No signature will be added.")).appendTo(area); return; }
            frameWithHTML(area, html, false);
        }
        async function renderHistory() {
            const area = dlg.fields_dict.history_preview.$wrapper.addClass("ipsol-comms").empty();
            const choice = dlg.get_value("history");
            const request = ++historyRequest;
            if (!choice || choice === "none") {
                $("<p class='ipsol-muted'>").text(__("Only your new message will be sent.")).appendTo(area); return;
            }
            area.append($("<p class='ipsol-muted'>").text(__("Loading earlier emails…")));
            try {
                const html = await historyHtml(choice);
                if (request !== historyRequest) return;
                area.empty();
                if (!html) { $("<p class='ipsol-muted'>").text(__("There are no earlier emails to include.")).appendTo(area); return; }
                $("<p class='ipsol-muted'>").text(__("These earlier emails will be quoted below your message:")).appendTo(area);
                frameWithHTML(area, html, false);
            } catch (e) {
                delete historyCache[choice];
                if (request === historyRequest)
                    area.empty().append(btn("Retry loading earlier emails", renderHistory));
            }
        }

        dlg.show();
        const defaultSender = preset?.sender || ctx.preferred_sender;
        if (defaultSender && accounts.some(a => a.email === defaultSender)) dlg.set_value("sender", defaultSender);
        refreshSignature();
        renderHistory();

        const area = dlg.fields_dict.attachment_area.$wrapper;
        const files = $("<div class='ipsol-muted'>").appendTo(area);
        if (attachments.length) files.text((preset?.attachments || []).map(a => a.file_name).join(", ")
            + " · " + attachments.length + " " + __("attachment(s) selected"));
        btn("Add attachments", () => {
            if (!frappe.ui.FileUploader) { frappe.msgprint(__("File uploader is unavailable")); return; }
            new frappe.ui.FileUploader({
                doctype:frm.doc.doctype, docname:frm.doc.name, allow_multiple:true,
                on_success:file => {
                    if (file?.name && !attachments.includes(file.name)) attachments.push(file.name);
                    files.text(attachments.length + " " + __("attachment(s) selected"));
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
                    btn("Reply", () => compose(frm,scope,supplier,m,"reply",section)).appendTo(actions);
                    btn("Reply All", () => compose(frm,scope,supplier,m,"replyall",section)).appendTo(actions);
                }
                btn("Forward", () => compose(frm,scope,supplier,m,"forward",section)).appendTo(actions);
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

    async function classifySupplier(frm, supplier, note=null, onSaved=null) {
        const data = await call("suppliers.supplier_classification", {rfq:frm.doc.name,supplier});
        const current = data.groups || [];
        const dlg = new frappe.ui.Dialog({
            title: __("Supplier Classification: ") + supplier, size:"large",
            fields:[
                ...(note ? [{fieldtype:"HTML",fieldname:"note",options:`<div class="ipsol-info">${esc(note)}</div>`}] : []),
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
                    dlg.hide();alert("Supplier classification saved"); onSaved?.(); }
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
        root.closest(".section-body").addClass("ipsol-full-width");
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

    // Outlook-style reader used inside each Opportunity conversation section:
    // email list on the left, the open email on the right.
    async function splitView(frm, section, holder, onUnreadChange, opts = {}) {
        // Opportunity (customer / internal sections) or one RFQ supplier.
        const scope = opts.scope || "Opportunity";
        const supplier = opts.supplier || null;
        const docName = frm.doc.name;
        holder.empty();
        const view = $("<div class='ipsol-split'>").appendTo(holder);
        const toolbar = $("<div class='ipsol-split-toolbar'>").appendTo(view);
        btn(section === "internal" ? "New internal email" : supplier || scope === "Purchase Order" ? "New email to supplier"
            : scope === "Task" ? "New email to company" : "New email to customer",
            () => compose(frm, scope, supplier, null, "new", section), "btn-primary btn-sm").appendTo(toolbar);
        const search = $("<input type='search' class='form-control input-sm'>")
            .attr("placeholder", __("Search sender or subject")).attr("aria-label", __("Search emails"))
            .appendTo(toolbar);
        const order = $("<select class='form-control input-sm'>").attr("aria-label", __("Sort emails")).appendTo(toolbar);
        const wide = btn(document.body.classList.contains("ipsol-wide-view") ? "Normal view" : "Wide view", () => {
            const on = document.body.classList.toggle("ipsol-wide-view");
            try { localStorage.setItem("ipsol-wide-view", on ? "1" : "0"); } catch (e) { /* private mode */ }
            $(".ipsol-wide-toggle").text(__(on ? "Normal view" : "Wide view"));
        }, "btn-default btn-sm ipsol-wide-toggle").appendTo(toolbar);
        for (const [value, label] of [["desc", "Newest first"], ["asc", "Oldest first"]])
            $("<option>").val(value).text(__(label)).appendTo(order);
        // Bulk actions: tick emails (or Select all shown) and mark them read / unread.
        const bulk = $("<div class='ipsol-split-bulk'>").appendTo(view);
        const allBox = $("<input type='checkbox'>").attr("aria-label", __("Select all emails shown"));
        $("<label class='ipsol-select-all'>").append(allBox).append($("<span>").text(__("Select all"))).appendTo(bulk);
        const pickedLabel = $("<span class='ipsol-muted'>").appendTo(bulk);
        const markReadBtn = btn("Mark read", () => bulkMark(true), "btn-default btn-xs").appendTo(bulk);
        const markUnreadBtn = btn("Mark unread", () => bulkMark(false), "btn-default btn-xs").appendTo(bulk);
        const picked = new Set();
        const canBeUnread = (m) => m.sent_or_received === "Received" && !m.is_internal && !m.from_us && !m.forwarded_copy;
        function refreshBulk() {
            const shown = visibleRows();
            allBox.prop("checked", shown.length > 0 && shown.every(m => picked.has(m.name)))
                .prop("indeterminate", shown.some(m => picked.has(m.name)) && !shown.every(m => picked.has(m.name)));
            pickedLabel.text(picked.size ? __("{0} selected", [picked.size]) : "");
            markReadBtn.prop("disabled", !picked.size);
            markUnreadBtn.prop("disabled", !picked.size);
        }
        allBox.on("change", () => {
            const shown = visibleRows();
            if (allBox.prop("checked")) shown.forEach(m => picked.add(m.name));
            else shown.forEach(m => picked.delete(m.name));
            drawList();
        });
        async function bulkMark(read) {
            const chosen = rows.filter(m => picked.has(m.name) && (read ? m.unread : canBeUnread(m) && !m.unread));
            if (!chosen.length) {
                alert(read ? "The selected emails are already read" : "Only unread-able customer emails can be marked unread", "orange");
                return;
            }
            try {
                for (let i = 0; i < chosen.length; i += 100) {
                    const part = chosen.slice(i, i + 100).map(m => m.name);
                    await call(read ? "conversations.mark_seen" : "conversations.mark_unseen",
                        read ? {doctype: scope, name: docName, communications: JSON.stringify(part)}
                             : {doctype: scope, name: docName, communications: JSON.stringify(part)});
                }
                chosen.forEach(m => { m.unread = !read; });
                onUnreadChange?.(read ? -chosen.length : chosen.length);
                picked.clear();
                drawList();
                alert(read ? __("{0} email(s) marked read", [chosen.length]) : __("{0} email(s) marked unread", [chosen.length]));
            } catch (e) {
                frappe.msgprint(__("Couldn't update the selected emails. Try again."));
            }
        }

        const panes = $("<div class='ipsol-split-panes'>").appendTo(view);
        const list = $("<div class='ipsol-split-list' role='listbox'>").appendTo(panes);
        const reader = $("<div class='ipsol-split-reader'>").appendTo(panes);
        const more = $("<div class='ipsol-split-more'>");
        $("<p class='ipsol-muted'>").text(__("Select an email to read it.")).appendTo(reader);

        const rows = [];
        let next = 0;
        let selected = null;

        const kindOf = (m) => m.is_intake ? "intake" : m.forwarded_copy ? "extracted"
            : section === "internal" ? "internal" : (m.from_us || m.sent_or_received === "Sent") ? "sent" : "customer";
        const KIND_LABEL = {intake: "Original inquiry from sales", extracted: "Customer's original RFQ",
            internal: "Internal", sent: "Sent by us", customer: supplier || scope === "Purchase Order" ? "From supplier" : scope === "Task" ? "From company" : "From customer"};
        // Today: "Today 14:20"; other days: "03-12-2026 14:20" (system date format).
        const shortDate = (v) => {
            if (!v) return "";
            const [day, time = ""] = frappe.datetime.str_to_user(v).split(" ");
            const hhmm = time.slice(0, 5);
            const today = text(v).slice(0, 10) === frappe.datetime.get_today();
            return (today ? __("Today") : day) + (hhmm ? " " + hhmm : "");
        };
        const displayName = (m) => m.forwarded_copy ? __("Customer (from forward)")
            : (m.sender_full_name || text(m.sender).replace(/<.*>/, "").trim() || m.sender || __("Unknown sender"));

        function sorted() {
            const copy = rows.slice();
            // The email that created the Opportunity always stays on top.
            copy.sort((a, b) => {
                if (a.is_intake !== b.is_intake) return a.is_intake ? -1 : 1;
                const x = text(a.communication_date || a.creation), y = text(b.communication_date || b.creation);
                return order.val() === "asc" ? x.localeCompare(y) : y.localeCompare(x);
            });
            return copy;
        }

        function visibleRows() {
            const q = text(search.val()).trim().toLowerCase();
            return sorted().filter(m => !q || [m.subject, m.sender, m.sender_full_name, m.recipients]
                .some(v => text(v).toLowerCase().includes(q)));
        }

        function drawList() {
            list.empty();
            const q = text(search.val()).trim().toLowerCase();
            const shown = visibleRows();
            for (const m of shown) {
                const kind = kindOf(m);
                const row = $("<div class='ipsol-split-row' role='option' tabindex='0'>")
                    .addClass("ipsol-kind-" + kind).toggleClass("is-unread", !!m.unread)
                    .toggleClass("is-selected", selected === m.name).attr("aria-selected", selected === m.name)
                    .toggleClass("is-picked", picked.has(m.name))
                    .appendTo(list).on("click", () => open(m))
                    .on("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(m); } });
                $("<input type='checkbox' class='ipsol-pick'>").attr("aria-label", __("Select this email"))
                    .prop("checked", picked.has(m.name))
                    .on("click", (e) => e.stopPropagation())
                    .on("change", (e) => {
                        if (e.target.checked) picked.add(m.name); else picked.delete(m.name);
                        row.toggleClass("is-picked", e.target.checked);
                        refreshBulk();
                    }).appendTo(row);
                const line1 = $("<div class='ipsol-split-line'>").appendTo(row);
                $("<span class='ipsol-split-from'>").text(displayName(m)).appendTo(line1);
                $("<span class='ipsol-split-date'>").text(shortDate(m.communication_date || m.creation)).appendTo(line1);
                $("<div class='ipsol-split-subject'>").text(m.subject || __("(No subject)")).appendTo(row);
                const line3 = $("<div class='ipsol-split-tags'>").appendTo(row);
                $("<span class='ipsol-type-label'>").text(__(KIND_LABEL[kind])).appendTo(line3);
                if (m.unread) $("<span class='ipsol-unread'>").text(__("Unread")).appendTo(line3);
                if (m.action_status === "Needs Reply" && kind === "customer")
                    $("<span class='ipsol-needs-reply'>").text(__("Needs reply")).appendTo(line3);
                if (m.has_attachment) $("<span class='ipsol-muted'>").text("📎").attr("title", __("Has attachments")).appendTo(line3);
            }
            if (!shown.length) $("<p class='ipsol-muted ipsol-split-empty'>").text(q ? __("No emails match your search.")
                : section === "internal" ? __("No internal team emails yet.")
                : supplier ? __("No emails with this supplier yet.")
                : scope === "Purchase Order" ? __("No supplier emails on this PO yet.")
                : __("No customer emails yet. Matching runs in the background after the Customer RFQ Number is saved."))
                .appendTo(list);
            if (next != null && !q) list.append(more);
            refreshBulk();
        }

        async function loadPage() {
            more.empty().append($("<span class='ipsol-muted'>").text(__("Loading…")));
            try {
                const page = await call("conversations.headers", {doctype: scope, name: docName,
                    section, supplier, start: next, page_length: 40});
                for (const m of page.rows || []) if (!rows.some(r => r.name === m.name)) rows.push(m);
                next = page.next;
                more.empty();
                if (next != null) btn("Load older emails", loadPage, "btn-default btn-xs").appendTo(more);
                drawList();
                return page;
            } catch (e) {
                more.empty().append(btn("Retry loading emails", loadPage));
                throw e;
            }
        }

        async function open(m) {
            selected = m.name;
            drawList();
            reader.empty();
            const kind = kindOf(m);
            const head = $("<div class='ipsol-split-head'>").appendTo(reader);
            $("<span class='ipsol-type-label'>").addClass("ipsol-kind-" + kind).text(__(KIND_LABEL[kind])).appendTo(head);
            $("<h5>").text(m.subject || __("(No subject)")).appendTo(head);
            const meta = $("<div class='ipsol-split-meta'>").appendTo(head);
            const addMeta = (label, value) => { if (value) $("<div>").append($("<strong>").text(__(label) + ": "))
                .append($("<span>").text(value)).appendTo(meta); };
            const actions = $("<div class='ipsol-actions'>").appendTo(head);
            if (!m.forwarded_copy) {
                btn("Reply", () => compose(frm, scope, supplier, m, "reply", section), "btn-default btn-sm").appendTo(actions);
                btn("Reply all", () => compose(frm, scope, supplier, m, "replyall", section), "btn-default btn-sm").appendTo(actions);
            }
            btn("Forward", () => compose(frm, scope, supplier, m, "forward", section), "btn-default btn-sm").appendTo(actions);
            if (m.sent_or_received === "Received" && !m.is_internal && !m.from_us) {
                btn("Mark unread", async () => {
                    await call("conversations.mark_unseen", {doctype: scope, name: docName, communication: m.name});
                    m.unread = true; drawList(); onUnreadChange?.(+1);
                }, "btn-default btn-sm").appendTo(actions);
                const team = btn(m.action_status === "Needs Reply" ? "Mark answered" : "Needs reply", async () => {
                    const status = m.action_status === "Needs Reply" ? "Replied" : "Needs Reply";
                    await call("conversations.set_team_action", {doctype: scope, name: docName,
                        communication: m.name, status, supplier});
                    m.action_status = status;
                    team.text(__(status === "Needs Reply" ? "Mark answered" : "Needs reply"));
                    drawList();
                }, "btn-default btn-sm").appendTo(actions);
            }
            if (!m.is_intake) btn("Unlink", () => frappe.confirm(
                __("Remove this email from this Opportunity? The email stays in ERPNext and you can restore it later."),
                async () => {
                    await call("conversations.manual_link", {doctype: scope, name: docName, supplier,
                        communication: m.name, action: "Excluded", reason: "Removed by employee after review"});
                    alert("Email unlinked");
                    rows.splice(rows.findIndex(r => r.name === m.name), 1);
                    selected = null; reader.empty(); drawList();
                }), "btn-default btn-sm").appendTo(actions);

            const body = $("<div class='ipsol-mail-body'>").appendTo(reader)
                .append($("<p class='ipsol-muted'>").text(__("Loading email…")));
            try {
                const msg = await call("conversations.message", {doctype: scope, name: docName, supplier,
                    communication: m.name, section: m.forwarded_copy ? "customer" : null});
                if (selected !== m.name) return;
                addMeta("From", msg.sender || m.sender);
                if (!m.forwarded_copy) { addMeta("To", m.recipients); addMeta("CC", m.cc); }
                addMeta("Date", frappe.datetime.str_to_user(m.communication_date || m.creation));
                body.empty();
                frameWithHTML(body, msg.html, true);
                attachmentBar(msg.attachments, msg.hidden_images).appendTo(head);
                if (m.unread) {
                    await call("conversations.mark_seen", {doctype: scope, name: docName,
                        communications: JSON.stringify([m.name])});
                    m.unread = false; drawList(); onUnreadChange?.(-1);
                }
            } catch (e) {
                body.empty().append(btn("Retry loading email", () => open(m)));
            }
        }

        search.on("input", drawList);
        order.on("change", drawList);
        // Up / Down arrows move between emails in the list.
        list.on("keydown", (e) => {
            if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
            const shown = visibleRows();
            const i = shown.findIndex(m => m.name === selected);
            const next = shown[Math.min(shown.length - 1, Math.max(0, i + (e.key === "ArrowDown" ? 1 : -1)))];
            if (!next || next.name === selected) return;
            e.preventDefault();
            open(next).then(() => list.find(".ipsol-split-row.is-selected").trigger("focus"));
        });
        const first = await loadPage();
        // Open the newest unread email, otherwise the newest email.
        const start = sorted().find(m => m.unread) || sorted().find(m => !m.is_intake) || sorted()[0];
        if (start) open(start);
        return first;
    }

    // One "Customer Conversation" tab with two expandable sections that each
    // load only their own emails: customer emails and internal team emails.
    // Wide view is remembered per browser, and only applies on Opportunity forms.
    function syncWideView() {
        let saved = false;
        try { saved = localStorage.getItem("ipsol-wide-view") === "1"; } catch (e) { /* private mode */ }
        const route = frappe.get_route();
        document.body.classList.toggle("ipsol-wide-view", saved && route[0] === "Form" && route[1] === "Opportunity");
    }
    frappe.router?.on?.("change", syncWideView);

    async function renderCustomer(frm) {
        const root = shell(frm, "custom_customer_email_threads"); if (!root) return;
        syncWideView();
        autoSync(frm,"Opportunity");
        const ticket = frm.doc.name;
        root.empty();
        try {
            const top = $("<div class='ipsol-top'>").appendTo(root);
            workspaceHeading(top, frm, "Customer Conversation");
            const actions = $("<div class='ipsol-actions'>").appendTo(top);
            btn("Refresh", () => renderCustomer(frm), "btn-default btn-sm").appendTo(actions);
            btn("Link an email", () => searchAndLink(frm, "Opportunity"), "btn-default btn-sm").appendTo(actions);
            btn("Restore unlinked", () => restoreUnlinked(frm, "Opportunity"), "btn-default btn-sm").appendTo(actions);
            if (frm.__ipsolExtraActions) frm.__ipsolExtraActions(actions);

            const reference = frm.doc.custom_customer_rfq_number;
            const info = $("<div class='ipsol-info'>").appendTo(root);
            info.text(reference ? __("Emails are matched automatically using Customer RFQ Number {0}.", [reference])
                : __("Save the Customer RFQ Number to start matching this customer's emails automatically."));
            const review = $("<section class='ipsol-rfq-review'>").hide().appendTo(root);

            const sections = {};
            for (const [section, caption] of [["customer", "Customer emails"], ["internal", "Internal team emails"]]) {
                const tile = $("<details class='ipsol-tile ipsol-section'>").appendTo(root);
                const summary = $("<summary>").appendTo(tile);
                $("<strong>").text(__(caption)).appendTo(summary);
                const badges = $("<span class='ipsol-section-badges'>").appendTo(summary);
                const body = $("<div class='ipsol-detail'>").appendTo(tile);
                let loaded = false;
                const state = {unread: 0};
                const setBadges = (total, unread) => {
                    state.unread = Math.max(0, unread || 0);
                    badges.empty();
                    if (total != null) $("<span class='ipsol-count'>").text(total + " " + __(total === 1 ? "email" : "emails")).appendTo(badges);
                    if (state.unread) $("<span class='ipsol-unread'>").text(state.unread + " " + __("unread")).appendTo(badges);
                };
                const load = async () => {
                    if (loaded) return; loaded = true;
                    try {
                        await splitView(frm, section, body, (delta) => setBadges(state.total, state.unread + delta));
                    } catch (e) {
                        loaded = false;
                        body.empty().append(btn("Retry loading emails", load));
                    }
                };
                tile.on("toggle", () => { if (tile.prop("open")) load(); });
                sections[section] = {tile, setBadges, state};
            }
            sections.customer.tile.prop("open", true);

            call("conversations.customer_summary", {opportunity: ticket}).then(summary => {
                if (!root[0].isConnected) return;
                const customerTotal = Math.max(0, (summary.total || 0) - (summary.internal || 0)
                    + (summary.forwarded_customer || 0));
                sections.customer.state.total = customerTotal;
                sections.customer.setBadges(customerTotal, summary.unread);
                sections.internal.state.total = summary.internal || 0;
                sections.internal.setBadges(summary.internal || 0, 0);
                const unmatched = summary.unmatched || [];
                if (!unmatched.length) return;
                review.show().empty();
                $("<strong>").text(__("Possible emails for this Opportunity") + " (" + unmatched.length + ")").appendTo(review);
                $("<p class='ipsol-muted'>").text(__("These emails mention this inquiry but weren't linked automatically. Link the ones that belong here."))
                    .appendTo(review);
                for (const mail of unmatched) {
                    const line = $("<div class='ipsol-review-line'>").appendTo(review);
                    $("<a>").attr("href", frappe.utils.get_form_link("Communication", mail.name))
                        .text([mail.subject, mail.sender, mail.date].filter(Boolean).join(" · ")).appendTo(line);
                    btn("Link here", async () => {
                        await call("conversations.manual_link", {doctype: "Opportunity", name: ticket,
                            communication: mail.name, action: "Included", reason: "Reviewed on Opportunity"});
                        renderCustomer(frm);
                    }).appendTo(line);
                }
            }).catch(() => {});
        } catch (err) {
            root.empty().text(__("Couldn't load the Customer Conversation. Check the Email Account setup and your permissions."));
        }
    }

    async function dispatchMonitor(frm) {
        const data=await call("dispatch.dispatch_summary",{rfq:frm.doc.name});
        const d=new frappe.ui.Dialog({title:__("RFQ Email Dispatch — ")+frm.doc.name,size:"extra-large",
            fields:[{fieldtype:"HTML",fieldname:"monitor"}]});
        d.show();
        const area=d.fields_dict.monitor.$wrapper.addClass("ipsol-comms").empty();
        $("<p class='ipsol-info'>").text(data.sending_enabled
            ? __("Sending is on. Limits per sending domain each hour: {0} RFQ emails, {1} normal emails.", [data.rfq_limit, data.normal_limit])
            : __("Sending is paused in IPSOL Comms Settings. Emails wait in the queue until it is switched on."))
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

    // RFQ supplier conversations: status filters, a grid of supplier tiles
    // (unread first, then newest) and, below, the selected supplier's full
    // conversation with its actions. Tiles refresh live without closing the
    // conversation being read.
    const RFQ_FILTERS = [
        ["all", "All"], ["unread", "Unread"], ["replied", "Replied"], ["awaiting", "Awaiting"],
        ["offer", "Offer received"], ["notours", "Not our product"], ["clar", "Clarification"],
        ["noquote", "No quote"], ["bounced", "Bounced"]];
    function tileKind(t) {
        if (t.bounced || t.status === "Invalid Email") return "bounced";
        if (t.status === "Quotation Received" || (t.quotations || []).length) return "offer";
        if (t.status === "Not Our Product") return "notours";
        if (t.status === "Technical Clarification") return "clar";
        if (["No Quote", "No Stock", "Discontinued Product", "Do Not Contact"].includes(t.status)) return "noquote";
        return t.replies ? "replied" : "awaiting";
    }
    function inFilter(t, f) {
        const k = tileKind(t);
        return f === "all" || (f === "unread" && t.unread > 0) || (f === "replied" && t.replies > 0)
            || (f === "awaiting" && !t.replies && k === "awaiting") || f === k;
    }
    const STATUS_LABEL = {"Awaiting Reply": "Awaiting", "Quotation Received": "Offer received",
        "Technical Clarification": "Clarification", "Not Our Product": "Not our product", "Invalid Email": "Bounced"};
    // A supplier who wrote back but has no status yet shows as "Replied".
    const statusText = (t) => __(t.bounced ? "Bounced"
        : t.status === "Awaiting Reply" && t.replies ? "Replied" : STATUS_LABEL[t.status] || t.status);
    const userTime = (v) => {
        if (!v) return "";
        const [day, time = ""] = frappe.datetime.str_to_user(v).split(" ");
        return (text(v).slice(0, 10) === frappe.datetime.get_today() ? __("Today") : day) + (time ? " " + time.slice(0, 5) : "");
    };

    async function renderRFQ(frm) {
        const root = shell(frm, "custom_supplier_email_threads"); if (!root) return;
        autoSync(frm,"Request for Quotation");
        const ticket = frm.doc.name;
        const ui = frm.__ipsolRfq = frm.__ipsolRfq?.ticket === ticket ? frm.__ipsolRfq
            : {ticket, filter: "all", query: "", selected: null};
        root.empty().append($("<p class='ipsol-muted'>").text(__("Loading supplier conversations…")));
        let summary;
        try { summary = await call("conversations.supplier_tiles", {rfq: ticket}); }
        catch (err) { root.empty().text(__("Couldn't load supplier conversations. Check company permissions.")); return; }
        if (frm.doc.name !== ticket) return;
        root.empty();

        const top = $("<div class='ipsol-top'>").appendTo(root);
        workspaceHeading(top, frm, "Supplier Conversations");
        const actions = $("<div class='ipsol-actions'>").appendTo(top);
        const awaiting = (summary.tiles || []).filter(t => !t.replies && tileKind(t) === "awaiting").length;
        btn(__("Remind all awaiting ({0})", [awaiting]), () => manualReminder(frm), "btn-default btn-sm").appendTo(actions);
        btn("Compare offers", () => frappe.set_route("query-report", "Supplier Quotation Comparison",
            {company: frm.doc.company, request_for_quotation: ticket}), "btn-default btn-sm").appendTo(actions);
        btn("Refresh", () => renderRFQ(frm), "btn-default btn-sm").appendTo(actions);
        btn("Link an email", () => searchAndLink(frm, "Request for Quotation"), "btn-default btn-sm").appendTo(actions);
        btn("Restore unlinked", () => restoreUnlinked(frm, "Request for Quotation"), "btn-default btn-sm").appendTo(actions);
        btn("Sending status", () => dispatchMonitor(frm), "btn-default btn-sm").appendTo(actions);

        // 1) Unmatched emails right under the header: link each to a supplier,
        // or mark it not related. The first 5 show; the rest on request.
        const review = $("<section class='ipsol-rfq-review'>").hide().appendTo(root);
        const reviewHead = $("<div class='ipsol-review-head'>").appendTo(review);
        const reviewTitle = $("<strong>").appendTo(reviewHead);
        let reviewAll = false;
        const reviewMore = btn("Show all", () => { reviewAll = !reviewAll; reviewCount(); }, "btn-default btn-xs").appendTo(reviewHead);
        const reviewCount = () => {
            const lines = review.children(".ipsol-review-line");
            const n = lines.length;
            reviewTitle.text(__("Unmatched emails ({0})", [n]) + " · " + __("link each to its supplier, or mark it not related"));
            lines.each((i, el) => $(el).toggle(reviewAll || i < 5));
            reviewMore.toggle(n > 5).text(reviewAll ? __("Show first 5") : __("Show all ({0})", [n]));
            review.toggle(n > 0);
        };
        const seenReview = new Set();
        const addReview = (mail, supplierGuess) => {
            if (seenReview.has(mail.name)) return;
            seenReview.add(mail.name);
            const line = $("<div class='ipsol-review-line'>").appendTo(review);
            $("<a>").attr("href", frappe.utils.get_form_link("Communication", mail.name)).attr("target", "_blank")
                .text([mail.subject || __("(No subject)"), mail.sender, userTime(mail.date || mail.communication_date)]
                    .filter(Boolean).join(" · ")).appendTo(line);
            const done = () => { line.remove(); reviewCount(); };
            const link = async (supplierName) => {
                try {
                    await call("conversations.manual_link", {doctype: "Request for Quotation", name: ticket,
                        communication: mail.name, supplier: supplierName, action: "Included", reason: "Reviewed on RFQ"});
                    done(); alert(__("Linked to {0}", [supplierName])); refreshTiles();
                } catch (e) { frappe.msgprint(__("Couldn't link the email.")); }
            };
            const lineActs = $("<span class='ipsol-actions'>").appendTo(line);
            if (supplierGuess) btn(__("Link to {0}", [supplierGuess]), () => link(supplierGuess), "btn-default btn-xs").appendTo(lineActs);
            btn(supplierGuess ? "Other supplier" : "Link to supplier", () => frappe.prompt([{fieldtype: "Autocomplete",
                fieldname: "supplier", label: __("Supplier on this RFQ"), reqd: 1,
                options: tiles.map(t => t.supplier)}], v => link(v.supplier),
                __("Link supplier email"), __("Link")), "btn-default btn-xs").appendTo(lineActs);
            btn("Not related", async () => {
                try {
                    await call("conversations.manual_link", {doctype: "Request for Quotation", name: ticket,
                        communication: mail.name, action: "Excluded", reason: "Not related to this RFQ"});
                    done();
                } catch (e) { frappe.msgprint(__("Couldn't update the email.")); }
            }, "btn-default btn-xs").appendTo(lineActs);
            reviewCount();
        };

        // 2) Filters and search.
        const bar = $("<div class='ipsol-rfq-filters'>").appendTo(root);
        const chips = $("<div class='ipsol-filter-pills'>").appendTo(bar);
        const search = $("<input type='search' class='form-control input-sm'>").val(ui.query)
            .attr("placeholder", __("Search supplier or email")).attr("aria-label", __("Search suppliers")).appendTo(bar);
        const notes = [__("Emails link by thread, {0}, then the supplier's address.", [summary.references.join(" / ")])];
        if (!summary.sending_enabled) notes.push(__("Sending is paused in IPSOL Comms Settings: replies and reminders wait in the queue."));
        else if (!summary.reminders_enabled) notes.push(__("Automatic reminders are off in IPSOL Comms Settings."));
        $("<p class='ipsol-muted ipsol-rfq-note'>").text(notes.join(" ")).appendTo(root);

        // Bulk: mark offers as they arrive, then one click drafts every Supplier Quotation.
        const bulk = $("<div class='ipsol-actions ipsol-sq-bulk'>").insertBefore(bar);
        function drawBulk() {
            bulk.empty();
            const ready = tiles.filter(t => t.status === "Quotation Received" && !(t.quotations || []).length);
            const made = tiles.filter(t => (t.quotations || []).length).length;
            btn(__("Create Supplier Quotations ({0} marked)", [ready.length]), () => {
                if (!ready.length) {
                    frappe.msgprint(__("Open each supplier who sent an offer and click 'Mark quotation received' first."));
                    return;
                }
                const d = new frappe.ui.Dialog({title: __("Create draft Supplier Quotations"), fields: [
                    {fieldtype: "HTML", options: `<p class="text-muted">${esc(__("One draft per supplier with every RFQ item, and the supplier's offer files (PDF, Excel, drawings) attached. Enter prices, then submit."))}</p>`},
                    {fieldtype: "MultiCheck", fieldname: "suppliers", label: __("Suppliers marked 'quotation received'"),
                     options: ready.map(t => ({label: t.supplier, value: t.supplier, checked: 1}))},
                ], primary_action_label: __("Create"), primary_action(v) {
                    d.hide(); createQuotations(v.suppliers || []);
                }});
                d.show();
            }, ready.length ? "btn-primary btn-sm" : "btn-default btn-sm").appendTo(bulk);
            if (made) $("<span class='ipsol-muted'>").text(" " + __("{0} Supplier Quotations already made", [made])).appendTo(bulk);
        }
        async function createQuotations(list) {
            if (!list.length) return;
            try {
                const res = await frappe.call({method: "ipsol_comms.services.suppliers.create_quotations",
                    args: {rfq: ticket, suppliers: JSON.stringify(list)}, freeze: true,
                    freeze_message: __("Creating Supplier Quotations...")}).then(r => r.message || []);
                const lines = res.map(x => x.error ? `<li>${esc(x.supplier)}: <span class="text-danger">${esc(x.error)}</span></li>`
                    : `<li>${esc(x.supplier)}: <a href="${frappe.utils.get_form_link("Supplier Quotation", x.supplier_quotation)}">${esc(x.supplier_quotation)}</a>`
                      + ` · ${x.existed ? esc(__("already existed")) : esc(__("new draft"))} · ${esc(__("{0} files attached", [x.files]))}</li>`);
                frappe.msgprint({title: __("Supplier Quotations"), indicator: "green",
                    message: `<ul>${lines.join("")}</ul><p>${esc(__("Open each draft, enter the prices, currency, Incoterm and validity, then submit."))}</p>`});
                refreshTiles();
            } catch (e) { frappe.msgprint(__("Could not create the Supplier Quotations.")); }
        }

        // 3) One full-width row per supplier; the conversation opens inside the row.
        const list = $("<div class='ipsol-sup-list'>").appendTo(root);
        $("<p class='ipsol-muted'>").text(__("Unread and newest first. A supplier moves to the top as soon as they write."))
            .appendTo(root);

        let tiles = summary.tiles || [];
        const rows = new Map();   // supplier -> {row, head, body}
        (summary.unmatched || []).forEach(m => addReview(m, null));
        call("conversations.possible_replies", {rfq: ticket}).then(found => {
            if (root[0].isConnected) found.forEach(m => addReview(m, m.supplier));
        }).catch(() => {});

        function drawChips() {
            chips.empty();
            for (const [key, label] of RFQ_FILTERS) {
                const n = tiles.filter(t => inFilter(t, key)).length;
                if (key !== "all" && !n && ui.filter !== key) continue;
                btn(`${__(label)} ${n}`, () => { ui.filter = key; drawChips(); drawRows(); }, "btn-default btn-xs")
                    .attr("aria-pressed", String(ui.filter === key)).appendTo(chips);
            }
        }
        function fillHead(head, t) {
            head.empty().attr("aria-expanded", String(ui.selected === t.supplier));
            const kind = t.unread ? "unread" : tileKind(t);
            head.closest(".ipsol-sup-row").attr("class", "ipsol-sup-row ipsol-tk-" + kind)
                .toggleClass("is-open", ui.selected === t.supplier);
            const who = $("<span class='ipsol-sup-who'>").appendTo(head);
            $("<strong>").text(t.supplier).appendTo(who);
            $("<span class='ipsol-muted'>").text(t.email || "").appendTo(who);
            $("<span class='ipsol-status'>").text(statusText(t)).appendTo(head);
            $("<span class='ipsol-badge'>").toggleClass("is-hot", t.unread > 0)
                .text(__("{0} unread", [t.unread]) + (t.needs_reply ? " · " + __("{0} need reply", [t.needs_reply]) : "")).appendTo(head);
            $("<span class='ipsol-sup-num'>").text(__("{0} received · {1} total", [t.replies, t.total]) + (t.has_attachment ? " · 📎" : "")).appendTo(head);
            $("<span class='ipsol-sup-time'>").text(t.last_activity ? (t.last_from_supplier ? "" : __("Sent") + " ") + userTime(t.last_activity)
                : t.first_sent ? __("Sent") + " " + userTime(t.first_sent) : __("Not sent yet")).appendTo(head);
            const extra = (t.quotations || []).map(q => q.name).join(", ")
                || (t.reminders_sent >= 2 ? __("2 reminders sent") : t.reminders_sent ? __("Reminder 1 sent") : "")
                || (t.next_reminder ? __("Reminder {0}", [userTime(t.next_reminder)]) : "");
            $("<span class='ipsol-sup-extra ipsol-muted'>").text(extra).appendTo(head);
            $("<span class='ipsol-sup-chev' aria-hidden='true'>").text(ui.selected === t.supplier ? "▾" : "▸").appendTo(head);
        }
        function rowFor(t) {
            let r = rows.get(t.supplier);
            if (!r) {
                const row = $("<div class='ipsol-sup-row'>");
                const head = $("<button type='button' class='ipsol-sup-head'>").appendTo(row)
                    .on("click", () => toggle(r.t.supplier));
                const body = $("<div class='ipsol-sup-body'>").hide().appendTo(row);
                r = {row, head, body, loaded: false};
                rows.set(t.supplier, r);
            }
            r.t = t;
            fillHead(r.head, t);
            return r;
        }
        function drawRows() {
            const q = text(ui.query).trim().toLowerCase();
            const shown = tiles.filter(t => inFilter(t, ui.filter) && (!q || `${t.supplier} ${t.email || ""}`.toLowerCase().includes(q)));
            const keep = new Set(shown.map(t => t.supplier));
            for (const [name, r] of rows) if (!keep.has(name)) r.row.detach();
            // Re-appending moves rows into the new order without closing an open conversation.
            for (const t of shown) list.append(rowFor(t).row);
            list.children(".ipsol-empty").remove();
            if (!shown.length) $("<p class='ipsol-muted ipsol-empty'>").text(tiles.length ? __("No suppliers match this filter.")
                : __("No suppliers on this RFQ yet.")).appendTo(list);
        }
        function toggle(name) {
            const was = ui.selected;
            ui.selected = was === name ? null : name;
            for (const [n, r] of rows) {
                const open = n === ui.selected;
                r.body.toggle(open);
                fillHead(r.head, r.t);
                if (open && !r.loaded) { r.loaded = true; fillBody(r); }
            }
            if (ui.selected) rows.get(ui.selected).row[0].scrollIntoView({behavior: "smooth", block: "start"});
        }
        async function setStatus(t, status, after) {
            try {
                const r = await call("suppliers.set_response", {rfq: ticket, supplier: t.supplier, status});
                alert(__("{0}: {1}", [t.supplier, __(STATUS_LABEL[status] || status)]));
                after?.(r);
                refreshTiles();
            } catch (e) { frappe.msgprint(__("Couldn't update the supplier. The RFQ must be submitted.")); }
        }
        function fillBody(r) {
            const t = r.t;
            const body = r.body.empty();
            const acts = $("<div class='ipsol-actions'>").appendTo(body);
            if (t.status !== "Quotation Received")
                btn("Mark quotation received", () => setStatus(r.t, "Quotation Received"), "btn-success btn-sm").appendTo(acts);
            else if (!(t.quotations || []).length)
                btn("Create this Supplier Quotation now", () => createQuotations([t.supplier]), "btn-default btn-sm").appendTo(acts);
            btn("Not our product", () => setStatus(r.t, "Not Our Product", () => classifySupplier(frm, t.supplier,
                __("This RFQ is for: {0}. Remove the matching group from this supplier so they aren't picked for it again.",
                    [(summary.item_groups || []).join(", ") || __("these items")]))), "btn-default btn-sm").appendTo(acts);
            btn("Clarification", () => setStatus(r.t, "Technical Clarification"), "btn-default btn-sm").appendTo(acts);
            btn("No quote", () => setStatus(r.t, "No Quote"), "btn-default btn-sm").appendTo(acts);
            btn("Other status", () => changeSupplierStatus(frm, t.supplier, r.t.status), "btn-default btn-sm").appendTo(acts);
            btn("Change supplier groups", () => classifySupplier(frm, t.supplier), "btn-default btn-sm").appendTo(acts);
            if (!t.replies && t.reminders_sent < 2 && !t.bounced)
                btn("Send reminder now", () => manualReminder(frm, t.supplier), "btn-default btn-sm").appendTo(acts);
            for (const q of t.quotations || [])
                btn(__("Open {0}", [q.name]), () => frappe.set_route("Form", "Supplier Quotation", q.name), "btn-default btn-sm").appendTo(acts);
            btn("Close", () => toggle(t.supplier), "btn-default btn-sm ipsol-close").appendTo(acts);
            const conv = $("<div class='ipsol-sup-conv'>").appendTo(body);
            r.reloadConv = () => {
                conv.empty().append($("<p class='ipsol-muted ipsol-loading'>").text(__("Loading emails…")));
                return splitView(frm, null, conv, (delta) => {
                    r.t.unread = Math.max(0, r.t.unread + delta); drawChips(); fillHead(r.head, r.t);
                }, {scope: "Request for Quotation", supplier: t.supplier})
                    .catch(() => conv.empty().append(btn("Retry loading emails", r.reloadConv)));
            };
            r.reloadConv();
        }
        async function refreshTiles() {
            try {
                const fresh = await call("conversations.supplier_tiles", {rfq: ticket});
                if (frm.doc.name !== ticket || !list[0].isConnected) return;
                tiles = fresh.tiles || [];
                (fresh.unmatched || []).forEach(m => addReview(m, null));
                drawChips(); drawRows(); drawBulk();
                for (const [, r] of rows) if (r.loaded && r.body.is(":visible")) { r.loaded = false; r.body.hide(); }
                if (ui.selected && rows.get(ui.selected)) { const r = rows.get(ui.selected); r.loaded = true; r.body.show(); fillBody(r); }
            } catch (e) { /* keep the current rows */ }
        }
        ui.refreshTiles = refreshTiles;
        // After a reply: refresh only the open supplier's emails and the row order.
        ui.reloadOpen = () => {
            const r = ui.selected && rows.get(ui.selected);
            if (r?.reloadConv) r.reloadConv();
            refreshTiles();
        };
        search.on("input", () => { ui.query = search.val(); drawRows(); });
        drawChips(); drawRows(); drawBulk();
        if (ui.selected && rows.has(ui.selected)) { const s0 = ui.selected; ui.selected = null; toggle(s0); }

        // 4) Emails among our own team about this RFQ.
        const internal = $("<details class='ipsol-tile ipsol-section'>").appendTo(root);
        $("<summary>").append($("<strong>").text(__("Internal RFQ team discussion"))).appendTo(internal);
        const ibody = $("<div class='ipsol-detail'>").appendTo(internal);
        let iloaded = false;
        internal.on("toggle", () => {
            if (!internal.prop("open") || iloaded) return;
            iloaded = true;
            splitView(frm, "internal", ibody, null, {scope: "Request for Quotation"})
                .catch(() => { iloaded = false; ibody.empty().append(btn("Retry loading emails", () => internal.trigger("toggle"))); });
        });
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
        frappe.prompt([{fieldtype:"Data",fieldname:"term",label:__("RFQ reference or keyword"),default:scope === "Request for Quotation" || scope === "Purchase Order" ? frm.doc.name : frm.doc.custom_customer_rfq_number,reqd:1}],async(v)=>{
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
        if(scope==="Opportunity")renderCustomer(frm);
        else if(scope==="Purchase Order"){ if(frm.__ipsolPoRender) frm.__ipsolPoRender(); }
        else if(frm.__ipsolRfq?.ticket===frm.doc.name && frm.__ipsolRfq.reloadOpen) frm.__ipsolRfq.reloadOpen();
        else renderRFQ(frm);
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

    // Every customer document (Quotation, Sales Order / Proforma, Delivery Note,
    // Sales Invoice, Letter of Credit...) shows its case Opportunity's customer
    // conversation: same list, reader, reply / reply all / forward and counters.
    // A proxy form points the shared code at the Opportunity while drawing
    // inside the document's own Customer Conversation tab.
    async function caseProxy(frm, opportunity) {
        const opp = await frappe.db.get_doc("Opportunity", opportunity).catch(() => null);
        if (!opp) return null;
        const proxy = Object.create(frm);
        proxy.doc = opp;
        proxy.fields_dict = frm.fields_dict;
        proxy.is_new = () => false;
        proxy.is_dirty = () => false;
        return proxy;
    }

    async function renderCaseConversation(frm) {
        const field = frm.fields_dict.custom_customer_email_threads;
        if (!field || frm.is_new()) return;
        const root = field.$wrapper || $(field.wrapper);
        const opportunity = frm.doc.opportunity
            || await call("cases.case_opportunity", {doctype: frm.doc.doctype, name: frm.doc.name}).catch(() => null);
        if (!opportunity) {
            root.addClass("ipsol-comms").empty().append($("<div class='ipsol-info'>")
                .text(__("This document isn't linked to an Opportunity, so there is no customer conversation to show.")));
            return;
        }
        const proxy = await caseProxy(frm, opportunity);
        if (!proxy) return;
        proxy.__ipsolExtraActions = (actions) => {
            if (frm.doc.docstatus === 1 || !frm.meta.is_submittable)
                btn(sendLabel(frm), () => sendDocument(frm), "btn-primary btn-sm").prependTo(actions);
        };
        frm.__ipsolProxy = proxy;
        await renderCustomer(proxy);
    }

    function sendLabel(frm) {
        const titles = {"Quotation": "Send Offer to Customer", "Sales Order": "Send Proforma Invoice",
                        "Delivery Note": "Send Delivery Note", "Sales Invoice": "Send Invoice to Customer",
                        "Letter of Credit": "Email about this LC"};
        return __(titles[frm.doc.doctype] || "Send to Customer");
    }

    async function sendDocument(frm) {
        if (frm.doc.doctype === "Quotation" && frm.doc.docstatus !== 1) {
            frappe.msgprint(__("The offer can be sent once Ahmad Ali has approved the quotation.")); return;
        }
        const file = await call("cases.document_pdf", {doctype: frm.doc.doctype, name: frm.doc.name});
        if (!file.opportunity) {
            frappe.msgprint(__("This document has no Opportunity, so use the normal Email button.")); return;
        }
        const proxy = frm.__ipsolProxy || await caseProxy(frm, file.opportunity);
        if (!proxy) return;
        const isQuote = frm.doc.doctype === "Quotation";
        const ref = isQuote ? (frm.doc.custom_customer_ref || proxy.doc.custom_customer_rfq_number || "")
            : (frm.doc.po_no || "");
        const refText = ref ? (isQuote ? ` - Your Ref. ${ref}` : ` - Your PO No. ${ref}`) : "";
        const lead = isQuote ? `Thank you for your inquiry${ref ? " " + esc(ref) : ""}. Please find attached our quotation`
            : `Please find attached our ${esc(file.title.toLowerCase())}`;
        const body = `<p>Dear ${esc(frm.doc.contact_display || "Sir / Madam")},</p>` +
            `<p>${lead} <b>${esc(file.number)}</b>${isQuote ? " for your kind review" : ""}.</p>` +
            (isQuote ? "<p>We look forward to your valued order.</p>" : "");
        compose(proxy, "Opportunity", null, null, "new", null, {
            subject: `${file.title} ${file.number}${refText}`, to: frm.doc.contact_email || "", body,
            attachments: [file]});
    }

    // Kept for existing callers.
    const renderQuotationConversation = renderCaseConversation;
    const sendOffer = sendDocument;
    const sendProforma = sendDocument;

    // Urgent work is always visible: a red badge on every screen, and once a
    // day a pop-up with what is overdue or due today.
    function actionBadge() {
        if (!frappe.session || frappe.session.user === "Guest" || !frappe.boot?.user?.can_read) return;
        call("actions.badge").then(data => {
            $(".ipsol-ac-badge").remove();
            if (!data || !data.urgent) return;
            $(`<a class="ipsol-ac-badge" title="${__("Open the Action Center")}">`)
                .text(`⚠ ${data.urgent} ${__("urgent")}`)
                .on("click", () => frappe.set_route("action-center")).appendTo(document.body);
            const key = "ipsol-ac-shown-" + frappe.datetime.get_today();
            let shown = false;
            try { shown = localStorage.getItem(key) === "1"; localStorage.setItem(key, "1"); } catch (e) { /* private */ }
            if (shown || !data.top?.length) return;
            const list = data.top.map(a => `<li><b>${esc(a.title)}</b>${a.due ? " · " + esc(frappe.datetime.str_to_user(a.due)) : ""}</li>`).join("");
            const d = new frappe.ui.Dialog({title: __("{0} urgent action(s) for you", [data.urgent]),
                fields: [{fieldtype: "HTML", options: `<ul class="ipsol-ac-pop">${list}</ul>`}],
                primary_action_label: __("Open Action Center"),
                primary_action() { d.hide(); frappe.set_route("action-center"); }});
            d.show();
        }).catch(() => {});
    }
    $(document).on("app_ready", () => setTimeout(actionBadge, 1500));
    if (window.frappe?.boot?.user?.can_read) setTimeout(actionBadge, 4000);
    setInterval(actionBadge, 10 * 60 * 1000);

    // Opportunity tab "RFQ Supplier Conversation": one summary row per RFQ issued
    // against the inquiry; the full RFQ supplier workspace opens inline on click.
    // The workspace reuses renderRFQ on a light proxy, so nothing is duplicated.
    async function rfqProxy(frm, rfq, holder, rerender) {
        const doc = await frappe.db.get_doc("Request for Quotation", rfq);
        const proxy = Object.create(frm);
        proxy.doc = doc;
        proxy.doctype = "Request for Quotation";
        proxy.meta = frappe.get_meta ? frappe.get_meta("Request for Quotation") || frm.meta : frm.meta;
        proxy.fields_dict = {custom_supplier_email_threads: {$wrapper: holder, wrapper: holder[0]}};
        proxy.is_new = () => false;
        proxy.is_dirty = () => false;
        proxy.reload_doc = rerender;
        return proxy;
    }

    function setRfqTabBadge(frm, unread) {
        const tab = (frm.layout?.tabs || []).find(t => t.df?.fieldname === "custom_rfq_supplier_conversation");
        const link = tab?.tab_link || $(frm.wrapper).find('[data-fieldname="custom_rfq_supplier_conversation"]').first();
        if (!link || !link.length) return;
        const target = link.find("a, button").first().length ? link.find("a, button").first() : link;
        target.find(".ipsol-tab-badge").remove();
        if (unread) $("<span class='ipsol-badge is-hot ipsol-tab-badge'>").text(unread).css("margin-left", "6px").appendTo(target);
    }

    async function renderOpportunityRFQs(frm) {
        const field = frm.fields_dict.custom_rfq_supplier_threads;
        if (!field || frm.is_new()) return;
        const root = (field.$wrapper || $(field.wrapper)).addClass("ipsol-comms");
        root.closest(".section-body").addClass("ipsol-full-width");
        const opp = frm.doc.name;
        const ui = frm.__ipsolOppRfq = frm.__ipsolOppRfq?.opp === opp ? frm.__ipsolOppRfq : {opp, open: null};
        root.empty().append($("<p class='ipsol-muted'>").text(__("Loading RFQs…")));
        let data;
        try { data = await call("conversations.opportunity_rfqs", {opportunity: opp}); }
        catch (e) { root.empty().text(__("Couldn't load the RFQs for this inquiry.")); return; }
        if (frm.doc.name !== opp) return;
        setRfqTabBadge(frm, data.unread);
        root.empty();
        const top = $("<div class='ipsol-top'>").appendTo(root);
        workspaceHeading(top, frm, "RFQ Supplier Conversation");
        const actions = $("<div class='ipsol-actions'>").appendTo(top);
        btn("Refresh", () => renderOpportunityRFQs(frm), "btn-default btn-sm").appendTo(actions);
        const rfqs = data.rfqs || [];
        const totals = $("<div class='ipsol-kpis'>").appendTo(root);
        kpi(totals, rfqs.length, "RFQs issued");
        kpi(totals, rfqs.reduce((a, r) => a + (r.suppliers || 0), 0), "Suppliers invited");
        kpi(totals, rfqs.reduce((a, r) => a + (r.quoted || 0), 0), "Quotations received");
        kpi(totals, data.unread || 0, "Unread supplier emails");
        const waiting = rfqs.reduce((a, r) => a + (r.pending || 0), 0);
        if (waiting) kpi(totals, waiting, "Emails waiting to send");
        if (!rfqs.length) {
            $("<div class='ipsol-info'>").text(__("No RFQ has been issued against this inquiry yet.")).appendTo(root);
            return;
        }
        // RFQ switcher (one button per RFQ), then the RFQ's own Supplier Conversations
        // view, exactly as on the RFQ form. The newest RFQ with unread mail opens first.
        const bar = $("<div class='ipsol-filter-pills ipsol-opp-rfq-pills'>").css({margin: "8px 0", gap: "6px", display: "flex", "flex-wrap": "wrap"}).appendTo(root);
        const view = $("<div class='ipsol-opp-rfq-view'>").appendTo(root);
        const date = (v) => v ? frappe.datetime.str_to_user(v) : "-";
        if (!rfqs.some(r => r.name === ui.open)) ui.open = (rfqs.find(r => r.unread) || rfqs[0]).name;
        const show = async (name) => {
            ui.open = name;
            bar.children().each((i, el) => $(el).toggleClass("btn-primary", el.dataset.rfq === name).toggleClass("btn-default", el.dataset.rfq !== name));
            const holder = $("<div>").appendTo(view.empty());
            $("<p class='ipsol-muted'>").text(__("Loading supplier conversations…")).appendTo(holder);
            try {
                const proxy = await rfqProxy(frm, name, holder, () => show(name));
                if (ui.open !== name) return;
                await renderRFQ(proxy);
            } catch (e) { holder.empty().text(__("Couldn't open this RFQ's supplier conversations.")); }
        };
        for (const r of rfqs) {
            const label = `${r.name}${r.docstatus === 0 ? " (" + __("Draft") + ")" : ""} · ${r.custom_rfq_product_name || ""}`
                + ` · ${__("{0} quoted / {1}", [r.quoted, r.suppliers])}` + (r.unread ? ` · ${__("{0} unread", [r.unread])}` : "")
                + (r.pending ? ` · ${__("{0} waiting to send", [r.pending])}` : "") + ` · ${__("due {0}", [date(r.schedule_date)])}`;
            btn(label, () => show(r.name), "btn-default btn-sm").attr("data-rfq", r.name)
                .attr("title", r.linked ? __("From linked inquiry {0}", [r.opportunity]) : "").appendTo(bar);
        }
        await show(ui.open);
    }

    async function rfqTabBadge(frm) {
        if (frm.is_new() || !frm.fields_dict.custom_rfq_supplier_threads) return;
        try {
            const data = await call("conversations.opportunity_rfqs", {opportunity: frm.doc.name});
            setRfqTabBadge(frm, data.unread);
        } catch (e) { /* badge is optional */ }
    }

    window.ipsolComms={splitView,shell,btn,kpi,userTime,workspaceHeading,actionBadge,renderOpportunityRFQs,rfqTabBadge,renderCaseConversation,sendDocument,renderQuotationConversation,sendOffer,sendProforma,renderCustomer,renderRFQ,dispatchMonitor,compose,dashboard,assign,changeSupplierStatus,
        classifySupplier,searchAndLink,restoreUnlinked,manualReminder,alert,call,esc,attachmentBar};
})();

// Download / Upload (Excel or CSV) on every child table of every form. ERPNext
// shows these buttons only on tables marked "Allow Bulk Edit"; this turns them
// on everywhere. Upload is offered only while the document can still be edited.
(function () {
    function ipsolBulkEdit(frm) {
        if (!frm || !frm.fields_dict || !frm.get_docfield) return;
        const editable = !frm.doc || frm.doc.docstatus === 0;
        Object.values(frm.fields_dict).forEach((field) => {
            const grid = field && field.grid;
            if (!grid || !grid.wrapper || typeof grid.setup_allow_bulk_edit !== "function") return;
            const df = frm.get_docfield(field.df.fieldname);
            if (!df) return;
            if (!grid.__ipsolBulk) {
                grid.__ipsolBulk = true;
                if (!df.allow_bulk_edit) {
                    df.allow_bulk_edit = 1;
                    try { grid.setup_allow_bulk_edit(); } catch (e) { console.warn("[ipsol] bulk edit", field.df.fieldname, e); }
                }
            }
            $(grid.wrapper).find(".grid-upload").toggleClass("hidden", !editable || !!df.read_only);
        });
    }
    $(document).on("form-refresh", (e, frm) => ipsolBulkEdit(frm));
})();

// Activity timeline off on every form: the conversation tabs already show the
// emails, so the long Activity list under each document is hidden. The comment
// box stays; "Show activity" opens it again (remembered per browser).
(function () {
    const KEY = "ipsol-show-activity";
    const shown = () => { try { return localStorage.getItem(KEY) === "1"; } catch (e) { return false; } };
    if (!document.getElementById("ipsol-activity-css")) {
        $("<style id='ipsol-activity-css'>").text(
            "body:not(.ipsol-show-activity) .form-footer .new-timeline { display: none !important; }" +
            ".ipsol-activity-toggle { margin: 8px 0 4px; }").appendTo(document.head);
    }
    function apply() {
        document.body.classList.toggle("ipsol-show-activity", shown());
        $(".form-footer .new-timeline").each(function () {
            const tl = $(this);
            let b = tl.prev(".ipsol-activity-toggle");
            if (!b.length) b = $("<button type='button' class='btn btn-default btn-xs ipsol-activity-toggle'>")
                .insertBefore(tl).on("click", () => {
                    try { localStorage.setItem(KEY, shown() ? "0" : "1"); } catch (e) { /* private */ }
                    apply();
                });
            b.text(shown() ? __("Hide activity") : __("Show activity"));
        });
    }
    $(document).on("form-refresh", () => setTimeout(apply, 300));
    if (window.frappe?.router?.on) frappe.router.on("change", () => setTimeout(apply, 800));
    apply();
})();
