/* Legacy RFQ interface retained only until conversation cutover. */
(function () {
if (frappe.boot.ipsol_customer_conversation_app) return;
/*
 * IPSOL / NIKEON - RFQ Supplier Conversations V10
 * Client Script for Request for Quotation (Form)
 * FULL REPLACEMENT for V8/V9. Requires HTML field: custom_supplier_email_threads
 * Requires Communication custom fields (already used by V9):
 *   custom_rfq_supplier (Link -> Supplier), custom_rfq_read (Check)
 *
 * NEW IN V10 (goal: no supplier email is ever missed):
 *  1. Finds ALL emails whose subject (and optionally body) contains this RFQ's
 *     reference number, e.g. "RFQ-2026-4500002 - Request for Quotation: Pipe"
 *     -> searches 4500002, even if ERPNext never linked the email to the RFQ.
 *  2. "Possible match" safety net: emails received from supplier addresses on
 *     this RFQ (no RFQ number in subject) appear under Unmatched for review.
 *  3. "Search more..." button: search any number / keyword and pull the emails in.
 *  4. Outgoing replies always keep the RFQ number in the subject so they stay findable.
 *  5. Never refreshes or writes while the form has unsaved changes.
 *
 * Display: latest-first, one card per Communication, supplier grouping,
 * collapsible headers, safe formatted HTML, attachment links, Reply / Reply All /
 * Forward from this screen using the Frappe Communication API.
 */

// ---- V10 switches (change to false to turn a feature off) ----
var RFQ_V10_SEARCH_BODY = true;      // also look for the RFQ number inside email bodies
var RFQ_V10_SHOW_POSSIBLE = true;    // show "possible" emails from supplier addresses
var RFQ_V10_POSSIBLE_DAYS = 120;     // possible-match window after RFQ creation (days)

frappe.ui.form.on("Request for Quotation", {
    refresh(frm) {
        rfq_v11_mount(frm);
    }
});

function rfq_v5_escape(x) {
    return $("<div>").text(String(x == null ? "" : x)).html();
}

function rfq_v5_addresses(x) {
    return [...new Set((String(x || "").match(
        /[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi
    ) || []).map(v => v.toLowerCase()))];
}

function rfq_v5_key(x) {
    return String(x || "").trim().replace(/^<|>$/g, "").toLowerCase();
}

function rfq_v5_datetime(x) {
    const s = String(x || "");
    const dt = new Date(s.replace(" ", "T"));
    return !isNaN(dt.getTime()) ? dt.toLocaleString() : s;
}

// Do not inject external HTML directly into the application DOM.
// Keep common rich-email formatting and strip scripts, forms, unknown elements,
// event handlers, unsafe URLs, and unsupported CSS.
function rfq_v5_safe_html(raw, remoteImages) {
    const dom = new DOMParser().parseFromString(
        '<div id="rfq-v5-source">' + String(raw || "") + "</div>", "text/html"
    );
    const source = dom.querySelector("#rfq-v5-source") || dom.body;
    const output = document.createElement("div");
    const allowed = new Set([
        "P","DIV","SPAN","BR","STRONG","B","I","EM","U","S","SUB","SUP",
        "H1","H2","H3","H4","H5","H6","BLOCKQUOTE","PRE","CODE",
        "UL","OL","LI","TABLE","THEAD","TBODY","TFOOT","TR","TH","TD",
        "HR","A","IMG","SMALL","FONT","CENTER"
    ]);
    const forbidden = new Set([
        "SCRIPT","STYLE","IFRAME","OBJECT","EMBED","SVG","MATH","FORM",
        "INPUT","BUTTON","SELECT","TEXTAREA","VIDEO","AUDIO","META","LINK",
        "BASE","TEMPLATE","NOSCRIPT"
    ]);
    const styleAllow = [
        "color", "background-color", "font-family", "font-size", "font-weight",
        "font-style", "text-align", "text-decoration", "line-height", "vertical-align",
        "border", "border-color", "border-width", "border-style", "border-collapse",
        "padding", "padding-left", "padding-right", "padding-top", "padding-bottom",
        "margin", "margin-left", "margin-right", "margin-top", "margin-bottom",
        "width", "height", "max-width", "white-space"
    ];
    function cleanStyle(style) {
        if (!style) return "";
        const accepted = [];
        for (const key of styleAllow) {
            const val = String(style.getPropertyValue(key) || "").trim();
            if (!val || /url\s*\(|expression\s*\(|@import|[<>\\{}]/i.test(val)) continue;
            if (val.length > 125) continue;
            accepted.push(key + ":" + val);
        }
        return accepted.join(";");
    }
    function walk(node, target) {
        if (node.nodeType === 3) {
            target.appendChild(document.createTextNode(node.nodeValue));
            return;
        }
        if (node.nodeType !== 1) return;
        const tag = node.tagName.toUpperCase();
        if (forbidden.has(tag)) return;
        if (!allowed.has(tag)) {
            [...node.childNodes].forEach(child => walk(child, target));
            return;
        }
        if (tag === "IMG") {
            const src = String(node.getAttribute("src") || "").trim();
            const internal = /^\/(?:files\/|private\/files\/)/i.test(src);
            const external = /^https:\/\//i.test(src);
            if (!internal && !(remoteImages && external)) {
                const placeholder = document.createElement("span");
                placeholder.textContent = "[inline image hidden]";
                placeholder.style.color = "#94a3b8";
                target.appendChild(placeholder);
                return;
            }
        }
        const el = document.createElement(tag.toLowerCase());
        if (tag === "A") {
            const href = String(node.getAttribute("href") || "").trim();
            if (/^(https?:|mailto:)/i.test(href) || href.startsWith("/")) {
                el.setAttribute("href", href);
                el.setAttribute("target", "_blank");
                el.setAttribute("rel", "noopener noreferrer");
            }
        }
        if (tag === "IMG") {
            el.setAttribute("src", node.getAttribute("src"));
            el.setAttribute("alt", node.getAttribute("alt") || "Email image");
            el.setAttribute("loading", "lazy");
            el.style.maxWidth = "100%";
            el.style.height = "auto";
        }
        if (tag === "FONT") {
            const color = String(node.getAttribute("color") || "").trim();
            if (/^(#[0-9a-f]{3,8}|[a-z]{3,20})$/i.test(color)) el.style.color = color;
            const face = String(node.getAttribute("face") || "").trim();
            if (face && /^[a-z0-9 ,\-]{2,70}$/i.test(face)) el.style.fontFamily = face;
        }
        if (tag === "TD" || tag === "TH") {
            ["colspan","rowspan"].forEach(k => {
                const v = node.getAttribute(k);
                if (v && /^\d{1,2}$/.test(v)) el.setAttribute(k, v);
            });
        }
        const cleanedStyle = cleanStyle(node.style);
        if (cleanedStyle) el.setAttribute("style", cleanedStyle);
        [...node.childNodes].forEach(child => walk(child, el));
        target.appendChild(el);
    }
    [...source.childNodes].forEach(node => walk(node, output));
    return output.innerHTML;
}

// Remove quoted replies from the visible message, not from stored Communication.
// This preserves formatting (signature, tables, colored text) in the new portion.
function rfq_v5_new_part(content) {
    const dom = new DOMParser().parseFromString(
        '<div id="rfq-v5-body">' + String(content || "") + "</div>", "text/html"
    );
    const root = dom.querySelector("#rfq-v5-body") || dom.body;
    root.querySelectorAll(
        "blockquote, .gmail_quote, .gmail_extra, .yahoo_quoted, " +
        ".protonmail_quote, .moz-cite-prefix, #divRplyFwdMsg, [type='cite']"
    ).forEach(el => el.remove());

    const quotePatterns = [
        /^On\s+.{4,250}\bwrote\s*:\s*$/i,
        /^[-–— ]{2,}\s*Original\s+(?:Message|Mail|Email)?\s*[-–— ]{2,}$/i,
        /^Begin forwarded message\s*:/i,
        /^From\s*:\s*.+/i
    ];
    const walker = dom.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let candidate = null, matchIndex = -1;
    while (walker.nextNode()) {
        const node = walker.currentNode;
        const value = String(node.nodeValue || "");
        const lines = value.split(/\r?\n/);
        let pos = 0;
        for (const line of lines) {
            if (quotePatterns.some(rx => rx.test(line.trim()))) {
                // A stand-alone From: line is only a quote boundary when other
                // header lines follow, rather than a single From: in the new text.
                const context = value.slice(pos, pos + 400) + " " +
                    String(node.parentElement?.nextElementSibling?.textContent || "").slice(0, 250) + " " +
                    String(node.parentElement?.parentElement?.textContent || "").slice(0, 400);
                if (/^From\s*:/i.test(line.trim()) &&
                    !/(?:\bSent:|\bDate:|\bTo:|\bSubject:)/i.test(context)) {
                    pos += line.length + 1;
                    continue;
                }
                candidate = node; matchIndex = pos;
                break;
            }
            pos += line.length + 1;
        }
        if (candidate) break;
    }
    if (candidate) {
        const before = String(candidate.nodeValue || "").slice(0, matchIndex);
        let mark = candidate;
        if (before.trim()) {
            candidate.nodeValue = before;
            // everything following this content inside the same parent is quoted.
            mark = candidate.nextSibling;
        } else {
            // If the quote is its own paragraph/division, remove that block.
            const block = candidate.parentElement.closest("p,div,section,li,table");
            if (block && block !== root && root.contains(block)) mark = block;
        }
        if (mark) {
            let current = mark;
            while (current && current !== root) {
                const parent = current.parentNode;
                let sibling = current;
                while (sibling) {
                    const next = sibling.nextSibling;
                    sibling.remove();
                    sibling = next;
                }
                current = parent && parent !== root ? parent.nextSibling : root;
            }
        }
    }
    // Preserve the original if our quote stripping removed everything.
    const hasText = String(root.textContent || "").trim();
    return hasText ? root.innerHTML : String(content || "");
}

function rfq_v9_supplier_domain(address) {
    const a = (rfq_v5_addresses(address)[0] || "").toLowerCase();
    if (!a || rfq_v8_is_internal(a)) return "";
    const domain = a.split("@")[1] || "";
    const publicDomains = ["gmail.com","yahoo.com","yahoo.co.uk","outlook.com",
        "hotmail.com","live.com","icloud.com","aol.com","proton.me",
        "protonmail.com","gmx.com","mail.com","msn.com","yandex.com",
        "qq.com","163.com","googlemail.com"];
    return publicDomains.includes(domain) ? "" : domain;
}

function rfq_v9_is_received(message) {
    const direction = String(message.sent_or_received || "").toLowerCase();
    if (direction) return direction === "received";
    return !rfq_v8_is_internal(message.sender);
}

function rfq_v5_group(frm, emails) {
    const bySupplier = new Map();
    (frm.doc.suppliers || []).forEach(row => {
        if (!row.supplier) return;
        if (!bySupplier.has(row.supplier)) bySupplier.set(row.supplier, {
            name: row.supplier, addresses: new Set(), messages: [], replies: 0, unread: 0,
            quote_status: row.quote_status || ""
        });
        rfq_v5_addresses(row.email_id).forEach(a => bySupplier.get(row.supplier).addresses.add(a));
    });
    const suppliers = [...bySupplier.values()];
    const byName = new Map(), byId = new Map();
    emails.forEach(m => {
        if (m.name) byName.set(rfq_v5_key(m.name), m);
        if (m.message_id) byId.set(rfq_v5_key(m.message_id), m);
    });
    const getParent = m => {
        const key = rfq_v5_key(m.in_reply_to);
        return key && (byName.get(key) || byId.get(key));
    };
    const assigned = new Map(), ambiguous = new Set(), locked = new Set();

    // Manual links always take precedence. These are approved by the buyer.
    emails.forEach(m => {
        const linked = bySupplier.get(String(m.custom_rfq_supplier || ""));
        if (m.name && linked) {
            assigned.set(m.name, linked);
            locked.add(m.name);
            if (rfq_v9_is_received(m)) {
                rfq_v5_addresses(m.sender).filter(a => !rfq_v8_is_internal(a))
                    .forEach(a => linked.addresses.add(a));
            }
        }
    });
    // Supplier domains are only auto-matched when one supplier has that
    // non-public corporate domain on this particular RFQ. Cross-domain forwards
    // still need the manual link button.
    const domainOwners = new Map();
    suppliers.forEach(s => [...s.addresses].forEach(a => {
        const d = rfq_v9_supplier_domain(a);
        if (!d) return;
        if (!domainOwners.has(d)) domainOwners.set(d,new Set());
        domainOwners.get(d).add(s.name);
    }));

    emails.forEach(m => {
        // V10: "possible" emails (no RFQ number) are never auto-assigned by address;
        // they go to Unmatched for the buyer to confirm (reply chains may still assign them).
        if (!m.name || locked.has(m.name) || m._possible) return;
        const addr = new Set([
            ...rfq_v5_addresses(m.sender), ...rfq_v5_addresses(m.recipients),
            ...rfq_v5_addresses(m.cc)
        ]);
        const matching = suppliers.filter(s => [...s.addresses].some(a => addr.has(a)));
        if (matching.length === 1) assigned.set(m.name,matching[0]);
        else if (matching.length > 1) ambiguous.add(m.name);
        else if (rfq_v9_is_received(m)) {
            // Only the incoming sender is considered for domain matching.
            const domain = rfq_v9_supplier_domain(m.sender);
            const owners = domainOwners.get(domain);
            if (domain && owners && owners.size === 1)
                assigned.set(m.name,bySupplier.get([...owners][0]));
        }
    });
    // Follow message-id/in_reply_to chains (including alternate sender domains).
    for (let round=0;round<=emails.length;round++) {
        let changed = false;
        emails.forEach(m => {
            if (!m.name || locked.has(m.name)) return;
            const parent = getParent(m);
            if (!parent || !assigned.has(parent.name)) return;
            const target = assigned.get(parent.name);
            if (assigned.has(m.name) && assigned.get(m.name) !== target) {
                assigned.delete(m.name);
                ambiguous.add(m.name);
                changed=true;
            } else if (!assigned.has(m.name) && !ambiguous.has(m.name)) {
                assigned.set(m.name,target);
                changed=true;
            }
        });
        if (!changed) break;
    }
    const unmatched=[];
    emails.forEach(m => {
        const s=assigned.get(m.name);
        if (!s || ambiguous.has(m.name)) {unmatched.push(m);return;}
        s.messages.push(m);
        if (rfq_v9_is_received(m)) {
            s.replies++;
            if (!Number(m.custom_rfq_read || 0)) s.unread++;
        }
    });
    const newestFirst = arr => [...arr].sort((a,b) =>
        String(b.communication_date || b.creation || "").localeCompare(
            String(a.communication_date || a.creation || "")));
    return {suppliers,unmatched,newestFirst};
}

/* ================= V10: reference-number search (never miss an email) ================= */

var RFQ_V10_FIELDS = [
    "name","subject","content","sender","sender_full_name","recipients","cc",
    "communication_date","creation","sent_or_received","communication_medium","has_attachment"
];

function rfq_v10_text(html) {
    return String(html || "")
        .replace(/<style[\s\S]*?<\/style>/gi, " ")
        .replace(/<script[\s\S]*?<\/script>/gi, " ")
        .replace(/<[^>]+>/g, " ")
        .replace(/&nbsp;/gi, " ")
        .replace(/\s+/g, " ")
        .trim();
}

// Reference numbers used in supplier email subjects,
// e.g. "RFQ-2026-4500002" -> "4500002". Checks Internal RFQ No. and the document name.
function rfq_v10_ref_numbers(frm) {
    const out = [];
    [frm.doc.custom_internal_rfq_no, frm.doc.name].forEach(s => {
        const m = String(s || "").match(/(\d{6,})\s*$/);
        if (m && !out.includes(m[1])) out.push(m[1]);
    });
    return out;
}

// Search Communications by subject (and body) for a number or keyword.
async function rfq_v10_search(term) {
    const t = String(term || "").trim();
    if (t.length < 3) return [];
    const like = `%${t}%`;
    const numeric = /^\d+$/.test(t);
    const rx = numeric ? new RegExp(`(^|\\D)${t}(\\D|$)`) : null;
    const found = new Map();
    const fields = ["subject"];
    if (RFQ_V10_SEARCH_BODY) fields.push("content");
    for (const field of fields) {
        try {
            const rows = await frappe.db.get_list("Communication", {
                filters: [["communication_medium", "=", "Email"], [field, "like", like]],
                fields: RFQ_V10_FIELDS,
                order_by: "creation desc",
                limit_page_length: 100
            });
            (rows || []).forEach(r => {
                const hay = `${r.subject || ""} ${rfq_v10_text(r.content)}`;
                const ok = numeric ? rx.test(hay) : hay.toLowerCase().includes(t.toLowerCase());
                if (ok && r.name && !found.has(r.name)) found.set(r.name, r);
            });
        } catch (e) {
            console.warn("RFQ V10: search failed for", t, e);
        }
    }
    return [...found.values()];
}

// Emails RECEIVED from supplier addresses on this RFQ after it was created,
// even when the RFQ number is missing from the subject.
async function rfq_v10_possible(frm) {
    if (!RFQ_V10_SHOW_POSSIBLE || !frm.doc.creation) return [];
    const addrs = [...new Set((frm.doc.suppliers || [])
        .flatMap(r => rfq_v5_addresses(r.email_id))
        .filter(a => !rfq_v8_is_internal(a)))];
    if (!addrs.length) return [];
    try {
        const startDay = String(frm.doc.creation).split(" ")[0];
        const endDay = frappe.datetime.add_days(startDay, RFQ_V10_POSSIBLE_DAYS);
        const rows = (await frappe.call({method:"frappe.client.get_list",type:"POST",args:{doctype:"Communication",
            filters: [
                ["communication_medium", "=", "Email"],
                ["sent_or_received", "=", "Received"],
                ["sender", "in", addrs],
                ["creation", ">", frm.doc.creation],
                ["creation", "<", endDay + " 23:59:59"]
            ],
            fields: RFQ_V10_FIELDS,
            order_by: "creation desc",
            limit_page_length: 30
        }})).message;
        return rows || [];
    } catch (e) {
        console.warn("RFQ V10: possible-match search failed", e);
        return [];
    }
}

async function rfq_v10_collect(frm) {
    const result = new Map();
    const add = (m, label, possible) => {
        if (m && m.name && !result.has(m.name))
            result.set(m.name, {...m, _found_by: label, _possible: !!possible});
    };
    for (const ref of rfq_v10_ref_numbers(frm)) {
        (await rfq_v10_search(ref)).forEach(m => add(m, `RFQ # ${ref}`, false));
    }
    for (const term of (frm.__rfq_v10_terms || [])) {
        (await rfq_v10_search(term)).forEach(m => add(m, `search "${term}"`, false));
    }
    (await rfq_v10_possible(frm)).forEach(m =>
        add(m, "Possible match: supplier sender, no RFQ number", true));
    return [...result.values()];
}

function rfq_v10_search_dialog(frm) {
    frappe.prompt(
        [{
            fieldname: "term", label: "Number or keyword (subject or body)",
            fieldtype: "Data", reqd: 1,
            description: "Example: 4500002 or a supplier's quotation number. Minimum 3 characters."
        }],
        (v) => {
            const t = String(v.term || "").trim();
            if (t.length < 3) return frappe.msgprint("Enter at least 3 characters.");
            frm.__rfq_v10_terms = [...new Set([...(frm.__rfq_v10_terms || []), t])];
            rfq_v5_load(frm);
        },
        __("Search more emails"),
        __("Search")
    );
}

async function rfq_v5_load(frm) {
    if (frm.__rfq_v11_loading || frm.is_dirty()) return;
    frm.__rfq_v11_loading = true;
    try { await rfq_v11_load_impl(frm); } finally { frm.__rfq_v11_loading = false; }
}
async function rfq_v11_load_impl(frm) {
    const field = frm.fields_dict.custom_supplier_email_threads;
    if (!field) return;
    const $area = field.$wrapper || $(field.wrapper);
    if (frm.is_new()) {
        $area.html("<p>Save the RFQ before viewing supplier emails.</p>");
        return;
    }
    const docName = frm.doc.name;
    frm.__rfq_v5_open = new Set();
    $area.find("details.rfq-v5-supplier[open]").each(function() {
        frm.__rfq_v5_open.add($(this).attr("data-supplier"));
    });
    if (!$area.find("details.rfq-v5-supplier").length) {
        const preview = $("<div>").append($("<p class=\"text-muted\">").text("Loading email counts and conversations…"));
        (frm.doc.suppliers || []).forEach(r => $("<div class=\"border rounded p-2 mb-2\">").text((r.supplier_name || r.supplier) + " — checking responses…").appendTo(preview));
        $area.empty().append(preview);
    }
    try {
        const result = await frappe.call({
            method: "frappe.desk.form.load.get_communications",
            args: {doctype:"Request for Quotation", name:docName, start:0, limit:200}
        });
        if (frm.doc.name !== docName) return;
        const unique = new Map();
        (result.message || []).filter(m => m.communication_medium === "Email")
            .forEach(m => { if (m.name) unique.set(m.name, {...m}); });

        // V10: add emails found by RFQ number / extra searches / possible supplier mails
        const extra = await rfq_v10_collect(frm);
        if (frm.doc.name !== docName) return;
        extra.forEach(m => { if (m.name && !unique.has(m.name)) unique.set(m.name, {...m}); });

        const emails = [...unique.values()];
        let threadsReadable = true, attachmentsReadable = true;
        let mappingAvailable = true, readTrackingAvailable = true;
        const names = emails.map(m => m.name);
        for (let i = 0; i < names.length; i += 40) {
            const batch = names.slice(i,i+40);
            try {
                let rows=[];
                try {
                    rows=await frappe.db.get_list("Communication",{
                        filters:[["name","in",batch]],
                        fields:["name","message_id","in_reply_to","sent_or_received",
                            "has_attachment","custom_rfq_supplier","custom_rfq_read"],
                        limit_page_length:40
                    });
                } catch (customErr) {
                    mappingAvailable=false;readTrackingAvailable=false;
                    rows=await frappe.db.get_list("Communication",{
                        filters:[["name","in",batch]],
                        fields:["name","message_id","in_reply_to","sent_or_received","has_attachment"],
                        limit_page_length:40
                    });
                }
                (rows || []).forEach(row => Object.assign(unique.get(row.name),row));
                if ((rows || []).length < batch.length) threadsReadable=false;
            } catch (e) {threadsReadable=false;mappingAvailable=false;readTrackingAvailable=false;}
            try {
                const files = await frappe.db.get_list("File", {
                    filters: [["attached_to_doctype","=","Communication"],
                              ["attached_to_name","in",batch]],
                    fields: ["name","file_name","file_url","attached_to_name","is_private"],
                    limit_page_length: 300
                });
                (files || []).forEach(f => {
                    const m = unique.get(f.attached_to_name);
                    if (!m) return;
                    if (!m._rfq_files) m._rfq_files = [];
                    m._rfq_files.push(f);
                });
            } catch (e) { attachmentsReadable = false; }
        }
        // get_communications itself may include File URLs for each Communication.
        emails.forEach(m => {
            if (m._rfq_files && m._rfq_files.length) return;
            try {
                const original = typeof m.attachments === "string"
                    ? JSON.parse(m.attachments) : m.attachments;
                if (Array.isArray(original)) m._rfq_files = original;
            } catch (e) { /* leave attachments unknown */ }
        });
        if (frm.doc.name !== docName) return;
        rfq_v5_render(frm, emails, {threadsReadable,attachmentsReadable,
            limited:emails.length>=200,mappingAvailable,readTrackingAvailable,
            refNos: rfq_v10_ref_numbers(frm)});
    } catch (e) {
        console.error("RFQ Supplier Conversations V10:",e);
        $area.html('<div class="alert alert-warning">Cannot load RFQ communications. Check permissions and browser console.</div>');
    }
}

function rfq_v5_render(frm, emails, flags) {
    const field = frm.fields_dict.custom_supplier_email_threads;
    const $area = field.$wrapper || $(field.wrapper);
    const {suppliers,unmatched,newestFirst} = rfq_v5_group(frm, emails);
    const esc = rfq_v5_escape;
    const openBefore = frm.__rfq_v5_open || new Set();
    const unmatchedUnread=unmatched.filter(m=>rfq_v9_is_received(m) &&
        !Number(m.custom_rfq_read || 0)).length;
    const unreadTotal=suppliers.reduce((sum,s)=>sum+s.unread,0)+unmatchedUnread;
    const foundCount = emails.filter(m => m._found_by && !m._possible).length;
    const possibleCount = emails.filter(m => m._possible).length;
    const seenKey = suppliers.flatMap(s=>s.messages.filter(m=>rfq_v9_is_received(m) &&
        !Number(m.custom_rfq_read || 0)).map(m=>m.name)).concat(
        unmatched.filter(m=>rfq_v9_is_received(m) &&
            !Number(m.custom_rfq_read || 0)).map(m=>m.name)).sort().join("|");
    if (flags.readTrackingAvailable && seenKey && frm.__rfq_v9_last_unread_key !== seenKey) {
        frappe.show_alert({message:`${unreadTotal} unread supplier reply(s) on ${frm.doc.name}`,indicator:"orange"},7);
    }
    frm.__rfq_v9_last_unread_key=seenKey;

    function attachments(message) {
        const files = message._rfq_files || [];
        return files.map(f => {
            const path = String(f.file_url || "").trim();
            const isSafe = path.startsWith("/") && !path.startsWith("//") &&
                !/\\|[<>]/.test(path);
            let filename = f.file_name || (path.split("/").pop() || "Attachment");
            try { if (!f.file_name) filename = decodeURIComponent(filename); }
            catch (e) { /* retain raw filename */ }
            return isSafe ? `<a href="${esc(path)}" target="_blank" rel="noopener noreferrer" style="display:inline-block;margin:4px 9px 4px 0;">📎 ${esc(filename)}</a>` :
                `<span style="display:inline-block;margin:4px 8px 4px 0;">📎 ${esc(filename)}</span>`;
        }).join("");
    }

    function emailCard(m, supplierIndex, groupIndex) {
        const latest = rfq_v5_new_part(m.content);
        const html = rfq_v5_safe_html(latest, false);
        const hasAttachments = ((m._rfq_files || []).length > 0) || !!m.has_attachment;
        const incoming = String(m.sent_or_received || "").toLowerCase() === "received";
        const origDate = m.communication_date || m.creation || "";
        const isUnmatched = groups[groupIndex] && groups[groupIndex].kind === "unmatched";
        const manualCheck = isUnmatched && flags.mappingAvailable
            ? `<label style="display:inline-flex;align-items:center;gap:6px;margin:0 0 8px;">
                <input class="rfq-v9-map-check" type="checkbox" value="${esc(m.name)}"> Link this email to a supplier</label>` : "";
        const unreadLabel = flags.readTrackingAvailable && incoming && !Number(m.custom_rfq_read || 0)
            ? '<span style="display:inline-block;margin-left:5px;font-weight:700;color:#bd4c2c;">NEW</span>' : "";
        const foundLabel = m._found_by
            ? `<span style="display:inline-block;margin-left:6px;font-size:11px;font-weight:500;color:${m._possible ? '#92400e' : '#6d28d9'};background:${m._possible ? '#fef3c7' : '#ede9fe'};padding:1px 6px;border-radius:4px;">${m._possible ? esc(m._found_by) : "Found by " + esc(m._found_by)}</span>`
            : "";
        return `<article class="rfq-v5-mail" data-group="${groupIndex}" data-comm="${esc(m.name)}" style="margin:10px 0;background:#fff;border:1px solid #dfe5ed;border-radius:10px;overflow:hidden;color:#243247;">
          <div style="padding:12px 14px;border-bottom:1px solid #eef1f6;">
            ${manualCheck}
            <div style="display:flex;justify-content:space-between;align-items:start;gap:8px;flex-wrap:wrap;">
              <div style="font-weight:600;overflow-wrap:anywhere;">${esc(m.sender_full_name || m.sender || "Unknown Sender")}
                ${hasAttachments ? '<span title="Message has attachment(s)" style="margin-left:5px;">📎</span>' : ""}${unreadLabel}${foundLabel}
              </div>
              <div style="display:flex;gap:5px;align-items:center;flex-wrap:wrap;">
                <span style="font-size:11px;color:${incoming?'#168262':'#64748b'};margin-right:6px;">${incoming?'Received':'Sent'}</span>
                <button type="button" class="btn btn-xs btn-default rfq-v5-action" data-group="${groupIndex}" data-comm="${esc(m.name)}" data-action="reply">↩ Reply</button>
                <button type="button" class="btn btn-xs btn-default rfq-v5-action" data-group="${groupIndex}" data-comm="${esc(m.name)}" data-action="replyall">↩ Reply All</button>
                <button type="button" class="btn btn-xs btn-default rfq-v5-action" data-group="${groupIndex}" data-comm="${esc(m.name)}" data-action="forward">↪ Forward</button>
              </div>
            </div>
            <div style="font-size:12px;color:#6b7585;margin-top:3px;">${esc(rfq_v5_datetime(origDate))}${m.subject ? " · " + esc(m.subject) : ""}</div>
            <details style="margin-top:5px;font-size:12px;">
              <summary style="cursor:pointer;color:#526a83;">To: ${esc(m.recipients || "(unknown)")} · Show details</summary>
              <table style="margin-top:7px;font-size:12px;border-collapse:collapse;">
                <tr><td style="padding:3px 8px 3px 0;color:#64748b;">From:</td><td style="overflow-wrap:anywhere;">${esc(m.sender || "")}</td></tr>
                <tr><td style="padding:3px 8px 3px 0;color:#64748b;">To:</td><td style="overflow-wrap:anywhere;">${esc(m.recipients || "")}</td></tr>
                <tr><td style="padding:3px 8px 3px 0;color:#64748b;">CC:</td><td style="overflow-wrap:anywhere;">${esc(m.cc || "—")}</td></tr>
                <tr><td style="padding:3px 8px 3px 0;color:#64748b;">Date:</td><td>${esc(origDate)}</td></tr>
                <tr><td style="padding:3px 8px 3px 0;color:#64748b;">Subject:</td><td>${esc(m.subject || "")}</td></tr>
              </table>
            </details>
          </div>
          <div class="rfq-v5-content" data-raw="${esc(m.name)}" style="padding:13px 15px;overflow-wrap:anywhere;font-size:13px;line-height:1.55;overflow-x:auto;">
            ${html || '<em>(No new content; open original Activity for full email)</em>'}
          </div>
          ${hasAttachments ? `<div style="margin:0 14px 10px;padding-top:9px;border-top:1px solid #eef1f6;font-size:12px;">${attachments(m) || "📎 Attachment listed; open original Activity to access."}</div>` : ""}
          ${/(?:<img\b|cid:)/i.test(String(latest || "")) ? `<div style="padding:0 14px 12px;"><button type="button" class="btn btn-default btn-xs rfq-v5-images" data-comm="${esc(m.name)}" data-group="${groupIndex}">Show external email images</button></div>` : ""}
        </article>`;
    }

    const groups = [...suppliers.map(s => ({...s, kind:"supplier"}))].sort((a,b) => Number(!!b.unread)-Number(!!a.unread) || String(newestFirst(b.messages)[0]?.communication_date || "").localeCompare(String(newestFirst(a.messages)[0]?.communication_date || "")));
    if (unmatched.length) groups.push({name:"Unmatched / Ambiguous Emails",addresses:new Set(),
        messages:unmatched,replies:0,kind:"unmatched"});

    const termsActive = (frm.__rfq_v10_terms || []).length > 0;
    const searchInfo = [
        flags.refNos && flags.refNos.length ? `Searching RFQ # ${flags.refNos.join(", ")}` : "No RFQ reference number found to search",
        foundCount ? `${foundCount} found by number/search` : "",
        possibleCount ? `${possibleCount} possible match(es)` : ""
    ].filter(Boolean).join(" · ");

    let html = `<div style="padding:8px 0;">
      <div style="display:flex;justify-content:space-between;gap:12px;align-items:center;margin-bottom:12px;">
        <div><h4 style="margin:0;">Supplier Conversations</h4><small>${emails.length} email(s) on this RFQ · ${esc(searchInfo)}</small></div>
        <div style="display:flex;gap:7px;flex-wrap:wrap;">
          <button class="btn btn-default btn-sm rfq-v9-reminders" type="button">Remind suppliers with 0 replies</button>
          <button class="btn btn-default btn-sm rfq-v10-search" type="button">Search more…</button>
          ${termsActive ? '<button class="btn btn-default btn-sm rfq-v10-clear" type="button">Clear extra searches</button>' : ''}
          <button class="btn btn-default btn-sm rfq-v5-refresh" type="button">Refresh Messages</button>
        </div>
      </div>`;
    if (flags.readTrackingAvailable && unreadTotal)
        html += `<div class="alert alert-warning" style="font-size:13px;margin:8px 0;">📬 <b>${unreadTotal} new incoming email(s)</b> — open a matched supplier conversation to mark its replies read. Review unmatched messages separately.</div>`;
    if (!flags.mappingAvailable)
        html += '<div class="alert alert-warning" style="font-size:12px;">Manual supplier linking unavailable. Add Communication.custom_rfq_supplier (Link → Supplier) and verify Communication write permissions.</div>';
    if (!flags.readTrackingAvailable)
        html += '<div class="alert alert-warning" style="font-size:12px;">Unread tracking unavailable. Add Communication.custom_rfq_read (Check) and verify permissions.</div>';
    if (!flags.threadsReadable) html += '<p class="alert alert-warning" style="font-size:12px;">Thread references could not be read. Replies from alternate addresses may remain unmatched.</p>';
    if (!flags.attachmentsReadable) html += '<p class="text-muted" style="font-size:12px;">Attachment details may be limited by File permissions.</p>';
    if (flags.limited) html += '<p class="text-muted" style="font-size:12px;">Only the latest 200 linked emails were loaded.</p>';

    groups.forEach((g,index) => {
        const messages = newestFirst(g.messages);
        const info = g.kind === "supplier"
            ? `${g.replies} supplier reply(s) · ${messages.length} total email(s)`
            : `${messages.length} unmatched email(s)`;
        const addresses = [...g.addresses].join(", ");
        const warn = g.kind === "unmatched";
        html += `<details class="rfq-v5-supplier" data-supplier="${esc(g.name)}" data-group="${index}" style="border:1px solid ${warn?'#eab777':'#dce5ef'};border-radius:10px;margin-bottom:10px;background:#fff;">
          <summary style="padding:13px 15px;cursor:pointer;">
             <strong>${esc(g.name)}</strong>
             <div style="font-size:12px;color:#63758b;margin-top:2px;">${esc(addresses)}</div>
             <div style="font-size:12px;color:${g.replies?'#12815b':'#667587'};margin-top:5px;">${esc(info)}${flags.readTrackingAvailable && g.unread ? `<strong style="color:#bd4c2c;margin-left:12px;">${g.unread} new</strong>` : ""}</div>
          </summary>
          <div style="padding:0 14px 14px;">
            ${warn ? `<p class="text-muted">These emails were found by RFQ number or search, or came from a supplier address, but could not be matched to exactly one supplier. Tick the ones that belong to a supplier and link them.</p>
                <button type="button" class="btn btn-primary btn-sm rfq-v9-link-selected" data-group="${index}" ${flags.mappingAvailable?'':'disabled'}>Link selected emails to supplier</button>` : ''}
            ${messages.length && !warn ? `<div style="display:flex;align-items:center;gap:7px;padding:10px 0 2px;flex-wrap:wrap;">
              <button type="button" class="btn btn-primary btn-sm rfq-v5-action" data-group="${index}" data-comm="${esc(messages[0].name)}" data-action="reply">↩ Reply</button>
              <button type="button" class="btn btn-default btn-sm rfq-v5-action" data-group="${index}" data-comm="${esc(messages[0].name)}" data-action="replyall">↩ Reply All</button>
              <button type="button" class="btn btn-default btn-sm rfq-v5-action" data-group="${index}" data-comm="${esc(messages[0].name)}" data-action="forward">↪ Forward</button>
              <small class="text-muted">Actions target the latest email</small>
            </div>` : ''}
            <div class="ipsol-lazy-mails">${openBefore.has(g.name) ? (messages.length ? messages.map(m => emailCard(m,index,index)).join("") : '<p class="text-muted">No messages yet.</p>') : ""}</div>
          </div>
        </details>`;
    });
    html += '</div>';
    $area.html(html);
    $area.find("details.rfq-v5-supplier").on("toggle.ipsolLazy", function() {
        if (!this.open) return;
        const index = Number($(this).attr("data-group"));
        const target = $(this).find(".ipsol-lazy-mails");
        if (target.children().length || !groups[index]) return;
        const messages = newestFirst(groups[index].messages);
        target.html(messages.length ? messages.map(m => emailCard(m,index,index)).join("") : '<p class="text-muted">No messages yet.</p>');
    });
    $area.find("details.rfq-v5-supplier").each(function() {
        if (openBefore.has($(this).attr("data-supplier"))) $(this).prop("open",true);
    });
    $area.find(".rfq-v5-refresh").on("click", () => rfq_v5_load(frm));
    $area.find(".rfq-v5-supplier").each(function () {
        const group = groups[Number($(this).attr("data-group"))];
        if (!group || group.kind !== "supplier") return;
        const button = $("<button type='button' class='btn btn-default btn-xs'>Manage Supplier Classification</button>");
        $(this).children("summary").append($("<div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;margin-bottom:6px'>").append(button));
        const actions = $("<span class='ipsol-supplier-actions' style='display:flex;gap:8px;flex-wrap:wrap;margin-top:6px'></span>").appendTo($(this).children("summary"));
        const addAction = (label, handler) => $("<button type='button' class='btn btn-default btn-xs'></button>").text(label).appendTo(actions).on("click", async (event) => {
            event.preventDefault(); event.stopPropagation();
            await handler();
        });
        const args = () => ({rfq:frm.doc.name,supplier:group.name});
        addAction("Response Status", () => {
            frappe.prompt([{fieldname:"status",label:"Supplier Response",fieldtype:"Select",reqd:1,
                options:["","Will Quote","Quotation Received","Technical Clarification","No Stock","No Quote","Not Our Product","Invalid Email","Discontinued Product","Do Not Contact"].join("\n"),
                default:(frm.doc.suppliers||[]).find(r=>r.supplier===group.name)?.ipsol_response_status||""}],
                async ({status}) => {
                    const result = await frappe.call({method:"ipsol_rfq_manager.supplier_development.set_response",args:{...args(),status},freeze:true});
                    if(result.message?.supplier_quotation) showQuotation(result.message.supplier_quotation);
                    const row=(frm.doc.suppliers||[]).find(r=>r.supplier===group.name);
                    if(row) row.ipsol_response_status=status;
                    frappe.show_alert({message:"Response status saved: "+status,indicator:"green"});
                    statusLabel.text(status);
                },"Supplier Response Status","Save");
        });
        const statusLabel=$("<span class='text-muted small'></span>").text((frm.doc.suppliers||[]).find(r=>r.supplier===group.name)?.ipsol_response_status||"").appendTo(actions);
        const quoteLabel = $("<span class='small'></span>").appendTo(actions);
        function showQuotation(name) {
            quoteLabel.empty();
            $("<a href='#'>").text(name).on("click", e=>{e.preventDefault();e.stopPropagation();frappe.set_route("Form","Supplier Quotation",name);}).appendTo(quoteLabel);
        }
        addAction("Supplier Quotations", async ()=>{
            const {message:quotes}=await frappe.call({method:"ipsol_rfq_manager.supplier_development.quotation_links",args:args(),freeze:true});
            const d=new frappe.ui.Dialog({title:"Supplier Quotations",fields:[{fieldname:"list",fieldtype:"HTML"}]});
            const wrap=d.fields_dict.list.$wrapper.empty();
            if(!(quotes||[]).length) $("<p>").text("No quotations yet. Mark Quotation Received to create a draft.").appendTo(wrap);
            (quotes||[]).forEach(q=>{
                const row=$("<div class='mb-2'>").appendTo(wrap);
                $("<a href='#'>").text(q.name+" - "+(["Draft","Submitted","Cancelled"][q.docstatus]||"Unknown")).on("click",e=>{e.preventDefault();d.hide();frappe.set_route("Form","Supplier Quotation",q.name);}).appendTo(row);
                if(q.docstatus===0) $("<button type='button' class='btn btn-xs btn-default ml-2'>Attach offer email</button>").appendTo(row).on("click",()=>{
                    frappe.prompt([{fieldname:"communication",label:"Linked incoming email",fieldtype:"Link",options:"Communication",reqd:1,get_query:()=>({filters:{reference_doctype:"Request for Quotation",reference_name:frm.doc.name,sent_or_received:"Received",custom_rfq_supplier:group.name}})}],async v=>{
                        const r=await frappe.call({method:"ipsol_rfq_manager.supplier_development.attach_offer_email",args:{...args(),quotation:q.name,communication:v.communication},freeze:true});
                        frappe.show_alert({message:"Attachments copied: "+(r.message?.attached||0),indicator:"green"});
                    },"Attach Supplier Offer","Attach");
                });
            });
            d.show();
        });
        addAction("Suggest Response", ()=>{
            frappe.prompt([{fieldname:"communication",label:"Linked incoming email",fieldtype:"Link",options:"Communication",reqd:1,get_query:()=>({filters:{reference_doctype:"Request for Quotation",reference_name:frm.doc.name,sent_or_received:"Received",custom_rfq_supplier:group.name}})}],async v=>{
                const r=await frappe.call({method:"ipsol_rfq_manager.workflow_assistant.supplier_suggestion",args:{...args(),communication:v.communication},freeze:true});
                const d=new frappe.ui.Dialog({title:"Free Response Assistant",fields:[{fieldname:"result",fieldtype:"HTML"}]});
                $("<p>").text((r.message.suggestions||[]).join(", ")||"No confident keyword match.").appendTo(d.fields_dict.result.$wrapper);
                $("<p>").text("Review the original email before manually changing response status.").appendTo(d.fields_dict.result.$wrapper);
                d.show();
            },"Suggest Supplier Response","Analyze");
        });
        addAction("Update Email", async () => {
            const {message:doc}=await frappe.call("frappe.client.get",{doctype:"Supplier",name:group.name});
            frappe.prompt([{fieldname:"email",label:"New Supplier Email",fieldtype:"Data",options:"Email",reqd:1,default:doc.email_id||""}],
                async ({email})=>{
                    await frappe.call({method:"ipsol_rfq_manager.supplier_development.correct_email",args:{...args(),email},freeze:true});
                    frappe.show_alert({message:"Supplier master email updated for future RFQs",indicator:"green"});
                },"Correct Supplier Email","Save");
        });
        addAction("Email Health", async ()=>{
            const {message:m}=await frappe.call("ipsol_rfq_manager.supplier_development.email_health",args());
            const d=new frappe.ui.Dialog({title:"Supplier Email Health",fields:[{fieldname:"health",fieldtype:"HTML"}]});
            const wrap=d.fields_dict.health.$wrapper.empty();
            $("<p>").text(m.email||"No email").appendTo(wrap);
            $("<p>").text(m.status).appendTo(wrap);
            d.show();
        });
        addAction("Supplier Performance", async ()=>{
            const {message:m}=await frappe.call({method:"ipsol_rfq_manager.supplier_development.performance",args:args(),freeze:true});
            const d=new frappe.ui.Dialog({title:"Supplier Performance: "+group.name,fields:[{fieldname:"stats",fieldtype:"HTML"}]});
            const wrap=d.fields_dict.stats.$wrapper.empty();
            for(const [label,key] of [["Submitted RFQs","submitted_rfqs"],["Queued RFQs (not confirmed delivery)","queued_rfqs"],["Recorded responses","recorded_responses"],["Recorded quotations","recorded_quotations"]]){
                $("<p>").text(label+": "+Number(m[key]||0)).appendTo(wrap);
            }
            $("<p class='text-muted'>").text("Based on accessible submitted RFQs and manually recorded response statuses.").appendTo(wrap);
            d.show();
        });

        button.on("click", async (event) => {
            event.preventDefault(); event.stopPropagation();
            const {message: values} = await frappe.call("ipsol_rfq_manager.classification.get_classification", {supplier:group.name});
            const fields = [{fieldname:"supplier_group",label:"Primary Supplier Group",fieldtype:"Link",options:"Supplier Group",reqd:1,default:values.supplier_group}];
            for(let i=1;i<=9;i++) {
                const key="ipsol_secondary_group_"+i;
                fields.push({fieldname:key,label:"Secondary Supplier Group "+i,fieldtype:"Link",options:"Supplier Group",default:values[key]});
            }
            fields.push({fieldname:"ipsol_verification",label:"Verification",fieldtype:"Select",options:["Unverified","Verified","Preferred","Under Review","Blocked"].join("\n"),default:values.ipsol_verification||"Unverified"},
                {fieldname:"ipsol_product_notes",label:"Product Capability Notes",fieldtype:"Small Text",default:values.ipsol_product_notes},
                {fieldname:"reason",label:"Reason for change",fieldtype:"Small Text",reqd:1});
            const d = new frappe.ui.Dialog({title:"Supplier Classification: "+group.name,fields,primary_action_label:"Save Classification",primary_action:async (v)=>{
                d.disable_primary_action();
                try {
                    for(let i=1;i<=9;i++) {const key="ipsol_secondary_group_"+i; v[key]=v[key]||"";}
                    await frappe.call({method:"ipsol_rfq_manager.classification.save_classification",args:{supplier:group.name,values:JSON.stringify(v),reason:v.reason,rfq:frm.doc.name},freeze:true});
                    d.hide(); frappe.show_alert({message:"Supplier classification updated",indicator:"green"});
                } finally {d.enable_primary_action();}
            }});
            d.show();
        });
    });
    $area.find(".rfq-v10-search").on("click", () => rfq_v10_search_dialog(frm));
    $area.find(".rfq-v10-clear").on("click", () => {
        frm.__rfq_v10_terms = [];
        rfq_v5_load(frm);
    });
    $area.find(".rfq-v9-reminders").on("click", () =>
        rfq_v9_reminder_dialog(frm,suppliers,unmatched));
    $area.find(".rfq-v9-link-selected").on("click", function(event) {
        event.preventDefault();event.stopPropagation();
        const names=$area.find(".rfq-v9-map-check:checked").map((i,el)=>el.value).get();
        if (!names.length) return frappe.msgprint("Select one or more unmatched emails first.");
        rfq_v9_link_dialog(frm,names,suppliers);
    });
    $area.find("details.rfq-v5-supplier").on("toggle",function() {
        if (!this.open || !flags.readTrackingAvailable) return;
        const group=groups[Number($(this).attr("data-group"))];
        if (group && group.kind === "supplier")
            rfq_v9_mark_group_read(frm,group);
    });
    $area.off("click.ipsolMail", ".rfq-v5-action").on("click.ipsolMail", ".rfq-v5-action", function(event) {
        event.preventDefault(); event.stopPropagation();
        const group = groups[Number($(this).attr("data-group"))];
        const comm = emails.find(m => m.name === $(this).attr("data-comm"));
        if (!comm || !group || group.kind !== "supplier") return;
        rfq_v5_compose(frm,group,comm, $(this).attr("data-action"),
            newestFirst(group.messages));
    });
    $area.off("click.ipsolImages", ".rfq-v5-images").on("click.ipsolImages", ".rfq-v5-images", function(event) {
        event.preventDefault(); event.stopPropagation();
        const name = $(this).attr("data-comm");
        const m = emails.find(x => x.name === name);
        if (!m) return;
        const $body = $(this).closest("article").find(".rfq-v5-content");
        $body.html(rfq_v5_safe_html(rfq_v5_new_part(m.content), true));
        $(this).remove();
    });
}

/* Full RFQ history per reply + company-specific Email Account signature. */
function rfq_v6_sort_newest(messages) {
    return [...messages].sort((a,b) =>
        String(b.communication_date || b.creation || "").localeCompare(
            String(a.communication_date || a.creation || "")));
}

// Supply the entire HISTORY from ERPNext Communications, not from the
// already-quoted bodies of newer emails. This avoids exponentially nested quotes.
function rfq_v6_history_html(conversation, fullBody) {
    const esc = rfq_v5_escape;
    const unique = new Map();
    (conversation || []).forEach(m => {
        if (m && m.name) unique.set(m.name, m);
    });
    const ordered = rfq_v6_sort_newest([...unique.values()]);
    const chunks = ordered.map((m, i) => {
        const original = fullBody ? String(m.content || "") : rfq_v5_new_part(m.content || "");
        const safe = rfq_v5_safe_html(original, false);
        const from = esc(m.sender_full_name
            ? `${m.sender_full_name} <${m.sender || ""}>`
            : (m.sender || "Unknown sender"));
        const date = esc(rfq_v5_datetime(m.communication_date || m.creation || ""));
        const to = esc(m.recipients || "");
        const cc = esc(m.cc || "");
        return `<div style="margin:12px 0 0;padding:10px 12px;border-left:3px solid #cbd5e1;background:#f8fafc;">
          <div style="font-size:12px;color:#475569;margin-bottom:7px;">
            <strong>From:</strong> ${from}<br>
            <strong>Date:</strong> ${date}<br>
            <strong>To:</strong> ${to}${cc ? `<br><strong>CC:</strong> ${cc}` : ""}<br>
            <strong>Subject:</strong> ${esc(m.subject || "")}
          </div>
          <div>${safe || "<em>(No readable message content)</em>"}</div>
        </div>`;
    });
    return {
        count: ordered.length,
        html: `<div style="margin-top:15px;border-top:1px solid #cbd5e1;padding-top:10px;">
          ${chunks.join("")}
        </div>`
    };
}

// Read the sender's ERPNext Email Account signature so IPSOL and NIKEON
// signatures cannot be accidentally interchanged.
async function rfq_v6_account_signature(sender) {
    const address = (rfq_v5_addresses(sender || "")[0] || "").toLowerCase();
    if (!address) return "";
    try {
        const result = await frappe.db.get_value(
            "Email Account", {email_id: address, enable_outgoing: 1},
            ["signature"]
        );
        const raw = result && result.message && result.message.signature;
        return raw ? rfq_v5_safe_html(raw, true) : "";
    } catch (err) {
        console.warn("RFQ V6: Cannot read Email Account signature", err);
        return "";
    }
}

// ------- Correct sender, primary supplier recipient, CC, and signature -------
// Both are OUR domains. Never treat a message from one company as a supplier
// just because the open RFQ belongs to the other company.
function rfq_v8_is_internal(value) {
    const address = (rfq_v5_addresses(value)[0] || "").toLowerCase();
    return address.endsWith("@ipsol-intl.com") || address.endsWith("@ngt-fzco.ae");
}

async function rfq_v8_outgoing_accounts(domain) {
    try {
        const rows = await frappe.db.get_list("Email Account", {
            filters: {enable_outgoing: 1},
            fields: ["name", "email_id"],
            limit_page_length: 100
        });
        return [...new Set((rows || []).map(r =>
            (rfq_v5_addresses(r.email_id || r.name)[0] || "").toLowerCase()
        ).filter(a => a.endsWith(domain)))].sort();
    } catch (err) {
        console.warn("RFQ V8: Outgoing Email Account list unavailable", err);
        return []; // User can still manually enter an authorized account.
    }
}

function rfq_v8_suggest_sender(conversation, accounts, domain) {
    const ordered = rfq_v6_sort_newest(conversation || []);
    const previous = ordered.find(m =>
        String(m.sent_or_received || "").toLowerCase() === "sent" &&
        rfq_v5_addresses(m.sender).some(a => a.endsWith(domain))
    );
    const candidate = previous ? rfq_v5_addresses(previous.sender)[0] : "";
    if (candidate && (!accounts.length || accounts.includes(candidate))) return candidate;
    // Do not guess between multiple company accounts. Require explicit selection.
    if (accounts.length === 1) return accounts[0];
    const userEmail = (rfq_v5_addresses(frappe.session.user)[0] || "").toLowerCase();
    if (userEmail && accounts.includes(userEmail)) return userEmail;
    return "";
}

function rfq_v8_recipients(supplier, original, mode, conversation, from, otherSuppliers) {
    if (mode === "forward") return {to: "", cc: []};
    const ordered = rfq_v6_sort_newest(conversation || []);
    const originalSender = rfq_v5_addresses(original.sender)[0] || "";
    const latestIncoming = ordered.find(m =>
        String(m.sent_or_received || "").toLowerCase() === "received" &&
        rfq_v5_addresses(m.sender).some(a => !rfq_v8_is_internal(a))
    );
    const lastSupplierSender = latestIncoming
        ? rfq_v5_addresses(latestIncoming.sender).find(a => !rfq_v8_is_internal(a))
        : "";
    const supplierEmails = [...supplier.addresses].filter(a => !rfq_v8_is_internal(a));
    const originalExternalRecipients = rfq_v5_addresses(original.recipients)
        .filter(a => !rfq_v8_is_internal(a) && !otherSuppliers.has(a));
    // If replying to a RECEIVED message, its sender is the correct primary To.
    // If replying to our SENT message, target the latest supplier reply, or
    // the supplier's original address; never a NIKEON/IPSOL mailbox.
    const isReceived = String(original.sent_or_received || "").toLowerCase() === "received";
    const to = (
        (isReceived && !rfq_v8_is_internal(originalSender) ? originalSender : "") ||
        lastSupplierSender || supplierEmails[0] || originalExternalRecipients[0] ||
        (!rfq_v8_is_internal(originalSender) ? originalSender : "") || ""
    );

    const originalCC = rfq_v5_addresses(original.cc || "");
    const candidateCC = mode === "replyall"
        ? [...originalCC, ...originalExternalRecipients]
        : [];
    // Do not automatically CC either company's operational mailboxes.
    const cc = [...new Set(candidateCC)].filter(addr =>
        addr !== to && addr !== from && !otherSuppliers.has(addr) &&
        !rfq_v8_is_internal(addr)
    );
    return {to, cc};
}

async function rfq_v5_compose(frm, supplier, original, mode, conversation) {
    const esc = rfq_v5_escape;
    const domain = /nikeon|ngt/i.test(frm.doc.company || "")
        ? "@ngt-fzco.ae" : "@ipsol-intl.com";
    const otherSuppliers = new Set();
    (frm.doc.suppliers || []).filter(r => r.supplier !== supplier.name)
        .forEach(r => rfq_v5_addresses(r.email_id).forEach(a => otherSuppliers.add(a)));
    const outgoingAccounts = await rfq_v8_outgoing_accounts(domain);
    const from = rfq_v8_suggest_sender(conversation, outgoingAccounts, domain);
    const recipients = rfq_v8_recipients(supplier, original, mode, conversation, from, otherSuppliers);
    const subjectBase = String(original.subject || frm.doc.name)
        .replace(/^(\s*(?:re|fw|fwd):\s*)+/ig, "").trim();
    let subject = (mode === "forward" ? "Fwd: " : "Re: ") + subjectBase;
    // V10: always keep the RFQ number in the subject so replies stay findable.
    const refNo = rfq_v10_ref_numbers(frm)[0] || "";
    if (refNo && !subject.includes(refNo)) subject += ` [RFQ # ${refNo}]`;
    const history = rfq_v6_history_html(conversation);
    // Selected email with its COMPLETE thread (its full body incl. quoted chain)
    const selectedHistory = rfq_v6_history_html([original], true);
    const signature = from ? await rfq_v6_account_signature(from) : "";
    const fromIsSelect = outgoingAccounts.length > 0;
    const fromOptions = ["", ...outgoingAccounts];

    const dialog = new frappe.ui.Dialog({
        title: `${mode === 'forward'?'Forward': mode === 'replyall'?'Reply All':'Reply'} — ${supplier.name}`,
        size:"large",
        fields:[
            {fieldname:"from_email",label:"From (company outgoing account)",
             fieldtype:fromIsSelect ? "Select" : "Data",
             ...(fromIsSelect ? {options:fromOptions.join("\n")} : {}),
             reqd:1,default:from,
             description:`Choose the ${domain} outgoing account. Do not select the supplier or the other company.`},
            {fieldname:"to_email",label:"To (supplier)",fieldtype:"Data",reqd:1,default:recipients.to,
             description:"Defaults to the latest supplier sender, not your own mailboxes."},
            {fieldname:"cc",label:"CC",fieldtype:"Data",default:recipients.cc.join(", "),
             description:"Reply All retains relevant CC recipients. Review before sending."},
            {fieldname:"subject",label:"Subject",fieldtype:"Data",reqd:1,default:subject},
            {fieldname:"message",label:"Your Reply",fieldtype:"Text Editor",reqd:1},
            {fieldname:"attach_one",label:"Attachment 1 (optional)",fieldtype:"Attach"},
            {fieldname:"attach_two",label:"Attachment 2 (optional)",fieldtype:"Attach"},
            {fieldname:"attach_three",label:"Attachment 3 (optional)",fieldtype:"Attach",
             description:"Files uploaded here are sent with this reply; older attachments are not reattached automatically."},
            {fieldname:"signature",label:"Company Email Signature (editable)",fieldtype:"Text Editor",default:signature,
             description:"Loaded from ERPNext Email Account. If empty, configure its Signature or paste it here."},
            {fieldname:"include_signature",label:"Include signature",fieldtype:"Check",default:1},
            {fieldname:"include_selected_thread",label:"Include the selected email with its complete thread below my reply",fieldtype:"Check",default:1,
             description:"Quotes only the email you clicked, with the older messages inside it, like the Opportunity and Quotation conversations."},
            {fieldname:"include_full_history",label:"Include the ENTIRE supplier conversation instead",fieldtype:"Check",default:0,
             description:`Adds all ${history.count} email(s) of this supplier on the RFQ, each once, newest first. Overrides the option above.`},
            {fieldname:"history_preview",label:"Selected email preview",fieldtype:"HTML",
             options:`<details style="padding:9px 0;"><summary style="cursor:pointer;">Show the selected email with its thread</summary>
                 <div style="max-height:260px;overflow:auto;border:1px solid #e5e7eb;margin-top:6px;padding:8px;">${selectedHistory.html}</div></details>`}
        ],
        primary_action_label: mode === "forward" ? "Send Forward" : "Send Reply",
        async primary_action(values) {
            const sender = (rfq_v5_addresses(values.from_email || "")[0] || "").toLowerCase();
            const tos = rfq_v5_addresses(values.to_email || "");
            const ccList = rfq_v5_addresses(values.cc || "");
            const body = String(values.message || "").trim();
            if (!sender.endsWith(domain) || rfq_v5_addresses(values.from_email).length !== 1) {
                frappe.msgprint(`Choose a configured outgoing address ending in ${domain}.`);
                return;
            }
            if (outgoingAccounts.length && !outgoingAccounts.includes(sender)) {
                frappe.msgprint("Select an outgoing-enabled Email Account from the From list.");
                return;
            }
            if (!tos.length) { frappe.msgprint("Enter the supplier's To address."); return; }
            if (mode !== "forward" && tos.some(rfq_v8_is_internal)) {
                frappe.msgprint("To contains an IPSOL/NIKEON address. Reply to the supplier, not your own mailbox.");
                return;
            }
            if (tos.includes(sender) || ccList.includes(sender)) {
                frappe.msgprint("Your From address must not also appear in To or CC.");
                return;
            }
            if (tos.some(a => otherSuppliers.has(a)) || ccList.some(a => otherSuppliers.has(a))) {
                frappe.msgprint("Another supplier on this RFQ appears in To or CC. Remove it before sending.");
                return;
            }
            if (!body.replace(/<[^>]+>/g, "").replace(/&nbsp;/gi, "").trim()) {
                frappe.msgprint("Write a reply before sending."); return;
            }
            const safeSignature = values.include_signature
                ? rfq_v5_safe_html(String(values.signature || ""), true) : "";
            const signatureText = $("<div>").html(safeSignature).text().replace(/\u00a0/g," ").trim();
            if (values.include_signature && !signatureText) {
                frappe.msgprint(
                    "Signature is blank. Select the correct outgoing Email Account or " +
                    "configure its Signature in ERPNext Email Account, then reopen the reply. " +
                    "Alternatively paste your company signature or uncheck Include signature."
                );
                return;
            }
            let attachmentIds=[];
            try {
                attachmentIds = await rfq_v9_resolve_attachments([
                    values.attach_one,values.attach_two,values.attach_three
                ]);
            } catch (e) {
                frappe.msgprint("Cannot attach selected file(s): " + (e.message || e) +
                    ". No email was sent. Check File permissions and try again.");
                return;
            }
            let content = body;
            if (safeSignature.trim()) content += `<br><br>${safeSignature}`;
            if (values.include_full_history) content += `<br><br>${history.html}`;
            else if (values.include_selected_thread) content += `<br><br>${selectedHistory.html}`;

            const prompt = `From: <b>${esc(sender)}</b><br>To: ${esc(tos.join(", "))}` +
                (ccList.length ? `<br>CC: ${esc(ccList.join(", "))}` : "") +
                `<br>Signature: ${signatureText ? "Included" : "Not included"}` +
                `<br>Quoted: ${values.include_full_history ? "entire supplier conversation (" + history.count + " email(s))" : (values.include_selected_thread ? "selected email with its complete thread" : "nothing")}` +
                `<br>Attachments: ${attachmentIds.length}. Send?`;
            frappe.confirm(prompt, () => frappe.call({
                method:"frappe.core.doctype.communication.email.make",
                args: {
                    doctype:"Request for Quotation",name:frm.doc.name,
                    sender,recipients:tos.join(", "),cc:ccList.join(", "),subject:values.subject,
                    content,communication_medium:"Email",sent_or_received:"Sent",send_email:1,
                    attachments: JSON.stringify(attachmentIds),
                    ...(mode === "forward" ? {} : {in_reply_to:original.name})
                },
                freeze:true,freeze_message:"Queuing email...",
                callback(r) {
                    if (r.exc) return;
                    dialog.hide();
                    frappe.show_alert({message:"Email queued; check Email Queue for delivery.",indicator:"green"});
                    rfq_v5_load(frm);
                }
            }));
        }
    });
    dialog.show();
    if (signature) dialog.set_value("signature", signature);

    const fromField = dialog.fields_dict.from_email;
    if (fromField && fromField.df) {
        fromField.df.onchange = async () => {
            const addr = rfq_v5_addresses(dialog.get_value("from_email") || "")[0] || "";
            const next = addr.endsWith(domain) ? await rfq_v6_account_signature(addr) : "";
            if ((rfq_v5_addresses(dialog.get_value("from_email") || "")[0] || "") === addr) {
                dialog.set_value("signature", next || "");
            }
        };
        fromField.refresh();
    }
    if (!from) {
        frappe.show_alert({
            message:`Select an outgoing ${domain} Email Account in From; sender could not be determined safely.`,
            indicator:"orange"
        });
    }
}

// ========== Persistent manual supplier map + TEAM read state ==========
async function rfq_v9_link_dialog(frm,names,suppliers) {
    const options=["",...suppliers.map(s=>s.name)];
    const dialog=new frappe.ui.Dialog({
        title:`Link ${names.length} unmatched email(s) to Supplier`,
        fields:[
            {fieldtype:"Select",fieldname:"supplier",label:"Supplier on this RFQ",
             reqd:1,options:options.join("\n")},
            {fieldtype:"HTML",fieldname:"info",options:
             `<p>You selected <strong>${names.length}</strong> message(s). This is a permanent
              manual supplier association. Check the email content before confirming.</p>`}
        ],
        primary_action_label:"Link Selected Emails",
        async primary_action(values) {
            if (!suppliers.some(s=>s.name===values.supplier))
                return frappe.msgprint("Choose a supplier from this RFQ.");
            dialog.get_primary_btn().prop("disabled",true);
            try {
                for (const name of names) {
                    await frappe.db.set_value("Communication",name,
                        "custom_rfq_supplier",values.supplier);
                }
                dialog.hide();
                frappe.show_alert({message:`Linked ${names.length} email(s) to ${values.supplier}`,indicator:"green"});
                await rfq_v5_load(frm);
            } catch(e) {
                frappe.msgprint("Cannot save supplier link: " + (e.message||e) +
                    ". Confirm the custom field and Communication write permission.");
            } finally {dialog.get_primary_btn().prop("disabled",false);}
        }
    });
    dialog.show();
}

async function rfq_v9_mark_group_read(frm,group) {
    // V10: never write while the form has unsaved changes
    if (group._marking_read || frm.is_dirty()) return;
    const unread=group.messages.filter(m=>rfq_v9_is_received(m) &&
        !Number(m.custom_rfq_read || 0));
    if (!unread.length) return;
    group._marking_read=true;
    try {
        for (const m of unread) {
            if (frm.is_dirty()) break;
            await frappe.db.set_value("Communication",m.name,"custom_rfq_read",1);
            m.custom_rfq_read=1;
        }
        // This is a shared/team read flag. It is not per-employee.
            } catch(e) {
        frappe.show_alert({message:"Cannot mark replies as read. Check Communication write permissions.",indicator:"red"},9);
        console.warn("RFQ V10: read state failed",e);
    } finally {group._marking_read=false;}
}

function rfq_v9_start_poll(frm) {
    if (frm.__rfq_v9_poll) clearInterval(frm.__rfq_v9_poll);
    if (frm.is_new()) return;
    const name=frm.doc.name;
    frm.__rfq_v9_poll=setInterval(() => {
        // Only refresh while the same RFQ is the active Desk form and nothing is being edited.
        if (window.cur_frm === frm && frm.doc.name === name && !document.hidden && !frm.is_dirty())
            rfq_v5_load(frm);
        else if (window.cur_frm !== frm) {
            clearInterval(frm.__rfq_v9_poll);
            frm.__rfq_v9_poll=null;
        }
    },60000);
}

// The standard communication API accepts IDs of existing File documents.
// Frappe's dialog Attach control uploads them first. Fail closed if lookup fails.
async function rfq_v9_resolve_attachments(urls) {
    const selected=[...new Set((urls||[]).filter(Boolean).map(String))];
    const out=[];
    for (const url of selected) {
        const rows=await frappe.db.get_list("File",{
            filters:{file_url:url},fields:["name","file_name"],
            order_by:"creation desc",limit_page_length:1
        });
        if (!rows || !rows[0] || !rows[0].name)
            throw new Error(`Uploaded file could not be found: ${url}`);
        out.push(rows[0].name);
    }
    return out;
}

async function rfq_v9_reminder_dialog(frm,suppliers,unmatched) {
    if (unmatched.length && !(await new Promise(resolve => frappe.confirm("Unmatched emails will be ignored. Some may be replies from alternate addresses. Continue to reminder selection?",()=>resolve(true),()=>resolve(false))))) return;
    const eligible=suppliers.filter(s=>s.replies===0 &&
        !/received/i.test(String(s.quote_status || "")) &&
        [...s.addresses].some(a=>!rfq_v8_is_internal(a)));
    if (!eligible.length) return frappe.msgprint(
        "There are no suppliers without recorded replies / pending quotation responses."
    );
    const domain=/nikeon|ngt/i.test(frm.doc.company || "")
        ? "@ngt-fzco.ae":"@ipsol-intl.com";
    const accounts=await rfq_v8_outgoing_accounts(domain);
    if (!accounts.length) return frappe.msgprint(
        "No outgoing Email Accounts were available for this company. " +
        "Ask your administrator to check account visibility and outgoing permission."
    );
    const from=accounts.length===1?accounts[0]:"";
    const reference=frm.doc.custom_internal_rfq_no || frm.doc.name;
    const product=frm.doc.custom_rfq_product_name || "the requested materials";
    const subject=`Re: RFQ #${reference} – Request for Quotation: ${product}`;
    const htmlList=eligible.map((s,i)=> {
        const to=[...s.addresses].filter(a=>!rfq_v8_is_internal(a));
        return `<label style="display:block;padding:7px 0;border-bottom:1px solid #edf0f5;">
          <input class="rfq-v9-rem-check" type="checkbox" data-index="${i}" checked>
          <strong>${rfq_v5_escape(s.name)}</strong>
          <small style="display:block;padding-left:22px;color:#64748b;">${rfq_v5_escape(to.join(", "))}</small>
        </label>`;
    }).join("");
    const dialog=new frappe.ui.Dialog({
        title:"Send quotation reminders — one email per supplier",
        size:"large",
        fields:[
            {fieldname:"sender",label:"From",fieldtype:"Select",reqd:1,
             options:["",...accounts].join("\n"),default:from},
            {fieldname:"subject",label:"Subject",fieldtype:"Data",reqd:1,default:subject},
            {fieldname:"message",label:"Reminder message",fieldtype:"Text Editor",reqd:1,
             default:`<p>Dear Sir/Ma'am,</p><p>Gentle reminder regarding our RFQ #${rfq_v5_escape(reference)} for ${rfq_v5_escape(product)}.</p>
             <p>We would appreciate receiving your quotation, including price, lead time and validity. Please advise if any clarification is required.</p>
             <p>Best regards,</p>`},
            {fieldname:"suppliers_html",label:"Suppliers with no reply",fieldtype:"HTML",
             options:`<div class="rfq-v9-reminder-suppliers" style="max-height:250px;overflow:auto;">${htmlList}</div>`},
            {fieldname:"include_signature",label:"Include configured outgoing account signature",fieldtype:"Check",default:1},
            {fieldname:"include_history",label:"Include each supplier's previous emails",fieldtype:"Check",default:1}
        ],
        primary_action_label:"Send Selected Reminders",
        async primary_action(values) {
            const selected=dialog.$wrapper.find(".rfq-v9-rem-check:checked").map((i,el)=>
                eligible[Number($(el).attr("data-index"))]).get().filter(Boolean);
            if (!selected.length) return frappe.msgprint("Select at least one supplier.");
            const sender=(rfq_v5_addresses(values.sender)[0]||"").toLowerCase();
            if (!accounts.includes(sender)) return frappe.msgprint("Select an outgoing account for this Company.");
            const signature=values.include_signature?await rfq_v6_account_signature(sender):"";
            if (values.include_signature && !$('<div>').html(signature).text().trim())
                return frappe.msgprint("Outgoing account signature unavailable. Configure the Email Account signature or uncheck Include signature.");
            const msg=String(values.message||"").trim();
            if (!msg.replace(/<[^>]+>/g,"").replace(/&nbsp;/gi,"").trim())
                return frappe.msgprint("Write the reminder body.");
            const preview=selected.map(s=>`<div>${rfq_v5_escape(s.name)}: ${rfq_v5_escape([...s.addresses].filter(a=>!rfq_v8_is_internal(a))[0])}</div>`).join("");
            frappe.confirm(`Send <b>${selected.length}</b> separate reminders?<br>${preview}`,async () => {
                dialog.get_primary_btn().prop("disabled",true);
                let sent=0;
                const failed=[];
                for (const s of selected) {
                    const to=[...s.addresses].filter(a=>!rfq_v8_is_internal(a))[0];
                    if (!to) {failed.push(s.name+": no supplier recipient");continue;}
                    const past=rfq_v6_sort_newest(s.messages);
                    const last= past.find(m=>String(m.sent_or_received||"").toLowerCase()==="sent");
                    let content=msg+(signature?"<br><br>"+signature:"");
                    if (values.include_history && past.length)
                        content+="<br><br>"+rfq_v6_history_html(past).html;
                    try {
                        const r=await frappe.call({
                            method:"frappe.core.doctype.communication.email.make",
                            args:{doctype:"Request for Quotation",name:frm.doc.name,
                                sender,recipients:to,subject:values.subject,content,
                                communication_medium:"Email",sent_or_received:"Sent",send_email:1,
                                ...(last?{in_reply_to:last.name}:{})}
                        });
                        if (r.exc) throw new Error("Email was not queued");
                        sent++;
                    } catch(e) {failed.push(s.name+": "+(e.message||e));}
                }
                dialog.get_primary_btn().prop("disabled",false);
                frappe.msgprint(`Reminders queued: ${sent}. Failed: ${failed.length}. `+
                    (failed.length?"<p>"+failed.map(rfq_v5_escape).join("<br>")+"</p>":""));
                if (sent) {dialog.hide();await rfq_v5_load(frm);}
            });
        }
    });
    dialog.show();
}
function rfq_v11_mount(frm) {
    const field = frm.fields_dict.custom_supplier_email_threads;
    if (!field || frm.is_new()) return;
    const area = field.$wrapper || $(field.wrapper);
    if (frm.__rfq_v11_name === frm.doc.name && area.find(".rfq-v5-refresh, .rfq-v11-open").length) return;
    frm.__rfq_v11_name = frm.doc.name;
    frm.__rfq_v10_terms = [];
    area.empty();
    $("<button>").addClass("btn btn-default rfq-v11-open").text("Load Supplier Conversations").appendTo(area).on("click", () => rfq_v5_load(frm));
}

/* V12: bounded polling while the loaded RFQ conversation is visible.
 * Never interrupt an open reply/classification dialog or unsaved form. */
let ipsol_v12_poll = null;
frappe.ui.form.on("Request for Quotation", {
    refresh(frm) {
        if (ipsol_v12_poll) clearInterval(ipsol_v12_poll);
        const name = frm.doc.name;
        ipsol_v12_poll = setInterval(async () => {
            const route = frappe.get_route();
            if (route[0] !== "Form" || route[1] !== "Request for Quotation" || route[2] !== name) {
                clearInterval(ipsol_v12_poll); ipsol_v12_poll = null; return;
            }
            if (document.hidden || frm.is_dirty() || frm.__rfq_v11_loading || $(".modal:visible").length) return;
            const area = frm.fields_dict.custom_supplier_email_threads?.$wrapper;
            if (!area || !area.find(".rfq-v5-refresh").length || !area.is(":visible")) return;
            // Avoid replacing the conversation while the user is reading an expanded tile.
            if (area.find("details.rfq-v5-supplier[open]").length) return;
            try { await rfq_v5_load(frm); } catch (err) { console.warn("RFQ live refresh failed", err); }
        }, 60000);
    }
});

})();
