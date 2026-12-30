"""Checklist guiado de primeros pasos (centro de inicio).

Muestra los pasos con un cuadrito AZUL: ✓ cuando el paso está hecho, o el
número cuando falta. app.py arma la lista `pasos` (ya traducida) con el estado
real y llama a render(). Toda la parte visual vive aquí para poder probarla.
"""

_AZUL = "#2563EB"


def render(st, pasos, titulo="🚀 Primeros pasos", completo_txt="🎉 ¡Listo! Ya configuraste lo esencial."):
    """pasos: lista de dicts {titulo, desc, hecho(bool)}.

    Dibuja cada paso con un cuadrado azul (✓ si está hecho, número si falta).
    """
    if not pasos:
        return
    _hechos = sum(1 for p in pasos if p.get("hecho"))
    st.markdown(f"#### {titulo} ({_hechos}/{len(pasos)})")

    _partes = ['<div style="display:flex;flex-direction:column;gap:12px;margin:6px 0 4px;">']
    for _i, _p in enumerate(pasos, 1):
        _hecho = bool(_p.get("hecho"))
        if _hecho:
            _caja = (f'<div style="min-width:28px;height:28px;border-radius:8px;'
                     f'background:{_AZUL};color:#fff;display:flex;align-items:center;'
                     f'justify-content:center;font-weight:800;font-size:16px;">✓</div>')
            _ttl = f'<div style="font-weight:700;text-decoration:line-through;opacity:.55;">{_p.get("titulo","")}</div>'
        else:
            _caja = (f'<div style="min-width:28px;height:28px;border-radius:8px;'
                     f'background:transparent;border:2px solid {_AZUL};color:{_AZUL};'
                     f'display:flex;align-items:center;justify-content:center;font-weight:800;font-size:15px;">{_i}</div>')
            _ttl = f'<div style="font-weight:700;">{_p.get("titulo","")}</div>'
        _desc = f'<div style="font-size:.85rem;opacity:.75;margin-top:1px;">{_p.get("desc","")}</div>'
        _partes.append(
            f'<div style="display:flex;gap:12px;align-items:flex-start;">{_caja}'
            f'<div>{_ttl}{_desc}</div></div>')
    _partes.append('</div>')
    st.markdown("".join(_partes), unsafe_allow_html=True)

    if _hechos >= len(pasos):
        st.success(completo_txt)
