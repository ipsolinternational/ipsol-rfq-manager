/* IPSOL Desk is the home screen: every time someone lands on the desk home (logo,
   "Desktop", back button), the IPSOL Desk opens. "Classic desktop" on the IPSOL Desk
   opens the old one once. */
(function () {
    if (window.ipsolDeskHome) return;
    window.ipsolDeskHome = true;
    const isHome = () => {
        const r = frappe.get_route() || [];
        const first = String(r[0] || "").toLowerCase(), second = String(r[1] || "").toLowerCase();
        if (!first) return true;
        if (first === "desktop" || first === "home") return r.length === 1;
        // a named workspace (Selling, Buying...) stays; only the bare home workspace redirects
        return first === "workspaces" && (!second || second === "home");
    };
    $(document).on("page-change", () => {
        if (!frappe.session || frappe.session.user === "Guest" || !isHome()) return;
        if (sessionStorage.getItem("ipsol_desk_classic")) { sessionStorage.removeItem("ipsol_desk_classic"); return; }
        frappe.set_route("ipsol-desk");
    });
})();
