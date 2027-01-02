/* IPSOL Desk is the home screen: every time someone lands on the desk home (logo,
   "Desktop", back button), the IPSOL Desk opens. "Classic desktop" on the IPSOL Desk
   opens the old one once. */
(function () {
    if (window.ipsolDeskHome) return;
    window.ipsolDeskHome = true;
    const isHome = () => {
        const r = frappe.get_route() || [];
        return !r.length || !r[0] || ["desktop", "workspaces", "home"].includes(String(r[0]).toLowerCase());
    };
    $(document).on("page-change", () => {
        if (!frappe.session || frappe.session.user === "Guest" || !isHome()) return;
        if (sessionStorage.getItem("ipsol_desk_classic")) { sessionStorage.removeItem("ipsol_desk_classic"); return; }
        frappe.set_route("ipsol-desk");
    });
})();
