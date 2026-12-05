/* Display-only email HTML. Never insert the preserved source into Desk or a composer. */
(() => {
    if (window.ipsol_email_renderer) return;
    const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
    const allowed = new Set("P DIV SPAN BR STRONG B I EM U S STRIKE SUB SUP H1 H2 H3 H4 H5 H6 BLOCKQUOTE PRE CODE UL OL LI DL DT DD TABLE CAPTION COLGROUP COL THEAD TBODY TFOOT TR TH TD HR A IMG SMALL BIG FONT CENTER ADDRESS SECTION ARTICLE HEADER FOOTER FIGURE FIGCAPTION ABBR Q WBR".split(" "));
    const forbidden = new Set("SCRIPT STYLE IFRAME FRAME FRAMESET OBJECT EMBED APPLET SVG MATH FORM INPUT BUTTON SELECT OPTION TEXTAREA VIDEO AUDIO SOURCE TRACK META LINK BASE TEMPLATE NOSCRIPT TITLE IPSOL-SOURCE-HEAD".split(" "));
    const presentational = new Set("class id title lang dir align valign width height bgcolor color text link alink vlink face size border cellpadding cellspacing colspan rowspan nowrap start type scope rules frame hspace vspace leftmargin rightmargin topmargin bottommargin marginwidth marginheight".split(" "));
    const mounts = new Map();

    function parse(raw) {
        // Template contents are inert even for image/iframe downloads. DOMParser
        // alone is not a network boundary. Preserve head/body attrs with inert
        // wrapper names, because the template HTML parser otherwise drops them.
        const template = document.createElement("template");
        let value = String(raw || "");
        if (!/<\/?[a-z][^>]*>/i.test(value)) value = `<pre style="white-space:pre-wrap;font:inherit">${escape(value)}</pre>`;
        template.innerHTML = value.replace(/<(\/?)(html|head|body)(?=[\s>])/gi, (_, slash, tag) => `<${slash}ipsol-source-${tag.toLowerCase()}`);
        return template.content;
    }

    function latestBody(root) {
        const copy = root.cloneNode(true);
        let removed = false;
        const outlook = copy.querySelector("#divRplyFwdMsg");
        if (outlook) {
            const range = document.createRange(); range.setStartBefore(outlook); range.setEnd(copy, copy.childNodes.length); range.deleteContents(); removed = true;
        }
        copy.querySelectorAll("blockquote,.gmail_quote,.gmail_extra,.yahoo_quoted,.protonmail_quote,.moz-cite-prefix,[type='cite']").forEach(node => {node.remove(); removed = true;});
        const walker = document.createTreeWalker(copy, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
            const node = walker.currentNode;
            if (node.parentElement?.closest("style,script,ipsol-source-head")) continue;
            const value = node.nodeValue || "";
            const match = /(^|\n)(?:On\s+.{4,250}\bwrote\s*:|[-–— ]{2,}\s*Original\s+(?:Message|Mail|Email)?\s*[-–— ]{2,}|Begin forwarded message\s*:|From\s*:\s*.+)/im.exec(value);
            if (!match) continue;
            const context = value.slice(match.index, match.index + 500) + " " + (node.parentElement?.parentElement?.textContent || "").slice(0, 600);
            if (/^\s*From\s*:/i.test(match[0]) && !/\b(?:Sent|Date|To|Subject)\s*:/i.test(context)) continue;
            const range = document.createRange(); range.setStart(node, match.index); range.setEnd(copy, copy.childNodes.length); range.deleteContents(); removed = true; break;
        }
        const visible = copy.cloneNode(true);
        visible.querySelectorAll("style,script,ipsol-source-head").forEach(node => node.remove());
        return removed && (visible.textContent.trim() || visible.querySelector("img")) ? {body: copy, hasQuoted: true} : {body: root, hasQuoted: false};
    }

    function buildDocument(raw, options = {}) {
        const externalImages = options.externalImages !== false;
        const source = parse(raw), originalBody = source.querySelector("ipsol-source-body") || source;
        const latest = latestBody(originalBody), input = options.full === false ? latest.body : originalBody;
        const output = document.implementation.createHTMLDocument("");
        const imageSources = new Set();
        let hasExternalImages = false, unresolvedImages = 0, hasDataImages = false;
        const origin = /^https?:$/.test(window.location?.protocol || "") ? window.location.origin : "https://preview.invalid";
        function imageURL(value) {
            const text = String(value || "").trim();
            if (/^data:image\/(?:png|jpe?g|gif|webp|bmp|avif);base64,[a-z0-9+/=\s]+$/i.test(text)) {
                hasDataImages = true; return text.replace(/\s/g, "");
            }
            if (!text || /[\x00-\x1F\x7F<>\\]/.test(text)) return "";
            // Frappe resolves MIME CIDs when receiving mail. Do not guess the
            // relationship from filenames and accidentally show a different file.
            if (/^cid:/i.test(text)) return "";
            let url;
            try {url = new URL(text, origin);} catch (error) {return "";}
            if (!/^https?:$/.test(url.protocol) || url.username || url.password) return "";
            if (url.origin === origin) {
                if (!/^\/(?:private\/)?files\//i.test(url.pathname)) return "";
            } else {
                hasExternalImages = true;
                if (!externalImages) return "";
            }
            // A quoted CSP attribute is generated below, so punctuation which
            // separates source expressions must be encoded within image URLs.
            const result = url.href.replace(/[;'"`]/g, char => "%" + char.charCodeAt(0).toString(16).toUpperCase());
            imageSources.add(result);
            return result;
        }
        function linkURL(value) {
            const text = String(value || "").trim();
            if (!text || /[\x00-\x1F\x7F<>\\]/.test(text)) return "";
            if (/^#[a-z0-9_.:-]+$/i.test(text)) return text;
            try {
                const url = new URL(text, origin);
                return ["https:", "http:", "mailto:", "tel:"].includes(url.protocol) && !url.username && !url.password ? url.href : "";
            } catch (error) {return "";}
        }
        function declarations(style) {
            const rules = [];
            for (let index = 0; index < (style?.length || 0); index++) {
                const property = style.item(index), priority = style.getPropertyPriority(property);
                let value = style.getPropertyValue(property).trim();
                // Keep normal CSS layout/presentation, including shorthand and
                // responsive tables. Drop execution/indirect resource syntax.
                if (/^(?:behavior|-moz-binding)$/i.test(property) || !value || /[<>\\]|(?:expression|(?:-webkit-)?image-set|cross-fade|paint|element)\s*\(|@import/i.test(value)) continue;
                if (/url\s*\(/i.test(value)) {
                    if (property.startsWith("--")) continue;
                    value = value.replace(/url\(\s*(?:"([^"\n]*)"|'([^'\n]*)'|([^()\s]*))\s*\)/gi, (match, a, b, c) => {
                        const url = imageURL(a ?? b ?? c);
                        return url ? `url("${url.replace(/"/g, "%22")}")` : "none";
                    });
                    if (/url\s*\(/i.test(value.replace(/url\("[^"]*"\)/gi, ""))) continue;
                }
                rules.push(`${property}:${value}${priority ? " !important" : ""}`);
            }
            return rules.join(";");
        }
        function stylesheet(text) {
            // Constructed sheets are never adopted into Desk and cannot load an
            // @import. Only ordinary rules and media/supports groups are copied.
            if (typeof CSSStyleSheet === "undefined" || !CSSStyleSheet.prototype.replaceSync) return "";
            const sheet = new CSSStyleSheet();
            try {sheet.replaceSync(String(text || ""));} catch (error) {return "";}
            const serialize = rules => Array.from(rules || []).map(rule => {
                if (rule.type === 1 && rule.selectorText && !/[<>]/.test(rule.selectorText)) return `${rule.selectorText}{${declarations(rule.style)}}`;
                if ([4, 12].includes(rule.type) && !/[<>\\]|url\s*\(|@import/i.test(rule.conditionText || "")) return `@${rule.type === 4 ? "media" : "supports"} ${rule.conditionText}{${serialize(rule.cssRules)}}`;
                return "";
            }).join("\n");
            return serialize(sheet.cssRules).replace(/</g, "\\3c ");
        }
        function attributes(node, target) {
            for (const attribute of Array.from(node.attributes || [])) {
                const name = attribute.name.toLowerCase(), value = attribute.value;
                if (presentational.has(name) && !/[\x00-\x08\x0B\x0C\x0E-\x1F]/.test(value)) target.setAttribute(name, value);
            }
            const css = declarations(node.style);
            if (css) target.setAttribute("style", css);
            const background = imageURL(node.getAttribute?.("background"));
            if (background) target.setAttribute("background", background);
        }
        function walk(node, parent) {
            if (node.nodeType === 3) {parent.appendChild(output.createTextNode(node.nodeValue)); return;}
            if (node.nodeType !== 1 || forbidden.has(node.tagName)) return;
            if (!allowed.has(node.tagName)) {for (const child of node.childNodes) walk(child, parent); return;}
            const element = output.createElement(node.tagName.toLowerCase());
            attributes(node, element);
            if (node.tagName === "IMG") {
                const url = imageURL(node.getAttribute("src"));
                if (!url) {
                    const placeholder = output.createElement("span");
                    placeholder.setAttribute("style", "display:inline-block;padding:4px 7px;border:1px dashed #cbd5e1;color:#64748b;font:12px Arial,sans-serif");
                    placeholder.textContent = node.getAttribute("alt") || (/^cid:/i.test(node.getAttribute("src") || "") ? "[Embedded image unavailable]" : "[Email image hidden]");
                    parent.appendChild(placeholder); unresolvedImages++; return;
                }
                element.setAttribute("src", url);
                element.setAttribute("alt", node.getAttribute("alt") || "Email image");
                element.setAttribute("loading", "lazy");
                element.setAttribute("decoding", "async");
                element.setAttribute("referrerpolicy", "no-referrer");
                // Drop srcset/picture sources: every URL must use this same gate.
            }
            if (node.tagName === "A") {
                const href = linkURL(node.getAttribute("href"));
                if (href) {element.setAttribute("href", href); if (!href.startsWith("#")) element.setAttribute("target", "_blank"); element.setAttribute("rel", "noopener noreferrer");}
            }
            for (const child of node.childNodes) walk(child, element);
            parent.appendChild(element);
        }
        const originalHTML = source.querySelector("ipsol-source-html");
        if (originalHTML) attributes(originalHTML, output.documentElement);
        if (originalBody.nodeType === 1) attributes(originalBody, output.body);
        for (const child of input.childNodes) walk(child, output.body);
        const css = Array.from(source.querySelectorAll("style")).map(node => stylesheet(node.textContent)).join("\n");
        const images = [...imageSources, ...(hasDataImages ? ["data:"] : [])].join(" ") || "'none'";
        const policy = `default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src ${images}; font-src 'none'; connect-src 'none'; object-src 'none'; frame-src 'none'; media-src 'none'; base-uri 'none'; form-action 'none'`;
        output.head.innerHTML = `<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${escape(policy)}"><meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width,initial-scale=1">`;
        const baseline = output.createElement("style");
        baseline.textContent = "html{color-scheme:light;font:14px/1.5 Arial,sans-serif}body{margin:0;padding:12px;box-sizing:border-box;overflow-wrap:break-word}img{max-width:100%;height:auto}table{border-collapse:separate}pre{white-space:pre-wrap}";
        output.head.appendChild(baseline);
        if (css) {const style = output.createElement("style"); style.textContent = css; output.head.appendChild(style);}
        return {html: "<!doctype html>\n" + output.documentElement.outerHTML, hasQuoted: latest.hasQuoted, hasExternalImages, unresolvedImages};
    }

    function dispose(container) {
        const state = mounts.get(container);
        if (!state) return;
        state.observer?.disconnect(); state.resizeObserver?.disconnect(); state.frame.removeEventListener("load", state.loaded);
        window.removeEventListener("resize", state.resize);
        for (const [image, callback] of state.images) {image.removeEventListener("load", callback); image.removeEventListener("error", callback);}
        state.frame.remove();
        mounts.delete(container);
    }
    function disposeAll(root) {
        for (const container of [...mounts.keys()]) if (!root || root === container || root.contains(container)) dispose(container);
    }
    function hasSelection(root) {
        for (const [container, state] of mounts) {
            if (root && root !== container && !root.contains(container)) continue;
            try {if (state.frame.contentWindow?.getSelection()?.toString()) return true;} catch (error) { /* Ignore an unavailable frame. */ }
        }
        return false;
    }
    function render(container, raw, options = {}) {
        dispose(container);
        const result = buildDocument(raw, options), frame = document.createElement("iframe");
        frame.className = "ipsol-email-frame";
        frame.setAttribute("title", options.title || "Formatted email");
        // Same-origin enables measurement and authenticated File images; scripts
        // are forbidden by BOTH the sandbox and CSP. Never add allow-scripts.
        frame.setAttribute("sandbox", "allow-same-origin allow-popups allow-popups-to-escape-sandbox");
        frame.setAttribute("referrerpolicy", "no-referrer");
        frame.setAttribute("loading", "lazy");
        frame.style.cssText = "display:block;width:100%;height:180px;min-height:100px;border:0;background:#fff;color-scheme:light";
        const state = {frame, images: [], loaded: null, resize: null, observer: null, resizeObserver: null};
        state.resize = () => {
            if (!container.isConnected || mounts.get(container) !== state) return;
            try {
                const body = frame.contentDocument?.body;
                if (!body) return;
                const height = Math.max(body.scrollHeight, body.offsetHeight, body.getBoundingClientRect().height);
                // Do not add padding to the measured height: full-document email
                // templates using 100%/100vh would grow on every resize callback.
                frame.style.height = Math.min(2000, Math.max(100, Math.ceil(height))) + "px";
            } catch (error) { /* The bounded scrollable frame remains readable. */ }
        };
        state.loaded = () => {
            if (mounts.get(container) !== state) return;
            state.resizeObserver?.disconnect();
            try {
                const body = frame.contentDocument?.body;
                if (!body) return;
                for (const image of body.querySelectorAll("img")) {image.addEventListener("load", state.resize); image.addEventListener("error", state.resize); state.images.push([image, state.resize]);}
                if (typeof ResizeObserver !== "undefined") {state.resizeObserver = new ResizeObserver(state.resize); state.resizeObserver.observe(body);}
                state.resize();
            } catch (error) { /* CSP/sandbox remains the primary boundary. */ }
        };
        mounts.set(container, state);
        frame.addEventListener("load", state.loaded);
        window.addEventListener("resize", state.resize);
        // Accordion opening and closing can change the available width/height.
        if (typeof MutationObserver !== "undefined") {
            state.observer = new MutationObserver(state.resize);
            for (let parent = container.parentElement; parent; parent = parent.parentElement) if (parent.tagName === "DETAILS") state.observer.observe(parent, {attributes: true, attributeFilter: ["open"]});
        }
        frame.srcdoc = result.html;
        container.replaceChildren(frame);
        return result;
    }
    window.ipsol_email_renderer = {buildDocument, render, dispose, disposeAll, hasSelection};
})();
