// Migrated existing customer conversation script; opt-in until verified.
(function(){
if (!frappe.boot.ipsol_customer_conversation_app) return;
/*
 * IPSOL / NIKEON - Customer & Sales Conversations (Phase 1.9 - Merged + Dirty-Form Patch)
 * DocTypes: Opportunity, Quotation
 * Target HTML Field: custom_customer_email_threads
 * Opportunity RFQ Field: custom_customer_rfq_number
 *
 * V2.1 - FORWARDS AND INTERNAL EMAILS NEVER LAND IN THE CUSTOMER THREAD:
 * - Sender is ours and there is NO external address in To/CC (e.g. To empty, CC = colleague)
 *   -> Internal section. A forward BCC'd / sent to the CRM intake additionally creates one
 *   "Extracted Customer Inquiry" card (duplicates of the same original are removed).
 * - Submit Quotation / Compose / Reply pick the newest email written BY THE CUSTOMER,
 *   never our own internal forward.
 *
 * V2.0 - EVERY EMAIL LINKED, UNREAD ALWAYS CORRECT:
 * - Emails (incoming AND outgoing) whose SUBJECT or BODY contains the Customer RFQ #,
 *   the Opportunity ID or one of its Quotation IDs are found and auto-linked to this
 *   Opportunity (custom_deal_opportunity). Whole-number matching only.
 * - Opening the conversation marks every counted email read through ONE server call
 *   (Server Script API: sync_deal_emails) that also recounts the list-view badges.
 * - The open form's counter fields are refreshed locally so a later Save can no longer
 *   write stale unread numbers back.
 *
 * PATCH NOTES (v1.9.1):
 * - sales_v2_load() does nothing while the form has unsaved changes.
 * - sales_v2_mark_read() does nothing while the form has unsaved changes,
 *   and can be switched off with SALES_V2_AUTO_MARK_READ.
 * - The 5-minute poll skips the reload when the form is dirty.
 * - Refresh handlers only load when the form is not dirty.
 *
 * Original features kept:
 * - Rich HTML rendering, plain-to-HTML conversion, "Show Latest Only / Show Full Thread".
 * - Full deal mapping (Opportunity, Quotations, custom_deal_opportunity, Customer RFQ #, reply chains)
 *   and one-click "+ Link to Opportunity" / bulk link actions.
 * - Safe parent Communication resolution (_parent_comm_name / __fwd stripped) for In Reply To.
 * - Outgoing From account picker, CC carry-over, cleaned subjects, external image toggle,
 *   and formal Quotation Submission template with attachments.
 */

// Set to false if unread-marking ever interferes with editing again.
var SALES_V2_AUTO_MARK_READ = true;
var SALES_V2_AUTO_LINK = true;                 // auto-link emails that mention Customer RFQ # / Opportunity ID / Quotation ID
var SALES_V2_MIN_REF_LEN = 4;                  // shortest Customer RFQ # used for matching
var SALES_V2_INCLUDE_SUPPLIER_EMAILS = false;  // keep supplier-side RFQ emails out of the customer thread

frappe.ui.form.on("Opportunity", {
    refresh(frm) {
        sales_v2_ensure_compose_btn(frm);
        if (!frm.is_dirty()) sales_v2_load(frm);
        sales_v2_start_poll(frm);
    },
    onload_post_render(frm) {
        sales_v2_start_poll(frm);
    }
});

frappe.ui.form.on("Quotation", {
    refresh(frm) {
        sales_v2_ensure_compose_btn(frm);
        if (!frm.is_dirty()) sales_v2_load(frm);
        sales_v2_start_poll(frm);
    },
    onload_post_render(frm) {
        sales_v2_start_poll(frm);
    }
});

function sales_v2_ensure_compose_btn(frm) {
    if (!frm || frm.is_new()) return;
    if (frm.__sales_v2_compose_btn_added) return;
    frm.__sales_v2_compose_btn_added = true;

    frm.add_custom_button(
        __("Compose Email"),
        () => {
            const oppName = frm.doc.doctype === "Opportunity" ? frm.doc.name : frm.doc.opportunity;
            const latestCustomer = sales_v2_pick_customer_email(frm.__sales_v2_customer_emails) || {
                name: "",
                sender: frm.doc.contact_email || frm.doc.email_id || "",
                recipients: "",
                cc: "",
                subject: `${frm.doc.doctype}: ${frm.doc.name}`,
                sent_or_received: "Received"
            };
            const ctx = frm.__sales_v2_ctx || {
                oppName,
                customerRfq: sales_v2_get_customer_rfq(frm, null),
                readTrackingAvailable: true,
                linkFieldAvailable: true
            };
            sales_v2_compose(frm, latestCustomer, "reply", frm.__sales_v2_customer_emails || [], ctx, false, true);
        },
        __("Actions")
    );

    // Quotation with no Opportunity: let the user link it by hand
    if (frm.doc.doctype === "Quotation" && !frm.doc.opportunity) {
        frm.add_custom_button(
            __("Link to Opportunity"),
            () => sales_v2_link_quotation_dialog(frm),
            __("Actions")
        );
    }
}

function sales_v2_start_poll(frm) {
    if (!frm || frm.is_new()) return;
    if (frm.__sales_v2_poll) clearInterval(frm.__sales_v2_poll);
    if (frm.__sales_v2_poll_timer) clearInterval(frm.__sales_v2_poll_timer);

    const docName = frm.doc.name;
    const timer = setInterval(() => {
        if (!window.cur_frm || window.cur_frm.doc.name !== docName) {
            clearInterval(timer);
            frm.__sales_v2_poll = null;
            frm.__sales_v2_poll_timer = null;
            return;
        }
        const field = window.cur_frm.fields_dict && window.cur_frm.fields_dict.custom_customer_email_threads;
        if (!field || document.hidden) return;
        const activeModal = $(".modal:visible").length > 0;
        const editingText = ["INPUT", "TEXTAREA", "SELECT"].includes(
            (document.activeElement?.tagName || "").toUpperCase()
        );
        // PATCH: never reload while the user has unsaved changes
        const dirty = typeof window.cur_frm.is_dirty === "function" && window.cur_frm.is_dirty();
        if (!activeModal && !editingText && !dirty) {
            sales_v2_load(window.cur_frm);
        }
    }, 300000);

    frm.__sales_v2_poll = timer;
    frm.__sales_v2_poll_timer = timer;
}

function sales_v2_esc(x) {
    return $("<div>").text(String(x == null ? "" : x)).html();
}

function sales_v2_addrs(x) {
    return [...new Set((String(x || "").match(
        /[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi
    ) || []).map(v => v.toLowerCase()))];
}

function sales_v2_key(x) {
    return String(x || "").trim().replace(/^<|>$/g, "").toLowerCase();
}

function sales_v2_dt(x) {
    if (!x) return "";
    const s = String(x).trim();
    const d = new Date(s.includes("T") ? s : s.replace(" ", "T"));
    return !isNaN(d.getTime()) ? d.toLocaleString() : s;
}

function sales_v2_ts(m) {
    const raw = m.communication_date || m.creation || "";
    const d = new Date(String(raw).includes("T") ? raw : String(raw).replace(" ", "T"));
    return !isNaN(d.getTime()) ? d.getTime() : 0;
}

function sales_v2_is_internal(val) {
    const addrs = sales_v2_addrs(val);
    if (!addrs.length) return false;
    return addrs.some(a => a.endsWith("@ipsol-intl.com") || a.endsWith("@ngt-fzco.ae"));
}

function sales_v2_is_crm_intake(msg) {
    const all = [
        ...sales_v2_addrs(msg.recipients),
        ...sales_v2_addrs(msg.cc),
        ...sales_v2_addrs(msg.sender)
    ];
    return all.some(a => /^crm@(?:ipsol-intl\.com|ngt-fzco\.ae)$/i.test(a));
}

function sales_v2_get_customer_rfq(frm, oppDoc) {
    const sources = [frm.doc, oppDoc].filter(Boolean);
    const candidates = [
        "custom_customer_rfq_number",
        "custom_customer_rfq_no",
        "customer_rfq_no",
        "custom_customer_rfq",
        "customer_rfq",
        "custom_rfq_no"
    ];
    for (const src of sources) {
        for (const f of candidates) {
            const val = String(src[f] || "").trim();
            if (val) return val;
        }
    }
    return "";
}

function sales_v2_strip_text(html) {
    return String(html || "")
        .replace(/<style[\s\S]*?<\/style>/gi, " ")
        .replace(/<script[\s\S]*?<\/script>/gi, " ")
        .replace(/<[^>]+>/g, " ")
        .replace(/&nbsp;/gi, " ")
        .replace(/&#\d+;/g, " ")
        .replace(/\s+/g, " ")
        .trim();
}

function sales_v2_clean_subject(rawSubj) {
    let s = String(rawSubj || "").trim();
    s = s.replace(/^(\s*(?:re|fw|fwd):\s*)+/ig, "").trim();
    s = s.replace(/\s*(?:to\s*:|:to:?|to:)\s*$/i, "").trim();
    return s;
}

function sales_v2_looks_like_html(str) {
    return /<\/?[a-z][\s\S]*>/i.test(String(str || ""));
}

function sales_v2_to_html_body(raw) {
    const s = String(raw || "");
    if (!s.trim()) return "";
    if (sales_v2_looks_like_html(s)) return s;
    return s
        .split(/\n{2,}/)
        .map(block => `<p>${sales_v2_esc(block).replace(/\n/g, "<br>")}</p>`)
        .join("");
}

function sales_v2_safe_html(raw, remoteImages) {
    const htmlInput = sales_v2_to_html_body(raw);
    const dom = new DOMParser().parseFromString(
        '<div id="sales-v2-src">' + htmlInput + "</div>", "text/html"
    );
    const src = dom.querySelector("#sales-v2-src") || dom.body;
    const out = document.createElement("div");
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
        "color","background-color","font-family","font-size","font-weight",
        "font-style","text-align","text-decoration","line-height","vertical-align",
        "border","border-color","border-width","border-style","border-collapse",
        "padding","padding-left","padding-right","padding-top","padding-bottom",
        "margin","margin-left","margin-right","margin-top","margin-bottom",
        "width","height","max-width","white-space","list-style-type"
    ];
    function cleanStyle(style) {
        if (!style) return "";
        const kept = [];
        for (const k of styleAllow) {
            const v = String(style.getPropertyValue(k) || "").trim();
            if (!v || /url\s*\(|expression\s*\(|@import|[<>\\{}]/i.test(v)) continue;
            if (v.length > 180) continue;
            kept.push(k + ":" + v);
        }
        return kept.join(";");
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
            [...node.childNodes].forEach(c => walk(c, target));
            return;
        }
        if (tag === "IMG") {
            const s = String(node.getAttribute("src") || "").trim();
            const internal = /^\/(?:files\/|private\/files\/)/i.test(s);
            const external = /^https:\/\//i.test(s);
            if (!internal && !(remoteImages && external)) {
                const ph = document.createElement("span");
                ph.textContent = "[inline image hidden]";
                ph.style.color = "#94a3b8";
                target.appendChild(ph);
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
            const col = String(node.getAttribute("color") || "").trim();
            if (/^(#[0-9a-f]{3,8}|[a-z]{3,20})$/i.test(col)) el.style.color = col;
            const face = String(node.getAttribute("face") || "").trim();
            if (face && /^[a-z0-9 ,\-]{2,70}$/i.test(face)) el.style.fontFamily = face;
        }
        if (tag === "TD" || tag === "TH") {
            ["colspan","rowspan"].forEach(k => {
                const v = node.getAttribute(k);
                if (v && /^\d{1,2}$/.test(v)) el.setAttribute(k, v);
            });
        }
        const st = cleanStyle(node.style);
        if (st) el.setAttribute("style", st);
        [...node.childNodes].forEach(c => walk(c, el));
        target.appendChild(el);
    }
    [...src.childNodes].forEach(n => walk(n, out));
    return out.innerHTML;
}

function sales_v2_extract_forwarded(rawHtml) {
    const html = sales_v2_to_html_body(rawHtml || "");
    const dom = new DOMParser().parseFromString(
        '<div id="sales-fwd-root">' + html + "</div>", "text/html"
    );
    const root = dom.querySelector("#sales-fwd-root") || dom.body;

    const plain = String(root.textContent || "").replace(/\r/g, "");
    const fromMatch = plain.match(/From:\s*([^\n]+)/i);
    const toMatch = plain.match(/To:\s*([^\n]+)/i);
    const dateMatch = plain.match(/(?:Date|Sent):\s*([^\n]+)/i);
    const subjMatch = plain.match(/Subject:\s*([^\n]+)/i);
    const ccMatch = plain.match(/(?:Cc|CC):\s*([^\n]+)/i);

    const quoteSelector =
        "blockquote, .gmail_quote, .gmail_extra, .yahoo_quoted, " +
        ".protonmail_quote, .moz-cite-prefix, #divRplyFwdMsg, [type='cite']";
    const quoteContainer = root.querySelector(quoteSelector);

    let extractedHtml = "";
    if (quoteContainer) {
        const clone = quoteContainer.cloneNode(true);
        const walker = dom.createTreeWalker(clone, NodeFilter.SHOW_TEXT);
        const toRemove = [];
        let foundBody = false;
        while (walker.nextNode()) {
            const node = walker.currentNode;
            const lines = String(node.nodeValue || "").split(/\r?\n/);
            const keptLines = [];
            for (const line of lines) {
                const t = line.trim();
                if (!foundBody && (!t || /^(?:-{2,}\s*Forwarded message\s*-{2,}|Begin forwarded message\s*:|From:|Date:|Sent:|To:|Cc:|Subject:)/i.test(t))) {
                    continue;
                }
                foundBody = true;
                keptLines.push(line);
            }
            const nextVal = keptLines.join("\n");
            if (nextVal !== node.nodeValue) {
                node.nodeValue = nextVal;
                if (!nextVal.trim()) toRemove.push(node);
            }
        }
        toRemove.forEach(n => n.remove());
        extractedHtml = sales_v2_safe_html(clone.innerHTML, false);
    }

    if (!sales_v2_strip_text(extractedHtml)) {
        const fwdMarker = plain.match(
            /(?:-{2,}\s*Forwarded message\s*-{2,}|Begin forwarded message\s*:|From:\s*[^\n]+\n(?:Sent|Date):\s*[^\n]+)/i
        );
        if (!fwdMarker && !fromMatch) return null;

        const lines = plain.split("\n");
        let bodyStartLine = 0;
        for (let i = 0; i < Math.min(lines.length, 14); i++) {
            const l = lines[i].trim();
            if (!l || /^(?:-{2,}\s*Forwarded message\s*-{2,}|Begin forwarded message:|From:|Date:|Sent:|To:|Cc:|Subject:)/i.test(l)) {
                bodyStartLine = i + 1;
            } else {
                break;
            }
        }
        const extractedBodyText = lines.slice(bodyStartLine).join("\n").trim();
        if (!extractedBodyText && !fromMatch) return null;

        extractedHtml = extractedBodyText
            ? sales_v2_safe_html(sales_v2_to_html_body(extractedBodyText), false)
            : sales_v2_safe_html(html, false);
    }

    if (!sales_v2_strip_text(extractedHtml) && !fromMatch) return null;

    const rawSubj = subjMatch ? subjMatch[1].trim() : "";
    return {
        sender: fromMatch ? fromMatch[1].trim() : "",
        recipients: toMatch ? toMatch[1].trim() : "",
        date: dateMatch ? dateMatch[1].trim() : "",
        subject: sales_v2_clean_subject(rawSubj),
        cc: ccMatch ? ccMatch[1].trim() : "",
        html: extractedHtml
    };
}

function sales_v2_split_body(content, remoteImages) {
    const fullHtml = sales_v2_safe_html(content || "", Boolean(remoteImages));
    const dom = new DOMParser().parseFromString(
        '<div id="sales-v2-body">' + sales_v2_to_html_body(content || "") + "</div>", "text/html"
    );
    const root = dom.querySelector("#sales-v2-body") || dom.body;
    let hasQuoted = false;

    const quotedEls = [...root.querySelectorAll(
        "blockquote, .gmail_quote, .gmail_extra, .yahoo_quoted, " +
        ".protonmail_quote, .moz-cite-prefix, #divRplyFwdMsg, [type='cite']"
    )];
    if (quotedEls.length) {
        hasQuoted = true;
        quotedEls.forEach(el => el.remove());
    }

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
        const val = String(node.nodeValue || "");
        const lines = val.split(/\r?\n/);
        let pos = 0;
        for (const line of lines) {
            if (quotePatterns.some(rx => rx.test(line.trim()))) {
                const ctx = val.slice(pos, pos + 400) + " " +
                    String(node.parentElement?.nextElementSibling?.textContent || "").slice(0, 250);
                if (/^From\s*:/i.test(line.trim()) &&
                    !/(?:\bSent:|\bDate:|\bTo:|\bSubject:)/i.test(ctx)) {
                    pos += line.length + 1;
                    continue;
                }
                candidate = node;
                matchIndex = pos;
                hasQuoted = true;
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
            mark = candidate.nextSibling;
        } else {
            const block = candidate.parentElement.closest("p,div,section,li,table");
            if (block && block !== root && root.contains(block)) mark = block;
        }
        if (mark) {
            let cur = mark;
            while (cur && cur !== root) {
                const parent = cur.parentNode;
                let sib = cur;
                while (sib) {
                    const next = sib.nextSibling;
                    sib.remove();
                    sib = next;
                }
                cur = parent && parent !== root ? parent.nextSibling : root;
            }
        }
    }

    const latestText = sales_v2_strip_text(root.innerHTML);
    const latestHtml = latestText ? sales_v2_safe_html(root.innerHTML, Boolean(remoteImages)) : fullHtml;
    const actuallyHasQuoted = hasQuoted && latestHtml !== fullHtml && Boolean(sales_v2_strip_text(fullHtml));

    return {
        fullHtml,
        latestHtml,
        hasQuoted: actuallyHasQuoted
    };
}

function sales_v2_new_part(content) {
    return sales_v2_split_body(content, false).latestHtml;
}

// Whole-token match: "15366" matches "RFQ 15366." but not "115366" or "15366A".
function sales_v2_has_token(text, token) {
    const t = String(token || "").trim().toLowerCase();
    if (!t) return false;
    const hay = String(text || "").toLowerCase();
    let i = hay.indexOf(t);
    while (i !== -1) {
        const before = i > 0 ? hay[i - 1] : " ";
        const after = i + t.length < hay.length ? hay[i + t.length] : " ";
        if (!/[a-z0-9]/.test(before) && !/[a-z0-9]/.test(after)) return true;
        i = hay.indexOf(t, i + 1);
    }
    return false;
}

// Put server-calculated counters into the OPEN form without marking it dirty,
// so a later Save cannot write old unread numbers back.
function sales_v2_apply_counts(frm, c) {
    if (!frm || !c) return;
    ["custom_unread_emails", "custom_emails_today",
     "custom_supplier_unread", "custom_last_email_received"].forEach(f => {
        if (c[f] !== undefined && c[f] !== null && frm.fields_dict && frm.fields_dict[f]) {
            frm.doc[f] = c[f];
            frm.refresh_field(f);
        }
    });
}

// One call to the Server Script API "sync_deal_emails":
// links emails, marks emails read, recounts the list-view badges.
async function sales_v2_server_sync(frm, oppName, linkNames, readNames) {
    if (!oppName) return null;
    try {
        const r = await frappe.call({
            method: "sync_deal_emails",
            args: {
                opportunity: oppName,
                link_names: (linkNames || []).join(","),
                mark_read: (readNames || []).join(",")
            },
            silent: true,
            error: () => {}
        });
        const m = r && r.message;
        if (m && m.ok) {
            sales_v2_apply_counts(frm, m);
            return m;
        }
    } catch (e) { /* API script not created yet: callers fall back */ }
    return null;
}

// Quotation created from a Supplier Quotation has no Opportunity link, so the
// conversation panel cannot find the deal. This asks the Server Script API
// "link_quotation_to_opportunity" to find it (Supplier Quotation -> RFQ -> Opportunity)
// or to use the Opportunity the user picks, and saves it on the Quotation.
async function sales_v2_link_quotation(frm, oppName) {
    try {
        const r = await frappe.call({
            method: "link_quotation_to_opportunity",
            args: { quotation: frm.doc.name, opportunity: oppName || "" },
            silent: true,
            error: () => {}
        });
        const res = r && r.message;
        if (res && res.ok && res.opportunity) {
            frm.doc.opportunity = res.opportunity;     // no dirty flag, no save needed
            frm.refresh_field("opportunity");
            return res.opportunity;
        }
    } catch (e) { /* API script not created yet */ }
    return "";
}

function sales_v2_link_quotation_dialog(frm) {
    frappe.prompt(
        [{ fieldname: "opportunity", label: "Opportunity", fieldtype: "Link",
           options: "Opportunity", reqd: 1 }],
        async (v) => {
            const opp = await sales_v2_link_quotation(frm, v.opportunity);
            if (opp) {
                frappe.show_alert({ message: __("Linked to {0}", [opp]), indicator: "green" });
                frm.remove_custom_button(__("Link to Opportunity"), __("Actions"));
                await sales_v2_load(frm);
            } else {
                frappe.msgprint(__("Could not link. Check that the Server Script 'link_quotation_to_opportunity' exists and is enabled."));
            }
        },
        __("Link Quotation to Opportunity"),
        __("Link")
    );
}

async function sales_v2_load(frm) {
    // PATCH: never touch the form while the user is editing
    if (!frm || frm.is_dirty()) return;

    const field = frm.fields_dict.custom_customer_email_threads;
    if (!field) return;
    const $area = field.$wrapper || $(field.wrapper);
    if (frm.is_new()) {
        $area.html("<p class='text-muted'>Save this record to view customer and internal conversations.</p>");
        return;
    }

    const curDocType = frm.doc.doctype;
    const curName = frm.doc.name;
    // Quotation without an Opportunity link: find it automatically (once per page view)
    if (curDocType === "Quotation" && !frm.doc.opportunity && !frm.__sales_v2_link_tried) {
        frm.__sales_v2_link_tried = true;
        await sales_v2_link_quotation(frm, "");
    }
    let oppName = curDocType === "Opportunity" ? curName : frm.doc.opportunity;
    let oppDoc = null;

    frm.__sales_v2_open = new Set(["customer"]);
    $area.find("details.sales-v2-block").each(function() {
        const k = $(this).attr("data-block");
        if ($(this).attr("open")) frm.__sales_v2_open.add(k);
        else frm.__sales_v2_open.delete(k);
    });

    $area.html('<p class="text-muted">Loading deal communications & matching Customer RFQ #...</p>');

    try {
        if (oppName) {
            try {
                oppDoc = await frappe.db.get_doc("Opportunity", oppName);
            } catch (e) { oppDoc = null; }
        }
        const customerRfq = sales_v2_get_customer_rfq(frm, oppDoc);

        const targets = [];
        if (oppName) {
            targets.push({ doctype: "Opportunity", name: oppName });
            const linkedQuotes = await frappe.db.get_list("Quotation", {
                filters: { opportunity: oppName, docstatus: ["<", 2] },
                fields: ["name"],
                limit_page_length: 100
            });
            (linkedQuotes || []).forEach(q => targets.push({ doctype: "Quotation", name: q.name }));
        } else {
            targets.push({ doctype: curDocType, name: curName });
        }

        const uniqueMap = new Map();
        for (const t of targets) {
            const res = await frappe.call({
                method: "frappe.desk.form.load.get_communications",
                args: { doctype: t.doctype, name: t.name, start: 0, limit: 200 }
            });
            (res.message || []).filter(m => m.communication_medium === "Email").forEach(m => {
                if (m.name && !uniqueMap.has(m.name)) {
                    uniqueMap.set(m.name, {
                        ...m,
                        subject: sales_v2_clean_subject(m.subject),
                        _linked_doctype: t.doctype,
                        _linked_name: t.name,
                        _is_linked: true,
                        _match_reason: `Linked to ${t.doctype} ${t.name}`
                    });
                }
            });
        }

        if (oppName) {
            try {
                const manualRows = await frappe.db.get_list("Communication", {
                    filters: [
                        ["communication_medium", "=", "Email"],
                        ["custom_deal_opportunity", "=", oppName]
                    ],
                    fields: [
                        "name","subject","sender","sender_full_name","recipients","cc",
                        "content","communication_date","creation","sent_or_received",
                        "message_id","in_reply_to","has_attachment","reference_doctype","reference_name"
                    ],
                    limit_page_length: 100
                });
                (manualRows || []).forEach(r => {
                    r.subject = sales_v2_clean_subject(r.subject);
                    if (!uniqueMap.has(r.name)) {
                        uniqueMap.set(r.name, {
                            ...r,
                            _linked_doctype: "Opportunity",
                            _linked_name: oppName,
                            _is_linked: true,
                            _match_reason: `Linked to Opportunity ${oppName}`
                        });
                    } else {
                        uniqueMap.get(r.name)._is_linked = true;
                    }
                });
            } catch (e) { /* custom_deal_opportunity optional */ }
        }

        // ---- V2.0: find EVERY email that mentions this deal (subject OR body) ----
        // Tokens: Customer RFQ #, Opportunity ID, and the IDs of its Quotations.
        const quoteNames = targets.filter(t => t.doctype === "Quotation").map(t => t.name);
        const refTokens = [];
        if (customerRfq && customerRfq.length >= SALES_V2_MIN_REF_LEN) {
            refTokens.push({ token: customerRfq, label: `Customer RFQ # ${customerRfq}` });
        }
        if (oppName) refTokens.push({ token: oppName, label: `Opportunity ${oppName}` });
        quoteNames.forEach(n => refTokens.push({ token: n, label: `Quotation ${n}` }));

        const tokenFields = [
            "name","subject","sender","sender_full_name","recipients","cc","content",
            "communication_date","creation","sent_or_received","message_id","in_reply_to",
            "has_attachment","reference_doctype","reference_name"
        ];
        for (const rt of refTokens) {
            for (const fieldName of ["subject", "content"]) {
                try {
                    const rows = await frappe.db.get_list("Communication", {
                        filters: [
                            ["communication_medium", "=", "Email"],
                            [fieldName, "like", `%${rt.token}%`]
                        ],
                        fields: tokenFields,
                        order_by: "creation desc",
                        limit_page_length: 100
                    });
                    (rows || []).forEach(r => {
                        if (!r.name) return;
                        if (!SALES_V2_INCLUDE_SUPPLIER_EMAILS && r.reference_doctype === "Request for Quotation") return;
                        const hay = `${r.subject || ""} ${sales_v2_strip_text(r.content || "")}`;
                        if (!sales_v2_has_token(hay, rt.token)) return;   // whole number only
                        const existing = uniqueMap.get(r.name);
                        if (existing) {
                            if (!existing._token_label) existing._token_label = rt.label;
                            return;
                        }
                        const ours = (oppName && r.reference_doctype === "Opportunity" && r.reference_name === oppName) ||
                            (r.reference_doctype === "Quotation" && quoteNames.includes(r.reference_name));
                        const elsewhere = !ours && Boolean(r.reference_name) &&
                            (r.reference_doctype === "Opportunity" || r.reference_doctype === "Quotation");
                        r.subject = sales_v2_clean_subject(r.subject);
                        uniqueMap.set(r.name, {
                            ...r,
                            _token_label: rt.label,
                            _attached_elsewhere: elsewhere,
                            _linked_doctype: ours ? r.reference_doctype : "Reference Match",
                            _linked_name: ours ? r.reference_name : rt.token,
                            _is_linked: Boolean(ours),
                            _match_reason: ours
                                ? `Linked to ${r.reference_doctype} ${r.reference_name} · ${rt.label}`
                                : `Matched ${rt.label}`
                        });
                    });
                } catch (e) {
                    console.warn("Reference search warning:", e);
                }
            }
        }

        const byId = new Map();
        const byName = new Map();
        [...uniqueMap.values()].forEach(m => {
            if (m.name) byName.set(sales_v2_key(m.name), m);
            if (m.message_id) byId.set(sales_v2_key(m.message_id), m);
        });
        [...uniqueMap.values()].forEach(m => {
            const parentKey = sales_v2_key(m.in_reply_to);
            if (parentKey && (byName.get(parentKey) || byId.get(parentKey))) {
                m._thread_linked = true;
            }
        });

        const emails = [...uniqueMap.values()];
        const names = emails.map(m => m.name);
        let readTrackingAvailable = true;
        let linkFieldAvailable = true;

        for (let i = 0; i < names.length; i += 40) {
            const batch = names.slice(i, i + 40);
            try {
                let rows = [];
                try {
                    rows = await frappe.db.get_list("Communication", {
                        filters: [["name", "in", batch]],
                        fields: ["name","cc","recipients","reference_doctype","reference_name","sent_or_received","has_attachment","custom_customer_read","custom_deal_opportunity"],
                        limit_page_length: 40
                    });
                } catch (err) {
                    readTrackingAvailable = false;
                    linkFieldAvailable = false;
                    rows = await frappe.db.get_list("Communication", {
                        filters: [["name", "in", batch]],
                        fields: ["name","cc","recipients","reference_doctype","reference_name","sent_or_received","has_attachment"],
                        limit_page_length: 40
                    });
                }
                (rows || []).forEach(row => {
                    const target = uniqueMap.get(row.name);
                    if (!target) return;
                    Object.assign(target, row);
                    if (oppName && row.custom_deal_opportunity === oppName) {
                        target._is_linked = true;
                        target._linked_doctype = "Opportunity";
                        target._linked_name = oppName;
                    } else if (oppName && row.reference_doctype === "Opportunity" && row.reference_name === oppName) {
                        target._is_linked = true;
                    }
                });
            } catch (e) { /* continue */ }

            try {
                const files = await frappe.db.get_list("File", {
                    filters: [["attached_to_doctype", "=", "Communication"], ["attached_to_name", "in", batch]],
                    fields: ["name","file_name","file_url","attached_to_name"],
                    limit_page_length: 300
                });
                (files || []).forEach(f => {
                    const m = uniqueMap.get(f.attached_to_name);
                    if (m) {
                        if (!m._files) m._files = [];
                        m._files.push(f);
                    }
                });
            } catch (e) { /* continue */ }
        }

        // ---- V2.0: auto-link what we found, then recount the list-view badges ----
        if (oppName && !frm.is_dirty()) {
            const toLink = (SALES_V2_AUTO_LINK && linkFieldAvailable)
                ? emails.filter(m => m._token_label && !m._is_linked && !m._attached_elsewhere &&
                    !m.custom_deal_opportunity && m.name).slice(0, 100)
                : [];
            let linkedNames = [];
            const synced = await sales_v2_server_sync(frm, oppName, toLink.map(m => m.name), []);
            if (synced) {
                linkedNames = synced.linked_names || [];
            } else {
                // API script not installed yet: link directly (slower)
                for (const m of toLink.slice(0, 30)) {
                    try {
                        await frappe.db.set_value("Communication", m.name, "custom_deal_opportunity", oppName);
                        linkedNames.push(m.name);
                    } catch (e) { /* ignore */ }
                }
            }
            const linkedSet = new Set(linkedNames);
            emails.forEach(m => {
                if (linkedSet.has(m.name)) {
                    m._is_linked = true;
                    m.custom_deal_opportunity = oppName;
                    m._linked_doctype = "Opportunity";
                    m._linked_name = oppName;
                    m._match_reason = `Auto-linked to ${oppName} · ${m._token_label || "reference"}`;
                }
            });
        }

        if (frm.doc.name !== curName) return;
        const ctx = {
            oppName,
            customerRfq,
            readTrackingAvailable,
            linkFieldAvailable
        };
        frm.__sales_v2_ctx = ctx;
        sales_v2_render(frm, emails, ctx);
    } catch (e) {
        console.error("Sales V2 Load Error:", e);
        $area.html('<div class="alert alert-warning">Cannot load communications. Check permissions and console.</div>');
    }
}

// The email a reply / quotation should answer: the newest email written BY THE CUSTOMER
// (external sender, or the customer message extracted from a forward) - never our own
// internal forward.
function sales_v2_pick_customer_email(list) {
    const items = list || [];
    return items.find(m => m._extracted_from_forward ||
        sales_v2_addrs(m.sender).some(a => !sales_v2_is_internal(a))) || items[0] || null;
}

function sales_v2_classify(emails, customerRfq) {
    const internalEmails = [];
    const customerEmails = [];
    const unmatchedEmails = [];

    const rfqNorm = String(customerRfq || "").trim().toLowerCase();

    const extractedKeys = new Set();
    const ordered = [...emails].sort((a, b) => sales_v2_ts(a) - sales_v2_ts(b));
    ordered.forEach(m => {
        const dir = String(m.sent_or_received || "").toLowerCase();
        const senderInternal = sales_v2_is_internal(m.sender);
        const recips = [...sales_v2_addrs(m.recipients), ...sales_v2_addrs(m.cc)];
        const allRecipsInternal = recips.length > 0 && recips.every(sales_v2_is_internal);
        // Internal-only: sender is ours AND no outside address is involved.
        //  - if To has addresses: every To address is ours (CC is ignored)
        //  - if To is EMPTY (forward sent with the real recipient in BCC): every CC address is ours
        const toAddrs = sales_v2_addrs(m.recipients);
        const ccAddrs = sales_v2_addrs(m.cc || "");
        const basis = toAddrs.length ? toAddrs : ccAddrs;
        const internalOnly = basis.every(sales_v2_is_internal) &&
            (senderInternal || (dir === "sent" && basis.length > 0));
        const noExternalRecipient = recips.every(sales_v2_is_internal);
        const crmIntake = sales_v2_is_crm_intake(m);
        const fwdExtracted = sales_v2_extract_forwarded(m.content || "");
        const directCcList = sales_v2_addrs(m.cc || "");

        const hay = `${m.subject || ""} ${sales_v2_strip_text(m.content || "")}`;
        const matchesRfq = Boolean(rfqNorm && rfqNorm.length >= SALES_V2_MIN_REF_LEN && sales_v2_has_token(hay, rfqNorm));

        // CRM forward: ONLY when one of OUR people forwarded it (internal sender).
        // Shows the forward as internal AND the original customer inquiry.
        // A customer / outside sender writing to crm@ directly is a normal customer email.
        // Counts as an intake forward when it reached the CRM mailbox (To/CC/BCC) or is the
        // email the Opportunity was created from, and nobody outside the company is addressed.
        const looksLikeIntake = crmIntake || toAddrs.length === 0 || m.reference_doctype === "Opportunity";
        if (dir === "received" && senderInternal && noExternalRecipient && looksLikeIntake &&
            fwdExtracted && !sales_v2_is_internal(fwdExtracted.sender || "")) {
            const fwdCcList = sales_v2_addrs(fwdExtracted.cc || "");
            const extKey = [
                (sales_v2_addrs(fwdExtracted.sender)[0] || String(fwdExtracted.sender || "").trim().toLowerCase()),
                String(fwdExtracted.subject || m.subject || "").trim().toLowerCase(),
                String(fwdExtracted.date || "").trim()
            ].join("|");
            internalEmails.push({
                ...m,
                _cc_list: directCcList,
                _role_label: "Internal Forward -> CRM",
                _match_reason: m._match_reason || "Forwarded to CRM intake"
            });
            if (!extractedKeys.has(extKey)) {
              extractedKeys.add(extKey);
              customerEmails.push({
                ...m,
                name: `${m.name}__fwd`,
                _parent_comm_name: m.name,
                sender: fwdExtracted.sender || "Customer (Forwarded)",
                sender_full_name: fwdExtracted.sender || "Forwarded Customer Inquiry",
                recipients: fwdExtracted.recipients || m.recipients || "",
                cc: fwdCcList.join(", "),
                _cc_list: fwdCcList,
                communication_date: fwdExtracted.date || m.communication_date || m.creation,
                subject: sales_v2_clean_subject(fwdExtracted.subject || m.subject),
                content: fwdExtracted.html,
                _extracted_from_forward: true,
                sent_or_received: "Received",
                _role_label: "Extracted Customer Inquiry",
                _match_reason: matchesRfq ? `Matched RFQ # ${customerRfq}` : (m._match_reason || "Extracted from CRM forward")
              });
            }
            return;
        }

        // Internal <-> internal emails ALWAYS go to the Internal section,
        // even when they mention the Customer RFQ # or belong to a Quotation.
        if (internalOnly) {
            internalEmails.push({
                ...m,
                _cc_list: directCcList,
                _role_label: crmIntake ? "Internal Forward -> CRM" : "Internal Team Email",
                _match_reason: m._match_reason || "Internal team thread"
            });
            return;
        }

        if (dir === "sent" || senderInternal) {
            const hasExternalRecipient = recips.some(a => !sales_v2_is_internal(a));
            if (hasExternalRecipient || matchesRfq || m._linked_doctype === "Quotation") {
                customerEmails.push({
                    ...m,
                    _cc_list: directCcList,
                    _role_label: "Sent to Customer",
                    _match_reason: matchesRfq ? `Matched RFQ # ${customerRfq}` : (m._match_reason || "Customer thread")
                });
            } else if (allRecipsInternal || crmIntake) {
                internalEmails.push({
                    ...m,
                    _cc_list: directCcList,
                    _role_label: "Internal Team Email",
                    _match_reason: m._match_reason || "Internal team thread"
                });
            } else {
                customerEmails.push({
                    ...m,
                    _cc_list: directCcList,
                    _role_label: "Outgoing Email",
                    _match_reason: m._match_reason || "Deal thread"
                });
            }
            return;
        }

        if (dir === "received" && !senderInternal) {
            customerEmails.push({
                ...m,
                _cc_list: directCcList,
                _role_label: "Customer Email",
                _match_reason: matchesRfq
                    ? `Matched RFQ # ${customerRfq}`
                    : (m._thread_linked ? "Matched via email thread reply chain" : (m._match_reason || "Linked deal email"))
            });
            return;
        }

        unmatchedEmails.push({ ...m, _cc_list: directCcList });
    });

    const sortDesc = arr => [...arr].sort((a, b) => sales_v2_ts(b) - sales_v2_ts(a));

    return {
        internalEmails: sortDesc(internalEmails),
        customerEmails: sortDesc(customerEmails),
        unmatchedEmails: sortDesc(unmatchedEmails)
    };
}

function sales_v2_render(frm, emails, ctx) {
    const field = frm.fields_dict.custom_customer_email_threads;
    const $area = field.$wrapper || $(field.wrapper);
    const esc = sales_v2_esc;
    const { internalEmails, customerEmails, unmatchedEmails } = sales_v2_classify(emails, ctx.customerRfq);
    frm.__sales_v2_customer_emails = customerEmails;
    const openBefore = frm.__sales_v2_open || new Set(["customer"]);

    const unreadCustomer = customerEmails.filter(m =>
        !m._extracted_from_forward &&
        String(m.sent_or_received || "").toLowerCase() === "received" &&
        !Number(m.custom_customer_read || 0)
    ).length;

    function attachmentsHtml(m) {
        const files = m._files || [];
        if (!files.length) return "";
        return `<div style="margin-top:10px;padding-top:8px;border-top:1px dashed #e2e8f0;">` +
            files.map(f => {
                const path = String(f.file_url || "").trim();
                const safe = path.startsWith("/") && !path.startsWith("//") && !/\\|[<>]/.test(path);
                const fname = f.file_name || path.split("/").pop() || "Attachment";
                return safe
                    ? `<a href="${esc(path)}" target="_blank" rel="noopener noreferrer" style="display:inline-block;margin:2px 10px 2px 0;font-size:12px;">📎 ${esc(fname)}</a>`
                    : `<span style="display:inline-block;margin:2px 10px 2px 0;font-size:12px;">📎 ${esc(fname)}</span>`;
            }).join("") +
        `</div>`;
    }

    function linkControlHtml(m) {
        const targetCommName = m._parent_comm_name || m.name;
        if (!ctx.oppName || !ctx.linkFieldAvailable) return "";
        if (m._is_linked) {
            return `<span style="font-size:11px;font-weight:600;color:#15803d;background:#dcfce7;padding:2px 7px;border-radius:4px;">✓ Linked to ${esc(ctx.oppName)}</span>`;
        }
        return `<button type="button" class="btn btn-xs btn-primary sales-v2-link-one" data-comm="${esc(targetCommName)}">+ Link to ${esc(ctx.oppName)}</button>`;
    }

    function cardHtml(m, isCustomerThread) {
        const split = m._extracted_from_forward
            ? { fullHtml: sales_v2_safe_html(m.content, false), latestHtml: sales_v2_safe_html(m.content, false), hasQuoted: false }
            : sales_v2_split_body(m.content, false);

        const bodyHtml = split.fullHtml;
        const incoming = String(m.sent_or_received || "").toLowerCase() === "received";
        const isUnread = isCustomerThread && !m._extracted_from_forward && incoming &&
            ctx.readTrackingAvailable && !Number(m.custom_customer_read || 0);
        const dateStr = sales_v2_dt(m.communication_date || m.creation || "");
        const targetCommName = m._parent_comm_name || m.name;

        const fromDisplay = m.sender_full_name && m.sender && m.sender_full_name !== m.sender
            ? `${m.sender_full_name} <${m.sender}>`
            : (m.sender_full_name || m.sender || "Unknown Sender");
        const toDisplay = String(m.recipients || "").trim() || "—";
        const ccDisplay = (m._cc_list && m._cc_list.length) ? m._cc_list.join(", ") : (String(m.cc || "").trim() || "—");
        const subjDisplay = String(m.subject || "").trim() || "(No Subject)";

        const actionsHtml = isCustomerThread
            ? `<button type="button" class="btn btn-xs btn-default sales-v2-act" data-comm="${esc(targetCommName)}" data-act="reply">↩ Reply</button>
               <button type="button" class="btn btn-xs btn-default sales-v2-act" data-comm="${esc(targetCommName)}" data-act="replyall">↩ Reply All</button>
               <button type="button" class="btn btn-xs btn-default sales-v2-act" data-comm="${esc(targetCommName)}" data-act="forward">↪ Forward</button>`
            : `<button type="button" class="btn btn-xs btn-default sales-v2-act" data-comm="${esc(targetCommName)}" data-act="forward">↪ Forward</button>`;

        const quoteToggleBtn = split.hasQuoted
            ? `<button type="button" class="btn btn-xs btn-default sales-v2-toggle-quote" data-state="full">Show Latest Only</button>`
            : "";

        const hasHiddenImg = /(?:<img\b|cid:)/i.test(String(bodyHtml || "")) && !/<img\b[^>]*src="https:\/\//i.test(String(bodyHtml || ""));
        const showImgBtn = hasHiddenImg
            ? `<button type="button" class="btn btn-xs btn-default sales-v2-img" data-comm="${esc(m.name)}">Show external images</button>`
            : "";

        return `<article class="sales-v2-mail" data-comm="${esc(m.name)}" style="margin:10px 0;background:#fff;border:1px solid #dfe5ed;border-radius:10px;overflow:hidden;">
          <div style="padding:11px 14px;border-bottom:1px solid #eef1f6;background:${isCustomerThread ? '#f8fafc' : '#fffbeb'};">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap;">
              <div style="overflow-wrap:anywhere;flex:1;min-width:240px;">
                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:4px;">
                  <span style="font-size:11px;font-weight:600;padding:2px 7px;border-radius:4px;color:#fff;background:${isCustomerThread ? '#0f766e' : '#b45309'};">${esc(m._role_label || (isCustomerThread ? 'Customer' : 'Internal'))}</span>
                  <strong style="color:#0f172a;font-size:13px;">${esc(subjDisplay)}</strong>
                  ${isUnread ? '<span style="font-weight:700;color:#bd4c2c;font-size:11px;">NEW</span>' : ""}
                </div>
                <div style="font-size:12px;color:#334155;line-height:1.45;">
                  <div><strong>From:</strong> ${esc(fromDisplay)}</div>
                  <div><strong>To:</strong> ${esc(toDisplay)}</div>
                  <div><strong>CC:</strong> ${esc(ccDisplay)}</div>
                  <div><strong>Date &amp; Time:</strong> ${esc(dateStr)}</div>
                </div>
                ${m._match_reason ? `<div style="font-size:11px;color:#64748b;margin-top:3px;">${esc(m._match_reason)}</div>` : ""}
              </div>
              <div style="display:flex;gap:5px;align-items:center;flex-wrap:wrap;">
                ${showImgBtn}
                ${quoteToggleBtn}
                ${linkControlHtml(m)}
                ${actionsHtml}
              </div>
            </div>
          </div>
          <div class="sales-v2-card-body" data-mode="full" style="padding:12px 14px;font-size:13px;color:#1e293b;overflow-wrap:anywhere;">
            <div class="sales-v2-full-html">${bodyHtml || '<em>(No new content)</em>'}</div>
            <div class="sales-v2-latest-html" style="display:none;">${split.latestHtml || '<em>(No new content)</em>'}</div>
            ${attachmentsHtml(m)}
          </div>
        </article>`;
    }

    function sectionBlockHtml(key, title, badgeText, list, isCustomerThread, extraTopHtml) {
        const isOpen = openBefore.has(key);
        const cards = list.length
            ? list.map(m => cardHtml(m, isCustomerThread)).join("")
            : `<p class="text-muted" style="margin:8px 0;">No emails in this section.</p>`;

        return `<details class="sales-v2-block" data-block="${esc(key)}" ${isOpen ? "open" : ""} style="margin-bottom:12px;border:1px solid #e2e8f0;border-radius:10px;background:#ffffff;">
          <summary style="cursor:pointer;padding:10px 14px;font-weight:600;background:#f1f5f9;border-radius:10px;list-style:none;display:flex;justify-content:space-between;align-items:center;">
            <span>${esc(title)}</span>
            <span style="font-size:11px;padding:2px 8px;border-radius:999px;background:#e2e8f0;color:#334155;">${esc(badgeText)} (${list.length})</span>
          </summary>
          <div style="padding:6px 12px 12px;">
            ${extraTopHtml || ""}
            ${cards}
          </div>
        </details>`;
    }

    const submitQuoteBtn = frm.doc.doctype === "Quotation"
        ? `<button type="button" class="btn btn-xs btn-primary sales-v2-submit-quote">✉ Submit Quotation via Email</button>`
        : "";

    const headerBar = `<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px;padding:8px 12px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;">
      <div style="font-size:12px;color:#475569;">
        <strong>Order:</strong> Newest to Oldest
        ${ctx.oppName ? ` &nbsp;·&nbsp; <strong>Opportunity:</strong> ${esc(ctx.oppName)}` : ""}
        ${ctx.customerRfq ? ` &nbsp;·&nbsp; <strong>Customer RFQ #:</strong> ${esc(ctx.customerRfq)}` : ""}
        ${unreadCustomer > 0 ? ` &nbsp;·&nbsp; <span style="color:#bd4c2c;font-weight:600;">${unreadCustomer} Unread Customer Email(s)</span>` : ""}
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        ${submitQuoteBtn}
        <button type="button" class="btn btn-xs btn-default sales-v2-compose-inline">+ Compose Email</button>
        <button type="button" class="btn btn-xs btn-default sales-v2-refresh-btn">↻ Refresh</button>
      </div>
    </div>`;

    const unmatchedBulkHtml = (unmatchedEmails.length && ctx.oppName && ctx.linkFieldAvailable)
        ? `<button type="button" class="btn btn-primary btn-xs sales-v2-link-opp" style="margin:6px 0 4px;">Link selected to ${esc(ctx.oppName)}</button>`
        : "";

    $area.html(
        headerBar +
        sectionBlockHtml("customer", "2. Customer Email Thread (Inquiry, Clarifications & Quotation)", "Customer", customerEmails, true, "") +
        sectionBlockHtml("internal", "1. Internal Team Email Thread (Forwards to CRM & Team)", "Internal", internalEmails, false, "") +
        (unmatchedEmails.length
            ? sectionBlockHtml("unmatched", "Other Deal Emails", "Other", unmatchedEmails, true, unmatchedBulkHtml)
            : "")
    );

    const allClassified = [...customerEmails, ...internalEmails, ...unmatchedEmails];
    const byCommName = new Map();
    allClassified.forEach(m => {
        byCommName.set(m.name, m);
        if (m._parent_comm_name && !byCommName.has(m._parent_comm_name)) {
            byCommName.set(m._parent_comm_name, m);
        }
    });

    if (ctx.oppName && ctx.linkFieldAvailable) {
        $area.find("details.sales-v2-block[data-block='unmatched'] article.sales-v2-mail").each(function() {
            const cname = $(this).attr("data-comm");
            if (cname && !String(cname).endsWith("__fwd")) {
                $(this).before(
                    `<label style="display:inline-flex;align-items:center;gap:6px;margin:8px 0 2px;font-size:12px;">` +
                    `<input type="checkbox" class="sales-v2-chk" value="${esc(cname)}"> Link to ${esc(ctx.oppName)}</label>`
                );
            }
        });
    }

    $area.off("click", ".sales-v2-compose-inline").on("click", ".sales-v2-compose-inline", () => {
        const latestCustomer = sales_v2_pick_customer_email(customerEmails) || {
            name: "",
            sender: frm.doc.contact_email || frm.doc.email_id || "",
            recipients: "",
            cc: "",
            subject: `${frm.doc.doctype}: ${frm.doc.name}`,
            sent_or_received: "Received"
        };
        sales_v2_compose(frm, latestCustomer, "reply", customerEmails, ctx, false, true);
    });

    $area.off("click", ".sales-v2-submit-quote").on("click", ".sales-v2-submit-quote", function(e) {
        e.preventDefault(); e.stopPropagation();
        const latestCustomer = sales_v2_pick_customer_email(customerEmails) || {
            name: "",
            sender: frm.doc.contact_email || frm.doc.email_id || "",
            recipients: "",
            cc: "",
            subject: `Quotation ${frm.doc.name}${ctx.customerRfq ? ` [RFQ #${ctx.customerRfq}]` : ""}`,
            sent_or_received: "Received"
        };
        sales_v2_compose(frm, latestCustomer, "reply", customerEmails, ctx, true, false);
    });

    $area.off("click", ".sales-v2-refresh-btn").on("click", ".sales-v2-refresh-btn", () => {
        if (frm.is_dirty()) {
            frappe.show_alert({ message: __("Save your changes first, then refresh."), indicator: "orange" });
            return;
        }
        sales_v2_load(frm);
    });

    $area.off("click", ".sales-v2-toggle-quote").on("click", ".sales-v2-toggle-quote", function() {
        const $btn = $(this);
        const $article = $btn.closest("article.sales-v2-mail");
        const $body = $article.find(".sales-v2-card-body");
        const $full = $body.find(".sales-v2-full-html");
        const $latest = $body.find(".sales-v2-latest-html");
        const curMode = $body.attr("data-mode");

        if (curMode === "full") {
            $body.attr("data-mode", "latest");
            $full.hide();
            $latest.show();
            $btn.text("Show Full Thread");
        } else {
            $body.attr("data-mode", "full");
            $latest.hide();
            $full.show();
            $btn.text("Show Latest Only");
        }
    });

    $area.off("click", ".sales-v2-img").on("click", ".sales-v2-img", function(e) {
        e.preventDefault(); e.stopPropagation();
        const commKey = $(this).attr("data-comm");
        const item = byCommName.get(commKey);
        if (!item) return;
        const split = item._extracted_from_forward
            ? { fullHtml: sales_v2_safe_html(item.content, true), latestHtml: sales_v2_safe_html(item.content, true), hasQuoted: false }
            : sales_v2_split_body(item.content, true);
        const $article = $(this).closest("article.sales-v2-mail");
        $article.find(".sales-v2-full-html").html(split.fullHtml);
        $article.find(".sales-v2-latest-html").html(split.latestHtml);
        $(this).remove();
    });

    $area.off("click", ".sales-v2-link-one").on("click", ".sales-v2-link-one", async function(e) {
        e.preventDefault(); e.stopPropagation();
        const commName = $(this).attr("data-comm");
        if (!commName || !ctx.oppName) return;
        try {
            await frappe.db.set_value("Communication", commName, "custom_deal_opportunity", ctx.oppName);
            frappe.show_alert({ message: __("Linked email to {0}", [ctx.oppName]), indicator: "green" });
            await sales_v2_load(frm);
        } catch (err) {
            frappe.msgprint(__("Could not link communication: {0}", [err.message || err]));
        }
    });

    $area.off("click", ".sales-v2-link-opp").on("click", ".sales-v2-link-opp", async function(e) {
        e.preventDefault(); e.stopPropagation();
        const selected = $area.find(".sales-v2-chk:checked").map((_, el) => el.value).get();
        if (!selected.length) return frappe.msgprint(__("Select at least one email first."));
        try {
            for (const cname of selected) {
                await frappe.db.set_value("Communication", cname, "custom_deal_opportunity", ctx.oppName);
            }
            frappe.show_alert({ message: __("Linked {0} email(s) to {1}", [selected.length, ctx.oppName]), indicator: "green" });
            await sales_v2_load(frm);
        } catch (err) {
            frappe.msgprint(__("Could not link email(s): {0}", [err.message || err]));
        }
    });

    $area.off("click", ".sales-v2-act").on("click", ".sales-v2-act", function(e) {
        e.preventDefault(); e.stopPropagation();
        const commName = $(this).attr("data-comm");
        const act = $(this).attr("data-act");
        const msg = byCommName.get(commName);
        if (!msg) return;
        sales_v2_compose(frm, msg, act, customerEmails, ctx, false, false);
    });

    // PATCH: mark-read only when enabled and the form has no unsaved changes
    // Every received, external email of this deal counts toward the list badge,
    // so mark all of them read (customer, internal-section and "other" cards alike).
    const toMark = [...customerEmails, ...internalEmails, ...unmatchedEmails].filter(m =>
        !m._extracted_from_forward &&
        String(m.sent_or_received || "").toLowerCase() === "received" &&
        !sales_v2_is_internal(m.sender) &&
        !Number(m.custom_customer_read || 0)
    );
    if (SALES_V2_AUTO_MARK_READ && ctx.readTrackingAvailable && toMark.length && !frm.is_dirty()) {
        sales_v2_mark_read(frm, toMark);
    }
}

async function sales_v2_account_sig(sender) {
    const addr = (sales_v2_addrs(sender || "")[0] || "").toLowerCase();
    if (!addr) return "";
    try {
        const res = await frappe.db.get_value("Email Account", { email_id: addr, enable_outgoing: 1 }, ["signature"]);
        const raw = res && res.message && res.message.signature;
        if (raw) return sales_v2_safe_html(raw, true);
    } catch (e) { /* ignore */ }

    try {
        const uRes = await frappe.db.get_value("User", frappe.session.user, ["email_signature"]);
        const uRaw = uRes && uRes.message && uRes.message.email_signature;
        return uRaw ? sales_v2_safe_html(uRaw, true) : "";
    } catch (e) { return ""; }
}

async function sales_v2_all_outgoing_accts() {
    try {
        const rows = await frappe.db.get_list("Email Account", {
            filters: { enable_outgoing: 1 },
            fields: ["name", "email_id"],
            limit_page_length: 200
        });
        return [...new Set((rows || []).map(r =>
            (sales_v2_addrs(r.email_id || r.name)[0] || "").toLowerCase()
        ).filter(Boolean))].sort();
    } catch (e) { return []; }
}

function sales_v2_history_html(list, keepExtracted, fullBody) {
    const esc = sales_v2_esc;
    const items = keepExtracted
        ? (list || [])
        : (list || []).filter(m => !m._extracted_from_forward);
    const chunks = items.map(m => {
        const part = fullBody
            ? sales_v2_safe_html(m.content || "", false)
            : sales_v2_safe_html(sales_v2_new_part(m.content || ""), false);
        const from = esc(m.sender_full_name ? `${m.sender_full_name} <${m.sender || ""}>` : (m.sender || ""));
        const dt = esc(sales_v2_dt(m.communication_date || m.creation || ""));
        const ccLine = (m._cc_list && m._cc_list.length) ? ` · <strong>CC:</strong> ${esc(m._cc_list.join(", "))}` : "";
        return `<div style="margin:10px 0 0;padding:9px 12px;border-left:3px solid #cbd5e1;background:#f8fafc;">
          <div style="font-size:12px;color:#475569;margin-bottom:5px;">
            <strong>From:</strong> ${from} · <strong>Date:</strong> ${dt}${ccLine} · <strong>Subject:</strong> ${esc(m.subject || "")}
          </div>
          <div>${part || "<em>(No readable content)</em>"}</div>
        </div>`;
    });
    return { count: items.length, html: `<div style="margin-top:12px;border-top:1px solid #cbd5e1;padding-top:8px;">${chunks.join("")}</div>` };
}

async function sales_v2_resolve_attachments(urls) {
    const selected = [...new Set((urls || []).filter(Boolean).map(String))];
    const out = [];
    for (const url of selected) {
        const rows = await frappe.db.get_list("File", {
            filters: { file_url: url },
            fields: ["name", "file_name"],
            order_by: "creation desc",
            limit_page_length: 1
        });
        if (!rows || !rows[0] || !rows[0].name) {
            throw new Error(`Uploaded file could not be found: ${url}`);
        }
        out.push(rows[0].name);
    }
    return out;
}

async function sales_v2_compose(frm, original, mode, customerEmails, ctx, isQuoteSubmission, isFreshCompose) {
    const esc = sales_v2_esc;
    const accts = await sales_v2_all_outgoing_accts();

    const companyDomain = /nikeon|ngt/i.test(frm.doc.company || "") ? "@ngt-fzco.ae" : "@ipsol-intl.com";
    const matchedAcct = accts.find(a => a.endsWith(companyDomain)) || accts[0] || "";

    const rawOrigName = String((original && original.name) || "");
    const realCommName = original && original._parent_comm_name
        ? original._parent_comm_name
        : rawOrigName.replace(/__fwd$/i, "");

    const fwd = original ? sales_v2_extract_forwarded(original.content || "") : null;
    const origSender = (original && original._extracted_from_forward
            ? (sales_v2_addrs(original.sender)[0] || "") : "") ||
        (fwd && fwd.sender ? sales_v2_addrs(fwd.sender)[0] : "") ||
        (original ? sales_v2_addrs(original.sender)[0] : "") || "";

    let to = "";
    if (isFreshCompose) {
        to = frm.doc.contact_email || frm.doc.email_id || (!sales_v2_is_internal(origSender) ? origSender : "");
    } else if (mode !== "forward") {
        to = !sales_v2_is_internal(origSender)
            ? origSender
            : (sales_v2_addrs(original && original.recipients).find(a => !sales_v2_is_internal(a)) || "");
    }

    const threadCc = (customerEmails || []).flatMap(m => [
        ...(m._cc_list || []),
        ...sales_v2_addrs(m.cc || "")
    ]);
    const origCc = [
        ...sales_v2_addrs(original && original.cc || ""),
        ...(fwd && fwd.cc ? sales_v2_addrs(fwd.cc) : [])
    ];
    const replyAllExtra = mode === "replyall"
        ? [...sales_v2_addrs(original && original.recipients || ""), ...threadCc]
        : [];
    const ccCandidates = (mode === "forward" || isFreshCompose)
        ? []
        : [...origCc, ...replyAllExtra].filter(a => !sales_v2_is_internal(a) && a !== to && a !== matchedAcct);

    const rfqTag = ctx.customerRfq ? ` [RFQ #${ctx.customerRfq}]` : "";
    const cleanSubj = sales_v2_clean_subject(
        (fwd && fwd.subject) || (original && original.subject) || `${frm.doc.doctype}: ${frm.doc.name}`
    );

    let subject = cleanSubj;
    if (isQuoteSubmission) {
        subject = `Quotation ${frm.doc.name}${rfqTag} — ${cleanSubj}`;
    } else if (!isFreshCompose) {
        subject = (mode === "forward" ? "Fwd: " : "Re: ") + cleanSubj +
            (cleanSubj.toLowerCase().includes(String(ctx.customerRfq || "").toLowerCase()) || !ctx.customerRfq ? "" : rfqTag);
    }

    const formalTemplate = `<p>Dear Sir,</p>
<p>Thank you for providing us with the opportunity to participate in this RFQ.</p>
<p>As per your requirements, please find attached our formal proposal divided into two separate files:</p>
<ol>
  <li>Technical Quotation (Unpriced)</li>
  <li>Commercial Quotation (Priced)</li>
</ol>
<p>We have noted your preferred payment terms (LC/CAD/MRN) and have ensured our offer aligns with your specifications. We hope our proposal meets your expectations and look forward to a positive response.</p>
<p>Please let us know if you require any further technical clarifications or documentation.</p>`;

    const defaultMsg = isQuoteSubmission ? formalTemplate : "";
    // Only the email the user clicked Reply / Reply All / Forward on
    const selectedHistory = (original && original.name)
        ? sales_v2_history_html([original], true, true)
        : { count: 0, html: "" };
    // Entire customer thread (optional, off by default)
    const fullHistory = sales_v2_history_html(customerEmails);
    const sig = matchedAcct ? await sales_v2_account_sig(matchedAcct) : "";

    const dlg = new frappe.ui.Dialog({
        title: isQuoteSubmission
            ? `Submit Quotation via Email — ${frm.doc.name}`
            : isFreshCompose
                ? `Compose Email — ${frm.doc.doctype} ${frm.doc.name}`
                : `${mode === "forward" ? "Forward" : mode === "replyall" ? "Reply All" : "Reply"} — ${frm.doc.doctype} ${frm.doc.name}`,
        size: "large",
        fields: [
            { fieldname: "from_email", label: "From (Select Outgoing Email Account)", fieldtype: "Select", options: ["", ...accts].join("\n"), reqd: 1, default: matchedAcct },
            { fieldname: "to_email", label: "To (Customer)", fieldtype: "Data", reqd: 1, default: to },
            { fieldname: "cc", label: "CC (Keep in loop)", fieldtype: "Data", default: [...new Set(ccCandidates)].join(", ") },
            { fieldname: "subject", label: "Subject", fieldtype: "Data", reqd: 1, default: subject },
            { fieldname: "message", label: "Message (Clarification / Quotation Submission)", fieldtype: "Text Editor", reqd: 1, default: defaultMsg },
            { fieldname: "attach_one", label: "Attachment 1 (Technical Quotation - Unpriced)", fieldtype: "Attach" },
            { fieldname: "attach_two", label: "Attachment 2 (Commercial Quotation - Priced)", fieldtype: "Attach" },
            { fieldname: "attach_three", label: "Attachment 3 (Additional Specs/Data Sheet - Optional)", fieldtype: "Attach" },
            { fieldname: "signature", label: "Company Signature", fieldtype: "Text Editor", default: sig },
            { fieldname: "include_sig", label: "Include signature", fieldtype: "Check", default: 1 },
            { fieldname: "include_hist", label: "Include the selected email with its complete thread below my message", fieldtype: "Check", default: (isFreshCompose || isQuoteSubmission) ? 0 : 1 },
            { fieldname: "include_full", label: "Include the ENTIRE customer thread instead", fieldtype: "Check", default: 0 },
            { fieldname: "hist_prev", label: "Selected Email Preview", fieldtype: "HTML", options: `<details><summary style="cursor:pointer;">Show selected email (${selectedHistory.count})</summary>${selectedHistory.html}</details>` }
        ],
        primary_action_label: isQuoteSubmission ? "Send Quotation Email" : (mode === "forward" ? "Send Forward" : "Send Email"),
        async primary_action(vals) {
            const sender = (sales_v2_addrs(vals.from_email || "")[0] || "").toLowerCase();
            const tos = sales_v2_addrs(vals.to_email || "");
            const ccs = sales_v2_addrs(vals.cc || "");
            const body = sales_v2_to_html_body(String(vals.message || "").trim());

            if (!sender) {
                return frappe.msgprint("Select an outgoing email account in From.");
            }
            if (!tos.length) {
                return frappe.msgprint("Enter at least one To recipient.");
            }
            if (mode !== "forward" && !isFreshCompose && tos.some(sales_v2_is_internal)) {
                return frappe.msgprint("To contains an internal IPSOL/NIKEON address. Check the customer recipient.");
            }
            if (!sales_v2_strip_text(body)) {
                return frappe.msgprint("Write a message before sending.");
            }

            let attachmentIds = [];
            try {
                attachmentIds = await sales_v2_resolve_attachments([
                    vals.attach_one, vals.attach_two, vals.attach_three
                ]);
            } catch (err) {
                return frappe.msgprint("Cannot attach selected file(s): " + (err.message || err));
            }

            const safeSig = vals.include_sig ? sales_v2_safe_html(String(vals.signature || ""), true) : "";
            let content = body;
            if (safeSig.trim()) content += `<br><br>${safeSig}`;
            if (vals.include_full) content += `<br><br>${fullHistory.html}`;
            else if (vals.include_hist && selectedHistory.count) content += `<br><br>${selectedHistory.html}`;

            const shouldSetReplyTo = !isFreshCompose && mode !== "forward" && Boolean(realCommName);

            frappe.confirm(`Send email to <b>${esc(tos.join(", "))}</b>${ccs.length ? `<br>CC: <b>${esc(ccs.join(", "))}</b>` : ""} from <b>${esc(sender)}</b> (${attachmentIds.length} attachment(s))?`, () => {
                frappe.call({
                    method: "frappe.core.doctype.communication.email.make",
                    args: {
                        doctype: frm.doc.doctype,
                        name: frm.doc.name,
                        sender,
                        recipients: tos.join(", "),
                        cc: ccs.join(", "),
                        subject: vals.subject,
                        content,
                        communication_medium: "Email",
                        sent_or_received: "Sent",
                        send_email: 1,
                        attachments: JSON.stringify(attachmentIds),
                        ...(shouldSetReplyTo ? { in_reply_to: realCommName } : {})
                    },
                    freeze: true,
                    freeze_message: "Queuing customer email...",
                    callback(r) {
                        if (!r.exc) {
                            dlg.hide();
                            frappe.show_alert({ message: "Email queued.", indicator: "green" });
                            sales_v2_load(frm);
                        }
                    }
                });
            });
        }
    });

    dlg.show();
    if (sig) dlg.set_value("signature", sig);

    dlg.fields_dict.from_email.df.onchange = async () => {
        const addr = sales_v2_addrs(dlg.get_value("from_email") || "")[0] || "";
        if (addr) {
            const nextSig = await sales_v2_account_sig(addr);
            dlg.set_value("signature", nextSig || "");
        } else {
            dlg.set_value("signature", "");
        }
    };
}

async function sales_v2_mark_read(frm, customerEmails) {
    // Never write while the user has unsaved changes
    if (!SALES_V2_AUTO_MARK_READ || !frm || frm.is_dirty()) return;

    const unread = (customerEmails || []).filter(m =>
        !m._extracted_from_forward &&
        String(m.sent_or_received || "").toLowerCase() === "received" &&
        !Number(m.custom_customer_read || 0)
    );
    if (!unread.length) return;

    const oppName = frm.doc.doctype === "Opportunity" ? frm.doc.name : frm.doc.opportunity;
    const names = [...new Set(unread.map(m => m.name))];

    // 1) One server call: marks the deal's emails read AND recounts the list badges.
    let done = new Set();
    if (oppName) {
        const res = await sales_v2_server_sync(frm, oppName, [], names);
        if (res) done = new Set(res.marked_names || []);
    }
    unread.forEach(m => { if (done.has(m.name)) m.custom_customer_read = 1; });

    // 2) Anything the server did not count (or if the API script is missing): mark one by one.
    for (const m of unread) {
        if (done.has(m.name)) continue;
        if (frm.is_dirty()) return;
        try {
            await frappe.db.set_value("Communication", m.name, "custom_customer_read", 1);
            m.custom_customer_read = 1;
        } catch (e) { /* ignore permission errors */ }
    }
}
})();
