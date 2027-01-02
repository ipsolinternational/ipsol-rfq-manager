/* Open the IPSOL Desk as the home screen: once per browser session, when someone lands
   on the empty desk home. "Classic desktop" on the IPSOL Desk still opens the old one. */
(function () {
    if (window.ipsolDeskHome) return;
    window.ipsolDeskHome = true;
    const KEY = "ipsol_desk_opened";
    const isHome = () => {
        const r = frappe.get_route() || [];
        return !r.length || !r[0] || ["desktop", "Workspaces", "home"].includes(r[0]);
    };
    $(document).on("page-change", () => {
        if (sessionStorage.getItem(KEY) || !isHome() || frappe.session.user === "Guest") return;
        sessionStorage.setItem(KEY, "1");
        frappe.set_route("ipsol-desk");
    });
})();
