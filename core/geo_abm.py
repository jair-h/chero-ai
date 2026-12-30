"""GEO (Generative Engine Optimization) y ABM (Account-Based Marketing).

Dos capacidades nuevas del agente:
- GEO: contenido pensado para que las IA (ChatGPT, Google AI Overviews,
  Perplexity) CITEN al negocio cuando alguien pregunta por su rubro.
- ABM: marketing dirigido a EMPRESAS objetivo específicas (B2B), con mensajes
  personalizados por cuenta.

Solo construyen el prompt (texto) a partir del contexto del negocio; la llamada
al modelo y la UI viven en app.py, igual que el resto de capacidades.
"""
from __future__ import annotations


def prompt_geo(marca, nicho, producto, pais, cliente_ideal, tema):
    """Prompt para generar contenido 'citable por IA' (GEO)."""
    _tema = (tema or "").strip() or f"lo que vende {marca or 'el negocio'} ({nicho or ''})"
    return (
        "Eres experto en GEO (Generative Engine Optimization): lograr que ChatGPT, "
        "Google AI Overviews y Perplexity CITEN a un negocio cuando alguien pregunta "
        "por su rubro. No inventes datos; usa solo lo dado.\n"
        f"NEGOCIO:\n- Marca: {marca}\n- Rubro/nicho: {nicho}\n- Producto/servicio: {producto}\n"
        f"- País: {pais}\n- Cliente ideal: {cliente_ideal}\n"
        f"- Tema / pregunta típica del cliente: {_tema}\n\n"
        "Entrega en español y en markdown, listo para copiar:\n"
        "## 🎯 Respuesta que la IA debería citar\n"
        "Un párrafo breve y contundente que responde el tema como lo citaría una IA "
        "(claro, específico, con la marca como respuesta).\n\n"
        "## ❓ Preguntas y respuestas (FAQ)\n"
        "6-8 preguntas reales que haría el cliente sobre el tema, cada una con una "
        "respuesta corta y directa (así la IA extrae y cita).\n\n"
        "## 🧱 Datos estructurados (pégalo en tu web)\n"
        "Un bloque JSON-LD tipo FAQPage con esas preguntas/respuestas, listo para pegar.\n\n"
        "## 📌 Dónde publicarlo y cómo hacer que te citen\n"
        "5 pasos concretos (tu web/blog, Google Business, reseñas, menciones en sitios "
        "del rubro, mantener la info consistente) para que las IA te tomen como fuente."
    )


def prompt_abm(marca, nicho, producto, pais, cliente_ideal, empresas):
    """Prompt para un mini-playbook de ABM (marketing a empresas objetivo)."""
    _emp = (empresas or "").strip()
    if _emp:
        _bloque = (f"EMPRESAS OBJETIVO (una por línea o separadas por coma):\n{_emp}\n\n"
                   "Para CADA empresa objetivo entrega:\n"
                   "- Por qué encaja (hipótesis de necesidad basada en su rubro).\n"
                   "- Gancho de valor específico para ella.\n"
                   "- Secuencia de 3 toques: (1) email de apertura, (2) mensaje de "
                   "LinkedIn, (3) mensaje de WhatsApp/seguimiento. Cortos y personalizados.\n")
    else:
        _bloque = ("NO hay lista de empresas todavía. Entonces entrega:\n"
                   "- Perfil de la empresa ideal (ICP de cuenta): tamaño, rubro, señales "
                   "de que necesitan esto, quién decide.\n"
                   "- Cómo armar la lista de 10-20 empresas objetivo (dónde buscarlas).\n"
                   "- Una secuencia PLANTILLA de 3 toques (email, LinkedIn, WhatsApp) "
                   "con huecos [así] para personalizar por empresa.\n")
    return (
        "Eres experto en ABM (Account-Based Marketing) B2B: vender a EMPRESAS objetivo "
        "específicas con mensajes personalizados. No inventes datos de las empresas; si "
        "no los sabes, deja un hueco [así] para completar. Responde en español, markdown.\n"
        f"QUIEN VENDE:\n- Marca: {marca}\n- Rubro: {nicho}\n- Producto/servicio: {producto}\n"
        f"- País: {pais}\n- Cliente ideal: {cliente_ideal}\n\n"
        f"{_bloque}\n"
        "Cierra con 3 consejos para que la secuencia tenga respuesta (timing, "
        "personalización real, una sola llamada a la acción por mensaje)."
    )
