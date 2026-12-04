# Casino Roulette — assets Discord

Générateur de GIF pour un bot Discord (roulette européenne 0-36). Dépendances : `pip install pillow numpy`.
Les polices (DejaVu, licence libre) sont dans `fonts/`.

```bash
python casino_gifs.py spin 17 -o spin_17.gif     # la bille atterrit sur le 17 (~5 s de rendu)
python casino_gifs.py spin-all assets/roulette   # les 37 spins pré-rendus (~3 min, ~120 Mo)
python casino_gifs.py win  -o win.gif  --subtitle "+1 250 jetons"
python casino_gifs.py lose -o lose.gif --subtitle "-500 jetons"
python casino_gifs.py chips assets/chips         # jetons PNG 1 / 5 / 10 / 25 / 50 / 100 / 500 / 1000
```

Options : `--lang fr|en`, `--size`, `--seed`, `--title`. Depuis Python : `render_spin`, `render_win`, `render_lose`.

Le spin joue une seule fois et reste sur le résultat ; win et lose bouclent. Les GIF pèsent 2 à 4 Mo (limite Discord : 8–10 Mo).
`assets/` contient win, lose, les jetons et 3 spins d'exemple (0, 17, 32).
