# Sakutina Casino — assets Discord

Générateur de GIF pour le casino du bot (roulette européenne 0-36), dans la DA « overlay » : vagues en couches,
coins de cadre, tag LIVE, titre bicolore, soulignement pointillé, symboles de cartes qui tombent, barres obliques, waveform.
Dépendances : `pip install pillow numpy`. Polices dans `fonts/` (voir `fonts/NOTICE.md`).

```bash
python casino_gifs.py spin 17 -o spin_17.gif       # la bille atterrit sur le 17 (~15 s de rendu)
python casino_gifs.py spin-all assets/roulette     # les 37 spins pré-rendus (~10 min, ~200 Mo)
python casino_gifs.py win  -o win.gif  --subtitle "+1 250 jetons" --mascot sakutina.png
python casino_gifs.py lose -o lose.gif --subtitle "-500 jetons"   --mascot sakutina.png
python casino_gifs.py chips assets/chips           # jetons PNG 1 / 5 / 10 / 25 / 50 / 100 / 500 / 1000
```

- `--mascot` : PNG à fond transparent de la mascotte, placé à droite de win / lose (sans option : un jeton plat).
- `--lang fr|en`, `--size` (largeur, 640 par défaut), `--title`, `--jp "大当たり！"` (`--jp ""` pour masquer la ligne japonaise).
- Depuis Python : `render_spin(n, path)`, `render_win(path, subtitle=...)`, `render_lose(path, ...)`. Appeler dans `asyncio.to_thread`.
- Le spin joue une fois et reste sur le résultat (≈ 5,6 Mo) ; win et lose bouclent (≈ 1,5 à 1,9 Mo).

`assets/` contient win, lose, les jetons et un spin d'exemple (17).
