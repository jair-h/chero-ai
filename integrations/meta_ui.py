"""UI de la integración Meta Ads para la app Streamlit.

Toda la UI vive aquí (no en app.py) para poder probarla por separado. app.py
solo llama a handle_callback(...) una vez arriba y a render(...) en la sección
de Integraciones. El backend está en integrations/meta_ads.py.

El token de Meta se guarda en la tabla `integraciones` (tipo="meta_ads"),
igual que Google Analytics guarda el suyo.
"""
from __future__ import annotations

from integrations import meta_ads as _meta

_TIPO = "meta_ads"


def handle_callback(st, supabase, secrets):
    """Procesa el redirect de Meta (?code=&state=tentaklmeta|<email>).

    Guarda el token como pendiente (activo=False); la cuenta de ads se elige
    luego en Integraciones. Seguro de llamar siempre: si no aplica, no hace nada.
    """
    try:
        _code = st.query_params.get("code")
        _state = st.query_params.get("state") or ""
    except Exception:
        return
    if not (_code and _state.startswith("tentaklmeta|") and supabase):
        return
    _email = _state.split("|", 1)[1].strip().lower()
    _token, _err = _meta.exchange_code(secrets, _code)
    if _token and not _err and _email:
        try:
            supabase.table("integraciones").upsert({
                "user_email": _email,
                "tipo": _TIPO,
                "account_id": "",
                "access_token": _token,
                "activo": False,
            }, on_conflict="user_email,tipo").execute()
            st.session_state["meta_oauth_recien"] = True
        except Exception:
            pass
    for _k in ("code", "state", "scope", "authuser", "prompt", "granted_scopes", "denied_scopes"):
        try:
            del st.query_params[_k]
        except Exception:
            pass


def _record(supabase, email):
    try:
        _r = (supabase.table("integraciones").select("*")
              .eq("user_email", email).eq("tipo", _TIPO).limit(1).execute())
        return (_r.data or [None])[0]
    except Exception:
        return None


def render(st, supabase, secrets, email, is_en=False):
    """Dibuja la sección de Meta Ads en Integraciones."""
    st.markdown("---")
    st.markdown("### 📣 Meta Ads (Facebook / Instagram)")

    if not _meta.oauth_configurado(secrets):
        st.info("📣 Conecta Meta Ads para que el Gemelo lea tu gasto real y tu ROAS, y autollene la inversión."
                if not is_en else
                "📣 Connect Meta Ads so the Twin reads your real spend and ROAS and auto-fills your investment.")
        st.warning("⚙ El acceso con Meta aún no está configurado en esta instancia. "
                   "Falta agregar META_APP_ID / META_APP_SECRET / META_OAUTH_REDIRECT_URI en los secrets."
                   if not is_en else
                   "⚙ Meta access isn't configured yet. Add META_APP_ID / META_APP_SECRET / META_OAUTH_REDIRECT_URI to secrets.")
        return

    _rec = _record(supabase, email) if supabase else None
    _token = (_rec or {}).get("access_token", "") if _rec else ""

    # ── No conectado ────────────────────────────────────────────────────────
    if not _token:
        st.info("📣 Conecta Meta Ads para traer tu gasto real y tu ROAS al Gemelo."
                if not is_en else
                "📣 Connect Meta Ads to bring your real spend and ROAS into the Twin.")
        _url = _meta.build_auth_url(secrets, state=f"tentaklmeta|{email}")
        st.link_button("🔗 Conectar con Meta" if not is_en else "🔗 Connect with Meta", _url)
        st.caption("Inicia sesión con Facebook y autoriza la lectura de tus ads. Luego vuelve y pulsa Actualizar."
                   if not is_en else
                   "Sign in with Facebook and allow read access to your ads. Then come back and press Refresh.")
        if st.button("🔄 Ya autoricé — actualizar" if not is_en else "🔄 I authorized — refresh", key="meta_oauth_refresh"):
            st.rerun()
        return

    # ── Conectado pero sin cuenta elegida → elegir cuenta ───────────────────
    if not (_rec or {}).get("activo") or not (_rec or {}).get("account_id"):
        st.success("✅ Conectado con Meta. Elige tu cuenta publicitaria:" if not is_en
                   else "✅ Connected with Meta. Pick your ad account:")
        _cuentas, _cerr = _meta.listar_cuentas_ads(_token)
        if _cerr:
            st.error(_cerr)
        elif not _cuentas:
            st.warning("No encontramos cuentas publicitarias en tu Meta." if not is_en
                       else "No ad accounts found in your Meta.")
        else:
            _labels = [f"{c['nombre']} ({c['id']} · {c['moneda']})" for c in _cuentas]
            _sel = st.selectbox("Cuenta:" if not is_en else "Account:", _labels, key="meta_acc_pick")
            _acc = _cuentas[_labels.index(_sel)]["id"]
            if st.button("✅ Usar esta cuenta" if not is_en else "✅ Use this account", key="meta_acc_ok"):
                try:
                    (supabase.table("integraciones").update({"account_id": _acc, "activo": True})
                     .eq("user_email", email).eq("tipo", _TIPO).execute())
                    st.success("✅ Conectado." if not is_en else "✅ Connected.")
                    st.rerun()
                except Exception as _e:
                    st.error(str(_e))
        if st.button("🔌 Cancelar conexión" if not is_en else "🔌 Cancel connection", key="meta_cancel"):
            try:
                (supabase.table("integraciones").delete()
                 .eq("user_email", email).eq("tipo", _TIPO).execute())
                st.rerun()
            except Exception:
                pass
        return

    # ── Conectado y con cuenta → mostrar gasto/ROAS ─────────────────────────
    _acc = _rec.get("account_id", "")
    st.success((f"✅ Meta conectado · cuenta {_acc}" if not is_en else f"✅ Meta connected · account {_acc}"))
    _c1, _c2 = st.columns([1, 1])
    if _c1.button("📊 Ver mi gasto y ROAS" if not is_en else "📊 See my spend and ROAS", key="meta_ver"):
        with st.spinner("Leyendo tus campañas…" if not is_en else "Reading your campaigns…"):
            _filas, _ferr = _meta.fetch_ad_spend_by_month(_acc, _token, meses=6)
        if _ferr:
            st.error(_ferr)
        elif not _filas:
            st.info("Meta respondió, pero no hay gasto en el periodo." if not is_en
                    else "Meta responded, but there's no spend in the period.")
        else:
            st.dataframe(
                [{"Mes" if not is_en else "Month": f["mes"],
                  "Gasto" if not is_en else "Spend": f["gasto"],
                  "ROAS": f["roas"]} for f in _filas],
                use_container_width=True, hide_index=True)
            st.caption("Este gasto real puede autollenar la inversión del Gemelo." if not is_en
                       else "This real spend can auto-fill the Twin's investment.")
    if _c2.button("🔌 Desconectar Meta" if not is_en else "🔌 Disconnect Meta", key="meta_disc"):
        try:
            (supabase.table("integraciones").delete()
             .eq("user_email", email).eq("tipo", _TIPO).execute())
            st.success("Desconectado." if not is_en else "Disconnected.")
            st.rerun()
        except Exception as _e:
            st.error(str(_e))
