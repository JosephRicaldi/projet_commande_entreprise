"""
main_v9.py: : lance les 4 questions de liste_ID_question_v9.json, une fenêtre Chromium par question,
mesure la durée de chaque étape et vérifie qu'elles s'exécutent dans l'ordre.
 
Ordre des étapes pour chaque question:
  1. ouvrir_fenetre      (navigation_v9)
  2. ouvrir_chatgpt      (navigation_v9)
  3. envoyer_question    (navigation_v9)
  4. attendre_reponse    (navigation_v9)  -> latence = durée de cette étape
  5. capture_html        (capture_v9)
  6. capture_png         (capture_v9)
  7. extraction          (extraction_v9)
  8. enregistrement      -> extraction.json
 
Résultat :
  runs/<run_id>/<question_id>/meta.json        question, timestamp, plateforme, durées, statut, étapes
  runs/<run_id>/<question_id>/extraction.json  texte, liens, tableaux, citations, produits, images, HTML
  runs/<run_id>/<question_id>/screenshot.png   capture de la question + réponse
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path
 
from playwright.sync_api import sync_playwright
 
import capture_v9
import extraction_v9
import navigation_v9
 
DOSSIER_PROJET = Path(__file__).resolve().parent
FICHIER_QUESTIONS = DOSSIER_PROJET / "liste_ID_question_v9.json"
DOSSIER_RUNS = DOSSIER_PROJET / "runs"
PAUSE_ENTRE_QUESTIONS = 2   # s
 
ETAPES = ["ouvrir_fenetre", "ouvrir_chatgpt", "envoyer_question", "attendre_reponse",
          "capture_html", "capture_png", "extraction", "enregistrement"]
 
 
def maintenant():
    return datetime.now().astimezone().isoformat(timespec="seconds")
 
 
def ecrire_json(chemin, donnees):
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
 
 
class Etapes:
    """Exécute les étapes dans l'ordre, mesure leur durée et note la première qui échoue."""
 
    def __init__(self):
        self.liste = []
 
    def lancer(self, nom, fonction, *args):
        attendu = ETAPES[len(self.liste)]
        if nom != attendu:                                  # garde-fou : ordre des étapes
            raise RuntimeError(f"Ordre non respecté : « {nom} » lancé au lieu de « {attendu} »")
        print(f"   {len(self.liste) + 1}/{len(ETAPES)} {nom} …", flush=True)
        t0 = time.perf_counter()
        etape = {"ordre": len(self.liste) + 1, "etape": nom, "debut": maintenant()}
        self.liste.append(etape)
        try:
            resultat = fonction(*args)
            etape["statut"] = "ok"
            return resultat
        except Exception as e:
            etape["statut"] = "erreur"
            etape["erreur"] = f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}"
            raise
        finally:
            etape["duree_s"] = round(time.perf_counter() - t0, 3)
 
    def ordre_respecte(self):
        return [e["etape"] for e in self.liste] == ETAPES[:len(self.liste)]
 
 
def extraire_ou_echec(html, texte_copie):
    donnees = extraction_v9.extraire(html, texte_copie)
    if not donnees["texte"].strip():
        raise RuntimeError("Réponse vide : ni HTML de réponse ni texte copié")
    return donnees
 
 
def traiter_question(playwright, run_id, dossier_run, q, plateforme):
    dossier = dossier_run / q["id"]
    dossier.mkdir(parents=True, exist_ok=True)
    chemin_png = dossier / "screenshot.png"
    etapes = Etapes()
    meta = {
        "run_id": run_id,
        "question_id": q["id"],
        "question": q["question"],
        "formats_attendus": q.get("formats_attendus", []),
        "objectif": q.get("objectif", ""),
        "plateforme": plateforme,
        "url": navigation_v9.URL_PLATEFORME,
        "timestamp_debut": maintenant(),
    }
    t0 = time.perf_counter()
    navigateur = page = None
    texte_copie = html = ""
    try:
        navigateur, page = etapes.lancer("ouvrir_fenetre", navigation_v9.ouvrir_fenetre, playwright)
        etapes.lancer("ouvrir_chatgpt", navigation_v9.ouvrir_chatgpt, page)
        meta["envoi"] = etapes.lancer("envoyer_question", navigation_v9.envoyer_question, page, q["question"])
        detection, texte_copie = etapes.lancer("attendre_reponse", navigation_v9.attendre_reponse, page, q["question"])
        meta["detection_fin"] = detection
        html = etapes.lancer("capture_html", capture_v9.recuperer_html, page)
        meta["html_reponse_trouve"] = bool(html)
        meta["capture"] = etapes.lancer("capture_png", capture_v9.capturer_png, page, chemin_png)
        donnees = etapes.lancer("extraction", extraire_ou_echec, html, texte_copie)
        etapes.lancer("enregistrement", ecrire_json, dossier / "extraction.json", donnees)
        meta["statut"] = "succès"
        meta["resume_extraction"] = {"formats_detectes": donnees["formats_detectes"], **donnees["statistiques"]}
        manquants = [f for f in meta["formats_attendus"] if f not in donnees["formats_detectes"]]
        if manquants:
            meta["alertes"] = [f"Format attendu non trouvé : {f}" for f in manquants]
    except Exception as e:
        meta["statut"] = "échec"
        derniere = etapes.liste[-1] if etapes.liste else {"etape": "?"}
        meta["erreur"] = {"etape": derniere["etape"], "message": derniere.get("erreur") or f"{type(e).__name__}: {e}"}
        print(f"   ✖ échec à l'étape « {derniere['etape']} » : {meta['erreur']['message']}")
        if page is not None:                                  # preuves de ce qui est affiché malgré l'échec
            if not chemin_png.exists():
                try:
                    page.screenshot(path=str(chemin_png), full_page=True, timeout=10_000)
                except Exception:
                    pass
            if not (dossier / "extraction.json").exists():
                try:
                    if not html:
                        html = capture_v9.recuperer_html(page)
                    ecrire_json(dossier / "extraction.json", extraction_v9.extraire(html, texte_copie))
                except Exception:
                    pass
    finally:
        if navigateur is not None:
            try:
                navigateur.close()
            except Exception:
                pass
 
    meta["timestamp_fin"] = maintenant()
    meta["duree_s"] = round(time.perf_counter() - t0, 2)
    meta["latence_reponse_s"] = next((e["duree_s"] for e in etapes.liste if e["etape"] == "attendre_reponse"), None)
    meta["etapes"] = etapes.liste
    meta["ordre_etapes_respecte"] = etapes.ordre_respecte()
    meta["fichiers"] = sorted(p.name for p in dossier.iterdir()) + ["meta.json"]
    ecrire_json(dossier / "meta.json", meta)
    return meta
 
 
def main():
    for flux in (sys.stdout, sys.stderr):           # emojis / accents dans la console Windows
        if hasattr(flux, "reconfigure"):
            flux.reconfigure(encoding="utf-8")
 
    config = json.loads(FICHIER_QUESTIONS.read_text(encoding="utf-8"))
    questions = config["questions"]
    plateforme = config.get("plateforme", "ChatGPT")
    run_id = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    dossier_run = DOSSIER_RUNS / run_id
    dossier_run.mkdir(parents=True, exist_ok=True)
    print(f"▶ Run {run_id} : {len(questions)} questions -> {dossier_run}")
 
    t0 = time.perf_counter()
    resultats = []
    with sync_playwright() as p:
        for i, q in enumerate(questions, start=1):
            print(f"\n[{i}/{len(questions)}] {q['id']} : {q['question'][:70]}…")
            meta = traiter_question(p, run_id, dossier_run, q, plateforme)
            resultats.append(meta)
            print(f"   → {meta['statut']} en {meta['duree_s']} s (réponse : {meta['latence_reponse_s']} s)")
            if i < len(questions):
                time.sleep(PAUSE_ENTRE_QUESTIONS)
 
    print(f"\n■ Run terminé en {time.perf_counter() - t0:.1f} s — données dans {dossier_run}")
    print(f"{'question':<13}{'statut':<9}{'durée':>8}{'réponse':>9}  formats détectés")
    for m in resultats:
        formats = ", ".join(m.get("resume_extraction", {}).get("formats_detectes", [])) or m.get("erreur", {}).get("etape", "")
        print(f"{m['question_id']:<13}{m['statut']:<9}{m['duree_s']:>7}s{(m['latence_reponse_s'] or 0):>8}s  {formats}")
    return 0 if all(m["statut"] == "succès" for m in resultats) else 1
 
 
if __name__ == "__main__":
    sys.exit(main())
 