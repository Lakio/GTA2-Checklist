# GTA 2 Checklist

Checklist 100 % de **Grand Theft Auto 2** (version Windows), avec la carte de chaque quartier.

**[⬇ Télécharger GTA2_Checklist.exe](https://github.com/Lakio/GTA2-Checklist/releases/latest/download/GTA2_Checklist.exe)**. C'est un fichier unique qui fonctionne sans Python. Toutes les versions sont sur la [page des releases](https://github.com/Lakio/GTA2-Checklist/releases). Le launcher [GTA Checklist](https://github.com/Lakio/GTA-Checklist-Launcher) peut aussi la télécharger et la mettre à jour.

## Ce qu'elle suit

Pour chacun des trois quartiers (Downtown, Residential, Industrial) :

- les 21 missions des cabines, rangées par gang (7 par gang) :
  - cabine verte : mission facile ;
  - cabine jaune : mission moyenne ;
  - cabine rouge : mission difficile ;
  - chaque mission a son titre et son briefing, en français si le jeu est en français ;
- le dernier boulot du quartier ;
- le score à atteindre pour finir le quartier (1, 3 puis 5 millions) ;
- les 20 kill frenzies, avec l'arme ou le véhicule imposé. Chacun ne se tente qu'une fois : un kill frenzy raté ne revient pas, sauf si tu recharges ta sauvegarde ;
- les 50 jetons ;
- les 3 niveaux bonus (9 en tout), qui se débloquent en finissant le quartier :
  - le premier, en finissant le quartier ;
  - le deuxième, si tous les boulots du quartier sont faits, dernier boulot compris ;
  - le troisième, si les 50 jetons sont ramassés ;
- les cabines, les kill frenzies et les jetons, sur la carte du quartier.

Le détail des missions et les cartes viennent de tes propres fichiers (`data\*.scr`, `*.gmp`, `*.sty`, `test1.seq`, `f.gxt` ou `e.gxt`).

## Lecture du jeu

L'appli lit la partie en cours dans `gta2.exe` (version 11.44, la dernière version PC). Elle lit seulement, elle n'écrit jamais dans le jeu. Elle voit :

- le quartier chargé ;
- le score, le multiplicateur et les vies ;
- les missions réussies ;
- les kill frenzies réussis ou ratés ;
- les jetons ramassés ;
- ta position sur la carte.

Elle lit aussi la sauvegarde faite à l'église (`player\plyslotN.svg`). Elle y trouve le quartier, le score, les missions réussies, le dernier boulot, les jetons ramassés et les kill frenzies déjà tentés. **Fichier → Ouvrir une sauvegarde** permet d'en lire une autre.

L'appli garde tout ce qu'elle a vu réussi, quartier par quartier, même après la fermeture du jeu. Quand tu recommences une partie, utilise **Outils → Oublier les résultats vus en jeu**.

Elle lit aussi le profil du joueur choisi dans le menu du jeu (`player\plyslotN.dat`). Il indique les quartiers finis, les niveaux bonus débloqués et leur meilleur score. Un niveau bonus est coché quand un score y est enregistré.

Tu peux aussi cocher ou décocher n'importe quelle ligne à la main.

## Utilisation

Lance `GTA2_Checklist.exe`. Si l'appli ne trouve pas le jeu seule au premier lancement, indique-lui le dossier de `gta2.exe`.

Depuis les sources : `pip install -r requirements.txt` puis `python main.py`. Pour construire l'exe, lance `build_exe.bat`.

Les réglages et la progression sont enregistrés dans `%APPDATA%\GTA2_Checklist`.
