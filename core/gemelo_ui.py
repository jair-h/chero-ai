"""Gemelo Digital — INTERFAZ Streamlit (4 tabs).

La UI NO calcula: toda la matemática vive en core.gemelo (capa separada). Aquí
solo se recogen datos, se llama al motor, se grafica y la IA (inyectada) explica.

Para evitar imports circulares con el monolito app.py, las dependencias
externas (cliente Supabase, función generar_texto, logger) se INYECTAN por
parámetro en render(). Si falta alguna, la feature degrada con elegancia.
"""
from __future__ import annotations

import json
from datetime import datetime

import streamlit as st

from core import gemelo as G
from core import gemelo_card as GC
from core import gemelo_personas as GP
from integrations import stores as _stores

_SECTORES_LBL = {
    "retail_moda": "Retail / Moda",
    "food_beverage": "Comida y bebida",
    "servicios": "Servicios",
    "ecommerce_general": "E-commerce general",
    "otro": "Otro (escríbelo)",
}


def _meses_recientes(n=3):
    """Etiquetas de los últimos n meses COMPLETOS (calendario real), p. ej.
    si hoy es octubre 2026 → ['Jul 2026', 'Ago 2026', 'Sep 2026']."""
    _mes_es = ["Ene", "Feb", "Mar", "Abr", "May", "Jun",
               "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    hoy = datetime.now()
    y, m = hoy.year, hoy.month
    out = []
    for k in range(n):
        mm, yy = m - 1 - k, y
        while mm <= 0:
            mm += 12
            yy -= 1
        out.append(f"{_mes_es[mm - 1]} {yy}")
    out.reverse()
    return out


def _nth_weekday(year, month, weekday, n):
    """Fecha del n-ésimo `weekday` (0=lun .. 6=dom) del mes."""
    from datetime import date
    d = date(year, month, 1)
    offset = (weekday - d.weekday()) % 7
    return date(year, month, 1 + offset + (n - 1) * 7)


def _eventos_comerciales(year):
    """Calendario de campañas comerciales (LatAm/Perú) para un año."""
    from datetime import date
    return [
        ("San Valentín 💘", date(year, 2, 14)),
        ("Día de la Madre 💐", _nth_weekday(year, 5, 6, 2)),   # 2.º domingo de mayo
        ("Día del Padre 👔", _nth_weekday(year, 6, 6, 3)),     # 3.º domingo de junio
        ("Fiestas Patrias 🇵🇪", date(year, 7, 28)),
        ("Cyber Wow 💻", date(year, 11, 3)),                   # aprox. (varía cada año)
        ("Black Friday 🛍️", _nth_weekday(year, 11, 4, 4)),    # 4.º viernes de noviembre
        ("Navidad 🎄", date(year, 12, 18)),                    # pico de compras pre-navidad
    ]


def _proxima_campana(dias_max=75):
    """La próxima campaña comercial dentro de `dias_max` días (o None)."""
    from datetime import date
    hoy = date.today()
    cands = _eventos_comerciales(hoy.year) + _eventos_comerciales(hoy.year + 1)
    for nombre, f in sorted(cands, key=lambda x: x[1]):
        dias = (f - hoy).days
        if 0 <= dias <= dias_max:
            return nombre, f, dias
    return None


def _noop(*_a, **_k):
    return None


def _num(x, d=0.0):
    """Convierte a float de forma segura (None/str/'' -> d). Evita que un valor
    raro en un resultado reviente el formateo (:.0f) de la pantalla."""
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def render(*, supabase=None, generar_texto=None, user_email="", marca="",
           sector_nicho="", moneda="S/", lang="es", log=None, historial_activo=True,
           store_config_fn=None, ref_link="", cobrar_fn=None):
    """Dibuja el Gemelo Digital. Dependencias inyectadas (ver docstring)."""
    log = log or _noop
    _en = (lang == "en")
    # Link de referido del usuario (para unirlo a la tarjeta compartible)
    st.session_state["_gemelo_ref_link"] = ref_link or ""
    # Cobro de créditos para la explicación IA (a pedido). El número es gratis.
    st.session_state["_gemelo_cobrar_fn"] = cobrar_fn

    def T(es, en):
        return en if _en else es

    st.markdown(
        f"""<h3 style="border-left:6px solid #7C3AED;padding-left:10px;">
        🔮 {T('Gemelo Digital — simula tus ventas', 'Digital Twin — simulate your sales')}</h3>""",
        unsafe_allow_html=True,
    )
    st.caption(T("El número lo calcula un motor matemático (Monte Carlo); la IA solo te lo explica.",
                 "A math engine (Monte Carlo) computes the number; the AI just explains it."))

    if not (user_email or "").strip():
        st.warning(T("Ingresa tu email en el panel izquierdo para usar el Gemelo.",
                     "Enter your email in the left panel to use the Twin."))
        return

    # Por defecto: modo SIMPLE (una pantalla, en meses, para cualquiera).
    # El modo avanzado (4 pestañas, más tipos de decisión) queda a un toggle.
    _avanzado = st.toggle(
        T("⚙️ Modo avanzado (más decisiones, historial, equipo)",
          "⚙️ Advanced mode (more decisions, history, team)"),
        value=st.session_state.get("gemelo_avanzado", False), key="gemelo_avanzado")
    if not _avanzado:
        _render_simple(supabase, generar_texto, user_email, marca, sector_nicho, moneda, T, log,
                       store_config_fn=store_config_fn)
        return

    tabs = st.tabs([T("📥 Mis datos", "📥 My data"), T("🎛 Simular", "🎛 Simulate"),
                    T("📊 Resultado", "📊 Result"), T("📈 Historial", "📈 History")])

    # ── TAB 1 — MIS DATOS ───────────────────────────────────────────────────
    with tabs[0]:
        _tab_datos(supabase, user_email, moneda, T, log)

    # ── TAB 2 — SIMULAR ─────────────────────────────────────────────────────
    with tabs[1]:
        _tab_simular(supabase, generar_texto, user_email, marca, sector_nicho, moneda, T, log)

    # ── TAB 3 — RESULTADO ───────────────────────────────────────────────────
    with tabs[2]:
        _tab_resultado(marca, moneda, T, generar_texto)

    # ── TAB 4 — HISTORIAL (completo: Pro+) ──────────────────────────────────
    with tabs[3]:
        if historial_activo:
            _tab_historial(supabase, user_email, moneda, T, log)
        else:
            st.info("🔒 " + T("El historial y la precisión acumulada del Gemelo están en el plan Pro. "
                              "Con tu plan actual puedes simular todas las veces que quieras; "
                              "guardar el historial para medir la precisión semana a semana es Pro.",
                              "The Twin's history and cumulative accuracy are in the Pro plan. "
                              "On your current plan you can simulate as much as you want; "
                              "saving the history to track weekly accuracy is Pro."))
            st.caption("👉 tentakul.com/planes")


# ══════════════════════════════════════════════════════════════════════════
# MODO SIMPLE — una sola pantalla, en MESES, apta para negocios sin datos
# ══════════════════════════════════════════════════════════════════════════
_PREGUNTAS_SIMPLE = {
    "presupuesto": ("💰 ¿Cuánto venderé el próximo mes?",
                    "💰 How much will I sell next month?"),
    "campana":     ("🔥 ¿Cuánto venderé en una campaña? (Cyber, Black, Navidad)",
                    "🔥 How much will I sell on a campaign? (Cyber, Black, Xmas)"),
    "precio":      ("🏷 ¿Me conviene subir el precio?",
                    "🏷 Should I raise my price?"),
    "meta":        ("🎯 ¿Cuánto invertir para ganar lo que quiero?",
                    "🎯 How much to invest to hit my goal?"),
    "producto":    ("🧪 ¿Mi producto o servicio nuevo tendrá acogida?",
                    "🧪 Will my new product or service catch on?"),
    "comparar":    ("⚖️ ¿Qué me conviene más? (comparar opciones)",
                    "⚖️ What's best for me? (compare options)"),
    "zona":        ("📍 ¿Cómo me irá en una zona o distrito nuevo?",
                    "📍 How would I do in a new area or district?"),
}


def _render_simple(supabase, generar_texto, user_email, marca, sector_nicho, moneda, T, log,
                   store_config_fn=None):
    """El Gemelo en UNA pantalla: 3 preguntas, calcula y muestra el resultado
    ahí mismo. En MESES (no semanas) y con camino para negocios sin datos."""
    import pandas as pd

    st.caption(T("Responde 3 cosas y te doy un rango realista de ventas (no un número inventado).",
                 "Answer 3 things and I'll give you a realistic sales range (not a made-up number)."))

    # Confianza: precisión acumulada del Gemelo (predicho vs. real)
    try:
        _panel_precision(supabase, user_email, moneda, T, log)
    except Exception:
        log("panel_precision")

    # 🔔 Retención: cuenta regresiva a la próxima campaña comercial (razón para volver)
    _camp = _proxima_campana()
    if _camp:
        _nom, _fecha, _dias = _camp
        _cuando = (T(f"en {_dias} días", f"in {_dias} days") if _dias > 1
                   else (T("¡mañana!", "tomorrow!") if _dias == 1 else T("¡hoy!", "today!")))
        st.info(f"🔥 **{_nom}** {_cuando} ({_fecha.strftime('%d/%m')}). " +
                T("¿Ya sabes cuánto venderás? Prepárate con tu Gemelo antes de que llegue.",
                  "Know how much you'll sell? Get ready with your Twin before it arrives."))
        if st.button("🔥 " + T("Preparar esta campaña", "Prepare this campaign"),
                     key="gs_nudge_camp", use_container_width=True):
            st.session_state["gs_pregunta"] = "campana"
            st.rerun()

    # ── 1. ¿Qué quieres saber? ───────────────────────────────────────────────
    st.markdown("##### 1. " + T("¿Qué quieres saber?", "What do you want to know?"))
    _pregunta = st.radio("pregunta", list(_PREGUNTAS_SIMPLE),
                         format_func=lambda k: _PREGUNTAS_SIMPLE[k][1 if _en_lang() else 0],
                         key="gs_pregunta", label_visibility="collapsed")

    # Al cambiar de pregunta, el resultado viejo ya no aplica → se limpia.
    if st.session_state.get("gs_last_pregunta") != _pregunta:
        st.session_state["gs_last_pregunta"] = _pregunta
        st.session_state.pop("gemelo_resultado", None)
        st.session_state.pop("gemelo_personas", None)

    # Zona/distrito y producto nuevo: flujos propios (estimado por supuestos,
    # no necesitan historial mensual).
    if _pregunta == "zona":
        _render_simple_zona(supabase, generar_texto, user_email, marca, moneda, T, log)
        return
    if _pregunta == "producto":
        _render_simple_producto(supabase, generar_texto, user_email, marca, moneda, T, log)
        return
    if _pregunta == "comparar":
        _render_simple_comparar(supabase, moneda, T, log)
        return

    # ── 2. ¿Ya vendes o recién empiezas? ─────────────────────────────────────
    st.markdown("##### 2. " + T("¿Ya vendes o recién empiezas?", "Do you already sell or just starting?"))
    _situacion = st.radio(
        "situacion", ["tengo", "nuevo"],
        format_func=lambda k: {"tengo": T("Ya tengo ventas", "I already have sales"),
                               "nuevo": T("Recién empiezo (no tengo datos)", "Just starting (no data)")}[k],
        horizontal=True, key="gs_situacion", label_visibility="collapsed")

    _sector_sel = st.selectbox(T("Tu rubro:", "Your sector:"), list(_SECTORES_LBL.keys()),
                               format_func=lambda k: _SECTORES_LBL[k], key="gs_sector")
    if _sector_sel == "otro":
        _otro = st.text_input(T("¿Cuál es tu rubro?", "What's your sector?"),
                              placeholder=T("Ej: mascotas, ferretería, cosmética...", "Ex: pets, hardware, cosmetics..."),
                              key="gs_sector_otro")
        st.caption("ℹ️ " + T("Para tu rubro usaré referencias generales de e-commerce (funciona igual). "
                             "El Gemelo se afina con TUS datos reales, no con el rubro.",
                             "I'll use general e-commerce benchmarks for your sector (works the same). "
                             "The Twin sharpens with YOUR real data, not the sector."))
        _sector = G.SECTOR_DEFAULT
    else:
        _sector = _sector_sel

    semanas = []  # son MESES (el motor es agnóstico al periodo)
    _df = None
    if _situacion == "tengo":
        st.caption("📅 " + T("Pon tus últimos 2 a 4 MESES. Solo 2 datos por mes: lo que invertiste en ads y lo que vendiste.",
                             "Enter your last 2-4 MONTHS: ad spend and sales per month."))
        _key = "gs_meses_df"
        if _key not in st.session_state:
            _saved = _cargar_datos(supabase, user_email, log)
            if _saved:
                st.session_state[_key] = pd.DataFrame([
                    {"Mes": (r.get("Semana") or f"Mes {i + 1}"),
                     "Inversión en ads": (float(r.get("Gasto Meta", 0) or 0) + float(r.get("Gasto Google", 0) or 0)
                                          + float(r.get("Gasto TikTok", 0) or 0)),
                     "Ventas": float(r.get("Ventas", 0) or 0)} for i, r in enumerate(_saved)])
            else:
                st.session_state[_key] = pd.DataFrame(
                    [{"Mes": _m, "Inversión en ads": 0.0, "Ventas": 0.0}
                     for _m in _meses_recientes(3)])
        _df = st.data_editor(st.session_state[_key], num_rows="dynamic",
                             use_container_width=True, key="gs_editor")
        st.caption("➕ " + T("¿Quieres agregar más meses? Escribe en la fila vacía del final de la tabla "
                             "(se agregan solas). Mientras más meses, más preciso.",
                             "Want more months? Type in the empty row at the bottom of the table "
                             "(rows add themselves). More months = more precise."))
        # 📥 Subir Excel/CSV de ventas (una empresa con su historial lo carga de un jalón)
        with st.expander("📥 " + T("¿Tienes tu Excel? Súbelo (Excel o CSV)", "Have your Excel? Upload it (Excel or CSV)")):
            st.caption(T("Debe tener una columna de VENTAS por mes (y opcional: Mes e Inversión en ads). "
                         "Reconozco los nombres aunque estén distintos.",
                         "It needs a SALES-per-month column (optional: Month and Ad spend). "
                         "I recognize the column names even if they differ."))
            _arch = st.file_uploader(T("Sube tu archivo", "Upload your file"), type=["csv", "xlsx", "xls"],
                                     key="gs_upload_ventas", label_visibility="collapsed")
            if _arch is not None and st.button("📥 " + T("Cargar del archivo", "Load from file"), key="gs_upload_btn"):
                try:
                    if _arch.name.lower().endswith(".csv"):
                        _raw = pd.read_csv(_arch)
                    else:
                        _raw = pd.read_excel(_arch)   # requiere openpyxl
                    _norm, _uerr = G.normalizar_df_ventas(_raw)
                    if _uerr:
                        st.warning(_uerr)
                    else:
                        st.session_state[_key] = _norm
                        st.session_state.pop("gs_editor", None)
                        st.success("✅ " + T(f"Cargué {len(_norm)} meses de tu archivo. Revísalos arriba.",
                                             f"Loaded {len(_norm)} months from your file. Review them above."))
                        st.rerun()
                except ImportError:
                    st.error(T("Para leer Excel falta la librería openpyxl (ya está en requirements — redeploy). "
                               "Mientras, sube el archivo como CSV.",
                               "Reading Excel needs openpyxl (already in requirements — redeploy). Meanwhile, upload as CSV."))
                except Exception as _ue:
                    st.error(T("No pude leer el archivo: ", "Couldn't read the file: ") + f"{_ue}")
        if st.session_state.pop("gs_autofill_ok", False):
            st.success("✅ " + T("Ventas traídas de tu tienda. Revisa los meses y agrega tu inversión en ads.",
                                 "Sales pulled from your store. Review the months and add your ad spend."))
        # Autollenar las VENTAS desde la tienda conectada (hoy: WooCommerce)
        if store_config_fn:
            st.caption("💡 " + T("Puedo traer tus VENTAS reales desde tu tienda. La inversión en ads la pones tú "
                                 "(pronto también será automática).",
                                 "I can pull your real SALES from your store. Ad spend you enter yourself "
                                 "(soon automatic too)."))
            if st.button("📥 " + T("Traer mis ventas de mi tienda", "Pull my sales from my store"),
                         key="gs_autofill", use_container_width=True):
                _cfg = None
                try:
                    _cfg = store_config_fn(user_email)
                except Exception:
                    log("gs_store_cfg")
                _plat = (_cfg or {}).get("plataforma", "")
                if not _cfg:
                    st.warning(T("No encuentro tu tienda conectada. Conéctala en 📋 Gestión → Integraciones.",
                                 "No connected store found. Connect it in Management → Integrations."))
                elif _plat not in ("WooCommerce", "Shopify"):
                    st.info(T(f"Por ahora el autollenado funciona con WooCommerce y Shopify (tu tienda es {_plat or '—'}).",
                              f"Auto-fill currently supports WooCommerce and Shopify (your store is {_plat or '—'})."))
                else:
                    with st.spinner(T(f"Leyendo tus ventas de {_plat}...", f"Reading your {_plat} sales...")):
                        if _plat == "Shopify":
                            # El Access Token de Shopify se guarda en consumer_key.
                            _filas, _err = _stores.fetch_shopify_sales_by_month(
                                _cfg.get("url", ""), _cfg.get("consumer_key", ""), meses=6)
                        else:
                            _filas, _err = _stores.fetch_woocommerce_sales_by_month(
                                _cfg.get("url", ""), _cfg.get("consumer_key", ""),
                                _cfg.get("consumer_secret", ""), meses=6)
                    if _err:
                        st.error(T("No pude traer las ventas: ", "Couldn't fetch sales: ") + _err)
                    elif not any(f["ventas"] > 0 for f in (_filas or [])):
                        st.warning(T("Tu tienda respondió, pero no veo ventas en los últimos meses. Llénalas a mano.",
                                     "Store responded but no sales in recent months. Fill them manually."))
                    else:
                        st.session_state[_key] = pd.DataFrame(
                            [{"Mes": f["mes"], "Inversión en ads": 0.0, "Ventas": f["ventas"]} for f in _filas])
                        st.session_state.pop("gs_editor", None)  # re-inicializa el editor con lo traído
                        st.session_state["gs_autofill_ok"] = True
                        st.rerun()
        _c1, _c2 = st.columns(2)
        _precio_def = _c1.number_input(
            T(f"Precio promedio de lo que vendes ({moneda})", f"Avg selling price ({moneda})"),
            min_value=0.0, value=0.0, step=1.0, key="gs_precio",
            help=T("Déjalo en 1 si registras el MONTO total de ventas (no unidades).",
                   "Leave at 1 if you track total REVENUE, not units."))
        _costo_def = _c2.number_input(T(f"Costo por unidad ({moneda})", f"Cost per unit ({moneda})"),
                                      min_value=0.0, value=0.0, step=1.0, key="gs_costo")
        for _, row in _df.iterrows():
            g = float(row.get("Inversión en ads", 0) or 0)
            semanas.append({"gasto": {c: g / 3.0 for c in G.CANALES},
                            "ventas": float(row.get("Ventas", 0) or 0),
                            "precio": _precio_def, "costo": _costo_def})
    else:
        st.info("🔎 " + T("Como recién empiezas, te daré un estimado del sector (rango amplio y honesto). "
                          "En cuanto tengas 2-3 meses de ventas reales, el Gemelo se vuelve mucho más preciso.",
                          "Since you're just starting, I'll give a sector estimate (wide, honest range). "
                          "With 2-3 months of real sales it gets far more precise."))
        _c1, _c2 = st.columns(2)
        _precio_def = _c1.number_input(T(f"Precio de lo que vendes ({moneda})", f"Price ({moneda})"),
                                       min_value=0.0, value=30.0, step=1.0, key="gs_precio_nuevo")
        _costo_def = _c2.number_input(T(f"Costo por unidad ({moneda})", f"Cost per unit ({moneda})"),
                                      min_value=0.0, value=12.0, step=1.0, key="gs_costo_nuevo")

    hay_datos = G.datos_suficientes(semanas, minimo=2)
    _vv = [s["ventas"] for s in semanas if s["ventas"] > 0]
    _ventas_base = round(min(_vv) * 0.5, 0) if (hay_datos and _vv) else 0.0
    _gasto_hist = max((sum(s["gasto"].values()) for s in semanas), default=0.0) if semanas else 0.0

    # ── 3. El dato de la pregunta elegida ────────────────────────────────────
    st.markdown("##### 3. " + T("Un último dato", "One last thing"))
    _intensidad, _precio_nuevo, _precio_act = 1.0, 0.0, 0.0
    _meta_obj, _meta_tipo = 0.0, "utilidad"
    if _pregunta == "meta":
        _meta_tipo = st.radio(
            T("¿Tu meta es de…?", "Your goal is in…?"), ["utilidad", "ingresos"],
            format_func=lambda k: {"utilidad": T("Ganancia (lo que te queda)", "Profit (what you keep)"),
                                   "ingresos": T("Ventas en dinero (facturación)", "Revenue (sales in money)")}[k],
            horizontal=True, key="gs_meta_tipo", label_visibility="collapsed")
        _meta_obj = st.number_input(
            T(f"¿Cuánto quieres {'ganar' if _meta_tipo == 'utilidad' else 'facturar'} este mes? ({moneda})",
              f"How much do you want to {'earn' if _meta_tipo == 'utilidad' else 'bill'} this month? ({moneda})"),
            min_value=0.0, value=3000.0, step=100.0, key="gs_meta_obj")
        _inv = float(_gasto_hist or 300)
    elif _pregunta in ("presupuesto", "campana"):
        _lbl = (T(f"¿Cuánto piensas invertir en ads el próximo mes? ({moneda})", f"Ad budget next month ({moneda})")
                if _pregunta == "presupuesto"
                else T(f"Presupuesto TOTAL de la campaña ({moneda})", f"TOTAL campaign budget ({moneda})"))
        _default_inv = float(round(_gasto_hist)) or (1000.0 if _pregunta == "campana" else 300.0)
        _inv = st.number_input(_lbl, min_value=0.0, value=_default_inv, step=50.0, key="gs_inv")
        if _pregunta == "campana":
            _intensidad = st.slider(T("¿Qué tan fuerte esperas la campaña?", "How strong do you expect it?"),
                                    0.5, 1.5, 1.0, step=0.1, key="gs_int",
                                    help=T("1.0 = campaña típica · 1.3 = más fuerte", "1.0 = typical · 1.3 = stronger"))
    else:  # precio
        _c1, _c2 = st.columns(2)
        _precio_act = _c1.number_input(T(f"Precio actual ({moneda})", f"Current price ({moneda})"),
                                       min_value=0.0, value=float(_precio_def or 20.0), step=1.0, key="gs_pact")
        _precio_nuevo = _c2.number_input(T(f"Precio nuevo ({moneda})", f"New price ({moneda})"),
                                         min_value=0.0, value=float((_precio_def or 20.0) * 1.1), step=1.0, key="gs_pnew")
        _inv = float(_gasto_hist or 300)

    if st.button("🔮 " + T("Calcular", "Calculate"), key="gs_calcular",
                 use_container_width=True, type="primary"):
        _precio = _precio_nuevo if _pregunta == "precio" else (_precio_def or 1.0)

        def _params():
            if hay_datos:
                p = G.calibrar(semanas, _sector, ventas_base=_ventas_base)
                if not p.get("precio_ref"):
                    p["precio_ref"] = _precio
                return p
            _g = _inv or 300
            return G.params_benchmark(_sector, _precio_def or 20,
                                      {c: _g / 3.0 for c in G.CANALES}, ventas_base=0.0)

        res = None
        if _pregunta == "meta":
            res, _merr = G.meta_inversa(_params(), _meta_obj, tipo=_meta_tipo,
                                        precio=_precio, costo=_costo_def)
            if _merr:
                st.warning(_merr)
        elif _pregunta == "presupuesto":
            res = G.sim_presupuesto(_params(), _inv, _precio, costo=_costo_def)
        elif _pregunta == "campana":
            res = G.sim_campana(_params(), _inv, _precio, costo=_costo_def, intensidad=_intensidad)
        else:
            _plan = {c: _inv / 3.0 for c in G.CANALES}
            res = G.sim_precio(_params(), _precio_act, _precio_nuevo, _plan, costo=_costo_def)

        if res:
            # Datos en MESES → la proyección interna (semanal) no aplica: la ocultamos.
            res.pop("proyeccion", None)
            res.update({"fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "semana": datetime.now().strftime("%b %Y"), "moneda": moneda,
                        "sector": _sector, "precio": _precio, "costo": _costo_def, "periodo": "mes"})
            res["explicacion"] = ""   # la explicación IA ahora es a pedido (cuesta 1 crédito)
            st.session_state["gemelo_resultado"] = res
            st.session_state.pop("gemelo_personas", None)
            # Guarda los meses (convertidos al formato del motor) para no perderlos.
            if _situacion == "tengo" and _df is not None and semanas:
                try:
                    _dfsave = pd.DataFrame([
                        {"Semana": str(r.get("Mes", f"Mes {i + 1}")),
                         "Gasto Meta": float(r.get("Inversión en ads", 0) or 0) / 3.0,
                         "Gasto Google": float(r.get("Inversión en ads", 0) or 0) / 3.0,
                         "Gasto TikTok": float(r.get("Inversión en ads", 0) or 0) / 3.0,
                         "Ventas": float(r.get("Ventas", 0) or 0),
                         "Precio": _precio_def, "Costo": _costo_def, "Campaña": False}
                        for i, r in _df.iterrows()])
                    _guardar_datos(supabase, user_email, _dfsave, log)
                except Exception:
                    log("gs_guardar_datos")
            _guardar_simulacion(supabase, user_email, res, log)

    # ── Resultado AQUÍ MISMO (misma pantalla, sin saltar pestañas) ───────────
    if st.session_state.get("gemelo_resultado"):
        st.divider()
        try:
            _tab_resultado(marca, moneda, T, generar_texto)
        except Exception as _e:
            log("gemelo_render")
            st.error(T("No pude mostrar el resultado. Comparte este detalle con tu equipo: ",
                       "Couldn't show the result. Share this detail: ") + f"`{type(_e).__name__}: {_e}`")


_ESTRATEGIA_EN = {
    "Mantener igual": "Keep as is",
    "Invertir más en ads (+50%)": "Invest more in ads (+50%)",
    "Bajar el precio 10%": "Lower price 10%",
    "Subir el precio 10%": "Raise price 10%",
}


def _render_simple_comparar(supabase, moneda, T, log):
    """Compara 4 estrategias lado a lado (mantener / más ads / bajar precio /
    subir precio) con los mismos números y marca la de mayor utilidad.
    Estimado direccional por benchmark del sector (honesto)."""
    import pandas as pd
    st.markdown("##### 2. " + T("Compara tus opciones", "Compare your options"))
    st.info("⚖️ " + T("Te comparo lado a lado 4 caminos con los mismos números y te digo cuál deja "
                      "MÁS UTILIDAD (no solo más ventas). Es un estimado direccional del sector; "
                      "confírmalo con tus datos reales.",
                      "I compare 4 paths side by side and tell you which leaves MORE PROFIT (not just "
                      "more sales). Directional sector estimate; confirm with your real data."))
    _sector_sel = st.selectbox(T("Tu rubro:", "Your sector:"), list(_SECTORES_LBL.keys()),
                               format_func=lambda k: _SECTORES_LBL[k], key="gsc_sector")
    _sector = _sector_sel if _sector_sel in G.BENCHMARKS_SECTOR else "ecommerce_general"
    _c1, _c2 = st.columns(2)
    _precio = _c1.number_input(T(f"Precio ({moneda})", f"Price ({moneda})"),
                               min_value=0.0, value=50.0, step=1.0, key="gsc_precio")
    _costo = _c2.number_input(T(f"Costo por unidad ({moneda})", f"Cost per unit ({moneda})"),
                              min_value=0.0, value=20.0, step=1.0, key="gsc_costo")
    _pres = st.number_input(T(f"Inversión en ads al mes ({moneda})", f"Monthly ad budget ({moneda})"),
                            min_value=0.0, value=400.0, step=50.0, key="gsc_pres")
    if st.button("⚖️ " + T("Comparar", "Compare"), key="gsc_btn", use_container_width=True, type="primary"):
        if _precio <= 0:
            st.error(T("Pon un precio mayor que 0.", "Enter a price greater than 0."))
        else:
            _params = G.params_benchmark(_sector, _precio, {c: _pres / 3.0 for c in G.CANALES})
            st.session_state["gemelo_comparar"] = G.comparar_estrategias(
                _params, _precio, costo=_costo, presupuesto=_pres)

    _cmp = st.session_state.get("gemelo_comparar")
    if _cmp and _cmp.get("escenarios"):
        st.divider()
        _mejor = _cmp["mejor"] if _en_lang() is False else _ESTRATEGIA_EN.get(_cmp["mejor"], _cmp["mejor"])
        st.success("🏆 " + T(f"Lo que más te conviene: **{_mejor}**", f"Best option: **{_mejor}**"))
        _rows = []
        for e in _cmp["escenarios"]:
            _nom = e["nombre"] if not _en_lang() else _ESTRATEGIA_EN.get(e["nombre"], e["nombre"])
            _rows.append({
                T("Estrategia", "Strategy"): f"{e['icono']} {_nom}",
                T("Precio", "Price"): f"{moneda}{e['precio']:,.0f}",
                T("Inversión", "Budget"): f"{moneda}{e['gasto']:,.0f}",
                T("Ventas", "Sales"): f"{e['ventas_p50']:.0f}",
                T("Utilidad", "Profit"): f"{moneda}{e['utilidad_p50']:,.0f}",
            })
        st.dataframe(pd.DataFrame(_rows), use_container_width=True, hide_index=True)
        st.caption("🟡 " + T("Estimado direccional del sector (sin tus datos). Confírmalo con tus ventas reales. "
                            "La utilidad manda: vender más no siempre es ganar más.",
                            "Directional sector estimate. Confirm with your real sales. Profit is what matters: "
                            "selling more isn't always earning more."))


def _render_simple_producto(supabase, generar_texto, user_email, marca, moneda, T, log):
    """¿Tendrá acogida mi producto/servicio nuevo? Estimado por supuestos: dado
    lo que ESPERAS vender, dice si deja ganancia y con qué rango. Honesto: no
    adivina si gustará; te dice si los números cierran con tu estimado."""
    st.markdown("##### 2. " + T("Datos del producto nuevo", "New product details"))
    st.info("🧪 " + T("Estima si tu producto/servicio nuevo DEJA GANANCIA según lo que esperas vender. "
                      "Es un 'qué pasaría si' por supuestos (rango amplio y honesto): no adivina si va a "
                      "gustar, te dice si los números cierran. Mientras más realista tu estimado, mejor.",
                      "Estimates if your new product/service is PROFITABLE based on what you expect to sell. "
                      "An assumption-based 'what-if' (wide, honest range): it doesn't guess if people will "
                      "like it, it tells you whether the numbers add up."))
    _nombre = st.text_input(T("¿Qué producto o servicio?", "Which product or service?"), key="gsp_nombre")
    _c1, _c2 = st.columns(2)
    _precio = _c1.number_input(T(f"Precio de venta ({moneda})", f"Selling price ({moneda})"),
                               min_value=0.0, value=50.0, step=1.0, key="gsp_precio")
    _costo = _c2.number_input(T(f"Costo por unidad ({moneda})", f"Cost per unit ({moneda})"),
                              min_value=0.0, value=20.0, step=1.0, key="gsp_costo")
    _demanda = st.number_input(
        T("¿Cuántas unidades esperas vender al mes? (tu mejor estimado)",
          "How many units do you expect to sell per month? (best estimate)"),
        min_value=0.0, value=100.0, step=10.0, key="gsp_dem",
        help=T("No tiene que ser exacto. El Gemelo lo convierte en un rango honesto.",
               "Doesn't need to be exact. The Twin turns it into an honest range."))
    _inv = st.number_input(T(f"Inversión en marketing para lanzarlo ({moneda}/mes)",
                             f"Marketing budget to launch it ({moneda}/mo)"),
                           min_value=0.0, value=500.0, step=100.0, key="gsp_inv")

    if st.button("🔮 " + T("Calcular", "Calculate"), key="gsp_calcular",
                 use_container_width=True, type="primary"):
        if _precio <= 0:
            st.error(T("Pon un precio mayor que 0.", "Enter a price greater than 0."))
        elif _costo > _precio:
            st.error(T("El costo no puede ser mayor que el precio.", "Cost can't be higher than price."))
        else:
            res = G.sim_producto_nuevo(_precio, _costo, _inv, _demanda)
            res.pop("proyeccion", None)
            res.update({"fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "semana": datetime.now().strftime("%b %Y"), "moneda": moneda,
                        "producto_nombre": _nombre, "precio": _precio, "costo": _costo, "periodo": "mes"})
            res["explicacion"] = ""   # la explicación IA es a pedido (cuesta 1 crédito)
            st.session_state["gemelo_resultado"] = res
            st.session_state.pop("gemelo_personas", None)
            _guardar_simulacion(supabase, user_email, res, log)

    if st.session_state.get("gemelo_resultado"):
        st.divider()
        try:
            _tab_resultado(marca, moneda, T, generar_texto)
        except Exception as _e:
            log("gemelo_render")
            st.error(T("No pude mostrar el resultado. Comparte este detalle con tu equipo: ",
                       "Couldn't show the result. Share this detail: ") + f"`{type(_e).__name__}: {_e}`")


def _render_simple_zona(supabase, generar_texto, user_email, marca, moneda, T, log):
    """Pregunta de zona/distrito en modo simple. Estimado por supuestos
    (mercado × penetración); honesto: no usa datos reales de la calle."""
    st.markdown("##### 2. " + T("Datos de la zona", "Area details"))
    st.info("📍 " + T("Es un estimado por supuestos: tamaño del mercado × % que esperas captar. "
                      "Hoy NO usa datos reales de tráfico de la calle (eso sería un módulo aparte). "
                      "Igual te sirve para decidir si una zona conviene y comparar entre varias.",
                      "An assumption-based estimate: market size × % you expect to capture. "
                      "It does NOT use real street-traffic data yet. Still useful to judge and compare areas."))
    _distrito = st.text_input(T("¿Qué zona o distrito?", "Which area/district?"), key="gsz_distrito")
    _c1, _c2 = st.columns(2)
    _precio = _c1.number_input(T(f"Precio de lo que vendes ({moneda})", f"Price ({moneda})"),
                               min_value=0.0, value=25.0, step=1.0, key="gsz_precio")
    _costo = _c2.number_input(T(f"Costo por unidad ({moneda})", f"Cost per unit ({moneda})"),
                              min_value=0.0, value=10.0, step=1.0, key="gsz_costo")
    _clientes = st.number_input(
        T("¿Cuántos clientes potenciales hay en la zona? (estimado)", "Potential customers in the area? (estimate)"),
        min_value=0.0, value=8000.0, step=500.0, key="gsz_cli",
        help=T("Si no sabes el número exacto, pon un estimado del tamaño del mercado de esa zona.",
               "If you don't know the exact number, estimate the market size of that area."))
    _pen = st.slider(
        T("De cada 100 clientes posibles, ¿cuántos crees que te comprarán? (%)",
          "Of every 100 possible customers, how many do you think will buy? (%)"),
        0.0, 20.0, 3.0, step=0.5, key="gsz_pen",
        help=T("Es tu % de captación. Ejemplo: 3 = de cada 100 personas de la zona, 3 te compran. "
               "Para un negocio nuevo lo normal es entre 1% y 5%.",
               "Your capture rate. Example: 3 = of every 100 people, 3 buy from you. New business: usually 1%-5%."))
    _inv = st.number_input(T(f"Inversión mensual para operar ahí ({moneda})", f"Monthly investment to operate there ({moneda})"),
                           min_value=0.0, value=1500.0, step=100.0, key="gsz_inv")

    if st.button("🔮 " + T("Calcular", "Calculate"), key="gsz_calcular",
                 use_container_width=True, type="primary"):
        if _precio <= 0:
            st.error(T("Pon un precio mayor que 0.", "Enter a price greater than 0."))
        else:
            res = G.sim_zona(_precio, _costo, _inv, _clientes, _pen)
            res.pop("proyeccion", None)
            res.update({"fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "semana": datetime.now().strftime("%b %Y"), "moneda": moneda,
                        "distrito": _distrito, "precio": _precio, "costo": _costo, "periodo": "mes"})
            res["explicacion"] = ""   # la explicación IA ahora es a pedido (cuesta 1 crédito)
            st.session_state["gemelo_resultado"] = res
            st.session_state.pop("gemelo_personas", None)
            _guardar_simulacion(supabase, user_email, res, log)

    if st.session_state.get("gemelo_resultado"):
        st.divider()
        try:
            _tab_resultado(marca, moneda, T, generar_texto)
        except Exception as _e:
            log("gemelo_render")
            st.error(T("No pude mostrar el resultado. Comparte este detalle con tu equipo: ",
                       "Couldn't show the result. Share this detail: ") + f"`{type(_e).__name__}: {_e}`")


def _registrar_venta_real(supabase, email, sim_id, venta, log):
    """Guarda la venta real de una predicción pasada, para medir la precisión."""
    if not supabase or sim_id is None:
        return False
    try:
        supabase.table("gemelo_simulaciones").update(
            {"ventas_reales_posterior": float(venta)}).eq("id", sim_id).eq("user_id", email).execute()
        return True
    except Exception:
        log("registrar_venta_real")
        return False


def _panel_precision(supabase, user_email, moneda, T, log):
    """Precisión acumulada del Gemelo (predicho vs. real) + registro de ventas
    reales de predicciones de mes/campaña pasadas. Es la feature de confianza:
    "el mes pasado predije X, vendiste Y, acerté Z%"."""
    filas = _cargar_simulaciones(supabase, user_email, log)
    if not filas:
        return
    _precisiones, _pendientes = [], []
    for f in filas:
        try:
            _par = f.get("parametros_json")
            _par = json.loads(_par) if isinstance(_par, str) else (_par or {})
            if _par.get("tipo", "") not in ("presupuesto", "campana"):
                continue  # solo una predicción de ventas de un periodo es verificable
            _res = f.get("resultado_json")
            _res = json.loads(_res) if isinstance(_res, str) else (_res or {})
            _v = _res.get("ventas", {})
            _real = f.get("ventas_reales_posterior")
            if _real is not None:
                _precisiones.append(G.precision(_v.get("p10", 0), _v.get("p90", 0), _real))
            else:
                _pendientes.append((f.get("id"), f.get("fecha_sim", ""),
                                    float(_v.get("p10", 0) or 0), float(_v.get("p90", 0) or 0)))
        except Exception:
            log("panel_precision_fila")

    if _precisiones:
        _avg = sum(_precisiones) / len(_precisiones)
        st.success("📈 " + T(
            f"**Precisión del Gemelo: {_avg:.0f}%** — de {len(_precisiones)} predicción(es) que ya comparaste con tus ventas reales.",
            f"**Twin accuracy: {_avg:.0f}%** — from {len(_precisiones)} prediction(s) you compared with real sales."))
    elif _pendientes:
        st.info("📈 " + T("Registra tus ventas reales (abajo) para empezar a medir qué tan preciso es tu Gemelo.",
                          "Log your real sales (below) to start measuring your Twin's accuracy."))

    if _pendientes:
        with st.expander("✅ " + T(f"Registrar mis ventas reales ({len(_pendientes)} pendiente(s))",
                                   f"Log my real sales ({len(_pendientes)} pending)")):
            st.caption(T("Cuando termine el periodo, pon cuánto vendiste de verdad. Así el Gemelo mide su precisión.",
                         "When the period ends, enter what you really sold. That's how the Twin measures its accuracy."))
            for _id, _fecha, _p10, _p90 in _pendientes[:8]:
                _ca, _cb, _cc = st.columns([3, 2, 1])
                _ca.markdown(T(f"**{_fecha}** · predije {_p10:.0f}–{_p90:.0f}",
                               f"**{_fecha}** · predicted {_p10:.0f}–{_p90:.0f}"))
                _vr = _cb.number_input(T("Venta real", "Real sales"), min_value=0.0, value=0.0,
                                       step=10.0, key=f"vr_{_id}", label_visibility="collapsed")
                if _cc.button(T("Guardar", "Save"), key=f"vrbtn_{_id}"):
                    if _vr > 0 and _registrar_venta_real(supabase, user_email, _id, _vr, log):
                        st.rerun()
                    else:
                        st.warning(T("Pon una venta real mayor que 0.", "Enter real sales > 0."))


# ──────────────────────────────────────────────────────────────────────────
def _semanas_desde_editor(df):
    """Convierte el DataFrame del editor en la lista de semanas del motor."""
    semanas = []
    for _, row in df.iterrows():
        semanas.append({
            "gasto": {"Meta": float(row.get("Gasto Meta", 0) or 0),
                      "Google": float(row.get("Gasto Google", 0) or 0),
                      "TikTok": float(row.get("Gasto TikTok", 0) or 0)},
            "ventas": float(row.get("Ventas", 0) or 0),
            "precio": float(row.get("Precio", 0) or 0),
            "costo": float(row.get("Costo", 0) or 0),
            # Marca de campaña (Cyber, Black, Navidad...): aparta los picos para
            # que el Gemelo aprenda cuánto suben vs. un mes normal.
            "campana": bool(row.get("Campaña", False)),
        })
    return semanas


def _mapear_columnas_excel(df_raw):
    """Mapea las columnas de un Excel/CSV del usuario al esquema del editor,
    reconociendo nombres en español e inglés. Devuelve (df_mapeado, deteccion)."""
    import re as _re

    import pandas as pd

    def _norm(s):
        return _re.sub(r"[^a-z0-9]", "", str(s).lower())

    cols = {c: _norm(c) for c in df_raw.columns}

    def _find(claves, excluir=()):
        for c, n in cols.items():
            if any(k in n for k in claves) and not any(x in n for x in excluir):
                return c
        return None

    c_sem = _find(["semana", "fecha", "week", "date", "periodo", "mes", "dia"])
    c_meta = _find(["meta", "facebook", "instagram", "fbads", "igads"])
    c_goog = _find(["google", "adwords", "googleads"])
    c_tik = _find(["tiktok", "tik"])
    canal_any = c_meta or c_goog or c_tik
    c_gen = None
    if not canal_any:
        c_gen = _find(["inversion", "inversión", "spend", "adspend", "presupuesto", "gasto", "ads", "pauta"])
    c_ven = _find(["ventas", "sales", "revenue", "ingresos", "facturacion", "facturación", "unidades", "pedidos", "ordenes", "órdenes"])
    c_pre = _find(["precio", "price", "ticket", "pvp"], excluir=["costo", "cost"])
    c_cos = _find(["costo", "cost", "cogs", "coste"])
    c_cam = _find(["campa", "campaign", "promo", "oferta", "cyber", "black"])

    n = len(df_raw)

    def _numcol(c):
        if not c:
            return [0.0] * n
        return pd.to_numeric(df_raw[c], errors="coerce").fillna(0.0).tolist()

    out = pd.DataFrame()
    out["Semana"] = (df_raw[c_sem].astype(str).tolist() if c_sem else [f"S{i}" for i in range(1, n + 1)])
    out["Gasto Meta"] = _numcol(c_meta) if c_meta else (_numcol(c_gen) if c_gen else [0.0] * n)
    out["Gasto Google"] = _numcol(c_goog)
    out["Gasto TikTok"] = _numcol(c_tik)
    out["Ventas"] = _numcol(c_ven)
    out["Precio"] = _numcol(c_pre)
    out["Costo"] = _numcol(c_cos)
    if c_cam:
        _si = ("1", "true", "si", "sí", "x", "yes", "y", "verdadero", "campaña", "campana")
        out["Campaña"] = df_raw[c_cam].apply(lambda v: str(v).strip().lower() in _si)
    else:
        out["Campaña"] = False

    deteccion = {
        "Semana/Fecha": c_sem, "Meta": c_meta, "Google": c_goog, "TikTok": c_tik,
        "Gasto (total)": c_gen, "Ventas": c_ven, "Precio": c_pre,
        "Costo": c_cos, "Campaña": c_cam,
    }
    return out, deteccion


def _render_que_tan_bien(semanas, sector_key, moneda, T):
    """Panel estilo Harvard: compara TUS números reales con la referencia de tu
    sector y da un puntaje 0-100.

    Honesto: la referencia es un estimado de industria (BENCHMARKS_SECTOR), NO
    data en vivo. Cuando Tentakul tenga más negocios del mismo sector, este
    puntaje se comparará contra el promedio real del sector (v2, el moat).
    """
    _val = [s for s in (semanas or [])
            if sum((s.get("gasto") or {}).values()) > 0 and s.get("ventas", 0) > 0 and s.get("precio", 0) > 0]
    if len(_val) < 2:
        return
    gasto_tot = sum(sum(s["gasto"].values()) for s in _val)
    ingresos_tot = sum(s["ventas"] * s["precio"] for s in _val)
    ventas_tot = sum(s["ventas"] for s in _val)
    if gasto_tot <= 0 or ventas_tot <= 0:
        return
    roas_real = ingresos_tot / gasto_tot
    cpa_real = gasto_tot / ventas_tot
    ticket = ingresos_tot / ventas_tot
    _bench = G.BENCHMARKS_SECTOR.get(sector_key) or G.BENCHMARKS_SECTOR[G.SECTOR_DEFAULT]
    _roas_ref = sum(_bench["roas_canal"].values()) / len(_bench["roas_canal"])
    _ratio = (roas_real / _roas_ref) if _roas_ref else 0.0
    score = max(0, min(100, round(70 * _ratio)))  # estar al nivel del sector = 70

    if score >= 75:
        _emo, _txt = "🟢", T("Excelente — por encima de tu sector", "Excellent — above your sector")
    elif score >= 50:
        _emo, _txt = "🟡", T("En camino — cerca de tu sector", "On track — near your sector")
    else:
        _emo, _txt = "🔴", T("Por debajo de tu sector — hay mucho por ganar", "Below your sector — lots to gain")

    st.divider()
    st.markdown("### 🎓 " + T("¿Qué tan bien estás?", "How well are you doing?"))
    st.caption(T("Tus números reales de las últimas semanas, comparados con la referencia de tu sector.",
                 "Your real numbers from recent weeks, compared with your sector's reference."))
    _m1, _m2, _m3 = st.columns(3)
    _m1.metric(T("Tu puntaje", "Your score"), f"{score}/100", _emo)
    _m2.metric(T("Tu ROAS real", "Your real ROAS"), f"{roas_real:.2f}x",
               f"{(roas_real - _roas_ref):+.2f} " + T("vs sector", "vs sector"))
    _m3.metric(T("Costo por venta", "Cost per sale"), f"{moneda} {cpa_real:,.0f}")
    try:
        st.progress(int(score))
    except Exception:
        pass
    st.markdown(f"**{_emo} {_txt}.** "
                + T(f"Referencia del sector: ROAS ~{_roas_ref:.1f}x · ticket real {moneda} {ticket:,.0f}.",
                    f"Sector reference: ROAS ~{_roas_ref:.1f}x · real ticket {moneda} {ticket:,.0f}."))

    _tips = []
    if roas_real < _roas_ref:
        _tips.append(T("Tu retorno está por debajo del sector: baja tu costo por venta afinando "
                       "segmentación y creativos, o sube el ticket con combos/upsell.",
                       "Your return is below sector: lower cost per sale with better targeting/creatives, "
                       "or raise the ticket with bundles/upsell."))
    else:
        _tips.append(T("Tu retorno supera al sector: es momento de escalar presupuesto manteniendo el ROAS.",
                       "Your return beats the sector: time to scale budget while holding ROAS."))
    _tips.append(T(f"Tu ticket promedio es {moneda} {ticket:,.0f}. Subirlo 10-15% con combos sube tu "
                   "ROAS sin gastar más en ads.",
                   f"Your average ticket is {moneda} {ticket:,.0f}. Raising it 10-15% with bundles lifts "
                   "ROAS with no extra ad spend."))
    for _t in _tips[:2]:
        st.markdown("- " + _t)
    st.caption("ℹ️ " + T("La referencia es un estimado de industria. Cuando Tentakul tenga más negocios "
                         "como el tuyo, este puntaje se comparará con datos reales de tu sector.",
                         "The reference is an industry estimate. As Tentakul gathers more businesses like "
                         "yours, this score will compare against real sector data."))


def _tab_datos(supabase, user_email, moneda, T, log):
    import pandas as pd

    st.write(T(f"Ingresa tus últimas semanas (gasto en {moneda}). Con 4+ semanas el Gemelo se calibra con TUS datos.",
               f"Enter your recent weeks (spend in {moneda}). With 4+ weeks the Twin calibrates on YOUR data."))
    st.caption("🔥 " + T("Marca la casilla **Campaña** en las semanas de Cyber, Black, Navidad, Día de la Madre, etc. "
                         "Así el Gemelo aprende cuánto suben tus ventas en campaña y puede proyectar las próximas.",
                         "Tick the **Campaign** box on Cyber, Black, Xmas, Mother's Day weeks, etc. "
                         "The Twin then learns your campaign uplift and can project upcoming ones."))

    _key = "gemelo_df"

    # ── Subir Excel/CSV (Etapa 1: Excel → plan) ──────────────────────────────
    with st.expander("📤 " + T("Subir mi Excel/CSV de ventas (más rápido)",
                               "Upload my sales Excel/CSV (faster)")):
        st.caption(T("Sube tu archivo con tus semanas. Detecto estas columnas: fecha/semana, "
                     "gasto por canal (Meta/Google/TikTok) o gasto total, ventas, precio, costo y "
                     "campaña. Lo demás lo ignoro.",
                     "Upload your weekly file. I detect: date/week, spend per channel or total, "
                     "sales, price, cost and campaign. Anything else is ignored."))
        _up = st.file_uploader(T("Archivo (.xlsx o .csv)", "File (.xlsx or .csv)"),
                               type=["xlsx", "xls", "csv"], key="gemelo_excel_up")
        if _up is not None:
            try:
                _raw = (pd.read_csv(_up) if _up.name.lower().endswith(".csv")
                        else pd.read_excel(_up))
                _mapeado, _detect = _mapear_columnas_excel(_raw)
                st.markdown("**" + T("Así entendí tus columnas:", "How I read your columns:") + "**")
                _ok_cols = " · ".join(f"{k} ← *{v}*" for k, v in _detect.items() if v)
                st.caption(_ok_cols or T("No reconocí columnas claras; revisa los encabezados.",
                                         "No clear columns recognized; check the headers."))
                st.dataframe(_mapeado, use_container_width=True, height=220)
                if st.button("✅ " + T("Usar estos datos", "Use this data"), key="gemelo_excel_usar"):
                    _sem = _semanas_desde_editor(_mapeado)
                    _ok, _errs = G.validar_semanas(_sem)
                    if not _ok:
                        st.error(T("Revisa estos valores:", "Check these values:")
                                 + "\n\n- " + "\n- ".join(_errs[:8]))
                    else:
                        st.session_state[_key] = _mapeado
                        st.session_state["gemelo_semanas"] = _sem
                        _guardar_datos(supabase, user_email, _mapeado, log)
                        st.success(T(f"✅ Cargué {len(_mapeado)} semanas desde tu archivo.",
                                     f"✅ Loaded {len(_mapeado)} weeks from your file."))
                        st.rerun()
            except Exception as _e_xl:
                st.error(T("No pude leer el archivo. Debe ser .xlsx o .csv con encabezados.",
                           "Couldn't read the file. It must be .xlsx or .csv with headers.")
                         + f"\n\n{_e_xl}")

    # Carga previa (sesión o Supabase)
    _key = "gemelo_df"
    if _key not in st.session_state:
        _filas = _cargar_datos(supabase, user_email, log)
        if not _filas:
            _filas = [{"Semana": f"S{i}", "Gasto Meta": 0.0, "Gasto Google": 0.0,
                       "Gasto TikTok": 0.0, "Ventas": 0.0, "Precio": 0.0, "Costo": 0.0,
                       "Campaña": False}
                      for i in range(1, 5)]
        st.session_state[_key] = pd.DataFrame(_filas)
    # Compatibilidad: datos viejos sin la columna Campaña
    if "Campaña" not in st.session_state[_key].columns:
        st.session_state[_key]["Campaña"] = False

    df = st.data_editor(st.session_state[_key], num_rows="dynamic", use_container_width=True,
                        key="gemelo_editor",
                        column_config={"Campaña": st.column_config.CheckboxColumn(
                            T("Campaña", "Campaign"),
                            help=T("Semana de campaña fuerte (Cyber, Black, Navidad...)",
                                   "Strong campaign week (Cyber, Black, Xmas...)"))})

    _c1, _c2 = st.columns(2)
    with _c1:
        if st.button("💾 " + T("Guardar mis datos", "Save my data"), key="gemelo_guardar", use_container_width=True):
            semanas = _semanas_desde_editor(df)
            ok, errs = G.validar_semanas(semanas)
            if not ok:
                st.error(T("Revisa estos datos:", "Check these values:") + "\n\n- " + "\n- ".join(errs[:8]))
            else:
                st.session_state[_key] = df
                st.session_state["gemelo_semanas"] = semanas
                _guardar_datos(supabase, user_email, df, log)
                _n = len(semanas)
                if G.datos_suficientes(semanas):
                    st.success(T(f"✅ Guardado. {_n} semanas — el Gemelo usará TUS datos reales.",
                                 f"✅ Saved. {_n} weeks — the Twin will use YOUR real data."))
                else:
                    st.info(T(f"Guardado ({_n} semanas). Con 4+ semanas útiles pasamos de benchmark a tus datos reales.",
                              f"Saved ({_n} weeks). With 4+ useful weeks we switch from benchmark to your real data."))
    with _c2:
        if st.button("🔄 " + T("Recargar guardados", "Reload saved"), key="gemelo_recargar", use_container_width=True):
            st.session_state.pop(_key, None)
            st.rerun()

    # ── Plan recomendado (Etapa 1: Excel → plan) ─────────────────────────────
    _sem_actual = st.session_state.get("gemelo_semanas") or _semanas_desde_editor(st.session_state[_key])
    if G.datos_suficientes(_sem_actual):
        st.divider()
        st.markdown("### ✨ " + T("Plan recomendado con tus datos", "Recommended plan from your data"))
        st.caption(T("Según TUS curvas, así repartiría tu presupuesto para vender lo máximo.",
                     "Based on YOUR curves, this is how I'd split your budget to sell the most."))
        _ps = [s["precio"] for s in _sem_actual if s["precio"] > 0]
        _precio_ref = round(sum(_ps) / len(_ps), 2) if _ps else 20.0
        _gh = max((sum(s["gasto"].values()) for s in _sem_actual), default=300.0) or 300.0
        _cpa1, _cpa2 = st.columns([2, 1])
        _sector_plan = _cpa1.selectbox(T("Sector", "Sector"), list(_SECTORES_LBL.keys()),
                                       format_func=lambda k: _SECTORES_LBL[k], key="gemelo_plan_sector")
        _presu = _cpa2.number_input(T(f"Presupuesto/sem ({moneda})", f"Budget/wk ({moneda})"),
                                    min_value=0.0, value=float(int(_gh)), step=50.0, key="gemelo_plan_presu")
        try:
            _params_plan = G.calibrar(_sem_actual, _sector_plan)
            _plan = G.distribuir_optimo(_params_plan, _presu, _precio_ref)
            _asg = _plan["asignacion"]
            _cols_plan = st.columns(len(_asg) + 1)
            for _i, (_canal, _val) in enumerate(_asg.items()):
                _cols_plan[_i].metric(_canal, f"{moneda} {_val:,.0f}")
            _cols_plan[-1].metric(T("Ventas est./sem", "Est. sales/wk"),
                                  f"{_plan['ventas_estimadas']:,.0f}")
            st.caption(T(f"Ingresos estimados: {moneda} {_plan['ingresos_estimados']:,.0f}/sem "
                         f"· precio ref. {moneda} {_precio_ref:,.2f}. Cambia el presupuesto para ver cómo se mueve.",
                         f"Est. revenue: {moneda} {_plan['ingresos_estimados']:,.0f}/wk "
                         f"· ref. price {moneda} {_precio_ref:,.2f}. Change the budget to see it update."))
        except Exception as _e_plan:
            st.caption(T("Añade más semanas con ventas y gasto para afinar el plan.",
                         "Add more weeks with sales and spend to refine the plan."))
            log(_e_plan)

        # 🎓 ¿Qué tan bien estás? (estilo Harvard) — usa TUS datos reales
        try:
            _render_que_tan_bien(_sem_actual, _sector_plan, moneda, T)
        except Exception as _e_qb:
            log(_e_qb)


_DECISIONES = {
    "presupuesto": ("💰 ¿Cuánto invertir en ads y cómo repartir?", "💰 How much to spend on ads & how to split?"),
    "campana":     ("🔥 ¿Cuánto venderé en campaña (Cyber, Black, Navidad)?", "🔥 How much will I sell on a campaign (Cyber, Black, Xmas)?"),
    "precio":      ("🏷 ¿Subo o bajo el precio?", "🏷 Should I raise or lower the price?"),
    "producto":    ("🚀 ¿Lanzo un producto nuevo?", "🚀 Should I launch a new product?"),
    "zona":        ("📍 ¿Abro en otra zona?", "📍 Should I open in another area?"),
    "zonas_mapa":  ("🗺 Comparar zonas (mapa de efectividad)", "🗺 Compare areas (effectiveness map)"),
}


def _tab_simular(supabase, generar_texto, user_email, marca, sector_nicho, moneda, T, log):
    semanas = st.session_state.get("gemelo_semanas") or []
    hay_datos = G.datos_suficientes(semanas)

    _sector = st.selectbox(T("Tu sector:", "Your sector:"), list(_SECTORES_LBL.keys()),
                           format_func=lambda k: _SECTORES_LBL[k], key="gemelo_sector")

    # Ubicación (distrito obligatorio para zona — bug #3 de Decisia: nada de "Lima" genérico)
    _cu1, _cu2 = st.columns(2)
    with _cu1:
        ciudad = st.text_input(T("Ciudad", "City"), key="gemelo_ciudad",
                               value=st.session_state.get("ciudad_guardada", ""))
    with _cu2:
        distrito = st.text_input(T("Distrito / zona", "District / area"), key="gemelo_distrito")

    # Qué decisión quiere simular
    _tipo = st.selectbox(T("¿Qué decisión quieres simular?", "Which decision do you want to simulate?"),
                         list(_DECISIONES.keys()),
                         format_func=lambda k: _DECISIONES[k][1 if _en_lang() else 0],
                         key="gemelo_tipo_decision")

    if _tipo in ("presupuesto", "precio", "campana"):
        if hay_datos:
            st.success(T("✅ Gemelo calibrado con tus datos reales.", "✅ Twin calibrated on your real data."))
        else:
            st.warning(T("⚠ Sin 4+ semanas de datos usaré benchmarks del sector (menos preciso).",
                         "⚠ Without 4+ weeks of data I'll use sector benchmarks (less precise)."))

    # Precio y costo sugeridos desde los datos
    _precio_def = _costo_def = 0.0
    if semanas:
        _ps = [s["precio"] for s in semanas if s["precio"] > 0]
        _cs = [s["costo"] for s in semanas if s["costo"] > 0]
        _precio_def = round(sum(_ps) / len(_ps), 2) if _ps else 0.0
        _costo_def = round(sum(_cs) / len(_cs), 2) if _cs else 0.0
    _gasto_hist = max((sum(s["gasto"].values()) for s in semanas), default=0.0) if semanas else 0.0

    # ── Inputs según el tipo de decisión ────────────────────────────────────
    datos = {"precio": _precio_def, "costo": _costo_def}

    # Piso de ventas base: lo que vendes aunque NO hagas ads (negocio establecido).
    # Para negocio nuevo, dejar en 0 → los ads mueven todo.
    if _tipo in ("presupuesto", "precio", "campana"):
        _base_def = 0.0
        if semanas:
            _vv = [s["ventas"] for s in semanas if s["ventas"] > 0]
            _base_def = round(min(_vv) * 0.5, 0) if _vv else 0.0
        datos["ventas_base"] = st.number_input(
            T(f"¿Cuánto vendes por semana SIN hacer publicidad? (piso base, en {moneda} o unidades)",
              f"How much do you sell per week WITHOUT ads? (baseline)"),
            min_value=0.0, value=float(_base_def), step=10.0, key="g_ventas_base",
            help=T("Negocio nuevo: déjalo en 0. Negocio con marca/tráfico propio: pon lo que vendes igual.",
                   "New business: leave 0. Established brand/traffic: put what you sell anyway."))

    if _tipo == "presupuesto":
        _tope = max(int(_gasto_hist * 3), 1000)
        datos["presupuesto"] = st.slider(T(f"Presupuesto semanal ({moneda})", f"Weekly budget ({moneda})"),
                                         0, _tope, min(int(_gasto_hist) or 300, _tope),
                                         step=max(_tope // 100, 10), key="g_presup")
    elif _tipo == "campana":
        # Muestra el multiplicador que el Gemelo ya conoce (datos propios o benchmark)
        _mult_info = ""
        if semanas:
            _pprev = (G.calibrar(semanas, _sector, ventas_base=float(datos.get("ventas_base", 0) or 0))
                      if hay_datos else G.params_benchmark(_sector, _precio_def or 20, {c: 100 for c in G.CANALES}))
            _camp = _pprev.get("campana", {})
            if _camp.get("fuente") == "datos":
                st.success(T(f"📈 Según TUS campañas marcadas, vendes ~**{_camp['multiplicador']:.1f}x** más que un mes normal "
                             f"({_camp.get('n', 0)} campaña(s) en tus datos).",
                             f"📈 Per YOUR tagged campaigns, you sell ~**{_camp['multiplicador']:.1f}x** a normal month "
                             f"({_camp.get('n', 0)} campaign(s) in your data)."))
            else:
                st.info(T(f"🔎 Aún no marcaste campañas en tus datos → uso un estimado del sector (~**{_camp.get('multiplicador', 1.8):.1f}x**). "
                          "Marca tus semanas de Cyber/Black en 📥 Mis datos para que aprenda TU número.",
                          f"🔎 No campaigns tagged yet → using a sector estimate (~**{_camp.get('multiplicador', 1.8):.1f}x**). "
                          "Tag your Cyber/Black weeks in 📥 My data so it learns YOUR number."))
        _tope = max(int(_gasto_hist * 5), 2000)
        datos["presupuesto"] = st.slider(
            T(f"Presupuesto TOTAL de la campaña ({moneda})", f"TOTAL campaign budget ({moneda})"),
            0, _tope, min(int(_gasto_hist * 2) or 1000, _tope),
            step=max(_tope // 100, 50), key="g_camp_presup",
            help=T("Suma todo lo que invertirás en la campaña (ej. Cyber Wow + Black Week).",
                   "Sum everything you'll invest in the campaign."))
        datos["intensidad"] = st.slider(
            T("¿Qué tan fuerte esperas esta campaña?", "How strong do you expect this campaign?"),
            0.5, 1.5, 1.0, step=0.1, key="g_camp_int",
            help=T("1.0 = como tus campañas típicas · 1.3 = esperas que pegue más fuerte · 0.7 = más floja.",
                   "1.0 = like your typical campaigns · 1.3 = expect stronger · 0.7 = weaker."))
    elif _tipo == "precio":
        _c1, _c2 = st.columns(2)
        datos["precio_actual"] = _c1.number_input(T(f"Precio actual ({moneda})", f"Current price ({moneda})"),
                                                   0.0, value=float(_precio_def or 20.0), step=1.0, key="g_pact")
        datos["precio_nuevo"] = _c2.number_input(T(f"Precio nuevo ({moneda})", f"New price ({moneda})"),
                                                 0.0, value=float((_precio_def or 20.0) * 1.1), step=1.0, key="g_pnew")
        datos["gasto"] = float(_gasto_hist or 300)
    elif _tipo == "producto":
        st.info(T("Producto nuevo = sin historial → estimación por supuestos (marca el rango).",
                  "New product = no history → assumption-based estimate (shows the range)."))
        _c1, _c2 = st.columns(2)
        datos["precio"] = _c1.number_input(T(f"Precio del producto ({moneda})", f"Product price ({moneda})"),
                                           0.0, value=float(_precio_def or 30.0), step=1.0, key="g_prod_precio")
        datos["costo"] = _c2.number_input(T(f"Costo del producto ({moneda})", f"Product cost ({moneda})"),
                                          0.0, value=float(_costo_def or 12.0), step=1.0, key="g_prod_costo")
        datos["demanda"] = st.number_input(T("¿Cuántas unidades esperas vender por semana?",
                                             "How many units do you expect to sell per week?"),
                                           0.0, value=30.0, step=5.0, key="g_prod_dem")
        datos["gasto_mkt"] = st.number_input(T(f"Inversión en marketing semanal ({moneda})",
                                               f"Weekly marketing spend ({moneda})"),
                                             0.0, value=float(_gasto_hist or 300), step=50.0, key="g_prod_mkt")
    elif _tipo == "zona":
        st.info(T("Zona nueva = estimación por supuestos (tamaño del mercado × penetración esperada).",
                  "New area = assumption-based estimate (market size × expected penetration)."))
        _c1, _c2 = st.columns(2)
        datos["precio"] = _c1.number_input(T(f"Precio ({moneda})", f"Price ({moneda})"),
                                           0.0, value=float(_precio_def or 25.0), step=1.0, key="g_zona_precio")
        datos["costo"] = _c2.number_input(T(f"Costo ({moneda})", f"Cost ({moneda})"),
                                          0.0, value=float(_costo_def or 10.0), step=1.0, key="g_zona_costo")
        datos["clientes"] = st.number_input(T("Clientes potenciales en la zona", "Potential customers in the area"),
                                            0.0, value=8000.0, step=500.0, key="g_zona_cli")
        datos["penetracion"] = st.slider(T("% que esperas captar", "% you expect to reach"),
                                         0.0, 20.0, 3.0, step=0.5, key="g_zona_pen")
        datos["inversion"] = st.number_input(T(f"Inversión para abrir ({moneda}/sem)", f"Opening investment ({moneda}/wk)"),
                                             0.0, value=float(_gasto_hist or 500), step=100.0, key="g_zona_inv")
    elif _tipo == "zonas_mapa":
        import pandas as pd
        st.info(T("Compara varias zonas/distritos. Te las pinto 🟢🟡🔴 por rentabilidad esperada.",
                  "Compare several areas/districts. I'll color them 🟢🟡🔴 by expected profit."))
        _c1, _c2 = st.columns(2)
        datos["precio"] = _c1.number_input(T(f"Precio ({moneda})", f"Price ({moneda})"),
                                           0.0, value=float(_precio_def or 25.0), step=1.0, key="g_map_precio")
        datos["costo"] = _c2.number_input(T(f"Costo ({moneda})", f"Cost ({moneda})"),
                                          0.0, value=float(_costo_def or 10.0), step=1.0, key="g_map_costo")
        _zkey = "gemelo_zonas_df"
        if _zkey not in st.session_state:
            st.session_state[_zkey] = pd.DataFrame([
                {"Zona": "Miraflores", "Clientes potenciales": 9000.0, "Penetración %": 4.0,
                 "Inversión": 1500.0, "Lat": None, "Lon": None},
                {"Zona": "San Juan de Lurigancho", "Clientes potenciales": 15000.0, "Penetración %": 1.5,
                 "Inversión": 1200.0, "Lat": None, "Lon": None},
                {"Zona": "Santiago de Surco", "Clientes potenciales": 7000.0, "Penetración %": 5.0,
                 "Inversión": 1800.0, "Lat": None, "Lon": None},
            ])
        datos["zonas_df"] = st.data_editor(st.session_state[_zkey], num_rows="dynamic",
                                           use_container_width=True, key="gemelo_zonas_editor")
        st.caption(T("Pon el nombre del distrito y lo ubico solo en el mapa (Perú). ¿Otra ciudad/país? "
                     "escribe Lat/Lon (las copias de Google Maps).",
                     "Type the district name and I'll place it on the map (Peru). Other city/country? "
                     "enter Lat/Lon (copy them from Google Maps)."))

    if st.button("🔮 " + T("Simular", "Simulate"), key="gemelo_simular_btn", use_container_width=True):
        _ejecutar_simulacion(_tipo, datos, semanas, hay_datos, _sector, moneda, ciudad, distrito,
                             marca, supabase, generar_texto, user_email, T, log)


def _en_lang():
    return st.session_state.get("lang") == "en"


def _ejecutar_simulacion(tipo, datos, semanas, hay_datos, sector, moneda, ciudad, distrito,
                         marca, supabase, generar_texto, user_email, T, log):
    """Enruta al tipo de decisión, arma el resultado estándar y lo guarda."""
    precio = float(datos.get("precio", 0) or 0)
    costo = float(datos.get("costo", 0) or 0)
    if tipo in ("presupuesto", "precio", "campana") and precio <= 0:
        st.error(T("Ingresa un precio mayor que 0.", "Enter a price greater than 0."))
        return

    # Mapa de efectividad por zona: formato propio (no pasa por _empacar)
    if tipo == "zonas_mapa":
        from core import geo as _geo

        def _coord(v):
            try:
                f = float(v)
                return f if f == f else None   # descarta NaN
            except (TypeError, ValueError):
                return None

        _zonas = []
        _df = datos.get("zonas_df")
        if _df is not None:
            for _, _row in _df.iterrows():
                _nom = _row.get("Zona", "")
                _lat = _coord(_row.get("Lat", None))
                _lon = _coord(_row.get("Lon", None))
                if _lat is None or _lon is None:   # sin coords a mano → tabla por nombre
                    _c = _geo.resolver(_nom)
                    if _c:
                        _lat, _lon = _c
                _zonas.append({"nombre": _nom,
                               "clientes": _row.get("Clientes potenciales", 0),
                               "penetracion": _row.get("Penetración %", 0),
                               "inversion": _row.get("Inversión", 0),
                               "lat": _lat, "lon": _lon})
        _mapa = G.mapa_zonas(_zonas, precio, costo)
        if not _mapa["zonas"]:
            st.error(T("Agrega al menos una zona con clientes potenciales > 0.",
                       "Add at least one area with potential customers > 0."))
            return
        _mapa.update({"fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
                      "semana": datetime.now().strftime("%W (%Y)"),
                      "moneda": moneda, "sector": sector, "ciudad": ciudad})
        st.session_state["gemelo_resultado"] = _mapa
        st.session_state.pop("gemelo_personas", None)
        st.success(T("Listo. Mira la pestaña 📊 Resultado.", "Done. See the 📊 Result tab."))
        return

    # Parámetros (curvas) solo para presupuesto y precio
    _ventas_base = float(datos.get("ventas_base", 0) or 0)

    def _params():
        if hay_datos:
            p = G.calibrar(semanas, sector, ventas_base=_ventas_base)
            if not p.get("precio_ref"):
                p["precio_ref"] = precio or datos.get("precio_actual", 0)
            return p
        _g = datos.get("presupuesto") or datos.get("gasto") or 300
        return G.params_benchmark(sector, precio or datos.get("precio_actual", 20),
                                  {c: _g / 3.0 for c in G.CANALES}, ventas_base=_ventas_base)

    if tipo == "presupuesto":
        res = G.sim_presupuesto(_params(), datos["presupuesto"], precio, costo=costo)
    elif tipo == "campana":
        res = G.sim_campana(_params(), datos["presupuesto"], precio, costo=costo,
                            intensidad=float(datos.get("intensidad", 1.0) or 1.0))
    elif tipo == "precio":
        plan = {c: datos["gasto"] / 3.0 for c in G.CANALES}
        res = G.sim_precio(_params(), datos["precio_actual"], datos["precio_nuevo"], plan, costo=costo)
    elif tipo == "producto":
        res = G.sim_producto_nuevo(precio, costo, datos["gasto_mkt"], datos["demanda"])
    else:  # zona
        res = G.sim_zona(precio, costo, datos["inversion"], datos["clientes"], datos["penetracion"])

    res.update({
        "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "semana": datetime.now().strftime("%W (%Y)"),
        "moneda": moneda, "ciudad": ciudad, "distrito": distrito, "sector": sector,
        "precio": precio or datos.get("precio_nuevo", 0), "costo": costo,
    })
    res["explicacion"] = ""   # la explicación IA ahora es a pedido (cuesta 1 crédito)
    st.session_state["gemelo_resultado"] = res
    st.session_state.pop("gemelo_personas", None)  # opiniones viejas no aplican a esta sim
    _guardar_simulacion(supabase, user_email, res, log)
    st.success(T("Listo. Mira la pestaña 📊 Resultado.", "Done. See the 📊 Result tab."))


def _render_mapa_zonas(r, moneda, T):
    """Mapa de efectividad por zona: ranking 🟢🟡🔴 + gráfico de utilidad."""
    zs = r.get("zonas", [])
    st.markdown("### 🗺 " + T("Mapa de efectividad por zona", "Area effectiveness map"))
    if r.get("mejor"):
        st.success(T(f"🏆 Mejor zona para empezar: **{r['mejor']}**",
                     f"🏆 Best area to start: **{r['mejor']}**"))
    st.caption("⚠ " + T("Estimación por supuestos (clientes × penetración) — rango amplio a propósito.",
                        "Assumption-based estimate (customers × penetration) — wide range on purpose."))

    # ── Mapa real con pines de colores (si hay coordenadas) ──────────────────
    _geo = [z for z in zs if z.get("lat") is not None and z.get("lon") is not None]
    if _geo:
        try:
            import plotly.graph_objects as go
            from core import geo as _G
            _lat0, _lon0, _zoom = _G.centro_y_zoom([(z["lat"], z["lon"]) for z in _geo])
            _umax = max((abs(z["utilidad_p50"]) for z in _geo), default=1) or 1
            _sizes = [12 + 26 * (abs(z["utilidad_p50"]) / _umax) for z in _geo]
            _traza = dict(
                lat=[z["lat"] for z in _geo], lon=[z["lon"] for z in _geo],
                mode="markers+text",
                marker=dict(size=_sizes, color=[z["color"] for z in _geo], opacity=0.85),
                text=[z["icono"] for z in _geo], textposition="top center",
                hovertext=[
                    f"{z['nombre']}<br>{T('Utilidad', 'Profit')}: {moneda}{z['utilidad_p50']:,.0f}"
                    + (f"<br>ROI: {z['roi']}x" if z.get("roi") is not None else "")
                    for z in _geo],
                hoverinfo="text",
            )
            _centro = dict(center=dict(lat=_lat0, lon=_lon0), zoom=_zoom)
            # Plotly 6.x usa Scattermap/map_style; 5.x usa Scattermapbox/mapbox_style.
            if hasattr(go, "Scattermap"):
                fig_m = go.Figure(go.Scattermap(**_traza))
                fig_m.update_layout(map_style="open-street-map", map=_centro)
            else:
                fig_m = go.Figure(go.Scattermapbox(**_traza))
                fig_m.update_layout(mapbox_style="open-street-map", mapbox=_centro)
            fig_m.update_layout(height=430, margin=dict(l=0, r=0, t=0, b=0), showlegend=False)
            st.plotly_chart(fig_m, use_container_width=True)
            st.caption(T("🟢 conviene · 🟡 con cuidado · 🔴 pierde — el tamaño del pin = ganancia esperada.",
                         "🟢 go · 🟡 careful · 🔴 loses — pin size = expected profit."))
            _sin = [z["nombre"] for z in zs if z.get("lat") is None or z.get("lon") is None]
            if _sin:
                st.caption("📍 " + T("Sin ubicar en el mapa (ponle Lat/Lon): ",
                                     "Not placed on the map (add Lat/Lon): ") + ", ".join(_sin))
        except Exception:
            pass

    for z in zs:
        with st.container(border=True):
            _c1, _c2, _c3 = st.columns([3, 2, 2])
            _c1.markdown(f"### {z['icono']} {z['nombre']}")
            _c2.metric(T("Utilidad est.", "Est. profit"), f"{moneda}{z['utilidad_p50']:,.0f}")
            _c3.metric("ROI", "—" if z.get("roi") is None else f"{z['roi']}x")
            st.caption(f"{T('Ventas', 'Sales')} ≈ {z['ventas_p50']:.0f} · "
                       f"{T('Clientes', 'Customers')} {z['clientes']:.0f} · "
                       f"{T('Penetración', 'Penetration')} {z['penetracion']}% · "
                       f"{T('Inversión', 'Investment')} {moneda}{z['inversion']:.0f}")

    try:
        import plotly.graph_objects as go
        fig = go.Figure(go.Bar(
            x=[z["nombre"] for z in zs], y=[z["utilidad_p50"] for z in zs],
            marker_color=[z["color"] for z in zs],
            text=[f"{moneda}{z['utilidad_p50']:,.0f}" for z in zs], textposition="outside",
        ))
        fig.update_layout(height=320, yaxis_title=T("Utilidad estimada", "Estimated profit"),
                          showlegend=False, margin=dict(t=20, b=20))
        st.plotly_chart(fig, use_container_width=True)
    except Exception:
        pass
    st.caption(T("🟢 conviene · 🟡 con cuidado · 🔴 pierde", "🟢 go · 🟡 careful · 🔴 loses"))


# Referencias de embudo por canal (aprox. del sector; se reemplazan al conectar Meta/GA4)
_EMBUDO_BENCH = {
    "Meta":   {"cpm": 6.0,  "ctr": 0.012},
    "Google": {"cpm": 25.0, "ctr": 0.035},
    "TikTok": {"cpm": 4.0,  "ctr": 0.010},
}


def _render_embudo_marketing(r, moneda, T):
    """Embudo de marketing: impresiones → clics → visitas → compras + CTR/CPC/CPA/ROAS.
    Las COMPRAS se anclan a la predicción del motor (p50); la parte alta del embudo
    se estima con referencias del sector por canal (hasta conectar Meta/GA4)."""
    gasto = float(r.get("gasto_total", 0) or 0)
    if gasto <= 0:
        return
    asign = r.get("asignacion") or {c: gasto / 3.0 for c in ("Meta", "Google", "TikTok")}
    precio = float(r.get("precio", 0) or 0)
    compras = max(float((r.get("ventas") or {}).get("p50", 0) or 0), 0.0)
    ingresos = float((r.get("ingresos") or {}).get("p50", compras * precio) or 0)

    impresiones = clics = 0.0
    for canal, g in asign.items():
        g = float(g or 0)
        b = _EMBUDO_BENCH.get(canal, {"cpm": 8.0, "ctr": 0.012})
        imp_c = (g / b["cpm"]) * 1000.0 if b["cpm"] > 0 else 0.0
        impresiones += imp_c
        clics += imp_c * b["ctr"]
    visitas = clics * 0.9  # algunos clics no llegan a cargar la página

    ctr = (clics / impresiones * 100.0) if impresiones > 0 else 0.0
    cpc = (gasto / clics) if clics > 0 else 0.0
    cpa = (gasto / compras) if compras > 0 else 0.0
    roas = (ingresos / gasto) if gasto > 0 else 0.0
    cvr = (compras / visitas * 100.0) if visitas > 0 else 0.0

    st.markdown("#### 🎯 " + T("Tu embudo de marketing", "Your marketing funnel"))
    st.caption(T("De cuánta gente te ve hasta cuántas compran. La parte alta es un estimado "
                 "del sector; las compras salen de la predicción del Gemelo. Conecta Meta/GA4 "
                 "para números exactos.",
                 "From how many see you to how many buy. The top is a sector estimate; purchases "
                 "come from the Twin's prediction. Connect Meta/GA4 for exact numbers."))
    try:
        import plotly.graph_objects as go
        fig = go.Figure(go.Funnel(
            y=[T("Impresiones", "Impressions"), T("Clics", "Clicks"),
               T("Visitas", "Visits"), T("Compras", "Purchases")],
            x=[round(impresiones), round(clics), round(visitas), round(compras)],
            textinfo="value+percent initial",
            marker={"color": ["#C4B5FD", "#A78BFA", "#8B5CF6", "#16A34A"]},
        ))
        fig.update_layout(height=320, margin=dict(t=10, b=10, l=10, r=10))
        st.plotly_chart(fig, use_container_width=True)
    except Exception:
        _cf = st.columns(4)
        _cf[0].metric(T("Impresiones", "Impressions"), f"{impresiones:,.0f}")
        _cf[1].metric(T("Clics", "Clicks"), f"{clics:,.0f}")
        _cf[2].metric(T("Visitas", "Visits"), f"{visitas:,.0f}")
        _cf[3].metric(T("Compras", "Purchases"), f"{compras:,.0f}")

    _m1, _m2, _m3, _m4, _m5 = st.columns(5)
    _m1.metric("CTR", f"{ctr:.2f}%")
    _m2.metric("CPC", f"{moneda}{cpc:,.2f}")
    _m3.metric("CPA", f"{moneda}{cpa:,.2f}")
    _m4.metric("ROAS", f"{roas:.1f}x")
    _m5.metric(T("Conv.", "Conv."), f"{cvr:.1f}%")

    _margen_u = precio - float(r.get("costo", 0) or 0)
    if ctr < 0.8 and impresiones > 0:
        _diag = T("Tu CTR está bajo: el anuncio no engancha. Prueba otro gancho o creativo.",
                  "Low CTR: the ad isn't hooking. Try another hook or creative.")
    elif cvr < 1.0 and visitas > 0:
        _diag = T("Llega gente pero pocos compran: revisa precio, oferta y tu página de destino.",
                  "Traffic comes but few buy: check price, offer and your landing page.")
    elif precio > 0 and cpa > _margen_u > 0:
        _diag = T("Tu costo por compra supera tu margen: baja el CPA o sube el precio/ticket.",
                  "Your cost per purchase beats your margin: lower CPA or raise price/ticket.")
    else:
        _diag = T("Embudo sano: el cuello de botella no es evidente. Escala con cuidado.",
                  "Healthy funnel: no obvious bottleneck. Scale carefully.")
    st.info("🐙 " + _diag)


def _tab_resultado(marca, moneda, T, generar_texto=None):
    r = st.session_state.get("gemelo_resultado")
    if not r:
        st.info(T("Aún no has simulado. Ve a la pestaña 🎛 Simular.", "No simulation yet. Go to the 🎛 Simulate tab."))
        return

    # ── Mapa de efectividad por zona (formato propio) ───────────────────────
    if r.get("tipo") == "zonas_mapa":
        _render_mapa_zonas(r, moneda, T)
        return

    v = r["ventas"]

    # ── Veredicto del árbitro (se deriva de los números → nunca contradice) ──
    _ver = r.get("veredicto")
    if _ver:
        _colores = {"hazlo": "#16A34A", "cuidado": "#D97706", "no": "#DC2626"}
        _col = _colores.get(_ver["nivel"], "#7C3AED")
        _roas_txt = (f" · ROAS {_ver['roas']}x" if _ver.get("roas") else "")
        st.markdown(
            f"""<div style="border:2px solid {_col};border-radius:14px;padding:14px 16px;margin-bottom:14px;">
            <div style="font-size:1.35rem;font-weight:800;color:{_col};">{_ver['icono']} {_ver['titulo']}{_roas_txt}</div>
            <div style="color:inherit;opacity:.85;margin-top:2px;">{_ver['razon']}</div></div>""",
            unsafe_allow_html=True,
        )

    # ── Meta inversa (goal-seek): titular con el gasto recomendado ──────────
    if r.get("tipo") == "meta":
        _obj = _num(r.get("objetivo"))
        _grec = _num(r.get("gasto_recomendado"))
        _tobj = r.get("tipo_objetivo", "utilidad")
        _obj_lbl = {"utilidad": T("ganar", "earn"), "ingresos": T("facturar", "bill"),
                    "ventas": T("vender", "sell")}.get(_tobj, T("lograr", "reach"))
        _unid = (T("unidades", "units") if _tobj == "ventas" else moneda)
        _obj_txt = f"{_obj:.0f} {_unid}" if _tobj == "ventas" else f"{moneda}{_obj:.0f}"
        _asig = r.get("asignacion", {}) or {}
        _asig_txt = " · ".join(f"{c} {moneda}{_num(g):.0f}" for c, g in _asig.items() if _num(g) > 0)
        if r.get("alcanzable"):
            st.markdown(
                f"""<div style="border:2px solid #16A34A;border-radius:14px;padding:14px 16px;margin-bottom:12px;">
                <div style="font-size:1.25rem;font-weight:800;color:#16A34A;">🎯 {T('Invierte', 'Invest')} ≈ {moneda}{_grec:.0f}</div>
                <div style="opacity:.85;margin-top:3px;">{T('para apuntar a', 'to aim to')} {_obj_lbl} {_obj_txt} {T('este mes', 'this month')}.</div></div>""",
                unsafe_allow_html=True)
        else:
            _max = _num(r.get("maximo"))
            _max_txt = f"{_max:.0f} {_unid}" if _tobj == "ventas" else f"{moneda}{_max:.0f}"
            st.markdown(
                f"""<div style="border:2px solid #D97706;border-radius:14px;padding:14px 16px;margin-bottom:12px;">
                <div style="font-size:1.2rem;font-weight:800;color:#D97706;">⚠️ {T('No llegas a', "You won't reach")} {_obj_txt}</div>
                <div style="opacity:.85;margin-top:3px;">{T('Con estos números, lo máximo realista es', 'With these numbers, the realistic max is')} ≈ {_max_txt} {T('invirtiendo', 'investing')} ≈ {moneda}{_grec:.0f}. {T('Para más, sube tu precio o mejora la conversión.', 'For more, raise your price or improve conversion.')}</div></div>""",
                unsafe_allow_html=True)
        if _asig_txt:
            st.caption("🧮 " + T("Reparto sugerido del gasto: ", "Suggested spend split: ") + _asig_txt)
        if _tobj == "utilidad" and r.get("utilidad_maxima") is not None:
            st.caption("💡 " + T(
                f"El punto más rentable es invertir ≈ {moneda}{_num(r.get('gasto_optimo')):.0f} "
                f"(ganancia máxima ≈ {moneda}{_num(r.get('utilidad_maxima')):.0f}).",
                f"The most profitable point is investing ≈ {moneda}{_num(r.get('gasto_optimo')):.0f} "
                f"(max profit ≈ {moneda}{_num(r.get('utilidad_maxima')):.0f})."))

    _es_camp = r.get("tipo") == "campana"
    if _es_camp:
        _titulo_pred = T("Predicción de la campaña", "Campaign prediction")
    elif r.get("periodo") == "mes":
        _titulo_pred = T("Predicción del próximo mes", "Next month prediction")
    else:
        _titulo_pred = T("Predicción de esta semana", "This week prediction")
    st.markdown("### " + _titulo_pred)
    _p10, _p50, _p90 = _num(v.get("p10")), _num(v.get("p50")), _num(v.get("p90"))
    _ing = _num((r.get("ingresos") or {}).get("p50"))
    _uti = _num((r.get("utilidad") or {}).get("p50"))
    _c1, _c2, _c3 = st.columns(3)
    _c1.metric(T("Pesimista", "Pessimistic"), f"{_p10:.0f}")
    _c2.metric(T("Más probable", "Most likely"), f"{_p50:.0f}", T("ventas", "sales"))
    _c3.metric(T("Optimista", "Optimistic"), f"{_p90:.0f}")
    st.markdown(f"**{T('Rango de ventas', 'Sales range')}: {_p10:.0f} – {_p90:.0f}**")
    # ── UTILIDAD AL FRENTE: vender más no siempre es ganar más ──────────────
    _col_u = "#16A34A" if _uti >= 0 else "#DC2626"
    st.markdown(
        f"""<div style="background:{_col_u}18;border-left:4px solid {_col_u};border-radius:8px;
        padding:10px 14px;margin:8px 0;">
        <span style="font-size:.8rem;opacity:.8;">{T('Lo que de verdad te queda (utilidad probable)', 'What you actually keep (likely profit)')}</span><br>
        <span style="font-size:1.6rem;font-weight:800;color:{_col_u};">{moneda}{_uti:,.0f}</span>
        <span style="opacity:.7;"> · {T('ingresos', 'revenue')} {moneda}{_ing:,.0f}</span></div>""",
        unsafe_allow_html=True)
    # ── Punto de equilibrio: ¿cuánto vender para no perder? ─────────────────
    _pe_precio, _pe_costo, _pe_gasto = _num(r.get("precio")), _num(r.get("costo")), _num(r.get("gasto_total"))
    if _pe_precio > 0 and _pe_gasto > 0:
        _pe, _pe_err = G.punto_equilibrio(_pe_precio, _pe_costo, _pe_gasto)
        if _pe and not _pe_err:
            st.caption("⚖️ " + T(
                f"Punto de equilibrio: necesitas vender ~{_pe['unidades_enteras']} para cubrir el gasto (no perder).",
                f"Break-even: you need to sell ~{_pe['unidades_enteras']} to cover costs (not lose)."))
    # ── Confianza + MARGEN de la predicción (qué tan certero es, claro) ──────
    _mid = (_p10 + _p90) / 2.0
    _margen = ((_p90 - _p10) / (2.0 * _mid) * 100.0) if _mid > 0 else 0.0
    _conf_map = {
        "datos":     ("🟢", "#16A34A", T("ALTA", "HIGH"),
                      T("basada en TUS datos reales", "based on YOUR real data")),
        "benchmark": ("🟡", "#D97706", T("MEDIA", "MEDIUM"),
                      T("estimado del sector — aún sin tus datos", "sector estimate — no data from you yet")),
        "supuestos": ("🟠", "#EA580C", T("BAJA", "LOW"),
                      T("por supuestos tuyos", "based on your assumptions")),
    }
    _ci, _cc, _cn, _cd = _conf_map.get(r.get("fuente", "datos"), _conf_map["datos"])
    _sube = (T("Ya usa tus datos; con más meses afina aún más.",
               "Already uses your data; more months sharpen it.")
             if r.get("fuente") == "datos" else
             T("Carga 2-3 meses de ventas reales en 📥 Mis datos y el margen se angosta.",
               "Load 2-3 months of real sales in 📥 My data and the margin narrows."))
    st.markdown(
        f"""<div style="background:{_cc}14;border-left:4px solid {_cc};border-radius:8px;
        padding:10px 14px;margin:8px 0;">
        <span style="font-weight:700;color:{_cc};">{_ci} {T('Confianza', 'Confidence')}: {_cn}</span>
        <span style="opacity:.75;"> · {_cd}</span><br>
        <span style="font-size:.9rem;">{T('Margen de la predicción', 'Prediction margin')}:
        <b>±{_margen:.0f}%</b> — {_sube}</span></div>""",
        unsafe_allow_html=True)
    if _es_camp:
        _mf = r.get("mult_fuente", "benchmark")
        _origen = T("tus propias campañas", "your own campaigns") if _mf == "datos" \
            else T("un estimado del sector", "a sector estimate")
        st.caption(f"🔥 " + T(
            f"Modo campaña: multiplica un mes normal por **{r.get('multiplicador', '?')}x** "
            f"(de {_origen}). El rango es ancho porque las campañas son más impredecibles.",
            f"Campaign mode: multiplies a normal month by **{r.get('multiplicador', '?')}x** "
            f"(from {_origen}). The range is wide because campaigns are less predictable."))
        if _mf == "benchmark":
            st.caption("👉 " + T("Marca tus campañas pasadas en 📥 Mis datos para afinar TU multiplicador real.",
                                 "Tag your past campaigns in 📥 My data to sharpen YOUR real multiplier."))
    if r.get("distrito"):
        st.caption("📍 " + f"{r.get('ciudad', '')} · {r['distrito']}".strip(" ·"))

    # Gráfico de escenarios
    try:
        import plotly.graph_objects as go
        fig = go.Figure(go.Bar(
            x=[T("Pesimista", "Pessimistic"), T("Base", "Base"), T("Optimista", "Optimistic")],
            y=[v["p10"], v["p50"], v["p90"]],
            marker_color=["#F97316", "#7C3AED", "#16A34A"],
            text=[f"{v['p10']:.0f}", f"{v['p50']:.0f}", f"{v['p90']:.0f}"], textposition="outside",
        ))
        fig.update_layout(height=320, yaxis_title=T("Ventas", "Sales"), showlegend=False,
                          margin=dict(t=20, b=20))
        st.plotly_chart(fig, use_container_width=True)
    except Exception:
        st.bar_chart({"ventas": [v["p10"], v["p50"], v["p90"]]})

    # Reparto recomendado (solo decisión de presupuesto)
    if r.get("asignacion"):
        st.markdown(f"#### 🎯 {T('Reparto recomendado del presupuesto', 'Recommended budget split')}")
        _cols = st.columns(len(r["asignacion"]))
        for _col, (canal, g) in zip(_cols, r["asignacion"].items()):
            _col.metric(canal, f"{moneda}{g:.0f}")

    # Embudo de marketing (presupuesto y campaña: hay gasto repartible)
    if r.get("tipo") in ("presupuesto", "campana"):
        _render_embudo_marketing(r, moneda, T)

    # Comparación de precio (solo decisión de precio)
    _comp = r.get("comparacion")
    if _comp:
        def _n(x):
            try:
                return float(x)
            except (TypeError, ValueError):
                return 0.0
        st.markdown(f"#### 🏷 {T('Precio actual vs nuevo', 'Current vs new price')}")
        _pa, _pb = st.columns(2)
        _pa.metric(f"{moneda}{_n(r.get('precio_actual')):.0f} " + T("(actual)", "(current)"),
                   f"{_n(_comp.get('ventas_actual')):.0f} " + T("ventas", "sales"),
                   f"{moneda}{_n(_comp.get('utilidad_actual')):.0f} " + T("utilidad", "profit"))
        _pb.metric(f"{moneda}{_n(r.get('precio_nuevo')):.0f} " + T("(nuevo)", "(new)"),
                   f"{_n(_comp.get('ventas_nueva')):.0f} " + T("ventas", "sales"),
                   f"{moneda}{_n(_comp.get('utilidad_nueva')):.0f}",
                   delta=f"{_n(_comp.get('mejora')):+.0f} " + T("utilidad", "profit"))

    # Proyección 6/12 meses (si mantiene el ritmo)
    _proy = r.get("proyeccion")
    if _proy:
        st.markdown(f"#### 📆 {T('Proyección si mantienes el ritmo', 'Projection if you keep this pace')}")
        _pc1, _pc2 = st.columns(2)
        _pc1.metric(T("Ingresos 6 meses", "Revenue 6 months"), f"{moneda}{_proy['6m']['ingresos']:,.0f}")
        _pc2.metric(T("Ingresos 12 meses", "Revenue 12 months"), f"{moneda}{_proy['12m']['ingresos']:,.0f}")
        st.caption(T("Estimación lineal del caso probable — no es una promesa.",
                     "Linear estimate of the likely case — not a promise."))

    # Explicación IA — A PEDIDO (el número y la tarjeta son gratis; esto cuesta
    # 1 crédito). Así un uso viral gratis no dispara el costo de IA.
    _cobrar = st.session_state.get("_gemelo_cobrar_fn")
    if generar_texto:
        st.markdown("#### 🧠 " + T("Qué significa", "What it means"))
        if r.get("explicacion"):
            st.markdown(r["explicacion"])
        else:
            if st.button("🧠 " + T("Explícame este resultado (1 crédito)", "Explain this result (1 credit)"),
                         key="gemelo_explicar_btn", use_container_width=True):
                if (_cobrar(1) if callable(_cobrar) else True):
                    with st.spinner(T("Analizando...", "Analyzing...")):
                        r["explicacion"] = _explicar_ia(generar_texto, r, marca, moneda, T)
                    st.session_state["gemelo_resultado"] = r
                    st.rerun()
            st.caption(T("El número y el rango son gratis. La explicación con IA cuesta 1 crédito.",
                         "The number and range are free. The AI explanation costs 1 credit."))

    # ✍️ Del plan a la acción (Etapa 2): el Gemelo crea el contenido del plan
    if generar_texto and r.get("tipo") in ("presupuesto", "campana"):
        st.divider()
        st.markdown("#### ✍️ " + T("Del plan a la acción", "From plan to action"))
        st.caption(T("El Gemelo ya decidió el reparto; ahora te crea el contenido listo para publicar en cada canal.",
                     "The Twin already decided the split; now it writes ready-to-publish content for each channel."))
        _cont_plan = r.get("contenido_plan")
        if _cont_plan:
            st.markdown(_cont_plan)
            _btn_cont = st.button("🔄 " + T("Generar otra versión (2 créditos)", "Generate another version (2 credits)"),
                                  key="gemelo_contenido_regen", use_container_width=True)
        else:
            _btn_cont = st.button("✍️ " + T("Crear el contenido de este plan (2 créditos)", "Create this plan's content (2 credits)"),
                                  key="gemelo_contenido_btn", use_container_width=True)
            st.caption(T("Anuncios para Meta, Google y TikTok según tu plan — listos para copiar y pegar.",
                         "Ads for Meta, Google and TikTok per your plan — ready to copy and paste."))
        if _btn_cont:
            if (_cobrar(2) if callable(_cobrar) else True):
                with st.spinner(T("Creando contenido...", "Creating content...")):
                    r["contenido_plan"] = _crear_contenido_plan(generar_texto, r, marca, moneda, T)
                st.session_state["gemelo_resultado"] = r
                st.rerun()

    # 👥 Opinión del equipo (agentes-persona, a pedido; cuesta 2 créditos)
    if generar_texto:
        st.divider()
        st.markdown("#### 👥 " + T("Qué opina tu equipo", "What your team thinks"))
        st.caption("🤖 " + T("Son opiniones SIMULADAS con IA (personajes), no una encuesta a personas reales. "
                             "Sirven para anticipar reacciones, no como dato validado.",
                             "These are AI-SIMULATED opinions (characters), not a survey of real people. "
                             "Useful to anticipate reactions, not as validated data."))
        _ops = st.session_state.get("gemelo_personas")
        if st.button("🗣 " + T("Pedir opinión (comprador · competidor · mercado) — 2 créditos",
                               "Ask the team (buyer · competitor · market) — 2 credits"),
                     key="gemelo_personas_btn", use_container_width=True):
            if (_cobrar(2) if callable(_cobrar) else True):
                with st.spinner(T("Consultando a tu equipo...", "Asking your team...")):
                    _ops = GP.opiniones_equipo(generar_texto, r, marca, r.get("sector", ""),
                                               moneda, r.get("ciudad", ""), r.get("distrito", ""))
                    st.session_state["gemelo_personas"] = _ops
        if _ops:
            _personas_meta = [("comprador", "🛒", T("Comprador", "Buyer")),
                              ("competidor", "⚔️", T("Competidor", "Competitor")),
                              ("mercado", "📊", T("Mercado", "Market"))]
            for _k, _emoji, _lbl in _personas_meta:
                _op = (_ops or {}).get(_k, "")
                if _op:
                    with st.container(border=True):
                        st.markdown(f"**{_emoji} {_lbl}**")
                        st.write(_op)

    # 📲 Tarjeta compartible (gancho viral) — prominente y honesta según veredicto
    st.divider()
    st.markdown("#### 📲 " + T("Comparte tu predicción", "Share your forecast"))
    _en_card = _en_lang()
    png, err = GC.generar_tarjeta(marca, _p10, _p90, r.get("semana", ""),
                                  moneda=moneda, ingresos_p50=_ing,
                                  veredicto=_ver, periodo=r.get("periodo", "semana"), en=_en_card)
    if png:
        _cimg, _cbtn = st.columns([1, 1])
        with _cimg:
            st.image(png, use_container_width=True)
        with _cbtn:
            st.markdown(T("Descárgala y compártela en WhatsApp, Instagram o tus estados. "
                          "Cada vez que la compartes, más gente descubre Tentakul. 🐙",
                          "Download it and share on WhatsApp, Instagram or your stories. "
                          "Every share helps more people discover Tentakul. 🐙"))
            st.download_button("📲 " + T("Descargar para compartir", "Download to share"),
                               data=png, file_name="gemelo_tentakul.png", mime="image/png",
                               key="gemelo_card_dl", use_container_width=True)
            # 🔗 Mensaje listo para pegar CON tu link de referido (invita y gana)
            _ref_link = st.session_state.get("_gemelo_ref_link", "")
            if _ref_link:
                _msg = T("🔮 Mira lo que mi Gemelo Digital predijo para mi negocio. Pruébalo gratis: ",
                         "🔮 Look at what my Digital Twin predicted for my business. Try it free: ") + _ref_link
                st.caption("💬 " + T("Copia este mensaje y pégalo junto con la imagen "
                                     "(si alguien entra por tu link y crea su cuenta, ambos ganan créditos):",
                                     "Copy this message and paste it with the image "
                                     "(if someone joins with your link and signs up, you both get credits):"))
                st.code(_msg, language=None)
    else:
        st.caption(T("No se pudo generar la tarjeta: ", "Could not generate the card: ") + str(err))


def _tab_historial(supabase, user_email, moneda, T, log):
    filas = _cargar_simulaciones(supabase, user_email, log)
    if not filas:
        st.info(T("Aún no hay simulaciones guardadas.", "No saved simulations yet."))
        return
    import pandas as pd

    _rows = []
    _precisiones = []
    for f in filas:
        try:
            res = f.get("resultado_json")
            res = json.loads(res) if isinstance(res, str) else (res or {})
            v = res.get("ventas", {})
            real = f.get("ventas_reales_posterior")
            prec = None
            if real is not None:
                prec = G.precision(v.get("p10", 0), v.get("p90", 0), real)
                _precisiones.append(prec)
            _rows.append({
                T("Fecha", "Date"): f.get("fecha_sim", ""),
                T("Rango predicho", "Predicted range"): f"{v.get('p10', 0):.0f}–{v.get('p90', 0):.0f}",
                T("Venta real", "Actual sales"): "—" if real is None else f"{float(real):.0f}",
                T("Precisión", "Accuracy"): "—" if prec is None else f"{prec:.0f}%",
            })
        except Exception:
            log("historial_fila")
    st.dataframe(_rows, use_container_width=True, hide_index=True)
    if _precisiones:
        st.metric(T("Precisión acumulada", "Cumulative accuracy"),
                  f"{sum(_precisiones) / len(_precisiones):.0f}%")
    else:
        st.caption(T("Registra tus ventas reales para medir la precisión del Gemelo.",
                     "Log your actual sales to measure the Twin's accuracy."))


# ──────────────────────────────────────────────────────────────────────────
# IA (explicación) — recibe números del motor y los traduce a palabras
# ──────────────────────────────────────────────────────────────────────────
_DECISION_TXT = {
    "presupuesto": "cuánto invertir en ads y cómo repartirlo",
    "campana": "cuánto venderás en un periodo de campaña (Cyber, Black, Navidad)",
    "precio": "si subir o bajar el precio",
    "producto": "si lanzar un producto nuevo",
    "zona": "si abrir en otra zona/distrito",
}


def _explicar_ia(generar_texto, r, marca, moneda, T):
    """La IA SOLO explica los números que ya calculó el motor (nunca inventa)."""
    def _n(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return 0.0

    v, ing, ut = r["ventas"], r["ingresos"], r["utilidad"]
    ver = r.get("veredicto", {})
    tipo = r.get("tipo", "presupuesto")
    _extra = ""
    if r.get("asignacion"):
        _extra = "- Reparto recomendado: " + ", ".join(f"{c}: {moneda}{_n(g):.0f}" for c, g in r["asignacion"].items()) + "\n"
    elif r.get("comparacion"):
        _c = r["comparacion"]
        _extra = (f"- Precio actual {moneda}{_n(r.get('precio_actual')):.0f} da utilidad {moneda}{_n(_c.get('utilidad_actual')):.0f}; "
                  f"precio nuevo {moneda}{_n(r.get('precio_nuevo')):.0f} da {moneda}{_n(_c.get('utilidad_nueva')):.0f} "
                  f"(cambio {_n(_c.get('mejora')):+.0f}).\n")
    _zona = (r.get("distrito") or r.get("ciudad") or "").strip()
    if _zona:
        _extra += (f"- Zona/distrito indicado por el usuario: {_zona}. (No tenemos datos reales de esa "
                   "zona; es un estimado por supuestos. NO inventes datos de esa zona, solo nómbrala.)\n")
    # La IA DEBE saber en qué fecha estamos (si no, sugiere campañas que ya pasaron).
    _mes_es = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
               "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    _hoy = datetime.now()
    _fecha_txt = f"{_hoy.day} de {_mes_es[_hoy.month - 1]} de {_hoy.year}"
    prompt = (
        "Eres un analista de negocio. Explica en español simple, en MÁXIMO 150 palabras, "
        "este resultado de una simulación. NO inventes números ni nombres: usa SOLO estos.\n"
        f"- HOY es {_fecha_txt} (estamos en {_mes_es[_hoy.month - 1]}). Esta es la fecha ACTUAL.\n"
        f"- Marca: {marca}\n"
        f"- Decisión analizada: {_DECISION_TXT.get(tipo, tipo)}\n"
        f"- Veredicto del motor: {ver.get('icono', '')} {ver.get('titulo', '')} ({ver.get('razon', '')})\n"
        f"- Ventas estimadas: entre {v['p10']:.0f} y {v['p90']:.0f} (más probable {v['p50']:.0f})\n"
        f"- Ingresos (probable): {moneda}{ing['p50']:.0f} · Utilidad (probable): {moneda}{ut['p50']:.0f}\n"
        f"{_extra}\n"
        "Formato EXACTO (sin encabezados markdown):\n"
        "1) Una frase que explique el veredicto y el rango en lenguaje de dueño de negocio.\n"
        "2) Una frase con el porqué (qué mueve el resultado).\n"
        "3) UNA acción concreta para los próximos días.\n"
        "REGLA DE FECHA: solo menciona campañas o temporadas que vienen DESPUÉS de hoy "
        "(ej. las próximas según el calendario). NUNCA sugieras aprovechar una fecha o campaña "
        "que YA PASÓ este año. Directo y honesto; si el veredicto es ⚠️ o ❌, dilo claro."
    )
    try:
        out = generar_texto(prompt, max_out=1200, temperatura=0.3)
        return out or ""
    except Exception:
        return ""


_CANAL_FMT = {
    "Meta": "Anuncio para Facebook/Instagram: 1 gancho (primera línea potente), 3-4 líneas de copy que vende y un CTA claro.",
    "Google": "Anuncio de búsqueda de Google: 3 títulos (máx 30 caracteres c/u) y 2 descripciones (máx 90 c/u).",
    "TikTok": "Idea de video corto para TikTok/Reels: gancho de 3 segundos + guion de 20-30 seg en viñetas.",
}


def _crear_contenido_plan(generar_texto, r, marca, moneda, T):
    """Etapa 2 del Gemelo: convierte el PLAN recomendado en contenido LISTO PARA
    PUBLICAR, por cada canal con presupuesto. El motor ya decidió; la IA redacta."""
    def _n(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return 0.0

    asign = r.get("asignacion") or {}
    activos = [(c, _n(g)) for c, g in asign.items() if _n(g) > 0]
    if not activos:
        _gt = _n(r.get("gasto_total")) or 300.0
        activos = [("Meta", _gt / 2.0), ("Google", _gt / 2.0)]
    precio = _n(r.get("precio"))
    sector = r.get("sector", "")
    ver = r.get("veredicto", {})
    _bloques = "\n".join(
        f"- {c} (presupuesto {moneda}{g:.0f}/sem): {_CANAL_FMT.get(c, 'Anuncio breve con gancho, copy y CTA.')}"
        for c, g in activos)
    _mes_es = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
               "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    _hoy = datetime.now()
    prompt = (
        "Eres un copywriter de performance marketing. Crea CONTENIDO LISTO PARA PUBLICAR "
        "a partir de este plan ya decidido. Español claro, orientado a vender. NO inventes "
        "precios ni datos: usa SOLO los dados.\n"
        f"- HOY: {_hoy.day} de {_mes_es[_hoy.month - 1]} de {_hoy.year}.\n"
        f"- Marca/negocio: {marca or 'el negocio'} · Sector: {sector or 'general'}\n"
        f"- Precio de referencia: {moneda}{precio:.0f}\n"
        f"- Veredicto del Gemelo: {ver.get('titulo', '')} ({ver.get('razon', '')})\n"
        "Crea, para CADA canal, el contenido en su formato:\n"
        f"{_bloques}\n\n"
        "Formato de salida en markdown: un encabezado '### <Canal>' por canal y debajo su "
        "contenido. Al final una línea '**Ritmo sugerido:**' con cada cuánto publicar. "
        "Nada de explicaciones largas: solo el contenido listo para copiar y pegar. "
        "Solo menciona fechas/temporadas que vengan DESPUÉS de hoy."
    )
    try:
        return generar_texto(prompt, max_out=1600, temperatura=0.6) or ""
    except Exception:
        return ""


# ──────────────────────────────────────────────────────────────────────────
# PERSISTENCIA (Supabase) — degrada con elegancia si no hay tablas/cliente
# ──────────────────────────────────────────────────────────────────────────
def _cargar_datos(supabase, email, log):
    if not supabase:
        return []
    try:
        r = supabase.table("gemelo_datos").select("*").eq("user_id", email) \
            .order("fecha").execute()
        filas = []
        for row in (r.data or []):
            filas.append({"Semana": row.get("fecha", ""),
                          "Gasto Meta": float(row.get("gasto_meta", 0) or 0),
                          "Gasto Google": float(row.get("gasto_google", 0) or 0),
                          "Gasto TikTok": float(row.get("gasto_tiktok", 0) or 0),
                          "Ventas": float(row.get("ventas", 0) or 0),
                          "Precio": float(row.get("precio", 0) or 0),
                          "Costo": float(row.get("costo", 0) or 0),
                          "Campaña": bool(row.get("campana", False))})
        return filas
    except Exception:
        log("gemelo_cargar_datos")
        return []


def _guardar_datos(supabase, email, df, log):
    if not supabase:
        return
    try:
        payload = []
        for _, row in df.iterrows():
            payload.append({"user_id": email, "fecha": str(row.get("Semana", "")),
                            "gasto_meta": float(row.get("Gasto Meta", 0) or 0),
                            "gasto_google": float(row.get("Gasto Google", 0) or 0),
                            "gasto_tiktok": float(row.get("Gasto TikTok", 0) or 0),
                            "ventas": float(row.get("Ventas", 0) or 0),
                            "precio": float(row.get("Precio", 0) or 0),
                            "costo": float(row.get("Costo", 0) or 0),
                            "campana": bool(row.get("Campaña", False))})
        supabase.table("gemelo_datos").delete().eq("user_id", email).execute()
        if payload:
            try:
                supabase.table("gemelo_datos").insert(payload).execute()
            except Exception:
                # BD sin la columna 'campana' (tabla vieja): reintenta sin ella
                log("gemelo_guardar_datos_sin_campana")
                for p in payload:
                    p.pop("campana", None)
                supabase.table("gemelo_datos").insert(payload).execute()
    except Exception:
        log("gemelo_guardar_datos")


def _guardar_simulacion(supabase, email, resultado, log):
    if not supabase:
        return
    try:
        supabase.table("gemelo_simulaciones").insert({
            "user_id": email,
            "fecha_sim": resultado.get("fecha", ""),
            "parametros_json": json.dumps({"tipo": resultado.get("tipo", ""),
                                           "precio": resultado.get("precio", 0),
                                           "costo": resultado.get("costo", 0),
                                           "fuente": resultado.get("fuente", ""),
                                           "distrito": resultado.get("distrito", "")}),
            "resultado_json": json.dumps({"ventas": resultado.get("ventas", {}),
                                          "ingresos": resultado.get("ingresos", {}),
                                          "utilidad": resultado.get("utilidad", {}),
                                          "veredicto": resultado.get("veredicto", {}),
                                          "asignacion": resultado.get("asignacion", {})}),
        }).execute()
    except Exception:
        log("gemelo_guardar_sim")


def _cargar_simulaciones(supabase, email, log):
    if not supabase:
        return []
    try:
        r = supabase.table("gemelo_simulaciones").select("*").eq("user_id", email) \
            .order("fecha_sim", desc=True).limit(30).execute()
        return r.data or []
    except Exception:
        log("gemelo_cargar_sim")
        return []
