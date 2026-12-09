"""
capture_v9.py
Preuves brutes de la réponse affichée :
  - recuperer_html : HTML de la dernière question + de la dernière réponse (avec carrousel produits, pastilles de citation, images…)
  - capturer_png   : capture PNG de la question et de toute la réponse
"""
from navigation_v9 import FENETRE, SEL_ASSISTANT, SEL_USER
 
HAUTEUR_MAX_CAPTURE = 16000   # px
# True : la fenêtre est agrandie un instant pour photographier TOUTE la réponse (la page « saute »
# et la barre latérale de ChatGPT peut disparaître pendant 1 s : c'est normal, ce n'est pas un plantage).
# False : capture simple de ce qui est visible à l'écran (rien ne bouge, mais réponse longue coupée).
CAPTURE_COMPLETE = True
TOUR = "article, [data-testid^='conversation-turn-']"     # bloc complet d'un message
 
# Marque la dernière question et la dernière réponse (attribut data-v9) et renvoie leur HTML
JS_MARQUER = """
([selUser, selAssistant, tour]) => {
  document.querySelectorAll('[data-v9]').forEach(e => e.removeAttribute('data-v9'));
  const dernier = (s) => { const l = document.querySelectorAll(s); return l[l.length - 1] || null; };
  const bloc = (e) => (e && e.closest(tour)) || e;
  const u = bloc(dernier(selUser)), a = bloc(dernier(selAssistant));
  if (a) a.setAttribute('data-v9', 'reponse');
  if (u && u !== a) u.setAttribute('data-v9', 'question');
  return { question: u && u !== a ? u.outerHTML : "", reponse: a ? a.outerHTML : "" };
}
"""
# Rectangle couvrant la question et la réponse marquées
JS_ZONE = """
() => {
  const els = Array.from(document.querySelectorAll('[data-v9]'));
  if (!els.length) return null;
  const r = els.map(e => e.getBoundingClientRect());
  const top = Math.min(...r.map(x => x.top)), bottom = Math.max(...r.map(x => x.bottom));
  const left = Math.max(0, Math.min(...r.map(x => x.left)));
  const right = Math.min(innerWidth, Math.max(...r.map(x => x.right)));
  return { top, bottom, left, width: right - left, height: bottom - top };
}
"""
# Masque la zone de saisie et l'en-tête pendant la capture (sinon ils recouvrent la réponse)
CSS_CAPTURE = "#thread-bottom-container, #page-header, form:has(#prompt-textarea) { visibility: hidden !important; }"
 
 
def recuperer_html(page):
    """
    Renvoie un petit document HTML : <div data-v9="question">…</div><div data-v9="reponse">…</div>.
    Renvoie "" si aucune réponse n'est repérée dans la page : l'extraction se fait alors à partir
    du texte copié avec le bouton « Copier la réponse » (logique V7), rien n'est perdu.
    """
    parties = page.evaluate(JS_MARQUER, [SEL_USER, SEL_ASSISTANT, TOUR])
    if not parties["reponse"]:
        return ""
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>\n"
            f"<div data-v9-zone='question'>{parties['question']}</div>\n"
            f"<div data-v9-zone='reponse'>{parties['reponse']}</div>\n"
            "</body></html>")
 
 
def capturer_png(page, chemin):
    """
    Capture la question + la réponse. ChatGPT fait défiler la conversation dans un conteneur interne :
    on agrandit la fenêtre à la hauteur de la zone, on capture, puis on remet la taille d'origine.
    Sans zone marquée (ex. échec), capture simplement l'écran visible.
    """
    if not page.evaluate("() => !!document.querySelector('[data-v9]')"):
        page.evaluate(JS_MARQUER, [SEL_USER, SEL_ASSISTANT, TOUR])
    zone = page.evaluate(JS_ZONE)
    if not zone or not CAPTURE_COMPLETE:
        page.screenshot(path=str(chemin), timeout=15_000)
        return {"partielle": False, "ecran_visible": True}
 
    taille = page.viewport_size or dict(FENETRE)
    hauteur = min(max(taille["height"], int(zone["height"]) + 300), HAUTEUR_MAX_CAPTURE)
    style = page.add_style_tag(content=CSS_CAPTURE)
    try:
        page.set_viewport_size({"width": taille["width"], "height": hauteur})
        page.wait_for_timeout(800)
        page.evaluate("() => document.querySelector('[data-v9]').scrollIntoView({block: 'start'})")
        page.wait_for_timeout(300)
        z = page.evaluate(JS_ZONE)
        haut, bas = max(z["top"] - 12, 0), min(z["bottom"] + 12, hauteur)
        page.screenshot(path=str(chemin), animations="disabled", timeout=15_000,
                        clip={"x": z["left"], "y": haut, "width": z["width"], "height": bas - haut})
        return {"partielle": z["top"] < -1 or z["bottom"] > hauteur + 1,
                "largeur_px": int(z["width"]), "hauteur_px": int(bas - haut)}
    finally:
        page.set_viewport_size(taille)
        style.evaluate("e => e.remove()")
 