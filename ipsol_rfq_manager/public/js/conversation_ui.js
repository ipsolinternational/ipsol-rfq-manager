/* Rich email presentation adapted from the supplied IPSOL V10 / sales V2 scripts. */
(() => {
    if (window.ipsol_conversation_ui) return;
    const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
    const addresses = value => [...new Set((String(value || "").match(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi) || []).map(v => v.toLowerCase()))];
    const internal = value => addresses(value).length > 0 && addresses(value).every(v => /@(ipsol-intl\.com|ngt-fzco\.ae)$/i.test(v));
    const plain = html => new DOMParser().parseFromString(String(html || ""), "text/html").body.textContent || "";
    const toHTML = value => /<\/?[a-z][^>]*>/i.test(String(value || "")) ? String(value || "") : escape(value).replace(/\r?\n/g, "<br>");
    const fileURL = value => {
        const path = String(value || "").trim();
        return /^\/(?:private\/)?files\//i.test(path) && !/[\\<>\x00-\x20]/.test(path) ? path : "";
    };
    const linkURL = value => {
        const href = String(value || "").trim();
        if (/[\x00-\x20\\]/.test(href)) return "";
        return /^(https?:\/\/|mailto:)/i.test(href) || fileURL(href) ? href : "";
    };
    function safeHTML(raw, remoteImages = false) {
        const source = new DOMParser().parseFromString(toHTML(raw), "text/html").body;
        const output = document.createElement("div");
        const allowed = new Set("P DIV SPAN BR STRONG B I EM U S SUB SUP H1 H2 H3 H4 H5 H6 BLOCKQUOTE PRE CODE UL OL LI TABLE THEAD TBODY TFOOT TR TH TD HR A IMG SMALL FONT CENTER".split(" "));
        const forbidden = new Set("SCRIPT STYLE IFRAME OBJECT EMBED SVG MATH FORM INPUT BUTTON SELECT TEXTAREA VIDEO AUDIO META LINK BASE TEMPLATE NOSCRIPT".split(" "));
        const styles = "color background-color font-family font-size font-weight font-style text-align text-decoration line-height vertical-align border border-color border-width border-style border-collapse padding padding-left padding-right padding-top padding-bottom margin margin-left margin-right margin-top margin-bottom width height max-width white-space list-style-type".split(" ");
        function walk(node, parent) {
            if (node.nodeType === 3) {parent.appendChild(document.createTextNode(node.nodeValue)); return;}
            if (node.nodeType !== 1 || forbidden.has(node.tagName)) return;
            if (!allowed.has(node.tagName)) {for (const child of node.childNodes) walk(child, parent); return;}
            const element = document.createElement(node.tagName.toLowerCase());
            if (node.tagName === "IMG") {
                const src = String(node.getAttribute("src") || "").trim();
                if (!(fileURL(src) || (remoteImages && /^https:\/\//i.test(src) && !/[\x00-\x20\\]/.test(src)))) {
                    const placeholder = document.createElement("span");
                    placeholder.className = "ipsol-hidden-image";
                    placeholder.textContent = "[inline image hidden]";
                    parent.appendChild(placeholder);
                    return;
                }
                element.setAttribute("src", src);
                element.setAttribute("alt", node.getAttribute("alt") || "Email image");
                element.setAttribute("loading", "lazy");
                element.setAttribute("referrerpolicy", "no-referrer");
            }
            if (node.tagName === "A") {
                const href = linkURL(node.getAttribute("href"));
                if (href) {element.setAttribute("href", href); element.setAttribute("target", "_blank"); element.setAttribute("rel", "noopener noreferrer");}
            }
            if (["TD", "TH"].includes(node.tagName)) for (const attr of ["colspan", "rowspan"]) {
                const value = node.getAttribute(attr);
                if (/^\d{1,2}$/.test(value || "")) element.setAttribute(attr, value);
            }
            if (node.tagName === "FONT") {
                const color = String(node.getAttribute("color") || "");
                const face = String(node.getAttribute("face") || "");
                if (/^(#[0-9a-f]{3,8}|[a-z]{3,20})$/i.test(color)) element.style.color = color;
                if (/^[a-z0-9 ,\-]{2,70}$/i.test(face)) element.style.fontFamily = face;
            }
            for (const property of styles) {
                const value = node.style?.getPropertyValue(property)?.trim();
                if (value && value.length <= 180 && !/url\s*\(|expression\s*\(|@import|[<>\\{}]/i.test(value)) element.style.setProperty(property, value);
            }
            if (node.tagName === "IMG") {element.style.maxWidth = "100%"; element.style.height = "auto";}
            for (const child of node.childNodes) walk(child, element);
            parent.appendChild(element);
        }
        for (const node of source.childNodes) walk(node, output);
        return output.innerHTML;
    }
    function splitBody(raw, remoteImages = false) {
        const source = new DOMParser().parseFromString(toHTML(raw), "text/html");
        const root = source.body;
        const fullHTML = safeHTML(raw, remoteImages);
        root.querySelectorAll("blockquote,.gmail_quote,.gmail_extra,.yahoo_quoted,.protonmail_quote,.moz-cite-prefix,#divRplyFwdMsg,[type='cite']").forEach(node => node.remove());
        const walker = source.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        let boundary;
        while (walker.nextNode()) {
            const node = walker.currentNode;
            const value = node.nodeValue || "";
            const pattern = /(^|\n)(?:On\s+.{4,250}\bwrote\s*:|[-–— ]{2,}\s*Original\s+(?:Message|Mail|Email)?\s*[-–— ]{2,}|Begin forwarded message\s*:|From\s*:\s*.+)/im;
            const match = pattern.exec(value);
            if (!match) continue;
            const context = value.slice(match.index, match.index + 500) + " " + (node.parentElement?.parentElement?.textContent || "").slice(0, 600);
            if (/^\s*From\s*:/i.test(match[0]) && !/\b(?:Sent|Date|To|Subject)\s*:/i.test(context)) continue;
            boundary = {node, offset: match.index}; break;
        }
        if (boundary) {
            const range = source.createRange();
            range.setStart(boundary.node, boundary.offset);
            range.setEnd(root, root.childNodes.length);
            range.deleteContents();
        }
        const latestHTML = plain(root.innerHTML).trim() ? safeHTML(root.innerHTML, remoteImages) : fullHTML;
        return {fullHTML, latestHTML, hasQuoted: latestHTML !== fullHTML};
    }
    function section(row) {
        if (row.section) return row.section;
        const recipients = addresses([row.recipients || "", row.cc || ""].join(","));
        if (internal(row.sender) && recipients.every(internal)) return "internal";
        return row.sent_or_received === "Received" || recipients.some(value => !internal(value)) ? "customer" : "other";
    }
    function date(value) {
        if (!value) return "";
        if (/^\d{4}-\d{2}-\d{2}(?:[ T]|$)/.test(String(value)) && window.frappe?.datetime?.str_to_user) {
            const result = frappe.datetime.str_to_user(value);
            if (result && !/invalid/i.test(result)) return result;
        }
        return String(value).replace(/\.\d+$/, "");
    }
    window.ipsol_conversation_ui = {escape, addresses, internal, plain, toHTML, fileURL, safeHTML, splitBody, section, date};
})();
