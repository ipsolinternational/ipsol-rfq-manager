/* Run with: npm ci --prefix tests/js --ignore-scripts && node --test tests/js/*.js
 * Real DOM/CSS parsing tests inspect generated sandbox and CSP restrictions.
 * jsdom does not enforce those policies; live-browser verification is still needed.
 */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const {JSDOM, requestInterceptor} = require("jsdom");

const source = fs.readFileSync(path.resolve(__dirname, "../../ipsol_rfq_manager/public/js/conversation_email_renderer.js"), "utf8");
const site = "https://erp.example.invalid/";
const logo = {name: "FILE-LOGO", file_name: "logo.png", file_url: "/private/files/logo.png"};
const raster = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl6N0sAAAAASUVORK5CYII=";

function harness(t, options = {}) {
    const dom = new JSDOM("<!doctype html><html><head><style>.host-sentinel {color: rgb(1, 2, 3)}</style></head><body><div class='host-sentinel'>ERPNext</div><div id='email'></div></body></html>", {
        url: site + "desk/opportunity/OPP-1", runScripts: "outside-only", pretendToBeVisual: true, ...options,
    });
    const {window} = dom;
    window.__ = value => value;
    window.eval(source);
    t.after(() => {
        window.ipsol_email_renderer?.dispose(window.document.getElementById("email"));
        window.close();
    });
    return {window, document: window.document, renderer: window.ipsol_email_renderer,
        container: window.document.getElementById("email")};
}

function parse(t, result) {
    assert.equal(typeof result.html, "string");
    const rendered = new JSDOM(result.html, {url: site});
    t.after(() => rendered.window.close());
    return {document: rendered.window.document, window: rendered.window};
}

function csp(document) {
    const meta = [...document.querySelectorAll("meta")].find(node => node.httpEquiv.toLowerCase() === "content-security-policy");
    assert.ok(meta, "The isolated email document must have a CSP");
    return new Map(meta.content.split(";").map(part => part.trim()).filter(Boolean).map(part => {
        const [directive, ...values] = part.split(/\s+/);
        return [directive, values];
    }));
}

const offer = `<!doctype html><html><head><style>
    .brand { color: #1456a0; font-family: Georgia, serif; font-size: 18px; }
    table.quote { border-collapse: collapse; width: 640px; }
    .quote td { border: 2px solid #124578; padding: 12px; background-color: #eef4fa; }
    @media (max-width: 600px) { table.quote { width: 100%; } }
    </style></head><body bgcolor="#ffffff" style="color:#223344">
    <h2 class="brand" id="offer-heading">Supplier offer</h2>
    <table class="quote" width="640" cellpadding="12" cellspacing="0" border="1">
    <tr><td colspan="2" align="center" valign="top">Valve specification</td></tr>
    <tr><td>Unit price</td><td><font face="Georgia" color="#008000" size="4">100.00</font></td></tr>
    </table><p style="font-size:14pt;letter-spacing:1px">Delivery: 4 weeks</p>
    </body></html>`;

test("original stylesheet classes, fonts, colors and quotation table presentation survive", t => {
    const {renderer} = harness(t);
    const result = renderer.buildDocument(offer, {externalImages: false, full: true});
    const {document, window} = parse(t, result);
    const heading = document.getElementById("offer-heading");
    assert.equal(heading.textContent, "Supplier offer");
    assert.equal(heading.className, "brand");
    assert.equal(window.getComputedStyle(heading).color, "rgb(20, 86, 160)");
    assert.match(window.getComputedStyle(heading).fontFamily, /Georgia/i);
    const table = document.querySelector("table.quote");
    assert.ok(table);
    assert.equal(table.getAttribute("cellpadding"), "12");
    assert.equal(table.getAttribute("cellspacing"), "0");
    assert.equal(table.querySelector("td").getAttribute("colspan"), "2");
    assert.equal(window.getComputedStyle(table.querySelector("td")).backgroundColor, "rgb(238, 244, 250)");
    assert.equal(document.querySelector("font").getAttribute("face"), "Georgia");
    assert.match(document.querySelector("p").style.fontSize, /^14pt$/);
    assert.equal(result.hasQuoted, false);
});

test("document-level font styling inherits into the email body", t => {
    const {renderer} = harness(t);
    const result = renderer.buildDocument('<html style="font-family:Georgia,serif;font-size:22px;color:#345678"><head><style>html{line-height:1.7}</style></head><body><p>Original document font</p></body></html>');
    const {document, window} = parse(t, result);
    assert.match(window.getComputedStyle(document.body).fontFamily, /Georgia/);
    assert.equal(window.getComputedStyle(document.body).fontSize, "22px");
    assert.equal(window.getComputedStyle(document.body).color, "rgb(52, 86, 120)");
});

test("email CSS is isolated from the ERPNext document", t => {
    const {renderer, document, container, window} = harness(t);
    renderer.render(container, "<style>body {background:red} .host-sentinel {color:red} #email {display:none}</style><p id='foreign-body'>Offer</p>", {externalImages: false, full: true});
    const iframe = container.querySelector("iframe");
    assert.ok(iframe);
    assert.ok(iframe.srcdoc.includes("foreign-body"));
    assert.equal(container.querySelector("style"), null);
    assert.equal(document.querySelector("#foreign-body"), null);
    assert.equal(window.getComputedStyle(document.querySelector(".host-sentinel")).color, "rgb(1, 2, 3)");
    assert.ok(iframe.getAttribute("title"), "Screen readers need an email frame title");
});

test("rendered iframe cannot enable email scripts, forms or top navigation", t => {
    const {renderer, container} = harness(t);
    renderer.render(container, offer, {externalImages: false, full: true});
    const iframe = container.querySelector("iframe");
    assert.ok(iframe.hasAttribute("sandbox"));
    const permissions = iframe.getAttribute("sandbox").split(/\s+/);
    for (const permission of ["allow-scripts", "allow-forms", "allow-top-navigation", "allow-top-navigation-by-user-activation"]) {
        assert.equal(permissions.includes(permission), false, permission + " must stay disabled");
    }
    assert.equal(iframe.referrerPolicy || iframe.getAttribute("referrerpolicy"), "no-referrer");
});

test("the generated CSP denies executable and navigational resource types", t => {
    const {renderer} = harness(t);
    const {document} = parse(t, renderer.buildDocument(offer, {externalImages: false, full: true}));
    const policy = csp(document);
    for (const directive of ["default-src", "script-src", "object-src", "frame-src", "connect-src", "form-action", "base-uri"]) {
        assert.deepEqual(policy.get(directive), ["'none'"], directive);
    }
    assert.ok(policy.get("style-src").includes("'unsafe-inline'"));
    assert.equal(policy.get("script-src").includes("'unsafe-inline'"), false);
    assert.equal(document.head.querySelector("meta[http-equiv]").httpEquiv.toLowerCase(), "content-security-policy");
    const headNodes = [...document.head.children];
    const policyIndex = headNodes.findIndex(node => node.matches("meta[http-equiv='Content-Security-Policy' i]"));
    assert.ok(headNodes.every((node, index) => !node.matches("style,link,script,iframe,img") || index > policyIndex), "CSP must precede every resource-capable head element");
});

test("scripts, event attributes, active embeds, forms and original metadata are removed", t => {
    const {renderer} = harness(t);
    const input = `<html><head><base href="https://evil.invalid/" target="_top"><meta http-equiv="refresh" content="0;url=https://evil.invalid/"><link rel="stylesheet" href="https://evil.invalid/a.css"></head>
        <body onload="parent.pwned=1"><script>parent.pwned=1</script><iframe srcdoc="<script>alert(1)</script>"></iframe><object data="https://evil.invalid/"></object><embed src="https://evil.invalid/"><form action="/api/method/change"><input name="password"><button>Send</button></form><svg onload="alert(1)"><script>alert(1)</script></svg><math><mtext>bad</mtext></math><template shadowrootmode="open"><script>alert(1)</script></template><p onclick="alert(1)" onanimationstart="alert(2)">Keep readable text</p></body></html>`;
    const {document} = parse(t, renderer.buildDocument(input, {externalImages: false, full: true}));
    assert.equal(document.querySelector("script,iframe,object,embed,form,input,button,svg,math,template,base,link"), null);
    assert.equal(document.querySelector("meta[http-equiv='refresh']"), null);
    for (const node of document.querySelectorAll("*")) {
        assert.equal([...node.attributes].some(attribute => /^on/i.test(attribute.name)), false, node.outerHTML);
    }
    assert.ok(document.body.textContent.includes("Keep readable text"));
});

test("dangerous and obfuscated hyperlink schemes never become navigable", t => {
    const {renderer} = harness(t);
    const input = `<p><a href="javascript:alert(1)">one</a><a href="java&#x09;script:alert(2)">two</a><a href="data:text/html,&lt;script&gt;alert(3)&lt;/script&gt;">three</a><a href="vbscript:alert(4)">four</a><a href="file:///etc/passwd">five</a><a href="https://supplier.example.invalid/offer" target="_top" ping="https://evil.invalid/track">safe</a></p>`;
    const {document} = parse(t, renderer.buildDocument(input, {externalImages: false, full: true}));
    for (const link of document.querySelectorAll("a[href]")) {
        assert.match(link.getAttribute("href"), /^https:\/\/supplier\.example\.invalid\/offer$/);
        assert.equal(link.target, "_blank");
        assert.ok(link.rel.includes("noopener"));
        assert.ok(link.rel.includes("noreferrer"));
        assert.equal(link.hasAttribute("ping"), false);
    }
    assert.ok(document.body.textContent.includes("one"));
});

test("attached raster images remain visible when external email images are disabled", t => {
    const {renderer} = harness(t);
    const input = `<p>Attached logo</p><img src="/private/files/logo.png" alt="Supplier logo" width="120" height="60"><img src="https://tracking.example.invalid/pixel.png" alt="External logo"><table background="https://tracking.example.invalid/table.png"><tr><td style="background-image:url(https://tracking.example.invalid/cell.png)">Offer</td></tr></table>`;
    const result = renderer.buildDocument(input, {externalImages: false, full: true, files: [logo]});
    const {document} = parse(t, result);
    assert.equal(result.hasExternalImages, true);
    const images = [...document.querySelectorAll("img[src]")];
    assert.ok(images.some(image => new URL(image.getAttribute("src"), site).pathname === logo.file_url));
    assert.equal(images.some(image => /tracking\.example/.test(image.getAttribute("src"))), false);
    const policy = csp(document);
    assert.equal(policy.get("img-src").some(value => value === "https:" || value.includes("tracking.example")), false);
});

test("explicit external image display permits the intended image without broadening script or stylesheet sources", t => {
    const {renderer} = harness(t);
    const result = renderer.buildDocument('<img src="https://supplier.example.invalid/logo.png" alt="Logo">', {externalImages: true, full: true});
    const {document} = parse(t, result);
    assert.equal(document.querySelector("img").getAttribute("src"), "https://supplier.example.invalid/logo.png");
    assert.equal(result.hasExternalImages, true);
    assert.deepEqual(csp(document).get("script-src"), ["'none'"]);
    assert.equal(csp(document).get("style-src").some(value => /^https?:/.test(value)), false);
});

test("safe inline raster data is preserved while SVG and non-image data sources are rejected", t => {
    const {renderer} = harness(t);
    const input = `<img src="${raster}" alt="Embedded picture"><img src="data:image/svg+xml,&lt;svg onload='alert(1)'&gt;&lt;/svg&gt;"><img src="data:text/html,hello">`;
    const {document} = parse(t, renderer.buildDocument(input, {externalImages: false, full: true}));
    const sources = [...document.querySelectorAll("img[src]")].map(image => image.getAttribute("src"));
    assert.ok(sources.includes(raster));
    assert.equal(sources.some(src => /svg\+xml|data:text/i.test(src)), false);
});

test("Frappe's resolved private image URL keeps its File identity query", t => {
    const {renderer} = harness(t);
    const {document} = parse(t, renderer.buildDocument('<img src="/private/files/logo.png?fid=FILE-LOGO" alt="Logo">', {externalImages: false, full: true, files: [logo]}));
    const image = document.querySelector("img[src]");
    assert.ok(image);
    const url = new URL(image.getAttribute("src"), site);
    assert.equal(url.pathname, logo.file_url);
    assert.equal(url.searchParams.get("fid"), logo.name);
});

test("valid image and attachment URLs with spaces are encoded rather than hidden", t => {
    const {renderer} = harness(t);
    const result = renderer.buildDocument('<img src="/private/files/Company Logo.png?fid=FILE-ID"><img src="https://vendor.example/Product Picture.png"><a href="/private/files/Offer Final.pdf?fid=OFFER">Offer</a>', {externalImages: true});
    const {document} = parse(t, result);
    const images = [...document.querySelectorAll("img")];
    assert.equal(images.length, 2);
    assert.equal(images[0].src, site + "private/files/Company%20Logo.png?fid=FILE-ID");
    assert.equal(images[1].src, "https://vendor.example/Product%20Picture.png");
    assert.equal(document.querySelector("a").href, site + "private/files/Offer%20Final.pdf?fid=OFFER");
    assert.ok(csp(document).get("img-src").includes(images[0].src));
    assert.equal(result.unresolvedImages, 0);
});

test("unresolved CID images remain identifiable instead of using an unrelated attachment", t => {
    const {renderer} = harness(t);
    const result = renderer.buildDocument('<p>Technical diagram:</p><img src="cid:logo.png" alt="Valve drawing">', {externalImages: false, full: true, files: [logo]});
    const {document} = parse(t, result);
    assert.ok(result.unresolvedImages);
    assert.equal([...document.querySelectorAll("img[src]")].some(image => image.getAttribute("src").includes("logo.png")), false);
    assert.ok(document.body.textContent.includes("Technical diagram"));
});

test("body styling and background attributes survive without a default white rule replacing the original", t => {
    const {renderer} = harness(t);
    const input = '<html lang="en"><head><style>.original-body {font-family:Georgia,serif}</style></head><body class="original-body" bgcolor="#fff0cc" background="/private/files/logo.png" dir="rtl" style="color:#123456"><p>Offer body</p></body></html>';
    const {document, window} = parse(t, renderer.buildDocument(input, {externalImages: false, full: true, files: [logo]}));
    assert.equal(document.documentElement.lang, "en");
    assert.equal(document.body.className, "original-body");
    assert.equal(document.body.getAttribute("bgcolor"), "#fff0cc");
    assert.equal(new URL(document.body.getAttribute("background"), site).pathname, logo.file_url);
    assert.equal(document.body.dir, "rtl");
    assert.equal(window.getComputedStyle(document.body).color, "rgb(18, 52, 86)");
    assert.match(window.getComputedStyle(document.body).fontFamily, /Georgia/i);
    // jsdom does not implement bgcolor's presentational hint. Check the actual
    // rule that would otherwise override that hint in Chromium/Firefox.
    const defaultBodyRules = [...document.styleSheets].flatMap(sheet => [...sheet.cssRules]).filter(rule => rule.selectorText === "body");
    assert.equal(defaultBodyRules.some(rule => rule.style.getPropertyValue("background") || rule.style.getPropertyValue("background-color")), false);
});

test("external image control also filters stylesheet URLs, inline CSS and background attributes", t => {
    const {renderer} = harness(t);
    const input = '<style>.branded{background-image:url("https://supplier.example.invalid/banner.png");border-image-source:url("https://supplier.example.invalid/border.png")}</style><div class="branded" style="background-image:url(https://supplier.example.invalid/inline.png)">Offer</div><table background="https://supplier.example.invalid/table.png"><tr><td>Item</td></tr></table>';
    const hidden = renderer.buildDocument(input, {externalImages: false, full: true});
    const visible = renderer.buildDocument(input, {externalImages: true, full: true});
    assert.equal(hidden.hasExternalImages, true);
    assert.equal(visible.hasExternalImages, true);
    assert.equal(hidden.html.includes("https://supplier.example.invalid/"), false);
    const shown = parse(t, visible).document;
    assert.ok(shown.querySelector(".branded").style.backgroundImage.includes("inline.png"));
    assert.equal(shown.querySelector("table").getAttribute("background"), "https://supplier.example.invalid/table.png");
    const styles = [...shown.querySelectorAll("style")].map(node => node.textContent).join("\n");
    assert.ok(styles.includes("banner.png"));
    assert.ok(styles.includes("border.png"));
    const sources = csp(shown).get("img-src");
    for (const filename of ["banner.png", "border.png", "inline.png", "table.png"]) assert.ok(sources.some(value => value.includes(filename)), filename);
});

test("parsing untrusted resource tags does not activate them before sanitization", async t => {
    const requested = [];
    const {renderer, document} = harness(t, {resources: {interceptors: [requestInterceptor(request => {
        requested.push(request.url);
        return new Response("", {headers: {"Content-Type": "text/css"}});
    })]}});
    renderer.buildDocument('<head><link rel="stylesheet" href="https://blocked.example.invalid/raw.css"><style>@import "https://blocked.example.invalid/import.css";</style></head><body><iframe src="https://blocked.example.invalid/frame"></iframe><img src="https://blocked.example.invalid/tracker.png"><p>Offer</p></body>', {externalImages: false, full: true});
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(requested, []);
    // Confirm the mock resource boundary is active, rather than relying only
    // on jsdom's default disabled resource mode. No real network is contacted.
    const probe = document.createElement("link");
    probe.rel = "stylesheet";
    probe.href = "https://probe.example.invalid/check.css";
    const loaded = new Promise((resolve, reject) => {
        probe.addEventListener("load", resolve, {once: true});
        probe.addEventListener("error", reject, {once: true});
    });
    document.head.appendChild(probe);
    await loaded;
    assert.deepEqual(requested, ["https://probe.example.invalid/check.css"]);
});

test("latest-only mode keeps original CSS while full mode retains quoted thread content", t => {
    const {renderer} = harness(t);
    const input = '<html><head><style>.brand {color:#1456a0}</style></head><body><p class="brand">Our updated offer</p><blockquote><p>Previous offer</p></blockquote></body></html>';
    const full = renderer.buildDocument(input, {externalImages: false, full: true});
    const latest = renderer.buildDocument(input, {externalImages: false, full: false});
    const fullDoc = parse(t, full).document;
    const latestDoc = parse(t, latest).document;
    assert.equal(full.hasQuoted, true);
    assert.equal(latest.hasQuoted, true);
    assert.ok(fullDoc.body.textContent.includes("Previous offer"));
    assert.equal(latestDoc.body.textContent.includes("Previous offer"), false);
    assert.ok(latestDoc.body.textContent.includes("Our updated offer"));
    assert.ok([...latestDoc.querySelectorAll("style")].some(style => style.textContent.includes(".brand")));
});

test("plain text email keeps line breaks and literal comparison symbols", t => {
    const {renderer} = harness(t);
    const {document} = parse(t, renderer.buildDocument("Price < 100 & quantity > 2\nDelivery: 4 weeks", {externalImages: false, full: true}));
    assert.ok(document.body.textContent.includes("Price < 100 & quantity > 2"));
    assert.ok(document.body.textContent.includes("Delivery: 4 weeks"));
    assert.ok(document.querySelector("br,pre") || /pre/.test(document.body.style.whiteSpace));
});

test("external stylesheet imports and font fetches cannot bypass image controls", t => {
    const {renderer} = harness(t);
    const input = '<style>@import url("https://evil.invalid/tracker.css"); @font-face {font-family: Tracker; src:url("https://evil.invalid/tracker.woff2")} .quote {color:blue}</style><p class="quote">Visible</p>';
    const {document} = parse(t, renderer.buildDocument(input, {externalImages: false, full: true}));
    const policy = csp(document);
    assert.equal(policy.get("style-src").some(value => /^https?:/.test(value)), false);
    assert.deepEqual(policy.get("font-src") || policy.get("default-src"), ["'none'"]);
    assert.ok(document.body.textContent.includes("Visible"));
});

test("rerender replaces the previous frame and dispose removes the mounted email", t => {
    const {renderer, container} = harness(t);
    renderer.render(container, "<p>First offer</p>", {externalImages: false, full: true});
    const previous = container.querySelector("iframe");
    renderer.render(container, "<p>Revised offer</p>", {externalImages: false, full: true});
    assert.equal(container.querySelectorAll("iframe").length, 1);
    assert.ok(container.querySelector("iframe").srcdoc.includes("Revised offer"));
    assert.equal(previous.isConnected, false);
    renderer.dispose(container);
    assert.equal(container.querySelector("iframe"), null);
    renderer.dispose(container);
});

test("selection inside a mounted email is detected within its conversation scope", t => {
    const {renderer, container, document} = harness(t);
    renderer.render(container, "<p>Valve price: 100.00</p>", {externalImages: false, full: true});
    const frame = container.querySelector("iframe");
    // jsdom does not load srcdoc, so provide the controlled text in the real
    // iframe document before exercising its own Range and Selection objects.
    frame.contentDocument.body.textContent = "Valve price: 100.00";
    const range = frame.contentDocument.createRange();
    range.selectNodeContents(frame.contentDocument.body);
    const selection = frame.contentWindow.getSelection();
    selection.addRange(range);
    assert.equal(selection.toString(), "Valve price: 100.00");
    assert.equal(renderer.hasSelection(container), true);
    assert.equal(renderer.hasSelection(document.body), true);
    assert.equal(renderer.hasSelection(document.querySelector(".host-sentinel")), false);
    selection.removeAllRanges();
    assert.equal(renderer.hasSelection(container), false);
    selection.addRange(range);
    renderer.dispose(container);
    assert.equal(renderer.hasSelection(document.body), false);
});

test("an unavailable iframe selection does not break conversation refresh", t => {
    const {renderer, container, window} = harness(t);
    renderer.render(container, "<p>Offer</p>", {externalImages: false, full: true});
    const frame = container.querySelector("iframe");
    Object.defineProperty(frame, "contentWindow", {get() {throw new window.DOMException("Cross-origin frame", "SecurityError");}});
    assert.equal(renderer.hasSelection(container), false);
});

test("viewport-height email measurements do not accumulate pixels on repeated resize", t => {
    const {renderer, container, window} = harness(t);
    renderer.render(container, '<html style="height:100%"><body style="min-height:100vh">Full-height message</body></html>');
    const frame = container.querySelector("iframe"), body = frame.contentDocument.body;
    // jsdom has no layout engine. Model the measurable contract of a body that
    // fills its current viewport; the renderer must not add height each pass.
    Object.defineProperty(body, "scrollHeight", {get: () => parseInt(frame.style.height, 10)});
    const initial = frame.style.height;
    for (let count = 0; count < 10; count++) window.dispatchEvent(new window.Event("resize"));
    assert.equal(frame.style.height, initial);
});
