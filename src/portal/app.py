"""AgriChain stakeholder portal — enterprise-style UI for the five partner companies.

Run (from the repository root, API must be running on port 8000):
    python -m streamlit run src/portal/app.py --server.port 8502
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from src.portal import components as ui
from src.portal import core
from src.portal import pages_common as pc
from src.portal import pages_enterprise as pe
from src.portal.flow_diagram import flow_login

ASSETS = Path(__file__).parent / "assets"

st.set_page_config(page_title="AgriChain", page_icon=str(ASSETS / "icon.svg"), layout="wide")
st.logo(str(ASSETS / "logo.svg"), icon_image=str(ASSETS / "icon.svg"), size="large")
core.init_session()
with st.spinner("Menyiapkan layanan AgriChain…"):
    core.ensure_api()

if "_toast" in st.session_state:
    msg, icon = st.session_state.pop("_toast")
    st.toast(msg, icon=icon)


# ---------------------------------------------------------------------------
# Sign-in (Multi-Company aware)
# ---------------------------------------------------------------------------
def _sign_in_company(company_id: str) -> None:
    core.set_company(company_id)
    st.session_state["pending_enterprise"] = None
    st.session_state["scenario"] = "NORMAL"
    core.clear_cycles()


def _on_flow_select(key: str) -> None:
    if key == "global":
        _sign_in_company("agrichain_global")
        return
    comps = core.companies_for_role(key)
    if len(comps) <= 1:
        _sign_in_company(comps[0].company_id)
    else:
        st.session_state["pending_enterprise"] = key


@st.dialog("Pilih perusahaan mitra", width="medium")
def _company_picker_dialog(ent: str) -> None:
    name, icon, _ = ui.ENTERPRISE_NAMES[ent]
    port = core.ENTERPRISE_PORTS[ent]
    st.markdown(f"{icon} **{name}** · Layanan API Port `:{port}`")
    st.caption("Pilih perusahaan spesifik yang ingin Anda akses. Setiap perusahaan memiliki token, data, dan ruang kerja terisolasi.")
    for comp in core.companies_for_role(ent):
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                with st.container():
                    st.markdown(f"**{comp.display_name}**")
                    st.caption(f":material/location_on: {comp.location} · `{comp.email}`")
                    st.caption(comp.summary)
                if st.button("Masuk", key=f"dlg_login_{comp.company_id}", type="primary", icon=":material/login:"):
                    _sign_in_company(comp.company_id)
                    st.rerun()
    if st.button("Batal", type="tertiary"):
        st.session_state["pending_enterprise"] = None
        st.rerun()


def sign_in_page() -> None:
    _, mid, _ = st.columns([1, 10, 1])
    with mid:
        st.badge("Portal multi-perusahaan · Arsitektur Port 8000–8005", icon=":material/eco:", color="primary")
        st.title("Satu portal, banyak perusahaan mitra")
        st.markdown("Lima jenis enterprise (10 perusahaan mitra + 1 pusat kendali) berjalan pada service port "
                    "independen (`8000–8005`). **Klik peran di diagram atau pilih langsung perusahaan di bawah.**")
        with st.container(horizontal=True, gap="medium"):
            st.markdown(":material/sync_alt: Alokasi multi-supplier & *split order*")
            st.markdown(":material/verified_user: Persetujuan HITL per perusahaan")
            st.markdown(":material/lock: Isolasi data antar-perusahaan kompetitor")
        if not core.api_online():
            st.warning("Layanan belum siap: server API Orchestrator (port 8000) tidak terhubung. Jalankan layanan API "
                       "terlebih dahulu, lalu muat ulang halaman ini.", icon=":material/cloud_off:")
        with st.container(border=True):
            flow_login(on_login=_on_flow_select)

        if st.session_state.get("pending_enterprise"):
            _company_picker_dialog(st.session_state["pending_enterprise"])

        st.subheader("Akses langsung per perusahaan", icon=":material/apartment:")
        st.caption("Pilih tab jenis enterprise untuk masuk langsung ke perusahaan spesifik (contoh: FreshFood Bandung vs FreshFood Surabaya).")
        tabs = st.tabs([
            f"{ui.ENTERPRISE_NAMES[e][0]} (:{core.ENTERPRISE_PORTS[e]})" for e in core.ENTERPRISES
        ])
        for tab, ent in zip(tabs, core.ENTERPRISES):
            with tab:
                cols = st.columns(len(core.companies_for_role(ent)))
                for col, comp in zip(cols, core.companies_for_role(ent)):
                    with col, st.container(border=True):
                        st.markdown(f"{comp.icon} **{comp.display_name}**")
                        st.caption(f"{comp.location} · Port `:{comp.service_port}`")
                        st.caption(comp.summary)
                        st.caption(f"Akun: `{comp.email}`")
                        if st.button(f"Masuk ke {comp.short_name}", key=f"quick_{comp.company_id}",
                                     type="primary", icon=":material/login:", width="stretch"):
                            _sign_in_company(comp.company_id)
                            st.rerun()

        st.caption(":material/info: Akun demo tanpa kata sandi. Hak akses data antar-perusahaan tetap divalidasi di server "
                   "berdasarkan `X-Scoped-Token` (`enterprise_type` + `company_id`).")


# ---------------------------------------------------------------------------
# Navigation per role
# ---------------------------------------------------------------------------
def _p(fn, title: str, icon: str, path: str, **kw) -> st.Page:
    return st.Page(fn, title=title, icon=icon, url_path=path, **kw)


ENTERPRISE_PAGES = {
    "agrofarm": [
        (pe.agrofarm_fields, "Lahan & panen", ":material/grass:", "lahan"),
        (pe.agrofarm_signals, "Masukan mitra", ":material/forum:", "masukan"),
    ],
    "koperasi": [
        (pe.koperasi_pricing, "Harga & penawaran", ":material/sell:", "harga"),
    ],
    "freshfood": [
        (pe.freshfood_quality, "Kontrol mutu", ":material/verified:", "mutu"),
        (pe.freshfood_schedule, "Jadwal produksi", ":material/event_note:", "produksi"),
    ],
    "coldchain": [
        (pe.coldchain_routes, "Rute pengiriman", ":material/route:", "rute"),
        (pe.coldchain_fleet, "Armada & pengiriman", ":material/local_shipping:", "armada"),
        (pe.coldchain_temperature, "Suhu & waktu tempuh", ":material/thermostat:", "suhu"),
    ],
    "supermart": [
        (pe.supermart_demand, "Permintaan & pesanan", ":material/shopping_cart:", "permintaan"),
        (pe.supermart_receiving, "Penerimaan barang", ":material/inventory_2:", "penerimaan"),
    ],
}


def build_pages(role_key: str) -> dict:
    data = _p(pc.data_page, "Data", ":material/database:", "data")
    audit = _p(pc.activity_page, "Aktivitas & audit", ":material/history:", "aktivitas")
    ui.PAGES.update({"data": data, "audit": audit})

    if role_key == "global":
        pending = (st.session_state["cycles"].get(st.session_state["scenario"], {}).get("hitl_status") == "PENDING_APPROVAL")
        home = _p(pc.global_overview, "Ringkasan", ":material/dashboard:", "ringkasan", default=True)
        approvals = _p(pc.approvals, "Persetujuan · 1" if pending else "Persetujuan", ":material/approval:", "persetujuan")
        mitra = _p(pe.partner_workspace, "Operasional mitra", ":material/groups:", "mitra")
        ui.PAGES.update({"home": home, "approvals": approvals, "mitra": mitra})
        return {"": [home, approvals, mitra], "Lainnya": [data, audit]}

    home = _p(lambda: pc.enterprise_overview(role_key), "Ringkasan", ":material/dashboard:", "ringkasan", default=True)
    ui.PAGES["home"] = home
    ops = [_p(fn, title, icon, path) for fn, title, icon, path in ENTERPRISE_PAGES[role_key]]
    ui.PAGES.update({path: page for (_, _, _, path), page in zip(ENTERPRISE_PAGES[role_key], ops)})
    return {"": [home, *ops], "Lainnya": [data, audit]}


def _sign_out() -> None:
    for k in list(st.session_state.keys()):
        del st.session_state[k]


def _set_scenario() -> None:
    st.session_state["scenario"] = st.session_state["_scenario_widget"]


def _switch_company() -> None:
    new_cid = st.session_state["_company_switcher"]
    if new_cid != core.company_id():
        core.set_company(new_cid)
        comp = core.company()
        st.session_state["_toast"] = (f"Beralih ke {comp.display_name} (Port :{comp.service_port}).", ":material/swap_horiz:")


def sidebar() -> None:
    r = core.role()
    ent = core.role_key()
    # Widget state is reset on page switches, so the chosen scenario lives in its own key.
    st.session_state["_scenario_widget"] = st.session_state["scenario"]
    with st.sidebar:
        # Company Switcher for multi-company tiers (Demo / Holding convenience)
        tier_companies = core.companies_for_role(ent)
        if ent != "global" and len(tier_companies) > 1:
            st.session_state["_company_switcher"] = core.company_id()
            st.selectbox(
                "Perusahaan aktif",
                [c.company_id for c in tier_companies],
                format_func=lambda cid: f"{core.COMPANIES[cid].display_name}",
                key="_company_switcher",
                on_change=_switch_company,
                help="Mode demo/holding: ganti perusahaan dalam jenis enterprise yang sama untuk melihat isolasi data & kapasitas masing-masing.",
            )

        # Demo controls are kept apart from the work menu: real stakeholders do not pick scenarios.
        with st.expander("Mode demo", icon=":material/science:", expanded=st.session_state["scenario"] != "NORMAL"):
            st.selectbox("Kondisi simulasi", list(core.SCENARIOS), format_func=lambda k: core.SCENARIOS[k][0],
                         key="_scenario_widget", on_change=_set_scenario,
                         help="Untuk presentasi: pilih gangguan untuk melihat bagaimana agen menyesuaikan rencana.")
            st.caption(core.SCENARIOS[st.session_state["scenario"]][1])
        if st.button("Perbarui data", icon=":material/refresh:", width="stretch"):
            core.clear_cycles()
            core.api_online.clear()
            core.services_health.clear()
            core._cached_call.clear()
            st.rerun()

        svc_health = core.services_health()
        port, svc_ok = svc_health.get(ent, (r["service_port"], core.api_online()))
        if ent == "global":
            up = sum(1 for _, ok in svc_health.values() if ok)
            st.badge(f"Port 8000–8005 · {up}/{len(svc_health)} aktif",
                     color="green" if up == len(svc_health) else ("orange" if up > 0 else "red"),
                     icon=":material/dns:")
        else:
            st.badge(f"API Port :{port} · {'Aktif' if svc_ok else 'Fallback :8000'}",
                     color="green" if svc_ok else "orange",
                     icon=":material/cloud_done:" if svc_ok else ":material/cloud_off:")

        st.space("medium")
        with st.container(border=True):
            st.markdown(f"{r['icon']} **{r['org']}**")
            st.caption(f"{r['title']} · {r['location']}")
            st.caption(f"Tenant: `{r['company_id']}` · Port `:{r['service_port']}`")
            st.button("Keluar", icon=":material/logout:", on_click=_sign_out, width="stretch", type="tertiary")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
if st.session_state["role"] is None:
    st.navigation([st.Page(sign_in_page, title="Masuk", icon=":material/login:", url_path="masuk")],
                  position="hidden").run()
else:
    def _pending() -> bool:
        cyc = st.session_state["cycles"].get(st.session_state["scenario"], {})
        return core.role_key() == "global" and cyc.get("hitl_status") == "PENDING_APPROVAL"

    pending_before = _pending()
    page = st.navigation(build_pages(core.role_key()), position="sidebar", expanded=True)
    sidebar()

    # A fresh placeholder replaces the previous page wholesale, so content from the
    # last page never lingers (greyed out) while slow data for this page loads.
    with st.empty().container():
        with st.container(horizontal=True, vertical_alignment="bottom"):
            st.title(page.title.split(" · 1")[0])
            comp = core.company()
            st.badge(f"{comp.display_name} · :{comp.service_port}", color="blue", icon=":material/apartment:")
            scen = st.session_state["scenario"]
            if scen != "NORMAL":
                st.badge(f"Simulasi: {core.SCENARIOS[scen][0]}", color="orange", icon=":material/science:",
                         help=core.SCENARIOS[scen][1])
        ui.model_tags(page.url_path)
        page.run()
    # Refresh the menu once if this run discovered (or cleared) a pending approval.
    if _pending() != pending_before:
        st.rerun()
