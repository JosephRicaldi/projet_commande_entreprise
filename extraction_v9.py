"""
extraction_v9.py
HTML de la réponse -> données structurées (sans navigateur : fonctionne aussi sur un HTML enregistré).
  extraire(html, texte_copie) renvoie le contenu de extraction.json :
    question, texte, texte_copie (markdown du bouton « Copier »), titres, listes, liens, tableaux,
    citations, produits, images, formats_detectes, statistiques, html (HTML brut de la réponse).

Test rapide sur un fichier : python extraction_v9.py page.html   (ou reponse.md = texte copié)
"""
import json
import re
import sys
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from bs4 import BeautifulSoup, NavigableString, Tag

SEUIL_COURTE = 80     # mots
SEUIL_LONGUE = 300

SEL_MARKDOWN = ["[data-assistant-markdown]", "div.markdown", ".markdown"]
BALISES_IGNOREES = {"script", "style", "svg", "button", "noscript", "template", "input", "textarea",
                    "select", "canvas", "video", "audio", "iframe"}
BALISES_BLOC = {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li",
                "pre", "blockquote", "table", "tr", "hr", "figure", "figcaption"}
_ESPACES = re.compile(r"[ \t\r\f\v ​]+")
_RE_PRIX = re.compile(r"(?:[€$£]\s?\d[\d\s .,]*\d?|\d[\d\s .,]*\s?(?:€|EUR|USD|\$|£))", re.I)


# --------------------------------------------------------------------------- #
# Utilitaires
# --------------------------------------------------------------------------- #
def nettoyer_url(url):
    """Retire les paramètres de suivi utm_* (ex. ?utm_source=chatgpt.com)."""
    p = urlparse(url)
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    return urlunparse(p._replace(query=urlencode(q)))


def domaine_de(url):
    d = urlparse(url).netloc.lower()
    return d[4:] if d.startswith("www.") else d


def _est_http(url):
    return bool(url) and url.strip().lower().startswith(("http://", "https://"))


def _est_pastille(el):
    """True si l'élément est dans une pastille de citation de ChatGPT."""
    return any(isinstance(p, Tag) and "citation" in (p.get("data-testid") or "").lower() for p in [el, *el.parents])


def _ignore(el):
    """True si l'élément (ou un parent) ne fait pas partie du texte lisible."""
    while isinstance(el, Tag):
        if el.name in BALISES_IGNOREES or "sr-only" in (el.get("class") or []):
            return True
        if "citation" in (el.get("data-testid") or "").lower():
            return True
        el = el.parent
    return False


def _texte(el):
    """Texte d'un élément sur une ligne, sans pastilles ni boutons."""
    morceaux = []
    for n in el.descendants:
        if isinstance(n, NavigableString):
            if type(n) is NavigableString and not _ignore(n.parent):
                morceaux.append(str(n))
        elif n.name == "br" or n.name in BALISES_BLOC:
            morceaux.append(" ")
    return _ESPACES.sub(" ", "".join(morceaux)).strip()


def _dans(el, racines):
    return any(r is el or r in el.parents for r in racines)


# --------------------------------------------------------------------------- #
# Texte lisible (titres, paragraphes, listes « - », tableaux « | »)
# --------------------------------------------------------------------------- #
def _rendre(el, sortie, niveau=0):
    for enfant in el.children:
        if isinstance(enfant, NavigableString):
            if type(enfant) is NavigableString:
                sortie.append(_ESPACES.sub(" ", str(enfant).replace("\n", " ")))
            continue
        if not isinstance(enfant, Tag) or _ignore(enfant):
            continue
        nom = enfant.name
        if nom == "br":
            sortie.append("\n")
        elif nom == "pre":
            sortie.append("\n\n" + (enfant.find("code") or enfant).get_text().strip("\n") + "\n\n")
        elif nom == "table":
            sortie.append("\n\n")
            for tr in enfant.find_all("tr"):
                sortie.append("| " + " | ".join(_texte(c) for c in tr.find_all(["th", "td"])) + " |\n")
            sortie.append("\n")
        elif nom in ("ul", "ol"):
            sortie.append("\n" if niveau == 0 else "")
            for i, li in enumerate(enfant.find_all("li", recursive=False), start=1):
                puce = f"{i}." if nom == "ol" else "-"
                sortie.append("\n" + "  " * niveau + puce + " ")
                _rendre(li, sortie, niveau + 1)
            sortie.append("\n\n" if niveau == 0 else "")
        elif nom in BALISES_BLOC:
            sep = "\n" if nom in ("div", "li", "tr") else "\n\n"
            if nom.startswith("h") and nom[1:].isdigit():
                sortie.append("\n\n" + "#" * int(nom[1]) + " ")
            elif niveau == 0 or nom != "p":
                sortie.append(sep)
            _rendre(enfant, sortie, niveau)
            sortie.append(sep if niveau == 0 or nom != "p" else "")
        else:
            _rendre(enfant, sortie, niveau)


def texte_lisible(racines):
    sortie = []
    for r in racines:
        _rendre(r, sortie)
        sortie.append("\n\n")
    lignes = [re.sub(r"(?<=\S) {2,}", " ", l.rstrip()) for l in "".join(sortie).split("\n")]
    lignes = [re.sub(r" +([.,])", r"\1", l) for l in lignes]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lignes)).strip()


# --------------------------------------------------------------------------- #
# Éléments structurés
# --------------------------------------------------------------------------- #
def extraire_titres(racines):
    return [{"niveau": int(h.name[1]), "texte": _texte(h)}
            for r in racines for h in r.find_all(re.compile(r"^h[1-6]$")) if _texte(h)]


def extraire_listes(racines):
    """Chaque liste : {type (ul/ol), niveau (0 = principale), elements [...]}."""
    listes = []
    for r in racines:
        for lst in r.find_all(["ul", "ol"]):
            niveau = len([p for p in lst.parents if p.name in ("ul", "ol") and _dans(p, racines)])
            elements = []
            for li in lst.find_all("li", recursive=False):
                copie = BeautifulSoup(str(li), "html.parser")
                for sous in copie.find_all(["ul", "ol"]):
                    sous.decompose()
                elements.append(_texte(copie))
            listes.append({"type": lst.name, "niveau": niveau, "elements": elements})
    return listes


def extraire_liens(zone, racines):
    liens = []
    for a in zone.find_all("a", href=True):
        url = a["href"].strip()
        if not _est_http(url):
            continue
        pastille = _est_pastille(a)
        liens.append({
            "texte": _ESPACES.sub(" ", a.get_text(" ")).strip() if pastille else _texte(a),
            "url": url, "url_propre": nettoyer_url(url), "domaine": domaine_de(url),
            "type": "citation" if pastille else "lien",
            "zone": "texte" if _dans(a, racines) else "hors_texte",     # hors_texte = carrousel, cartes…
        })
    return liens


def extraire_tableaux(racines):
    tableaux = []
    for r in racines:
        for table in r.find_all("table"):
            lignes_tr = table.find_all("tr")
            if not lignes_tr:
                continue
            en_tetes, corps = [], lignes_tr
            if lignes_tr[0].find("th") and not lignes_tr[0].find("td"):
                en_tetes, corps = [_texte(c) for c in lignes_tr[0].find_all("th")], lignes_tr[1:]
            lignes = [[_texte(c) for c in tr.find_all(["th", "td"])] for tr in corps]
            lignes = [l for l in lignes if any(l)]
            n_col = max([len(en_tetes)] + [len(l) for l in lignes])
            tableaux.append({"index": len(tableaux) + 1, "en_tetes": en_tetes,
                             "lignes": [l + [""] * (n_col - len(l)) for l in lignes],
                             "n_lignes": len(lignes), "n_colonnes": n_col})
    return tableaux


def extraire_citations(liens):
    """Sources citées par ChatGPT (pastilles de citation), sans doublons."""
    citations, vues = [], set()
    for l in liens:
        if l["type"] != "citation" or l["url_propre"] in vues:
            continue
        vues.add(l["url_propre"])
        site = re.sub(r"\s*\+\d+$", "", l["texte"]) or l["domaine"]
        citations.append({"rang": len(citations) + 1, "site": site, "url": l["url"],
                          "url_propre": l["url_propre"], "domaine": l["domaine"]})
    return citations


def _est_icone(img):
    src = (img.get("src") or "").lower()
    try:
        largeur = int(str(img.get("width") or "0").replace("px", ""))
    except ValueError:
        largeur = 0
    return "favicon" in src or "favicon" in " ".join(img.get("class") or []) or 0 < largeur <= 32 or _est_pastille(img)


def extraire_images(zone):
    return [{"src": img["src"].strip(), "alt": (img.get("alt") or "").strip(),
             "type": "icone" if _est_icone(img) else "contenu"}
            for img in zone.find_all("img") if (img.get("src") or "").strip()]


def _morceaux(el):
    m = []
    for n in el.find_all(string=True):
        s = _ESPACES.sub(" ", str(n)).strip()
        if type(n) is NavigableString and s and not _ignore(n.parent) and s not in m:
            m.append(s)
    return m


def extraire_produits(zone, racines):
    """
    Fiches produit (carrousel / cartes) : une image + un prix dans un même bloc, hors du texte.
    On part de chaque image et on remonte (4 niveaux max.) jusqu'au premier bloc qui contient un prix.
    """
    produits, vus = [], set()
    for img in zone.find_all("img"):
        src = (img.get("src") or "").strip()
        if not src or _est_icone(img):
            continue
        carte = None
        for parent in list(img.parents)[:4]:
            if not isinstance(parent, Tag) or parent in racines or any(parent in r.parents for r in racines):
                break
            if _RE_PRIX.search(" ".join(_morceaux(parent))):
                carte = parent
                break
        if carte is None or id(carte) in vus or len([i for i in carte.find_all("img") if not _est_icone(i)]) > 1:
            continue
        vus.add(id(carte))
        m = _morceaux(carte)
        prix = next((_RE_PRIX.search(x).group(0).strip() for x in m if _RE_PRIX.search(x)), "")
        nom = (img.get("alt") or "").strip() or next((x for x in m if not _RE_PRIX.search(x)), "")
        autres = [x for x in m if x != nom and not _RE_PRIX.search(x)]
        lien = carte if carte.name == "a" and carte.get("href") else carte.find("a", href=True)
        url = lien["href"].strip() if lien is not None and _est_http(lien.get("href")) else ""
        produits.append({"nom": nom, "prix": prix, "marchand": autres[-1] if autres else "",
                         "url": url, "domaine": domaine_de(url) if url else "", "image": src})
    return produits



# --------------------------------------------------------------------------- #
# Extraction depuis le texte copié (Markdown du bouton « Copier la réponse ») : logique V6/V7.
# Utilisée quand le HTML de la réponse est absent ou incomplet.
# --------------------------------------------------------------------------- #
RE_LIEN_MD = re.compile(r"\[([^\]]+)\]\(\s*<?([^)>\s]+)>?[^)]*\)")
RE_URL_NUE = re.compile(r"https?://[^\s<>)\]]+")


def normaliser_markdown(texte):
    """Supprime les lignes vides entre les lignes d'un tableau (copie ChatGPT) et les sauts répétés."""
    lignes = (texte or "").replace("\r\n", "\n").split("\n")
    sortie = []
    for i, ligne in enumerate(lignes):
        if not ligne.strip():
            prec = next((x for x in reversed(sortie) if x.strip()), None)
            suiv = next((x for x in lignes[i + 1:] if x.strip()), None)
            if prec and suiv and prec.strip().startswith("|") and suiv.strip().startswith("|"):
                continue
        sortie.append(ligne)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(sortie)).strip()


def _cellules(ligne):
    l = ligne.strip().strip("|")
    return [c.strip() for c in l.split("|")]


def _est_separateur(ligne):
    l = ligne.replace(" ", "")
    return bool(l) and "---" in l and set(l) <= set("|:-")


def extraire_markdown(md):
    """Texte copié -> mêmes clés que l'extraction HTML (titres, listes, liens, tableaux, citations)."""
    md = normaliser_markdown(md)
    lignes = md.split("\n")
    titres = [{"niveau": len(m.group(1)), "texte": m.group(2).strip()}
              for m in (re.match(r"^\s*(#{1,6})\s+(.*)$", l) for l in lignes) if m]
    for t in titres:
        t["texte"] = re.sub(r"(\*\*|__|`)", "", t["texte"])

    listes, courante = [], None
    for l in lignes:
        m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", l)
        if m:
            niveau = len(m.group(1).replace("\t", "    ")) // 2
            type_ = "ol" if m.group(2)[0].isdigit() else "ul"
            if courante is None or courante["niveau"] != niveau or courante["type"] != type_:
                courante = {"type": type_, "niveau": niveau, "elements": []}
                listes.append(courante)
            courante["elements"].append(re.sub(r"(\*\*|__|`)", "", RE_LIEN_MD.sub(r"\1", m.group(3))).strip())
        elif l.strip():
            courante = None

    tableaux, i = [], 0
    while i < len(lignes):
        if lignes[i].strip().startswith("|") and i + 1 < len(lignes) and _est_separateur(lignes[i + 1]):
            en_tetes = _cellules(lignes[i])
            i += 2
            donnees = []
            while i < len(lignes) and lignes[i].strip().startswith("|"):
                c = _cellules(lignes[i])
                donnees.append((c + [""] * len(en_tetes))[:len(en_tetes)])
                i += 1
            tableaux.append({"index": len(tableaux) + 1, "en_tetes": en_tetes, "lignes": donnees,
                             "n_lignes": len(donnees), "n_colonnes": len(en_tetes)})
        else:
            i += 1

    liens = []
    for texte, url in RE_LIEN_MD.findall(md):
        if _est_http(url):
            citation = "utm_source=chatgpt.com" in url     # sources ajoutées par la recherche web
            liens.append({"texte": texte.strip(), "url": url, "url_propre": nettoyer_url(url),
                          "domaine": domaine_de(url), "type": "citation" if citation else "lien", "zone": "texte"})
    for url in RE_URL_NUE.findall(RE_LIEN_MD.sub(" ", md)):
        url = url.rstrip(".,;")
        liens.append({"texte": "", "url": url, "url_propre": nettoyer_url(url), "domaine": domaine_de(url),
                      "type": "citation" if "utm_source=chatgpt.com" in url else "lien", "zone": "texte"})

    texte = RE_LIEN_MD.sub(r"\1", md)
    texte = re.sub(r"(\*\*|__|`)", "", texte)
    return {"texte": texte.strip(), "titres": titres, "listes": listes, "liens": liens,
            "tableaux": tableaux, "citations": extraire_citations(liens)}

# --------------------------------------------------------------------------- #
# Point d'entrée
# --------------------------------------------------------------------------- #
def extraire(html, texte_copie=""):
    """
    Deux sources, comme en V7 + HTML :
      - le HTML de la réponse (structure fine : produits, images, citations en pastilles) ;
      - le texte copié par le bouton « Copier la réponse » (toujours fiable).
    Pour chaque champ on garde le HTML s'il a donné un résultat, sinon le texte copié.
    """
    soup = BeautifulSoup(html or "", "html.parser")
    zone_q = soup.select_one("[data-v9-zone='question']")
    zone_r = soup.select_one("[data-v9-zone='reponse']") or soup.body or soup
    racines = []
    for sel in SEL_MARKDOWN:
        trouves = zone_r.select(sel)
        if trouves:
            racines = [t for t in trouves if not any(p in trouves for p in t.parents)]
            break
    racines = racines or [zone_r]

    depuis_html = {
        "texte": texte_lisible(racines) if html else "",
        "titres": extraire_titres(racines),
        "listes": extraire_listes(racines),
        "liens": extraire_liens(zone_r, racines),
        "tableaux": extraire_tableaux(racines),
    }
    depuis_html["citations"] = extraire_citations(depuis_html["liens"])
    depuis_copie = extraire_markdown(texte_copie)

    donnees, source = {}, {}
    for cle in ("texte", "titres", "listes", "liens", "tableaux", "citations"):
        if depuis_html[cle]:
            donnees[cle], source[cle] = depuis_html[cle], "html"
        elif depuis_copie[cle]:
            donnees[cle], source[cle] = depuis_copie[cle], "texte_copie"
        else:
            donnees[cle], source[cle] = depuis_html[cle], "-"
    images = extraire_images(zone_r) if html else []
    produits = extraire_produits(zone_r, racines) if html else []

    texte, titres, listes, liens = donnees["texte"], donnees["titres"], donnees["listes"], donnees["liens"]
    tableaux, citations = donnees["tableaux"], donnees["citations"]
    n_mots = len(re.findall(r"\w+", texte))
    longueur = "courte" if n_mots <= SEUIL_COURTE else ("longue" if n_mots >= SEUIL_LONGUE else "moyenne")
    formats = [longueur] + [nom for nom, present in (
        ("titres", titres), ("liste", listes), ("tableau", tableaux), ("citations", citations),
        ("produits", produits), ("liens", [l for l in liens if l["type"] == "lien"]),
        ("images", [i for i in images if i["type"] == "contenu"])) if present]

    return {
        "question": _texte(zone_q) if zone_q is not None else "",
        "texte": texte,
        "texte_copie": texte_copie,
        "titres": titres,
        "listes": listes,
        "liens": liens,
        "tableaux": tableaux,
        "citations": citations,
        "produits": produits,
        "images": images,
        "formats_detectes": formats,
        "source_par_champ": source,
        "statistiques": {
            "mots": n_mots, "caracteres": len(texte), "n_titres": len(titres), "n_listes": len(listes),
            "n_liens": len(liens), "n_domaines": len({l["domaine"] for l in liens}),
            "n_tableaux": len(tableaux), "n_citations": len(citations), "n_produits": len(produits),
            "n_images": len([i for i in images if i["type"] == "contenu"]),
        },
        "html": html,
    }


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        contenu = f.read()
    resultat = extraire(contenu) if sys.argv[1].endswith(".html") else extraire("", contenu)
    resultat.pop("html")
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
