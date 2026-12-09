import os
import re
import time
 
URL_PLATEFORME = os.environ.get("V9_URL", "https://chatgpt.com/")
LANGUE = "fr-FR"
HEADLESS = os.environ.get("V9_HEADLESS", "0") == "1"      # False par défaut : fenêtre visible
FENETRE = {"width": 1280, "height": 900}
 
DELAI_SAISIE = 30           # s : la zone de saisie doit apparaître
DELAI_MAX_REPONSE = 180     # s : au-delà on garde ce qui est affiché et on passe à la question suivante
 
# Sélecteurs ChatGPT (essayés dans l'ordre)
SEL_SAISIE = ["#prompt-textarea", "div[contenteditable='true'][role='textbox']",
              "div[contenteditable='true']", "textarea"]
SEL_ENVOI = ["button[data-testid='send-button']", "#composer-submit-button"]
SEL_USER = "[data-message-author-role='user'], [data-turn='user']"
# [data-assistant-markdown] = sélecteur de la V7 (celui qui marche chez ChatGPT non connecté)
SEL_ASSISTANT = ("[data-message-author-role='assistant'], [data-turn='assistant'], "
                 "[data-assistant-markdown], div.markdown")
SEL_STOP = "button[data-testid='stop-button']"
SEL_COPIER = "button[data-testid='copy-turn-action-button']"
NOMS_COPIER = re.compile(r"^(Copier la réponse|Copy response|Copier|Copy)$", re.I)
BOUTONS_A_FERMER = ["Refuser les cookies non essentiels", "Reject non-essential",
                    "Rester déconnecté", "Stay logged out"]
 
# État de la page en une seule lecture : nb de messages, texte de la dernière réponse, bouton stop
JS_ETAT = """
([selUser, selAssistant, selStop]) => {
  const a = document.querySelectorAll(selAssistant);
  const dernier = a[a.length - 1];
  return { n_user: document.querySelectorAll(selUser).length, n_assistant: a.length,
           longueur: dernier ? (dernier.innerText || "").length : 0,
           stop: !!document.querySelector(selStop) };
}
"""
 
 
class ErreurNavigation(Exception):
    """Erreur avec le nom de l'étape qui a échoué (enregistrée dans meta.json)."""
 
 
# --------------------------------------------------------------------------- #
# 1. Fenêtre
# --------------------------------------------------------------------------- #
def ouvrir_fenetre(playwright):
    """Lance Chromium (fenêtre visible) et renvoie (navigateur, page). Une fenêtre par question."""
    options = {"headless": HEADLESS}
    if os.environ.get("V9_CHROMIUM"):          # chemin explicite de Chromium (facultatif)
        options["executable_path"] = os.environ["V9_CHROMIUM"]
    navigateur = playwright.chromium.launch(**options)
    contexte = navigateur.new_context(locale=LANGUE, viewport=FENETRE,
                                      permissions=["clipboard-read", "clipboard-write"])
    page = contexte.new_page()
    return navigateur, page
 
 
def _champ_saisie(page):
    for s in SEL_SAISIE:
        loc = page.locator(s).first
        try:
            if loc.is_visible():
                return loc
        except Exception:
            continue
    return None
 
 
def etat(page):
    return page.evaluate(JS_ETAT, [SEL_USER, SEL_ASSISTANT, SEL_STOP])
 
 
# --------------------------------------------------------------------------- #
# 2. ChatGPT
# --------------------------------------------------------------------------- #
def ouvrir_chatgpt(page, url=URL_PLATEFORME):
    """Charge ChatGPT (nouvelle conversation) et attend la zone de saisie."""
    page.goto(url, wait_until="domcontentloaded")
    limite = time.monotonic() + DELAI_SAISIE
    while time.monotonic() < limite:
        for nom in BOUTONS_A_FERMER:                 # bandeau cookies / invitation à se connecter
            try:
                b = page.get_by_role("button", name=nom)
                if b.count() and b.first.is_visible():
                    b.first.click(timeout=2000)
            except Exception:
                pass
        if _champ_saisie(page) is not None:
            return
        page.wait_for_timeout(500)
    raise ErreurNavigation("Zone de saisie introuvable (connexion demandée, captcha ?)")
 
 
# --------------------------------------------------------------------------- #
# 3. Envoi
# --------------------------------------------------------------------------- #
def _composeur_vide(page):
    """True si la zone de saisie est vide (= la question est partie)."""
    champ = _champ_saisie(page)
    if champ is None:
        return True
    try:
        return not (champ.inner_text(timeout=1000) or champ.input_value(timeout=1000) or "").strip()
    except Exception:
        try:
            return not (champ.inner_text(timeout=1000) or "").strip()
        except Exception:
            return False
 
 
def envoyer_question(page, question, journal=print):
    """
    Logique V7 : clic dans la zone de saisie, frappe de la question, Entrée.
    La question est considérée comme envoyée dès qu'UN de ces signes apparaît : zone de saisie vidée,
    nouveau message utilisateur, bouton stop, adresse /c/… ou bouton « Copier ».
    Si aucun signe n'est vu, on n'abandonne PAS : on passe quand même à l'attente de la réponse
    (qui a son propre délai max) et on le note dans meta.json.
    Renvoie {"confirme": bool, "signe": ...}.
    """
    champ = _champ_saisie(page)
    if champ is None:
        raise ErreurNavigation("Zone de saisie introuvable")
    n_avant = etat(page)["n_user"]
    url_avant = page.url
    champ.click(timeout=5000)
    page.keyboard.type(question, delay=15)          # comme en V7 (frappe réelle, reconnue par ChatGPT)
    page.wait_for_timeout(500)
    page.keyboard.press("Enter")
 
    t0 = time.monotonic()
    bouton_essaye = False
    while time.monotonic() - t0 < 15:
        e = etat(page)
        signes = {"message_utilisateur": e["n_user"] > n_avant, "bouton_stop": e["stop"],
                  "nouvelle_url": page.url != url_avant and "/c/" in page.url,
                  "zone_saisie_vide": _composeur_vide(page)}
        signe = next((nom for nom, vu in signes.items() if vu), None)
        if signe:
            return {"confirme": True, "signe": signe, "duree_s": round(time.monotonic() - t0, 2)}
        if not bouton_essaye and time.monotonic() - t0 > 3:   # Entrée sans effet : bouton d'envoi
            bouton_essaye = True
            for s in SEL_ENVOI:
                try:
                    page.locator(s).first.click(timeout=2000)
                    break
                except Exception:
                    continue
        page.wait_for_timeout(300)
    journal("      ⚠ envoi non confirmé, on attend quand même la réponse")
    return {"confirme": False, "signe": None, "duree_s": round(time.monotonic() - t0, 2)}
 
 
# --------------------------------------------------------------------------- #
# 4. Fin de la réponse (logique V6/V7 : bouton « Copier la réponse » + presse-papiers)
# --------------------------------------------------------------------------- #
def _lire_presse_papiers(page):
    try:
        return page.evaluate("() => navigator.clipboard.readText()") or ""
    except Exception:
        return ""
 
 
def attendre_reponse(page, question, journal=print):
    """
    Le bouton « Copier la réponse » n'apparaît que lorsque la réponse est terminée.
    Renvoie (detection, texte_copie). detection = {methode, duree_s, n_clics}.
    Ne bloque jamais : après DELAI_MAX_REPONSE s on garde ce qui est affiché.
    """
    try:
        page.evaluate("() => navigator.clipboard.writeText('')")
    except Exception:
        pass
    bouton = page.locator(SEL_COPIER).or_(page.get_by_role("button", name=NOMS_COPIER))
    t0 = time.monotonic()
    n_clics, dernier_log = 0, 0
    while True:
        t = time.monotonic() - t0
        n = bouton.count()
        if n > 0:
            try:
                bouton.last.click(timeout=3000)
                n_clics += 1
                page.wait_for_timeout(300)
                texte = _lire_presse_papiers(page)
            except Exception:
                texte = ""
            if texte.strip() and texte.strip() != question.strip():
                return {"methode": "bouton_copier", "duree_s": round(t, 2), "n_clics": n_clics}, texte
        e = etat(page)
        # bouton présent mais presse-papiers illisible : on se contente du texte de la page
        if n_clics >= 5 and e["longueur"] > 0 and not e["stop"]:
            return {"methode": "bouton_copier_sans_presse_papiers", "duree_s": round(t, 2), "n_clics": n_clics}, ""
        if t >= DELAI_MAX_REPONSE:
            if e["longueur"] > 0:
                return {"methode": "delai_max", "duree_s": round(t, 2), "n_clics": n_clics}, ""
            raise ErreurNavigation(f"Aucune réponse après {DELAI_MAX_REPONSE} s")
        if t - dernier_log >= 10:
            dernier_log = t
            journal(f"      … réponse en cours ({t:.0f} s, {e['longueur']} caractères affichés)")
        page.wait_for_timeout(500)
 