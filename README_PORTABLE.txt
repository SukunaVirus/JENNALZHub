JENNALZHub — VERSION PORTABLE
==============================

1. Extrais le dossier complet dans un emplacement où ton compte a les droits d'écriture.
2. Lance JENNALZHub.exe. Ne déplace pas l'exécutable hors du dossier : les fichiers Aurora, sons, logo, scripts et superviseur doivent rester à côté.
3. Au premier lancement, JENNALZHub recherche Kodi et Playnite automatiquement (dossiers connus, AppData, Registre et raccourcis du menu Démarrer). Les chemins détectés sont enregistrés localement. DS4Windows reste manuel : sélectionne le véritable DS4Windows.exe depuis CONFIG DS4 avec la manette.
4. Les fichiers personnels winhub_config.json et jennalz_feishin.json sont créés localement à côté de l'application. Garde-les privés : ils peuvent contenir des chemins et des identifiants.
5. Dans Musique > Feishin > CONFIG Fichier JSON, un brouillon JENNALZ unique s'ouvre dans Notepad maximisé avec un clavier à l'écran contrôlé à la manette. La première rangée du clavier contient ENTER (Save & Close) et ESCAPE (Discard & Close) ; D-pad/stick navigue et Croix active la touche sélectionnée. ENTER valide le JSON avant de remplacer la configuration ; ESCAPE ferme le brouillon sans modifier le fichier enregistré. Rond/Retour déclenche aussi DISCARD+CLOSE.
6. La version installateur active par défaut le Winlogon Shell Mode réversible : JENNALZHub s'ouvre avant le bureau Explorer à la prochaine connexion. Le raccourci « Restore Windows Explorer » dans le menu Démarrer restaure le shell Windows. Pour conserver le démarrage Windows classique, décoche « Shell Mode » pendant l'installation.
7. En Shell Mode, Hub/TV/Console restent immersifs ; PC MODE démarre Explorer et donne accès au bureau. Le mode portable lancé manuellement ne modifie pas le shell Windows.
8. Dans le Quick Bar en PC MODE, le bouton CLAVIER ouvre le clavier visuel Windows pour saisir dans le champ actif. Le clavier JSON Feishin possède aussi une touche SYM avec les symboles JSON/URL.

Kodi, Playnite, DS4Windows et Feishin ne sont pas inclus ; installe-les séparément.

Les journaux restent dans %LOCALAPPDATA%\WinHub\.
