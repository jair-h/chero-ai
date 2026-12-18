"""Tests de humo del código nuevo (sin red real, sin credenciales, sin Streamlit).

Corre con:  python tests/test_tentakl.py
Mockea `requests` dentro de los módulos para validar el camino crítico:
GA4 (OAuth + parsing), conectores de tienda y la capa de agentes.
"""
import os
import sys
import time

# Permite importar los paquetes del repo al correr desde /tests o raíz
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from integrations import analytics as A
from integrations import stores as S
from integrations import meta_ads as MA
from integrations import search_console as SC
from integrations import seo as SEO
from core import agents as AG
from core import context as CX
from core import gemelo as GM
from core import gemelo_card as GMC
from core import gemelo_personas as GMP

_fallos = []


def check(cond, msg):
    if cond:
        print(f"  ✓ {msg}")
    else:
        print(f"  ✗ FALLO: {msg}")
        _fallos.append(msg)


# ── Fakes de red ───────────────────────────────────────────────────────────
class FakeResp:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json = json_data or {}
        self.text = text

    def json(self):
        return self._json


class FakeRequests:
    """Enruta get/post según la URL con respuestas configurables."""
    def __init__(self, router):
        self._router = router

    def get(self, url, **kw):
        return self._router("GET", url, kw)

    def post(self, url, **kw):
        return self._router("POST", url, kw)


SECRETS = {
    "GOOGLE_OAUTH_CLIENT_ID": "cid.apps.googleusercontent.com",
    "GOOGLE_OAUTH_CLIENT_SECRET": "secret",
    "GOOGLE_OAUTH_REDIRECT_URI": "https://tentakl.streamlit.app/",
}


# ── 1) OAuth helpers ─────────────────────────────────────────────────────
def test_oauth_helpers():
    print("\n[1] OAuth helpers")
    check(A.oauth_configurado(SECRETS) is True, "oauth_configurado True con credenciales")
    check(A.oauth_configurado({}) is False, "oauth_configurado False sin credenciales")

    url = A.build_auth_url(SECRETS, state="tentaklga|jair@x.com")
    check("client_id=cid" in url, "auth URL lleva client_id")
    check("analytics.readonly" in url, "auth URL lleva scope analytics.readonly")
    check("access_type=offline" in url, "auth URL pide offline (refresh token)")
    check("state=tentaklga" in url, "auth URL lleva el state")

    # serializar/parsear
    bundle = {"access_token": "AT", "refresh_token": "RT", "expiry": time.time() + 1000}
    s = A.serializar_bundle(bundle)
    check(A.parsear_token_guardado(s)["access_token"] == "AT", "bundle round-trip JSON")
    check(A.parsear_token_guardado("AIzaSyLegacy").get("api_key_legacy") == "AIzaSyLegacy",
          "API key vieja se detecta como legacy")
    check(A.parsear_token_guardado("") == {}, "token vacío -> dict vacío")

    # Login con Google (entrar con Google) — misma app OAuth, scope básico
    _login_url = A.build_login_url(SECRETS)
    check("scope=openid" in _login_url and "email" in _login_url, "login URL pide openid/email")
    check("state=tentakllogin" in _login_url, "login URL lleva state de login")

    def _router_ui(method, url, kw):
        if "userinfo" in url:
            return FakeResp(200, {"email": "Jair@Gmail.com ", "email_verified": True})
        return FakeResp(404, {}, "no")
    A.requests = FakeRequests(_router_ui)
    _em, _e = A.fetch_userinfo("TOK")
    check(_e is None and _em == "jair@gmail.com", "fetch_userinfo devuelve email normalizado")


def test_token_refresh():
    print("\n[2] access_token_valido (refresh)")
    # Token vigente: devuelve el mismo sin tocar la red
    vig = {"access_token": "GOOD", "refresh_token": "RT", "expiry": time.time() + 5000}
    tok, b2, err = A.access_token_valido(SECRETS, vig)
    check(err is None and tok == "GOOD", "token vigente se reutiliza")

    # Token expirado con refresh: renueva vía POST mockeado
    def router(method, url, kw):
        if "oauth2.googleapis.com/token" in url:
            return FakeResp(200, {"access_token": "NEW", "expires_in": 3600})
        return FakeResp(404, {}, "no")
    A.requests = FakeRequests(router)
    exp = {"access_token": "OLD", "refresh_token": "RT", "expiry": time.time() - 10}
    tok, b2, err = A.access_token_valido(SECRETS, exp)
    check(err is None and tok == "NEW", "token expirado se renueva con refresh_token")
    check(b2["refresh_token"] == "RT", "refresh_token se conserva tras renovar")

    # Expirado sin refresh: error claro
    tok, b2, err = A.access_token_valido(SECRETS, {"access_token": "X", "refresh_token": "", "expiry": 0})
    check(tok is None and err, "expirado sin refresh -> error")


def test_ga4_report():
    print("\n[3] fetch_ga4_report (parsing)")
    # Rechaza el measurement ID G-XXXX
    data, err = A.fetch_ga4_report("G-ABC123", "TOK")
    check(data is None and "NUMÉRICO" in (err or ""), "rechaza G-XXXX y pide ID numérico")

    reports = {"reports": [
        {"rows": [{"metricValues": [
            {"value": "1000"}, {"value": "800"}, {"value": "300"}, {"value": "2500"},
            {"value": "0.45"}, {"value": "95"}, {"value": "2.5"}, {"value": "0.62"},
            {"value": "15000.50"}, {"value": "120"}]}]},
        {"rows": [
            {"dimensionValues": [{"value": "Organic Search"}], "metricValues": [{"value": "500"}]},
            {"dimensionValues": [{"value": "Direct"}], "metricValues": [{"value": "300"}]}]},
        {"rows": [{"dimensionValues": [{"value": "/"}], "metricValues": [{"value": "1200"}]}]},
        {"rows": [{"dimensionValues": [{"value": "mobile"}], "metricValues": [{"value": "700"}]}]},
        {"rows": [{"dimensionValues": [{"value": "Peru"}], "metricValues": [{"value": "600"}]}]},
        {"rows": [{"dimensionValues": [{"value": "20251001"}],
                   "metricValues": [{"value": "50"}, {"value": "40"}]}]},
    ]}

    def router(method, url, kw):
        if "batchRunReports" in url:
            return FakeResp(200, reports)
        return FakeResp(404, {}, "no")
    A.requests = FakeRequests(router)

    data, err = A.fetch_ga4_report("123456789", "TOK", "30daysAgo")
    check(err is None and data is not None, "reporte GA4 OK sin error")
    t = data["totales"]
    check(t["sessions"] == 1000 and t["activeUsers"] == 800 and t["newUsers"] == 300, "totales correctos")
    check(t["bounceRate"] == 45.0, "bounceRate convertido a % (45.0)")
    check(t["engagementRate"] == 62.0, "engagementRate convertido a % (62.0)")
    check(t["pageViews"] == 2500 and t["pagesPerSession"] == 2.5, "vistas y páginas/sesión")
    check(data["canales"]["Organic Search"] == 500, "canales parseados")
    check(data["paginas"][0]["ruta"] == "/" and data["paginas"][0]["vistas"] == 1200, "páginas top")
    check(data["dispositivos"]["mobile"] == 700, "dispositivos")
    check(data["paises"]["Peru"] == 600, "países")
    check(data["serie"][0]["fecha"] == "20251001" and data["serie"][0]["sesiones"] == 50, "serie diaria")
    check(t["ingresos"] == 15000.5 and t["transacciones"] == 120, "ecommerce: ingresos y transacciones")
    check(t["ticketPromedio"] == 125.0, "ticket promedio = ingresos/transacciones")

    # Error de API: no inventa datos
    def router_err(method, url, kw):
        return FakeResp(403, {}, "forbidden")
    A.requests = FakeRequests(router_err)
    data, err = A.fetch_ga4_report("123456789", "TOK")
    check(data is None and "403" in (err or ""), "error de API -> sin datos inventados")


def test_listar_propiedades():
    print("\n[4] listar_propiedades")
    def router(method, url, kw):
        if url.endswith("/accounts"):
            return FakeResp(200, {"accounts": [{"name": "accounts/111"}]})
        if url.endswith("/properties"):
            return FakeResp(200, {"properties": [
                {"name": "properties/123456789", "displayName": "Mi Sitio"}]})
        return FakeResp(404, {}, "no")
    A.requests = FakeRequests(router)
    props, err = A.listar_propiedades("TOK")
    check(err is None, "listar_propiedades sin error")
    check(props and props[0]["id"] == "123456789" and props[0]["nombre"] == "Mi Sitio",
          "propiedad con ID numérico y nombre")


def test_stores():
    print("\n[5] conectores de tienda")
    def router_sh(method, url, kw):
        if "products.json" in url:
            return FakeResp(200, {"products": [
                {"title": "Café Orgánico", "variants": [{"price": "20.00"}]}]})
        return FakeResp(500, {}, "err")
    S.requests = FakeRequests(router_sh)
    lineas, err = S.fetch_shopify_products("mitienda.myshopify.com", "token", "$")
    check(err is None and lineas == ["Café Orgánico - $20.00"], "Shopify parsea título y precio")

    lineas, err = S.fetch_shopify_products("", "token", "$")
    check(lineas == [] and err, "Shopify sin URL -> error claro")

    def router_woo(method, url, kw):
        if "/wp-json/wc/v3/products" in url:
            return FakeResp(200, [{"name": "Cacao", "price": "5"}])
        return FakeResp(500, {}, "err")
    S.requests = FakeRequests(router_woo)
    lineas, err = S.fetch_woocommerce_products("mitienda.com", "ck", "cs", "S/")
    check(err is None and lineas == ["Cacao - S/5"], "WooCommerce parsea nombre y precio")

    # Ventas por mes (autollenado del Gemelo): suma pedidos reales, ignora cancelados
    from datetime import datetime as _dt
    _now = _dt.now()
    _ym_now = _now.strftime("%Y-%m")
    _lm, _ly = (_now.month - 1, _now.year) if _now.month > 1 else (12, _now.year - 1)
    _ym_last = f"{_ly:04d}-{_lm:02d}"

    def router_woo_sales(method, url, kw):
        if "/wp-json/wc/v3/orders" in url:
            if kw.get("params", {}).get("page", 1) != 1:
                return FakeResp(200, [])
            return FakeResp(200, [
                {"status": "completed", "total": "100.00", "date_paid": _ym_now + "-05T10:00:00"},
                {"status": "processing", "total": "50.00", "date_created": _ym_now + "-06T10:00:00"},
                {"status": "cancelled", "total": "999.00", "date_created": _ym_now + "-07T10:00:00"},
                {"status": "completed", "total": "80.00", "date_paid": _ym_last + "-10T10:00:00"},
            ])
        return FakeResp(500, {}, "err")
    S.requests = FakeRequests(router_woo_sales)
    filas, err = S.fetch_woocommerce_sales_by_month("mitienda.com", "ck", "cs", meses=3)
    _d = {f["ym"]: f["ventas"] for f in filas}
    check(err is None and _d.get(_ym_now) == 150.0, "ventas del mes suma completed+processing")
    check(_d.get(_ym_last) == 80.0, "ventas del mes anterior correctas")
    check(len(filas) == 3 and all("mes" in f for f in filas), "devuelve 3 meses con etiqueta legible")
    check(999.0 not in _d.values(), "ignora pedidos cancelados")

    # Ventas por mes en Shopify (autollenado del Gemelo): suma pagados, ignora cancelados
    def router_shop_sales(method, url, kw):
        if "/orders.json" in url:
            return FakeResp(200, {"orders": [
                {"created_at": _ym_now + "-05T10:00:00Z", "total_price": "100.00",
                 "financial_status": "paid", "cancelled_at": None},
                {"created_at": _ym_now + "-06T10:00:00Z", "total_price": "50.00",
                 "financial_status": "paid", "cancelled_at": None},
                {"created_at": _ym_now + "-07T10:00:00Z", "total_price": "999.00",
                 "financial_status": "paid", "cancelled_at": _ym_now + "-08T10:00:00Z"},
                {"created_at": _ym_last + "-10T10:00:00Z", "total_price": "80.00",
                 "financial_status": "paid", "cancelled_at": None},
            ]})
        return FakeResp(500, {}, "err")
    S.requests = FakeRequests(router_shop_sales)
    filas_s, err_s = S.fetch_shopify_sales_by_month("mitienda.myshopify.com", "shpat_token", meses=3)
    _ds = {f["ym"]: f["ventas"] for f in filas_s}
    check(err_s is None and _ds.get(_ym_now) == 150.0, "Shopify: suma pedidos pagados del mes")
    check(_ds.get(_ym_last) == 80.0, "Shopify: ventas del mes anterior")
    check(len(filas_s) == 3 and 999.0 not in _ds.values(), "Shopify: 3 meses e ignora cancelados")
    check(S.fetch_shopify_sales_by_month("", "tok")[0] == [], "Shopify sin URL -> error claro")

    # Clientes reales desde la tienda (rebanada 1: Gemelo aprende + CRM + mapa)
    def router_woo_cli(method, url, kw):
        if "/wp-json/wc/v3/orders" in url:
            if kw.get("params", {}).get("page", 1) != 1:
                return FakeResp(200, [])
            return FakeResp(200, [
                {"status": "completed", "total": "100.00", "date_paid": _ym_now + "-05T10:00:00",
                 "billing": {"first_name": "Ana", "last_name": "Ruiz", "email": "ana@x.com",
                             "city": "Miraflores", "state": "Lima", "country": "PE"}},
                {"status": "completed", "total": "50.00", "date_paid": _ym_now + "-09T10:00:00",
                 "billing": {"first_name": "Ana", "last_name": "Ruiz", "email": "ana@x.com",
                             "city": "Miraflores", "state": "Lima", "country": "PE"}},
                {"status": "cancelled", "total": "999.00", "date_created": _ym_now + "-07T10:00:00",
                 "billing": {"email": "fraude@x.com", "city": "X"}},
                {"status": "processing", "total": "80.00", "date_created": _ym_last + "-10T10:00:00",
                 "billing": {"first_name": "Beto", "email": "beto@x.com", "city": "Surco", "state": "Lima", "country": "PE"}},
            ])
        return FakeResp(500, {}, "err")
    S.requests = FakeRequests(router_woo_cli)
    _cli, _ce = S.fetch_woocommerce_clientes("mitienda.com", "ck", "cs", meses=12)
    _by = {c["email"]: c for c in _cli}
    check(_ce is None and _by.get("ana@x.com", {}).get("total_gastado") == 150.0,
          "clientes Woo: agrega total por email (2 pedidos de Ana = 150)")
    check(_by.get("ana@x.com", {}).get("pedidos") == 2 and _by["ana@x.com"]["ciudad"] == "Miraflores",
          "clientes Woo: cuenta pedidos y guarda ciudad/distrito")
    check("fraude@x.com" not in _by, "clientes Woo: ignora cancelados")
    check(_cli[0]["email"] == "ana@x.com", "clientes Woo: ordena por total gastado")

    def router_shop_cli(method, url, kw):
        if "/orders.json" in url:
            return FakeResp(200, {"orders": [
                {"email": "cris@x.com", "total_price": "200.00", "created_at": _ym_now + "-05T10:00:00Z",
                 "cancelled_at": None, "shipping_address": {"name": "Cris", "city": "San Isidro", "province": "Lima", "country": "Peru"}},
                {"email": "cris@x.com", "total_price": "100.00", "created_at": _ym_now + "-08T10:00:00Z",
                 "cancelled_at": None, "shipping_address": {"name": "Cris", "city": "San Isidro", "province": "Lima", "country": "Peru"}},
            ]})
        return FakeResp(500, {}, "err")
    S.requests = FakeRequests(router_shop_cli)
    _clis, _ces = S.fetch_shopify_clientes("mitienda.myshopify.com", "shpat_x", meses=12)
    check(_ces is None and _clis and _clis[0]["total_gastado"] == 300.0 and _clis[0]["ciudad"] == "San Isidro",
          "clientes Shopify: agrega total y guarda ciudad")


def test_agents():
    print("\n[6] capa de agentes")
    check(len(AG.AGENTES) == 8, "8 tentáculos definidos (9no = autopiloto)")
    r = AG.seleccion_agentes_por_reglas("quiero analizar mi roi y kpis")
    check([a[0] for a in r["agentes"]] == ["metricas", "ventas", "estrategia"], "routing métricas")
    r = AG.seleccion_agentes_por_reglas("lanzar un nuevo producto")
    check("publicidad" in [a[0] for a in r["agentes"]], "routing lanzamiento incluye publicidad")
    # ocultar imágenes
    import copy
    ag = copy.deepcopy(AG.AGENTES)
    AG.ocultar_generador_imagenes(ag)
    subs = [s[3] for s in ag["imagenes"]["subfunciones"]]
    check("Generador de Imagenes" not in subs and "Auditoría Visual (Video/Foto)" in subs,
          "ocultar imágenes deja solo Auditoría Visual")


def test_context():
    print("\n[7] capa de contexto/validación")
    pe = CX.get_contexto_pais("Perú 🇵🇪")
    check(pe["moneda"] == "S/" and pe["idioma"] == "es", "Perú -> Soles, español (limpia emoji)")
    us = CX.get_contexto_pais("USA 🇺🇸")
    check(us["idioma"] == "en", "USA -> inglés")
    dflt = CX.get_contexto_pais("Narnia")
    check(dflt["moneda"] == "$" and dflt["moneda_nombre"] == "USD", "país desconocido -> default USD")
    base = CX.construir_contexto_base("Perú", "S/", "Español", "Tono formal")
    check("Perú" in base and "S/" in base and "Tono formal" in base, "contexto_base arma el bloque")
    txt, err = CX.validar_input("   ")
    check(txt is None and err == "Campo vacío", "input vacío -> error")
    txt, err = CX.validar_input("hola <script>alert(1)</script>")
    check(err is None and "<script" not in txt, "validar_input quita <script")
    check(CX._sanitizar("a<b>c") == "abc", "_sanitizar quita <>")


def test_gemelo():
    print("\n[8] Gemelo Digital — motor matemático")
    # Curva de saturación
    check(abs(GM.ventas_canal(0, 100, 50)) < 1e-9, "curva: 0 gasto -> 0 ventas")
    check(GM.ventas_canal(1e9, 100, 50) > 99.9, "curva: gasto alto -> satura al techo")
    # Elasticidad
    check(abs(GM.elasticidad_factor(10, 10, 1.2) - 1.0) < 1e-9, "elasticidad: precio=ref -> 1.0")
    check(GM.elasticidad_factor(12, 10, 1.2) < 1.0, "subir precio baja demanda")
    check(GM.elasticidad_factor(8, 10, 1.2) > 1.0, "bajar precio sube demanda")
    # Validación
    ok, _ = GM.validar_semanas([{"gasto": {"Meta": -5}, "ventas": 10, "precio": 20, "costo": 5}])
    check(not ok, "rechaza gasto negativo")
    ok, _ = GM.validar_semanas([{"gasto": {"Meta": 100}, "ventas": 10, "precio": 20, "costo": 25}])
    check(not ok, "rechaza costo > precio")
    # Datos suficientes
    semanas = [{"gasto": {"Meta": 100, "Google": 50, "TikTok": 30}, "ventas": 40, "precio": 20, "costo": 8}
               for _ in range(5)]
    check(GM.datos_suficientes(semanas) and not GM.datos_suficientes(semanas[:3]), "umbral de 4 semanas")
    # Calibración + Monte Carlo determinista
    params = GM.calibrar(semanas)
    check(params["fuente"] == "datos" and abs(params["precio_ref"] - 20) < 1e-6, "calibra con datos reales")
    mc = GM.monte_carlo(params, {"Meta": 100, "Google": 50, "TikTok": 30}, 20, costo=8, n=500, seed=42)
    check(mc["ventas"]["p10"] <= mc["ventas"]["p50"] <= mc["ventas"]["p90"], "rango p10<=p50<=p90")
    check(30 <= mc["ventas"]["p50"] <= 50, "p50 cerca de las ventas observadas (~40)")
    # Reparto óptimo suma el presupuesto
    dist = GM.distribuir_optimo(params, 300, 20)
    check(abs(sum(dist["asignacion"].values()) - 300) < 1.0, "reparto óptimo suma el presupuesto")
    # Benchmark cold start
    pb = GM.params_benchmark("retail_moda", 20, {"Meta": 100, "Google": 50, "TikTok": 30})
    check(pb["fuente"] == "benchmark" and pb["elasticidad"] == 1.4, "benchmark de sector")
    # Precisión
    check(GM.precision(30, 50, 40) == 100.0, "real dentro del rango -> 100%")
    check(GM.precision(30, 50, 55) < 100.0, "real fuera del rango -> <100%")
    # Tarjeta PNG
    png, err = GMC.generar_tarjeta("Café Chero", 36, 44, "42 (2026)", moneda="S/", ingresos_p50=800)
    check(err is None and png and png[:8] == b"\x89PNG\r\n\x1a\n", "tarjeta genera PNG válido")
    # Árbitro + veredicto (nunca contradice los números)
    mc = GM.monte_carlo(params, {"Meta": 100, "Google": 50, "TikTok": 30}, 20, costo=8, n=400, seed=7)
    ver = GM.veredicto(mc)
    check(ver["icono"] in ("✅", "⚠️", "❌") and ver["roas"] is not None, "veredicto da icono + ROAS")
    check((ver["icono"] == "✅") == (mc["utilidad"]["p10"] >= 0), "✅ sólo si hasta el peor caso gana (coherente)")
    mc_malo = GM.monte_carlo(params, {"Meta": 5000, "Google": 0, "TikTok": 0}, 20, costo=18, n=200, seed=1)
    check(GM.veredicto(mc_malo)["icono"] == "❌", "gasto enorme sin retorno -> ❌")
    esc = GM.escenarios(mc)
    check(set(esc) == {"pesimista", "base", "optimista"}, "escenarios: 3 niveles")
    proy = GM.proyeccion(mc)
    check("6m" in proy and "12m" in proy and proy["12m"]["ingresos"] > proy["6m"]["ingresos"], "proyección 6m/12m")
    # Simulador de decisiones: 4 tipos, mismo formato
    _pp = GM.calibrar(params if False else semanas, "food_beverage")  # usa semanas
    _pp["precio_ref"] = 20
    _plan = {"Meta": 120, "Google": 60, "TikTok": 40}
    _decs = [
        GM.sim_presupuesto(_pp, 300, 20, 8, seed=1),
        GM.sim_precio(_pp, 20, 24, _plan, 8, seed=1),
        GM.sim_producto_nuevo(30, 12, 400, 50, seed=1),
        GM.sim_zona(25, 10, 2000, 8000, 3, seed=1),
    ]
    _campos = ("tipo", "ventas", "ingresos", "utilidad", "veredicto", "escenarios", "proyeccion", "fuente")
    check(all(all(k in d for k in _campos) for d in _decs), "4 decisiones devuelven formato uniforme")
    check(_decs[0]["tipo"] == "presupuesto" and "asignacion" in _decs[0], "presupuesto trae asignación")
    check(_decs[1]["tipo"] == "precio" and "comparacion" in _decs[1], "precio trae comparación actual vs nuevo")
    check(_decs[2]["fuente"] == "supuestos" and _decs[3]["fuente"] == "supuestos", "producto/zona por supuestos")
    # Agentes-persona (comprador/competidor/mercado) — no inventan, citan números
    _cap = []

    def _fake_gt(prompt, max_out=900, modelo=None, temperatura=None):
        _cap.append((modelo, temperatura, prompt))
        return "opinión"
    _ops = GMP.opiniones_equipo(_fake_gt, _decs[1], "Café", "food_beverage", "S/", "Lima", "Miraflores")
    check(set(_ops) == {"comprador", "competidor", "mercado"} and all(_ops.values()), "3 personas responden")
    check(all(m == "gemini-2.5-flash-lite" and t == 0.3 for m, t, _ in _cap), "personas usan flash-lite + temp 0.3")
    check("Veredicto" in _cap[0][2] and "Miraflores" in _cap[0][2], "personas citan números y usan el distrito")
    # Mapa de efectividad por zona
    _mapa = GM.mapa_zonas([
        {"nombre": "Buena", "clientes": 9000, "penetracion": 4, "inversion": 1500},
        {"nombre": "Mala", "clientes": 500, "penetracion": 1, "inversion": 3000},
        {"nombre": "x", "clientes": 0, "penetracion": 5, "inversion": 100},  # se descarta
    ], precio=25, costo=10, seed=3)
    check(len(_mapa["zonas"]) == 2, "mapa descarta zonas sin clientes")
    check(_mapa["zonas"][0]["utilidad_p50"] >= _mapa["zonas"][1]["utilidad_p50"], "mapa ordena por utilidad")
    check(_mapa["mejor"] == "Buena" and _mapa["zonas"][0]["icono"] in ("🟢", "🟡"), "mejor zona identificada")
    check(_mapa["zonas"][1]["icono"] == "🔴", "zona que pierde -> 🔴")
    # Piso de ventas base (negocio establecido vs nuevo)
    _sem_est = [{"gasto": {"Meta": 5.6, "Google": 7, "TikTok": 1.4}, "ventas": 148, "precio": 1, "costo": 0.6},
                {"gasto": {"Meta": 5.6, "Google": 7, "TikTok": 1.4}, "ventas": 181, "precio": 1, "costo": 0.6}]
    _p_base = GM.calibrar(_sem_est, "ecommerce_general", ventas_base=130)
    _p_nobase = GM.calibrar(_sem_est, "ecommerce_general", ventas_base=0)
    check(_p_base["base"] == 130 and _p_nobase["base"] == 0.0, "la base se guarda en params")
    # A 0 de ads: con base vende ~130; sin base vende ~0 (el punto del arreglo)
    check(GM.predecir_ventas(_p_base, {"Meta": 0, "Google": 0, "TikTok": 0}, 1) >= 120, "con base: vende sin ads")
    check(GM.predecir_ventas(_p_nobase, {"Meta": 0, "Google": 0, "TikTok": 0}, 1) < 5, "sin base: 0 ventas sin ads")
    check(GM.calibrar(semanas, "food_beverage")["base"] == 0.0, "base por defecto = 0 (negocio nuevo)")
    # Volatilidad adaptativa: el rango se ensancha según la variación real de ventas
    _sem_volatil = [{"gasto": {"Meta": 6, "Google": 7, "TikTok": 1.4}, "ventas": 148, "precio": 1, "costo": 0.78},
                    {"gasto": {"Meta": 6, "Google": 7, "TikTok": 1.4}, "ventas": 181, "precio": 1, "costo": 0.78}]
    _pv = GM.calibrar(_sem_volatil, "ecommerce_general", ventas_base=120)
    check(0.08 <= _pv["volatilidad"] <= 0.40, "calcula volatilidad real de las ventas")
    _rng = GM.monte_carlo(_pv, {"Meta": 6, "Google": 7, "TikTok": 1.4}, 1, costo=0.78, n=2000, seed=11)["ventas"]
    check(_rng["p10"] <= 148 <= _rng["p90"] and _rng["p10"] <= 181 <= _rng["p90"],
          "el rango honesto contiene ambos meses reales")

    # ── MODO CAMPAÑA (general para todos los usuarios) ──────────────────────
    # Sin campañas marcadas -> multiplicador por benchmark del sector
    _p_sinc = GM.calibrar(_sem_est, "ecommerce_general", ventas_base=120)
    check(_p_sinc["campana"]["fuente"] == "benchmark" and _p_sinc["campana"]["multiplicador"] > 1.0,
          "sin campañas marcadas usa benchmark del sector")
    # Con una campaña real marcada (vende ~2x) -> aprende el multiplicador propio
    _sem_camp = _sem_est + [{"gasto": {"Meta": 6, "Google": 7, "TikTok": 2}, "ventas": 330,
                             "precio": 1, "costo": 0.6, "evento": "Fiestas Patrias"}]
    _p_conc = GM.calibrar(_sem_camp, "ecommerce_general", ventas_base=120)
    check(_p_conc["campana"]["fuente"] == "datos" and _p_conc["campana"]["n"] == 1,
          "aprende el multiplicador de las campañas marcadas del negocio")
    check(1.6 <= _p_conc["campana"]["multiplicador"] <= 2.5, "multiplicador aprendido ~2x (330 vs ~165)")
    # La semana de campaña NO infla las curvas de un mes normal
    _norm = GM.monte_carlo(_p_conc, {"Meta": 5.6, "Google": 7, "TikTok": 1.4}, 1, costo=0.6, n=1500, seed=5)
    check(_norm["ventas"]["p50"] <= 230, "un mes normal sigue siendo normal (no contaminado por la campaña)")
    # sim_campana vende claramente más que un mes normal y mantiene el formato
    _rc = GM.sim_campana(_p_conc, 15.4, 1, costo=0.6, n=1500, seed=5)
    check(all(k in _rc for k in _campos) and _rc["tipo"] == "campana", "sim_campana devuelve formato uniforme")
    check(_rc["ventas"]["p50"] > _norm["ventas"]["p50"] * 1.3, "campaña proyecta bastante más que mes normal")
    check(_rc["mult_fuente"] == "datos" and _rc["multiplicador"] > 1.0, "campaña reporta su multiplicador y fuente")
    # Intensidad 0 -> vuelve a mes normal (multiplicador ~1)
    _rc0 = GM.sim_campana(_p_conc, 15.4, 1, costo=0.6, intensidad=0.0, n=800, seed=5)
    check(abs(_rc0["multiplicador"] - 1.0) < 1e-6, "intensidad 0 = mes normal (multiplicador 1.0)")

    # ── META INVERSA (goal-seek): "quiero ganar X -> ¿cuánto invierto?" ─────
    _mi, _mie = GM.meta_inversa(params, objetivo=200, tipo="utilidad", precio=20, costo=8, seed=3)
    check(_mie is None and _mi is not None and _mi["tipo"] == "meta", "meta inversa devuelve formato uniforme")
    check(all(k in _mi for k in _campos) and "asignacion" in _mi, "meta inversa trae rango + asignación")
    check(_mi["alcanzable"] and _mi["gasto_recomendado"] >= 0, "objetivo alcanzable da gasto recomendado")
    check(sum(_mi["asignacion"].values()) > 0, "reparte el gasto recomendado entre canales")
    # Objetivo imposible -> no alcanzable + techo realista (no miente)
    _mi2, _ = GM.meta_inversa(params, objetivo=10_000_000, tipo="utilidad", precio=20, costo=8, seed=3)
    check(not _mi2["alcanzable"] and _mi2["maximo"] < 10_000_000, "objetivo imposible -> no alcanzable + máximo")
    # También por ingresos
    _mi3, _ = GM.meta_inversa(params, objetivo=500, tipo="ingresos", precio=20, costo=8, seed=3)
    check(_mi3 is not None and _mi3["tipo_objetivo"] == "ingresos", "meta inversa también por ingresos")
    # Validaciones
    check(GM.meta_inversa(params, 0, precio=20)[0] is None, "objetivo <= 0 -> error")
    check(GM.meta_inversa(params, 100, tipo="utilidad", precio=0)[0] is None, "utilidad sin precio -> error")

    # ── Subir Excel/CSV de ventas: normaliza columnas con nombres flexibles ──
    import pandas as _pd
    _df_cliente = _pd.DataFrame([
        {"Periodo": "Ene", "Facturación": 1200, "Pauta digital": 300},
        {"Periodo": "Feb", "Facturación": 1500, "Pauta digital": 350},
    ])
    _norm, _ne = GM.normalizar_df_ventas(_df_cliente)
    check(_ne is None and len(_norm) == 2, "lee el Excel/CSV del cliente")
    check(list(_norm.columns) == ["Mes", "Inversión en ads", "Ventas"], "normaliza a las columnas del Gemelo")
    check(float(_norm.iloc[0]["Ventas"]) == 1200 and float(_norm.iloc[0]["Inversión en ads"]) == 300,
          "mapea ventas e inversión por nombre flexible")
    _sin_ventas = _pd.DataFrame([{"Mes": "Ene", "Gasto": 100}])
    check(GM.normalizar_df_ventas(_sin_ventas)[0] is None, "sin columna de ventas -> error claro")
    check(GM.normalizar_df_ventas(_pd.DataFrame())[0] is None, "archivo vacío -> error")

    # ── Punto de equilibrio ("¿cuánto vendo para no perder?") ───────────────
    _pe, _pee = GM.punto_equilibrio(precio=50, costo=20, gasto_fijo=600)
    check(_pee is None and _pe["unidades_enteras"] == 20, "punto de equilibrio: 600/(50-20)=20 unidades")
    check(_pe["margen_unitario"] == 30 and _pe["ingresos"] == 1000, "punto de equilibrio: margen e ingresos")
    check(GM.punto_equilibrio(20, 25, 500)[0] is None, "precio <= costo -> sin margen, error claro")
    check(GM.punto_equilibrio(0, 0, 100)[0] is None, "sin precio -> error")

    # ── Comparar estrategias lado a lado ────────────────────────────────────
    _cmp = GM.comparar_estrategias(params, precio=50, costo=20, presupuesto=400, seed=4)
    check(_cmp["tipo"] == "comparar" and len(_cmp["escenarios"]) == 4, "compara 4 estrategias")
    check(all(k in _cmp["escenarios"][0] for k in ("nombre", "utilidad_p50", "icono")),
          "cada escenario trae utilidad + veredicto")
    _utils = [e["utilidad_p50"] for e in _cmp["escenarios"]]
    check(_utils == sorted(_utils, reverse=True), "escenarios ordenados por utilidad (mejor primero)")
    check(_cmp["mejor"] == _cmp["escenarios"][0]["nombre"], "marca la mejor estrategia")

    # ── Recomendador de plan (venta guiada) ─────────────────────────────────
    from core import planes_reco as PR
    check(PR.recomendar_plan("agencia" and "con_ads", "agencia", "crecer")["plan"] == "Agency",
          "agencia -> plan Agency")
    check(PR.recomendar_plan("con_ads", "solo", "varios")["plan"] == "Agency", "varios clientes -> Agency")
    check(PR.recomendar_plan("empiezo", "solo", "probar")["plan"] == "Starter", "recién empieza y prueba -> Starter")
    check(PR.recomendar_plan("sin_ads", "solo", "crecer")["plan"] == "Pro", "negocio normal que quiere crecer -> Pro (medio)")
    check(PR.recomendar_plan("con_ads", "equipo", "crecer")["plan"] == "Pro", "ya invierte + quiere crecer -> Pro")
    _r = PR.recomendar_plan("sin_ads", "solo", "crecer")
    check("razon_es" in _r and "razon_en" in _r and _r["razon_es"], "trae razón bilingüe")
    check(len(PR.PREGUNTAS_RECO) == 3, "3 preguntas para el recomendador")


def test_meta_ads():
    print("\n[9] Meta Ads (OAuth + gasto por mes)")
    _secrets = {"META_APP_ID": "ID", "META_APP_SECRET": "SEC",
                "META_OAUTH_REDIRECT_URI": "https://app/"}
    check(MA.oauth_configurado(_secrets) and not MA.oauth_configurado({}),
          "detecta si están los secrets de Meta")
    _url = MA.build_auth_url(_secrets, state="x")
    check("dialog/oauth" in _url and "ads_read" in _url and "client_id=ID" in _url,
          "arma la URL de autorización con ads_read")

    from datetime import datetime as _dt
    _now = _dt.now()
    _ym_now = _now.strftime("%Y-%m")
    _lm, _ly = (_now.month - 1, _now.year) if _now.month > 1 else (12, _now.year - 1)
    _ym_last = f"{_ly:04d}-{_lm:02d}"

    def router_meta(method, url, kw):
        if "/insights" in url:
            return FakeResp(200, {"data": [
                {"date_start": _ym_now + "-01", "spend": "300.50",
                 "purchase_roas": [{"action_type": "omni_purchase", "value": "2.5"}]},
                {"date_start": _ym_last + "-01", "spend": "150.00",
                 "purchase_roas": [{"action_type": "omni_purchase", "value": "3.1"}]},
            ]})
        if "/me/adaccounts" in url:
            return FakeResp(200, {"data": [
                {"account_id": "123", "name": "Wasai Ads", "currency": "PEN"}]})
        return FakeResp(500, {}, "err")
    MA.requests = FakeRequests(router_meta)

    _cuentas, _e1 = MA.listar_cuentas_ads("TOK")
    check(_e1 is None and _cuentas and _cuentas[0]["id"] == "123" and _cuentas[0]["moneda"] == "PEN",
          "lista cuentas de ads")
    _filas, _e2 = MA.fetch_ad_spend_by_month("act_123", "TOK", meses=3)
    _d = {f["ym"]: f for f in _filas}
    check(_e2 is None and _d.get(_ym_now, {}).get("gasto") == 300.5, "gasto del mes correcto")
    check(_d.get(_ym_now, {}).get("roas") == 2.5, "ROAS del mes correcto")
    check(_d.get(_ym_last, {}).get("gasto") == 150.0, "gasto del mes anterior")
    check(len(_filas) == 3 and all("mes" in f for f in _filas), "devuelve 3 meses con etiqueta")


def test_search_console():
    print("\n[10] Search Console (SEO real: keywords y posiciones)")
    check(SC.oauth_configurado(SECRETS) and not SC.oauth_configurado({}),
          "reusa el OAuth de Analytics (misma app)")
    _url = SC.build_auth_url(SECRETS, state="tentaklsc|jair@x.com")
    check("webmasters.readonly" in _url and "client_id=cid" in _url,
          "arma la URL con el scope de Search Console")
    check("state=tentaklsc" in _url and "access_type=offline" in _url,
          "lleva el state y pide refresh token")

    # Listar sitios verificados
    def router_sites(method, url, kw):
        if url.endswith("/sites"):
            return FakeResp(200, {"siteEntry": [
                {"siteUrl": "https://tentakl.ai/", "permissionLevel": "siteOwner"},
                {"siteUrl": "sc-domain:otro.com", "permissionLevel": "siteFullUser"}]})
        return FakeResp(404, {}, "no")
    SC.requests = FakeRequests(router_sites)
    _sitios, _e = SC.listar_sitios("TOK")
    check(_e is None and len(_sitios) == 2 and _sitios[0]["url"] == "https://tentakl.ai/",
          "lista los sitios verificados del usuario")

    # Reporte SEO (totales + keywords + páginas), CTR a %, sin inventar
    def router_sa(method, url, kw):
        if "/searchAnalytics/query" in url:
            dims = (kw.get("json") or {}).get("dimensions")
            if not dims:   # totales
                return FakeResp(200, {"rows": [
                    {"clicks": 120, "impressions": 4000, "ctr": 0.03, "position": 12.4}]})
            if dims == ["query"]:
                return FakeResp(200, {"rows": [
                    {"keys": ["cafe organico peru"], "clicks": 50, "impressions": 1000,
                     "ctr": 0.05, "position": 3.2},
                    {"keys": ["cacao premium"], "clicks": 20, "impressions": 800,
                     "ctr": 0.025, "position": 8.9}]})
            if dims == ["page"]:
                return FakeResp(200, {"rows": [
                    {"keys": ["https://tentakl.ai/cafe"], "clicks": 40, "impressions": 900,
                     "ctr": 0.044, "position": 4.1}]})
        return FakeResp(404, {}, "no")
    SC.requests = FakeRequests(router_sa)
    _data, _e = SC.fetch_search_analytics("https://tentakl.ai/", "TOK", dias=28)
    check(_e is None and _data is not None, "reporte SEO OK sin error")
    check(_data["totales"]["clicks"] == 120 and _data["totales"]["ctr"] == 3.0,
          "totales con CTR convertido a %")
    check(_data["keywords"][0]["query"] == "cafe organico peru"
          and _data["keywords"][0]["ctr"] == 5.0 and _data["keywords"][0]["position"] == 3.2,
          "keywords reales con clics/CTR/posición")
    check(_data["paginas"][0]["pagina"] == "https://tentakl.ai/cafe"
          and _data["paginas"][0]["clicks"] == 40, "páginas top con tráfico orgánico")
    check("desde" in _data["rango"] and "hasta" in _data["rango"], "incluye el rango de fechas")

    # Error de API: no inventa datos
    def router_err(method, url, kw):
        return FakeResp(403, {}, "forbidden")
    SC.requests = FakeRequests(router_err)
    _data, _e = SC.fetch_search_analytics("https://tentakl.ai/", "TOK")
    check(_data is None and "403" in (_e or ""), "error de API -> sin datos inventados")


def test_seo():
    print("\n[11] SEO on-page + Autocomplete (gratis, sin IA)")
    # Página BIEN hecha -> score alto, sin problemas críticos
    _ok_html = ("""<!doctype html><html lang="es"><head>
      <title>Café orgánico peruano de altura — Tentakl</title>
      <meta name="description" content="Compra café orgánico peruano de altura, tostado
        artesanalmente. Envios a todo el pais en 24-48h. Grano arabica de Cajamarca listo.">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <link rel="canonical" href="https://x.com/cafe">
      </head><body>
      <h1>Café orgánico peruano</h1>
      <h2>Beneficios</h2><h2>Origen</h2>
      <img src="a.jpg" alt="bolsa de café"><img src="b.jpg" alt="granos">
      <p>""" + ("palabra " * 350) + "</p></body></html>")
    _d, _e = SEO.auditar_onpage(_ok_html, "https://x.com/cafe")
    check(_e is None and _d is not None, "audita el HTML sin error")
    check(_d["title_len"] > 0 and _d["h1_count"] == 1 and _d["h2_count"] == 2, "extrae title/H1/H2")
    check(_d["img_total"] == 2 and _d["img_sin_alt"] == 0, "cuenta imágenes y alt")
    check(_d["viewport"] is True and _d["https"] is True and _d["lang"] == "es", "detecta viewport/https/lang")
    check(not any(i["nivel"] == "critico" for i in _d["issues"]) and _d["score"] >= 90,
          "página buena -> score alto sin críticos")

    # Página MAL hecha -> críticos y score bajo
    _bad_html = "<html><head></head><body><img src='a.jpg'><p>hola</p></body></html>"
    _d2, _e2 = SEO.auditar_onpage(_bad_html, "http://x.com")
    _niveles = {i["nivel"] for i in _d2["issues"]}
    check(_d2["title_len"] == 0 and _d2["h1_count"] == 0, "página mala: sin title ni H1")
    check("critico" in _niveles and _d2["score"] < 60, "página mala -> críticos y score bajo")
    check(_d2["img_sin_alt"] == 1 and _d2["https"] is False, "detecta img sin alt y falta de HTTPS")
    check(SEO.auditar_onpage("", "")[0] is None, "HTML vacío -> sin datos (no inventa)")

    # Autocomplete real de Google (mock de red): quita el término base y dedup
    def router_ac(method, url, kw):
        if "complete/search" in url:
            return FakeResp(200, ["cafe", ["cafe organico", "cafe organico peru",
                                            "cafe", "cafe organico precio", "cafe organico precio"]])
        return FakeResp(404, {}, "no")
    SEO.requests = FakeRequests(router_ac)
    _sug, _e3 = SEO.sugerencias_google("cafe", gl="PE")
    check(_e3 is None and "cafe organico" in _sug and "cafe" not in _sug, "autocomplete quita el término base")
    check(len(_sug) == len(set(_sug)), "autocomplete sin duplicados")
    check(SEO.sugerencias_google("")[0] == [], "término vacío -> lista vacía")

    def router_ac_err(method, url, kw):
        return FakeResp(500, {}, "err")
    SEO.requests = FakeRequests(router_ac_err)
    _sug2, _e4 = SEO.sugerencias_google("cafe")
    check(_sug2 == [] and _e4, "error de red -> lista vacía + aviso (no inventa)")

    # Ficha de producto (PDP/CRO): página completa -> score alto sin críticos
    _pdp_ok = ("""<html><body>
      <h1>Zapatillas running Pro X</h1>
      <span>Precio: S/ 199.90</span>
      <img src="1.jpg"><img src="2.jpg"><img src="3.jpg">
      <button>Añadir al carrito</button>
      <div>Reseñas: 4.8 estrellas (120 opiniones)</div>
      <p>Envío gratis a todo el país, garantía 1 año, devolución en 30 días. Pago seguro.</p>
      <p>Stock disponible: 15 unidades.</p>
      <p>""" + ("beneficio " * 130) + "</p></body></html>")
    _p, _pe = SEO.analizar_ficha_producto(_pdp_ok, "https://x.com/producto")
    check(_pe is None and _p is not None, "analiza la ficha sin error")
    check(_p["tiene_titulo"] and _p["tiene_precio"] and _p["tiene_cta"], "detecta título, precio y botón comprar")
    check(_p["imagenes"] == 3 and _p["tiene_resenas"] and _p["tiene_confianza"] and _p["tiene_stock"],
          "detecta fotos, reseñas, confianza y stock")
    check(not any(i["nivel"] == "critico" for i in _p["issues"]) and _p["score"] >= 90,
          "ficha completa -> score alto sin críticos")

    # Ficha pobre -> críticos (sin precio, sin CTA, sin título) y score bajo
    _pdp_bad = "<html><body><p>producto bonito</p><img src='1.jpg'></body></html>"
    _p2, _ = SEO.analizar_ficha_producto(_pdp_bad, "https://x.com/p")
    _crit = [i for i in _p2["issues"] if i["nivel"] == "critico"]
    check(not _p2["tiene_precio"] and not _p2["tiene_cta"] and not _p2["tiene_titulo"],
          "ficha pobre: sin precio, sin CTA, sin título")
    check(len(_crit) >= 3 and _p2["score"] < 50, "ficha pobre -> varios críticos y score bajo")
    check(SEO.analizar_ficha_producto("", "")[0] is None, "ficha vacía -> sin datos (no inventa)")


def test_geo():
    print("\n[12] Geo + mapa de zonas (coordenadas)")
    from core import geo as GEO
    _m = GEO.resolver("Miraflores")
    check(_m is not None and abs(_m[0] + 12.12) < 0.1 and abs(_m[1] + 77.03) < 0.1,
          "resuelve un distrito conocido (Miraflores)")
    check(GEO.resolver("SAN ISIDRO") is not None and GEO.resolver("san juan de lurigancho") is not None,
          "match sin importar mayúsculas/tildes")
    check(GEO.resolver("Pueblo Inventado 123") is None, "distrito desconocido -> None (no inventa)")
    _c = GEO.centro_y_zoom([(-12.12, -77.03), (-12.15, -76.99)])
    check(-12.2 < _c[0] < -12.0 and isinstance(_c[2], float) and _c[2] > 0, "centro y zoom encuadran los puntos")
    check(GEO.centro_y_zoom([])[0] == -12.05, "sin puntos -> centra en Lima por defecto")

    # mapa_zonas conserva lat/lon para el mapa
    _zonas = [{"nombre": "Miraflores", "clientes": 9000, "penetracion": 4, "inversion": 1500,
               "lat": -12.1211, "lon": -77.0297},
              {"nombre": "SJL", "clientes": 15000, "penetracion": 1.5, "inversion": 1200,
               "lat": -11.99, "lon": -77.0}]
    _mapa = GM.mapa_zonas(_zonas, precio=25, costo=10, seed=3)
    check(all("lat" in z and "lon" in z for z in _mapa["zonas"]), "mapa_zonas conserva lat/lon")
    check(any(z["lat"] is not None for z in _mapa["zonas"]), "las zonas llevan coordenadas al mapa")


def test_insights():
    print("\n[13] Insights de productos (radiografía)")
    from core import insights as I
    prods = [
        {"nombre": "Zapatilla Running X", "unidades": 120, "ingresos": 60000,
         "unidades_rec": 40, "unidades_prev": 20, "ultima_venta": "2026-11-20"},
        {"nombre": "Zapatilla Trail Y", "unidades": 30, "ingresos": 15000,
         "unidades_rec": 3, "unidades_prev": 15, "ultima_venta": "2026-11-02"},
        {"nombre": "Medias Z", "unidades": 200, "ingresos": 4000,
         "unidades_rec": 50, "unidades_prev": 48, "ultima_venta": "2026-11-22"},
    ]
    r = I.analizar_productos(prods)
    check(r["top"][0]["nombre"] == "Zapatilla Running X", "ordena top por ingresos")
    check(abs(r["top"][0]["share"] - 75.9) < 0.5, "calcula el % del producto estrella")
    check(r["n_productos"] == 3 and r["total_ingresos"] == 79000.0, "totales correctos")
    check(any(p["nombre"] == "Zapatilla Trail Y" for p in r["estancados"]),
          "detecta estancado (cayó >40%)")
    check(any(p["nombre"] == "Zapatilla Running X" for p in r["en_alza"]),
          "detecta en alza (subió >40%)")
    check(r["concentracion_top1"] >= 40, "mide la concentración en 1 producto")
    check("Zapatilla Running X" in I.resumen_texto(r), "resumen menciona al estrella")
    # sin datos: no inventa
    _vac = I.analizar_productos([])
    check(_vac["top"] == [] and _vac["n_productos"] == 0 and I.resumen_texto(_vac) == "",
          "sin productos -> vacío (no inventa)")
    # tendencia None cuando no hay base previa
    check(I.tendencia({"unidades_rec": 5, "unidades_prev": 0}) is None,
          "sin base previa -> tendencia None (no inventa)")

    # Radiografía completa: zona, ticket y recomendaciones
    clientes = [
        {"ciudad": "Lima Norte", "total_gastado": 6000, "pedidos": 20},
        {"ciudad": "Lima Norte", "total_gastado": 2000, "pedidos": 10},
        {"ciudad": "Arequipa", "total_gastado": 2000, "pedidos": 10},
    ]
    _z = I.zonas_desde_clientes(clientes)
    check(_z["zona_top"]["zona"] == "Lima Norte", "zona top por gasto")
    check(_z["ticket_promedio"] == 250.0, "ticket promedio = gasto/pedidos")
    import datetime as _dt
    rn = I.radiografia_negocio(prods, clientes, hoy=_dt.date(2026, 6, 15))
    check(rn["zona_top"]["zona"] == "Lima Norte" and rn["ticket_promedio"] == 250.0,
          "radiografía junta productos + zona + ticket")
    check(len(rn["recomendaciones"]) >= 2, "genera recomendaciones concretas")
    check(any("Running X" in r for r in rn["recomendaciones"]),
          "recomendación menciona un producto real")
    # Sin señal no inventa recomendaciones de producto
    _rn_vac = I.radiografia_negocio([], [], hoy=_dt.date(2026, 6, 15))
    check(_rn_vac["zona_top"] is None and _rn_vac["recomendaciones"] == [],
          "sin datos -> sin zona ni recomendaciones (no inventa)")
    # En diciembre añade la recomendación de Navidad
    _rn_dic = I.radiografia_negocio(prods, clientes, hoy=_dt.date(2026, 12, 10))
    check(any("Navidad" in r for r in _rn_dic["recomendaciones"]),
          "en diciembre recomienda aprovechar Navidad")


def test_mercadopago():
    print("\n[14] Mercado Pago (cobro de planes)")
    from integrations import mercadopago as MP
    pref = MP.construir_preferencia("Plan Pro", 145.0, "PEN", "jair@x.com|Pro",
                                    "https://tentakul.com/app", notification_url="https://x/hook")
    check(pref["items"][0]["unit_price"] == 145.0 and pref["items"][0]["currency_id"] == "PEN",
          "arma el item con precio y moneda")
    check(pref["external_reference"] == "jair@x.com|Pro", "lleva la referencia (email|plan)")
    check(pref["back_urls"]["success"] == "https://tentakul.com/app" and pref["auto_return"] == "approved",
          "configura back_urls y auto_return")
    check(pref["notification_url"] == "https://x/hook", "incluye el webhook si se da")
    _pref2 = MP.construir_preferencia("X", 10, "USD", "a@b.com|Starter", "https://u")
    check("notification_url" not in _pref2, "sin webhook no agrega la clave")
    _em, _pl = MP.plan_desde_referencia("Jair@X.com|Pro")
    check(_em == "jair@x.com" and _pl == "Pro", "separa email|plan de la referencia")
    check(MP.crear_preferencia("", "X", 10, "PEN", "r", "u")[2] is not None,
          "sin token -> error claro (no revienta)")
    check(MP.verificar_pago("tok", None)[1] is not None,
          "sin payment_id -> error claro (no revienta)")


def test_gemelo_robustez():
    print("\n[15] Gemelo — robustez con entradas extremas")
    import numpy as np
    p = GM.params_benchmark("retail_moda", precio_ref=150,
                            gasto_tipico_por_canal={"Meta": 1000, "Google": 1000, "TikTok": 500})
    mc0 = GM.monte_carlo(p, {"Meta": 0, "Google": 0, "TikTok": 0}, precio=150, n=300, seed=1)
    check(mc0["ventas"]["p50"] >= 0 and mc0["ingresos"]["p50"] >= 0, "presupuesto 0 -> no revienta, >=0")
    mcbig = GM.monte_carlo(p, {"Meta": 10_000_000}, precio=150, n=300, seed=1)
    check(np.isfinite(mcbig["ventas"]["p50"]) and mcbig["ventas"]["p50"] > 0, "presupuesto gigante -> finito (satura)")
    for pr in (0, -50, 99999):
        _m = GM.monte_carlo(p, {"Meta": 1000}, precio=pr, n=100, seed=1)
        check(_m["ventas"]["p10"] >= 0, f"precio {pr} -> ventas no negativas")
    for data in ([], [{"gasto": {"Meta": -5}, "ventas": -10, "precio": -1}]):
        _pp = GM.calibrar(data, sector="retail_moda")
        check("canales" in _pp, "calibrar con datos vacíos/basura -> no revienta")
    _ok, _errs = GM.validar_semanas([{"gasto": {"Meta": -1}, "ventas": 100, "precio": 10, "costo": 5}])
    check(not _ok and len(_errs) > 0, "validar_semanas detecta gasto negativo")
    _d, _e = GM.meta_inversa(p, objetivo=99_999_999, tipo="ingresos", precio=150, n=200, seed=1)
    check(_e is None and _d.get("alcanzable") in (True, False), "meta_inversa objetivo imposible -> responde sin error")
    _pe, _pe_err = GM.punto_equilibrio(10, 20, 1000)
    check(_pe is None or _pe_err is not None, "punto_equilibrio costo>precio -> avisa (no da número falso)")


if __name__ == "__main__":
    for _t in (test_oauth_helpers, test_token_refresh, test_ga4_report,
               test_listar_propiedades, test_stores, test_agents, test_context,
               test_gemelo, test_meta_ads, test_search_console, test_seo, test_geo,
               test_insights, test_mercadopago, test_gemelo_robustez):
        _t()
    print("\n" + ("=" * 50))
    if _fallos:
        print(f"❌ {len(_fallos)} fallo(s): " + "; ".join(_fallos))
        sys.exit(1)
    print("✅ TODOS LOS TESTS PASARON")
