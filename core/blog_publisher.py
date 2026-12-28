"""Publicador del blog de Tentakul.

Convierte un post del dashboard (tabla `blog_posts`) en una página HTML
estática idéntica a los artículos hechos a mano, y la sube al repo de GitHub
(carpeta landing/blog/). Al hacer commit en `main`, Cloudflare Pages publica
el cambio solo. Así el blog es editable desde el panel, pero sigue siendo
HTML estático -> excelente para SEO.

No depende de Streamlit; solo de `requests` (ya está en requirements).
"""

from __future__ import annotations

import base64
import html as _html
import re
import unicodedata
from datetime import datetime, timezone

import requests

# ── Configuración del sitio ─────────────────────────────────────────────────
SITIO = "https://tentakul.com"
BLOG_DIR = "landing/blog"          # carpeta dentro del repo
INDEX_PATH = f"{BLOG_DIR}/index.html"
SITEMAP_PATH = "landing/sitemap.xml"
OG_IMAGE = f"{SITIO}/og-image.png"

# Marcadores que delimitan el bloque autogenerado (NO borrar del index/sitemap)
POSTS_START = "<!-- AUTO-POSTS:START -->"
POSTS_END = "<!-- AUTO-POSTS:END -->"
SM_START = "<!-- AUTO-BLOG:START -->"
SM_END = "<!-- AUTO-BLOG:END -->"

_MESES = ["", "ene", "feb", "mar", "abr", "may", "jun",
          "jul", "ago", "sep", "oct", "nov", "dic"]


# ── Utilidades ──────────────────────────────────────────────────────────────
def slugify(texto: str) -> str:
    """Convierte un título en un slug SEO: minúsculas, sin acentos, con guiones."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    t = t.lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t or "post"


def estimar_minutos(cuerpo: str) -> int:
    palabras = len(re.sub(r"<[^>]+>", " ", cuerpo or "").split())
    return max(1, round(palabras / 200))


def _cuerpo_a_html(cuerpo: str) -> str:
    """Si el autor escribió texto plano, lo convierte en párrafos. Si ya trae
    HTML (<p>, <ul>…), lo respeta."""
    cuerpo = (cuerpo or "").strip()
    if not cuerpo:
        return "<p></p>"
    if "<" in cuerpo and ">" in cuerpo:
        return cuerpo
    bloques = [b.strip() for b in re.split(r"\n\s*\n", cuerpo) if b.strip()]
    return "\n    ".join(f"<p>{_html.escape(b)}</p>" for b in bloques)


def _descripcion(post: dict) -> str:
    d = (post.get("descripcion") or "").strip()
    if d:
        return d
    texto = re.sub(r"<[^>]+>", " ", post.get("cuerpo") or "")
    texto = re.sub(r"\s+", " ", texto).strip()
    return (texto[:155] + "…") if len(texto) > 156 else texto


def get_slug(post: dict) -> str:
    return (post.get("slug") or "").strip() or slugify(post.get("titulo", ""))


# ── Render de una tarjeta (para el índice y "sigue leyendo") ─────────────────
def render_card(post: dict) -> str:
    slug = get_slug(post)
    tag = _html.escape((post.get("tag") or "Artículo").strip() or "Artículo")
    titulo = _html.escape((post.get("titulo") or "").strip())
    desc = _html.escape(_descripcion(post))
    return (
        f'    <a class="post-card" href="/blog/{slug}">'
        f'<span class="tag">{tag}</span>'
        f'<h3>{titulo}</h3>'
        f'<p>{desc}</p></a>'
    )


def render_index_cards(posts: list[dict]) -> str:
    """Bloque de tarjetas (más reciente / menor orden primero) para el índice."""
    if not posts:
        return ""
    ordenados = sorted(
        posts,
        key=lambda p: (int(p.get("orden") or 0), -(_ts(p.get("created_at")))),
    )
    return "\n" + "\n".join(render_card(p) for p in ordenados) + "\n  "


def _ts(valor) -> float:
    try:
        return datetime.fromisoformat(str(valor).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


# ── Render del artículo completo ─────────────────────────────────────────────
def render_article_html(post: dict, relacionados: list[dict] | None = None) -> str:
    slug = get_slug(post)
    lang = (post.get("lang") or "es").strip() or "es"
    titulo = (post.get("titulo") or "").strip()
    titulo_esc = _html.escape(titulo)
    tag = _html.escape((post.get("tag") or "Artículo").strip() or "Artículo")
    desc = _descripcion(post)
    desc_esc = _html.escape(desc)
    url = f"{SITIO}/blog/{slug}"
    minutos = estimar_minutos(post.get("cuerpo", ""))
    ahora = datetime.now(timezone.utc)
    fecha_iso = (post.get("created_at") or ahora.isoformat())[:10]
    try:
        _d = datetime.fromisoformat(str(post.get("created_at") or ahora.isoformat()).replace("Z", "+00:00"))
    except Exception:
        _d = ahora
    actualizado = f"{_MESES[_d.month]} {_d.year}"
    cuerpo_html = _cuerpo_a_html(post.get("cuerpo", ""))

    rel_html = ""
    rels = [r for r in (relacionados or []) if get_slug(r) != slug][:2]
    if rels:
        tarjetas = "\n        ".join(
            f'<a class="post-card" href="/blog/{get_slug(r)}">'
            f'<span class="tag">{_html.escape((r.get("tag") or "Artículo"))}</span>'
            f'<h3>{_html.escape((r.get("titulo") or ""))}</h3>'
            f'<p>{_html.escape(_descripcion(r))}</p></a>'
            for r in rels
        )
        rel_html = (
            '\n    <div class="related">\n'
            '      <h2 class="section-title">Sigue leyendo</h2>\n'
            f'      <div class="posts">\n        {tarjetas}\n      </div>\n'
            '    </div>'
        )

    ld = (
        '{"@context":"https://schema.org","@type":"Article",'
        f'"headline":{_json(titulo)},"description":{_json(desc)},'
        '"author":{"@type":"Organization","name":"Tentakul"},'
        '"publisher":{"@type":"Organization","name":"Tentakul","url":"https://tentakul.com"},'
        f'"mainEntityOfPage":{_json(url)},"datePublished":{_json(fecha_iso)}'
        + (f',"image":{_json(post.get("imagen_url"))}' if post.get("imagen_url") else "")
        + "}"
    )

    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo_esc} · Tentakul</title>
<meta name="description" content="{desc_esc}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{titulo_esc}">
<meta property="og:description" content="{desc_esc}">
<meta property="og:image" content="{_html.escape(post.get('imagen_url') or OG_IMAGE)}">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500..800&family=Figtree:wght@400;500;600;700&display=swap">
<link rel="stylesheet" href="/blog/blog.css">
<script type="application/ld+json">
{ld}
</script>
</head>
<body>
<header class="nav"><div class="wrap nav-in">
  <a class="logo" href="/"><span class="mark">🐙</span> Tentakul</a>
  <nav class="nav-menu"><a href="/#producto">Producto</a><a href="/#precios">Precios</a><a href="/blog" class="on">Blog</a></nav>
  <div class="nav-right"><a class="btn btn-primary btn-sm" href="/#precios">Probar gratis</a></div>
</div></header>

<article class="post wrap wrap-narrow">
  <div class="breadcrumb"><a href="/blog">← Blog</a> · {tag}</div>
  <div class="post-head">
    <span class="tag">{tag}</span>
    <h1>{titulo_esc}</h1>
    <div class="meta">{minutos} min de lectura · Actualizado {actualizado}</div>
  </div>

  <div class="post-body">
    {cuerpo_html}

    <div class="cta-box">
      <h3>Deja de adivinar tu marketing 🐙</h3>
      <p>El Gemelo Digital de Tentakul simula cuánto venderás antes de gastar, y crea tu contenido y campañas con IA. Pruébalo gratis.</p>
      <a class="btn btn-primary" href="/#precios">Probar Tentakul gratis</a>
    </div>
{rel_html}
  </div>
</article>

<footer class="footer"><div class="wrap">
  <a class="logo" href="/"><span class="mark">🐙</span> Tentakul</a>
  <div class="footer-links"><a href="/">Inicio</a><a href="/blog">Blog</a><a href="/#precios">Precios</a><a href="/privacy.html">Privacidad</a><a href="/terms.html">Términos</a></div>
  <p style="margin-top:1rem">© {ahora.year} Tentakul · Marketing con IA para tu negocio.</p>
</div></footer>
</body>
</html>
"""


def _json(valor) -> str:
    """Serializa un string como literal JSON seguro (para el JSON-LD)."""
    import json as _j
    return _j.dumps("" if valor is None else str(valor), ensure_ascii=False)


# ── Cliente mínimo de la API de GitHub (Contents) ───────────────────────────
class GitHubRepo:
    def __init__(self, token: str, owner: str, repo: str, branch: str = "main"):
        self.base = f"https://api.github.com/repos/{owner}/{repo}/contents"
        self.branch = branch
        self.h = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "tentakul-blog-publisher",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def get(self, path: str):
        """Devuelve (sha, texto) o (None, None) si no existe."""
        r = requests.get(f"{self.base}/{path}", headers=self.h,
                         params={"ref": self.branch}, timeout=30)
        if r.status_code == 404:
            return None, None
        r.raise_for_status()
        j = r.json()
        contenido = base64.b64decode(j["content"]).decode("utf-8")
        return j["sha"], contenido

    def put(self, path: str, texto: str, mensaje: str, sha: str | None = None):
        body = {
            "message": mensaje,
            "content": base64.b64encode(texto.encode("utf-8")).decode("ascii"),
            "branch": self.branch,
        }
        if sha:
            body["sha"] = sha
        r = requests.put(f"{self.base}/{path}", headers=self.h, json=body, timeout=30)
        r.raise_for_status()
        return r.json()

    def delete(self, path: str, mensaje: str, sha: str):
        body = {"message": mensaje, "sha": sha, "branch": self.branch}
        r = requests.delete(f"{self.base}/{path}", headers=self.h, json=body, timeout=30)
        if r.status_code not in (200, 404):
            r.raise_for_status()


def _reemplazar_bloque(texto: str, inicio: str, fin: str, nuevo: str) -> str:
    patron = re.compile(re.escape(inicio) + r".*?" + re.escape(fin), re.DOTALL)
    reemplazo = f"{inicio}{nuevo}{fin}"
    if patron.search(texto):
        return patron.sub(lambda _m: reemplazo, texto)
    return texto  # sin marcadores: no toca el archivo


def _bloque_sitemap(posts: list[dict]) -> str:
    hoy = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    urls = []
    for p in posts:
        slug = get_slug(p)
        urls.append(
            f"\n  <url><loc>{SITIO}/blog/{slug}</loc>"
            f"<lastmod>{hoy}</lastmod><priority>0.7</priority></url>"
        )
    return "".join(urls) + "\n  "


# ── API de alto nivel usada por el dashboard ────────────────────────────────
def sincronizar(repo: GitHubRepo, post: dict, publicados: list[dict],
                borrar: bool = False) -> str:
    """Publica/actualiza (o borra) el artículo `post` y regenera el índice y el
    sitemap con la lista `publicados` (todos los posts publicados). Devuelve un
    resumen de texto. Lanza excepción si algo falla."""
    slug = get_slug(post)
    art_path = f"{BLOG_DIR}/{slug}.html"
    acciones = []

    if borrar:
        sha, _ = repo.get(art_path)
        if sha:
            repo.delete(art_path, f"blog: borrar {slug}", sha)
            acciones.append(f"borrado {slug}.html")
    else:
        html_art = render_article_html(post, relacionados=[p for p in publicados if get_slug(p) != slug])
        sha, actual = repo.get(art_path)
        if actual != html_art:
            repo.put(art_path, html_art, f"blog: publicar {slug}", sha)
            acciones.append(f"{'actualizado' if sha else 'creado'} {slug}.html")

    # Regenerar índice
    sha_idx, idx = repo.get(INDEX_PATH)
    if idx is not None:
        nuevo_idx = _reemplazar_bloque(idx, POSTS_START, POSTS_END, render_index_cards(publicados))
        if nuevo_idx != idx:
            repo.put(INDEX_PATH, nuevo_idx, "blog: actualizar índice", sha_idx)
            acciones.append("índice")

    # Regenerar sitemap
    sha_sm, sm = repo.get(SITEMAP_PATH)
    if sm is not None and SM_START in sm:
        nuevo_sm = _reemplazar_bloque(sm, SM_START, SM_END, _bloque_sitemap(publicados))
        if nuevo_sm != sm:
            repo.put(SITEMAP_PATH, nuevo_sm, "blog: actualizar sitemap", sha_sm)
            acciones.append("sitemap")

    return "Publicado: " + ", ".join(acciones) if acciones else "Sin cambios que publicar."
