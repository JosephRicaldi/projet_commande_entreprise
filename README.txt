OBSERVATOIRE DE VISIBILITÉ IA

Outil qui mesure ce que répond un assistant d'IA (actuellement ChatGPT) et
quelles sources il cite face à une liste fixe de questions. Il automatise
l'envoi des questions depuis l'interface web, capture la réponse (HTML, texte
copié, capture d'écran) et en extrait la structure : titres, listes, liens,
domaines, tableaux, citations, produits et images.

--------------------------------------------------------------------------------
 FONCTIONNEMENT
--------------------------------------------------------------------------------

   liste_ID_question_v9.json
             |
             v
   main_v9.py  (orchestrateur : une fenêtre Chromium par question)
       |-- navigation_v9.py   ouvre Chromium et ChatGPT, envoie la question,
       |                      attend la fin de la réponse
       |-- capture_v9.py      récupère le HTML de la réponse + capture PNG
       |-- extraction_v9.py   texte, titres, listes, liens, tableaux,
       |                      citations, produits, images
             |
             v
   runs\<run_id>\<question_id>\   meta.json, extraction.json, screenshot.png

 Pour chaque question, main_v9.py exécute 8 étapes dans un ordre contrôlé,
 mesure la durée de chacune et note la première qui échoue :

    1. ouvrir_fenetre      (navigation_v9)
    2. ouvrir_chatgpt      (navigation_v9)
    3. envoyer_question    (navigation_v9)
    4. attendre_reponse    (navigation_v9)  durée = latence de la réponse
    5. capture_html        (capture_v9)
    6. capture_png         (capture_v9)
    7. extraction          (extraction_v9)
    8. enregistrement      (main_v9)        écrit extraction.json

 La fin de la réponse est détectée par le bouton « Copier la réponse » ; le
 texte copié sert aussi de source de secours si le HTML est introuvable.
 Au-delà de 180 s, le contenu affiché est conservé et le collecteur passe à
 la question suivante. La fenêtre est fermée après chaque question et le
 programme s'arrête après la dernière.


--------------------------------------------------------------------------------
 CONTENU DU DOSSIER
--------------------------------------------------------------------------------

   main_v9.py                  orchestrateur (point d'entrée)
   navigation_v9.py            pilotage de Chromium et de ChatGPT
   capture_v9.py               capture HTML et PNG
   extraction_v9.py            analyse de la réponse (utilisable seul)
   liste_ID_question_v9.json   plateforme, URL et questions
   requirements.txt            bibliothèques Python
   runs\                       créé à la première exécution


--------------------------------------------------------------------------------
 INSTALLATION (WINDOWS)
--------------------------------------------------------------------------------
 Prérequis : Python 3.11 ou supérieur (cocher « Add python.exe to PATH » lors
 de l'installation) et une connexion internet.

 Ouvrir PowerShell dans le dossier du projet (V9), puis :

  1. Vérifier Python :

         python --version

  2. Créer l'environnement virtuel :

         python -m venv venv

  3. Activer l'environnement virtuel :

         .\venv\Scripts\Activate.ps1

     (dans CMD : venv\Scripts\activate.bat)
     Le prompt affiche (venv) au début de la ligne.

     Si PowerShell bloque le script, exécuter une seule fois :

         Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned

  4. Installer les bibliothèques depuis requirements.txt :

         python -m pip install --upgrade pip
         pip install -r requirements.txt

     requirements.txt contient :

         playwright==1.64.0         (utilisée par le collecteur)
         beautifulsoup4==4.15.0     (utilisée par le collecteur)
         greenlet==3.5.6            (dépendance de playwright)
         pyee==14.0.0               (dépendance de playwright)
         soupsieve==4.1.4           (dépendance de beautifulsoup4)
         typing_extensions==4.16.0  (dépendance commune)

  5. Installer le navigateur Chromium de Playwright :

         playwright install chromium


--------------------------------------------------------------------------------
 UTILISATION
--------------------------------------------------------------------------------
 Avec l'environnement virtuel activé, depuis le dossier V9 :

         python main_v9.py

 Chromium s'ouvre (fenêtre visible) pour chaque question de
 liste_ID_question_v9.json, envoie la question à ChatGPT, attend la réponse,
 enregistre les résultats puis ferme la fenêtre. Un récapitulatif (statut,
 durée, latence, formats détectés) s'affiche à la fin.
 Code de sortie : 0 si toutes les questions ont réussi, 1 sinon.

 Analyser un fichier seul (sans navigateur) :

         python extraction_v9.py reponse.html
         python extraction_v9.py reponse.md

 Les résultats sont enregistrés dans :

         runs\AAAA-MM-JJ_HH-MM-SS\
             question_01\
                 meta.json         question, horodatages, plateforme,
                                   statut, durées, détail des 8 étapes
                 extraction.json   données extraites + HTML brut (clé "html")
                 screenshot.png    capture de la question et de la réponse
             question_02\
             ...

 Principaux champs de meta.json :

     run_id, question_id, question     identification
     plateforme, url                   cible de la collecte
     timestamp_debut, timestamp_fin    horodatage
     duree_s, latence_reponse_s        durée totale, attente de la réponse
     statut                            « succès » ou « échec »
     erreur                            étape et message en cas d'échec
     etapes, ordre_etapes_respecte     détail des 8 étapes
     resume_extraction, alertes        formats détectés, statistiques,
                                       formats attendus manquants

 Principaux champs de extraction.json :

     question, texte, texte_copie, titres, listes, liens, tableaux,
     citations, produits, images, formats_detectes, source_par_champ,
     statistiques, html


--------------------------------------------------------------------------------
 CONFIGURATION
--------------------------------------------------------------------------------
 Dans liste_ID_question_v9.json :

     plateforme, url        plateforme ciblée (ChatGPT, https://chatgpt.com/)
     questions              liste des questions, chacune avec :
         id                 identifiant (nom du sous-dossier dans runs\)
         question           texte envoyé à ChatGPT
         objectif           description du cas testé
         formats_attendus   courte, moyenne, longue, titres, liste, tableau,
                            produits, citations, images, liens
                            (un format absent génère une alerte dans
                            meta.json, sans faire échouer la question)

 Dans navigation_v9.py (en tête du fichier) :

     LANGUE               "fr-FR" (l'interface de ChatGPT doit être en
                          français : les boutons sont repérés par leur texte)
     FENETRE              taille de la fenêtre (1280 x 900)
     DELAI_SAISIE         attente de la zone de saisie (30 s)
     DELAI_MAX_REPONSE    attente maximale de la réponse (180 s)

 Variables d'environnement (facultatives, surtout pour les tests) :

     V9_URL         URL cible à la place de https://chatgpt.com/
     V9_HEADLESS=1  Chromium sans fenêtre
     V9_CHROMIUM    chemin explicite vers un exécutable Chromium

     Exemple PowerShell :  $env:V9_HEADLESS = "1"; python main_v9.py
