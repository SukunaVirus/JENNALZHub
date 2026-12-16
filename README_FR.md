 
<p align="center">
  <img src="assets/brand/JENNALZHub_banner.png" alt="JENNALZHub — Votre PC. Votre console. Vos médias." width="100%">
</p>

# JENNALZHub

**Votre PC. Votre console. Vos médias.**

JENNALZHub est un hub Windows pensé pour une utilisation à la manette. Son nom s'inspire du mot tamoul qui signifie « fenêtre » (ஜன்னல்).

Version : `1.0.0` · Windows 10/11 x64 · Python 3.12/3.13 x64 pour compiler depuis les sources.

## Soutenir le projet

JENNALZHub est un logiciel libre et gratuit.

Tu apprécies JENNALZHub ? Tu peux soutenir son développement et ses futures améliorations.

[![Faire un don via PayPal](https://img.shields.io/badge/Soutenir-PayPal-00457C?style=for-the-badge&logo=paypal&logoColor=white)](https://www.paypal.me/kajapriyankugan)

Les dons sont entièrement facultatifs et contribuent au développement du projet.

---

## Modes

- **PC MODE** — retrouver le bureau Windows avec la Barre rapide (`JENNALZBar`) toujours disponible au premier plan.
- **TV MODE** — lancer Kodi.
- **CONSOLE MODE** — lancer Playnite en plein écran.
- **DualSense / Barre rapide (`JENNALZBar`)** — navigation, raccourcis, commandes système, touche clavier `O` et clavier visuel accessible depuis la manette.
- **Feishin / Subsonic** — lecture et navigation dans la bibliothèque musicale.
- **Aurora animée** — fond animé d'origine conservé avec mise à l'échelle DPI adaptée aux PC portables, écrans PC et TV.
- **Interface FR / EN** — basculer instantanément la langue via `L1` / `R1` à la manette ou le contrôle de langue de l'accueil.

L'interface visible utilise la marque JENNALZHub et son logo original en quatre panneaux avec un Z. Les chemins internes historiques tels que `%LOCALAPPDATA%\WinHub` et `winhub_config.json` restent compatibles pour préserver les réglages et journaux existants.

## Premier démarrage

Au premier lancement, l'application recherche Kodi et Playnite en arrière-plan : chemins connus, AppData, Registre Windows, App Paths et raccourcis du menu Démarrer. Les chemins trouvés sont enregistrés dans `winhub_config.json`. L'édition Microsoft Store de Kodi peut être activée via l'API Windows dédiée.

**DS4Windows reste manuel** : dans la configuration DS4, sélectionne le véritable `DS4Windows.exe`. Le navigateur est utilisable avec la manette : haut/bas, gauche/droite, Croix pour ouvrir ou sélectionner et Rond pour revenir au dossier parent.

Dans Musique > Feishin > CONFIG Fichier JSON, un brouillon unique `JENNALZHub_Feishin_Config_EDIT_*.json` s'ouvre dans Notepad maximisé. Le fichier canonique est `jennalz_feishin.json` ; l'ancien `winhub_feishin.json` est migré lorsque possible.

Le clavier virtuel dédié à l'édition JSON s'affiche au-dessus de Notepad sans lui voler le focus du champ de texte et possède une couche SYM pour les signes JSON et URL. Le D-pad ou le stick permet de naviguer et Croix de saisir.

La première rangée du clavier contient **ENTER (Enregistrer et fermer)** et **ESCAPE (Ignorer et fermer)** : le premier valide et remplace la configuration de façon atomique, le second abandonne le brouillon sans modifier le fichier enregistré. Rond / Retour lance également l'abandon. Le brouillon temporaire protège le dernier fichier valide.

En PC MODE, le bouton **CLAVIER** de la Barre rapide ouvre le clavier visuel Windows (`osk.exe`).

## Démarrage avant le bureau Windows

JENNALZHub intègre le **Winlogon Shell Mode**, réversible et limité à l'utilisateur courant, pour lancer le Hub avant la création du bureau et du fond d'écran Explorer.

Lorsqu'elle est activée, l'installation supprime les anciens raccourcis JENNALZHub du dossier `shell:startup` afin d'éviter un deuxième lancement après l'apparition du bureau. L'option Shell Mode est cochée par défaut lors de la première installation.

À la prochaine ouverture de session, `JENNALZHubShell.exe` supervise `JENNALZHub.exe`. Le Hub conserve l'interface immersive en Hub/TV/Console et démarre Explorer lorsque **PC MODE** est sélectionné. Si l'application se ferme anormalement, le superviseur applique un nombre limité de redémarrages puis restaure Explorer en secours.

Le raccourci **Restore Windows Explorer** est ajouté au menu Démarrer. Il restaure l'ancienne valeur Winlogon de l'utilisateur et démarre Explorer.

Pour conserver le bureau Windows standard à l'ouverture de session, décoche « Shell Mode » dans l'installateur. Cette option ne modifie pas le shell global de la machine. Teste le raccourci de restauration avant d'utiliser ce mode.

## Compilation Windows

Prérequis : Windows 10/11 x64 et Python 3.12 ou 3.13 x64. Inno Setup 6 ou 7 est nécessaire pour produire l'installateur, mais pas pour le ZIP portable.

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\tools\build_windows.ps1
```

Pour produire uniquement le ZIP portable sans Inno Setup :

```powershell
.\tools\build_windows.ps1 -SkipInstaller
```

Le script utilise `python` directement et n'exige pas le lanceur `py`. Les résultats sont dans `artifacts/`.

## Configuration et confidentialité

`winhub_config.json` et `jennalz_feishin.json` sont créés localement. Ils peuvent contenir des chemins, des adresses, des identifiants et des mots de passe : ne publie jamais tes versions personnelles. Seuls les modèles vides de `config_templates/` sont prévus pour GitHub.

Kodi, Playnite, DS4Windows et Feishin restent des applications externes, non redistribuées par JENNALZHub.

## Licence

Distribué sous licence MIT (voir `LICENSE`).
