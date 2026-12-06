# Cadran — cadran pour Galaxy Watch6 (Wear OS)

![Aperçu](dist/apercu.png)

Deux applications :

| Fichier | Où l'installer | Rôle |
|---|---|---|
| `dist/cadran-telephone.apk` | Téléphone (Galaxy S23) | App compagnon : aperçu, guide d'installation, envoi du cadran vers la montre |
| `dist/cadran-montre.apk` | Montre (Galaxy Watch6 40 mm) | Le cadran lui‑même (Watch Face Format v2, Wear OS 5+) |

L'APK de la montre est aussi embarqué dans l'app téléphone (bouton « Envoyer le cadran »).

## Le cadran

- Analogique, chiffres arabes 1 à 12 en police arrondie (Quicksand semi‑grasse)
- Aiguilles « bâton » de largeur constante terminées en pointe, trotteuse en métal sombre très fin, seule sa flèche est luminescente
- Chiffres et aiguilles heures/minutes bleu luminescent avec halo, sertis d'un contour métallique sombre biseauté
- Fond noir « tapisserie » : grille de petits carrés en relief pyramidal séparés par des sillons
- 12 index des heures en acier appliqués en relief contre le bord (biseau, ombre portée, insert luminescent sur la moitié côté bord) ; graduations des minutes en bleu luminescent
- Guichet jour + date à 3 heures, contre le chiffre 3 : cadre acier sombre à deux ouvertures séparées par un pont, disque noir imprimé en Bodoni blanc tamisé (« SAM » | « 5 »), ombre du cadran sur le disque et reflet du verre
- Guichet météo à 9 heures, en regard du guichet date : deux disques séparés par un pont, icône de la météo actuelle (soleil/lune, nuages, pluie, neige, orage, brouillard, vent…) et température en Bodoni (« 12° ») ; « –– » si la montre n'a pas de données météo. Nécessite Wear OS 5 (One UI 6 Watch ou plus récent)
- Inscriptions : monogramme doré appliqué « M.D. » et « 1986 » sous le 12, « CHRONOMÈTRE / AUTOMATIQUE » au-dessus du 6 — inscriptions sur plaques en métal noir mat vissées par deux vis dorées
- Uniquement heures, minutes, secondes : aucune complication
- Personnalisable sur la montre ou dans Galaxy Wearable :
  - 4 fonds (tapisserie noire, noir, graphite, bleu nuit)
  - trotteuse activable/désactivable
- Mode Always On Display allégé : fond et trotteuse masqués, chiffres, graduations et aiguilles atténués

## Installation

1. **Téléphone** : téléchargez `dist/cadran-telephone.apk` sur le S23 et ouvrez‑le
   (autorisez « Installer des applications inconnues » pour votre navigateur / Mes fichiers).
2. **Montre** : Paramètres ▸ À propos de la montre ▸ Informations sur le logiciel ▸ appuyez plusieurs
   fois sur « Version du logiciel » pour activer les options de développement.
3. Paramètres ▸ Options de développement ▸ activez **Débogage ADB** et **Débogage sans fil**
   (montre et téléphone sur le même Wi‑Fi).
4. Installez **Wear Installer 2** (ou **Bugjaeger**) depuis le Play Store sur le téléphone.
5. Dans l'app Cadran, appuyez sur **Envoyer le cadran** et choisissez Wear Installer 2 ; associez la
   montre avec le code de « Débogage sans fil ▸ Associer un nouvel appareil », puis installez.
6. Sur la montre : appui long sur le cadran ▸ « + Ajouter un cadran » ▸ **Cadran**.

Depuis un PC, on peut aussi faire : `adb connect <ip-montre>:<port>` puis `adb install dist/cadran-montre.apk`.

## Compiler

```bash
python3 tools/generate_watchface.py   # régénère watchface.xml, aiguilles, chiffres et aperçus
gradle :mobile:assembleRelease        # compile le cadran puis l'app téléphone
```

Prérequis : JDK 17+, Android SDK (platform 35), Gradle 8.14, Python 3 + Pillow.
Chaque push sur GitHub compile aussi les APK (onglet *Actions*, artefact `cadran-apk`).

Le cadran est décrit dans `watchface/src/main/res/raw/watchface.xml`, généré par
`tools/generate_watchface.py` : modifiez le script (couleurs, tailles, positions) plutôt que le XML.

## Signature

Les APK sont signés avec `keystore/cadran.jks` (mot de passe `cadran-sideload`), conservé dans le dépôt
pour que les mises à jour s'installent par‑dessus les versions précédentes. Ce n'est pas une clé
destinée à la publication sur le Play Store.

## Licences

Polices Quicksand, Great Vibes, Michroma, Saira et Libre Bodoni : SIL Open Font License 1.1 (`tools/fonts/OFL-*.txt`).
