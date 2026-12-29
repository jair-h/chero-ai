"""Helpers del blog.

Nota: el blog pasó a ser DINÁMICO (el sitio lee los posts directo desde
Supabase, ver landing/blog/index.html y post.html). Por eso ya no se genera
HTML estático ni se publica por GitHub desde aquí. De este módulo solo queda
`slugify`, que el panel admin usa para armar la URL (slug) de cada post.
"""
import re
import unicodedata


def slugify(texto: str) -> str:
    """Convierte un título en un slug SEO: minúsculas, sin acentos, con guiones."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    t = t.lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t or "post"
